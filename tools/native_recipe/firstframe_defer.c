/* One owner services a bounded queue. All transitions below concern the
 * application's own nodes and memory. There is no platform or ISP command. */
#include "firstframe_defer.h"
#include <string.h>

_Static_assert(sizeof(FfBatchKey)==48 && sizeof(FfBatchColor)==28 &&
               sizeof(FfBatchNode)==12 && sizeof(FfqPass)==92, "word-only tokens");

enum { FULL_MASK=(1u<<FFQ_PARTS)-1, ALL_NODES=2*FFBATCH_CAPACITY };

static FfBatchRecord *first(FfQueue *q) {
    return &q->log.batches[q->log.head];
}

static uint32_t pos(const FfQueue *q, uint32_t n) {
    return (q->log.head+n)%FFBATCH_CAPACITY;
}

static int broken(FfQueue *q) {
    q->state=FFQ_BROKEN;
    return FFQ_BROKEN;
}

/* Mirror local actions into the existing independent batch reducer. */
static int record(FfQueue *q, uint32_t kind, uint32_t role) {
    FfBatchRecord *b=first(q);
    FfBatchEvent e={.key=b->offer.key, .tick=q->log.clock, .kind=kind};
    if (role) e.node=b->offer.node[role-1];
    if (kind==FFBATCH_PUBLISHED) e.color=q->colors[q->log.head];
    if (kind==FFBATCH_PINNED || kind==FFBATCH_READ ||
        kind==FFBATCH_CLEARED || kind==FFBATCH_UNPINNED) {
        e.color=b->published;
        e.pin=kind==FFBATCH_PINNED ? q->log.pin+1u : b->pin;
    }
    if (kind==FFBATCH_REPOOLED) {
        if (q->free_nodes>=ALL_NODES) return 0;
        e.free_before=q->free_nodes;
        ++q->free_nodes;
        e.free_after=q->free_nodes;
    }
    enum FfBatchResult r=ffbatch_accept(&q->log,&e);
    return r==FFBATCH_RECORDED || r==FFBATCH_CLEANUP_ONLY;
}

static int retire(FfQueue *q, enum FfBatchResult expected) {
    FfBatchRecord *b=first(q);
    FfBatchEvent e={.key=b->offer.key, .tick=q->log.clock, .kind=FFBATCH_BODY_RETURNED};
    if (!record(q,FFBATCH_REPOOLED,FFBATCH_MAIN) ||
        !record(q,FFBATCH_REPOOLED,FFBATCH_AUX) ||
        !record(q,b->pin ? FFBATCH_UNPINNED : FFBATCH_NO_PIN,0)) return 0;
    const uint32_t index=q->log.head;
    if (ffbatch_accept(&q->log,&e)!=expected) return 0;
    q->deadlines[index]=0;
    q->colors[index]=(FfBatchColor){0};
    *b=(FfBatchRecord){0};
    q->stage_mask=0;
    return q->free_nodes+2*q->log.count==ALL_NODES;
}

int ffq_abort(FfQueue *q) {
    if (!q || !q->state) return FFQ_INVALID;
    if (q->state==FFQ_BROKEN || q->state==FFQ_CLOSED) return (int)q->state;
    q->state=FFQ_HELD;
    while (q->log.count) {
        FfBatchRecord *b=first(q);
        if (!b->cancelled && !record(q,FFBATCH_CANCEL,0)) return broken(q);
        if (q->active) return FFQ_HELD;
        for (uint32_t role=FFBATCH_MAIN;role<=FFBATCH_AUX;++role) {
            if (!(b->left & role) && !record(q,FFBATCH_WITHDRAWN,role))
                return broken(q);
        }
        if (!retire(q,FFBATCH_RETIRED)) return broken(q);
    }
    if (q->free_nodes!=ALL_NODES) return broken(q);
    memset(q->data,0,sizeof q->data);
    q->state=FFQ_CLOSED;
    return FFQ_CLOSED;
}

int ffq_tick(FfQueue *q, uint32_t now) {
    if (!q || !q->state) return FFQ_INVALID;
    if (q->state!=FFQ_OK) return (int)q->state;
    if (!now || now<q->log.clock) return ffq_abort(q);
    q->log.clock=now;
    if (q->log.count && now>=q->deadlines[q->log.head]) return ffq_abort(q);
    return FFQ_OK;
}

int ffq_open(FfQueue *q, FfBatchSession session, uint32_t before,
             uint32_t format, uint32_t revision) {
    if (!q || format!=8 || revision!=2) return FFQ_INVALID;
    for (size_t i=0;i<sizeof *q;i++)
        if (((const unsigned char *)q)[i]) return FFQ_INVALID;
    if (!ffbatch_open(&q->log,session,before)) return FFQ_INVALID;
    q->free_nodes=ALL_NODES;
    q->state=FFQ_OK;
    return FFQ_OK;
}

int ffq_submit(FfQueue *q, const FfqJob *job) {
    if (!q || !job || !q->state) return FFQ_INVALID;
    if (q->state!=FFQ_OK) return (int)q->state;
    const FfBatchOffer *o=&job->offer;
    const FfBatchKey *k=&o->key;
    const FfBatchColor *c=&job->color;
    if (!o->tick || o->tick<q->log.clock || job->deadline<=o->tick ||
        memcmp(&k->session,&q->log.session,sizeof k->session) ||
        !c->snapshot || c->epoch!=k->target || c->source!=k->source ||
        c->mode!=k->mode || c->slot!=k->slot || c->gamma_bank>1 || c->color_bank>1)
        return FFQ_INVALID;
    /* Only an admitted job can advance the queue clock. A rejected
     * duplicate is not evidence of elapsed time. Poll separately. */
    uint32_t n=q->log.count;
    if (n==FFBATCH_CAPACITY) return FFQ_WAIT;
    const FfBatchColor *prev=n ? &q->colors[pos(q,n-1)] : &q->log.latest;
    if (n && job->deadline<q->deadlines[pos(q,n-1)]) return FFQ_INVALID;
    if (c->epoch==prev->epoch) {
        if (memcmp(c,prev,sizeof *c)) return FFQ_INVALID;
    } else if (prev->epoch==UINT32_MAX || c->epoch!=prev->epoch+1 ||
               c->snapshot<=prev->snapshot) return FFQ_INVALID;
    if (ffbatch_push(&q->log,o)!=FFBATCH_RECORDED) return FFQ_INVALID;
    if (q->free_nodes<2) return broken(q);
    q->free_nodes-=2;
    q->colors[pos(q,n)]=*c;
    q->deadlines[pos(q,n)]=job->deadline;
    return ffq_tick(q,o->tick);
}

static int addressed(FfQueue *q, const FfBatchKey *k, uint32_t now) {
    if (!q || !k || !q->state) return FFQ_INVALID;
    for (uint32_t i=0;i<q->log.count;++i) {
        if (memcmp(k,&q->log.batches[pos(q,i)].offer.key,sizeof *k)) continue;
        int r=ffq_tick(q,now);
        if (r!=FFQ_OK) return r;
        return i ? FFQ_WAIT : FFQ_OK;
    }
    return FFQ_INVALID;
}

static int check_color(FfQueue *q, const FfBatchKey *k, const FfBatchColor *c,
                       uint32_t now) {
    int r=addressed(q,k,now);
    if (r!=FFQ_OK) return r;
    if (!c || memcmp(c,&q->colors[q->log.head],sizeof *c) ||
        first(q)->published.snapshot) return ffq_abort(q);
    return FFQ_OK;
}

int ffq_stage(FfQueue *q, const FfBatchKey *k, const FfBatchColor *c, uint32_t now,
              uint32_t part, const unsigned char *bytes, uint32_t length) {
    static const uint32_t offsets[]={0,7280,7856,7904,FFQ_SIZE};
    int r=check_color(q,k,c,now);
    if (r!=FFQ_OK) return r;
    if (part>=FFQ_PARTS || (q->stage_mask&(1u<<part)) ||
        c->epoch==q->log.latest.epoch) return ffq_abort(q);
    uint32_t length_needed=offsets[part+1]-offsets[part];
    unsigned char *to=q->data+offsets[part];
    if (k->mode==FFBATCH_CLEAR) {
        if (bytes || length) return ffq_abort(q);
        memset(to,0,length_needed);
    } else {
        if (!bytes || length!=length_needed) return ffq_abort(q);
        memcpy(to,bytes,length_needed);
    }
    q->stage_mask|=1u<<part;
    return FFQ_OK;
}

int ffq_publish(FfQueue *q, const FfBatchKey *k, const FfBatchColor *c, uint32_t now,
                const unsigned char *other, uint32_t length) {
    int r=check_color(q,k,c,now);
    if (r!=FFQ_OK) return r;
    int repeat=c->epoch==q->log.latest.epoch;
    if (!repeat && q->stage_mask!=FULL_MASK) return FFQ_WAIT;
    if (k->mode==FFBATCH_CUSTOM) {
        if (!other || length!=FFQ_SIZE || memcmp(q->data,other,FFQ_SIZE))
            return ffq_abort(q);
    } else {
        if (other || length) return ffq_abort(q);
        for (size_t i=0;i<sizeof q->data;i++) if (q->data[i]) return ffq_abort(q);
    }
    if (q->log.pin==UINT32_MAX) return ffq_abort(q);
    if (!record(q,FFBATCH_PUBLISHED,0) || !record(q,FFBATCH_PINNED,0)) return broken(q);
    return FFQ_OK;
}

int ffq_prepare(FfQueue *q, const FfBatchKey *k, uint32_t now, uint32_t ready) {
    int r=addressed(q,k,now);
    if (r!=FFQ_OK && r!=FFQ_WAIT) return r;
    if (ready!=1) {
        FfBatchEvent e={.key=*k,.kind=FFBATCH_PREP_FAILED,.tick=now};
        if (ffbatch_accept(&q->log,&e)!=FFBATCH_CLEANUP_ONLY) return broken(q);
        return ffq_abort(q);
    }
    if (r==FFQ_WAIT || !first(q)->pin) return FFQ_WAIT;
    if (first(q)->prepared) return ffq_abort(q);
    if (!record(q,FFBATCH_PREPARED,0)) return broken(q);
    return FFQ_OK;
}

static FfqPass current(FfQueue *q) {
    FfBatchRecord *b=first(q);
    return (FfqPass){b->offer.key,b->published,b->offer.node[q->active-1],b->pin};
}

static int exact(FfQueue *q, const FfqPass *p) {
    if (!q || !q->active || !p) return 0;
    FfqPass live=current(q);
    return !memcmp(p,&live,sizeof live);
}

int ffq_take(FfQueue *q, uint32_t now, FfqPass *out) {
    if (!out) return FFQ_INVALID;
    int r=ffq_tick(q,now);
    if (r!=FFQ_OK) return r;
    if (!q->log.count || q->active) return FFQ_WAIT;
    FfBatchRecord *b=first(q);
    if (!b->prepared || !b->pin) return FFQ_WAIT;
    if (!b->delivered && !record(q,FFBATCH_DELIVERED,0)) return broken(q);
    uint32_t role=b->left ? FFBATCH_AUX : FFBATCH_MAIN;
    if (!record(q,FFBATCH_ENTERED,role)) return broken(q);
    q->active=role;
    q->copied=0;
    *out=current(q);
    return FFQ_OK;
}

int ffq_copy(FfQueue *q, const FfqPass *p, uint32_t now, unsigned char *out,
             uint32_t capacity) {
    if (!exact(q,p)) return FFQ_INVALID;
    if (q->state!=FFQ_OK) return (int)q->state;
    if (!out || capacity<FFQ_SIZE || q->copied) return FFQ_INVALID;
    int r=ffq_tick(q,now);
    if (r!=FFQ_OK) return r;
    memcpy(out,q->data,FFQ_SIZE);
    q->copied=1;
    if (!record(q,p->key.mode==FFBATCH_CUSTOM ? FFBATCH_READ : FFBATCH_CLEARED,
                q->active)) return broken(q);
    return FFQ_OK;
}

int ffq_return(FfQueue *q, const FfqPass *p, uint32_t now) {
    if (!exact(q,p)) return FFQ_INVALID;
    int r=ffq_tick(q,now);
    if (r!=FFQ_OK && r!=FFQ_HELD) return r;
    uint32_t role=q->active;
    if (!q->copied && !record(q,FFBATCH_NO_READ,role)) return broken(q);
    if (!record(q,FFBATCH_LEFT,role)) return broken(q);
    q->active=0;
    if (r==FFQ_HELD || !q->copied) return ffq_abort(q);
    q->copied=0;
    if (role==FFBATCH_MAIN) return FFQ_OK;
    int clear=p->key.mode==FFBATCH_CLEAR;
    if (!retire(q,clear ? FFBATCH_CLEAR_REVIEWED : FFBATCH_CUSTOM_REVIEWED))
        return broken(q);
    return clear ? FFQ_CLEARED : FFQ_CUSTOM;
}

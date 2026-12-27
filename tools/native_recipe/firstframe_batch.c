#include "firstframe_batch.h"

static int ffbatch_session_eq(FfBatchSession a, FfBatchSession b) {
    return a.boot==b.boot && a.owner==b.owner &&
           a.generation==b.generation && a.queue==b.queue;
}

static int ffbatch_key_eq(const FfBatchKey *a, const FfBatchKey *b) {
    return ffbatch_session_eq(a->session,b->session) && a->serial==b->serial &&
           a->request==b->request && a->source==b->source &&
           a->target==b->target && a->body==b->body && a->life==b->life &&
           a->mode==b->mode && a->slot==b->slot;
}

static int ffbatch_color_eq(const FfBatchColor *a, const FfBatchColor *b) {
    return a->epoch==b->epoch && a->source==b->source &&
           a->gamma_bank==b->gamma_bank && a->color_bank==b->color_bank &&
           a->mode==b->mode && a->slot==b->slot && a->snapshot==b->snapshot;
}

int ffbatch_open(FfBatchQueue *q, FfBatchSession s, uint32_t before) {
    if (!q || q->session.boot || !s.boot || !s.owner || !s.generation ||
        !s.queue || before==UINT32_MAX) return 0;
    q->session=s;
    q->latest.epoch=before;
    return 1;
}

int ffbatch_peek(const FfBatchQueue *q, FfBatchRecord *copy) {
    if (!q || !q->count || !copy) return 0;
    *copy=q->batches[q->head];
    return 1;
}

static uint32_t ffbatch_pos(const FfBatchQueue *q, uint32_t n) {
    return (q->head+n)%FFBATCH_CAPACITY;
}

enum FfBatchResult ffbatch_push(FfBatchQueue *q, const FfBatchOffer *o) {
    if (!q || !q->session.boot || !o || q->count==FFBATCH_CAPACITY ||
        !o->tick || o->tick<q->clock || o->published_before!=q->latest.epoch)
        return FFBATCH_REFUSED;
    const FfBatchKey *k=&o->key;
    const FfBatchNode *a=&o->node[0], *b=&o->node[1];
    if (!ffbatch_session_eq(q->session,k->session) || k->serial<=q->serial ||
        !k->request || !k->source || !k->body || k->life<=q->body_life ||
        !k->target || k->target<q->latest.epoch ||
        (k->target==q->latest.epoch && !q->latest.snapshot) ||
        k->target<q->target || (k->target==q->target ?
            (k->source!=q->source || k->mode!=q->mode || k->slot!=q->slot) :
            k->source<=q->source) ||
        !((k->mode==FFBATCH_CUSTOM && k->slot>=1 && k->slot<=6) ||
          (k->mode==FFBATCH_CLEAR && !k->slot)) ||
        a->role!=FFBATCH_MAIN || b->role!=FFBATCH_AUX || !a->id || !b->id ||
        a->id==b->id || a->life<=q->node_life || b->life<=q->node_life ||
        a->life==b->life) return FFBATCH_REFUSED;
    for (uint32_t i=0; i<q->count; ++i) {
        const FfBatchRecord *live=&q->batches[ffbatch_pos(q,i)];
        if (live->uncertain || live->cancelled) return FFBATCH_REFUSED;
        const FfBatchOffer *old=&live->offer;
        if (old->key.body==k->body || old->node[0].id==a->id ||
            old->node[1].id==a->id || old->node[0].id==b->id ||
            old->node[1].id==b->id) return FFBATCH_REFUSED;
    }
    /* One atomic input record for both nodes. Empty slots alone are reused. */
    FfBatchRecord batch={0};
    batch.offer=*o;
    q->batches[ffbatch_pos(q,q->count)]=batch;
    ++q->count;
    q->clock=o->tick;
    q->serial=k->serial;
    q->body_life=k->life;
    q->node_life=a->life>b->life ? a->life : b->life;
    q->target=k->target;
    q->source=k->source;
    q->mode=k->mode;
    q->slot=k->slot;
    return FFBATCH_RECORDED;
}

static int ffbatch_publish(FfBatchQueue *q, FfBatchRecord *b, const FfBatchColor *p) {
    const FfBatchKey *k=&b->offer.key;
    if (b->published.snapshot || b->delivered || b->withdrawn ||
        p->epoch!=k->target || p->source!=k->source || !p->snapshot ||
        p->gamma_bank>1 || p->color_bank>1 || p->mode!=k->mode ||
        p->slot!=k->slot) return 0;
    if (p->epoch==q->latest.epoch) {
        if (!ffbatch_color_eq(p,&q->latest)) return 0;
    } else {
        if (q->latest.epoch==UINT32_MAX || p->epoch!=q->latest.epoch+1 ||
            p->snapshot<=q->latest.snapshot) return 0;
        q->latest=*p;
    }
    b->published=*p;
    return 1;
}

static int ffbatch_pinned(const FfBatchRecord *b, const FfBatchEvent *e) {
    return b->pin && b->pin==e->pin && !b->pin_ended &&
           ffbatch_color_eq(&b->published,&e->color);
}

static int ffbatch_for_node(uint32_t kind) {
    return (kind>=FFBATCH_ENTERED && kind<=FFBATCH_LEFT) ||
           kind==FFBATCH_WITHDRAWN || kind==FFBATCH_REPOOLED;
}

static int ffbatch_node_record(FfBatchRecord *b, const FfBatchEvent *e) {
    uint32_t role=e->node.role;
    if (role!=FFBATCH_MAIN && role!=FFBATCH_AUX) return 0;
    const FfBatchNode *n=&b->offer.node[role-1];
    if (n->id!=e->node.id || n->life!=e->node.life) return 0;
    uint32_t done=b->left|b->withdrawn;
    uint32_t before=role==FFBATCH_MAIN ? 0 : FFBATCH_MAIN;
    if (e->kind==FFBATCH_REPOOLED) {
        if (done!=(FFBATCH_MAIN|FFBATCH_AUX) || b->repooled!=before ||
            e->free_before==UINT32_MAX || e->free_after!=e->free_before+1 ||
            (before && e->free_before!=b->first_free)) return 0;
        if (!before) b->first_free=e->free_after;
        b->repooled|=role;
        return 1;
    }
    if (done!=before) return 0;
    if (e->kind==FFBATCH_WITHDRAWN) {
        if (!b->cancelled || (b->entered&role)) return 0;
        b->withdrawn|=role;
        return 1;
    }
    if (!b->delivered) return 0;
    if (e->kind==FFBATCH_ENTERED) {
        if (b->entered&role) return 0;
        b->entered|=role;
        return 1;
    }
    if (!(b->entered&role)) return 0;
    uint32_t known=(b->seen|b->skipped)&role;
    if (e->kind==FFBATCH_LEFT) {
        if (!known) b->unusable=1;
        b->left|=role;
        return 1;
    }
    if (known) return 0;
    if (e->kind==FFBATCH_NO_READ) {
        b->skipped|=role;
        if (role==FFBATCH_MAIN) b->unusable=1;
        return 1;
    }
    uint32_t expected=b->offer.key.mode==FFBATCH_CUSTOM ? FFBATCH_READ : FFBATCH_CLEARED;
    if (e->kind!=expected || !ffbatch_pinned(b,e)) return 0;
    b->seen|=role;
    return 1;
}

static enum FfBatchResult ffbatch_refuse(FfBatchRecord *b, uint32_t kind) {
    b->unusable=1;
    /* An unaccounted acquisition may outlive the two registered nodes. */
    if (kind==FFBATCH_ENTERED || kind==FFBATCH_PINNED || kind==FFBATCH_READ ||
        kind==FFBATCH_CLEARED) b->uncertain=1;
    return FFBATCH_REFUSED;
}

static enum FfBatchResult ffbatch_retire(FfBatchQueue *q, const FfBatchRecord *b) {
    enum FfBatchResult result=FFBATCH_RETIRED;
    if (!b->unusable && !b->cancelled && b->prepared && b->delivered &&
        b->published.snapshot && b->pin && (b->seen&FFBATCH_MAIN) &&
        b->left==(FFBATCH_MAIN|FFBATCH_AUX) &&
        (b->seen|b->skipped)==(FFBATCH_MAIN|FFBATCH_AUX))
        result=b->offer.key.mode==FFBATCH_CUSTOM ? FFBATCH_CUSTOM_REVIEWED : FFBATCH_CLEAR_REVIEWED;
    q->head=ffbatch_pos(q,1);
    --q->count;
    return result;
}

enum FfBatchResult ffbatch_accept(FfBatchQueue *q, const FfBatchEvent *e) {
    if (!q || !e) return FFBATCH_REFUSED;
    FfBatchRecord *b=0;
    for (uint32_t i=0; i<q->count; ++i) {
        FfBatchRecord *p=&q->batches[ffbatch_pos(q,i)];
        if (ffbatch_key_eq(&p->offer.key,&e->key)) { b=p; break; }
    }
    if (!b) return FFBATCH_REFUSED; /* Foreign or already retired. */
    uint32_t kind=e->kind;
    int per_node=ffbatch_for_node(kind);
    int owns_color=kind==FFBATCH_PINNED || kind==FFBATCH_READ ||
                   kind==FFBATCH_CLEARED || kind==FFBATCH_UNPINNED;
    if (e->tick<q->clock ||
        (b!=&q->batches[q->head] && kind!=FFBATCH_PREPARED && kind!=FFBATCH_PREP_FAILED &&
         kind!=FFBATCH_PUBLISHED && kind!=FFBATCH_PINNED && kind!=FFBATCH_CANCEL) ||
        (!per_node && (e->node.role || e->node.id || e->node.life)) ||
        (!owns_color && e->pin) ||
        (!owns_color && kind!=FFBATCH_PUBLISHED && !ffbatch_color_eq(&e->color,&(FfBatchColor){0})) ||
        (kind!=FFBATCH_REPOOLED && (e->free_before || e->free_after)))
        return ffbatch_refuse(b,kind);
    int ok=0;
    if (per_node) {
        ok=ffbatch_node_record(b,e);
    } else switch (kind) {
    case FFBATCH_PREPARED:
        if (!b->prepared && !b->delivered && !b->withdrawn && !b->unusable)
            b->prepared=ok=1;
        break;
    case FFBATCH_PREP_FAILED:
        b->unusable=ok=1;
        break;
    case FFBATCH_PUBLISHED:
        ok=ffbatch_publish(q,b,&e->color);
        break;
    case FFBATCH_PINNED:
        if (!b->delivered && !b->withdrawn && !b->pin && e->pin>q->pin &&
            b->published.snapshot && ffbatch_color_eq(&b->published,&e->color) &&
            ffbatch_color_eq(&q->latest,&e->color)) {
            b->pin=q->pin=e->pin;
            ok=1;
        }
        break;
    case FFBATCH_DELIVERED:
        if (!b->delivered && !b->withdrawn) {
            if (!b->prepared || !b->published.snapshot || !b->pin)
                b->unusable=1;
            b->delivered=ok=1;
        }
        break;
    case FFBATCH_CANCEL:
        b->unusable=b->cancelled=ok=1;
        break;
    case FFBATCH_UNPINNED:
    case FFBATCH_NO_PIN:
        if (b->repooled==(FFBATCH_MAIN|FFBATCH_AUX) && !b->pin_ended &&
            (kind==FFBATCH_UNPINNED ? ffbatch_pinned(b,e) : !b->pin && b->unusable))
            b->pin_ended=ok=1;
        break;
    case FFBATCH_BODY_RETURNED:
        if (!b->pin_ended || b->uncertain) break;
        q->clock=e->tick;
        return ffbatch_retire(q,b);
    }
    if (!ok) return ffbatch_refuse(b,kind);
    q->clock=e->tick;
    return b->unusable ? FFBATCH_CLEANUP_ONLY : FFBATCH_RECORDED;
}

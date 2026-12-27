/* One owner, one prepared R2 pair, one exact set of admitted uses. This
 * module is independent of the test mailbox and contains no platform I/O. */
#include "firstframe_output.h"
#include <string.h>

enum { BUSY=1, MAIN, AUX, ACTIVE, RETIRED };
enum { TABLE_BYTES=CR_WORDS*sizeof(CRWord), TABLE_AT=FFQ_SIZE-TABLE_BYTES };
_Static_assert(TABLE_AT==7904 && TABLE_BYTES==1620 && sizeof(FfqJob)==112,
               "v8r2 application layout");

static int fresh(const void *v, size_t n) {
    const unsigned char *p=v;
    for (size_t i=0;i<n;i++) if (p[i]) return 0;
    return 1;
}

/* Local storage must not alias the queue, owner, reference or other reader. */
static int apart(const void *x,size_t n,const void *y,size_t m) {
    uintptr_t a=(uintptr_t)x, b=(uintptr_t)y;
    return a>=b ? a-b>=m : b-a>=n;
}

int ffo_stop(FfOutput *d) {
    if (d) {
        d->phase=RETIRED;
        ffb_stop(&d->budget);
    }
    return FFO_STOP;
}

static int custom(const FfOutput *d) {
    return d->job.color.mode==FFBATCH_CUSTOM;
}

static int valid_bytes(const FfOutput *d,const unsigned char *p) {
    if (!p) return 0;
    return custom(d) ? !memcmp(p,d->expected,FFQ_SIZE) : fresh(p,FFQ_SIZE);
}

static int owned(const FfOutput *d,int allow_poll) {
    const FfQueue *q=d->q;
    return q && q->state==FFQ_OK && !q->active && !q->copied &&
           q->log.pin==d->pin && d->pin &&
           (allow_poll ? q->log.clock>=d->clock : q->log.clock==d->clock) &&
           !memcmp(&q->log.session,&d->job.offer.key.session,sizeof q->log.session) &&
           !memcmp(&q->log.latest,&d->job.color,sizeof q->log.latest) &&
           valid_bytes(d,q->data);
}

static int advance(FfOutput *d,uint32_t now) {
    if (!now || now<d->clock || now>=d->job.deadline ||
        !owned(d,1) || now<d->q->log.clock) return 0;
    d->clock=now;
    return ffq_tick(d->q,now)==FFQ_OK;
}

static int awaiting(const FfOutput *d,unsigned previous) {
    FfBatchRecord b;
    const FfQueue *q=d->q;
    return owned(d,1) && q->log.count==1 && q->log.head<FFBATCH_CAPACITY &&
        q->deadlines[q->log.head]==d->job.deadline &&
        ffbatch_peek(&q->log,&b) && b.pin==d->pin && b.prepared &&
        !b.cancelled && !b.pin_ended && !b.uncertain && !b.unusable &&
        b.entered==previous && b.left==previous && b.seen==previous &&
        !memcmp(&b.offer,&d->job.offer,sizeof b.offer) &&
        !memcmp(&b.published,&d->job.color,sizeof b.published);
}

int ffo_open(FfOutput *d,FfQueue *q,const FfqJob *j,uint32_t now,
             uint32_t format,uint32_t revision,const unsigned char *expected,
             uint32_t n,const CRWord plan[CR_CHANNELS],const volatile FFCPort *port) {
    if (!d || !q || !j || !fresh(d,sizeof *d) || format!=8 || revision!=2 ||
        !apart(d,sizeof *d,q,sizeof *q) || !apart(d,sizeof *d,j,sizeof *j))
        return ffo_stop(d);
    d->phase=BUSY;
    d->q=q;
    d->job=*j;
    d->pin=q->log.pin;
    d->clock=q->log.clock;
    d->expected=expected;
    if (custom(d)) {
        if (!expected || n!=FFQ_SIZE || !plan ||
            !apart(expected,n,d,sizeof *d) || !apart(expected,n,q,sizeof *q))
            return ffo_stop(d);
        unsigned uses=0;
        for (unsigned i=0;i<CR_CHANNELS;i++) {
            if (plan[i]>=UINT32_MAX-1 || plan[i]>UINT32_MAX-2-uses) return ffo_stop(d);
            uses+=plan[i];
            d->left[i]=plan[i];
        }
        if (!uses) return ffo_stop(d);
    } else if (j->color.mode!=FFBATCH_CLEAR || plan || port || expected || n) {
        return ffo_stop(d);
    }
    if (!awaiting(d,0) || !advance(d,now) ||
        (custom(d) && !ffb_open(&d->budget,format,revision,port)))
        return ffo_stop(d);
    d->phase=MAIN;
    return FFO_OK;
}

static int outputs(const FfOutput *d) {
    return owned(d,0) && !d->q->log.count && valid_bytes(d,d->out[0]) &&
           valid_bytes(d,d->out[1]) &&
           (!custom(d) || !memcmp(d->table,d->expected+TABLE_AT,TABLE_BYTES));
}

int ffo_read(FfOutput *d,uint32_t role,uint32_t now,unsigned char *out,uint32_t cap) {
    if (!d || (d->phase!=MAIN && d->phase!=AUX)) return ffo_stop(d);
    unsigned second=d->phase==AUX;
    if (role!=(second ? FFBATCH_AUX : FFBATCH_MAIN) || !out || cap<FFQ_SIZE ||
        !apart(out,FFQ_SIZE,d,sizeof *d) || !apart(out,FFQ_SIZE,d->q,sizeof *d->q) ||
        (custom(d) && !apart(out,FFQ_SIZE,d->expected,FFQ_SIZE)) ||
        (second && (!apart(out,FFQ_SIZE,d->out[0],FFQ_SIZE) || !valid_bytes(d,d->out[0]))) ||
        !awaiting(d,second ? FFBATCH_MAIN : 0) || !advance(d,now))
        return ffo_stop(d);
    d->phase=BUSY;
    FfqPass pass={0};
    if (ffq_take(d->q,now,&pass)!=FFQ_OK) return ffo_stop(d);
    int copied=pass.pin==d->pin &&
        !memcmp(&pass.key,&d->job.offer.key,sizeof pass.key) &&
        !memcmp(&pass.color,&d->job.color,sizeof pass.color) &&
        !memcmp(&pass.node,&d->job.offer.node[second],sizeof pass.node) &&
        ffq_copy(d->q,&pass,now,out,cap)==FFQ_OK && valid_bytes(d,out);
    int returned=ffq_return(d->q,&pass,now);
    if (!copied || returned!=(second ? (custom(d) ? FFQ_CUSTOM : FFQ_CLEARED) : FFQ_OK))
        return ffo_stop(d);
    d->out[second]=out;
    if (!second) {
        d->phase=AUX;
        return FFO_OK;
    }
    if (custom(d)) {
        /* Use the actual auxiliary copy after matching both independent reads.
         * The expected input can veto a send, never supply its payload. */
        memcpy(d->table,out+TABLE_AT,TABLE_BYTES);
        const FfBatchColor *c=&d->job.color;
        d->image=(FFCImage){c->epoch,c->slot,0,c->color_bank,d->table,c->snapshot};
        if (!ffb_publish(&d->budget,&d->image,d->left)) return ffo_stop(d);
    }
    if (!outputs(d)) return ffo_stop(d);
    d->phase=ACTIVE;
    return FFO_OK;
}

int ffo_send(FfOutput *d,uint32_t ch,uint32_t now,FfoWrite write,void *ctx) {
    if (!d || d->phase!=ACTIVE || !custom(d) || ch>=CR_CHANNELS || !d->left[ch] ||
        !write || !advance(d,now) || !outputs(d)) return ffo_stop(d);
    d->phase=BUSY;
    int path=ffb_begin(&d->budget,ch,1);
    if (d->phase!=BUSY || !outputs(d)) return ffo_stop(d);
    if (path==FFC_UPLOAD || path==FFC_ORIGINAL) {
        if (write(ctx,(unsigned)path,ch,d->table,TABLE_BYTES)!=1 ||
            d->phase!=BUSY || !outputs(d)) return ffo_stop(d);
    } else if (path!=FFC_PINNED) return ffo_stop(d);
    /* This one-shot delivery never retries, even on a known cancellation. */
    int done=ffb_finish(&d->budget,ch,&d->image,1);
    if (d->phase!=BUSY || !outputs(d) ||
        done!=(path==FFC_ORIGINAL ? FFC_ORIGINAL : FFC_CONSUMED)) return ffo_stop(d);
    --d->left[ch];
    d->phase=ACTIVE;
    return FFO_OK;
}

int ffo_finish(FfOutput *d,uint32_t now) {
    if (!d || d->phase!=ACTIVE || !advance(d,now) || !outputs(d)) return ffo_stop(d);
    for (unsigned i=0;i<CR_CHANNELS;i++) if (d->left[i]) return ffo_stop(d);
    int result=custom(d) ? FFO_DONE : FFO_CLEAR;
    ffo_stop(d);
    return result;
}

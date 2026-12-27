#include "firstframe_budget.h"

/* No driver, blocking I/O, dynamic allocation or receiver side effects
 * beyond those of the existing controller. No implicit reactivation. */
enum { FRESH, OPEN, READY, BUSY, WAIT, RETRY, DEAD };

static FFC *active(FFBudget *b) {
    return b->mode==FFB_DELEGATED ? &b->monitored : &b->ordinary;
}

int ffb_stop(FFBudget *b) {
    if (b) {
        b->phase=DEAD;
        b->mode=FFB_STOPPED;
        b->provider=0;
        ffc_stop(&b->monitored);
        ffc_stop(&b->ordinary);
    }
    return FFC_STOP;
}

int ffb_open(FFBudget *b,CRWord format,CRWord revision,const volatile FFCPort *port) {
    if (!b || b->phase!=FRESH) return ffb_stop(b);
    const unsigned char *raw=(const unsigned char *)b;
    for (unsigned i=0;i<sizeof *b;i++) if (raw[i]) return ffb_stop(b);
    b->phase=BUSY;
    b->mode=port?FFB_DELEGATED:FFB_ORDINARY;
    b->provider=port;
    if (!ffc_open(&b->ordinary,format,revision,0) ||
        (port && !ffc_open(&b->monitored,format,revision,port)) || b->phase!=BUSY)
        return ffb_stop(b);
    b->phase=OPEN;
    return 1;
}

int ffb_publish(FFBudget *b,const FFCImage *image,const CRWord plan[CR_CHANNELS]) {
    if (!b || (b->phase!=OPEN && b->phase!=READY)) return ffb_stop(b);
    b->phase=BUSY;
    if (b->mode==FFB_PAUSED) {
        ffc_stop(&b->monitored);
        b->provider=0;
        b->mode=FFB_CONTAINED;
    }
    /* The ordinary context tracks the same lease without a receiver.
     * Switching to it never repeats the completed original write. */
    if (!ffc_publish(&b->ordinary,image,0) ||
        (b->mode==FFB_DELEGATED && !ffc_publish(&b->monitored,image,plan)) ||
        b->phase!=BUSY) return ffb_stop(b);
    b->phase=READY;
    return 1;
}

int ffb_override(FFBudget *b,CRWord mask) {
    if (!b || b->phase!=READY) return ffb_stop(b);
    b->phase=BUSY;
    if (!ffc_override(active(b),mask) || b->phase!=BUSY) return ffb_stop(b);
    b->phase=READY;
    return 1;
}

/* RETRY is returned only after an acknowledged pre-consumption cancellation.
 * Preserve that exact identity across the one retry. This checks consistency
 * of the already verified barrier; the controller alone validates it. */
static int quiet(const FFBudget *b) {
    const FFC *f=&b->monitored;
    if (!b->provider || !f->client.serial || f->client.pending.use!=f->client.serial ||
        f->consumed>=f->client.serial || f->last_event!=b->fence_event ||
        f->binding.bank.reset!=b->fence_reset)
        return 0;
    for (unsigned i=0;i<CR_CHANNELS;i++)
        if (f->owner[i] || f->client.slots[i].active) return 0;
    return 1;
}

static int same_cancel(const FFBudget *b) {
    return b->mode==FFB_DELEGATED && b->monitored.client.serial==b->cancelled &&
           b->monitored.channel==b->channel && quiet(b);
}

int ffb_begin(FFBudget *b,CRWord channel,int current) {
    if (!b || (b->phase!=READY && b->phase!=RETRY)) return ffb_stop(b);
    int retry=b->phase==RETRY;
    if (retry && (channel!=b->channel || !same_cancel(b))) return ffb_stop(b);
    b->channel=channel;
    b->phase=BUSY;
    int path=ffc_begin(active(b),channel,current);
    if (b->phase!=BUSY || (path!=FFC_ORIGINAL && path!=FFC_UPLOAD && path!=FFC_PINNED))
        return ffb_stop(b);
    if (b->require_fresh && path==FFC_PINNED) return ffb_stop(b);
    if (retry) {
        if (path==FFC_PINNED) return ffb_stop(b);
        if (path==FFC_UPLOAD) {
            /* A monitored replacement has already been armed. Complete it
             * normally. Do not retire while it can still have an effect. */
            b->cancelled=0;
        } else if (!same_cancel(b)) return ffb_stop(b);
    }
    b->pending_path=(CRWord)path;
    b->phase=WAIT;
    return path;
}

static int unchanged(FFBudget *b) {
    if (!quiet(b) || b->confirmation_bytes>~0u-3*sizeof(CRWord)) return 0;
    const volatile FFCPort *p=b->provider;
    /* These samples may only veto the transition. They never grant reuse
     * or substitute for the cancellation receipt. Charge all three. */
    CRWord boot=p->bank.boot, reset=p->bank.reset, sequence=p->event_sequence;
    b->confirmation_bytes+=3*sizeof(CRWord);
    const FFCPort *v=&b->monitored.binding;
    return boot==v->bank.boot && reset==b->fence_reset && sequence==b->fence_event &&
        p->bank.format==v->bank.format && p->bank.revision==v->bank.revision &&
        p->bank.mode==v->bank.mode && p->bank.request==v->bank.request &&
        p->bank.completion==v->bank.completion && p->bank.read_held==v->bank.read_held &&
        p->fence==v->fence && p->terminal==v->terminal && b->phase==BUSY;
}

static int contain(FFBudget *b,const FFCImage *image) {
    if (!same_cancel(b) || b->ordinary.pinned!=image || !unchanged(b)) return 0;
    b->mode=FFB_PAUSED;
    if (!b->monitored.port || b->monitored.client.retired) {
        /* The underlying controller has already disabled the receiver. */
        b->mode=FFB_CONTAINED;
        b->provider=0;
        ffc_stop(&b->monitored);
    }
    b->cancelled=0;
    return 1;
}

int ffb_publish_checked(FFBudget *b,const FFCImage *image,const CRWord plan[CR_CHANNELS],
                        const volatile FFCPort *verified) {
    if (!b || b->phase!=READY || b->mode!=FFB_PAUSED || !verified ||
        b->provider!=verified || b->monitored.port!=verified || b->monitored.client.retired)
        return ffb_stop(b);
    b->phase=BUSY;
    if (!unchanged(b)) return ffb_stop(b);
    b->require_fresh=1;
    b->mode=FFB_DELEGATED;
    b->phase=READY;
    return ffb_publish(b,image,plan);
}

int ffb_finish(FFBudget *b,CRWord channel,const FFCImage *image,int current) {
    if (!b || b->phase!=WAIT || channel!=b->channel) return ffb_stop(b);
    b->phase=BUSY;
    int rc=ffc_finish(active(b),channel,image,current);
    if (b->phase!=BUSY) return ffb_stop(b);
    if (rc==FFC_RETRY) {
        if (b->pending_path!=FFC_PINNED || b->cancelled || b->mode!=FFB_DELEGATED)
            return ffb_stop(b);
        b->cancelled=b->monitored.client.serial;
        b->fence_reset=b->monitored.binding.bank.reset;
        b->fence_event=b->monitored.last_event;
        if (!same_cancel(b)) return ffb_stop(b);
        b->phase=RETRY;
        return FFC_RETRY;
    }
    if (rc==FFC_ORIGINAL) {
        if (b->pending_path!=FFC_ORIGINAL || (b->cancelled && !contain(b,image)))
            return ffb_stop(b);
    } else if (rc!=FFC_CONSUMED || b->pending_path==FFC_ORIGINAL || b->cancelled) {
        return ffb_stop(b);
    }
    if (rc==FFC_CONSUMED && b->pending_path==FFC_UPLOAD) b->require_fresh=0;
    b->phase=READY;
    return rc;
}

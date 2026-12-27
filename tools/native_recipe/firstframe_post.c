/* User-space colour mailbox model. Queue identities and interface functions
 * are bound by the test. Never submit an R2 record as an OEM imaging command.
 */
#include "firstframe_post.h"

_Static_assert(sizeof(FfKey)==24 && sizeof(FfNote)==40 && sizeof(FfState)==32 &&
               sizeof(Offer)==2688 && sizeof(FfReceiver)==2740 &&
               sizeof(FfEvent)==44, "wire and local ABI");

static int same_id(const Identity *x, const Identity *y) {
    return x->boot==y->boot && x->owner==y->owner && x->generation==y->generation;
}

static int same_key(const FfKey *x, const FfKey *y) {
    return same_id(&x->id,&y->id) && x->ticket==y->ticket &&
           x->serial==y->serial && x->marker==y->marker;
}

static int valid_key(const FfKey *k) {
    return k->id.boot && k->id.owner && k->id.generation && k->ticket &&
           k->serial && k->marker>=249 && k->marker<=254;
}

#ifdef HANDOFF_AP
_Static_assert(sizeof(FfAp)==40, "AP local layout");

static int valid_time(FfAp *a, const FfMailbox *m) {
    Word t=m->clock();
    if (!t || t<a->clock || t>=a->deadline) return 0;
    a->clock=t;
    return 1;
}

static Word deliver(FfAp *a, const FfMailbox *m, const Offer *o) {
    void *p=0;
    if (!o || o->tag!=0x324f4843u || o->length!=sizeof(*o) ||
        !same_id(&o->image.id,&a->local.key.id)) return FF_CLOSED;
    if (m->allocate(m->destination,&p,sizeof(*o),0) || !p)
        return p ? FF_UNCERTAIN : FF_CLOSED;
    m->source(p,m->local);
    for (Word i=0;i<sizeof(*o);i++) ((unsigned char *)p)[i]=((const unsigned char *)o)[i];
    a->local.offer_crc=o->crc;
    if (valid_time(a,m) && !m->post(m->destination,p)) {
        return valid_time(a,m) ? FF_SENT : FF_UNCERTAIN;
    }
    return m->release(m->destination,p) ? FF_UNCERTAIN : FF_CLOSED;
}

/* Time is checked again after each ownership transfer. Clock observations
 * never terminate a stuck SDK call. A concurrent poll cannot borrow a lease.
 * Use a new state only after both sides have actually quiesced. */
Word ff_poll(FfAp *a, const FfMailbox *m, const Offer *o, Word expected) {
    FfState *s=&a->local;
    Word prior=__atomic_load_n(&s->phase,__ATOMIC_ACQUIRE);
    if ((prior!=FF_WAIT && prior!=FF_SENT) ||
        !__atomic_compare_exchange_n(&s->phase,&prior,FF_OFFER,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    Word result=prior==FF_SENT ? FF_UNCERTAIN : FF_CLOSED;
    void *p=0;
    if (!valid_key(&s->key) || (prior==FF_WAIT && s->offer_crc) ||
        !m || !m->destination || !m->local || m->destination==m->local ||
        !m->allocate || !m->source || !m->post || !m->release ||
        !m->receive || !m->sender || !m->length || !m->clock ||
        !valid_time(a,m)) goto finish;
    if (m->receive(m->local,&p,0) || !p) {
        if (p) result=FF_UNCERTAIN;
        goto finish;
    }
    int matched=0;
    if (m->sender(p)==m->destination && m->length(p)==sizeof(FfNote)) {
        const FfNote *r=p;
        if (same_key(&s->key,&r->key)) {
            if (prior==FF_WAIT)
                matched=!expected && r->kind==FF_READY_R2 && !r->offer_crc &&
                        !r->epoch && r->capacity>=sizeof(Offer);
            else
                matched=!o && r->kind==FF_DONE_R2 && !r->capacity &&
                        expected==1 && r->epoch==expected && r->offer_crc==s->offer_crc;
        }
    }
    if (m->release(m->local,p)) result=FF_UNCERTAIN;
    else if (matched && valid_time(a,m))
        result=prior==FF_WAIT ? deliver(a,m,o) : FF_SOFTWARE;
finish:
    __atomic_store_n(&s->phase,result,__ATOMIC_RELEASE);
    return result;
}

#else
static Word end(FfReceiver *r, Word code) {
    r->local.phase=code;
    return code;
}

static void note(FfNote *out, const FfReceiver *r, Word kind, Word capacity, Word epoch) {
    out->key.id.boot=r->local.key.id.boot;
    out->key.id.owner=r->local.key.id.owner;
    out->key.id.generation=r->local.key.id.generation;
    out->key.ticket=r->local.key.ticket;
    out->key.serial=r->local.key.serial;
    out->key.marker=r->local.key.marker;
    out->kind=kind;
    out->capacity=capacity;
    out->offer_crc=r->local.offer_crc;
    out->epoch=epoch;
}

Word ff_step(FfReceiver *r, const FfEvent *e, const void *body,
             const Manifest *loaded, FfNote *out) {
    FfState *s=&r->local;
    const FfKey *k=&s->key;
    Word phase=s->phase;
    if (!same_key(k,&e->key) || phase>=FF_SOFTWARE) return 0;
    if (!e->now || e->now<r->clock || e->now>=r->deadline)
        return end(r,FF_CLOSED);
    r->clock=e->now;
    if (phase==FF_WAIT && e->op==FF_READY && !e->length && !body && out &&
        e->observed==6 && e->value>=sizeof(Offer) && !s->offer_crc &&
        valid_key(k) && !loaded &&
        same_id(&k->id,&r->reader.id)) {
        note(out,r,FF_READY_R2,e->value,0);
        return end(r,FF_READY);
    }
    if (phase==FF_READY && e->op==FF_OFFER && e->length==sizeof(Offer) &&
        !e->value && !e->observed && body && loaded &&
        ho_choose(&r->reader,&k->id,body,loaded)==SUCCESS) {
        s->offer_crc=((const Offer *)body)->crc;
        return end(r,FF_CHOSEN);
    }
    if (phase==FF_CHOSEN && e->op==FF_SELECTED && e->length==12 && body &&
        !loaded && e->value==1 && e->observed==k->marker) {
        const Word *p=body;
        if (p[0]==0x402f0005u && p[1]==k->serial && p[2]==k->marker)
            return end(r,FF_SELECTED);
    }
    if (phase==FF_SELECTED && e->op==FF_SOFTWARE && !e->length && !body &&
        out && e->value==1 && e->observed==e->value && loaded) {
        const unsigned char *a=(const unsigned char *)&r->reader.chosen;
        const unsigned char *b=(const unsigned char *)loaded;
        for (Word i=0;i<sizeof(*loaded);i++) if (a[i]!=b[i]) return end(r,FF_CLOSED);
        note(out,r,FF_DONE_R2,0,e->value);
        return end(r,FF_SOFTWARE);
    }
    return end(r,FF_CLOSED);
}
#endif

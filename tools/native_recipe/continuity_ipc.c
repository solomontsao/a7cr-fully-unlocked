/* Serialized CP admission for the existing colour command. No wait loop,
 * endpoint assumptions, hardware acknowledgments or OS cancellation.
 */
#include "continuity_ipc.h"

_Static_assert(sizeof(CiReceiver)==5456 && sizeof(CiEvent)==20, "Thumb state");
_Static_assert(__builtin_offsetof(CiReceiver,local)==44 &&
               __builtin_offsetof(CiReceiver,buffer)==2768, "borrowed records");

static Word close_session(CiReceiver *s, Word reason) {
    if (s->phase==CI_RX || s->phase==CI_TX) ct_stop(&s->local.wire);
    s->reason=reason;
    s->task=0;
    return s->phase=s->lease ? CI_DRAINING : CI_CLOSED;
}

static Word current(const CiReceiver *s, const CiEvent *ev) {
    return ev && ev->owner.boot==s->owner.boot && ev->owner.owner==s->owner.owner &&
           ev->owner.generation==s->owner.generation;
}

static Word active(const CiReceiver *s) {
    return s->phase>=CI_RX && s->phase<=CI_LOADING;
}

Word ci_begin(CiReceiver *s, const CiEvent *ev, Word budget) {
    if (s->phase!=CI_EMPTY) return CI_SPENT;
    if (!ev || ct_init(&s->local.wire,&ev->owner,ev->now,budget)!=CT_WAIT)
        return close_session(s,CI_PROTOCOL);
    s->owner=ev->owner;
    s->origin=ev->now;
    s->budget=budget;
    return s->phase=CI_RX;
}

Word ci_tick(CiReceiver *s, const CiEvent *ev) {
    if (!current(s,ev)) return CI_FOREIGN;
    if (!active(s)) return CI_SPENT;
    Word delta=ev->now-s->origin;
    if (delta>=s->budget || delta<s->elapsed) return close_session(s,CI_TIMEOUT);
    s->elapsed=delta;
    return s->phase;
}

Word ci_stop(CiReceiver *s, const CiEvent *ev) {
    if (!current(s,ev)) return CI_FOREIGN;
    if (!active(s)) return CI_SPENT;
    return close_session(s,CI_RESET);
}

Word ci_receive(CiReceiver *s, const CiEvent *ev, const unsigned char *frame, Word length) {
    Word p=ci_tick(s,ev);
    if (p==CI_TX) return close_session(s,CI_PROTOCOL);
    if (p!=CI_RX) return (p==CI_READY || p==CI_LOADING) ? CI_SPENT : p;
    ColourLink *wire=&s->local.wire;
    if (ct_in(wire,frame,length,ev->now)!=CT_SEND) return close_session(s,CI_PROTOCOL);
    Word expected=(s->ordinal+1==CT_PARTS) ? CT_READY : CT_WAIT;
    if (ct_out(wire,s->buffer.ack,CT_HEADER,ev->now)!=expected)
        return close_session(s,CI_PROTOCOL);
    s->lease=CI_ACK_LEASE;
    return s->phase=CI_TX;
}

/* Only completion releases a lease. Stop and expiry cannot free a buffer
 * owned by the out-of-line sender or loader, nor let it start the task.
 */
static Word release(CiReceiver *s, const CiEvent *ev, Word lease) {
    if (!current(s,ev) || ev->ordinal!=s->ordinal) return CI_FOREIGN;
    if (s->lease!=lease) return CI_SPENT;
    s->lease=CI_FREE;
    if (s->phase==CI_DRAINING) return s->phase=CI_CLOSED;
    return ci_tick(s,ev);
}

Word ci_sent(CiReceiver *s, const CiEvent *ev, Word accepted) {
    Word p=release(s,ev,CI_ACK_LEASE);
    if (p!=CI_TX) return p;
    if (accepted!=1) return close_session(s,CI_SEND_FAILED);
    if (++s->ordinal<CT_PARTS) return s->phase=CI_RX;
    if (ct_take(&s->local.wire,&s->buffer.offer,sizeof(Offer),ev->now)!=CT_TAKEN)
        return close_session(s,CI_PROTOCOL);
    return s->phase=CI_READY;
}

Word ci_claim(CiReceiver *s, const CiEvent *ev, const Manifest *frozen, void (*task)(void)) {
    Word p=ci_tick(s,ev);
    if (p!=CI_READY) return (p==CI_RX || p==CI_TX || p==CI_LOADING) ? CI_SPENT : p;
    /* ct_take completed and retired the wire. Reuse its storage only now.
     * ho_choose populates the entire chosen manifest on acceptance.
     */
    Reader *r=&s->local.reader;
    r->id=s->owner;
    r->decided=r->accepted=r->entered=0;
    if (!task || ho_choose(r,&s->owner,&s->buffer.offer,frozen)!=SUCCESS)
        return close_session(s,CI_MISMATCH);
    s->task=task;
    s->lease=CI_LOAD_LEASE;
    return s->phase=CI_LOADING;
}

Word ci_loaded(CiReceiver *s, const CiEvent *ev, const Manifest *loaded) {
    Word p=release(s,ev,CI_LOAD_LEASE);
    if (p!=CI_LOADING) return p;
    s->phase=CI_ENTERING;
    if (ho_enter(&s->local.reader,&s->owner,loaded,s->task)!=SUCCESS)
        return close_session(s,CI_MISMATCH);
    s->task=0;
    return s->phase=CI_RETURNED;
}

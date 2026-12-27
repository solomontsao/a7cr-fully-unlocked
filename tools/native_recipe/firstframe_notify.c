/* C11 desktop dispatcher. One lane represents the latest valid local time
 * and the exact phase. Pending notification and sender release compete on
 * this single word, so there is no independent check-then-clear window. */
#include "firstframe_notify.h"

typedef unsigned long long Lane;
_Static_assert(sizeof(Word) == 4 && sizeof(Lane) == 8, "clock and phase");
_Static_assert(__atomic_always_lock_free(8, 0), "lock-free host lane required");
enum { BINDING = 17 };

static Lane read_lane(const FfNotify *n)
{
    return __atomic_load_n(&n->lane, __ATOMIC_ACQUIRE);
}

static int replace(FfNotify *n, Lane *old, Word clock, Word phase)
{
    Lane next = ((Lane)clock << 32) | phase;
    return __atomic_compare_exchange_n(&n->lane, old, next, 0,
                                       __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

static int same_id(const Identity *a, const Identity *b)
{
    return a->boot == b->boot && a->owner == b->owner && a->generation == b->generation;
}

static int same_key(const FfKey *a, const FfKey *b)
{
    return same_id(&a->id, &b->id) && a->ticket == b->ticket &&
           a->serial == b->serial && a->marker == b->marker;
}

Word ff_notify_bind(FfNotify *n, const FfKey *k, const FfMailbox *m,
                    const Offer *o, Word deadline)
{
    Lane empty = 0;
    if (!n || !k || !m || !o || deadline < 2 || !k->id.boot || !k->id.owner ||
        !k->id.generation || !k->ticket || !k->serial || k->marker < 249 ||
        k->marker > 254 || !m->destination || !m->local || m->destination == m->local ||
        !m->clock || !m->post || !m->allocate || !m->source || !m->release ||
        !m->receive || !m->sender || !m->length || !same_id(&o->image.id, &k->id) ||
        o->length != sizeof(*o) || o->tag != 0x324f4843u ||
        !replace(n, &empty, 0, BINDING))
        return FFN_IGNORED;
    n->ap = (FfAp){ .local = { .key = *k }, .deadline = deadline };
    n->mail = m;
    n->offer = o;
    __atomic_store_n(&n->lane, FFN_IDLE, __ATOMIC_RELEASE);
    return FFN_IDLE;
}

static Lane lookup(const FfNotify *n, const FfKey *k)
{
    if (!n || !k)
        return 0;
    Lane state = read_lane(n);
    if (!state || (Word)state == BINDING || !same_key(k, &n->ap.local.key))
        return 0;
    return state;
}

Word ff_notify_status(const FfNotify *n, const FfKey *k)
{
    return (Word)lookup(n, k);
}

static int expired(const FfNotify *n, Lane state, Word now)
{
    return !now || now < (Word)(state >> 32) || now >= n->ap.deadline;
}

/* The original mailbox has no context argument. These two private proxies
 * are called only synchronously by ff_poll on the executing host thread.
 * Save and restore the previous owner for nested, unrelated channels. */
static _Thread_local FfNotify *current;

static Word checked_clock(void)
{
    FfNotify *n = current;
    if ((Word)read_lane(n) == FFN_DRAINING)
        return 0;
    Word t = n->mail->clock();
    Lane old = read_lane(n);
    for (;;) {
        if ((Word)old == FFN_DRAINING || expired(n, old, t))
            return 0;
        if (t == old >> 32 || replace(n, &old, t, (Word)old))
            return t;
    }
}

static int checked_post(Word destination, void *message)
{
    FfNotify *n = current;
    Lane old = read_lane(n);
    while ((Word)old == FFN_READING) {
        if (replace(n, &old, (Word)(old >> 32), FFN_POSTING))
            return n->mail->post(destination, message);
    }
    /* Revoked before admission. By the mailbox contract ownership has not
     * transferred. ff_poll is responsible for returning this allocation. */
    return -1;
}

static Word drive(FfNotify *n, int second)
{
    FfMailbox mailbox = *n->mail;
    mailbox.clock = checked_clock;
    mailbox.post = checked_post;
    for (;;) {
        FfNotify *previous = current;
        current = n;
        Word code = ff_poll(&n->ap, &mailbox, second ? 0 : n->offer, second);
        current = previous;
        Lane old = read_lane(n);
        for (;;) {
            Word phase = (Word)old, next = FF_UNCERTAIN;
            if (!second && code == FF_CLOSED)
                next = FF_CLOSED;
            else if (!second && code == FF_SENT && phase == FFN_POSTING)
                next = FF_SENT;
            else if (!second && code == FF_SENT && phase == FFN_PENDING)
                next = FFN_CONFIRMING;
            else if (second && code == FF_SOFTWARE && phase == FFN_CONFIRMING)
                next = FF_SOFTWARE;
            if (!replace(n, &old, (Word)(old >> 32), next))
                continue;
            if (next != FFN_CONFIRMING)
                return next;
            second = 1;
            break;
        }
    }
}

Word ff_notify_event(FfNotify *n, const FfKey *k, Word event, Word now)
{
    Lane old = lookup(n, k);
    if (event != FF_READY_R2 && event != FF_DONE_R2 &&
        event != FFN_TICK && event != FFN_CANCEL)
        return FFN_IGNORED;
    for (;;) {
        Word phase = (Word)old, when = (Word)(old >> 32), next;
        if (!phase || phase == FF_CLOSED || phase == FF_UNCERTAIN ||
            phase == FF_SOFTWARE || phase == FFN_DRAINING)
            return FFN_IGNORED;
        if ((event == FF_READY_R2 && phase != FFN_IDLE) ||
            (event == FF_DONE_R2 && (phase == FFN_PENDING || phase == FFN_CONFIRMING)))
            return FFN_IGNORED;
        if (event == FFN_CANCEL || expired(n, old, now) ||
            (event == FF_DONE_R2 && (phase == FFN_IDLE || phase == FFN_READING))) {
            next = phase == FFN_IDLE ? FF_CLOSED :
                   phase == FF_SENT ? FF_UNCERTAIN : FFN_DRAINING;
            if (replace(n, &old, when, next))
                return next;
            continue;
        }
        if (event == FFN_TICK) {
            if (when == now || replace(n, &old, now, phase))
                return phase;
            continue;
        }
        if (event == FF_READY_R2 && phase == FFN_IDLE)
            next = FFN_READING;
        else if (event == FF_DONE_R2 && phase == FFN_POSTING)
            next = FFN_PENDING;
        else if (event == FF_DONE_R2 && phase == FF_SENT)
            next = FFN_CONFIRMING;
        else
            return FFN_IGNORED;
        if (!replace(n, &old, now, next))
            continue;
        if (next == FFN_PENDING)
            return next;
        return drive(n, next == FFN_CONFIRMING);
    }
}

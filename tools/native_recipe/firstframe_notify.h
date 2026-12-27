/* One-shot host scheduler for the first R2 software publication.
 * No OS queue implementation or device binding. Never dispatch an imaging
 * command from these test messages. */
#ifndef FIRSTFRAME_NOTIFY_H
#define FIRSTFRAME_NOTIFY_H
#include "firstframe_post.h"

enum {
    FFN_IGNORED = 0, FFN_IDLE = 9, FFN_READING = 10, FFN_POSTING = 11,
    FFN_PENDING = 12, FFN_CONFIRMING = 13, FFN_DRAINING = 14,
    FFN_TICK = 15, FFN_CANCEL = 16
};

/* All fields private to the scheduler. In particular, ap.local.phase is a
 * transient result of ff_poll. The authoritative state is ff_notify_status.
 * Storage starts zeroed and cannot be reset for a second boot. */
typedef struct {
    FfAp ap;
    const FfMailbox *mail;
    const Offer *offer;
    unsigned long long lane;
} FfNotify;

/* Before exposing the actor, initialize a fresh key, dedicated queue and
 * immutable inputs. Retain all three for the entire callback lifetime, even
 * after cancellation. There is no implicit reset, transfer or SDK abort. */
Word ff_notify_bind(FfNotify *, const FfKey *, const FfMailbox *, const Offer *,
                    Word deadline);

/* READY_R2 and DONE_R2 are level notifications for committed local messages,
 * not acknowledgements. Coalescing requires at most one envelope of each
 * kind in this dedicated queue. The original ff_poll validates actual bytes.
 * Notifications carry the full identity and a current monotonic sample on
 * the same non-wrapping clock used by the mailbox. FFN_TICK and FFN_CANCEL
 * never call a service and may be issued by an independent controller.
 *
 * FFN_PENDING means the current sender owns the retry. FFN_DRAINING retains
 * that owner until its service returns. Only the winning call can report
 * FF_SOFTWARE, which means local application completion at epoch one.
 * A duplicate, stale key or call after a terminal state returns zero. */
Word ff_notify_event(FfNotify *, const FfKey *, Word event, Word now);

/* Observation only. This is neither a new receipt nor proof of thread exit.
 * Never use a terminal state to reclaim an ambiguous service lease. */
Word ff_notify_status(const FfNotify *, const FfKey *);
#endif

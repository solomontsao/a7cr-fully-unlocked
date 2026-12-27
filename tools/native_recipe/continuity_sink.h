/* Receiver-side event gate for the deferred R2 contract. No hardware bindings.
 *
 * One owner serializes all calls, including the terminal action, at the
 * receiver's *actual* loss/reset/consume boundary. It must independently
 * observe active-bank identities, each latch, loss, reset and request to
 * consume, in order, with a non-repeating boot ID. It must pin immutable
 * banks, cancel dependent work on any failure, and expire abandoned uses
 * even if the CPU stops. Never synthesize events from CPU upload success.
 *
 * Inputs are private, stable, bounded copies owned by that arbiter. No
 * callback may block, retain pointers or reenter. A returned status is
 * never a transferable permit. A device with only delayed notifications
 * cannot implement this interface. Use the original full uploads there.
 */
#ifndef CONTINUITY_SINK_H
#define CONTINUITY_SINK_H
#include "continuity_isp.h"

enum { CSINK_BOOT=1, CSINK_COMPLETE, CSINK_LOST, CSINK_RESET, CSINK_CONSUME };
enum { CSINK_OK=1, CSINK_EXPIRED=2 };
typedef struct {
    CRWord seq, kind;
    CRQuery claim;
    CRWord latched_by;
} CSinkEvent;

typedef struct { CRWord high, owner, active, sampled; } CSinkSlot;
typedef void (*CSinkAction)(void *context, CRQuery actual);
typedef struct {
    CRWord boot, reset, seq, serial, epoch, bank;
    CRWord now, ttl, deadline, phase;
    CRQuery pending;
    CSinkSlot slots[CR_CHANNELS];
    CSinkAction action;
    void *context;
} CSink;

/* Fresh zeroed storage only after prior requests and callbacks have drained.
 * BOOT and RESET contain only boot/reset, all other claim fields are zero.
 * Every event (including CONSUME) has the next consecutive receiver sequence.
 * LOST names the latched owner, or the current pre-latch request with active=0.
 * CONSUME names the fresh use and the OBSERVED live bank. The separate
 * latched_by is its original upload ID, zero for non-consume events.
 * Only CONSUME invokes action, synchronously INSIDE the serialized operation.
 * Time is receiver-owned, monotonic, nonwrapping. Deadline is exclusive.
 * tick returns CSINK_EXPIRED on cancellation, CSINK_OK otherwise, 0 on error.
 * The arbiter must run this explicit clock service even without CPU calls.
 * Process cancellation and quiesce the expired use before accepting another.
 * An operation discovering an unhandled deadline closes the session, so a
 * fresh success can never hide an old cancellation. A closed session still
 * requires external work to be drained before its storage is released. */
int csink_open(CSink *, CRWord format, CRWord revision, CRWord now, CRWord ttl,
               const CSinkEvent *, CRWord bytes, CSinkAction, void *context);
int csink_event(CSink *, CRWord now, const CSinkEvent *, CRWord bytes);
int csink_tick(CSink *, CRWord now);
int csink_stop(CSink *);

/* Bind one receiver to CISPPort via owner-specific, context-aware wrappers.
 * The read input must come from the actual pinned bank, not the CPU source.
 * Approve only after the final CPU check. A negative CPU decision or an
 * overriding full upload must cancel the outstanding use before proceeding. */
int csink_request(CSink *, CRWord now, const CRQuery *, CRReply *);
CRWord csink_completion(CSink *, CRWord now, CRDone *, CRWord capacity);
CRWord csink_read(CSink *, CRWord now, const CISPSample *, CRWord bytes,
                  CISPSample *, CRWord capacity);
int csink_approve(CSink *, CRWord now, const CRQuery *);
int csink_cancel(CSink *, CRWord now, const CRQuery *);
#endif

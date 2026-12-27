/* R2 CP receive and start coordinator. Application events only, no device ABI.
 * One serialized owner per fresh zeroed instance. All event buffers are
 * non-overlapping, stable and local. The platform supplies the boot identity,
 * monotonic time, transport, immutable files and loader. A peer reset must be
 * delivered as ci_stop. The owner must not discard a borrowed buffer until a
 * matching completion, even after a timeout. There is no reinitialization.
 */
#ifndef CONTINUITY_IPC_H
#define CONTINUITY_IPC_H
#include "colour_transport.h"

enum {
    CI_EMPTY, CI_RX, CI_TX, CI_READY, CI_LOADING, CI_ENTERING,
    CI_RETURNED, CI_DRAINING, CI_CLOSED, CI_FOREIGN, CI_SPENT
};
enum { CI_FREE, CI_ACK_LEASE, CI_LOAD_LEASE };
enum { CI_NONE, CI_PROTOCOL, CI_TIMEOUT, CI_RESET, CI_SEND_FAILED, CI_MISMATCH };

typedef struct {
    Identity owner;
    Word now, ordinal;
} CiEvent;

typedef struct {
    Word phase, lease, reason, ordinal;
    Identity owner;
    Word origin, elapsed, budget;
    void (*task)(void);
    union { ColourLink wire; Reader reader; } local;
    union { Offer offer; unsigned char ack[CT_HEADER]; } buffer;
} CiReceiver;

/* Each event is stamped by the local owner, independently of the wire.
 * now wraps modulo 2^32, budget is [1, 2^31). Poll at least once per
 * wrap. Neither reception nor loading renews the admission deadline.
 * A stale completion cannot return a different request's lease.
 */
Word ci_begin(CiReceiver *, const CiEvent *, Word budget);
Word ci_tick(CiReceiver *, const CiEvent *);
Word ci_stop(CiReceiver *, const CiEvent *);
/* CI_TX lends buffer.ack[32] to the sender. ci_sent must be called once
 * local use has ended, with that same ordinal. accepted=1 says only that
 * the local datagram was accepted. Loss after this remains possible.
 */
Word ci_receive(CiReceiver *, const CiEvent *, const unsigned char *, Word);
Word ci_sent(CiReceiver *, const CiEvent *, Word accepted);
/* CI_LOADING lends local.reader.chosen to a local asynchronous loader.
 * The loader must return ordinal CT_PARTS, and the actual loaded manifest
 * or NULL on failure. ci_loaded is the only caller of the captured task.
 * Admission ends at the synchronous enter decision. The caller must
 * serialize reset delivery through that decision. This is not a hardware
 * stop or an OS guarantee that a task or SDK operation has terminated.
 */
Word ci_claim(CiReceiver *, const CiEvent *, const Manifest *, void (*task)(void));
Word ci_loaded(CiReceiver *, const CiEvent *, const Manifest *);
#endif

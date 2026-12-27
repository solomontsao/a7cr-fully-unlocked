/* R2 application experiment. One serialized producer and one serialized
 * consumer per zeroed coherent object. No DMA, cache or notification ABI.
 * Only suitable when a pending update can be coalesced to the latest one.
 * Only the producer writes publish state and only the consumer writes
 * pin/seen/serial. Both roles must quiesce before the object is retired.
 * Start only on fresh, zeroed storage with a distinct supervisor identity.
 * Do not recycle storage, even after timeout, while either role is live.
 */
#ifndef CONTINUITY_SNAPSHOT_H
#define CONTINUITY_SNAPSHOT_H
typedef unsigned int SnapWord;
typedef struct { unsigned char bytes[48]; } SnapBody;
typedef struct {
    SnapWord session, latest, pin, seen, serial;
    SnapBody slot[3];
} SnapBox;
typedef struct {
    SnapWord session, stamp, serial;
    const SnapBody *view;
} SnapLease;
/* On SNAP_ROTATE quiesce both roles, preserve any pending body and any
 * unaccepted input, and resume only with fresh storage and a new identity.
 * A concurrent publish can still commit before the roles have quiesced.
 * snap_pending describes data, not the availability of a new serial. */
enum { SNAP_ROTATE=-3, SNAP_ERROR=-1, SNAP_RETRY=-2, SNAP_IDLE=0, SNAP_OK=1 };
int snap_start(SnapBox *, SnapWord session, SnapWord format, SnapWord revision);
/* The full input, including the three bytes not assigned by the observed
 * producer, must already be stable and private to the writer. No aliasing.
 * A successful publish makes the delivery condition pending. A wake is a
 * platform responsibility. No pointer or busy byte is imported from a queue. */
int snap_publish(SnapBox *, SnapWord session, const SnapBody *input);
/* Consumer calls only. Use a separate empty lease buffer for each request.
 * The returned view remains immutable until this exact lease is ended.
 * Never hold or dereference the view beyond snap_end. An aborted read
 * leaves delivery pending. Retrying never reuses the same lease identity. */
int snap_begin(SnapBox *, SnapWord session, SnapLease *);
int snap_end(SnapBox *, const SnapLease *, SnapWord consumed);
int snap_pending(const SnapBox *, SnapWord session);
#endif

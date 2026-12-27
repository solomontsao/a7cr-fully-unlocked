/* Desktop application fixture. One object per shared snapshot. */
#ifndef A7CR_FIRSTFRAME_STREAM_COPY_H
#define A7CR_FIRSTFRAME_STREAM_COPY_H
#include <stdint.h>
#include <stdatomic.h>

enum {
    STREAM_READER = 1, STREAM_WRITER = 2, STREAM_QUARANTINE = 3
};

struct stream_copy {
    uint32_t epoch;
    _Atomic uint32_t owner;
};

/* Initialize once before starting the workers. Epoch is supplied by the
 * lifecycle authority. Do not reuse an epoch or reset a live object. */
#define STREAM_COPY_INIT(epoch_) { (epoch_), 0 }

/* Zero means defer. A ticket is valid for one local completion only. */
uint64_t stream_try_copy(struct stream_copy *slot, uint32_t role);

/* verified=1 only after the callback and buffer access have ended.
 * Any other value leaves this object permanently quarantined.
 * Return 1 for retirement, -1 for quarantine and 0 for a stale ticket. */
int stream_end_copy(struct stream_copy *slot, uint64_t ticket, uint32_t verified);
#endif

/* Local, one-use colour startup state. The host creates this storage before
 * scheduling either participant. The identity is immutable and must not be
 * recycled, even after a deadline. No device cancellation API is assumed. */
#ifndef SD260_GUARD_H
#define SD260_GUARD_H

typedef unsigned int GuardWord;
typedef struct {
    GuardWord boot, owner, generation;
    GuardWord started, decision, returned;
    int status, bin_close;
} GuardState;

enum {
    GUARD_OPEN=0, GUARD_STOP_NEW=1,
    GUARD_STAGING=2, GUARD_STOP_STAGING=3,
    GUARD_FINAL=4, GUARD_STOP_DELIVERY=5, GUARD_CLAIMED=6,
    GUARD_EXPIRED=-203
};

extern __attribute__((visibility("hidden"))) GuardState sd260_guard_cell;
/* Returns 0 for wrong identity, 1 or 3 for an early stop request, 5 if
 * only delivery could be withheld, 6 if already claimed. Never waits for
 * SDK I/O. A stop request is not a report of cleanup or file contents. */
GuardWord sd260_guard_cancel(GuardWord boot, GuardWord owner, GuardWord generation);
/* Additional one-shot delivery condition. Does not validate a snapshot. */
GuardWord sd260_guard_claim(GuardWord boot, GuardWord owner, GuardWord generation);

#endif

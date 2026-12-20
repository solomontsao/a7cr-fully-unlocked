/* Embedded in the offline AArch64 worker assembled by sd260_guard.py. */
#if !defined(COLOUR_EMULATION) || !defined(A7CR_SD260)
#error "Only for the R2 application laboratory"
#endif
#include "sd260_guard.h"

_Static_assert(sizeof(GuardState)==32 && sizeof(GuardWord)==4, "guard layout");

static int guard_identity(GuardWord boot, GuardWord owner, GuardWord generation) {
    const GuardState *g=&sd260_guard_cell;
    return boot && owner && generation && g->boot==boot && g->owner==owner &&
           g->generation==generation;
}

/* Only the competing parties advance this monotonic decision word. There
 * is no spin waiting for the worker and there is no reset operation. */
static GuardWord guard_change(GuardWord from, GuardWord to) {
    __atomic_compare_exchange_n(&sd260_guard_cell.decision,&from,to,0,
                                __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
    return from;
}

GuardWord sd260_guard_cancel(GuardWord boot, GuardWord owner, GuardWord generation) {
    if (!guard_identity(boot,owner,generation)) return 0;
    GuardWord seen=guard_change(GUARD_OPEN,GUARD_STOP_NEW);
    if (seen==GUARD_OPEN) return GUARD_STOP_NEW;
    if (seen==GUARD_STAGING) {
        seen=guard_change(GUARD_STAGING,GUARD_STOP_STAGING);
        if (seen==GUARD_STAGING) return GUARD_STOP_STAGING;
    }
    if (seen==GUARD_FINAL) {
        seen=guard_change(GUARD_FINAL,GUARD_STOP_DELIVERY);
        if (seen==GUARD_FINAL) return GUARD_STOP_DELIVERY;
    }
    return seen;
}

GuardWord sd260_guard_claim(GuardWord boot, GuardWord owner, GuardWord generation) {
    const GuardState *g=&sd260_guard_cell;
    if (!guard_identity(boot,owner,generation) ||
        !__atomic_load_n(&g->returned,__ATOMIC_ACQUIRE) || g->status) return 0;
    return guard_change(GUARD_FINAL,GUARD_CLAIMED)==GUARD_FINAL;
}

static int guard_begin(void) {
    GuardState *g=&sd260_guard_cell;
    GuardWord zero=0;
    if (!__atomic_compare_exchange_n(&g->started,&zero,1,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    /* A missing identity still permits mandatory old-journal recovery. */
    g->status=0x7ffffffe;
    g->bin_close=0x7fffffff;
    return 1;
}

static int guard_reading(void) {
    const GuardState *g=&sd260_guard_cell;
    return g->boot && g->owner && g->generation &&
           __atomic_load_n(&g->decision,__ATOMIC_ACQUIRE)==GUARD_OPEN;
}

static int guard_staging(void) {
    return __atomic_load_n(&sd260_guard_cell.decision,__ATOMIC_ACQUIRE)==GUARD_STAGING;
}

static void guard_finish(int status) {
    sd260_guard_cell.status=status;
    __atomic_store_n(&sd260_guard_cell.returned,1,__ATOMIC_RELEASE);
}

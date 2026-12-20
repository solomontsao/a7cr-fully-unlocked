/* Application composition for the CPU laboratory only. All lab services,
 * lifetime, identity and storage are supplied by the host. This is not an
 * AP/CP transport or a device loader. Included after the guarded worker. */
#if !defined(COLOUR_EMULATION) || !defined(A7CR_SD260) || !defined(HANDOFF_AP)
#error "Only for the R2 application laboratory"
#endif
#include "colour_handoff.h"

struct CompactContext {
    Publisher publisher;
    Identity caller;
    Evidence evidence;
    Manifest reference;
    Offer offer;
    Word status;
};
_Static_assert(sizeof(struct CompactContext)==8448, "host context");

extern struct CompactContext *lab_acquire(void);
extern Word lab_capture(struct CompactContext *);

static void compact_stop(void) {
    sd260_guard_cancel(sd260_guard_cell.boot,sd260_guard_cell.owner,
                       sd260_guard_cell.generation);
}

__attribute__((section(".entry"))) void *a7cr_sync_entry(void *unused) {
    struct CompactContext *ctx=lab_acquire();
    if (!ctx || !guard_identity(ctx->caller.boot,ctx->caller.owner,ctx->caller.generation)) {
        compact_stop();
        if (ctx) ctx->status=DECLINED;
        /* No delivery context still requires old-journal recovery. */
        return guarded_callback(unused);
    }
    Word result=ho_run(&ctx->publisher,&ctx->caller,guarded_callback);
    if (result!=SUCCESS) {
        compact_stop();
        /* A repeated invocation is rejected by the worker's own latch. */
        guarded_callback(unused);
        return (void *)0;
    }
    const Evidence *proof=lab_capture(ctx)?&ctx->evidence:(const Evidence *)0;
    if (!sd260_guard_claim(ctx->caller.boot,ctx->caller.owner,ctx->caller.generation)) {
        ctx->status=DECLINED;
        return (void *)0;
    }
    ctx->status=ho_publish(&ctx->publisher,&ctx->caller,proof,&ctx->reference,&ctx->offer);
    return (void *)0;
}

/* Export the same function used by all transaction and recovery operations.
 * Keeping this entry in both builds permits a byte-for-byte path comparison. */
void sd260_compact_path(unsigned index,unsigned kind,char *out) {
    path_for(index,kind,out);
}

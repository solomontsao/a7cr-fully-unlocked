/* A single AArch64 ELF in the CPU lab. The factory queues this function
 * directly. The two host services deliberately have no device binding. */
#if !defined(COLOUR_EMULATION) || !defined(A7CR_SD260)
#error "Test-only R2 callback"
#endif
#include "../tools/native_recipe/colour_handoff.h"

struct ContextR2 {
    Publisher publisher;
    Identity caller;
    Evidence evidence;
    Manifest reference;
    Offer offer;
    Word status;
};
_Static_assert(sizeof(struct ContextR2)==8448, "lab storage");

extern struct ContextR2 *lab_acquire(void);
extern Word lab_capture(struct ContextR2 *);
extern void *colour_work(void *);

__attribute__((section(".entry"))) void *a7cr_sync_entry(void *unused) {
    (void)unused;
    struct ContextR2 *ctx = lab_acquire();
    if (!ctx) return (void *)0;
    Word rc = ho_run(&ctx->publisher, &ctx->caller, colour_work);
    if (rc != SUCCESS) return (void *)0;
    /* A failed capture closes the same one-shot latch as any other failure. */
    const Evidence *proof = lab_capture(ctx) ? &ctx->evidence : (const Evidence *)0;
    ctx->status = ho_publish(&ctx->publisher, &ctx->caller, proof,
                             &ctx->reference, &ctx->offer);
    return (void *)0;
}

/* Keep the historical worker source intact. Its old entry is second. */
#define a7cr_sync_entry colour_work
#include "../tools/sd_lut/runtime/sync_worker.c"

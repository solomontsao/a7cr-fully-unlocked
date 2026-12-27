/* Host application. Connect one already prepared, fully decoded v8r2 colour
 * pair to the existing receiver controller. No device or firmware ABI.
 *
 * Use one zeroed instance and one dedicated, serialized queue per run.
 * No reentry, concurrent mutation or further submissions. The validated
 * expected bytes, port, storage and reader outputs remain alive, distinct
 * and unchanged through the final result. Keep the batch clock running
 * under its owner. Forward ffq_tick is allowed between calls only, and the
 * next owner time must cover it. No ticking during a callback. A separate
 * supervisor must bound the callbacks. A local
 * stop cannot release an external hold or resolve an unreturned callback.
 *
 * Only supply a proven receiver. NULL means full native transfers on every
 * action. Plan counts are exact admitted uses, never evidence of completion.
 * The upload callback is synchronous. It returns exactly one on success and
 * loses access on return. It cannot authorize reuse. Any failure is terminal.
 * Application polling must never retry an operation with unknown outcome.
 */
#ifndef FIRSTFRAME_OUTPUT_H
#define FIRSTFRAME_OUTPUT_H
#include "firstframe_defer.h"
#include "firstframe_budget.h"

typedef int (*FfoWrite)(void *ctx, unsigned path, unsigned channel,
                        const CRWord *table, unsigned bytes);
enum { FFO_STOP=0, FFO_OK=1, FFO_DONE=2, FFO_CLEAR=3 };
typedef struct {
    FfQueue *q;
    FfqJob job;
    const unsigned char *expected;
    const unsigned char *out[2];
    CRWord left[CR_CHANNELS], phase, clock, pin;
    FFBudget budget;
    FFCImage image;
    CRWord table[CR_WORDS];
} FfOutput;

/* Require the sole head to be prepared, pinned and not yet entered.
 * CUSTOM requires the independent 9524 bytes and nonempty plan. CLEAR
 * requires NULL/0 reference, NULL plan and port. No table is sent for CLEAR.
 * 'now' on every call is owner time, with an exclusive job deadline. */
int ffo_open(FfOutput *, FfQueue *, const FfqJob *, uint32_t now,
             uint32_t format, uint32_t revision,
             const unsigned char *expected, uint32_t bytes,
             const CRWord plan[CR_CHANNELS], const volatile FFCPort *port);
/* First MAIN then AUX, each with a separate FFQ_SIZE output. Take, copy,
 * compare and return happen synchronously. Both reads must pass before use. */
int ffo_read(FfOutput *, uint32_t role, uint32_t now, unsigned char *, uint32_t capacity);
/* Only CUSTOM. One synchronous action on a channel with remaining demand.
 * Returns FFO_OK only for an exact confirmed transition. */
int ffo_send(FfOutput *, uint32_t channel, uint32_t now, FfoWrite write, void *ctx);
/* Single final observation. Clear means zero CPU outputs only. No hardware
 * receipt is implied. FFO_STOP results and any invalid calls end the attempt. */
int ffo_finish(FfOutput *, uint32_t now);  /* FFO_DONE, FFO_CLEAR or FFO_STOP */
int ffo_stop(FfOutput *);                 /* always FFO_STOP */
#endif

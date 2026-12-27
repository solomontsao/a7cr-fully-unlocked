/* Application queue for authored colour inputs, not a firmware or ISP ABI.
 * One serialized owner, including time and dispatch. A worker gets a token
 * and a private copy, never a live frame pointer. Its return is an independent
 * lifecycle event. Never discard a queue while a worker may still be running.
 * Call with distinct stable local objects. Use new zeroed storage and a fresh
 * session per open. Ticks and identity counters must not wrap.
 * Supply trusted owner time for every live operation. Explicit polls, busy
 * takes and attempts addressed to a queued key count as time observations.
 * Rejected submissions (including queue full), invalid copy buffers and
 * unknown tokens do not. The supervisor must independently call ffq_tick
 * through stalls and must never infer time or exit from an inbound message.
 */
#ifndef FIRSTFRAME_DEFER_H
#define FIRSTFRAME_DEFER_H
#include "firstframe_batch.h"

enum { FFQ_GAMMA, FFQ_MATRIX, FFQ_CC1, FFQ_LUT, FFQ_PARTS };
enum { FFQ_SIZE=7280+576+48+1620 };
enum { FFQ_INVALID=0, FFQ_OK=1, FFQ_WAIT=2, FFQ_HELD=3, FFQ_CLOSED=4,
       FFQ_CUSTOM=5, FFQ_CLEARED=6, FFQ_BROKEN=7 };

typedef struct {
    FfBatchOffer offer;
    FfBatchColor color;
    uint32_t deadline; /* Exclusive, nondecreasing across the live FIFO */
} FfqJob;

typedef struct {
    FfBatchKey key;
    FfBatchColor color;
    FfBatchNode node;
    uint32_t pin;
} FfqPass;

/* Opaque to callers. A single image covers the active pair. A later pair
 * for the exact same publication can bind it again only after rechecking all
 * bytes. No transfer or hardware work is omitted. */
typedef struct {
    FfBatchQueue log;
    FfBatchColor colors[FFBATCH_CAPACITY];
    uint32_t deadlines[FFBATCH_CAPACITY];
    uint32_t state, free_nodes, stage_mask, active, copied;
    unsigned char data[FFQ_SIZE];
} FfQueue;

int ffq_open(FfQueue *, FfBatchSession, uint32_t before, uint32_t format, uint32_t revision);
int ffq_submit(FfQueue *, const FfqJob *);
/* Submit exactly four separate stages for a new target, in any order.
 * A clear requires four explicit NULL/0 stages. A repeat of the same target
 * takes no stages. The serializer has independently decoded and checked both
 * inputs as strict v8 revision 2. Early publish returns WAIT. A contradictory
 * live event retires the session. Unknown keys are refused without credit. */
int ffq_stage(FfQueue *, const FfBatchKey *, const FfBatchColor *, uint32_t now,
              uint32_t part, const unsigned char *bytes, uint32_t length);
int ffq_publish(FfQueue *, const FfBatchKey *, const FfBatchColor *, uint32_t now,
                const unsigned char *independent, uint32_t length);
/* A real preparation failure is final, even before publication. A positive
 * check can only be taken after the verified same-generation publication.
 * This is a local software input, never derive it from a callback return. */
int ffq_prepare(FfQueue *, const FfBatchKey *, uint32_t now, uint32_t ready);
int ffq_take(FfQueue *, uint32_t now, FfqPass *);
/* A successful copy writes all 9524 bytes to private output, including zeros
 * for clear. No copy on WAIT or failure. A matching return without an actual
 * copy cancels the session. Results 5 and 6 concern this CPU delivery only. */
int ffq_copy(FfQueue *, const FfqPass *, uint32_t now, unsigned char *, uint32_t capacity);
int ffq_return(FfQueue *, const FfqPass *, uint32_t now);
/* HELD means keep ownership until an exact matching return, even on timeout.
 * CLOSED is terminal for this local queue. BROKEN requires isolation. */
int ffq_tick(FfQueue *, uint32_t now);
int ffq_abort(FfQueue *);
#endif

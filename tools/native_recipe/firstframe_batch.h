/* A single-threaded observer of complete host records. No I/O, release,
 * scheduling or device authorisation. Give each session its own zeroed queue. */
#ifndef FIRSTFRAME_BATCH_H
#define FIRSTFRAME_BATCH_H
#include <stdint.h>

enum { FFBATCH_CAPACITY=4, FFBATCH_MAIN=1, FFBATCH_AUX=2 };
enum FfBatchMode { FFBATCH_CUSTOM=1, FFBATCH_CLEAR };
enum FfBatchKind {
    FFBATCH_PREPARED=1, FFBATCH_PREP_FAILED, FFBATCH_PUBLISHED, FFBATCH_PINNED, FFBATCH_DELIVERED,
    FFBATCH_ENTERED, FFBATCH_READ, FFBATCH_CLEARED, FFBATCH_NO_READ, FFBATCH_LEFT, FFBATCH_CANCEL,
    FFBATCH_WITHDRAWN, FFBATCH_REPOOLED, FFBATCH_UNPINNED, FFBATCH_NO_PIN, FFBATCH_BODY_RETURNED
};
enum FfBatchResult {
    FFBATCH_REFUSED, FFBATCH_RECORDED, FFBATCH_CLEANUP_ONLY, FFBATCH_RETIRED,
    FFBATCH_CUSTOM_REVIEWED, FFBATCH_CLEAR_REVIEWED
};

/* serial and all life tokens are monotone host-issued identifiers.
 * Request, body and node labels can recur. No field is an address. */
typedef struct { uint32_t boot, owner, generation, queue; } FfBatchSession;
typedef struct {
    FfBatchSession session;
    uint32_t serial, request, source, target, body, life, mode, slot;
} FfBatchKey;
typedef struct { uint32_t role, id, life; } FfBatchNode;
typedef struct {
    FfBatchKey key;
    FfBatchNode node[2]; /* main, then auxiliary */
    uint32_t tick, published_before;
} FfBatchOffer;
typedef struct {
    uint32_t epoch, source, gamma_bank, color_bank, mode, slot, snapshot;
} FfBatchColor;
typedef struct {
    FfBatchKey key;
    uint32_t tick, kind;
    FfBatchNode node;        /* Required only for per-node observations. */
    FfBatchColor color;      /* Publication, pin, actual read/clear, unpin. */
    uint32_t pin;        /* Pin, actual read/clear, unpin. */
    uint32_t free_before, free_after; /* Per-node pool return proof. */
} FfBatchEvent;

/* Fields below are owned by the reducer. Observe a copy with ffbatch_peek().
 * An entered node remains live until LEFT, even after interruption. */
typedef struct {
    FfBatchOffer offer;
    FfBatchColor published;
    uint32_t pin, prepared, delivered, cancelled, unusable;
    uint32_t entered, seen, skipped, left, withdrawn, repooled;
    uint32_t first_free, pin_ended, uncertain;
} FfBatchRecord;
typedef struct {
    FfBatchSession session;
    uint32_t head, count, clock, serial, body_life, node_life, pin;
    uint32_t target, source, mode, slot;
    FfBatchColor latest; /* Publication order only. Never a read fallback. */
    FfBatchRecord batches[FFBATCH_CAPACITY];
} FfBatchQueue;

/* The initial epoch is context only. A later publication record is required.
 * All callbacks, returns and cancellation must name the original key.
 * REFUSED on a contradictory observation of a live key permanently removes
 * its eligibility. Cleanup still needs separate, correctly matched records.
 * REVIEWED classifies synthetic software evidence only. */
int ffbatch_open(FfBatchQueue *q, FfBatchSession session, uint32_t published_before);
enum FfBatchResult ffbatch_push(FfBatchQueue *q, const FfBatchOffer *offer);
enum FfBatchResult ffbatch_accept(FfBatchQueue *q, const FfBatchEvent *event);
int ffbatch_peek(const FfBatchQueue *q, FfBatchRecord *copy);
#endif

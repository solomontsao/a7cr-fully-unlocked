/* Serial host observer for immutable application samples. No live pointers,
 * device binding, queue writes, release, retry or publication entry point. */
#ifndef FIRSTFRAME_DRAIN_H
#define FIRSTFRAME_DRAIN_H
#include <stddef.h>
#include <stdint.h>

enum { FFD_WORDS=192, FFD_MAX_POLLS=64, FFD_NATIVE_CHANNELS=13 };

enum FfdBlocker {
    FFD_WORKERS       = 1u << 0,
    FFD_SOURCE_PARENT = 1u << 1,
    FFD_AUX_PENDING   = 1u << 2,
    FFD_AUX_RUNNING   = 1u << 3,
    FFD_TIMER_ARMED   = 1u << 4,
    FFD_TIMER_INSIDE  = 1u << 5,
    FFD_TIMER_PENDING = 1u << 6,
    FFD_TIMER_RUNNING = 1u << 7,
    FFD_TIMER_HELD    = 1u << 8,
    FFD_SOURCE_OWNED  = 1u << 9,
    FFD_EPOCH_ACTIVE  = 1u << 10,
    FFD_RECOVERY_JOB  = 1u << 11,
    FFD_COLLECTOR     = 1u << 12,
    FFD_FRAME_USERS   = 1u << 13,
    FFD_POST_QUEUE    = 1u << 14,
    FFD_LOCKED        = 1u << 15,
    FFD_NO_EXIT       = 1u << 16,
    FFD_CONFLICT      = 1u << 17
};

typedef struct {
    uint32_t blockers, serial, active_epoch, workers[2], workers_returned;
    uint32_t source_serial, source_lease, source_epoch, source_phase, pending_tick;
    uint32_t publication_lease, published_epoch, aux_pending, aux_running;
    uint32_t timer_lease, timer_serial, armed, inside, next, pending, running;
    uint32_t rejected, send_rejected, expired, returned;
    uint32_t targets[4]; /* Active timer slots by target type. Bit 0 is job 1. */
    uint32_t issued_types[4]; /* Historical slot types until this lease ends. */
} FfdReport;

/* The controller owns nonreusable session tokens. Source and recipe serials
 * may be different. Never derive a new identity from the sample alone. */
typedef struct { uint32_t boot, owner, generation, channel; } FfdSession;
typedef struct { FfdSession session; uint32_t epoch, source; } FfdKey;
typedef struct {
    FfdKey original;
    uint32_t sequence, captured_at;
    uint32_t before[FFD_WORDS], after[FFD_WORDS];
} FfdSample;

/* These observations cannot be derived from the 192 words. The host must
 * supply complete, independently acquired records in the original session.
 * No such physical binding is provided by this module. */
enum FfdWitness {
    FFD_REGISTRATION_CLOSED=1, FFD_OWNER_JOINED=2, FFD_QUEUE_DRAINED=4,
    FFD_STORAGE_VERIFIED=8, FFD_IRQ_STOPPED=16, FFD_VIDEO_DRAINED=32,
    FFD_ALL_WITNESSES=63
};
typedef struct {
    FfdKey original;
    uint32_t sequence, observed_at, witnesses, native_seen, native_busy;
    uint32_t sdk_requests, sdk_returns, users, joined, handles, closed;
    uint32_t pending_callbacks, active_video, outstanding_buffers, errors;
} FfdExit;

enum FfdState { FFD_EMPTY, FFD_WATCHING, FFD_ISOLATED, FFD_INVALID, FFD_REVIEWED };
enum FfdAction { FFD_NO_ACTION, FFD_OBSERVE_AGAIN, FFD_KEEP_ISOLATED, FFD_CONSIDER_FRESH };
typedef struct {
    FfdKey key;
    FfdReport last;
    uint32_t state, sequence, clock, deadline, remaining;
} FfdWatch;

/* describe() returns 1 when the layout can be read. Inspect blockers even
 * when that return is 1. Neither an idle sample nor a matched pair grants
 * release or publication. before/after equality alone cannot rule out ABA. */
int ffd_describe(const uint32_t *words, size_t count, FfdReport *out);
/* One zero-initialized watch, one serialized controller, positive monotone
 * ticks without wrap. The budget counts observations AFTER the first one. */
enum FfdAction ffd_begin(FfdWatch *, const FfdKey *, const FfdSample *,
                         uint32_t now, uint32_t deadline, uint32_t budget);
enum FfdAction ffd_poll(FfdWatch *, const FfdSample *, uint32_t now);
/* Event-driven only after isolation. No additional polling or I/O inside.
 * The only positive advice concerns a DIFFERENT, independently owned session.
 * The old watch remains terminal. Never reuse it or its associated resources. */
enum FfdAction ffd_review(FfdWatch *, const FfdSample *, const FfdExit *,
                          const FfdSession *fresh, uint32_t now);
#endif

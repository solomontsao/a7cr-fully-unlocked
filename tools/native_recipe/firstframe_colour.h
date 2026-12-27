/* One serialized R2 colour dispatcher. CPU work, a held bank and a
 * receiver-side consumption are three separate events. No hardware binding.
 *
 * A trusted port must be local to the receiver domain. It must expire its
 * own holds, cancel on loss and process reset independently of CPU progress.
 * Port callbacks are bounded and non-reentrant. The terminal performs the
 * consumption synchronously, under the receiver's loss/reset ordering.
 * Reports are diagnostic. No return value may be used as a future permit.
 */
#ifndef FIRSTFRAME_COLOUR_H
#define FIRSTFRAME_COLOUR_H
#include "continuity_isp.h"

enum {
    FFC_STOP=0,      /* Ambiguous. Quiesce both parties. Never retry a side effect. */
    FFC_ORIGINAL=1,  /* Original full upload and original lifetime, no reuse. */
    FFC_UPLOAD=2,    /* Armed. Submit a full table to the receiver. */
    FFC_PINNED=3,    /* Candidate only. Do not consume outside terminal. */
    FFC_CONSUMED=4,  /* The terminal already acted in its serialization domain. */
    FFC_RETRY=5      /* Cancelled before terminal. Begin once again on this channel. */
};

typedef struct {
    CRWord epoch, slot, strength, bank;
    const CRWord *table;  /* Pinned immutable R2 expansion throughout publication */
    CRWord lease;         /* Must be live until the serialized action returns. */
} FFCImage;

typedef struct {
    CRWord boot, before, after, sequence;
    CRWord issued, consumed, cancelled, outstanding;
} FFCBarrier;

typedef struct {
    CRQuery observed;
    CRWord sequence, latched_by;
} FFCEnd;

typedef CRWord (*FFCFence)(FFCBarrier *, CRWord);
typedef CRWord (*FFCTerminal)(const CRQuery *, FFCEnd *, CRWord);

typedef struct {
    CISPPort bank;
    FFCFence fence;
    FFCTerminal terminal;
    /* Receiver-owned, observed under its event ordering. Never copied
     * from terminal output. Delayed/noncoherent views are unsuitable. */
    CRWord event_sequence;
} FFCPort;

typedef struct {
    CISPState client;
    const volatile FFCPort *port;
    FFCPort binding;
    FFCImage image;
    const volatile FFCImage *pinned;
    CRWord phase, channel, path, retried, last_event, consumed, resets_without_saving;
    /* A plan counts admitted requests, zero means online/unknown. The
     * counts can only influence cost, never a grant or completion. */
    CRWord plan[CR_CHANNELS], seen[CR_CHANNELS], unpaid[CR_CHANNELS];
    CRWord owner[CR_CHANNELS];
} FFC;

/* Use fresh zeroed state per drained boot. Null port disables optimization.
 * A malformed port fails closed. Force native upload on an unknown provider. */
int ffc_open(FFC *, CRWord format, CRWord revision, const volatile FFCPort *);
/* Keep the supplied descriptor and its table alive through the last action
 * before the next publication or a fully drained stop. A changed or revoked
 * lease aborts. The owner must serialize access independently of these checks. */
int ffc_publish(FFC *, const FFCImage *, const CRWord planned[CR_CHANNELS]);
/* Report a native forced rebuild or external (e.g. photo) overwrite between
 * uses. Loss of an in-flight bank is the responsibility of the receiver. */
int ffc_override(FFC *, CRWord channel_mask);
int ffc_begin(FFC *, CRWord channel, int cpu_current);
/* Must follow begin. Supply the same descriptor by address and the checked
 * CPU status after upload (or immediately before entering terminal). The
 * original path returns FFC_ORIGINAL, never FFC_CONSUMED. */
int ffc_finish(FFC *, CRWord channel, const FFCImage *, int cpu_current);
int ffc_stop(FFC *);

#endif

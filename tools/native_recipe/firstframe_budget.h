/* Optional host-only recovery budget for the R2 colour controller.
 *
 * Use one fresh, zeroed object per independently drained receiver session.
 * Serialize all calls. The caller owns the image and its immutable lease,
 * and must keep the port alive throughout any outstanding callback.
 * Only a separately verified receiver may supply a non-null port. Pass
 * NULL for absent or unproven capabilities, including ordinary desktop use.
 *
 * This wrapper never creates or approves a receipt, never skips a required
 * readback, and never retries a side effect with unknown disposition. Its
 * optional policy switches to original writes only AFTER the
 * controller verifies cancellation, re-enters the same channel and completes
 * an original write. With ordinary ffb_publish calls this lasts for the
 * entire session. A separate opt-in on the very next publication can attempt
 * a fresh monitored upload. On a recovered receiver a permanent fallback may
 * cost more than the default controller.
 */
#ifndef FIRSTFRAME_BUDGET_H
#define FIRSTFRAME_BUDGET_H

#include "firstframe_colour.h"

enum {
    FFB_UNOPENED=0,
    FFB_ORDINARY=1,        /* No provider supplied. */
    FFB_DELEGATED=2,       /* Base controller retains all reuse decisions. */
    FFB_CONTAINED=3,       /* No provider used again by this session. */
    FFB_STOPPED=4,         /* Caller must resolve all external ownership. */
    FFB_PAUSED=5           /* Original writes through this entire publication. */
};

typedef struct {
    FFC monitored, ordinary;
    const volatile FFCPort *provider;
    CRWord mode, phase, channel, pending_path;
    CRWord cancelled, fence_reset, fence_event, confirmation_bytes, require_fresh;
} FFBudget;

/* Return 1 only on success. Unknown provider identity requires a NULL port.
 * Seeing a valid structure or a return value does not establish hardware
 * support. No open on a nonzero or previously stopped object is accepted. */
int ffb_open(FFBudget *, CRWord format, CRWord revision, const volatile FFCPort *);
int ffb_publish(FFBudget *, const FFCImage *, const CRWord plan[CR_CHANNELS]);
/* Call INSTEAD of ffb_publish only at the first publication following a
 * pause, and only if the same serialized receiver is independently known
 * to be healthy. A changed identity or event counter stops the session.
 * Passing the same port is not itself evidence. It never grants reuse.
 * A monitored hold requires a new, independently completed upload. */
int ffb_publish_checked(FFBudget *, const FFCImage *, const CRWord plan[CR_CHANNELS],
                        const volatile FFCPort *verified);
int ffb_override(FFBudget *, CRWord channel_mask);

/* Same action and lifetime contract as ffc_begin and ffc_finish. In
 * particular, PINNED is provisional. Do not use it outside the receiver.
 * On RETRY begin once on the same channel with the same descriptor.
 * STOP is final, including on short/late/ambiguous receiver callbacks. */
int ffb_begin(FFBudget *, CRWord channel, int cpu_current);
int ffb_finish(FFBudget *, CRWord channel, const FFCImage *, int cpu_current);

/* Local stop only. Not a proof of cancellation, reset or consumption. */
int ffb_stop(FFBudget *);

#endif

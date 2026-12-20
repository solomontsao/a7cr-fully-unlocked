/* Embedded colour application test. No platform loader or IPC is provided.
 * The local services are supplied by the caller, never by the message.
 * The loader returns a stable description of the actual loaded contents.
 */
#include "colour_handoff.h"

typedef struct {
    const Manifest *frozen;
    const Manifest *(*load)(const Manifest *);
    void (*start)(void);
} Services;

Word ho_preload(Reader *r, const Identity *caller, const Offer *message, const Services *svc) {
    /* Snapshot caller-owned service pointers before the decision. A
     * malformed service must also consume this boot's only opportunity. */
    Services local;
    if (!svc || !svc->load || !svc->start)
        return ho_choose(r,caller,(const Offer *)0,(const Manifest *)0);
    local = *svc;
    Word result = ho_choose(r,caller,message,local.frozen);
    if (result != SUCCESS) return result;
    const Manifest *loaded = local.load(&r->chosen);
    return ho_enter(r,caller,loaded,local.start);
}

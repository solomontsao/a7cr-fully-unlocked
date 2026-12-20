/* Single-owner application protocol for one immutable R2 offer per boot.
 * No OS calls, peer addresses, implicit timers or global state. The caller
 * serializes events and supplies a fresh zeroed state and local identity.
 */
#ifndef COLOUR_TRANSPORT_H
#define COLOUR_TRANSPORT_H
#include "colour_handoff.h"

enum {
    CT_EMPTY, CT_BIND, CT_SEND, CT_WAIT, CT_READY, CT_SENT, CT_TAKEN,
    CT_REJECTED, CT_TIMEOUT, CT_RESET, CT_SPENT
};
enum { CT_HEADER=32, CT_PAYLOAD=224, CT_PARTS=12, CT_FRAME=CT_HEADER+CT_PAYLOAD };

typedef struct {
    Identity id;
    Word start, elapsed, budget, phase, seq, offer_crc;
    Offer offer;
} ColourLink;

/* now is a local monotonic tick modulo 2^32. Budget must be in
 * [1, 2^31). No event extends it. Poll before the clock wraps again.
 * Provide complete, nonoverlapping buffers. Only valid transitions
 * write to the caller's buffers. CT_SPENT leaves prior outcomes intact.
 */
Word ct_init(ColourLink *, const Identity *, Word now, Word budget);
Word ct_tick(ColourLink *, Word now);
Word ct_stop(ColourLink *);
Word ct_in(ColourLink *, const unsigned char *datagram, Word size, Word now);
Word ct_out(ColourLink *, unsigned char *datagram, Word size, Word now);
#ifdef CT_AP
Word ct_bind(ColourLink *, const Offer *, Word size, Word now);
#else
Word ct_take(ColourLink *, Offer *, Word size, Word now);
#endif
#endif

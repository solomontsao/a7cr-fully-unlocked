/* One-boot colour exchange for desktop tests. No firmware transport binding.
 * All lengths are in bytes. Both endpoints are little endian. A fresh channel
 * must be acquired for each run. Never alias or share a local State object.
 */
#ifndef FIRSTFRAME_POST_H
#define FIRSTFRAME_POST_H
#include "colour_handoff.h"

enum {
    FF_WAIT=0, FF_READY=1, FF_OFFER=2, FF_CHOSEN=3,
    FF_SELECTED=4, FF_SOFTWARE=5, FF_CLOSED=6, FF_UNCERTAIN=7, FF_SENT=8,
    FF_READY_R2=0x32594452u, FF_DONE_R2=0x32474d49u
};

typedef struct {
    Identity id;
    Word ticket, serial, marker;
} FfKey;
typedef struct {
    FfKey key;
    Word kind, capacity, offer_crc, epoch;
} FfNote;
typedef struct {
    FfKey key;
    Word phase, offer_crc;
} FfState;
typedef struct {
    Word destination, local;
    int (*allocate)(Word, void **, Word, Word);
    void (*source)(void *, Word);
    int (*post)(Word, void *);
    int (*release)(Word, void *);
    int (*receive)(Word, void **, Word);
    Word (*sender)(void *);
    Word (*length)(void *);
    Word (*clock)(void);
} FfMailbox;

typedef struct {
    FfState local;
    Word clock, deadline;
} FfAp;

/* The owner binds the immutable function table to a separate test queue.
 * A nonzero post result means no transfer of ownership in this test ABI.
 * The owner serializes notifications. A nested poll that returns 0 has NOT
 * received the queued note. Defer it until the active call returns, then
 * check the phase before dispatching. A spurious wakeup fails shut.
 * Only the first publication (epoch 1) from a freshly reset session is in
 * scope. Confirm the source lease drained before submitting an observation.
 * Terminal states are local and never signify a confirmed hardware write.
 */
Word ff_poll(FfAp *, const FfMailbox *, const Offer *, Word expected);

typedef struct {
    FfState local;
    Reader reader;
    Word clock, deadline;
} FfReceiver;

/* One serialized actor per receiver. Events bound to a different boot never
 * modify this actor. Validly addressed refusals retire its only opportunity.
 * A hardware acknowledgement is explicitly outside this protocol.
 */
typedef struct {
    FfKey key;
    Word now, op, length, value, observed;
} FfEvent;

Word ff_step(FfReceiver *, const FfEvent *, const void *, const Manifest *, FfNote *);
#endif

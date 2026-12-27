/* Diagnostic only. Application processors never exchange pointers here.
 * A complete note describes the first sealed software bank at one instant.
 * It cannot unlock a queue or publish a frame, acknowledge ISP consumption,
 * authorize reuse, or complete the separate ff_poll protocol.
 */
#ifndef FIRSTFRAME_PROGRESS_H
#define FIRSTFRAME_PROGRESS_H
#include "firstframe_post.h"

enum { FF_BANK_R2 = 0x324b4e42u, FF_BANK_LOGGED = 9, FF_BANK_UNCERTAIN = 10, FF_BANK_EXPIRED = 11 };
enum { FF_R2_ACTIVATE = 4, FF_R2_RESET = 2, FF_LUT = 1620 };
typedef struct {
    FfKey key;
    /* While kind==0, epoch is the serialized actor's private time high-water
     * mark. Only FF_BANK_R2 is a message. FF_BANK_EXPIRED is terminal. */
    Word kind, offer_crc, epoch, action, bytes, bank_tag; /* Complementary tags */
} FfProgress;

/* The test owner pauses the interpreters and reads both guards, sealed
 * bytes and owning slot into non-overlapping workspace. The reference
 * expansion is computed independently. The matching guards are a diagnostic,
 * not a substitute for mutual exclusion on a running machine. */
typedef struct {
    Word before[192], after[192];
    Word owner_count, slot_epoch, has_payload;
    Word bank_source, video_source, sealed_source;
    Word expected_action;
    unsigned char sealed[FF_LUT], owned[FF_LUT], expected[FF_LUT];
} FfCapture;

Word ff_observe_bank(const FfReceiver *, const FfCapture *, Word, FfProgress *);
/* Keep one zero-initialized output with the serialized mailbox for its
 * entire lifetime. FF_BANK_UNCERTAIN poisons it. Retire this diagnostic
 * actor including its queue, do not reset or replace just its output. */
Word ff_read_progress(const FfAp *, const FfMailbox *, Word, FfProgress *);
#endif

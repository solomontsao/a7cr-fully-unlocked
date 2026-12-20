/* Application-only R2 handoff experiment. There is no device transport here.
 * The host supplies fresh identities and immutable storage for one boot.
 * The AP and CP have separate, zero-initialized local state. Only the offer
 * crosses the test transport, by value, in a complete little-endian buffer.
 * No address, OS synchronization primitive or timing assumption crosses it.
 */
#ifndef COLOUR_HANDOFF_H
#define COLOUR_HANDOFF_H

typedef unsigned int Word;
typedef struct { Word boot, owner, generation; } Identity;
typedef struct { Word length, digest[8]; } Item;
/* Source BIN, 68 languages in worker order, two icon banks, CP last.
 * The fixture computes the identities over frozen bytes at fixed indices.
 * They are equality checks, with no claim about physical provenance.
 */
typedef struct {
    Identity id;
    Word count, header[16], bin_crc;
    Item items[72];
} Manifest;

typedef struct {
    Word tag, length;
    Manifest image;
    Word crc;
} Offer;

typedef struct {
    Word fresh, handles, original_flags, final_flags;
    Word start[16], result[8], diagnostic[64];
    Manifest current;
} Evidence;

typedef struct {
    Identity id;
    Word invoked, returned, sealed;
} Publisher;

typedef struct {
    Identity id;
    Word decided, accepted, entered;
    Manifest chosen;
} Reader;

enum { WRONG_CALLER=0, SUCCESS=1, DECLINED=2, SPENT=3, PENDING=4 };

/* The owner binds the id before either local state can be used. It is
 * immutable until the entire boot is retired. The interfaces below use
 * typed, aligned input records owned by the caller, never raw wire pointers.
 */
Word ho_run(Publisher *, const Identity *, void *(*worker)(void *));
Word ho_publish(Publisher *, const Identity *, const Evidence *, const Manifest *, Offer *);
Word ho_choose(Reader *, const Identity *, const Offer *, const Manifest *);
Word ho_enter(Reader *, const Identity *, const Manifest *, void (*task)(void));

#endif

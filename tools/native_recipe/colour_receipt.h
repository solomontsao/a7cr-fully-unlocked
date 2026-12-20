/* Application-side R2 receiver contract. There is no physical provider.
 * Local state belongs to a single serialized colour dispatcher. Ports must
 * be initialized privately by the platform, never from a filter file.
 * The provider owns the reset source, completion sequence and active data.
 * All services must return in bounded time and keep responses immutable
 * until the caller returns. A positive hold binds this use through actual
 * consumption. A mutable sample alone cannot implement this interface.
 * A mode is fixed for the whole session. CR_OFF, any changed mode and
 * uncertain callbacks retire the instance. Initialize new storage only
 * after the old dispatcher and outstanding callbacks are finished.
 * Calls are serialized. Reentrant callback attempts retire the state. */
#ifndef COLOUR_RECEIPT_H
#define COLOUR_RECEIPT_H

typedef unsigned int CRWord;
enum { CR_OFF=0, CR_OBSERVE=1, CR_RESERVE=2, CR_ADAPTIVE=3 };
enum { CR_ARMED=1, CR_HELD=2, CR_COMPLETE=3 };
enum { CR_WORDS=405, CR_CHANNELS=4 };

typedef struct {
    CRWord boot, reset, use, epoch, channel, bank;
} CRUse;
typedef struct { CRUse id; CRWord active; } CRQuery;
typedef struct { CRQuery query; CRWord result; } CRReply;
typedef struct { CRUse id; CRWord active, result; } CRDone;

typedef struct {
    CRWord revision, mode, boot, reset;
    int (*request)(const CRQuery *, CRReply *);
    const CRDone *(*completion)(void);
    const CRWord *(*read)(void);
} CRPort;

typedef struct {
    CRWord epoch, bank, active, high, losses, seen;
} CRSlot;
typedef struct {
    CRWord boot, reset, serial, mode, retired, waiting;
    CRUse pending;
    CRSlot slots[CR_CHANNELS];
} CRState;

/* A port must use a new boot and fresh local storage for a new session.
 * Reaching the counter ceiling or going backwards retires this instance. */
int cr_begin(CRState *, const volatile CRPort *, CRWord, CRWord, CRWord, int);
int cr_finish(CRState *, const volatile CRPort *, CRWord, CRWord, CRWord, const CRWord *);
#endif

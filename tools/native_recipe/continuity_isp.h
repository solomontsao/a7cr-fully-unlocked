/* Optional R2 receiver contract. No platform provider is supplied.
 *
 * Each dispatcher owns zeroed storage for a single boot. All calls run
 * under the existing serialized CPU reader and its immutable snapshot.
 * Only the platform may supply the port. Its boot/reset witnesses, per-
 * channel completion numbers and held bank must come from the receiver,
 * independently of CPU writes, ACK state and any SD input.
 *
 * Every successful request either arms exactly one full upload or pins
 * that exact completed bank for this use. A hold guarantees immutable
 * contents through consumption, or cancels consumption on loss/reset.
 * read_held reads the pinned active bank, never staging or a CPU copy.
 * A denied local hold followed by a full upload supersedes the hold.
 * All services have bounded execution and never wait for this dispatcher.
 * completion and read_held copy into caller-owned bounded storage. They
 * return the number of bytes copied and lose all access before returning.
 * For DMA that requires synchronization and cache maintenance by the port.
 * Abandoned operations must expire on the provider without CPU action.
 */
#ifndef CONTINUITY_ISP_H
#define CONTINUITY_ISP_H
#include "colour_receipt.h"

/* A distinct mode prevents an eager-only provider being used for a
 * deferred read. A mode number alone cannot establish provider trust. */
enum { CISP_DEFERRED = 4, CISP_IDLE = 0, CISP_UPLOAD = 1, CISP_CALLBACK = 2 };
typedef struct {
    CRQuery query;
    CRWord words;
    CRWord data[CR_WORDS];
} CISPSample;
typedef int (*CISPRequest)(const CRQuery *, CRReply *);
typedef CRWord (*CISPCompletion)(CRDone *, CRWord);
typedef CRWord (*CISPRead)(CISPSample *, CRWord);
typedef struct {
    CRWord revision, mode, boot, reset;
    CISPRequest request;
    CISPCompletion completion;
    CISPRead read_held;
    CRWord format;
} CISPPort;
typedef struct {
    CRWord high, active, holds, misses;
} CISPSlot;
typedef struct {
    CRWord boot, reset, serial, epoch, retired, phase, bank;
    CRUse pending;
    const CRWord *source;
    CISPRequest request;
    CISPCompletion completion;
    CISPRead read_held;
    CISPSlot slots[CR_CHANNELS];
    CISPSample scratch;
} CISPState;

/* begin returns one only for a verified current-use hold. Zero always
 * means perform the original full transfer. finish never grants a hold. */
int cisp_begin(CISPState *, const volatile CISPPort *, CRWord epoch, CRWord channel,
             CRWord bank, const CRWord *source, int cpu_current);
int cisp_finish(CISPState *, const volatile CISPPort *, CRWord epoch, CRWord channel,
              CRWord bank, const CRWord *source);
int cisp_stop(CISPState *);
#endif

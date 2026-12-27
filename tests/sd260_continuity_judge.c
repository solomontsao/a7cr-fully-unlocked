/* Interpreter-only receiver adapter. The CP application validates both
 * sides of the optional receiver call. No ROM or platform IPC address.
 * The fast path is fail-closed even on a changed CPU receipt or callback. */
#ifndef R2_RECEIVER_LAB
#error "Receiver requires a verified independent service, fixture only"
#endif
#include "../tools/native_recipe/continuity_isp.h"
typedef unsigned int Word32;
typedef volatile Word32 Vol;
typedef Word32 (*CpuReuse)(Word32, Word32);
typedef Word32 (*CpuFinish)(Word32, Vol *, Vol *, Word32);
extern Word32 lab_choose(Word32, Word32, Word32);
extern void lab_end(Word32, Word32, Word32, Word32);

#define UPLOADS ((Vol *)LAB_ACK)
#define PUBLICATION ((Vol *)LAB_PUBLICATION)

static Word32 acquire(Vol *p) {
    return __atomic_load_n(p, __ATOMIC_ACQUIRE);
}

/* The regular CPU reuse check verifies the *destination* mask only.
 * An invalidation may have arrived while the independent port owned the
 * call. Verify the row, the session and this exact use again, after the
 * last call out. A real receiver must still cancel the use if reset or loss
 * occurs between the last observation and consumption. */
#define SESSION ((volatile CISPState *)LAB_STATE)
#define PORT ((const volatile CISPPort *)LAB_PORT)
static int still_held(Word32 epoch, Word32 payload, Word32 target, Word32 serial) {
    const volatile CISPState *s = SESSION;
    const volatile CRUse *id = &s->pending;
    Word32 ch = id->channel;
    if (ch >= CR_CHANNELS || !serial || serial == ~0u || s->phase != CISP_IDLE ||
        s->serial != serial || id->use != serial || s->epoch != epoch || id->epoch != epoch ||
        s->bank > 1 || s->bank != id->bank || payload != TEST_FIRST + s->bank * 1620u ||
        (Word32)s->source != payload || !s->boot || !s->reset || s->boot != id->boot ||
        s->reset != id->reset || !s->request || !s->completion || !s->read_held) return 0;
    const volatile CISPSlot *v = &s->slots[ch];
    Vol *r = UPLOADS + ch * 3;
    return v->active && v->active != ~0u && v->active == v->high &&
           v->holds && v->holds <= 2 && v->misses < 2 &&
           PORT->format == 8 && PORT->revision == 2 && PORT->mode == CISP_DEFERRED &&
           PORT->request == s->request && PORT->completion == s->completion &&
           PORT->read_held == s->read_held && r[1] == payload && r[2] == target &&
           acquire(PUBLICATION+13) == epoch && !acquire(UPLOADS+13) &&
           acquire(r) == epoch && !s->retired && PORT->boot == s->boot && PORT->reset == s->reset;
}

Word32 lab_reuse(Word32 descriptor, Word32 handle, CpuReuse reuse) {
    Word32 mask = reuse(descriptor, handle);
    if (!mask || (mask >> 31)) return 0;
    if (acquire(UPLOADS+13)) return mask;
    Word32 epoch = acquire(PUBLICATION+13);
    Word32 payload = ((Vol *)descriptor)[5], target = ((Vol *)handle)[1];
    Word32 next = SESSION->serial + 1u;
    if (lab_choose(epoch, payload, target)) {
        if (reuse(descriptor, handle) == mask &&
            ((Vol *)descriptor)[5] == payload && ((Vol *)handle)[1] == target &&
            still_held(epoch, payload, target, next)) return mask | 0x80000000u;
        cisp_stop((CISPState *)LAB_STATE);
    }
    return mask;
}

Word32 lab_finish(Word32 ticket, Vol *handle, Vol *packet, Word32 error, CpuFinish finish) {
    if (!ticket || ticket != acquire(UPLOADS+13)) return finish(ticket, handle, packet, error);
    Word32 valid = finish(ticket, handle, packet, error);
    if (!valid) {
        lab_end(0, acquire(PUBLICATION+13), 0, 0);
        return 0;
    }
    lab_end(valid, acquire(PUBLICATION+13), packet[1], handle[1]);
    return valid;
}

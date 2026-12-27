/* Active-bank readback is paid only by a channel with a genuine repeat.
 * This application policy is not connected to camera hardware. */
#include "continuity_isp.h"

typedef __UINTPTR_TYPE__ Address;
_Static_assert(sizeof(CRWord) == 4 && sizeof(CRQuery) == 28 &&
               sizeof(CRReply) == 32 && sizeof(CRDone) == 32 &&
               sizeof(CISPSample) == 1652 && CR_CHANNELS == 4 &&
               CR_WORDS == 405, "receipt ABI");

static int live(CRWord v) { return v && v < ~0u; }

int cisp_stop(CISPState *s) {
    if (s) {
        s->retired = 1;
        s->phase = CISP_IDLE;
        for (unsigned i = 0; i < CR_CHANNELS; i++) s->slots[i].active = 0;
    }
    return 0;
}

static int current(const CISPState *s, const volatile CISPPort *p) {
    return !s->retired && p && p->format == 8 && p->revision == 2 &&
           p->mode == CISP_DEFERRED && p->boot == s->boot && p->reset == s->reset &&
           p->request == s->request && p->completion == s->completion &&
           p->read_held == s->read_held;
}

static int same(const volatile CRUse *a, const CRUse *b) {
    return a->boot == b->boot && a->reset == b->reset && a->use == b->use &&
           a->epoch == b->epoch && a->channel == b->channel && a->bank == b->bank;
}

/* One successful hold with readback only breaks even on payload. Do not
 * erase a miss until a second hold on that same bank actually saves bytes.
 * The budget belongs to the publication, even across reset storms. */
static void miss(CISPSlot *v) {
    if (v->active && v->misses < 2) v->misses++;
    v->active = 0;
    v->holds = 0;
}

static void poison(CRUse *out, const CRUse *in) {
    out->boot = ~in->boot;
    out->reset = ~in->reset;
    out->use = ~in->use;
    out->epoch = ~in->epoch;
    out->channel = ~in->channel;
    out->bank = ~in->bank;
}

static int compare_held(CISPState *s, const volatile CISPPort *p, CRWord active) {
    CISPSample *sample = &s->scratch;
    poison(&sample->query.id, &s->pending);
    sample->query.active = ~active;
    sample->words = ~((CRWord)CR_WORDS);
    /* A short copy must fail even if a previous payload was identical,
     * or the omitted word was zero and the service misreports its size. */
    for (unsigned i = 0; i < CR_WORDS; i++) sample->data[i] = ~s->source[i];
    if (s->read_held(sample, sizeof(*sample)) != sizeof(*sample) ||
        !current(s, p) || !same(&sample->query.id, &s->pending) ||
        sample->query.active != active || sample->words != CR_WORDS) return 0;
    CRWord diff = 0;
    for (unsigned i = 0; i < CR_WORDS; i++) diff |= sample->data[i] ^ s->source[i];
    return !diff && current(s, p);
}

int cisp_begin(CISPState *s, const volatile CISPPort *p, CRWord epoch, CRWord ch,
             CRWord bank, const CRWord *source, int cpu_current) {
    if (!s || !p || s->retired || s->phase != CISP_IDLE || !live(epoch) ||
        ch >= CR_CHANNELS || bank > 1 || !source || ((Address)source & 3u) ||
        s->serial >= ~0u - 1 ||
        epoch < s->epoch || (s->epoch == epoch && (s->bank != bank || s->source != source)))
        return cisp_stop(s);

    if (!s->boot) {
        s->boot = p->boot;
        s->request = p->request;
        s->completion = p->completion;
        s->read_held = p->read_held;
        if (!live(s->boot) || !s->request || !s->completion || !s->read_held)
            return cisp_stop(s);
    }
    CRWord reset = p->reset;
    if (!live(reset) || reset < s->reset) return cisp_stop(s);
    if (s->reset != reset || s->epoch != epoch) {
        for (unsigned i = 0; i < CR_CHANNELS; i++) {
            CISPSlot *v = &s->slots[i];
            miss(v);
            if (s->reset != reset) v->high = 0;
            if (s->epoch != epoch) v->misses = 0;
        }
        s->reset = reset;
        s->epoch = epoch;
        s->bank = bank;
        s->source = source;
    }
    if (!current(s, p)) return cisp_stop(s);

    CISPSlot *v = &s->slots[ch];
    if (!cpu_current) miss(v);
    if (v->misses >= 2) {
        v->active = 0;
        return 0;
    }
    CRWord active = v->active;
    CRUse *id = &s->pending;
    id->boot = s->boot;
    id->reset = reset;
    id->use = ++s->serial;
    id->epoch = epoch;
    id->channel = ch;
    id->bank = bank;
    CRQuery q = {*id, active};
    /* A missing reply field must fail even for bank or channel zero. */
    CRReply reply;
    poison(&reply.query.id, id);
    reply.query.active = ~active;
    reply.result = ~0u;
    s->phase = CISP_CALLBACK;
    if (s->request(&q, &reply) != 1 || !current(s, p) ||
        !same(&q.id, id) || q.active != active || !same(&reply.query.id, id) ||
        reply.query.active != active) return cisp_stop(s);

    if (reply.result == CR_HELD) {
        if (!cpu_current || !live(active) || active != v->high ||
            (!v->holds && !compare_held(s, p, active)) || !current(s, p) ||
            reply.result != CR_HELD || !same(&reply.query.id, id) ||
            reply.query.active != active) return cisp_stop(s);
        if (v->holds < 2) v->holds++;
        if (v->holds == 2) v->misses = 0;
        s->phase = CISP_IDLE;
        return 1;
    }
    if (reply.result != CR_ARMED) return cisp_stop(s);
    miss(v);
    s->phase = CISP_UPLOAD;
    return 0;
}

int cisp_finish(CISPState *s, const volatile CISPPort *p, CRWord epoch, CRWord ch,
              CRWord bank, const CRWord *source) {
    if (!s || s->retired) return 0;
    if (s->phase == CISP_IDLE && source) return 0;
    CRUse *id = &s->pending;
    if (s->phase != CISP_UPLOAD || !current(s, p) || !source || source != s->source ||
        ch >= CR_CHANNELS || ch != id->channel || epoch != id->epoch ||
        bank != id->bank) return cisp_stop(s);
    s->phase = CISP_CALLBACK;
    CRDone done;
    poison(&done.id, id);
    done.active = 0;
    done.result = ~0u;
    if (s->completion(&done, sizeof(done)) != sizeof(done) ||
        !current(s, p) || !same(&done.id, id) || done.result != CR_COMPLETE)
        return cisp_stop(s);
    CISPSlot *v = &s->slots[ch];
    CRWord active = done.active;
    if (!live(active) || active <= v->high || !current(s, p))
        return cisp_stop(s);
    /* This is an unverified candidate. It cannot be used without a fresh
     * hold and the delayed full active-bank comparison in cisp_begin. */
    v->high = v->active = active;
    s->phase = CISP_IDLE;
    return 1;
}

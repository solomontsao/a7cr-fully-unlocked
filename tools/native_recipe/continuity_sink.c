#include "continuity_sink.h"

_Static_assert(sizeof(CSinkEvent) == 40 && sizeof(CRDone) == 32 &&
               sizeof(CISPSample) == 1652 && CR_WORDS == 405 && CR_CHANNELS == 4,
               "R2 receiver ABI");
enum { NEW, IDLE, ARMED, DONE, READY, HELD, GRANTED, DELIVERING, STOPPED };

static int live(CRWord x) { return x && x < ~0u; }
static int identity(const CRUse *a, const CRUse *b) {
    return a->boot == b->boot && a->reset == b->reset && a->use == b->use &&
           a->epoch == b->epoch && a->channel == b->channel && a->bank == b->bank;
}
static int matches(const CRQuery *a, const CRQuery *b) {
    return a && b && identity(&a->id, &b->id) && a->active == b->active;
}
static int control(const CRQuery *q) {
    return live(q->id.boot) && live(q->id.reset) && !q->id.use && !q->id.epoch &&
           !q->id.channel && !q->id.bank && !q->active;
}
static void invalidate(CSinkSlot *slot) {
    slot->active = slot->owner = slot->sampled = 0;
}
static void clear(CSink *s) {
    s->phase = IDLE;
    s->deadline = 0;
    s->pending = (CRQuery){0};
}
static void flush(CSink *s, int reset) {
    for (unsigned n=0; n<CR_CHANNELS; n++) {
        invalidate(&s->slots[n]);
        if (reset) s->slots[n].high = 0;
    }
    clear(s);
}

int csink_stop(CSink *s) {
    if (s) {
        flush(s, 0);
        s->phase = STOPPED;
        s->action = 0;
    }
    return 0;
}

int csink_open(CSink *s, CRWord format, CRWord revision, CRWord now, CRWord ttl,
               const CSinkEvent *e, CRWord bytes, CSinkAction action, void *context) {
    if (!s || s->phase != NEW || format != 8 || revision != 2 ||
        !e || bytes != sizeof(*e) || e->kind != CSINK_BOOT || e->seq != 1 ||
        e->latched_by || !control(&e->claim) || !action || !live(ttl) || now >= ~0u - ttl)
        return csink_stop(s);
    *s = (CSink){ .boot=e->claim.id.boot, .reset=e->claim.id.reset, .seq=1,
                  .now=now, .ttl=ttl, .phase=IDLE, .action=action, .context=context };
    return 1;
}

int csink_tick(CSink *s, CRWord now) {
    if (!s || s->phase < IDLE || s->phase >= DELIVERING || !s->action ||
        now < s->now || now == ~0u) return csink_stop(s);
    s->now = now;
    if (s->phase != IDLE && now >= s->deadline) {
        invalidate(&s->slots[s->pending.id.channel]);
        clear(s);
        return CSINK_EXPIRED;
    }
    return CSINK_OK;
}

int csink_request(CSink *s, CRWord now, const CRQuery *q, CRReply *out) {
    if (csink_tick(s, now) != CSINK_OK || s->phase != IDLE || !q || !out || now >= ~0u - s->ttl)
        return csink_stop(s);
    const CRUse *id = &q->id;
    if (id->boot != s->boot || id->reset != s->reset || !live(id->use) ||
        id->use != s->serial + 1 || !live(id->epoch) || id->epoch < s->epoch ||
        id->channel >= CR_CHANNELS || id->bank > 1 || q->active == ~0u ||
        (id->epoch == s->epoch && id->bank != s->bank)) return csink_stop(s);
    if (id->epoch != s->epoch) {
        if (q->active) return csink_stop(s);
        flush(s, 0);
        s->epoch = id->epoch;
        s->bank = id->bank;
    }
    CSinkSlot *v = &s->slots[id->channel];
    s->serial = id->use;
    s->deadline = now + s->ttl;
    s->pending = *q;
    out->query = *q;
    if (q->active && q->active == v->active) {
        s->phase = HELD;
        out->result = CR_HELD;
    } else {
        /* Unknown, lost or expired bank. Preserve the completion watermark. */
        invalidate(v);
        s->phase = ARMED;
        s->pending.active = 0;
        out->result = CR_ARMED;
    }
    return 1;
}

int csink_event(CSink *s, CRWord now, const CSinkEvent *e, CRWord bytes) {
    if (csink_tick(s, now) != CSINK_OK || !e || bytes != sizeof(*e) || !live(e->seq) ||
        e->seq != s->seq + 1 || e->claim.id.boot != s->boot ||
        (e->kind != CSINK_CONSUME && e->latched_by)) return csink_stop(s);
    s->seq = e->seq;
    const CRQuery *q = &e->claim;
    const CRUse *id = &q->id;
    if (e->kind == CSINK_RESET) {
        if (!control(q) || id->reset != s->reset + 1) return csink_stop(s);
        s->reset = id->reset;
        flush(s, 1);
        return 1;
    }
    if (id->reset != s->reset || id->channel >= CR_CHANNELS ||
        id->epoch != s->epoch || id->bank != s->bank) return csink_stop(s);
    CSinkSlot *v = &s->slots[id->channel];
    if (e->kind == CSINK_COMPLETE) {
        if (s->phase != ARMED || !identity(id, &s->pending.id) ||
            !live(q->active) || q->active <= v->high) return csink_stop(s);
        v->active = v->high = s->pending.active = q->active;
        v->owner = id->use;
        s->phase = DONE;
        return 1;
    }
    if (e->kind == CSINK_LOST) {
        if (q->active ? (q->active != v->active || id->use != v->owner)
                      : (s->phase != ARMED || !matches(q, &s->pending)))
            return csink_stop(s);
        invalidate(v);
        if (s->phase != IDLE && s->pending.id.channel == id->channel) clear(s);
        return 1;
    }
    if (e->kind != CSINK_CONSUME || s->phase != GRANTED || !matches(&s->pending, q) ||
        !live(q->active) || v->active != q->active || v->high != q->active ||
        !v->owner || v->owner > id->use || e->latched_by != v->owner)
        return csink_stop(s);

    /* No revocable permit escapes this call. The action itself must be the
     * synchronous consume operation in the receiver's serialization domain. */
    s->phase = DELIVERING;
    s->action(s->context, *q);
    if (s->phase != DELIVERING) return csink_stop(s);
    clear(s);
    return 1;
}

CRWord csink_completion(CSink *s, CRWord now, CRDone *out, CRWord capacity) {
    if (csink_tick(s, now) != CSINK_OK || s->phase != DONE || !out || capacity < sizeof(*out))
        return csink_stop(s);
    *out = (CRDone){s->pending.id, s->pending.active, CR_COMPLETE};
    s->phase = READY;
    return sizeof(*out);
}

CRWord csink_read(CSink *s, CRWord now, const CISPSample *sample, CRWord bytes,
                  CISPSample *out, CRWord capacity) {
    if (csink_tick(s, now) != CSINK_OK || s->phase != HELD || !sample || bytes != sizeof(*sample) ||
        !out || capacity < sizeof(*out) || sample->words != CR_WORDS ||
        !matches(&sample->query, &s->pending)) return csink_stop(s);
    CSinkSlot *v = &s->slots[s->pending.id.channel];
    if (v->sampled || sample->query.active != v->active) return csink_stop(s);
    *out = *sample;
    v->sampled = 1;
    return sizeof(*out);
}

int csink_approve(CSink *s, CRWord now, const CRQuery *q) {
    if (csink_tick(s, now) != CSINK_OK || (s->phase != READY && s->phase != HELD) ||
        !matches(q, &s->pending)) return csink_stop(s);
    const CSinkSlot *v = &s->slots[q->id.channel];
    if (!v->active || v->active != q->active || (s->phase == HELD && !v->sampled))
        return csink_stop(s);
    s->phase = GRANTED;
    return 1;
}

int csink_cancel(CSink *s, CRWord now, const CRQuery *q) {
    if (csink_tick(s, now) != CSINK_OK || s->phase == IDLE || !matches(q, &s->pending))
        return csink_stop(s);
    invalidate(&s->slots[q->id.channel]);
    clear(s);
    return 1;
}

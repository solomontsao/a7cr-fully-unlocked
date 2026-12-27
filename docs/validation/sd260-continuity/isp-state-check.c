/* Host-only, API-level replay of the unmodified deferred policy.
 * No image, device, real register, service address or camera I/O.
 * The software service owns separately copied tables, independent event
 * decisions and counters. It cannot establish hardware behavior. */
#include "../../../tools/native_recipe/continuity_isp.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#ifdef NDEBUG
#error "Run the state checks with assertions enabled"
#endif

enum { EVENTS = 6, LENGTH = 7, SAMPLE = 1, DONE, REPLY, BIT_CHANGE };
typedef struct {
    CRWord number, live, epoch, bank, checked, cpu_epoch;
    CRWord table[CR_WORDS];
} ModelBank;
typedef struct {
    CISPState state;
    CISPPort port;
    ModelBank banks[CR_CHANNELS];
    CRQuery last;
    unsigned armed, held, asked, sampled, issued, fault, cut;
    CRWord channel, epoch;
} Model;

static Model m;
static CRWord sources[LENGTH + 2][CR_WORDS];
static unsigned total, holds, uploads, reads, services;

static int receive(const CRQuery *q, CRReply *reply) {
    unsigned ch = q->id.channel;
    assert(!m.asked && ch == m.channel && ch < CR_CHANNELS);
    assert(q->id.bank == (m.epoch & 1) && q->id.epoch == m.epoch);
    assert(q->id.boot == m.port.boot && q->id.reset == m.port.reset);
    assert(q->id.use == ++m.issued);
    m.last = *q;
    m.asked = 1;
    ModelBank *b = &m.banks[ch];
    m.held = q->active && b->live && q->active == b->number &&
             q->id.bank == b->bank && q->id.epoch == b->epoch;
    m.armed = !m.held;
    CRReply actual = {*q, m.held ? CR_HELD : CR_ARMED};
    memcpy(reply, &actual, m.fault == REPLY ? m.cut : sizeof(actual));
    return 1;
}

static CRWord complete(CRDone *dest, CRWord bytes) {
    assert(bytes == sizeof(*dest) && m.armed && m.asked && !m.held);
    ModelBank *b = &m.banks[m.last.id.channel];
    assert(b->live && b->epoch == m.last.id.epoch);
    CRDone actual = {m.last.id, b->number, CR_COMPLETE};
    memcpy(dest, &actual, m.fault == DONE ? m.cut : sizeof(actual));
    return sizeof(actual);
}

static CRWord sample(CISPSample *dest, CRWord bytes) {
    assert(bytes == sizeof(*dest) && m.held && m.asked && !m.armed);
    ModelBank *b = &m.banks[m.last.id.channel];
    assert(b->live && b->number == m.last.active && !b->checked);
    CISPSample actual = {m.last, CR_WORDS, {0}};
    memcpy(actual.data, b->table, sizeof(actual.data));
    memcpy(dest, &actual, m.fault == SAMPLE ? m.cut : sizeof(actual));
    if (m.fault == BIT_CHANGE) ((unsigned char *)dest)[m.cut] ^= 1;
    if (!m.fault) b->checked = 1;
    m.sampled = 1;
    return sizeof(actual);
}

static void open_model(void) {
    memset(&m, 0, sizeof(m));
    m.port = (CISPPort){2, CISP_DEFERRED, 5, 1, receive, complete, sample, 8};
    m.epoch = 1;
}

static void step(unsigned event) {
    assert(event < EVENTS);
    switch (event) {
    case 0: break;
    case 1: m.banks[m.channel].live = 0; break;
    case 2: m.banks[m.channel].cpu_epoch = 0; break;
    case 3:
        m.port.reset++;
        for (unsigned i = 0; i < CR_CHANNELS; i++) {
            m.banks[i].number = 0;
            m.banks[i].live = 0;
        }
        break;
    case 4: m.epoch++; break;
    case 5: m.channel = (m.channel + 1) % CR_CHANNELS; break;
    }
    m.asked = m.armed = m.held = m.sampled = 0;
    ModelBank *b = &m.banks[m.channel];
    CRWord bank = m.epoch & 1;
    const CRWord *source = sources[m.epoch];
    int cpu_current = b->cpu_epoch == m.epoch;
    int reuse = cisp_begin(&m.state, &m.port, m.epoch, m.channel, bank, source, cpu_current);
    if (m.fault) {
        assert(!reuse);
    } else {
        total++;
        services += m.asked;
        reads += m.sampled;
    }
    if (reuse) {
        assert(cpu_current && m.asked && m.held && !m.armed && b->live && b->checked);
        assert(b->epoch == m.epoch && b->bank == bank && b->number == m.last.active);
        assert(!memcmp(b->table, source, sizeof(b->table)));
        holds++;
    } else {
        if (!m.fault) uploads++;
        /* A full replacement supersedes any declined or unusable hold. */
        b->number++;
        b->live = 1;
        b->checked = 0;
        b->bank = bank;
        b->epoch = b->cpu_epoch = m.epoch;
        memcpy(b->table, source, sizeof(b->table));
        int accepted = cisp_finish(&m.state, &m.port, m.epoch, m.channel, bank, source);
        if (!m.fault) assert(accepted == (int)m.armed);
        else assert(!accepted);
    }
    assert(m.state.phase == CISP_IDLE && m.state.retired == !!m.fault);
}

static void bad(unsigned fault, unsigned count) {
    open_model();
    if (fault != DONE) step(0);
    m.fault = fault;
    m.cut = count;
    step(0);
    if (fault == SAMPLE || fault == BIT_CHANGE) assert(m.sampled);
    if (fault == REPLY) assert(m.held);
    if (fault == DONE) assert(m.armed);
    assert(m.state.retired);
    unsigned prior = m.issued;
    assert(!cisp_begin(&m.state, &m.port, 1, 0, 1, sources[1], 1));
    assert(prior == m.issued);
}

int main(void) {
    /* Include zeros in every table and guarantee an epoch difference. */
    for (unsigned e = 1; e <= LENGTH + 1; e++)
        for (unsigned i = 0; i < CR_WORDS; i++)
            sources[e][i] = i % 3 ? e * 65537u + i : 0;

    unsigned sequences = 1;
    for (unsigned j = 0; j < LENGTH; j++) sequences *= EVENTS;
    for (unsigned code = 0; code < sequences; code++) {
        open_model();
        step(0);
        unsigned value = code;
        for (unsigned j = 0; j < LENGTH; j++, value /= EVENTS) step(value % EVENTS);
    }
    assert(total == sequences * (LENGTH + 1) && holds + uploads == total);
    unsigned valid_total = total, valid_uploads = uploads, valid_holds = holds;
    unsigned valid_samples = reads, valid_queries = services;
    for (unsigned i = 0; i < sizeof(CRReply); i++) bad(REPLY, i);
    for (unsigned i = 0; i < sizeof(CRDone); i++) bad(DONE, i);
    for (unsigned i = 0; i < sizeof(CISPSample); i++) {
        bad(SAMPLE, i);
        bad(BIT_CHANGE, i);
    }
    open_model();
    assert(!cisp_begin(&m.state, NULL, 1, 0, 1, sources[1], 1) && m.state.retired);
    printf("{\"sequences\":%u,\"uses\":%u,\"uploads\":%u,\"holds\":%u,"
           "\"queries\":%u,\"samples\":%u,\"short_reply\":%u,\"short_done\":%u,"
           "\"short_sample\":%u,\"sample_bit_change\":%u,\"hardware\":false,"
           "\"host_only\":true,\"camera_io\":false,\"primary_junit\":false}\n",
           sequences, valid_total, valid_uploads, valid_holds, valid_queries, valid_samples,
           (unsigned)sizeof(CRReply), (unsigned)sizeof(CRDone),
           (unsigned)sizeof(CISPSample), (unsigned)sizeof(CISPSample));
    return 0;
}

/* Standalone CISP client plus a different software receiver. Normalized
 * samples are generated independently at each side. Never inspect the
 * caller's upload, CPU receipts or CISPState to generate a receiver event. */
#ifdef NDEBUG
#error "Tests require assertions"
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#ifdef CSINK_THREADS
#include <pthread.h>
#endif
#include "../tools/native_recipe/continuity_sink.h"

enum { TTL = 50, LOSS, RESET, TIMEOUT, CANCEL };
typedef struct {
    CSink gate;
    CRWord clock, boot, reset, sequence, generation[4];
    CRQuery use, owners[4];
    CRWord active[4][CR_WORDS];
    unsigned reads, requests, completions, accepted;
    CRWord read_size, output_size, done_size, wrong_word;
    int wrong_id;
} Receiver;
static Receiver r;
static CISPPort port;
static CISPState cpu;
static CRWord source[2][CR_WORDS];
static unsigned boot_number;

static CRWord sample(CRWord epoch, unsigned i) {
    return ((epoch & 255u) << 16) | ((i & 255u) << 8) | ((i + epoch) & 255u);
}

static void actual_consume(void *p, CRQuery q) {
    Receiver *sink = p;
    unsigned ch = q.id.channel;
    assert(ch < CR_CHANNELS && q.id.boot == sink->boot && q.id.reset == sink->reset);
    const CRQuery *latched = &sink->owners[ch];
    assert(q.active && q.active == latched->active && q.id.epoch == latched->id.epoch);
    assert(q.id.bank == latched->id.bank && q.id.use >= latched->id.use);
    assert(!memcmp(&q, &sink->use, sizeof q));
    for (unsigned n=0; n<CR_WORDS; n++)
        assert(sink->active[ch][n] == sample(q.id.epoch, n));
    sink->accepted++;
}

static int ask(const CRQuery *q, CRReply *out) {
    r.requests++;
    if (!csink_request(&r.gate, r.clock, q, out)) return 0;
    r.use = *q;
    if (out->result == CR_ARMED) r.use.active = 0;
    else assert(out->result == CR_HELD && q->active &&
                q->active == r.owners[q->id.channel].active);
    return 1;
}
static CRWord done(CRDone *out, CRWord cap) {
    assert(cap == sizeof(*out));
    r.completions++;
    return csink_completion(&r.gate, r.clock, out, r.done_size);
}
static CRWord read_bank(CISPSample *out, CRWord cap) {
    assert(cap == sizeof(*out));
    CISPSample a = { .query=r.use, .words=CR_WORDS };
    assert(a.query.active == r.owners[r.use.id.channel].active);
    memcpy(a.data, r.active[r.use.id.channel], sizeof a.data);
    if (r.wrong_word < CR_WORDS) a.data[r.wrong_word] ^= 1;
    if (r.wrong_id) a.query.id.use--;
    r.reads++;
    return csink_read(&r.gate, r.clock, &a, r.read_size, out, r.output_size);
}

static CSinkEvent witness(unsigned kind, CRQuery q) {
    CRWord owner = kind == CSINK_CONSUME ? r.owners[q.id.channel].id.use : 0;
    return (CSinkEvent){++r.sequence, kind, q, owner};
}
static int event(CSinkEvent e) {
    return csink_event(&r.gate, r.clock, &e, sizeof e);
}
static void start(void) {
    memset(&cpu, 0, sizeof cpu);
    memset(&r, 0, sizeof r);
    r.boot = ++boot_number;
    r.reset = 5;
    r.clock = 10;
    r.read_size = r.output_size = sizeof(CISPSample);
    r.done_size = sizeof(CRDone);
    r.wrong_word = CR_WORDS;
    CSinkEvent e = witness(CSINK_BOOT, (CRQuery){.id={.boot=r.boot, .reset=r.reset}});
    assert(csink_open(&r.gate, 8, 2, r.clock, TTL, &e, sizeof e, actual_consume, &r));
    port = (CISPPort){2, CISP_DEFERRED, r.boot, r.reset, ask, done, read_bank, 8};
}
static int begin(unsigned epoch, unsigned ch, int current) {
    unsigned bank = (epoch - 1) & 1;
    for (unsigned i=0; i<CR_WORDS; i++) source[bank][i] = sample(epoch, i);
    return cisp_begin(&cpu, &port, epoch, ch, bank, source[bank], current);
}
static int finish(unsigned epoch, unsigned ch) {
    unsigned bank = (epoch - 1) & 1;
    return cisp_finish(&cpu, &port, epoch, ch, bank, source[bank]);
}
static CSinkEvent new_latch(void) {
    unsigned ch = r.use.id.channel;
    assert(!r.use.active);
    r.use.active = ++r.generation[ch];
    r.owners[ch] = r.use;
    for (unsigned i=0; i<CR_WORDS; i++) r.active[ch][i] = sample(r.use.id.epoch, i);
    return witness(CSINK_COMPLETE, r.use);
}
static int prepare(unsigned epoch, unsigned ch) {
    int held = begin(epoch, ch, 1);
    assert(!cpu.retired);
    if (!held) {
        assert(event(new_latch()));
        assert(finish(epoch, ch));
    }
    CRQuery approved = {cpu.pending, cpu.slots[ch].active};
    assert(csink_approve(&r.gate, r.clock, &approved));
    return held;
}
static int consume(void) {
    /* Observe the selected bank NOW. Do not echo an earlier approval or
     * use a CPU-cached active value as the terminal observation. */
    unsigned ch = r.use.id.channel;
    CRQuery physical = r.owners[ch];
    physical.id.use = r.requests;
    physical.id.boot = r.boot;
    physical.id.reset = r.reset;
    physical.id.channel = ch;
    return event(witness(CSINK_CONSUME, physical));
}

static void lose(unsigned ch) {
    assert(r.owners[ch].active);
    CSinkEvent e = witness(CSINK_LOST, r.owners[ch]);
    memset(&r.owners[ch], 0, sizeof r.owners[ch]);
    memset(r.active[ch], 0, sizeof r.active[ch]);
    assert(event(e));
}
static void invalidate(unsigned fault) {
    unsigned ch = r.use.id.channel;
    if (fault == LOSS) {
        lose(ch);
    } else if (fault == RESET) {
        ++r.reset;
        memset(r.owners, 0, sizeof r.owners);
        memset(r.active, 0, sizeof r.active);
        memset(r.generation, 0, sizeof r.generation);
        assert(event(witness(CSINK_RESET, (CRQuery){.id={.boot=r.boot,.reset=r.reset}})));
        port.reset = r.reset;
    } else if (fault == TIMEOUT) {
        r.clock += TTL;
        assert(csink_tick(&r.gate, r.clock));
    } else {
        assert(fault == CANCEL);
        assert(csink_cancel(&r.gate, r.clock, &r.use));
    }
}

/* The first four different channels and 13 repeats mirror the existing
 * pressure trace. These are new software samples, not the CP trace. */
static void workload(const char *name, unsigned fault, int when) {
    start();
    unsigned mask=0;
    for (unsigned n=1; n<=17; n++) {
        unsigned ch = n <= 4 ? n-1 : 3;
        r.clock++;
        if (n == 9 && when == 1) invalidate(fault);
        if (!prepare(1, ch)) mask |= 1u << (n-1);
        if (n == 9 && when == 2) invalidate(fault);
        else assert(consume());
        if (n == 9 && when == 3) invalidate(fault);
    }
    assert(r.requests == 17 && r.accepted == 17u-(when == 2));
    assert(mask == (15u | (when ? (1u << (when == 1 ? 8 : 9)) : 0)));
    assert(r.completions == 4u+(!!when) && r.reads == 1u+(!!when));
    printf("\"%s\":{\"uses\":17,\"write_mask\":%u,\"uploads\":%u,\"readbacks\":%u,"
           "\"consumed\":%u,\"cancelled\":%u}", name,mask,r.completions,r.reads,
           r.accepted,17-r.accepted);
}

static void primed(unsigned ch, int held) {
    start();
    if (held) assert(!prepare(1,ch) && consume());
    assert(prepare(1,ch) == held);
}
static unsigned interleavings(void) {
    unsigned n=0;
    for (unsigned ch=0; ch<4; ch++) for (int held=0; held<=1; held++) {
        for (unsigned fault=LOSS; fault<=CANCEL; fault++) {
            primed(ch,held);
            invalidate(fault);
            assert(!consume() && r.accepted == (unsigned)held);
            n++;
            if (fault == CANCEL) continue; /* no cancellation of finished uses */
            primed(ch,held);
            assert(consume());
            invalidate(fault);
            assert(!consume() && r.accepted == (unsigned)held+1);
            n++;
        }
    }
    return n;
}

static void malformed(CSinkEvent *e, int k) {
    switch (k) {
        case 0: e->seq--; break;
        case 1: e->seq++; break;
        case 2: e->kind = 99; break;
        case 3: e->claim.id.boot++; break;
        case 4: e->claim.id.reset++; break;
        case 5: e->claim.id.use++; break;
        case 6: e->claim.id.epoch++; break;
        case 7: e->claim.id.channel ^= 1; break;
        case 8: e->claim.id.bank ^= 1; break;
        case 9: e->claim.active = 0; break;
        case 10: e->claim.active = ~0u; break;
        case 11: e->latched_by++; break;
        default: assert(0);
    }
}
static unsigned bad_events(void) {
    unsigned count=0;
    for (unsigned type=0; type<3; type++) {
        for (int k=-1; k<12; k++) {
            unsigned nmax = k < 0 ? sizeof(CSinkEvent) : 1;
            for (unsigned n=0; n<nmax; n++) {
                CSinkEvent e;
                if (!type) {
                    start();
                    assert(!begin(1,0,1));
                    e = new_latch();
                } else {
                    primed(0, type == 2);
                    e = witness(CSINK_CONSUME, r.use);
                }
                if (k >= 0) malformed(&e,k);
                assert(!csink_event(&r.gate,r.clock,&e,k < 0 ? n : sizeof e));
                assert(!r.gate.action && r.accepted == (type == 2));
                count++;
            }
        }
    }
    return count;
}

static unsigned bad_reads(void) {
    unsigned count=0;
    for (unsigned i=0; i<sizeof(CRDone); i++) {
        start();
        r.done_size = i;
        assert(!begin(1,2,1) && event(new_latch()));
        assert(!finish(1,2) && cpu.retired && !consume() && !r.accepted);
        count++;
    }
    unsigned size = sizeof(CISPSample);
    for (unsigned i=0; i<2*size+CR_WORDS+1; i++) {
        primed(2,0);
        assert(consume());
        if (i < size) r.read_size = i;
        else if (i < 2*size) r.output_size = i-size;
        else if (i < 2*size+CR_WORDS) r.wrong_word = i-2*size;
        else r.wrong_id = 1;
        assert(!begin(1,2,1) && cpu.retired && r.reads == 1);
        assert(!consume() && r.accepted == 1);
        count++;
    }
    return count;
}
#define PROVE(x) do { assert((x)); count++; } while (0)
static unsigned boundaries(void) {
    unsigned count=0;
    start();
    PROVE(!cisp_begin(&cpu,NULL,1,0,0,source[0],1) && cpu.retired && !r.requests);
    start();
    PROVE(!begin(1,1,1) && !finish(1,1) && !consume() && !r.accepted);
    start();
    PROVE(!begin(1,1,1) && event(new_latch()) && finish(1,1) && !consume());
    start();
    PROVE(!begin(1,1,1) && !csink_approve(&r.gate,r.clock,&r.use) && !consume());
    start();
    PROVE(!begin(1,1,1) && event(witness(CSINK_LOST,r.use)) && !event(new_latch()));
    start();
    PROVE(!begin(1,1,1) && event(new_latch()) && !event(witness(CSINK_COMPLETE,r.use)));
    start();
    assert(!begin(1,1,1));
    invalidate(RESET);
    PROVE(!event(new_latch()) && !finish(1,1));
    start();
    assert(!begin(1,1,1) && event(new_latch()));
    invalidate(LOSS);
    PROVE(!finish(1,1) && !consume());
    start();
    assert(!begin(1,1,1) && event(new_latch()) && finish(1,1));
    invalidate(RESET);
    PROVE(!csink_approve(&r.gate,r.clock,&r.use) && !consume());
    primed(2,0);
    assert(consume() && begin(1,2,1));
    invalidate(LOSS);
    PROVE(!csink_approve(&r.gate,r.clock,&r.use) && !consume());
    primed(2,1);
    PROVE(consume() && !consume() && r.accepted == 2);
    primed(2,1);
    r.clock += TTL - 1;
    PROVE(consume() && r.accepted == 2);
    primed(2,1);
    r.clock += TTL;
    PROVE(!consume() && r.accepted == 1);
    primed(2,1);
    r.clock--;
    PROVE(!consume() && r.accepted == 1);
    primed(1,0);
    assert(consume());
    CRReply reply;
    CRQuery old = r.use;
    PROVE(!csink_request(&r.gate,r.clock,&old,&reply));
    primed(1,0);
    assert(consume() && !prepare(2,1) && consume());
    old.id.boot = r.boot;
    old.id.use = r.use.id.use + 1;
    PROVE(!csink_request(&r.gate,r.clock,&old,&reply));
    primed(3,0);
    assert(consume());
    old = r.use;
    old.id.use++;
    old.id.bank ^= 1;
    PROVE(!csink_request(&r.gate,r.clock,&old,&reply));
    primed(3,0);
    assert(consume());
    old = r.use;
    old.id.use++;
    assert(csink_request(&r.gate,r.clock,&old,&reply) && reply.result == CR_HELD);
    PROVE(!csink_approve(&r.gate,r.clock,&old)); /* first repeat requires a read */
    primed(3,0);
    assert(consume() && !begin(2,3,1));
    CSinkEvent stale = new_latch();
    stale.claim.active--;
    PROVE(!event(stale)); /* completion watermark survives an epoch switch */
    primed(3,1);
    old = r.use;
    assert(consume() && !prepare(2,3));
    PROVE(!event(witness(CSINK_CONSUME,old)) && r.accepted == 2);
    primed(3,1);
    old = r.use;
    invalidate(RESET);
    assert(!prepare(1,3));
    PROVE(!event(witness(CSINK_CONSUME,old)) && r.accepted == 1);
    primed(3,1);
    PROVE(!event(witness(CSINK_LOST,r.use))); /* wrong latch owner */
    primed(3,1);
    stale = witness(CSINK_RESET,(CRQuery){.id={.boot=r.boot,.reset=r.reset}});
    PROVE(!event(stale));
    primed(3,1);
    stale = witness(CSINK_RESET,(CRQuery){.id={.boot=r.boot,.reset=r.reset+2}});
    PROVE(!event(stale));
    primed(0,0);
    assert(consume() && !prepare(3,1) && consume());
    PROVE(!begin(2,1,1) && cpu.retired);
    primed(0,0);
    assert(consume() && !prepare(1,1));
    lose(0);
    PROVE(consume() && r.accepted == 2);
    primed(3,0);
    assert(consume() && !begin(1,3,0));
    PROVE(event(new_latch()) && finish(1,3) && csink_approve(&r.gate,r.clock,&r.use)
          && consume() && r.accepted == 2);
    primed(3,0);
    PROVE(!csink_tick(&r.gate,~0u));
    primed(3,1);
    PROVE(csink_tick(&r.gate,r.clock+TTL)==CSINK_EXPIRED &&
          csink_tick(&r.gate,r.clock+TTL)==CSINK_OK && r.accepted == 1);
    /* An implicit timeout must not silently consume the expiry indication
     * while admitting the next valid request or a reset. A dispatched tick
     * leaves the arbiter in charge of finishing the prior cancellation. */
    for (int held=0; held<2; ++held) {
        primed(2,held);
        CRQuery next=r.use;
        next.id.use++;
        next.active=0;
        PROVE(!csink_request(&r.gate,r.clock+TTL,&next,&reply) &&
              !r.gate.action && r.accepted==(unsigned)held);
        primed(2,held);
        CSinkEvent later=witness(CSINK_RESET,
            (CRQuery){.id={.boot=r.boot,.reset=r.reset+1}});
        PROVE(!csink_event(&r.gate,r.clock+TTL,&later,sizeof later) &&
              !r.gate.action && r.accepted==(unsigned)held);
        primed(2,held);
        next=r.use;
        next.id.use++;
        next.active=0;
        PROVE(csink_tick(&r.gate,r.clock+TTL)==CSINK_EXPIRED &&
              csink_request(&r.gate,r.clock+TTL,&next,&reply) &&
              reply.result==CR_ARMED && r.accepted==(unsigned)held);
    }
    /* No advance notice to the gate. Only the terminal bank observation
     * changes. Even an unchanged active number cannot mask a wrong owner. */
    primed(3,1);
    memset(&r.owners[3],0,sizeof r.owners[3]);
    PROVE(!consume() && r.accepted == 1);
    primed(3,1);
    r.reset++;
    PROVE(!consume() && r.accepted == 1);
    primed(3,1);
    r.owners[3].id.use++;
    PROVE(!consume() && r.accepted == 1);
    primed(3,1);
    r.owners[3].active++;
    PROVE(!consume() && r.accepted == 1);
    primed(3,1);
    r.owners[3].id.epoch++;
    PROVE(!consume() && r.accepted == 1);
    for (unsigned v=0; v<6; v++) {
        CSink s = {0};
        CSinkEvent boot = {.seq=1,.kind=CSINK_BOOT,.claim.id={.boot=1,.reset=1}};
        if (v == 4) boot.claim.id.use++;
        PROVE(!csink_open(&s,v==0 ? 7 : 8,v==1 ? 1 : v==2 ? 3 : 2,
                          10,v==3 ? 0 : TTL,&boot,sizeof boot,
                          v==5 ? NULL : actual_consume,&r));
    }
    return count;
}
#undef PROVE

#ifdef CSINK_THREADS
/* Both sides compete for the same external arbitration boundary. The
 * actual call to the consumer is inside the mutex, never after unlock. */
static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t start_signal = PTHREAD_COND_INITIALIZER;
static unsigned waiting, go, race_fault, won, first_actor;
static void *race(void *arg) {
    assert(!pthread_mutex_lock(&mutex));
    waiting++;
    assert(!pthread_cond_broadcast(&start_signal));
    while (!go) assert(!pthread_cond_wait(&start_signal,&mutex));
    if (!first_actor) first_actor = arg ? 1 : 2;
    if (arg) invalidate(race_fault);
    else won = (unsigned)consume();
    assert(!pthread_mutex_unlock(&mutex));
    return NULL;
}
static void threaded(void) {
    unsigned first=0, revoked=0;
    for (unsigned i=0; i<192; i++) {
        unsigned held=(i/12)%2;
        primed((i/3)%4,(int)held);
        race_fault = LOSS + i%3;
        waiting = go = won = first_actor = 0;
        pthread_t a,b;
        assert(!pthread_create(&a,NULL,race,(i%2) ? &r : NULL));
        assert(!pthread_create(&b,NULL,race,(i%2) ? NULL : &r));
        assert(!pthread_mutex_lock(&mutex));
        while (waiting != 2) assert(!pthread_cond_wait(&start_signal,&mutex));
        go=1;
        assert(!pthread_cond_broadcast(&start_signal));
        assert(!pthread_mutex_unlock(&mutex));
        assert(!pthread_join(a,NULL) && !pthread_join(b,NULL));
        assert(first_actor && won == (first_actor == 2));
        assert(r.accepted == held + won && !consume() && r.accepted == held + won);
        first += won;
        revoked += 1-won;
    }
    assert(first+revoked == 192);
    printf(",\"races\":{\"consumed_first\":%u,\"revoked_first\":%u}",first,revoked);
}
#endif

int main(void) {
    printf("{\"profiles\":{");
    workload("stable",0,0);
    printf(","); workload("before-loss",LOSS,1);
    printf(","); workload("before-reset",RESET,1);
    printf(","); workload("late-loss",LOSS,2);
    printf(","); workload("late-reset",RESET,2);
    printf(","); workload("late-timeout",TIMEOUT,2);
    printf(","); workload("late-cancel",CANCEL,2);
    printf(","); workload("after-loss",LOSS,3);
    printf(","); workload("after-reset",RESET,3);
    printf("},\"orders\":%u", interleavings());
    printf(",\"bad_events\":%u",bad_events());
    printf(",\"bad_reads\":%u",bad_reads());
    printf(",\"boundaries\":%u",boundaries());
#ifdef CSINK_THREADS
    threaded();
#endif
    puts("}");
    return 0;
}

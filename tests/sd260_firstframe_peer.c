/* Disposable, serialized desktop receiver. It owns only bytes delivered in
 * this process. No sender state, reference image, I/O or hardware provider. */
#include <string.h>
#include "../tools/native_recipe/continuity_sink.h"
#include "../tools/native_recipe/firstframe_colour.h"

#if defined(_WIN32)
#define PEER_API __declspec(dllexport)
#elif defined(__GNUC__) || defined(__clang__)
#define PEER_API __attribute__((visibility("default")))
#else
#define PEER_API
#endif

enum { BYTES=1620, LIMIT=17, TTL=100 };
enum { NORMAL, RESET, LOSS, VANISH, OLD_DONE, BAD_FENCE, ALTER, OLD_END };
_Static_assert(sizeof(CRWord)==4 && sizeof(CRQuery)==28 && sizeof(CRReply)==32 &&
               sizeof(CRDone)==32 && sizeof(CISPSample)==1652 &&
               sizeof(FFCEnd)==36 && sizeof(FFCBarrier)==32 &&
               CR_WORDS*4==BYTES && CR_CHANNELS==4, "desktop v8r2 ABI");

typedef struct {
    CRWord generation;
    CRQuery owner, visible;
    unsigned char held[BYTES], data[BYTES];
} Bank;

typedef struct {
    CSink gate;
    CRWord fault, boot, reset, sequence, clock, started, failed, frozen;
    CRWord issued, consumed, pending, reset_due, fence_due;
    CRWord ordinary, monitored, uploads, resets, losses;
    CRQuery current;
    CRDone prior_done;
    FFCEnd prior_end;
    FFCBarrier barrier;
    Bank banks[CR_CHANNELS];
    unsigned char action[LIMIT][BYTES];
} Receiver;

static Receiver r;

static int same(const CRQuery *a, const CRQuery *b) {
    return !memcmp(a,b,sizeof *a);
}

static int report(CRWord kind, CRQuery claim, CRWord owner) {
    CSinkEvent e={r.sequence+1,kind,claim,owner};
    if (!csink_event(&r.gate,r.clock,&e,sizeof e)) return 0;
    r.sequence=e.seq;
    return 1;
}

/* Re-observe visibility and every byte independently of the admission gate.
 * Only the use serial belongs to the new request. The original latch serial
 * is preserved separately, even on a later use with no intervening upload. */
static int observe(const Bank *b, CRQuery *actual) {
    if (!r.pending || !b->owner.active || !same(&b->owner,&b->visible) ||
        memcmp(b->held,b->data,BYTES)) return 0;
    *actual=b->visible;
    actual->id.use=r.pending;
    return same(actual,&r.current);
}

static void consume(void *context, CRQuery actual) {
    CRWord ch=actual.id.channel;
    CRQuery fresh;
    if (context!=&r || ch>=CR_CHANNELS || !r.pending || r.pending!=r.issued ||
        r.consumed>=r.pending || r.ordinary+r.monitored>=LIMIT ||
        !observe(&r.banks[ch],&fresh) || !same(&fresh,&actual)) {
        r.failed=1;
        return;
    }
    memcpy(r.action[r.ordinary+r.monitored],r.banks[ch].data,BYTES);
    ++r.monitored;
    r.consumed=r.pending;
    r.pending=0;
}

static int initialize(const unsigned char *in) {
    CRWord fault;
    memcpy(&fault,in,sizeof fault);
    if (r.boot || fault>OLD_END) return -1;
    r.fault=fault;
    /* Synthetic labels scoped to this one process, never shared across runs. */
    r.boot=1;
    r.reset=9;
    r.sequence=r.clock=1;
    CSinkEvent event={1,CSINK_BOOT,{.id={.boot=r.boot,.reset=r.reset}},0};
    return csink_open(&r.gate,8,2,r.clock,TTL,&event,sizeof event,consume,&r) ? 0 : -1;
}

static void clear(Bank *b) {
    CRWord generation=b->generation;
    memset(b,0,sizeof *b);
    b->generation=generation;
}

static int lose(CRWord ch) {
    Bank *b=&r.banks[ch];
    if (b->owner.active) {
        if (!report(CSINK_LOST,b->owner,0)) return 0;
        ++r.losses;
    }
    clear(b);
    return 1;
}

/* The third consumption has already completed. Querying the sequence alone
 * cannot trigger a reset or loss before the caller has read its end event. */
static int control(void) {
    if (!r.reset_due) return 1;
    if (r.pending) return 0;
    r.reset_due=0;
    if (r.fault==LOSS) return lose(r.current.id.channel);
    CRWord old=r.reset;
    CRQuery next={.id={.boot=r.boot,.reset=old+1}};
    if (!report(CSINK_RESET,next,0)) return 0;
    ++r.reset;
    ++r.resets;
    memset(r.banks,0,sizeof r.banks);
    r.barrier=(FFCBarrier){r.boot,old,r.reset,r.sequence,r.issued,r.consumed,0,0};
    r.fence_due=1;
    return 1;
}

static int request(const unsigned char *in, unsigned char *out) {
    CRQuery q;
    CRReply reply;
    memcpy(&q,in,sizeof q);
    if (r.pending || r.reset_due || r.fence_due || r.ordinary+r.monitored>=LIMIT ||
        !csink_request(&r.gate,r.clock,&q,&reply)) return -1;
    if (q.id.epoch!=r.current.id.epoch)
        for (unsigned i=0; i<CR_CHANNELS; ++i) clear(&r.banks[i]);
    r.current=q;
    r.issued=r.pending=q.id.use;
    Bank *b=&r.banks[q.id.channel];
    if (reply.result==CR_ARMED) {
        clear(b);
        r.current.active=0;
    } else {
        CRQuery observed;
        if (reply.result!=CR_HELD || !observe(b,&observed)) return -1;
    }
    memcpy(out,&reply,sizeof reply);
    return sizeof reply;
}

static int upload(const unsigned char *in) {
    if (!r.pending || r.current.active) return -1;
    Bank *b=&r.banks[r.current.id.channel];
    memcpy(b->data,in,BYTES);
    memcpy(b->held,b->data,BYTES);
    r.current.active=++b->generation;
    b->owner=b->visible=r.current;
    if (!report(CSINK_COMPLETE,b->visible,0)) return -1;
    ++r.uploads;
    return 0;
}

static int completion(unsigned char *out) {
    CRDone done;
    if (!r.pending ||
        csink_completion(&r.gate,r.clock,&done,sizeof done)!=sizeof done) return -1;
    if (r.fault==OLD_DONE && r.resets && r.uploads==2) {
        /* Deliberately send the actual earlier receipt, not a reconstructed ID. */
        if (r.prior_done.result!=CR_COMPLETE || r.prior_done.id.reset==r.reset) return -1;
        done=r.prior_done;
        r.frozen=1;
    } else {
        r.prior_done=done;
    }
    memcpy(out,&done,sizeof done);
    return sizeof done;
}

static int sample(unsigned char *out) {
    if (!r.pending) return -1;
    const Bank *b=&r.banks[r.current.id.channel];
    CISPSample seen, reply;
    if (!observe(b,&seen.query)) return -1;
    seen.words=CR_WORDS;
    memcpy(seen.data,b->data,BYTES);
    if (csink_read(&r.gate,r.clock,&seen,sizeof seen,&reply,sizeof reply)!=sizeof reply)
        return -1;
    memcpy(out,&reply,sizeof reply);
    return sizeof reply;
}

static int terminal(const unsigned char *in, unsigned char *out) {
    CRQuery asked, actual;
    memcpy(&asked,in,sizeof asked);
    if (!r.pending || !same(&asked,&r.current) ||
        !csink_approve(&r.gate,r.clock,&asked)) return -1;
    Bank *b=&r.banks[r.current.id.channel];
    if (r.monitored==3) {
        /* No asynchronous LOST notification arrives in these two cases.
         * The normal terminal observation must itself reject the change. */
        if (r.fault==VANISH) {
            b->visible.active=0;
            ++r.losses;
        }
        if (r.fault==ALTER) b->data[BYTES-1]^=1;
    }
    if (!observe(b,&actual)) return -1;
    CRWord owner=b->visible.id.use;
    if (!report(CSINK_CONSUME,actual,owner) || r.failed || r.pending) return -1;
    FFCEnd reply={actual,r.sequence,owner};
    if (r.monitored==3 && (r.fault==RESET || r.fault==LOSS ||
                          r.fault==OLD_DONE || r.fault==BAD_FENCE))
        r.reset_due=1;
    if (r.fault==OLD_END && r.monitored==4) {
        /* A real action preceded the misleading reply. Never act again. */
        reply=r.prior_end;
        r.frozen=1;
    } else {
        r.prior_end=reply;
    }
    memcpy(out,&reply,sizeof reply);
    return sizeof reply;
}

static int fence(unsigned char *out) {
    if (!r.fence_due || r.pending) return -1;
    FFCBarrier reply=r.barrier;
    r.fence_due=0;
    if (r.fault==BAD_FENCE) {
        reply.outstanding=1;
        r.frozen=1;
    }
    memcpy(out,&reply,sizeof reply);
    return sizeof reply;
}

static int ordinary(CRWord ch, const unsigned char *in) {
    if (r.pending || r.reset_due || r.fence_due || r.ordinary+r.monitored>=LIMIT ||
        !lose(ch)) return -1;
    memcpy(r.banks[ch].data,in,BYTES);
    memcpy(r.action[r.ordinary+r.monitored],r.banks[ch].data,BYTES);
    ++r.ordinary;
    return 0;
}

static int audit(unsigned char *out, unsigned capacity) {
    CRWord counts[]={r.ordinary,r.monitored,r.uploads,r.resets,r.losses,!!r.pending};
    unsigned bytes=(r.ordinary+r.monitored)*BYTES;
    if (!out || capacity<sizeof counts+bytes) return -1;
    memcpy(out,counts,sizeof counts);
    memcpy(out+sizeof counts,r.action,bytes);
    return (int)(sizeof counts+bytes);
}

static int step(unsigned op, const unsigned char *in, unsigned n,
                unsigned char *out, unsigned capacity) {
    static const unsigned need[]={0,4,0,0,28,BYTES,0,0,28,0,0,BYTES,BYTES,BYTES,BYTES};
    static const unsigned give[]={0,0,12,4,32,0,32,1652,36,4,32,0,0,0,0};
    if (!op || op>=15 || n!=need[op] || (n && !in) ||
        capacity<give[op] || (give[op] && !out)) return -1;
    if (op==1) return initialize(in);
    if (!r.boot || (!r.started && op!=2)) return -1;
    if (op==2) {
        if (r.started) return -1;
        CRWord hello[]={r.boot,r.reset,r.sequence};
        r.started=1;
        memcpy(out,hello,sizeof hello);
        return sizeof hello;
    }
    if (r.frozen && op!=3 && op!=9) return -1;
    if (csink_tick(&r.gate,++r.clock)!=CSINK_OK) return -1;
    switch (op) {
    case 3:
        if (!control()) return -1;
        memcpy(out,&r.reset,sizeof r.reset);
        return sizeof r.reset;
    case 4: return request(in,out);
    case 5: return upload(in);
    case 6: return completion(out);
    case 7: return sample(out);
    case 8: return terminal(in,out);
    case 9:
        memcpy(out,&r.sequence,sizeof r.sequence);
        return sizeof r.sequence;
    case 10: return fence(out);
    default: return ordinary(op-11,in);
    }
}

/* One fresh process per experiment. The audit always remains available
 * after an error and reports only actions actually performed in this peer. */
PEER_API int peer(unsigned op, const unsigned char *in, unsigned n,
                  unsigned char *out, unsigned capacity) {
    const CRWord little=1;
    if (*(const unsigned char *)&little!=1) return -1;
    if (op==15) return n ? -1 : audit(out,capacity);
    if (r.failed) return -1;
    int bytes=step(op,in,n,out,capacity);
    if (bytes<0) {
        r.failed=1;
        csink_stop(&r.gate);
    }
    return bytes;
}

/* Desktop R2 exercise. The simulated receiver advances its own event
 * sequence, completion list and consumption ledger. No hardware accesses. */
#ifdef NDEBUG
#error "Run tests with assertions enabled"
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../tools/native_recipe/firstframe_colour.h"
#include "../tools/native_recipe/continuity_sink.h"

enum { SLOTS=6, LEVELS=8, WIDTH=17, TTL=100 };
typedef struct {
    CSink gate;
    CRWord boot, reset, sequence, clock, issued, consumed, outstanding;
    CRQuery current, owner[4], visible[4];
    CRWord bank[4][405], generation[4];
    FFCBarrier last_reset;
    unsigned applies, queries, completions, readbacks, ends, fences;
    unsigned losses, resets, expiries;
} Device;
enum Fault {
    CLEAN, LATE_RESET, LATE_LOSS, LATE_TIMEOUT, LATE_CANCEL, LATE_OWNER,
    LATE_CHANNEL, LATE_SERIAL, SHORT_END, BAD_END, SHORT_FENCE, BAD_FENCE,
    REENTER, SHORT_HOLD, BAD_HOLD, SHORT_DONE, BAD_DONE, BAD_WORD, WRONG_CPU,
    EMPTY_COMPLETION, OMIT_FENCE, OMIT_END, RESET_IN_REQUEST, RESET_IN_DONE,
    BAD_REQUEST, SILENT_LOSS, SILENT_OWNER, SILENT_RESET, LATE_EVENT,
    REVOKE_REQUEST, REVOKE_DONE, REVOKE_READ, REVOKE_AFTER_ACTION, REVOKE_BARRIER
};
static enum Fault fault;
static unsigned which;
static CRWord table[SLOTS][LEVELS][CR_WORDS];
static FFCPort port;
static FFC cpu;
static Device d;
static FFCImage image;
static CRWord trial_count;

static int send(unsigned kind, CRQuery q, CRWord owner) {
    CSinkEvent e={++d.sequence,kind,q,owner};
    int ok=csink_event(&d.gate,d.clock,&e,sizeof e);
    if (ok) port.event_sequence=d.sequence;
    return ok;
}

/* Executed synchronously by the receiving gate only after validation. */
static void effect(void *opaque, CRQuery q) {
    Device *dev=opaque;
    unsigned ch=q.id.channel;
    assert(dev==&d && ch<4 && dev->outstanding==q.id.use);
    assert(q.id.boot==dev->boot && q.id.reset==dev->reset && q.id.use>dev->consumed);
    assert(q.id.epoch==image.epoch && q.id.bank==image.bank && q.active);
    assert(dev->owner[ch].active==q.active && dev->owner[ch].id.use<=q.id.use);
    assert(!memcmp(dev->bank[ch],image.table,1620));
    dev->consumed=q.id.use;
    dev->outstanding=0;
    dev->applies++;
}

static void drop(unsigned ch) {
    if (d.owner[ch].active) {
        assert(send(CSINK_LOST,d.owner[ch],0));
        d.losses++;
    }
    if (d.current.id.channel==ch) d.outstanding=0;
    d.owner[ch]=d.visible[ch]=(CRQuery){0};
    memset(d.bank[ch],0,sizeof d.bank[ch]);
}

static void reset(void) {
    CRWord old=d.reset;
    d.reset++;
    assert(send(CSINK_RESET,(CRQuery){.id={.boot=d.boot,.reset=d.reset}},0));
    d.last_reset=(FFCBarrier){d.boot,old,d.reset,d.sequence,d.issued,
                              d.consumed,d.outstanding,0};
    d.outstanding=0;
    memset(d.owner,0,sizeof d.owner);
    memset(d.visible,0,sizeof d.visible);
    memset(d.bank,0,sizeof d.bank);
    memset(d.generation,0,sizeof d.generation);
    d.resets++;
    port.bank.reset=d.reset;
}

static int request(const CRQuery *q, CRReply *reply) {
    d.queries++;
    assert(!d.outstanding);
    if (!csink_request(&d.gate,d.clock,q,reply)) return 0;
    d.current=*q;
    d.issued=d.outstanding=q->id.use;
    if (reply->result==CR_ARMED) d.current.active=0;
    else assert(reply->result==CR_HELD && q->active==d.owner[q->id.channel].active);
    if (fault==REENTER) assert(!ffc_begin(&cpu,0,1));
    if (fault==BAD_REQUEST) reply->query.id.bank^=1;
    if (fault==RESET_IN_REQUEST) reset();
    if (fault==REVOKE_REQUEST) image.lease=0;
    return 1;
}

static CRWord completion(CRDone *out, CRWord capacity) {
    d.completions++;
    CRWord n=csink_completion(&d.gate,d.clock,out,capacity);
    if (fault==BAD_DONE) out->id.use--;
    if (fault==RESET_IN_DONE) reset();
    if (fault==REVOKE_DONE) image.lease=0;
    return fault==SHORT_DONE ? which : n;
}

static CRWord read_held(CISPSample *out, CRWord capacity) {
    d.readbacks++;
    CISPSample actual={d.current,CR_WORDS,{0}};
    unsigned ch=d.current.id.channel;
    assert(d.current.active && d.current.active==d.owner[ch].active);
    memcpy(actual.data,d.bank[ch],sizeof actual.data);
    if (fault==BAD_HOLD) actual.query.id.reset++;
    if (fault==BAD_WORD) actual.data[which]^=1;
    CRWord n=csink_read(&d.gate,d.clock,&actual,sizeof actual,out,capacity);
    if (fault==REVOKE_READ) image.lease=0;
    return fault==SHORT_HOLD ? which : n;
}

static CRWord fence(FFCBarrier *out, CRWord capacity) {
    assert(capacity==32);
    d.fences++;
    if (fault==OMIT_FENCE) {
        memcpy(out,&d.last_reset,which);
        return capacity;
    }
    *out=d.last_reset;
    if (fault==REVOKE_BARRIER) image.lease=0;
    if (fault==BAD_FENCE) ((unsigned char *)out)[which]^=1;
    return fault==SHORT_FENCE ? which : capacity;
}

static CRWord terminal(const CRQuery *q, FFCEnd *out, CRWord capacity) {
    d.ends++;
    assert(capacity==36 && d.outstanding==q->id.use);
    if (!csink_approve(&d.gate,d.clock,q)) return 0;
    unsigned ch=q->id.channel;
    if (fault==LATE_RESET) { reset(); return 0; }
    if (fault==LATE_LOSS) { drop(ch); return 0; }
    if (fault==LATE_TIMEOUT) {
        d.clock+=TTL;
        assert(csink_tick(&d.gate,d.clock)==CSINK_EXPIRED);
        d.expiries++;
        return 0;
    }
    if (fault==LATE_CANCEL) {
        assert(csink_cancel(&d.gate,d.clock,q));
        return 0;
    }
    /* Receiver-local observation may disagree with the admission ledger.
     * Simulate a silent signal loss, with no explicit LOST or RESET event. */
    if (fault==SILENT_LOSS) d.visible[ch].active=0;
    if (fault==SILENT_OWNER) d.visible[ch].id.use++;
    if (fault==SILENT_RESET) d.visible[ch].id.reset++;
    if (fault==LATE_EVENT) d.sequence--;
    CRQuery actual=d.visible[ch];
    CRWord owner=actual.id.use;
    actual.id.use=d.issued;
    if (fault==LATE_CHANNEL) actual.id.channel=(ch+1)%4;
    if (fault==LATE_OWNER) owner++;
    if (fault==LATE_SERIAL) actual.id.use--;
    if (!send(CSINK_CONSUME,actual,owner)) return 0;
    FFCEnd end={actual,d.sequence,owner};
    if (fault==REVOKE_AFTER_ACTION) image.lease=0;
    memcpy(out,&end,fault==OMIT_END ? which : sizeof end);
    if (fault==BAD_END) ((unsigned char *)out)[which]^=1;
    return fault==SHORT_END ? which : sizeof end;
}

static void start(int enabled) {
    d=(Device){.boot=++trial_count,.reset=9,.clock=1,.sequence=1};
    cpu=(FFC){0};
    image=(FFCImage){0};
    fault=CLEAN;
    which=0;
    CSinkEvent boot={1,CSINK_BOOT,{.id={.boot=d.boot,.reset=d.reset}},0};
    assert(csink_open(&d.gate,8,2,d.clock,TTL,&boot,sizeof boot,effect,&d));
    port=(FFCPort){{2,CISP_DEFERRED,d.boot,d.reset,request,completion,read_held,8},
                   fence,terminal,d.sequence};
    assert(ffc_open(&cpu,8,2,enabled?&port:NULL));
}

static void publish(unsigned slot,unsigned strength,const CRWord *plan) {
    for (unsigned i=0;i<4;i++) if (d.owner[i].active) drop(i);
    image=(FFCImage){image.epoch+1,slot,strength,image.epoch%2,table[slot-1][strength],image.epoch+1};
    assert(ffc_publish(&cpu,&image,plan));
}

static void write_full(unsigned ch,int kind) {
    assert(kind==FFC_UPLOAD || kind==FFC_ORIGINAL);
    if (kind==FFC_ORIGINAL) {
        assert(!d.outstanding);
        drop(ch);
    }
    memcpy(d.bank[ch],image.table,sizeof d.bank[ch]);
    if (kind==FFC_UPLOAD && fault!=EMPTY_COMPLETION) {
        assert(d.current.id.channel==ch && !d.current.active);
        d.current.active=++d.generation[ch];
        d.owner[ch]=d.visible[ch]=d.current;
        assert(send(CSINK_COMPLETE,d.current,0));
    }
}

static int finish(unsigned ch,int kind) {
    if (kind==FFC_ORIGINAL || kind==FFC_UPLOAD) write_full(ch,kind);
    if (kind==FFC_STOP) return FFC_STOP;
    return ffc_finish(&cpu,ch,&image,fault!=WRONG_CPU);
}

static void one(unsigned ch,int kind) {
    unsigned before=d.applies;
    int path=ffc_begin(&cpu,ch,1);
    assert(kind==path);
    int rc=finish(ch,path);
    assert(rc==(kind==FFC_ORIGINAL?FFC_ORIGINAL:FFC_CONSUMED));
    assert(d.applies==before+(kind!=FFC_ORIGINAL) && !d.outstanding);
    assert(!memcmp(d.bank[ch],image.table,1620));
}

enum Case { OFF, STABLE, ONCE, RESET, EVERY, EDGE, ONLINE, ALL, PHOTO, STORM, ROTATE, FORCE, CASES };
static const char *const titles[CASES]={"absent","stable","once","reset","every-loss",
    "reset-edge","online","all","photo","every-reset","rotate","force"};
static const CRWord plan[4]={1,1,1,14};
static const CRWord all[4]={17,17,17,17};
static void profile(enum Case mode,unsigned slot) {
    const CRWord rotate[4]={5,4,4,4};
    start(mode!=OFF);
    publish(slot,0,mode==ONLINE?NULL:mode==ALL?all:mode==ROTATE?rotate:plan);
    char paths[WIDTH+1]={0};
    unsigned retries=0,original=0;
    for (unsigned n=1;n<=WIDTH;n++) {
        unsigned ch=mode==ROTATE?(n-1)%4:(n<4?n-1:3);
        d.clock++;
        if ((mode==ONCE && n==9) || (mode==EVERY && n>=5)) drop(ch);
        if ((mode==RESET && n==9) || (mode==STORM && n>=5)) reset();
        if (mode==PHOTO && n==9) {
            drop(ch);
            memset(d.bank[ch],0x15,1620);
            assert(ffc_override(&cpu,1u<<ch));
        }
        if (mode==FORCE && n>=5) assert(ffc_override(&cpu,1u<<ch));
        int path=ffc_begin(&cpu,ch,1);
        if (mode==EDGE && n==9) {
            assert(path==FFC_PINNED);
            unsigned applies=d.applies;
            reset();
            assert(finish(ch,path)==FFC_RETRY && d.applies==applies);
            path=ffc_begin(&cpu,ch,1);
            assert(path==FFC_UPLOAD);
            retries++;
        }
        int result=finish(ch,path);
        assert((path==FFC_ORIGINAL && result==FFC_ORIGINAL) || result==FFC_CONSUMED);
        assert(!d.outstanding && !memcmp(d.bank[ch],image.table,1620));
        if (path==FFC_ORIGINAL) original++;
        paths[n-1]=path==FFC_ORIGINAL?'N':path==FFC_UPLOAD?'U':'H';
    }
    assert(original+d.applies==WIDTH && d.ends==d.applies);
    printf("%u %s %s %u %u %u %u %u %u %u %u %u\n", slot,titles[mode],paths,
           d.queries,d.completions,d.readbacks,d.fences,d.ends,d.losses,d.resets,retries,d.applies);
}

static void primed(void) {
    start(1);
    publish(5,0,all);
    one(0,FFC_UPLOAD);
}

static void negative(enum Fault failure,unsigned n) {
    primed();
    if (failure==SILENT_LOSS || failure==SILENT_OWNER || failure==SILENT_RESET) {
        one(0,FFC_PINNED); /* Already sampled once, no second data read. */
        assert(d.readbacks==1);
    }
    unsigned before=d.applies;
    int path=0,final=FFC_STOP;
    if (failure==BAD_FENCE || failure==SHORT_FENCE || failure==OMIT_FENCE ||
        failure==REVOKE_BARRIER) {
        path=ffc_begin(&cpu,0,1);
        assert(path==FFC_PINNED);
        reset();
        fault=failure;
        which=n;
        final=finish(0,path);
    } else {
        fault=failure;
        which=n;
        unsigned ch=failure==BAD_DONE || failure==SHORT_DONE || failure==EMPTY_COMPLETION ||
                    failure==RESET_IN_DONE || failure==REVOKE_DONE ? 1 : 0;
        path=ffc_begin(&cpu,ch,1);
        final=finish(ch,path);
    }
    if (final!=FFC_STOP) fprintf(stderr,"fault=%d byte=%u final=%d\n",failure,n,final);
    assert(final==FFC_STOP && !ffc_begin(&cpu,0,1));
    /* An ambiguous response from a synchronous terminal may follow one real
     * action. It must never cause a repeat or enter the reset retry path. */
    assert(d.applies==before+(failure==BAD_END || failure==SHORT_END || failure==OMIT_END ||
                              failure==REVOKE_AFTER_ACTION));
}

static void errors(void) {
    for (unsigned i=0;i<sizeof(CRDone);i++) negative(SHORT_DONE,i);
    for (unsigned i=0;i<sizeof(CISPSample);i++) negative(SHORT_HOLD,i);
    for (unsigned i=0;i<CR_WORDS;i++) negative(BAD_WORD,i);
    for (unsigned i=0;i<sizeof(FFCBarrier);i++) {
        negative(SHORT_FENCE,i);
        negative(OMIT_FENCE,i);
    }
    for (unsigned i=0;i<sizeof(FFCEnd);i++) {
        negative(SHORT_END,i);
        negative(OMIT_END,i);
    }
    for (unsigned i=0;i<sizeof(FFCBarrier);i++) negative(BAD_FENCE,i);
    for (unsigned i=0;i<sizeof(FFCEnd);i++) negative(BAD_END,i);
    const enum Fault single[]={LATE_RESET,LATE_LOSS,LATE_TIMEOUT,LATE_CANCEL,LATE_OWNER,
        LATE_CHANNEL,LATE_SERIAL,REENTER,BAD_HOLD,BAD_DONE,WRONG_CPU,EMPTY_COMPLETION,
        RESET_IN_REQUEST,RESET_IN_DONE,BAD_REQUEST,SILENT_LOSS,SILENT_OWNER,SILENT_RESET,LATE_EVENT,
        REVOKE_REQUEST,REVOKE_DONE,REVOKE_READ,REVOKE_AFTER_ACTION,REVOKE_BARRIER};
    for (unsigned i=0;i<sizeof(single)/sizeof(single[0]);i++) negative(single[i],0);
}

static void ownership(void) {
    for (unsigned slot=1;slot<=6;slot++) {
        start(1);
        for (unsigned level=0;level<8;level++) {
            publish(slot,level,all);
            for (unsigned ch=0;ch<4;ch++) one(ch,FFC_UPLOAD);
            for (unsigned n=0;n<2;n++) for (unsigned ch=0;ch<4;ch++) one(ch,FFC_PINNED);
            drop(1);
            assert(ffc_override(&cpu,2));
            one(1,FFC_UPLOAD);
            one(2,FFC_PINNED);
        }
    }
    const CRWord short_plan[4]={1,2,2,1};
    start(1);
    publish(1,0,short_plan);
    for (unsigned ch=0;ch<4;ch++) for (unsigned n=0;n<3;n++) one(ch,FFC_ORIGINAL);
    assert(!d.queries && !d.applies);
    for (unsigned i=0;i<8;i++) {
        primed();
        int path=ffc_begin(&cpu,0,1);
        assert(path==FFC_PINNED);
        FFCImage x=image;
        if (i==0) image.strength++;
        if (i==1) image.slot++;
        if (i==2) image.bank^=1;
        if (i==3) image.epoch++;
        if (i==4) image.table=table[1][0];
        if (i==5) port.bank.mode=0;
        if (i==6) port.bank.boot++;
        assert(!ffc_finish(&cpu,0,i==7 ? &x : &image,1) && d.applies==1);
    }
    for (unsigned i=0;i<4;i++) {
        FFC f={0};
        if (i!=2) assert(!ffc_open(&f,8,i,NULL));
    }
    for (unsigned format=6;format<=9;format++) {
        FFC f={0};
        if (format!=8) assert(!ffc_open(&f,format,2,NULL));
    }
    primed();
    assert(!ffc_publish(&cpu,&image,all));
    primed();
    assert(ffc_begin(&cpu,0,1)==FFC_PINNED);
    reset();
    assert(ffc_finish(&cpu,0,&image,1)==FFC_RETRY);
    assert(!ffc_begin(&cpu,1,1));
    primed();
    reset();
    reset();
    assert(!ffc_begin(&cpu,0,1));
    primed();
    drop(0);
    assert(ffc_override(&cpu,1));
    one(0,FFC_ORIGINAL);
    assert(!ffc_begin(&cpu,4,1));
}

/* Independent parity-loop order and signed scaling, compared with Python.
 * Only level zero is compared against archived A7CR CPU observations. */
static void check_fixture(const char *name) {
    unsigned char compact[6][1215];
    FILE *stream=fopen(name,"rb");
    assert(stream && fread(compact,1,sizeof compact,stream)==sizeof compact);
    assert(fread(table,1,sizeof table,stream)==sizeof table);
    assert(fgetc(stream)==EOF && !ferror(stream) && !fclose(stream));
    for (unsigned s=0;s<6;s++) for (unsigned level=0;level<8;level++) {
        unsigned word=0;
        for (unsigned group=0;group<8;group++)
            for (unsigned z=group/4;z<5;z+=2)
                for (unsigned y=(group/2)%2;y<9;y+=2)
                    for (unsigned x=group%2;x<9;x+=2) {
                        CRWord value=0;
                        for (unsigned plane=0;plane<3;plane++) {
                            int v=compact[s][plane*405+z*81+y*9+x];
                            if (v>=128) v-=256;
                            assert(v>=-64 && v<=63);
                            if (level) {
                                v*=(int)level;
                                v=v>=0?v/8:-((7-v)/8);
                            }
                            value|=((CRWord)v&127u)<<(22-10*plane);
                        }
                        assert(table[s][level][word]==value);
                        word++;
                    }
        assert(word==405);
    }
}

/* All 8^6 six-step orderings. Every iteration begins with a confirmed
 * software terminal. The oracle observes the active model, not CPU state. */
static void histories(void) {
    unsigned original=0,full=0,pinned=0,retry=0;
    const unsigned sequences=1u<<18;
    for (unsigned sequence=0;sequence<sequences;sequence++) {
        primed();
        unsigned ch=0;
        for (unsigned step=0;step<6;step++) {
            d.clock++;
            unsigned op=sequence>>(3*step)&7u;
            if (op==1) drop(ch);
            if (op==2) reset();
            if (op==3) ch^=1;
            if (op==4) {
                drop(ch);
                memset(d.bank[ch],0x35,sizeof d.bank[ch]);
                assert(ffc_override(&cpu,1u<<ch));
            }
            if (op==5) publish(1+step,1+step,all);
            int path=ffc_begin(&cpu,ch,op!=6);
            unsigned before=d.applies;
            assert(path==FFC_ORIGINAL || path==FFC_UPLOAD || path==FFC_PINNED);
            if (path==FFC_PINNED) {
                assert(op!=1 && op!=2 && op!=4 && op!=5 && op!=6);
                assert(d.visible[ch].active && d.visible[ch].id.channel==ch);
                assert(d.visible[ch].id.epoch==image.epoch && d.visible[ch].id.bank==image.bank);
                assert(!memcmp(d.bank[ch],image.table,sizeof d.bank[ch]));
                if (op==7) {
                    reset();
                    assert(finish(ch,path)==FFC_RETRY && d.applies==before);
                    path=ffc_begin(&cpu,ch,1);
                    assert(path==FFC_ORIGINAL || path==FFC_UPLOAD);
                    retry++;
                }
            }
            int rc=finish(ch,path);
            if (path==FFC_ORIGINAL) {
                assert(rc==FFC_ORIGINAL && d.applies==before);
                original++;
            } else {
                assert(rc==FFC_CONSUMED && d.applies==before+1);
                if (path==FFC_UPLOAD) full++;
                else pinned++;
            }
            assert(!d.outstanding && !memcmp(d.bank[ch],image.table,sizeof d.bank[ch]));
        }
    }
    assert(original+full+pinned==6u*sequences);
    printf("histories %u %u %u %u %u\n",sequences,original,full,pinned,retry);
}

int main(int argc,char **argv) {
    assert(argc==2);
    check_fixture(argv[1]);
    for (unsigned slot=1;slot<=6;slot++)
        for (unsigned k=0;k<CASES;k++) profile((enum Case)k,slot);
    unsigned before=trial_count;
    errors();
    unsigned bad=trial_count-before;
    before=trial_count;
    ownership();
    printf("controls %u %u\n",bad,trial_count-before);
    histories();
    return 0;
}

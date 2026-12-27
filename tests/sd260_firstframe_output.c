/* Desktop C11 test. A NULL receiver means no reuse, no hardware completion
 * and no retries, even when every use requests exactly the same 405 words.
 * All colour and queue inputs are synthetic. */
#include "firstframe_output.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr,"line %d: %s\n",__LINE__,#test); exit(EXIT_FAILURE); \
} } while (0)
#define EXPECT(expr,want) do { int actual_=(expr), expected_=(want); \
    if (actual_!=expected_) { \
        fprintf(stderr,"line %d: %s gave %d, wanted %d\n",__LINE__,#expr,actual_,expected_); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

enum { START=12, OPEN=14, MAIN=15, AUX=16, SEND=17, FINISH=18, END=23,
       BYTES=9524, LUT=7904, TABLE=1620, EDGE=0xd9 };
_Static_assert(FFQ_SIZE==9524 && CR_CHANNELS==4 && CR_WORDS*sizeof(CRWord)==1620,
               "v8 revision 2 dimensions");
static const uint32_t offsets[]={0,7280,7856,7904,9524};
static const CRWord one[]={1,0,0,0}, mixed[]={2,0,1,1};
static const FfBatchSession session={7,6,2,9};

typedef struct {
    FfQueue queue;
    FfqJob job;
    FfOutput output;
    unsigned char source[BYTES], expected[BYTES+1], copy[2][BYTES+2];
    unsigned channel, count[CR_CHANNELS], calls, bytes;
    int reply;
    void (*during)(void *);
} Test;

static FfqJob job(unsigned serial,unsigned target,unsigned slot) {
    uint32_t mode=slot ? FFBATCH_CUSTOM : FFBATCH_CLEAR;
    FfqJob j={0};
    j.offer.key=(FfBatchKey){session,serial,31+serial,17+target,target,
                             20+serial,serial,mode,slot};
    j.offer.node[0]=(FfBatchNode){FFBATCH_MAIN,100+serial*2,2*serial-1};
    j.offer.node[1]=(FfBatchNode){FFBATCH_AUX,101+serial*2,2*serial};
    j.offer.tick=START;
    j.offer.published_before=3;
    j.color=(FfBatchColor){target,17+target,target&1,(target>>1)&1,mode,slot,80+target};
    j.deadline=END;
    return j;
}

static void fill(unsigned char *dst,unsigned slot) {
    if (!slot) { memset(dst,0,BYTES); return; }
    for (unsigned i=0;i<LUT;i++) dst[i]=(unsigned char)(i*103u+slot*19u+i/251u);
    for (unsigned i=0;i<405;i++) {
        uint32_t x=((i+slot)&127u)<<22 | ((i/3+slot)&127u)<<12 | ((i/7+slot)&127u)<<2;
        memcpy(dst+LUT+4*i,&x,4);
    }
}

static void setup(Test *t,unsigned slot) {
    memset(t,0,sizeof *t);
    t->job=job(1,4,slot);
    t->reply=1;
    fill(t->source,slot);
    fill(t->expected,slot);
    memset(t->copy,EDGE,sizeof t->copy);
    EXPECT(ffq_open(&t->queue,session,3,8,2),FFQ_OK);
    EXPECT(ffq_submit(&t->queue,&t->job),FFQ_OK);
}

static void stage(Test *t,unsigned skip) {
    static const unsigned order[]={FFQ_LUT,FFQ_CC1,FFQ_GAMMA,FFQ_MATRIX};
    for (unsigned i=0;i<4;i++) {
        unsigned n=order[i];
        if (n==skip) continue;
        int custom=t->job.color.slot!=0;
        EXPECT(ffq_stage(&t->queue,&t->job.offer.key,&t->job.color,START,n,
                         custom ? t->source+offsets[n] : NULL,
                         custom ? offsets[n+1]-offsets[n] : 0),FFQ_OK);
    }
}

static int publish(Test *t) {
    int custom=t->job.color.slot!=0;
    return ffq_publish(&t->queue,&t->job.offer.key,&t->job.color,START,
                       custom ? t->expected : NULL,custom ? BYTES : 0);
}

static void prepare(Test *t,unsigned slot) {
    setup(t,slot);
    stage(t,4);
    EXPECT(publish(t),FFQ_OK);
    EXPECT(ffq_prepare(&t->queue,&t->job.offer.key,START,1),FFQ_OK);
}

static int begin(Test *t,uint32_t now,const CRWord *plan) {
    int custom=t->job.color.slot!=0;
    return ffo_open(&t->output,&t->queue,&t->job,now,8,2,
                    custom ? t->expected : NULL,custom ? BYTES : 0,plan,NULL);
}

static void start(Test *t,unsigned slot,const CRWord *plan) {
    prepare(t,slot);
    EXPECT(begin(t,OPEN,plan),FFO_OK);
}

static void check_reads(const Test *t,unsigned n) {
    for (unsigned i=0;i<n;i++) {
        CHECK(t->copy[i][0]==EDGE && t->copy[i][BYTES+1]==EDGE);
        CHECK(!memcmp(t->copy[i]+1,t->source,BYTES));
    }
}

static void read_pair(Test *t,unsigned n) {
    for (unsigned i=0;i<n;i++) {
        EXPECT(ffo_read(&t->output,i ? FFBATCH_AUX : FFBATCH_MAIN,
                        i ? AUX : MAIN,t->copy[i]+1,BYTES),FFO_OK);
        check_reads(t,i+1);
    }
    CHECK(t->calls==0);
}

/* Count actual callback entries, including failed/ambiguous returns. No
 * pointer to a supplied table survives a return. */
static int write_table(void *ctx,unsigned path,unsigned ch,const CRWord *p,unsigned bytes) {
    Test *t=ctx;
    CHECK(t && path==FFC_ORIGINAL && ch==t->channel && ch<4);
    CHECK(p && bytes==TABLE && !memcmp(p,t->source+LUT,TABLE));
    ++t->calls;
    ++t->count[ch];
    t->bytes+=bytes;
    if (t->during) {
        void (*call)(void *)=t->during;
        t->during=NULL;
        call(t);
    }
    return t->reply;
}

static int send_table(Test *t,unsigned ch,uint32_t now) {
    t->channel=ch;
    return ffo_send(&t->output,ch,now,write_table,t);
}

/* Check a rejected continuation before any explicit stop, then repeat it
 * after stop. This would catch an accidental retry of an uncertain write. */
static void stopped(Test *t,unsigned calls) {
    CHECK(t->calls==calls);
    EXPECT(send_table(t,0,FINISH),FFO_STOP);
    EXPECT(ffo_finish(&t->output,FINISH),FFO_STOP);
    EXPECT(ffo_stop(&t->output),FFO_STOP);
    EXPECT(send_table(t,0,FINISH),FFO_STOP);
    EXPECT(ffo_finish(&t->output,FINISH),FFO_STOP);
    CHECK(t->calls==calls && t->bytes==calls*TABLE);
}

static void complete(Test *t,const CRWord *plan) {
    read_pair(t,2);
    unsigned total=0;
    if (plan) {
        for (unsigned ch=0;ch<4;ch++) total+=plan[ch];
        static const unsigned order[]={2,3,1,0};
        for (unsigned round=0;t->calls<total;round++)
            for (unsigned i=0;i<4;i++) {
                unsigned ch=order[i];
                if (round<plan[ch]) {
                    unsigned before=t->calls;
                    EXPECT(send_table(t,ch,SEND),FFO_OK);
                    CHECK(t->calls==before+1);
                }
            }
        for (unsigned i=0;i<4;i++) CHECK(t->count[i]==plan[i]);
    }
    CHECK(t->calls==total && t->bytes==total*TABLE);
    EXPECT(ffo_finish(&t->output,FINISH),plan ? FFO_DONE : FFO_CLEAR);
    check_reads(t,2);
    CHECK(!memcmp(t->expected,t->source,BYTES));
    EXPECT(ffo_finish(&t->output,FINISH),FFO_STOP);
    stopped(t,total);
}

static void full(void) {
    /* The four-channel plan is an admission count, never a grant to skip. */
    const CRWord plans[][4]={{1,0,0,0},{0,1,0,0},{0,0,1,0},{0,0,0,1},
                             {1,1,1,1},{5,4,4,4},{3,0,11,2}};
    unsigned writes=0;
    for (unsigned slot=1;slot<=6;slot++) for (unsigned i=0;i<7;i++) {
        Test t;
        start(&t,slot,plans[i]);
        complete(&t,plans[i]);
        writes+=t.calls;
    }
    CHECK(writes==246);
    printf("42 custom pairs %u full writes %u bytes\n",writes,writes*TABLE);
}

/* Retire an earlier publication through the ordinary queue before the
 * output owner exists. The second publication gets its own pair and pin. */
static void previous(Test *t) {
    FfqPass p={0};
    unsigned char scratch[BYTES];
    for (unsigned i=0;i<2;i++) {
        EXPECT(ffq_take(&t->queue,START,&p),FFQ_OK);
        EXPECT(ffq_copy(&t->queue,&p,START,scratch,BYTES),FFQ_OK);
        CHECK(!memcmp(scratch,t->source,BYTES));
        EXPECT(ffq_return(&t->queue,&p,START),
               i ? (t->job.color.slot ? FFQ_CUSTOM : FFQ_CLEARED) : FFQ_OK);
    }
}

static void again(Test *t,int repeat,unsigned slot) {
    previous(t);
    t->job=job(2,repeat ? 4 : 5,slot);
    t->job.offer.published_before=4;
    fill(t->source,slot);
    fill(t->expected,slot);
    EXPECT(ffq_submit(&t->queue,&t->job),FFQ_OK);
    if (!repeat) stage(t,4);
    EXPECT(publish(t),FFQ_OK);
    EXPECT(ffq_prepare(&t->queue,&t->job.offer.key,START,1),FFQ_OK);
}

static void repeats(void) {
    for (unsigned slot=0;slot<=6;slot++) {
        Test t;
        const CRWord *plan=slot ? mixed : NULL;
        prepare(&t,slot);
        again(&t,1,slot);
        EXPECT(begin(&t,OPEN,plan),FFO_OK);
        complete(&t,plan);
        prepare(&t,slot);
        FfqJob old=t.job;
        again(&t,1,slot);
        t.job=old;
        EXPECT(begin(&t,OPEN,plan),FFO_STOP);
        stopped(&t,0);
    }
    puts("7 repeated publications 7 stale jobs refused");
}

static void clear(void) {
    Test t;
    start(&t,0,NULL);
    complete(&t,NULL);
    for (unsigned slot=1;slot<=6;slot++) {
        prepare(&t,slot);
        again(&t,0,0);
        EXPECT(begin(&t,OPEN,NULL),FFO_OK);
        complete(&t,NULL);
    }
    start(&t,0,NULL);
    read_pair(&t,2);
    EXPECT(send_table(&t,0,SEND),FFO_STOP);
    stopped(&t,0);
    puts("7 full zero pairs no table write");
}

static void strict(void) {
    const uint32_t bad[][2]={{6,2},{7,2},{8,0},{8,1},{8,3},{9,2},{0,0},{8,UINT32_MAX}};
    const CRWord bad_plan[][4]={{0,0,0,0},{0,0,UINT32_MAX,0},{UINT32_MAX-1,0,0,0},
                                {1,0,0,UINT32_MAX-2},{1u<<30,1u<<30,1u<<30,1u<<30}};
    Test t;
    for (unsigned i=0;i<8;i++) {
        prepare(&t,5);
        EXPECT(ffo_open(&t.output,&t.queue,&t.job,OPEN,bad[i][0],bad[i][1],
                        t.expected,BYTES,one,NULL),FFO_STOP);
        EXPECT(begin(&t,OPEN,one),FFO_STOP);
        stopped(&t,0);
    }
    for (unsigned i=0;i<5;i++) {
        prepare(&t,5);
        EXPECT(begin(&t,OPEN,bad_plan[i]),FFO_STOP);
        stopped(&t,0);
    }
    for (unsigned i=0;i<12;i++) {
        int clear=i>=8;
        prepare(&t,clear ? 0 : 5);
        const unsigned char *ref=clear || i==2 ? NULL : t.expected;
        unsigned length=clear ? 0 : BYTES;
        const CRWord *plan=clear || i==3 ? NULL : one;
        if (i==4) length--;
        if (i==5) length++;
        if (i==6) length=0;
        if (i==7) t.output.table[CR_WORDS-1]=1;
        if (i==8) ref=t.expected;
        if (i==9) length=BYTES;
        if (i==10) plan=one;
        if (i==11) plan=bad_plan[0];
        EXPECT(ffo_open(&t.output,i==0 ? NULL : &t.queue,i==1 ? NULL : &t.job,
                        OPEN,8,2,ref,length,plan,NULL),FFO_STOP);
        stopped(&t,0);
    }
    prepare(&t,5);
    EXPECT(ffo_open(NULL,&t.queue,&t.job,OPEN,8,2,t.expected,BYTES,one,NULL),FFO_STOP);
    EXPECT(ffo_stop(NULL),FFO_STOP);
    EXPECT(ffo_read(NULL,FFBATCH_MAIN,MAIN,t.copy[0]+1,BYTES),FFO_STOP);
    EXPECT(ffo_send(NULL,0,SEND,write_table,&t),FFO_STOP);
    EXPECT(ffo_finish(NULL,FINISH),FFO_STOP);
    start(&t,5,one);
    EXPECT(begin(&t,OPEN,one),FFO_STOP);
    stopped(&t,0);
    puts("strict R2 plans buffers and one-shot ownership");
}

static void identity(void) {
    Test t;
    unsigned n=0;
#define CHANGE(f) do { prepare(&t,5); t.job.f^=1u; \
    EXPECT(begin(&t,OPEN,one),FFO_STOP); stopped(&t,0); ++n; \
} while (0)
    CHANGE(offer.key.session.boot); CHANGE(offer.key.session.owner);
    CHANGE(offer.key.session.generation); CHANGE(offer.key.session.queue);
    CHANGE(offer.key.serial); CHANGE(offer.key.request); CHANGE(offer.key.source);
    CHANGE(offer.key.target); CHANGE(offer.key.body); CHANGE(offer.key.life);
    CHANGE(offer.key.slot); CHANGE(offer.key.mode);
    CHANGE(offer.node[0].role); CHANGE(offer.node[0].id); CHANGE(offer.node[0].life);
    CHANGE(offer.node[1].role); CHANGE(offer.node[1].id); CHANGE(offer.node[1].life);
    CHANGE(offer.tick); CHANGE(offer.published_before);
    CHANGE(color.epoch); CHANGE(color.source); CHANGE(color.gamma_bank);
    CHANGE(color.color_bank); CHANGE(color.mode); CHANGE(color.slot);
    CHANGE(color.snapshot); CHANGE(deadline);
#undef CHANGE
    CHECK(n==28);
    printf("%u single field job mismatches refused\n",n);
}

static void admission(void) {
    Test t;
    for (unsigned slot=0;slot<=5;slot+=5) {
        const CRWord *plan=slot ? one : NULL;
        for (unsigned part=0;part<4;part++) {
            setup(&t,slot);
            stage(&t,part);
            EXPECT(publish(&t),FFQ_WAIT);
            EXPECT(ffq_prepare(&t.queue,&t.job.offer.key,START,1),FFQ_WAIT);
            EXPECT(begin(&t,OPEN,plan),FFO_STOP);
            stopped(&t,0);
        }
        for (unsigned i=0;i<8;i++) {
            setup(&t,slot);
            FfqPass lease;
            stage(&t,4);
            if (i) EXPECT(publish(&t),FFQ_OK);
            if (i>=2) EXPECT(ffq_prepare(&t.queue,&t.job.offer.key,START,1),FFQ_OK);
            if (i==2) EXPECT(ffq_prepare(&t.queue,&t.job.offer.key,START,0),FFQ_CLOSED);
            if (i==3) {
                FfqJob another=job(2,5,slot);
                another.offer.published_before=4;
                EXPECT(ffq_submit(&t.queue,&another),FFQ_OK);
            }
            if (i==4) previous(&t);
            if (i>=5) {
                EXPECT(ffq_take(&t.queue,START,&lease),FFQ_OK);
                if (i>=6) {
                    EXPECT(ffq_copy(&t.queue,&lease,START,t.copy[0]+1,BYTES),FFQ_OK);
                    EXPECT(ffq_return(&t.queue,&lease,START),FFQ_OK);
                }
                if (i==7) EXPECT(ffq_take(&t.queue,START,&lease),FFQ_OK);
            }
            EXPECT(begin(&t,OPEN,plan),FFO_STOP);
            stopped(&t,0);
            /* A rejected start cannot pretend to release another holder. */
            if (i==5 || i==7) {
                EXPECT(ffq_abort(&t.queue),FFQ_HELD);
                EXPECT(ffq_return(&t.queue,&lease,FINISH),FFQ_CLOSED);
            }
        }
    }
    puts("8 missing stages and 16 inadmissible queue states");
}

static void buffers(void) {
    Test t;
    for (unsigned i=0;i<BYTES;i++) {
        prepare(&t,5);
        t.expected[i]^=(unsigned char)(1u<<(i&7u));
        EXPECT(begin(&t,OPEN,one),FFO_STOP);
        stopped(&t,0);
    }
    for (unsigned second=0;second<2;second++) for (unsigned i=0;i<8;i++) {
        start(&t,5,one);
        read_pair(&t,second);
        unsigned char *dst=t.copy[second]+1;
        uint32_t role=second ? FFBATCH_AUX : FFBATCH_MAIN;
        unsigned capacity=BYTES;
        if (i==0) dst=NULL;
        if (i==1) capacity=BYTES-1;
        if (i==2) capacity=0;
        if (i==3) dst=t.expected;
        if (i==4) dst=t.expected+1;
        if (i==5) role=0;
        if (i==6) role=UINT32_MAX;
        if (i==7) role=second ? FFBATCH_MAIN : FFBATCH_AUX;
        EXPECT(ffo_read(&t.output,role,AUX,dst,capacity),FFO_STOP);
        stopped(&t,0);
        CHECK(!memcmp(t.expected,t.source,BYTES));
        for (unsigned n=0;n<BYTES+2;n++) CHECK(t.copy[second][n]==EDGE);
        check_reads(&t,second);
    }
    for (unsigned i=0;i<3;i++) {
        start(&t,5,one);
        read_pair(&t,1);
        EXPECT(ffo_read(&t.output,FFBATCH_AUX,AUX,t.copy[0]+i,BYTES),FFO_STOP);
        stopped(&t,0);
        check_reads(&t,1);
    }
    start(&t,5,one);
    EXPECT(ffo_read(&t.output,FFBATCH_MAIN,MAIN,t.copy[0]+1,BYTES+1),FFO_OK);
    EXPECT(ffo_read(&t.output,FFBATCH_AUX,AUX,t.copy[1]+1,BYTES+1),FFO_OK);
    check_reads(&t,2);
    EXPECT(send_table(&t,0,SEND),FFO_OK);
    EXPECT(ffo_finish(&t.output,FINISH),FFO_DONE);
    puts("9524 bad reference bytes and independent bounded reader outputs");
}

static void order(void) {
    Test t;
    for (unsigned step=0;step<4;step++) {
        start(&t,5,mixed);
        read_pair(&t,step>1 ? 2 : step);
        if (step==3) {
            EXPECT(send_table(&t,0,SEND),FFO_OK);
            EXPECT(send_table(&t,0,SEND),FFO_OK);
            EXPECT(send_table(&t,2,SEND),FFO_OK);
        }
        EXPECT(ffo_finish(&t.output,FINISH),FFO_STOP);
        stopped(&t,step==3 ? 3 : 0);
    }
    for (unsigned step=0;step<2;step++) {
        start(&t,5,one);
        read_pair(&t,step);
        EXPECT(send_table(&t,0,SEND),FFO_STOP);
        stopped(&t,0);
        start(&t,0,NULL);
        read_pair(&t,step);
        EXPECT(ffo_finish(&t.output,FINISH),FFO_STOP);
        stopped(&t,0);
    }
    start(&t,5,one);
    read_pair(&t,2);
    EXPECT(ffo_read(&t.output,FFBATCH_AUX,AUX,t.copy[1]+1,BYTES),FFO_STOP);
    stopped(&t,0);
    start(&t,5,one);
    read_pair(&t,2);
    EXPECT(send_table(&t,0,SEND),FFO_OK);
    EXPECT(ffo_stop(&t.output),FFO_STOP);
    stopped(&t,1);
    puts("no early completion no write before both returns");
}

static void demand(void) {
    Test t;
    const unsigned invalid[]={1,4,UINT32_MAX};
    for (unsigned i=0;i<3;i++) {
        start(&t,5,mixed);
        read_pair(&t,2);
        EXPECT(send_table(&t,invalid[i],SEND),FFO_STOP);
        stopped(&t,0);
    }
    start(&t,5,mixed);
    read_pair(&t,2);
    EXPECT(ffo_send(&t.output,0,SEND,NULL,&t),FFO_STOP);
    stopped(&t,0);
    for (unsigned ch=0;ch<4;ch++) {
        const CRWord each[]={1,1,1,1};
        start(&t,5,each);
        read_pair(&t,2);
        EXPECT(send_table(&t,ch,SEND),FFO_OK);
        EXPECT(send_table(&t,ch,SEND),FFO_STOP);
        stopped(&t,1);
    }
    puts("channel bounds zero demand missing writer and excess refused");
}

static void unknown(void) {
    const int replies[]={0,-1,2,INT_MAX,INT_MIN};
    const unsigned order[]={3,0,2,0};
    for (unsigned i=0;i<5;i++) for (unsigned at=0;at<4;at++) {
        Test t;
        start(&t,5,mixed);
        read_pair(&t,2);
        for (unsigned n=0;n<at;n++) EXPECT(send_table(&t,order[n],SEND),FFO_OK);
        t.reply=replies[i];
        EXPECT(send_table(&t,order[at],SEND),FFO_STOP);
        t.reply=1;
        EXPECT(send_table(&t,order[at],SEND),FFO_STOP);
        EXPECT(send_table(&t,2,SEND),FFO_STOP);
        stopped(&t,at+1);
    }
    puts("20 unknown write outcomes never retried");
}

static void nested_send(void *p) { Test *t=p; EXPECT(send_table(t,0,SEND),FFO_STOP); }
static void nested_open(void *p) { Test *t=p; EXPECT(begin(t,SEND,mixed),FFO_STOP); }
static void nested_read(void *p) {
    Test *t=p;
    EXPECT(ffo_read(&t->output,FFBATCH_MAIN,SEND,t->copy[0]+1,BYTES),FFO_STOP);
}
static void nested_finish(void *p) { Test *t=p; EXPECT(ffo_finish(&t->output,SEND),FFO_STOP); }
static void nested_stop(void *p) { Test *t=p; EXPECT(ffo_stop(&t->output),FFO_STOP); }
static void mutate_reference(void *p) { Test *t=p; t->expected[LUT]^=1; }
static void mutate_main(void *p) { Test *t=p; t->copy[0][1]^=1; }
static void mutate_aux(void *p) { Test *t=p; t->copy[1][BYTES]^=1; }
static void advance_clock(void *p) { Test *t=p; EXPECT(ffq_tick(&t->queue,SEND+1),FFQ_OK); }
static void cancel_queue(void *p) { Test *t=p; EXPECT(ffq_abort(&t->queue),FFQ_CLOSED); }

static void reentry(void) {
    void (*actions[])(void *)={nested_send,nested_open,nested_read,nested_finish,nested_stop,
                              mutate_reference,mutate_main,mutate_aux,advance_clock,cancel_queue};
    for (unsigned i=0;i<10;i++) {
        Test t;
        start(&t,5,mixed);
        read_pair(&t,2);
        t.during=actions[i];
        EXPECT(send_table(&t,0,SEND),FFO_STOP);
        CHECK(!t.during);
        stopped(&t,1);
    }
    puts("10 reentries or revoked callbacks have no retry");
}

static void revoked(void) {
    const unsigned boundaries[]={0,7279,7280,7855,7856,7903,7904,9523};
    Test t;
    unsigned count=0;
    for (unsigned i=0;i<8;i++) for (unsigned field=0;field<3;field++)
    for (unsigned sent=0;sent<2;sent++) {
        start(&t,5,one);
        read_pair(&t,2);
        if (sent) EXPECT(send_table(&t,0,SEND),FFO_OK);
        unsigned char *p=field ? t.copy[field-1]+1 : t.expected;
        p[boundaries[i]]^=1u;
        if (!sent) EXPECT(send_table(&t,0,SEND),FFO_STOP);
        else EXPECT(ffo_finish(&t.output,FINISH),FFO_STOP);
        stopped(&t,sent);
        ++count;
    }
    for (unsigned slot=0;slot<=5;slot+=5) {
        start(&t,slot,slot ? one : NULL);
        read_pair(&t,1);
        t.copy[0][LUT]^=1;
        EXPECT(ffo_read(&t.output,FFBATCH_AUX,AUX,t.copy[1]+1,BYTES),FFO_STOP);
        stopped(&t,0);
        ++count;
    }
    for (unsigned i=0;i<2;i++) {
        start(&t,0,NULL);
        read_pair(&t,2);
        t.copy[i][BYTES]^=1;
        EXPECT(ffo_finish(&t.output,FINISH),FFO_STOP);
        stopped(&t,0);
        ++count;
    }
    CHECK(count==52);
    printf("%u changed inputs or outputs withdrawn\n",count);
}

static void deadline(void) {
    const unsigned invalid[]={0,START-1,END,UINT32_MAX};
    Test t;
    for (unsigned n=0;n<4;n++) for (unsigned step=0;step<5;step++) {
        unsigned now=invalid[n];
        prepare(&t,5);
        if (!step) EXPECT(begin(&t,now,one),FFO_STOP);
        else {
            EXPECT(begin(&t,OPEN,one),FFO_OK);
            read_pair(&t,step>=3 ? 2 : step-1);
            if (step==1) EXPECT(ffo_read(&t.output,FFBATCH_MAIN,now,t.copy[0]+1,BYTES),FFO_STOP);
            if (step==2) EXPECT(ffo_read(&t.output,FFBATCH_AUX,now,t.copy[1]+1,BYTES),FFO_STOP);
            if (step==3) EXPECT(send_table(&t,0,now),FFO_STOP);
            if (step==4) {
                EXPECT(send_table(&t,0,SEND),FFO_OK);
                EXPECT(ffo_finish(&t.output,now),FFO_STOP);
            }
        }
        stopped(&t,step==4 ? 1 : 0);
    }
    /* After both queue returns there is no queued deadline to enforce.
     * The output owner must still reject a late action or finish. */
    for (unsigned i=0;i<3;i++) {
        start(&t,5,one);
        read_pair(&t,i);
        EXPECT(ffq_tick(&t.queue,END),i==2 ? FFQ_OK : FFQ_CLOSED);
        EXPECT(send_table(&t,0,END),FFO_STOP);
        stopped(&t,0);
    }
    start(&t,0,NULL);
    read_pair(&t,2);
    EXPECT(ffo_finish(&t.output,END),FFO_STOP);
    stopped(&t,0);
    puts("exclusive deadline and nonwrapping monotone owner time");
}

static void owner(void) {
    Test t;
    start(&t,5,one);
    EXPECT(ffq_tick(&t.queue,MAIN),FFQ_OK);
    EXPECT(ffo_read(&t.output,FFBATCH_MAIN,MAIN,t.copy[0]+1,BYTES),FFO_OK);
    EXPECT(ffq_tick(&t.queue,AUX),FFQ_OK);
    EXPECT(ffo_read(&t.output,FFBATCH_AUX,AUX,t.copy[1]+1,BYTES),FFO_OK);
    EXPECT(ffq_tick(&t.queue,SEND),FFQ_OK);
    EXPECT(send_table(&t,0,SEND),FFO_OK);
    EXPECT(ffq_tick(&t.queue,END-1),FFQ_OK);
    EXPECT(ffo_finish(&t.output,END-1),FFO_DONE);
    CHECK(t.calls==1);
    check_reads(&t,2);
    /* An independent forward tick cannot be rolled back by a live action. */
    for (unsigned i=0;i<3;i++) {
        start(&t,5,one);
        read_pair(&t,i);
        EXPECT(ffq_tick(&t.queue,END-1),FFQ_OK);
        if (i<2) EXPECT(ffo_read(&t.output,i ? FFBATCH_AUX : FFBATCH_MAIN,
                                 SEND,t.copy[i]+1,BYTES),FFO_STOP);
        else EXPECT(send_table(&t,0,SEND),FFO_STOP);
        stopped(&t,0);
    }
    for (unsigned i=0;i<2;i++) {
        start(&t,5,one);
        read_pair(&t,i);
        EXPECT(ffq_prepare(&t.queue,&t.job.offer.key,AUX,0),FFQ_CLOSED);
        EXPECT(ffo_read(&t.output,i ? FFBATCH_AUX : FFBATCH_MAIN,
                        AUX,t.copy[i]+1,BYTES),FFO_STOP);
        stopped(&t,0);
    }
    for (unsigned i=0;i<3;i++) {
        start(&t,5,one);
        read_pair(&t,i);
        FfqJob another=job(2,5,1);
        another.offer.published_before=4;
        another.offer.tick=AUX;
        EXPECT(ffq_submit(&t.queue,&another),FFQ_OK);
        if (i<2) EXPECT(ffo_read(&t.output,i ? FFBATCH_AUX : FFBATCH_MAIN,
                                 SEND,t.copy[i]+1,BYTES),FFO_STOP);
        else EXPECT(send_table(&t,0,SEND),FFO_STOP);
        stopped(&t,0);
    }
    puts("forward owner ticks allowed rollback cancellation and added jobs refused");
}

int main(int argc,char **argv) {
    if (argc!=2) return EXIT_FAILURE;
#define CASE(name) if (!strcmp(argv[1],#name)) { name(); return EXIT_SUCCESS; }
    CASE(full)
    CASE(clear)
    CASE(repeats)
    CASE(strict)
    CASE(identity)
    CASE(admission)
    CASE(buffers)
    CASE(order)
    CASE(demand)
    CASE(unknown)
    CASE(reentry)
    CASE(revoked)
    CASE(deadline)
    CASE(owner)
    return EXIT_FAILURE;
}

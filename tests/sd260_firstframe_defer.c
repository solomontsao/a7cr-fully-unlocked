/* Synthetic C11 checks for the host queue. The input vectors and the
 * expected bytes are built here, independently of the queue implementation.
 * This program does not know the private representation of FfQueue. */
#include "firstframe_defer.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(cond) do { if (!(cond)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #cond); exit(EXIT_FAILURE); \
} } while (0)
#define EXPECT(expr,code) do { int actual_=(expr); if (actual_!=(code)) { \
    fprintf(stderr, "line %d: %s gave %d, expected %d\n", __LINE__, #expr, actual_, (code)); \
    exit(EXIT_FAILURE); \
} } while (0)

enum { START=14, NEXT=15, END=25, SIZE=9524 };
_Static_assert(FFQ_SIZE==9524 && FFQ_PARTS==4, "revision 2 colour dimensions");
static const FfBatchSession session={2,13,7,9};
static const uint32_t parts[]={FFQ_GAMMA,FFQ_MATRIX,FFQ_CC1,FFQ_LUT};
static const uint32_t offset[]={0,7280,7856,7904,9524};

static FfqJob job(uint32_t serial, uint32_t target, uint32_t slot) {
    uint32_t mode=slot ? FFBATCH_CUSTOM : FFBATCH_CLEAR;
    FfqJob j={0};
    j.offer.key=(FfBatchKey){session,serial,77+serial,4+target,target,
                             20+serial,serial,mode,slot};
    j.offer.node[0]=(FfBatchNode){FFBATCH_MAIN,100+serial*2,2*serial-1};
    j.offer.node[1]=(FfBatchNode){FFBATCH_AUX,101+serial*2,2*serial};
    j.offer.tick=START;
    j.offer.published_before=3;
    j.color=(FfBatchColor){target,4+target,target&1,(target>>1)&1,mode,slot,500+target};
    j.deadline=END;
    return j;
}

static void open_queue(FfQueue *q) {
    EXPECT(ffq_open(q,session,3,8,2),FFQ_OK);
}

static void start(FfQueue *q, const FfqJob *j) {
    open_queue(q);
    EXPECT(ffq_submit(q,j),FFQ_OK);
}

static void make_table(unsigned char *out, uint32_t slot) {
    for (unsigned i=0;i<SIZE;i++)
        out[i]=slot ? (unsigned char)(73u*i+17u*(i/256)+31u*slot) : 0;
}

static int stage(FfQueue *q,const FfqJob *j,uint32_t now,unsigned index,
                 const unsigned char *table) {
    unsigned char block[7280];
    CHECK(index<4);
    const uint32_t n=offset[index+1]-offset[index];
    CHECK(n<=sizeof block);
    if (!j->color.slot)
        return ffq_stage(q,&j->offer.key,&j->color,now,parts[index],NULL,0);
    memcpy(block,table+offset[index],n);
    int code=ffq_stage(q,&j->offer.key,&j->color,now,parts[index],block,n);
    memset(block,0xa9,n);
    return code;
}

static void four(FfQueue *q,const FfqJob *j,uint32_t now,const unsigned char *table) {
    for (int i=3;i>=0;--i) EXPECT(stage(q,j,now,(unsigned)i,table),FFQ_OK);
}

static int publish(FfQueue *q,const FfqJob *j,uint32_t now,const unsigned char *table) {
    if (!j->color.slot) return ffq_publish(q,&j->offer.key,&j->color,now,NULL,0);
    return ffq_publish(q,&j->offer.key,&j->color,now,table,SIZE);
}

static void ready(FfQueue *q,const FfqJob *j,uint32_t now,const unsigned char *table) {
    four(q,j,now,table);
    EXPECT(publish(q,j,now,table),FFQ_OK);
    EXPECT(ffq_prepare(q,&j->offer.key,now,1),FFQ_OK);
}

static FfqPass take(FfQueue *q,const FfqJob *j,uint32_t now,unsigned index) {
    FfqPass p={0},unused={0};
    EXPECT(ffq_take(q,now,&p),FFQ_OK);
    CHECK(p.pin && p.node.role==j->offer.node[index].role &&
          p.node.life==j->offer.node[index].life && p.node.id==j->offer.node[index].id);
    CHECK(p.key.serial==j->offer.key.serial && p.key.source==j->offer.key.source &&
          p.key.body==j->offer.key.body && p.key.life==j->offer.key.life &&
          p.key.target==j->offer.key.target && p.key.request==j->offer.key.request);
    CHECK(p.color.epoch==j->color.epoch && p.color.snapshot==j->color.snapshot &&
          p.color.gamma_bank==j->color.gamma_bank && p.color.color_bank==j->color.color_bank &&
          p.color.mode==j->color.mode && p.color.slot==j->color.slot);
    EXPECT(ffq_take(q,now,&unused),FFQ_WAIT);
    return p;
}

static void copy(FfQueue *q,const FfqPass *p,uint32_t now,const unsigned char *expected) {
    unsigned char private_bytes[SIZE+2];
    memset(private_bytes,0x7e,sizeof private_bytes);
    EXPECT(ffq_copy(q,p,now,private_bytes+1,SIZE),FFQ_OK);
    CHECK(private_bytes[0]==0x7e && private_bytes[SIZE+1]==0x7e);
    CHECK(!memcmp(private_bytes+1,expected,SIZE));
    memset(private_bytes,0xeb,sizeof private_bytes);
}

static void both(FfQueue *q,const FfqJob *j,uint32_t now,const unsigned char *expected) {
    FfqPass main=take(q,j,now,0);
    copy(q,&main,now,expected);
    EXPECT(ffq_return(q,&main,now),FFQ_OK);
    FfqPass aux=take(q,j,now,1);
    CHECK(main.pin==aux.pin);
    EXPECT(ffq_return(q,&main,now),FFQ_INVALID);
    copy(q,&aux,now,expected);
    EXPECT(ffq_return(q,&aux,now),j->color.slot ? FFQ_CUSTOM : FFQ_CLEARED);
}

static void formats(void) {
    const uint32_t bad[][2]={{6,1},{7,2},{8,0},{8,1},{8,3},{9,2},{0,2},{8,UINT32_MAX}};
    for (unsigned i=0;i<sizeof bad/sizeof bad[0];i++) {
        FfQueue q={0};
        EXPECT(ffq_open(&q,session,3,bad[i][0],bad[i][1]),FFQ_INVALID);
    }
    FfQueue q={0};
    open_queue(&q);
    EXPECT(ffq_open(&q,session,3,8,2),FFQ_INVALID);
    FfqPass out={0};
    EXPECT(ffq_take(&q,START,&out),FFQ_WAIT);
    FfqJob skip=job(1,5,5);
    EXPECT(ffq_submit(&q,&skip),FFQ_INVALID);
    FfqJob old=job(1,3,5);
    EXPECT(ffq_submit(&q,&old),FFQ_INVALID);
    FfqJob good=job(1,4,5);
    EXPECT(ffq_submit(&q,&good),FFQ_OK);
    EXPECT(ffq_submit(&q,&good),FFQ_INVALID);
    puts("strict revision and first target");
}

static void orders(void) {
    unsigned total=0;
    for (unsigned slot=0;slot<=6;slot++) {
        unsigned char expected[SIZE],independent[SIZE];
        make_table(expected,slot);
        for (unsigned a=0;a<4;a++) for (unsigned b=0;b<4;b++)
        for (unsigned c=0;c<4;c++) for (unsigned d=0;d<4;d++) {
            if (((1u<<a)|(1u<<b)|(1u<<c)|(1u<<d))!=15) continue;
            unsigned order[4]={a,b,c,d};
            FfQueue q={0};
            FfqJob j=job(1,4,slot);
            FfqPass p={0};
            start(&q,&j);
            memcpy(independent,expected,SIZE);
            for (unsigned i=0;i<4;i++) {
                EXPECT(publish(&q,&j,START+i,independent),FFQ_WAIT);
                EXPECT(ffq_prepare(&q,&j.offer.key,START+i,1),FFQ_WAIT);
                EXPECT(ffq_take(&q,START+i,&p),FFQ_WAIT);
                EXPECT(stage(&q,&j,START+i,order[i],expected),FFQ_OK);
            }
            EXPECT(ffq_take(&q,18,&p),FFQ_WAIT);
            EXPECT(publish(&q,&j,18,independent),FFQ_OK);
            memset(independent,0x81,SIZE);
            EXPECT(ffq_take(&q,18,&p),FFQ_WAIT);
            EXPECT(ffq_prepare(&q,&j.offer.key,19,1),FFQ_OK);
            both(&q,&j,20,expected);
            EXPECT(ffq_take(&q,20,&p),FFQ_WAIT);
            ++total;
        }
    }
    CHECK(total==168);
    printf("%u stage orders across six slots and clear\n",total);
}

static void malformed(void) {
    unsigned char table[SIZE+1];
    make_table(table,5);
    table[SIZE]=0;
    FfqJob j=job(1,4,5);
    unsigned failures=0;
    for (unsigned i=0;i<4;i++) for (unsigned kind=0;kind<4;kind++) {
        FfQueue q={0};
        start(&q,&j);
        if (kind==3) EXPECT(stage(&q,&j,START,i,table),FFQ_OK);
        uint32_t length=offset[i+1]-offset[i];
        if (kind==0) length--;
        if (kind==1) length++;
        EXPECT(ffq_stage(&q,&j.offer.key,&j.color,START,parts[i],
                         kind==2 ? NULL : table,length),FFQ_CLOSED);
        EXPECT(ffq_tick(&q,NEXT),FFQ_CLOSED);
        ++failures;
    }
    for (unsigned kind=0;kind<5;kind++) {
        FfQueue q={0};
        start(&q,&j);
        four(&q,&j,START,table);
        unsigned char other[SIZE+1];
        memcpy(other,table,sizeof other);
        uint32_t n=kind==0 ? SIZE-1 : kind==1 ? SIZE+1 : SIZE;
        if (kind==3) other[0]^=1;
        if (kind==4) other[SIZE-1]^=1;
        EXPECT(ffq_publish(&q,&j.offer.key,&j.color,NEXT,kind==2 ? NULL : other,n),FFQ_CLOSED);
        ++failures;
    }
    FfqJob clear=job(1,4,0);
    for (unsigned i=0;i<=4;i++) {
        FfQueue q={0};
        start(&q,&clear);
        if (i==4) {
            four(&q,&clear,START,table);
            EXPECT(ffq_publish(&q,&clear.offer.key,&clear.color,NEXT,table,0),FFQ_CLOSED);
        } else {
            EXPECT(ffq_stage(&q,&clear.offer.key,&clear.color,START,parts[i],table,0),FFQ_CLOSED);
        }
        ++failures;
    }
    FfQueue invalid={0};
    start(&invalid,&j);
    EXPECT(ffq_stage(&invalid,&j.offer.key,&j.color,START,UINT32_MAX,table,0),FFQ_CLOSED);
    CHECK(failures==26);
    puts("27 malformed stages and independent inputs");
}

static void repeated(void) {
    unsigned char input[SIZE],ref[SIZE];
    make_table(input,5);
    memcpy(ref,input,SIZE);
    FfqJob first=job(1,4,5),again=job(2,4,5);
    again.offer.tick=NEXT;
    again.offer.published_before=4;
    /* A mismatch at any one byte must disqualify the repeat. Each iteration
     * owns a fresh queue. A successful first pass alone cannot qualify it. */
    for (unsigned i=0;i<SIZE;i++) {
        FfQueue q={0};
        start(&q,&first);
        ready(&q,&first,START,input);
        both(&q,&first,START,input);
        EXPECT(ffq_submit(&q,&again),FFQ_OK);
        ref[i]^=(unsigned char)(1u<<(i%8));
        EXPECT(publish(&q,&again,NEXT,ref),FFQ_CLOSED);
        ref[i]=input[i];
        FfqPass p={0};
        EXPECT(ffq_take(&q,NEXT,&p),FFQ_CLOSED);
    }
    FfQueue q={0};
    start(&q,&first);
    ready(&q,&first,START,input);
    both(&q,&first,START,input);
    FfqJob conflict=again;
    conflict.color.snapshot++;
    EXPECT(ffq_submit(&q,&conflict),FFQ_INVALID);
    conflict=again;
    conflict.color.gamma_bank^=1;
    EXPECT(ffq_submit(&q,&conflict),FFQ_INVALID);
    EXPECT(ffq_submit(&q,&again),FFQ_OK);
    EXPECT(stage(&q,&again,NEXT,0,input),FFQ_CLOSED);
    puts("9524 repeat byte mismatches and stale metadata");
}

static void fifo(void) {
    FfQueue q={0};
    /* Real new generation, two passes on a repeat, clear, repeated clear,
     * then a new custom generation after the circular buffer wraps. */
    FfqJob jobs[]={job(1,4,5),job(2,4,5),job(3,5,0),job(4,5,0),job(5,6,2)};
    unsigned char expected[SIZE];
    make_table(expected,5);
    open_queue(&q);
    for (unsigned i=0;i<4;i++) EXPECT(ffq_submit(&q,&jobs[i]),FFQ_OK);
    EXPECT(ffq_submit(&q,&jobs[4]),FFQ_WAIT);
    for (unsigned i=1;i<4;i++) {
        EXPECT(stage(&q,&jobs[i],START,0,expected),FFQ_WAIT);
        EXPECT(publish(&q,&jobs[i],START,expected),FFQ_WAIT);
        EXPECT(ffq_prepare(&q,&jobs[i].offer.key,START,1),FFQ_WAIT);
    }
    for (unsigned i=0;i<5;i++) {
        const FfqJob *j=&jobs[i];
        make_table(expected,j->color.slot);
        uint32_t now=NEXT+i;
        if (i%2==0) four(&q,j,now,expected);
        EXPECT(publish(&q,j,now,expected),FFQ_OK);
        EXPECT(ffq_prepare(&q,&j->offer.key,now,1),FFQ_OK);
        both(&q,j,now,expected);
        if (!i) {
            jobs[4].offer.tick=now;
            jobs[4].offer.published_before=4;
            EXPECT(ffq_submit(&q,&jobs[4]),FFQ_OK);
        }
    }
    FfqPass leftover={0};
    EXPECT(ffq_take(&q,20,&leftover),FFQ_WAIT);
    EXPECT(ffq_abort(&q),FFQ_CLOSED);
    puts("4 pairs plus wrap custom repeat clear repeat custom");
}

static void rejected(void) {
    unsigned char table[SIZE];
    make_table(table,5);
    FfqJob first=job(1,4,5),queued=job(2,5,6);
    unsigned finish=0;
    for (unsigned n=0;n<6;n++) {
        FfQueue q={0};
        FfqPass p={0};
        start(&q,&first);
        EXPECT(ffq_submit(&q,&queued),FFQ_OK);
        const FfBatchKey *key=n==4 ? &queued.offer.key : &first.offer.key;
        if (n==1) EXPECT(stage(&q,&first,START,0,table),FFQ_OK);
        if (n==2 || n==3 || n==5) four(&q,&first,START,table);
        if (n==3 || n==5) EXPECT(publish(&q,&first,NEXT,table),FFQ_OK);
        if (n==5) EXPECT(ffq_prepare(&q,key,NEXT,1),FFQ_OK);
        EXPECT(ffq_prepare(&q,key,NEXT,0),FFQ_CLOSED);
        EXPECT(ffq_take(&q,NEXT,&p),FFQ_CLOSED);
        EXPECT(ffq_submit(&q,&queued),FFQ_CLOSED);
        ++finish;
    }
    /* Matches the observed software refusal timing without turning
     * an empty queue or a callback return into preparation evidence. */
    for (unsigned mode=0;mode<2;mode++) {
        FfQueue q={0};
        FfqJob j=job(1,4,mode ? 5 : 0);
        start(&q,&j);
        EXPECT(ffq_prepare(&q,&j.offer.key,START,0),FFQ_CLOSED);
        FfqPass p={0};
        EXPECT(ffq_take(&q,NEXT,&p),FFQ_CLOSED);
        ++finish;
    }
    printf("%u preparation failures closed\n",finish);
}

static void interrupted(void) {
    unsigned char expected[SIZE],out[SIZE];
    make_table(expected,5);
    FfqJob j=job(1,4,5),later=job(2,5,6);
    unsigned seen=0;
    for (unsigned stop=0;stop<5;stop++) for (unsigned role=0;role<2;role++)
    for (unsigned copied=0;copied<2;copied++) {
        FfQueue q={0};
        start(&q,&j);
        EXPECT(ffq_submit(&q,&later),FFQ_OK);
        ready(&q,&j,NEXT,expected);
        FfqPass p=take(&q,&j,NEXT,0);
        if (role) {
            copy(&q,&p,NEXT,expected);
            EXPECT(ffq_return(&q,&p,NEXT),FFQ_OK);
            p=take(&q,&j,NEXT,1);
        }
        if (copied) copy(&q,&p,NEXT,expected);
        EXPECT(ffq_tick(&q,END-1),FFQ_OK);
        if (!stop) EXPECT(ffq_abort(&q),FFQ_HELD);
        if (stop==1) EXPECT(ffq_tick(&q,END),FFQ_HELD);
        if (stop==2) EXPECT(ffq_prepare(&q,&j.offer.key,END-1,0),FFQ_HELD);
        if (stop==3) EXPECT(ffq_prepare(&q,&later.offer.key,END-1,0),FFQ_HELD);
        if (stop==4) EXPECT(ffq_tick(&q,NEXT),FFQ_HELD);
        FfqPass wrong=p,unused={0};
        wrong.pin++;
        EXPECT(ffq_return(&q,&wrong,END),FFQ_INVALID);
        EXPECT(ffq_abort(&q),FFQ_HELD);
        for (uint32_t t=0;t<64;t++) EXPECT(ffq_tick(&q,END+t),FFQ_HELD);
        EXPECT(ffq_take(&q,END+64,&unused),FFQ_HELD);
        memset(out,0x91,sizeof out);
        EXPECT(ffq_copy(&q,&p,END+64,out,SIZE),FFQ_HELD);
        for (unsigned i=0;i<SIZE;i++) CHECK(out[i]==0x91);
        EXPECT(ffq_return(&q,&p,END+65),FFQ_CLOSED);
        EXPECT(ffq_return(&q,&p,END+66),FFQ_INVALID);
        EXPECT(ffq_tick(&q,END+67),FFQ_CLOSED);
        ++seen;
    }
    printf("%u interrupted passes held to exact return\n",seen);
}

static void expiry(void) {
    unsigned char table[SIZE];
    make_table(table,5);
    FfqJob j=job(1,4,5);
    for (unsigned first_late=0;first_late<2;first_late++) {
        FfQueue q={0};
        start(&q,&j);
        ready(&q,&j,NEXT,table);
        FfqPass p=take(&q,&j,NEXT,0);
        copy(&q,&p,NEXT,table);
        if (!first_late) {
            EXPECT(ffq_return(&q,&p,NEXT),FFQ_OK);
            p=take(&q,&j,NEXT,1);
            copy(&q,&p,NEXT,table);
        }
        EXPECT(ffq_return(&q,&p,END),FFQ_CLOSED);
    }
    FfQueue at={0};
    start(&at,&j);
    EXPECT(ffq_tick(&at,END-1),FFQ_OK);
    EXPECT(ffq_tick(&at,END),FFQ_CLOSED);
    FfQueue before={0};
    start(&before,&j);
    EXPECT(ffq_tick(&before,START-1),FFQ_CLOSED);
    FfQueue dates={0};
    open_queue(&dates);
    FfqJob bad=j;
    bad.deadline=START;
    EXPECT(ffq_submit(&dates,&bad),FFQ_INVALID);
    EXPECT(ffq_submit(&dates,&j),FFQ_OK);
    FfqJob second=job(2,5,4);
    second.deadline--;
    EXPECT(ffq_submit(&dates,&second),FFQ_INVALID);
    second.deadline++;
    EXPECT(ffq_submit(&dates,&second),FFQ_OK);
    EXPECT(ffq_abort(&dates),FFQ_CLOSED);
    FfQueue edge={0};
    open_queue(&edge);
    j.offer.tick=UINT32_MAX-1;
    j.deadline=UINT32_MAX;
    EXPECT(ffq_submit(&edge,&j),FFQ_OK);
    EXPECT(ffq_tick(&edge,UINT32_MAX),FFQ_CLOSED);
    puts("exclusive deadline monotone time no wrap");
}

static void identity(void) {
    unsigned char expected[SIZE],out[SIZE];
    make_table(expected,5);
    memset(out,0xb4,sizeof out);
    FfQueue q={0};
    FfqJob j=job(1,4,5);
    start(&q,&j);
    FfBatchKey other=j.offer.key;
    other.target--;
    /* Late records from another generation cannot expire this operation. */
    EXPECT(ffq_stage(&q,&other,&j.color,END,0,expected,7280),FFQ_INVALID);
    EXPECT(ffq_publish(&q,&other,&j.color,END,expected,SIZE),FFQ_INVALID);
    EXPECT(ffq_prepare(&q,&other,END,0),FFQ_INVALID);
    ready(&q,&j,NEXT,expected);
    FfqPass p=take(&q,&j,NEXT,0);
    unsigned count=0;
#define WRONG(field) do { FfqPass bad=p; bad.field^=1u; \
    EXPECT(ffq_copy(&q,&bad,END,out,SIZE),FFQ_INVALID); \
    EXPECT(ffq_return(&q,&bad,END),FFQ_INVALID); ++count; \
} while (0)
    WRONG(key.session.boot); WRONG(key.session.owner);
    WRONG(key.session.generation); WRONG(key.session.queue);
    WRONG(key.serial); WRONG(key.request); WRONG(key.source); WRONG(key.target);
    WRONG(key.body); WRONG(key.life); WRONG(key.mode); WRONG(key.slot);
    WRONG(color.epoch); WRONG(color.source); WRONG(color.gamma_bank);
    WRONG(color.color_bank); WRONG(color.mode); WRONG(color.slot); WRONG(color.snapshot);
    WRONG(node.role); WRONG(node.id); WRONG(node.life); WRONG(pin);
#undef WRONG
    CHECK(count==23);
    EXPECT(ffq_copy(&q,&p,NEXT,out,SIZE-1),FFQ_INVALID);
    EXPECT(ffq_copy(&q,&p,NEXT,NULL,SIZE),FFQ_INVALID);
    copy(&q,&p,NEXT,expected);
    EXPECT(ffq_copy(&q,&p,NEXT,out,SIZE),FFQ_INVALID);
    for (unsigned i=0;i<SIZE;i++) CHECK(out[i]==0xb4);
    EXPECT(ffq_return(&q,&p,NEXT),FFQ_OK);
    FfqPass aux=take(&q,&j,NEXT,1);
    EXPECT(ffq_copy(&q,&p,NEXT,out,SIZE),FFQ_INVALID);
    copy(&q,&aux,NEXT,expected);
    EXPECT(ffq_return(&q,&aux,NEXT),FFQ_CUSTOM);
    FfqJob next=job(2,5,5);
    next.offer.tick=NEXT;
    next.offer.published_before=4;
    next.offer.key.body=j.offer.key.body;
    next.offer.key.request=j.offer.key.request;
    for (unsigned i=0;i<2;i++) next.offer.node[i].id=j.offer.node[i].id;
    EXPECT(ffq_submit(&q,&next),FFQ_OK);
    EXPECT(ffq_return(&q,&aux,NEXT),FFQ_INVALID);
    EXPECT(ffq_prepare(&q,&j.offer.key,NEXT,0),FFQ_INVALID);
    EXPECT(ffq_publish(&q,&j.offer.key,&j.color,NEXT,expected,SIZE),FFQ_INVALID);
    /* A current key paired with an earlier colour must terminate the session. */
    EXPECT(ffq_stage(&q,&next.offer.key,&j.color,NEXT,0,expected,7280),FFQ_CLOSED);
    printf("%u token mutations and previous colour\n",count);
}

static void missing(void) {
    unsigned char table[SIZE];
    for (unsigned slot=0;slot<=5;slot+=5) for (unsigned i=0;i<2;i++) {
        FfQueue q={0};
        FfqJob j=job(1,4,slot);
        make_table(table,slot);
        start(&q,&j);
        ready(&q,&j,START,table);
        FfqPass p=take(&q,&j,START,0);
        if (i) {
            copy(&q,&p,START,table);
            EXPECT(ffq_return(&q,&p,NEXT),FFQ_OK);
            p=take(&q,&j,NEXT,1);
        }
        EXPECT(ffq_return(&q,&p,NEXT),FFQ_CLOSED);
        EXPECT(ffq_tick(&q,NEXT),FFQ_CLOSED);
    }
    puts("4 absent copies never credited");
}

/* Rejected offers do not supply the time for a live callback. The accepted
 * job at 15 must still copy at 16 even if a stale offer claimed 24 or 25. */
static void rejected_clock(void) {
    unsigned char table[SIZE];
    make_table(table,5);
    unsigned checked=0;
    for (uint32_t at=END-1;at<=END;at++) for (unsigned i=0;i<18;i++) {
        FfQueue q={0};
        FfqJob j=job(1,4,5);
        start(&q,&j);
        ready(&q,&j,NEXT,table);
        FfqPass active=take(&q,&j,NEXT,0);
        FfqJob bad=job(2,5,6);
        if (i==0) bad=j;
        if (i==1) bad=job(2,6,6);
        if (i==2) bad=job(2,4,5);
        bad.offer.tick=at;
        bad.offer.published_before=4;
        bad.deadline=END+1;
        switch (i) {
        case 0: case 1: break; /* duplicate key, skipped target */
        case 2: ++bad.color.snapshot; break;
        case 3: bad.offer.key.serial=j.offer.key.serial; break;
        case 4: bad.offer.key.body=j.offer.key.body; break;
        case 5: bad.offer.key.life=j.offer.key.life; break;
        case 6: bad.offer.node[0].id=j.offer.node[1].id; break;
        case 7: bad.offer.node[1].life=j.offer.node[1].life; break;
        case 8: bad.offer.node[0].role=FFBATCH_AUX; break;
        case 9: bad.offer.published_before=3; break;
        case 10: bad.offer.key.request=0; break;
        case 11: bad.offer.key.source=bad.color.source=j.color.source; break;
        case 12: bad.color.snapshot=j.color.snapshot; break;
        case 13: bad.offer.key.slot=bad.color.slot=7; break;
        case 14: bad.offer.node[1].id=bad.offer.node[0].id; break;
        case 15: bad.offer.node[0].life=bad.offer.node[1].life; break;
        case 16: bad.color.gamma_bank=2; break;
        case 17: bad.offer.key.mode=bad.color.mode=FFBATCH_CLEAR; break;
        }
        EXPECT(ffq_submit(&q,&bad),FFQ_INVALID);
        copy(&q,&active,16,table);
        EXPECT(ffq_return(&q,&active,16),FFQ_OK);
        FfqPass aux=take(&q,&j,16,1);
        copy(&q,&aux,16,table);
        EXPECT(ffq_return(&q,&aux,16),FFQ_CUSTOM);
        FfqPass no_extra={0};
        EXPECT(ffq_take(&q,16,&no_extra),FFQ_WAIT);
        ++checked;
    }
    FfQueue full={0};
    FfqJob first=job(1,4,5);
    start(&full,&first);
    for (uint32_t i=2;i<=4;i++) {
        FfqJob live=job(i,i+3,5);
        EXPECT(ffq_submit(&full,&live),FFQ_OK);
    }
    FfqJob extra=job(5,8,5);
    extra.deadline=END+1;
    extra.offer.tick=END-1;
    EXPECT(ffq_submit(&full,&extra),FFQ_WAIT);
    extra.offer.tick=END;
    EXPECT(ffq_submit(&full,&extra),FFQ_WAIT);
    ready(&full,&first,NEXT,table);
    FfqPass p=take(&full,&first,NEXT,0);
    copy(&full,&p,16,table);
    EXPECT(ffq_tick(&full,END),FFQ_HELD);
    EXPECT(ffq_return(&full,&p,END+1),FFQ_CLOSED);
    /* Unlike a stale offer, a valid later admission carries authoritative
     * time. It cannot bring an expired outstanding callback back to life. */
    FfQueue late={0};
    start(&late,&first);
    ready(&late,&first,NEXT,table);
    p=take(&late,&first,NEXT,0);
    FfqJob accepted=job(2,5,6);
    accepted.offer.published_before=4;
    accepted.offer.tick=END;
    accepted.deadline=END+1;
    EXPECT(ffq_submit(&late,&accepted),FFQ_HELD);
    EXPECT(ffq_return(&late,&p,END+1),FFQ_CLOSED);
    CHECK(checked==36);
    puts("36 invalid offers and two full refusals preserve time");
}

/* Execution of the live pass, not a malformed copy request, supplies time.
 * Try rollback, zero, just before expiry and the exact deadline independently
 * on both workers. A repeated successful copy must never get a second write. */
static void copy_clock(void) {
    const uint32_t stale[]={0,START,END-1,END};
    unsigned char table[SIZE],sentinel[SIZE+2];
    unsigned errors=0;
    for (unsigned mode=0;mode<2;mode++) for (unsigned role=0;role<2;role++)
    for (unsigned t=0;t<sizeof stale/sizeof stale[0];t++) {
        FfQueue q={0};
        FfqJob j=job(1,4,mode ? 5 : 0);
        make_table(table,j.color.slot);
        start(&q,&j);
        ready(&q,&j,NEXT,table);
        FfqPass p=take(&q,&j,NEXT,0);
        if (role) {
            copy(&q,&p,NEXT,table);
            EXPECT(ffq_return(&q,&p,NEXT),FFQ_OK);
            p=take(&q,&j,NEXT,1);
        }
        memset(sentinel,0x67,sizeof sentinel);
        EXPECT(ffq_copy(&q,&p,stale[t],NULL,SIZE),FFQ_INVALID);
        EXPECT(ffq_copy(&q,&p,stale[t],sentinel+1,0),FFQ_INVALID);
        EXPECT(ffq_copy(&q,&p,stale[t],sentinel+1,SIZE-1),FFQ_INVALID);
        for (unsigned i=0;i<sizeof sentinel;i++) CHECK(sentinel[i]==0x67);
        EXPECT(ffq_copy(&q,&p,16,sentinel+1,SIZE+1),FFQ_OK);
        CHECK(sentinel[0]==0x67 && sentinel[SIZE+1]==0x67);
        CHECK(!memcmp(sentinel+1,table,SIZE));
        memset(sentinel,0x52,sizeof sentinel);
        EXPECT(ffq_copy(&q,&p,stale[t],sentinel+1,SIZE),FFQ_INVALID);
        for (unsigned i=0;i<sizeof sentinel;i++) CHECK(sentinel[i]==0x52);
        errors+=4;
        if (!role) {
            EXPECT(ffq_return(&q,&p,17),FFQ_OK);
            p=take(&q,&j,17,1);
            copy(&q,&p,17,table);
        }
        EXPECT(ffq_return(&q,&p,17),mode ? FFQ_CUSTOM : FFQ_CLEARED);
    }
    /* A well-formed late copy must observe the real deadline, even if
     * ffq_tick was not called independently between take and copy. */
    FfQueue q={0};
    FfqJob j=job(1,4,5);
    start(&q,&j);
    ready(&q,&j,NEXT,table);
    FfqPass p=take(&q,&j,NEXT,0);
    memset(sentinel,0x46,sizeof sentinel);
    EXPECT(ffq_copy(&q,&p,END,sentinel,SIZE),FFQ_HELD);
    for (unsigned i=0;i<sizeof sentinel;i++) CHECK(sentinel[i]==0x46);
    EXPECT(ffq_return(&q,&p,END+1),FFQ_CLOSED);
    printf("%u rejected copies preserve time and output\n",errors);
}

int main(int argc,char **argv) {
    if (argc!=2) return EXIT_FAILURE;
    if (!strcmp(argv[1],"formats")) formats();
    else if (!strcmp(argv[1],"orders")) orders();
    else if (!strcmp(argv[1],"malformed")) malformed();
    else if (!strcmp(argv[1],"repeated")) repeated();
    else if (!strcmp(argv[1],"fifo")) fifo();
    else if (!strcmp(argv[1],"rejected")) rejected();
    else if (!strcmp(argv[1],"interrupted")) interrupted();
    else if (!strcmp(argv[1],"expiry")) expiry();
    else if (!strcmp(argv[1],"identity")) identity();
    else if (!strcmp(argv[1],"missing")) missing();
    else if (!strcmp(argv[1],"rejected-clock")) rejected_clock();
    else if (!strcmp(argv[1],"copy-clock")) copy_clock();
    else return EXIT_FAILURE;
    return EXIT_SUCCESS;
}

/* Synthetic host receipts only. Every assertion must run in all builds. */
#ifdef NDEBUG
#error Tests require assertions.
#endif
#include "firstframe_batch.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

enum {
    READY, PUBLISH, PIN, DELIVER, ENTER1, READ1, LEFT1, ENTER2, READ2, LEFT2,
    POOL1, POOL2, UNPIN, BODY, STEPS
};
typedef struct { FfBatchOffer offer; FfBatchColor color; uint32_t pin; } Pair;
static const FfBatchSession session={22,8,70,2};

static Pair sample(uint32_t i) {
    Pair p={0};
    p.offer.key=(FfBatchKey){session,i,78,7+i,3+i,90+i,200+i,FFBATCH_CUSTOM,5};
    p.offer.node[0]=(FfBatchNode){FFBATCH_MAIN,10+2*i,2*i-1};
    p.offer.node[1]=(FfBatchNode){FFBATCH_AUX,11+2*i,2*i};
    p.offer.tick=14;
    p.offer.published_before=3;
    p.color=(FfBatchColor){3+i,7+i,0,0,FFBATCH_CUSTOM,5,100+i};
    p.pin=500+i;
    return p;
}

static FfBatchEvent event(const Pair *p, int i) {
    static const uint32_t kinds[STEPS]={
        FFBATCH_PREPARED,FFBATCH_PUBLISHED,FFBATCH_PINNED,FFBATCH_DELIVERED,
        FFBATCH_ENTERED,FFBATCH_READ,FFBATCH_LEFT,FFBATCH_ENTERED,FFBATCH_NO_READ,FFBATCH_LEFT,
        FFBATCH_REPOOLED,FFBATCH_REPOOLED,FFBATCH_UNPINNED,FFBATCH_BODY_RETURNED
    };
    assert(i>=0 && i<STEPS);
    FfBatchEvent e={0};
    e.key=p->offer.key;
    e.tick=15;
    e.kind=kinds[i];
    if (i==READY) e.tick=p->offer.tick;
    if (i>=ENTER1 && i<=POOL2) e.node=p->offer.node[(i>=ENTER2 && i<=LEFT2)||i==POOL2];
    if (i==PUBLISH || i==PIN || i==READ1 || i==UNPIN) e.color=p->color;
    if (i==PIN || i==READ1 || i==UNPIN) e.pin=p->pin;
    if (i==READ1 && p->color.mode==FFBATCH_CLEAR) e.kind=FFBATCH_CLEARED;
    if (i==POOL1 || i==POOL2) {
        e.free_before=i==POOL1 ? 12 : 13;
        e.free_after=e.free_before+1;
    }
    return e;
}

static enum FfBatchResult send(FfBatchQueue *q, const Pair *p, int i) {
    FfBatchEvent e=event(p,i);
    return ffbatch_accept(q,&e);
}

static enum FfBatchResult simple(FfBatchQueue *q, const Pair *p, uint32_t kind) {
    FfBatchEvent e={0};
    e.key=p->offer.key;
    e.kind=kind;
    e.tick=q->clock;
    return ffbatch_accept(q,&e);
}

static void begin(FfBatchQueue *q, const Pair *p) {
    *q=(FfBatchQueue){0};
    assert(ffbatch_open(q,session,3));
    assert(ffbatch_push(q,&p->offer)==FFBATCH_RECORDED);
}

static void range(FfBatchQueue *q, const Pair *p, int a, int b, enum FfBatchResult r) {
    for (int i=a; i<b; ++i) assert(send(q,p,i)==r);
}

static void positive(void) {
    FfBatchQueue q;
    Pair p=sample(1);
    begin(&q,&p);
    FfBatchRecord b;
    FfBatchOffer original=p.offer;
    p.offer.node[0].id=9999;
    p.offer.key.source=999;
    assert(ffbatch_peek(&q,&b) && b.offer.key.source==8 && b.offer.node[0].id==12);
    b.offer.node[0].id=42;
    p.offer=original;
    assert(ffbatch_peek(&q,&b) && b.offer.node[0].id==12 && b.offer.key.request==78);
    assert(!b.published.snapshot && b.offer.published_before==3 && b.offer.key.target==4);
    range(&q,&p,READY,POOL1,FFBATCH_RECORDED);
    assert(ffbatch_peek(&q,&b) && b.left==3 && !b.repooled && !b.pin_ended);
    assert(b.seen==FFBATCH_MAIN && b.skipped==FFBATCH_AUX && b.pin==p.pin);
    assert(send(&q,&p,POOL1)==FFBATCH_RECORDED);
    assert(ffbatch_peek(&q,&b) && b.repooled==FFBATCH_MAIN && !b.pin_ended);
    range(&q,&p,POOL2,BODY,FFBATCH_RECORDED);
    assert(ffbatch_peek(&q,&b) && b.repooled==3 && b.pin_ended);
    assert(send(&q,&p,BODY)==FFBATCH_CUSTOM_REVIEWED);
    assert(!q.count && !ffbatch_peek(&q,&b) && send(&q,&p,BODY)==FFBATCH_REFUSED);

    /* The auxiliary role may itself read, but requires its own proof. */
    p.color.color_bank=1;
    begin(&q,&p);
    range(&q,&p,0,READ2,FFBATCH_RECORDED);
    FfBatchEvent e=event(&p,READ1);
    e.node=p.offer.node[1];
    assert(ffbatch_accept(&q,&e)==FFBATCH_RECORDED);
    range(&q,&p,LEFT2,BODY,FFBATCH_RECORDED);
    assert(ffbatch_peek(&q,&b) && b.seen==3 && !b.skipped);
    assert(send(&q,&p,BODY)==FFBATCH_CUSTOM_REVIEWED);

    p.offer.key.mode=p.color.mode=FFBATCH_CLEAR;
    p.offer.key.slot=p.color.slot=0;
    p.color.gamma_bank=1;
    begin(&q,&p);
    range(&q,&p,0,BODY,FFBATCH_RECORDED);
    assert(send(&q,&p,BODY)==FFBATCH_CLEAR_REVIEWED);
    puts("custom auxiliary clear");
}

static void failed(void) {
    FfBatchQueue q;
    Pair p=sample(1);
    FfBatchRecord b;
    begin(&q,&p);
    assert(simple(&q,&p,FFBATCH_PREP_FAILED)==FFBATCH_CLEANUP_ONLY);
    /* Reconstructed timing with synthetic tokens. No pin or read evidence. */
    assert(send(&q,&p,PUBLISH)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,DELIVER)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,ENTER1)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,LEFT1)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,ENTER2)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,LEFT2)==FFBATCH_CLEANUP_ONLY);
    assert(ffbatch_peek(&q,&b) && b.left==3 && b.unusable && !b.pin && !b.seen);
    assert(!b.prepared && b.published.epoch==4 && b.offer.tick==14 && q.clock==15);
    assert(send(&q,&p,BODY)==FFBATCH_REFUSED && q.count==1);
    /* Additional invented cleanup proof, not part of the observation above. */
    range(&q,&p,POOL1,UNPIN,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_REFUSED && q.count==1);
    assert(simple(&q,&p,FFBATCH_NO_PIN)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
    /* Ideal later evidence cannot override an earlier failed prepare. */
    begin(&q,&p);
    assert(simple(&q,&p,FFBATCH_PREP_FAILED)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,READY)==FFBATCH_REFUSED);
    range(&q,&p,PUBLISH,BODY,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
    /* No main read, even with a fully observed auxiliary read. */
    begin(&q,&p);
    range(&q,&p,0,READ1,FFBATCH_RECORDED);
    FfBatchEvent e=event(&p,ENTER1);
    e.kind=FFBATCH_NO_READ;
    assert(ffbatch_accept(&q,&e)==FFBATCH_CLEANUP_ONLY);
    range(&q,&p,LEFT1,READ2,FFBATCH_CLEANUP_ONLY);
    e=event(&p,READ1);
    e.node=p.offer.node[1];
    assert(ffbatch_accept(&q,&e)==FFBATCH_CLEANUP_ONLY);
    range(&q,&p,LEFT2,BODY,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
    puts("failed prepare cleanup only");
}

static void interruption(void) {
    Pair p=sample(1);
    FfBatchQueue q;
    FfBatchRecord b;
    for (int cut=0; cut<STEPS; ++cut) {
        begin(&q,&p);
        range(&q,&p,0,cut,FFBATCH_RECORDED);
        assert(simple(&q,&p,FFBATCH_CANCEL)==FFBATCH_CLEANUP_ONLY);
        assert(ffbatch_peek(&q,&b) && b.cancelled && b.unusable);
        if (!cut) assert(send(&q,&p,READY)==FFBATCH_REFUSED);
        range(&q,&p,cut ? cut : PUBLISH,BODY,FFBATCH_CLEANUP_ONLY);
        assert(send(&q,&p,BODY)==FFBATCH_RETIRED && !q.count);
    }
    for (int cut=READ1; cut<=LEFT2; ++cut) {
        if (cut==ENTER2) continue;
        begin(&q,&p);
        range(&q,&p,0,cut,FFBATCH_RECORDED);
        assert(simple(&q,&p,FFBATCH_CANCEL)==FFBATCH_CLEANUP_ONLY);
        FfBatchEvent e=event(&p,cut<ENTER2 ? ENTER1 : ENTER2);
        e.kind=FFBATCH_WITHDRAWN;
        assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
        assert(send(&q,&p,POOL1)==FFBATCH_REFUSED);
        assert(send(&q,&p,UNPIN)==FFBATCH_REFUSED);
        assert(send(&q,&p,BODY)==FFBATCH_REFUSED);
        Pair next=sample(2);
        next.offer.tick=15;
        next.offer.published_before=4;
        assert(ffbatch_push(&q,&next.offer)==FFBATCH_REFUSED);
        assert(ffbatch_peek(&q,&b) && b.pin==p.pin && !b.pin_ended &&
               (b.entered&~b.left)==e.node.role);
        assert(!ffbatch_open(&q,session,4));
        range(&q,&p,cut,BODY,FFBATCH_CLEANUP_ONLY);
        assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
        assert(ffbatch_push(&q,&next.offer)==FFBATCH_RECORDED);
    }
    /* Abandoning before delivery needs two actual queue detach records. */
    begin(&q,&p);
    assert(simple(&q,&p,FFBATCH_CANCEL)==FFBATCH_CLEANUP_ONLY);
    FfBatchEvent a=event(&p,ENTER1), z=event(&p,ENTER2);
    a.kind=z.kind=FFBATCH_WITHDRAWN;
    assert(ffbatch_accept(&q,&z)==FFBATCH_REFUSED);
    assert(ffbatch_accept(&q,&a)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,POOL1)==FFBATCH_REFUSED);
    assert(ffbatch_accept(&q,&z)==FFBATCH_CLEANUP_ONLY);
    range(&q,&p,POOL1,UNPIN,FFBATCH_CLEANUP_ONLY);
    assert(simple(&q,&p,FFBATCH_NO_PIN)==FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);

    /* The main callback ends, then the pending auxiliary node is detached. */
    begin(&q,&p);
    range(&q,&p,0,ENTER2,FFBATCH_RECORDED);
    assert(simple(&q,&p,FFBATCH_CANCEL)==FFBATCH_CLEANUP_ONLY);
    assert(ffbatch_accept(&q,&z)==FFBATCH_CLEANUP_ONLY);
    range(&q,&p,POOL1,BODY,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
    printf("%u cancellations 4 interrupted 2 withdrawals\n",(unsigned)STEPS);
}

static void omissions(void) {
    Pair p=sample(1);
    FfBatchQueue q;
    for (int omit=0; omit<STEPS; ++omit) {
        begin(&q,&p);
        for (int i=0; i<STEPS; ++i) if (i!=omit) {
            enum FfBatchResult r=send(&q,&p,i);
            assert(r!=FFBATCH_CUSTOM_REVIEWED && r!=FFBATCH_CLEAR_REVIEWED);
        }
        if (omit>=POOL1) assert(q.count==1);
    }
    for (int i=0; i<BODY; ++i) {
        begin(&q,&p);
        range(&q,&p,0,i+1,FFBATCH_RECORDED);
        assert(send(&q,&p,i)==FFBATCH_REFUSED);
        for (int j=i+1; j<STEPS; ++j) {
            enum FfBatchResult r=send(&q,&p,j);
            assert(r!=FFBATCH_CUSTOM_REVIEWED && r!=FFBATCH_CLEAR_REVIEWED);
        }
    }
    begin(&q,&p);
    range(&q,&p,0,ENTER1,FFBATCH_RECORDED);
    assert(send(&q,&p,ENTER2)==FFBATCH_REFUSED);
    range(&q,&p,ENTER1,BODY,FFBATCH_CLEANUP_ONLY);
    FfBatchRecord b;
    assert(ffbatch_peek(&q,&b) && b.uncertain && b.pin_ended);
    assert(send(&q,&p,BODY)==FFBATCH_REFUSED && q.count==1);
    begin(&q,&p);
    range(&q,&p,0,LEFT1,FFBATCH_RECORDED);
    assert(send(&q,&p,POOL1)==FFBATCH_REFUSED);
    range(&q,&p,LEFT1,POOL1,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,POOL2)==FFBATCH_REFUSED);
    FfBatchEvent e=event(&p,POOL1);
    e.free_after=e.free_before;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(send(&q,&p,POOL1)==FFBATCH_CLEANUP_ONLY);
    e.node=p.offer.node[1];
    ++e.free_after;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(send(&q,&p,UNPIN)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && b.repooled==1 && !b.pin_ended);
    range(&q,&p,POOL2,BODY,FFBATCH_CLEANUP_ONLY);
    assert(send(&q,&p,BODY)==FFBATCH_RETIRED);
    printf("%u missing %u duplicates\n",(unsigned)STEPS,(unsigned)BODY);
}

static void identities(void) {
    Pair p=sample(1);
    FfBatchQueue q;
    FfBatchRecord b;
    begin(&q,&p);
    range(&q,&p,0,READ1,FFBATCH_RECORDED);
    for (int j=0; j<12; ++j) {
        FfBatchEvent e=event(&p,READ1);
        uint32_t *field[]={&e.key.session.boot,&e.key.session.owner,
            &e.key.session.generation,&e.key.session.queue,&e.key.serial,
            &e.key.request,&e.key.source,&e.key.target,&e.key.body,
            &e.key.life,&e.key.mode,&e.key.slot};
        --*field[j];
        assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
        assert(ffbatch_peek(&q,&b) && !b.unusable && !b.seen);
    }
    range(&q,&p,READ1,BODY,FFBATCH_RECORDED);
    assert(send(&q,&p,BODY)==FFBATCH_CUSTOM_REVIEWED);
    for (int j=0; j<11; ++j) {
        begin(&q,&p);
        range(&q,&p,0,READ1,FFBATCH_RECORDED);
        FfBatchEvent e=event(&p,READ1);
        uint32_t *field[]={&e.color.gamma_bank,&e.color.color_bank,&e.color.slot,
            &e.color.snapshot,&e.color.epoch,&e.color.source,&e.color.mode,
            &e.pin,&e.node.role,&e.node.id,&e.node.life};
        ++*field[j];
        assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
        assert(ffbatch_peek(&q,&b) && b.unusable && b.uncertain && !b.seen);
        range(&q,&p,READ1,BODY,FFBATCH_CLEANUP_ONLY);
        assert(send(&q,&p,BODY)==FFBATCH_REFUSED && q.count==1);
    }
    for (int j=0; j<7; ++j) {
        begin(&q,&p);
        assert(send(&q,&p,READY)==FFBATCH_RECORDED);
        FfBatchEvent e=event(&p,PUBLISH);
        uint32_t *field[]={&e.color.gamma_bank,&e.color.color_bank,&e.color.slot,
            &e.color.snapshot,&e.color.epoch,&e.color.source,&e.color.mode};
        *field[j]=j<2 ? 2 : 0;
        assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED && q.latest.epoch==3);
        assert(ffbatch_peek(&q,&b) && b.unusable && !b.published.snapshot);
    }
    begin(&q,&p);
    range(&q,&p,0,PIN,FFBATCH_RECORDED);
    FfBatchEvent e=event(&p,PIN);
    ++e.color.snapshot;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && !b.pin && b.uncertain);
    begin(&q,&p);
    range(&q,&p,0,UNPIN,FFBATCH_RECORDED);
    e=event(&p,UNPIN);
    ++e.pin;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED && send(&q,&p,BODY)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && !b.pin_ended);
    assert(send(&q,&p,UNPIN)==FFBATCH_CLEANUP_ONLY && send(&q,&p,BODY)==FFBATCH_RETIRED);
    puts("12 foreign keys 11 read fields 7 publication fields");
}

static void fifo(void) {
    FfBatchQueue q={0};
    Pair p[FFBATCH_CAPACITY+1];
    assert(ffbatch_open(&q,session,3));
    for (uint32_t i=0; i<=FFBATCH_CAPACITY; ++i) {
        p[i]=sample(i+1);
        assert(ffbatch_push(&q,&p[i].offer)==(i<FFBATCH_CAPACITY ? FFBATCH_RECORDED : FFBATCH_REFUSED));
    }
    for (uint32_t i=0; i<FFBATCH_CAPACITY; ++i)
        assert(send(&q,&p[i],READY)==FFBATCH_RECORDED);
    for (uint32_t i=0; i<FFBATCH_CAPACITY; ++i)
        range(&q,&p[i],PUBLISH,DELIVER,FFBATCH_RECORDED);
    FfBatchRecord b;
    assert(ffbatch_peek(&q,&b) && b.published.epoch==4 && q.latest.epoch==7);
    assert(b.published.snapshot!=q.latest.snapshot);
    range(&q,&p[0],DELIVER,BODY,FFBATCH_RECORDED);
    assert(send(&q,&p[0],BODY)==FFBATCH_CUSTOM_REVIEWED);
    Pair *tail=&p[FFBATCH_CAPACITY];
    tail->offer.tick=15;
    tail->offer.published_before=q.latest.epoch;
    assert(ffbatch_push(&q,&tail->offer)==FFBATCH_RECORDED);
    assert(q.count==FFBATCH_CAPACITY && q.head==1);
    range(&q,tail,0,DELIVER,FFBATCH_RECORDED);
    for (uint32_t i=1; i<=FFBATCH_CAPACITY; ++i) {
        assert(send(&q,&p[i-1],BODY)==FFBATCH_REFUSED);
        assert(ffbatch_peek(&q,&b) && b.offer.key.serial==i+1);
        range(&q,&p[i],DELIVER,BODY,FFBATCH_RECORDED);
        assert(send(&q,&p[i],BODY)==FFBATCH_CUSTOM_REVIEWED);
    }
    assert(!q.count);
    begin(&q,p);
    assert(ffbatch_push(&q,&p[1].offer)==FFBATCH_RECORDED);
    assert(send(&q,&p[1],DELIVER)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && !b.delivered && !b.unusable);
    begin(&q,p);
    assert(ffbatch_push(&q,&p[1].offer)==FFBATCH_RECORDED);
    assert(send(&q,&p[0],PUBLISH)==FFBATCH_RECORDED);
    assert(send(&q,&p[1],PUBLISH)==FFBATCH_RECORDED);
    assert(send(&q,&p[0],PIN)==FFBATCH_REFUSED); /* Cannot retroactively pin. */
    assert(ffbatch_peek(&q,&b) && !b.pin && b.uncertain);
    begin(&q,p);
    assert(ffbatch_push(&q,&p[1].offer)==FFBATCH_RECORDED);
    range(&q,&p[0],0,READ1,FFBATCH_RECORDED);
    assert(send(&q,&p[1],PUBLISH)==FFBATCH_RECORDED);
    FfBatchEvent e=event(&p[0],READ1);
    e.color=q.latest;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && b.unusable && !b.seen);
    puts("4 pairs no overwrite no global fallback");
}

static void reuse(void) {
    Pair p=sample(1), next=sample(2);
    FfBatchQueue q;
    begin(&q,&p);
    next.offer.key.body=p.offer.key.body;
    assert(ffbatch_push(&q,&next.offer)==FFBATCH_REFUSED);
    next.offer.key.body++;
    next.offer.node[0].id=p.offer.node[1].id;
    assert(ffbatch_push(&q,&next.offer)==FFBATCH_REFUSED);
    range(&q,&p,0,BODY,FFBATCH_RECORDED);
    assert(send(&q,&p,BODY)==FFBATCH_CUSTOM_REVIEWED);
    next.offer.tick=15;
    next.offer.published_before=4;
    next.offer.key.body=p.offer.key.body;
    next.offer.node[0].id=p.offer.node[0].id;
    next.offer.node[1].id=p.offer.node[1].id;
    for (int j=0; j<5; ++j) {
        FfBatchOffer o=next.offer;
        if (j==0) o.key.serial=p.offer.key.serial;
        if (j==1) o.key.life=p.offer.key.life;
        if (j==2) o.node[0].life=p.offer.node[0].life;
        if (j==3) o.node[1].life=p.offer.node[1].life;
        if (j==4) o.key.source=p.offer.key.source;
        assert(ffbatch_push(&q,&o)==FFBATCH_REFUSED);
    }
    assert(ffbatch_push(&q,&next.offer)==FFBATCH_RECORDED);
    for (int i=0; i<STEPS; ++i) assert(send(&q,&p,i)==FFBATCH_REFUSED);
    range(&q,&next,0,BODY,FFBATCH_RECORDED);
    assert(send(&q,&next,BODY)==FFBATCH_CUSTOM_REVIEWED);
    Pair third=sample(3);
    third.offer.tick=15;
    third.offer.published_before=5;
    third.offer.key.target=5;
    third.offer.key.source=next.offer.key.source;
    third.color=next.color;
    assert(ffbatch_push(&q,&third.offer)==FFBATCH_RECORDED);
    range(&q,&third,0,PIN,FFBATCH_RECORDED);
    third.pin=next.pin;
    assert(send(&q,&third,PIN)==FFBATCH_REFUSED);
    puts("reused labels require new lifetimes");
}

static void permutations(void) {
    Pair p=sample(1);
    FfBatchQueue q;
    /* Fixed canonical trace. Every proper subsequence lacks a required fact. */
    uint32_t all=(1u<<STEPS)-1, swaps=0, accepted=0;
    for (uint32_t mask=0; mask<all; ++mask) {
        begin(&q,&p);
        for (int i=0; i<STEPS; ++i) if (mask&(1u<<i)) {
            enum FfBatchResult r=send(&q,&p,i);
            assert(r!=FFBATCH_CUSTOM_REVIEWED && r!=FFBATCH_CLEAR_REVIEWED);
        }
    }
    for (int a=0; a<STEPS; ++a) for (int z=a+1; z<STEPS; ++z) {
        begin(&q,&p);
        for (int i=0; i<STEPS; ++i) {
            enum FfBatchResult r=send(&q,&p,i==a ? z : i==z ? a : i);
            assert(r!=FFBATCH_CUSTOM_REVIEWED && r!=FFBATCH_CLEAR_REVIEWED);
        }
        ++swaps;
    }
    for (uint32_t slot=0; slot<=6; ++slot) for (uint32_t banks=0; banks<4; ++banks) {
        p.color.gamma_bank=banks>>1;
        p.color.color_bank=banks&1;
        p.color.slot=p.offer.key.slot=slot;
        p.color.mode=p.offer.key.mode=slot ? FFBATCH_CUSTOM : FFBATCH_CLEAR;
        begin(&q,&p);
        range(&q,&p,0,BODY,FFBATCH_RECORDED);
        assert(send(&q,&p,BODY)==(slot ? FFBATCH_CUSTOM_REVIEWED : FFBATCH_CLEAR_REVIEWED));
        ++accepted;
        begin(&q,&p);
        range(&q,&p,0,READ1,FFBATCH_RECORDED);
        FfBatchEvent e=event(&p,READ1);
        e.kind=slot ? FFBATCH_CLEARED : FFBATCH_READ;
        assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    }
    printf("%u incomplete %u transpositions %u modes\n",(unsigned)all,
           (unsigned)swaps,(unsigned)accepted);
}

static void limits(void) {
    Pair p=sample(1);
    FfBatchQueue q={0};
    FfBatchRecord b;
    assert(!ffbatch_open(0,session,3) && !ffbatch_open(&q,session,UINT32_MAX));
    assert(!ffbatch_open(&q,(FfBatchSession){1,1,0,1},3));
    assert(ffbatch_push(&q,&p.offer)==FFBATCH_REFUSED && !ffbatch_peek(&q,&b));
    assert(ffbatch_open(&q,session,3) && !ffbatch_open(&q,session,4));
    assert(!ffbatch_peek(&q,0) && ffbatch_push(&q,0)==FFBATCH_REFUSED);
    assert(ffbatch_accept(&q,0)==FFBATCH_REFUSED);
    for (int j=0; j<17; ++j) {
        FfBatchOffer o=p.offer;
        uint32_t *zero[]={&o.key.request,&o.key.source,&o.key.target,
            &o.key.body,&o.key.life,&o.key.slot,&o.node[0].id,&o.node[1].id,
            &o.node[0].life,&o.node[1].life,&o.tick,&o.published_before};
        if (j<12) *zero[j]=0;
        if (j==12) o.node[0].role=FFBATCH_AUX;
        if (j==13) o.node[0].id=o.node[1].id;
        if (j==14) o.key.slot=7;
        if (j==15) o.key.target=3;
        if (j==16) o.key.mode=FFBATCH_CLEAR;
        assert(ffbatch_push(&q,&o)==FFBATCH_REFUSED && !q.count);
    }
    begin(&q,&p);
    range(&q,&p,0,POOL1,FFBATCH_RECORDED);
    FfBatchEvent e=event(&p,POOL1);
    e.free_before=UINT32_MAX;
    e.free_after=0;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && !b.repooled);
    begin(&q,&p);
    range(&q,&p,0,PIN,FFBATCH_RECORDED);
    e=event(&p,PIN);
    e.tick=14;
    assert(ffbatch_accept(&q,&e)==FFBATCH_REFUSED);
    assert(ffbatch_peek(&q,&b) && b.unusable && !b.pin && q.clock==15);
    begin(&q,&p);
    e=event(&p,READY);
    e.tick=UINT32_MAX;
    assert(ffbatch_accept(&q,&e)==FFBATCH_RECORDED);
    assert(send(&q,&p,PUBLISH)==FFBATCH_REFUSED && q.clock==UINT32_MAX);
    p.offer.key.serial=UINT32_MAX;
    p.offer.key.life=UINT32_MAX;
    p.offer.node[1].life=UINT32_MAX;
    p.offer.key.source=p.color.source=UINT32_MAX;
    p.offer.key.target=p.color.epoch=UINT32_MAX;
    p.offer.published_before=UINT32_MAX-1;
    p.pin=p.color.snapshot=UINT32_MAX;
    q=(FfBatchQueue){0};
    assert(ffbatch_open(&q,session,UINT32_MAX-1));
    assert(ffbatch_push(&q,&p.offer)==FFBATCH_RECORDED);
    range(&q,&p,0,BODY,FFBATCH_RECORDED);
    assert(send(&q,&p,BODY)==FFBATCH_CUSTOM_REVIEWED);
    Pair other=sample(2);
    other.offer.tick=15;
    other.offer.published_before=UINT32_MAX;
    assert(ffbatch_push(&q,&other.offer)==FFBATCH_REFUSED && !q.count);
    printf("capacity=%u queue=%zu batch=%zu event=%zu\n",
        FFBATCH_CAPACITY,sizeof q,sizeof b,sizeof e);
}

int main(int argc, char **argv) {
    assert(argc==2);
    if (!strcmp(argv[1],"positive")) positive();
    else if (!strcmp(argv[1],"failed")) failed();
    else if (!strcmp(argv[1],"interruption")) interruption();
    else if (!strcmp(argv[1],"omissions")) omissions();
    else if (!strcmp(argv[1],"identities")) identities();
    else if (!strcmp(argv[1],"fifo")) fifo();
    else if (!strcmp(argv[1],"reuse")) reuse();
    else if (!strcmp(argv[1],"limits")) limits();
    else if (!strcmp(argv[1],"permutations")) permutations();
    else return 2;
    return 0;
}

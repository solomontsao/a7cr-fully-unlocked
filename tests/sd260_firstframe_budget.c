/* Host-only recovery budget comparison. The shared receiver fixture uses
 * its own event ledger. This driver never invokes the file-based entry. */
#define main unused_colour_fixture
#include "sd260_firstframe_colour.c"
#undef main
#include "../tools/native_recipe/firstframe_budget.h"

static FFBudget b;
static int wrap;
static unsigned failures, uncertain_effects, rejected_retry, missing, fragments, rejoin_errors;
static int begin_use(unsigned ch) {
    return wrap ? ffb_begin(&b,ch,1) : ffc_begin(&cpu,ch,1);
}
static int done_use(unsigned ch) {
    return wrap ? ffb_finish(&b,ch,&image,1) : ffc_finish(&cpu,ch,&image,1);
}
static void init(int wrapped,int enabled,CISPRead split) {
    wrap=wrapped;
    start(!wrap && enabled);
    if (split) port.bank.read_held=split;
    if (wrap) {
        memset(&b,0,sizeof b);
        assert(ffb_open(&b,8,2,enabled?&port:NULL));
        assert(b.mode==(enabled?FFB_DELEGATED:FFB_ORDINARY));
    }
}

static void next_epoch(const CRWord *counts) {
    if (!wrap) { publish(5,0,counts); return; }
    for (unsigned i=0;i<4;i++) if (d.owner[i].active) drop(i);
    image=(FFCImage){image.epoch+1,5,0,image.epoch%2,table[4][0],image.epoch+1};
    assert(ffb_publish(&b,&image,counts));
}

static void prepare_new_image(void) {
    image=(FFCImage){image.epoch+1,5,0,image.epoch%2,table[4][0],image.epoch+1};
}

static void checked_epoch(const CRWord *counts) {
    assert(b.mode==FFB_PAUSED && !d.outstanding);
    unsigned previous=d.sequence;
    prepare_new_image();
    assert(ffb_publish_checked(&b,&image,counts,&port));
    assert(b.mode==FFB_DELEGATED && b.require_fresh && d.sequence==previous);
}

static void ordinary_step(unsigned ch,int expected) {
    unsigned before=d.applies;
    int k=begin_use(ch);
    assert(k==expected);
    if (k!=FFC_PINNED) write_full(ch,k);
    assert(done_use(ch)==(k==FFC_ORIGINAL?FFC_ORIGINAL:FFC_CONSUMED));
    assert(d.applies==before+(k!=FFC_ORIGINAL) && !d.outstanding);
    assert(!memcmp(d.bank[ch],image.table,sizeof d.bank[ch]));
}

/* One long publication and a multi-publication sequence are separate.
 * The latter exposes the cost of remaining in ordinary mode after recovery. */
enum Scene { NORMAL, ABSENT, ONCE_EARLY, ONCE_PAID, TWO, BUDGET_STORM, RECOVER, REJOIN, CYCLES, LOSSES };
static void compare(const char *name,int wrapped,enum Scene scene,unsigned epochs,unsigned width) {
    int enabled=scene!=ABSENT;
    init(wrapped,enabled,NULL);
    unsigned writes=0,holds=0,retries=0;
    const CRWord counts[]={1,1,1,width-3};
    for (unsigned t=0;t<epochs;t++) {
        int restored=(scene==REJOIN && t==1) || (scene==CYCLES && t%2==1);
        if (wrap && restored) checked_epoch(counts);
        else next_epoch(counts);
        for (unsigned n=0;n<width;n++) {
            unsigned ch=n<3?n:3;
            d.clock++;
            if (scene==LOSSES && n>=4) drop(ch);
            if ((scene==TWO || scene==BUDGET_STORM) && n==16) reset();
            if (scene==BUDGET_STORM && t && n==4) reset();
            unsigned before=d.applies;
            int k=begin_use(ch);
            if (wrap && restored && n==3) assert(k==FFC_UPLOAD);
            int early=scene==ONCE_EARLY || scene==TWO || scene==BUDGET_STORM || scene==RECOVER || scene==REJOIN;
            if (scene==CYCLES && t%2==0) early=1;
            if ((!t || scene==CYCLES) && ((early && n==4) || (scene==ONCE_PAID && n==8))) {
                assert(k==FFC_PINNED);
                reset();
                assert(done_use(ch)==FFC_RETRY && d.applies==before && !d.outstanding);
                k=begin_use(ch);
                assert(k==(early?FFC_ORIGINAL:FFC_UPLOAD));
                retries++;
            }
            assert(k==FFC_ORIGINAL || k==FFC_UPLOAD || k==FFC_PINNED);
            if (k==FFC_PINNED) holds++;
            else { write_full(ch,k); writes++; }
            assert(done_use(ch)==(k==FFC_ORIGINAL?FFC_ORIGINAL:FFC_CONSUMED));
            assert(d.applies==before+(k!=FFC_ORIGINAL) && !d.outstanding);
            assert(!memcmp(d.bank[ch],image.table,sizeof d.bank[ch]));
        }
    }
    unsigned samples=wrap?b.confirmation_bytes:0;
    assert(writes+holds==epochs*width && d.queries==d.ends+retries);
    assert(d.applies==d.ends && d.applies==holds+d.completions);
    assert(!wrap || b.mode!=FFB_STOPPED);
    unsigned bill=writes*sizeof d.bank[0]+d.queries*(sizeof(CRQuery)+sizeof(CRReply))+
        d.completions*sizeof(CRDone)+d.readbacks*sizeof(CISPSample)+
        d.ends*(sizeof(CRQuery)+sizeof(FFCEnd)+sizeof(CRWord))+
        d.fences*(sizeof(FFCBarrier)+sizeof(CRWord))+enabled*sizeof(CRWord)+samples;
    printf("%s %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u\n",
           name,wrapped,epochs,width,writes,holds,retries,d.queries,d.completions,
           d.readbacks,d.ends,d.fences,d.resets,samples,wrap?b.mode:0,d.applies,bill);
    if (wrap) {
        assert(ffb_stop(&b)==FFC_STOP);
        assert(ffb_begin(&b,3,1)==FFC_STOP && b.mode==FFB_STOPPED);
    }
}

/* A provider may internally split one synchronous 1652-byte call. Exercise
 * every cut position, including an omitted suffix with a false length and
 * a full stale reply copied after source cancellation or reset. */
enum Segment { GOOD, SHORT, OMIT, RESET_OLD, LOST_OLD, CANCEL_OLD, EXPIRE_LEASE };
static enum Segment segment;
static unsigned prefix;
static CRWord read_parts(CISPSample *out,CRWord capacity) {
    CISPSample local;
    assert(capacity==sizeof local && prefix<capacity);
    assert(read_held(&local,capacity)==capacity);
    unsigned char *target=(unsigned char *)out;
    const unsigned char *data=(const unsigned char *)&local;
    memcpy(target,data,prefix);
    if (segment==SHORT) return prefix;
    if (segment==OMIT) return capacity;
    if (segment==RESET_OLD) reset();
    if (segment==LOST_OLD) d.visible[3].active=0;
    if (segment==CANCEL_OLD) assert(csink_cancel(&d.gate,d.clock,&d.current));
    if (segment==EXPIRE_LEASE) image.lease=0;
    /* Even a fully copied old table must not authorize consumption. */
    for (unsigned i=prefix;i<capacity;) {
        unsigned size=capacity-i<37?capacity-i:37;
        memcpy(target+i,data+i,size);
        i+=size;
    }
    return capacity;
}

static void stopped(unsigned applies) {
    assert(b.mode==FFB_STOPPED && d.applies==applies);
    unsigned events=d.sequence;
    assert(!ffb_finish(&b,3,&image,1));
    assert(!ffb_begin(&b,3,1));
    assert(!ffb_override(&b,8));
    assert(!ffb_publish(&b,&image,plan));
    assert(!ffb_publish_checked(&b,&image,plan,&port));
    assert(!ffb_open(&b,8,2,&port));
    assert(d.sequence==events && d.applies==applies);
    failures++;
}

static void split_reads(void) {
    for (unsigned s=GOOD;s<=EXPIRE_LEASE;s++) {
        for (prefix=0;prefix<sizeof(CISPSample);prefix++) {
            segment=(enum Segment)s;
            init(1,1,read_parts);
            next_epoch(plan);
            ordinary_step(3,FFC_UPLOAD);
            int k=begin_use(3);
            if (s==GOOD) {
                assert(k==FFC_PINNED && done_use(3)==FFC_CONSUMED);
                assert(d.applies==2 && !d.outstanding);
            } else {
                if (k==FFC_PINNED) assert(done_use(3)==FFC_STOP);
                else assert(k==FFC_STOP);
                assert(d.readbacks==1);
                stopped(1);
            }
            fragments++;
        }
    }
}

/* May be called only after this model has actually observed cancellation. */
static void cancelled(void) {
    init(1,1,NULL);
    next_epoch(plan);
    ordinary_step(3,FFC_UPLOAD);
    assert(begin_use(3)==FFC_PINNED);
    reset();
    assert(done_use(3)==FFC_RETRY);
    assert(d.last_reset.cancelled==d.issued && !d.outstanding && d.applies==1);
}

static void invalid_retries(void) {
    for (unsigned op=0;op<13;op++) {
        cancelled();
        if (op==0) assert(!ffb_begin(&b,0,1));
        else if (op==1) assert(!ffb_publish(&b,&image,plan));
        else if (op==2) assert(!done_use(3));
        else if (op==3) assert(!ffb_override(&b,8));
        else if (op==4) { reset(); assert(!begin_use(3)); }
        else {
            assert(begin_use(3)==FFC_ORIGINAL);
            write_full(3,FFC_ORIGINAL);
            if (op==5) { port.bank.boot++; assert(!done_use(3)); }
            if (op==6) { port.bank.reset++; assert(!done_use(3)); }
            if (op==7) { port.event_sequence++; assert(!done_use(3)); }
            if (op==8) { image.lease=0; assert(!done_use(3)); }
            if (op==9) assert(!ffb_finish(&b,3,&image,0));
            if (op==10) assert(!begin_use(3));
            if (op==11) assert(!ffb_finish(&b,0,&image,1));
            if (op==12) { FFCImage alien=image; assert(!ffb_finish(&b,3,&alien,1)); }
        }
        stopped(1);
        rejected_retry++;
    }
    cancelled();
    assert(begin_use(3)==FFC_ORIGINAL);
    write_full(3,FFC_ORIGINAL);
    assert(done_use(3)==FFC_ORIGINAL && b.mode==FFB_PAUSED);
    assert(b.confirmation_bytes==12 && b.provider==&port);
    /* A late duplicate cannot be applied to the next ordinary request. */
    assert(!done_use(3));
    stopped(1);
    rejected_retry++;
}

/* A delayed provider may return no bytes before it observes completion.
 * The client must stop even if the independent gate accepts the event later. */
static CRWord postponed(CRDone *out,CRWord bytes) {
    (void)out;
    assert(bytes==sizeof(CRDone));
    d.completions++;
    return 0;
}

static void late(void) {
    for (unsigned delayed=0;delayed<2;delayed++) {
        init(1,1,NULL);
        if (delayed) {
            memset(&b,0,sizeof b);
            port.bank.completion=postponed;
            assert(ffb_open(&b,8,2,&port));
        }
        next_epoch(plan);
        assert(begin_use(3)==FFC_UPLOAD);
        fault=EMPTY_COMPLETION;
        write_full(3,FFC_UPLOAD);
        assert(!done_use(3));
        assert(!d.applies && d.outstanding && !d.current.active);
        d.current.active=++d.generation[3];
        d.owner[3]=d.visible[3]=d.current;
        /* The sink closes on an out-of-order completion query. In the
         * postponed branch it has not received that query at all. */
        assert(send(CSINK_COMPLETE,d.current,0)==(int)delayed);
        stopped(0);
        missing++;
    }

    /* Missing, truncated or corrupted responses after an actual action
     * cannot justify any automatic retry. */
    const enum Fault ends[]={SHORT_END,BAD_END,OMIT_END,REVOKE_AFTER_ACTION};
    for (unsigned i=0;i<sizeof ends/sizeof ends[0];i++) {
        unsigned limit=ends[i]==REVOKE_AFTER_ACTION ? 1 : sizeof(FFCEnd);
        for (unsigned at=0;at<limit;at++) {
            init(1,1,NULL);
            next_epoch(plan);
            assert(begin_use(3)==FFC_UPLOAD);
            write_full(3,FFC_UPLOAD);
            which=at;fault=ends[i];
            assert(!done_use(3));
            stopped(1);
            uncertain_effects++;
        }
    }
    const enum Fault barriers[]={SHORT_FENCE,BAD_FENCE,OMIT_FENCE,REVOKE_BARRIER};
    for (unsigned i=0;i<sizeof barriers/sizeof barriers[0];i++) {
        unsigned limit=barriers[i]==REVOKE_BARRIER ? 1 : sizeof(FFCBarrier);
        for (unsigned at=0;at<limit;at++) {
            init(1,1,NULL);
            next_epoch(plan);
            ordinary_step(3,FFC_UPLOAD);
            assert(begin_use(3)==FFC_PINNED);
            reset();
            which=at;fault=barriers[i];
            assert(!done_use(3));
            stopped(1);
            missing++;
        }
    }
}

static void pause_ok(void) {
    cancelled();
    ordinary_step(3,FFC_ORIGINAL);
    assert(b.mode==FFB_PAUSED && !d.outstanding && d.applies==1);
    assert(b.confirmation_bytes==12 && !b.require_fresh);
}

static void checked_controls(void) {
    for (unsigned op=0;op<16;op++) {
        pause_ok();
        unsigned old=d.queries;
        FFCPort stale=port;
        if (op==1) port.bank.boot++;
        if (op==2) reset();
        if (op==3) port.event_sequence++;
        if (op==4) port.bank.mode++;
        if (op==5) port.bank.completion=postponed;
        if (op==6) port.terminal=NULL;
        if (op==7) port.fence=NULL;
        if (op==8) port.bank.request=NULL;
        if (op==9) port.bank.read_held=NULL;
        if (op==10) assert(begin_use(3)==FFC_ORIGINAL);
        if (op==11) {
            next_epoch(plan);
            assert(b.mode==FFB_CONTAINED && !b.provider);
            ordinary_step(3,FFC_ORIGINAL);
        }
        if (op!=12) prepare_new_image();
        if (op==13) image.slot=7;
        if (op==14) image.lease=0;
        const FFCPort *candidate=op==0?&stale:op==15?NULL:&port;
        assert(!ffb_publish_checked(&b,&image,plan,candidate));
        assert(old==d.queries);
        stopped(1);
        rejoin_errors++;
    }
    pause_ok();
    checked_epoch(plan);
    assert(begin_use(3)==FFC_UPLOAD);
    write_full(3,FFC_UPLOAD);
    fault=BAD_DONE;
    assert(!done_use(3));
    stopped(1);
    rejoin_errors++;

    pause_ok();
    checked_epoch(plan);
    unsigned serial=d.issued;
    ordinary_step(3,FFC_UPLOAD);
    assert(!b.require_fresh && d.issued>serial && d.applies==2);
    assert(begin_use(3)==FFC_PINNED);
    reset();
    assert(done_use(3)==FFC_RETRY);
    ordinary_step(3,FFC_ORIGINAL);
    assert(b.mode==FFB_CONTAINED && !b.provider);
    prepare_new_image();
    assert(!ffb_publish_checked(&b,&image,plan,&port));
    stopped(2);
    rejoin_errors++;
}

static void controls(void) {
    for (unsigned i=0;i<8;i++) {
        init(1,1,NULL);
        memset(&b,0,sizeof b);
        if (i==0) assert(!ffb_open(&b,7,2,NULL));
        if (i==1) assert(!ffb_open(&b,8,1,&port));
        if (i==2) assert(!ffb_open(&b,8,3,NULL));
        if (i==3) { port.terminal=0; assert(!ffb_open(&b,8,2,&port)); }
        if (i==4) { b.cancelled=1; assert(!ffb_open(&b,8,2,&port)); }
        if (i==5) { assert(ffb_open(&b,8,2,NULL)); assert(!ffb_open(&b,8,2,&port)); }
        if (i==6) assert(!ffb_begin(&b,3,1));
        if (i==7) assert(!ffb_finish(&b,3,&image,1));
        stopped(0);
    }
    init(1,0,NULL);
    next_epoch(plan);
    assert(ffb_override(&b,8));
    ordinary_step(3,FFC_ORIGINAL);
    assert(!d.queries && !d.ends && !d.applies);
}

int main(void) {
    for (unsigned i=0;i<CR_WORDS;i++)
        table[4][0][i]=((i%63+1)<<22)|((i%31+1)<<12)|((i%7+1)<<2);
    for (int enabled=0;enabled<2;enabled++) {
        compare("stable",enabled,NORMAL,1,17);
        compare("unavailable",enabled,ABSENT,1,17);
        compare("early",enabled,ONCE_EARLY,1,17);
        compare("paid",enabled,ONCE_PAID,1,17);
        compare("two",enabled,TWO,1,17);
        compare("loss",enabled,LOSSES,1,17);
        compare("long",enabled,NORMAL,1,4096);
        compare("long-unavailable",enabled,ABSENT,1,4096);
        compare("long-storm",enabled,BUDGET_STORM,256,17);
        compare("long-recovered",enabled,RECOVER,256,17);
        compare("long-checked",enabled,REJOIN,256,17);
        compare("long-cycles",enabled,CYCLES,256,17);
    }
    controls();
    split_reads();
    invalid_retries();
    late();
    checked_controls();
    printf("controls %u %u %u %u %u %u\n",fragments,rejected_retry,missing,
           uncertain_effects,rejoin_errors,failures);
    return 0;
}

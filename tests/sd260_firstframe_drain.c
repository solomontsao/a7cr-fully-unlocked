/* No device calls. Synthetic snapshots are isolated from the read-only
 * observer. Optional samples are supplied as host-native 192-word records. */
#include "firstframe_drain.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <inttypes.h>
#ifdef NDEBUG
#error "Assertions required"
#endif

typedef uint32_t Word;
static const FfdKey key={{10,20,30,40},4,8};
static const FfdSession fresh={11,21,31,41};

static void pair(FfdSample *s)
{
    memcpy(s->after,s->before,sizeof(s->before));
}

static FfdSample live(void)
{
    FfdSample s={.original=key,.sequence=1,.captured_at=1};
    Word *x=s.before;
    x[0]=UINT32_C(0x314c524e);
    x[1]=x[2]=x[24]=4;
    x[6]=x[7]=4;
    x[17]=x[18]=8;
    x[21]=1;
    x[22]=4;
    x[29]=UINT32_C(1)<<31;
    x[32]=UINT32_C(0x31434e41);
    x[33]=4;
    x[36]=1;
    x[96]=UINT32_C(0x3150554e);
    x[80]=x[109]=3;
    x[94]=1; x[95]=4;
    x[110]=8;
    x[116]=8;
    x[117]=7;
    x[121]=9;
    x[123]=256;
    x[126]=x[127]=56;
    for (Word i=0;i<9;i++) x[128+i/4]|=(1u+i%3)<<(8*(i%4));
    x[188]=6;
    pair(&s);
    return s;
}

static FfdSample quiet(void)
{
    FfdSample s=live();
    Word *x=s.before;
    s.sequence=2; s.captured_at=11;
    x[2]=x[18]=x[29]=x[110]=x[123]=0;
    x[25]=1;
    x[31]=4;
    x[36]=3;
    x[80]=x[92]=x[109]=4;
    x[91]=15;
    pair(&s);
    return s;
}

static FfdExit proof(void)
{
    return (FfdExit){.original=key,.sequence=2,.observed_at=11,
        .witnesses=FFD_ALL_WITNESSES,.native_seen=8191,.sdk_requests=30,.sdk_returns=30,
        .users=32,.joined=32,.handles=1,.closed=1};
}

static FfdWatch isolated(void)
{
    FfdSample s=live();
    FfdWatch w={0};
    assert(ffd_begin(&w,&key,&s,1,10,4)==FFD_OBSERVE_AGAIN);
    assert(ffd_poll(&w,NULL,10)==FFD_KEEP_ISOLATED);
    assert(w.state==FFD_ISOLATED && w.remaining==0);
    return w;
}

static FfdReport describe(const FfdSample *s)
{
    FfdReport r;
    FfdSample keep=*s;
    assert(ffd_describe(s->before,FFD_WORDS,&r));
    assert(!memcmp(&keep,s,sizeof(keep)));
    return r;
}

static void masks(void)
{
    FfdSample s=live();
    FfdReport r=describe(&s);
    assert(r.workers_returned && r.source_phase==4 && r.next==9);
    assert(r.running==256 && !r.pending && r.targets[2]==256);
    assert(r.expired==r.returned && r.source_lease==8 && r.published_epoch==3);
    assert(r.blockers==(FFD_TIMER_HELD|FFD_TIMER_RUNNING|FFD_SOURCE_OWNED|
                        FFD_EPOCH_ACTIVE|FFD_NO_EXIT));
    assert(!ffd_describe(NULL,0,&r) && r.blockers==FFD_CONFLICT);
    assert(!ffd_describe(s.before,191,&r) && r.blockers==FFD_CONFLICT);
    assert(!ffd_describe(s.before,193,&r) && !ffd_describe(s.before,192,NULL));

    for (unsigned i=0;i<5;i++) {
        s=live();
        s.before[29]|=1u<<i;
        r=describe(&s);
        assert(r.aux_pending==(1u<<i) && (r.blockers&FFD_AUX_PENDING));
        s.before[29]|=256u<<i;
        assert(describe(&s).blockers&FFD_CONFLICT);
        s.before[29]^=1u<<i;
        r=describe(&s);
        assert(r.aux_running==(1u<<i) && (r.blockers&FFD_AUX_RUNNING));
        assert(!(r.blockers&FFD_CONFLICT));
    }
    for (unsigned i=0;i<32;i++) {
        s=live();
        Word bit=UINT32_C(1)<<i;
        s.before[121]=32;
        for (unsigned j=128;j<136;j++) s.before[j]=UINT32_C(0x04030201);
        s.before[122]=bit;
        s.before[123]=0;
        r=describe(&s);
        assert((r.blockers&FFD_TIMER_PENDING) && !(r.blockers&FFD_CONFLICT));
        assert(r.targets[i%4]==bit);
        s.before[123]=bit;
        assert(describe(&s).blockers&FFD_CONFLICT);
        s.before[122]=0;
        r=describe(&s);
        assert((r.blockers&FFD_TIMER_RUNNING) && !(r.blockers&FFD_CONFLICT));
        s.before[121]=i;
        assert(describe(&s).blockers&FFD_CONFLICT);
    }
    s=live();
    s.before[120]=1;
    s.before[126]++;
    assert((describe(&s).blockers&(FFD_TIMER_INSIDE|FFD_CONFLICT))==FFD_TIMER_INSIDE);
    s.before[126]--;
    assert(describe(&s).blockers&FFD_CONFLICT);
    s=live();
    s.before[29]=s.before[123]=0;
    s.before[118]=7;
    r=describe(&s);
    assert((r.blockers&FFD_TIMER_ARMED) && !(r.blockers&(FFD_TIMER_HELD|FFD_CONFLICT)));
    s.before[118]=0;
    s.before[29]=0x810;
    s.before[7]=2;
    s.before[125]=3;
    r=describe(&s);
    assert(!r.workers_returned && r.send_rejected==3 && r.aux_pending==16 &&
           r.aux_running==8 && !r.running && (r.blockers&FFD_WORKERS));
    printf("aux=5 timer_slots=32 timer_job=9 target=3\n");
}

static void limits(void)
{
    FfdSample s=live(), q=quiet();
    FfdExit p=proof();
    FfdWatch w={0};
    assert(ffd_begin(&w,&key,&s,1,1000,FFD_MAX_POLLS)==FFD_OBSERVE_AGAIN);
    assert(ffd_begin(&w,&key,&s,1,10,1)==FFD_NO_ACTION);
    for (Word i=1;i<=FFD_MAX_POLLS;i++) {
        ++s.sequence; ++s.captured_at;
        FfdSample keep=s;
        assert(ffd_poll(&w,&s,1+i)==(i==FFD_MAX_POLLS ?
               FFD_KEEP_ISOLATED : FFD_OBSERVE_AGAIN));
        assert(!memcmp(&s,&keep,sizeof(s)) && w.remaining==FFD_MAX_POLLS-i);
    }
    FfdWatch old=w;
    for (unsigned i=0;i<10000;i++) assert(ffd_poll(&w,&q,9999)==FFD_NO_ACTION);
    assert(!memcmp(&old,&w,sizeof(w)));
    s=live();
    for (Word n=0;n<4;n++) {
        FfdWatch bad={0};
        assert(ffd_begin(&bad,&key,&s,1,10,n==0 ? 0 : n==1 ? 65 : 1)==
               (n<2 ? FFD_KEEP_ISOLATED : FFD_OBSERVE_AGAIN));
        if (n>=2) assert(ffd_poll(&bad,&s,n==2 ? 0 : 2)==FFD_KEEP_ISOLATED);
        assert(bad.state==FFD_INVALID);
        assert(ffd_review(&bad,&q,&p,&fresh,11)==FFD_NO_ACTION);
    }
    w=isolated();
    q=quiet();
    assert(ffd_review(&w,&q,&p,&fresh,9)==FFD_KEEP_ISOLATED && w.state==FFD_INVALID);
    w=isolated();
    assert(ffd_review(&w,&q,&p,&fresh,10)==FFD_KEEP_ISOLATED);
    assert(w.state==FFD_ISOLATED);
    printf("bounded=64 ignored=10000\n");
}

static void observations(void)
{
    FfdExit p=proof();
    unsigned mismatch=0, occupied=0;
    for (Word i=0;i<FFD_WORDS;i++) {
        FfdSample s=quiet();
        ++s.after[i];
        FfdWatch w=isolated();
        assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        assert(w.state==FFD_INVALID);
        ++mismatch;
    }
    const Word busy[]={0,1,2,5,6,7,10,14,16,17,18,22,24,25,28,29,30,31,
        32,33,36,37,80,90,91,92,93,94,95,96,97,98,99,100,102,109,110,111,112,115,116,117,118,
        120,121,122,123,126,127,137,138,139,140,141,142,143,151,188};
    for (size_t i=0;i<sizeof(busy)/sizeof(busy[0]);i++) {
        FfdSample s=quiet();
        s.before[busy[i]]^=1;
        pair(&s);
        FfdWatch w=isolated();
        assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        ++occupied;
    }
    FfdWatch w=isolated();
    FfdSample s=live();
    s.sequence=2;
    s.before[29]=0;  /* Missing summary bit cannot override a running child. */
    pair(&s);
    assert(describe(&s).blockers&FFD_CONFLICT);
    assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED);
    w=isolated();
    s=live(); s.sequence=2; s.before[123]=0; pair(&s);
    assert(describe(&s).blockers&FFD_CONFLICT);
    assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED);
    printf("unstable=%u blocked_fields=%u split_summary=2\n",mismatch,occupied);
}

static void external(void)
{
    FfdSample q=quiet();
    unsigned rejected=0;
    for (unsigned i=0;i<6;i++) {
        FfdWatch w=isolated();
        FfdExit p=proof();
        p.witnesses^=1u<<i;
        assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        ++rejected;
    }
    for (unsigned i=0;i<13;i++) {
        FfdWatch w=isolated();
        FfdExit p=proof();
        p.native_seen^=1u<<i;
        assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        w=isolated(); p=proof(); p.native_busy|=1u<<i;
        assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        rejected+=2;
    }
    for (unsigned i=0;i<18;i++) {
        FfdWatch w=isolated();
        FfdExit p=proof();
        Word *parts[]={&p.original.session.boot,&p.original.session.owner,
            &p.original.session.generation,&p.original.session.channel,&p.original.epoch,
            &p.original.source,&p.sequence,&p.observed_at,&p.sdk_requests,&p.sdk_returns,
            &p.users,&p.joined,&p.handles,&p.closed,&p.pending_callbacks,
            &p.active_video,&p.outstanding_buffers,&p.errors};
        ++*parts[i];
        assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        ++rejected;
    }
    for (unsigned i=0;i<4;i++) {
        FfdWatch w=isolated();
        FfdExit p=proof();
        FfdSession s=fresh;
        Word *parts[]={&s.boot,&s.owner,&s.generation,&s.channel};
        --*parts[i];
        assert(ffd_review(&w,&q,&p,&s,11)==FFD_KEEP_ISOLATED);
        ++rejected;
    }
    FfdWatch w=isolated();
    FfdExit p=proof();
    assert(ffd_review(&w,&q,NULL,&fresh,11)==FFD_KEEP_ISOLATED);
    ++q.sequence; ++q.captured_at; ++p.sequence; ++p.observed_at;
    assert(ffd_review(&w,&q,&p,NULL,12)==FFD_KEEP_ISOLATED);
    ++q.sequence; ++q.captured_at; ++p.sequence; ++p.observed_at;
    assert(ffd_review(&w,&q,&p,&key.session,13)==FFD_KEEP_ISOLATED);
    ++q.sequence; ++q.captured_at; ++p.sequence; ++p.observed_at;
    p.sdk_requests=p.sdk_returns=p.users=p.joined=p.handles=p.closed=0;
    assert(ffd_review(&w,&q,&p,&fresh,14)==FFD_KEEP_ISOLATED);
    printf("bad_proof=%u missing_or_empty=4\n",rejected);
}

static void recovery(void)
{
    FfdSample s=live(), q=quiet();
    FfdWatch w=isolated();
    FfdExit p=proof();
    s.sequence=2; s.captured_at=11;
    assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED);
    s.before[29]=s.before[123]=0;
    pair(&s);
    ++s.sequence; ++s.captured_at; ++p.sequence; ++p.observed_at;
    assert(ffd_review(&w,&s,&p,&fresh,12)==FFD_KEEP_ISOLATED);
    assert(!w.last.running && w.last.source_lease && w.last.publication_lease);
    q.sequence=4; q.captured_at=13; p.sequence=4; p.observed_at=13;
    q.before[110]=8; pair(&q);
    assert(ffd_review(&w,&q,&p,&fresh,13)==FFD_KEEP_ISOLATED);
    q.before[110]=0; pair(&q);
    ++q.sequence; ++q.captured_at; ++p.sequence; ++p.observed_at;
    FfdSample keep=q;
    assert(ffd_review(&w,&q,&p,&fresh,14)==FFD_CONSIDER_FRESH);
    assert(w.state==FFD_REVIEWED && !memcmp(&keep,&q,sizeof(keep)));
    assert(ffd_review(&w,&q,&p,&fresh,15)==FFD_NO_ACTION);
    assert(ffd_begin(&w,&key,&s,16,20,3)==FFD_NO_ACTION);
    /* A fully discarded generation can never be a committed generation. */
    w=isolated(); q=quiet(); p=proof();
    q.before[22]=5; q.before[25]=q.before[31]=q.before[36]=0;
    q.before[80]=q.before[109]=3; q.before[14]=1;
    q.before[91]=q.before[92]=0; pair(&q);
    assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_CONSIDER_FRESH);
    w=isolated(); q=quiet();
    q.before[7]=5; pair(&q);
    FfdReport r=describe(&q);
    assert(!r.workers_returned && !(r.blockers&FFD_WORKERS) && (r.blockers&FFD_NO_EXIT));
    assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
    printf("event_advice=2 repeats=0 rejected_not_returned=1\n");
}

static void regressions(void)
{
    for (Word i=0;i<7;i++) {
        FfdWatch w=isolated();
        FfdSample s=live();
        FfdExit p=proof();
        s.sequence=2; s.captured_at=11;
        if (i==0) s.before[123]=128;                 /* completed slot reappears */
        if (i==1) s.before[123]=0,s.before[122]=256; /* running -> pending */
        if (i==2) s.before[7]=2;                     /* returned -> queued */
        if (i==3) --s.before[126],--s.before[127];   /* both counters rewind */
        if (i==4) ++s.before[17],++s.before[18],++s.before[110],++s.before[116];
        if (i==5) s.before[130]=2;                   /* active target changed */
        if (i==6) s.before[128]^=3;                  /* old target changed */
        pair(&s);
        assert(ffd_review(&w,&s,&p,&fresh,11)==FFD_KEEP_ISOLATED && w.state==FFD_INVALID);
    }
    printf("regressions=7\n");
}

static void chronology(void)
{
    /* Even when CP serials happen to match, an earlier host sample must
     * not combine with a later external record from a different window. */
    for (Word i=0;i<12;i++) {
        FfdSample q=quiet();
        FfdWatch w=isolated();
        FfdExit p=proof();
        Word *identity[]={&q.original.session.boot,&q.original.session.owner,
            &q.original.session.generation,&q.original.session.channel,
            &q.original.epoch,&q.original.source};
        if (i<6) ++*identity[i];
        if (i==6) q.captured_at=9;
        if (i==7) q.captured_at=10;
        if (i==8) q.captured_at=12;
        if (i==9) q.sequence=p.sequence=1;
        if (i==10) q.captured_at=0;
        if (i==11) p.observed_at=10;
        assert(ffd_review(&w,&q,&p,&fresh,11)==FFD_KEEP_ISOLATED);
        assert(w.state==FFD_INVALID || w.state==FFD_ISOLATED);
    }
    printf("wrong_origin=6 wrong_time_or_sequence=6\n");
}

static void samples(void)
{
    Word x[FFD_WORDS];
    while (scanf("%" SCNx32,&x[0])==1) {
        for (unsigned i=1;i<FFD_WORDS;i++) assert(scanf("%" SCNx32,&x[i])==1);
        FfdReport r;
        assert(ffd_describe(x,FFD_WORDS,&r));
        Word fields[]={r.serial,r.active_epoch,r.workers[0],r.workers[1],
            r.source_serial,r.source_lease,r.publication_lease,r.published_epoch,
            r.aux_pending,r.aux_running,r.inside,r.next,r.pending,r.running,
            r.expired,r.returned,r.send_rejected,r.targets[2],r.blockers};
        for (size_t i=0;i<sizeof(fields)/sizeof(fields[0]);i++) printf("%" PRIu32 " ",fields[i]);
        puts("");
    }
    assert(feof(stdin));
}

int main(int argc, char **argv)
{
    assert(argc==2);
    if (!strcmp(argv[1],"masks")) masks();
    else if (!strcmp(argv[1],"limits")) limits();
    else if (!strcmp(argv[1],"observations")) observations();
    else if (!strcmp(argv[1],"external")) external();
    else if (!strcmp(argv[1],"recovery")) recovery();
    else if (!strcmp(argv[1],"regressions")) regressions();
    else if (!strcmp(argv[1],"samples")) samples();
    else if (!strcmp(argv[1],"chronology")) chronology();
    else if (!strcmp(argv[1],"sizes"))
        printf("watch=%zu report=%zu sample=%zu exit=%zu key=%zu session=%zu\n",
               sizeof(FfdWatch),sizeof(FfdReport),sizeof(FfdSample),
               sizeof(FfdExit),sizeof(FfdKey),sizeof(FfdSession));
    else return 2;
    return 0;
}

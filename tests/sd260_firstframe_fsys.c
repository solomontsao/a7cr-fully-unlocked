/* C11 host model. All data are synthetic. Includes the application's
 * single-slot read loop and call stamps as written, with private test APIs.
 * No camera SDK, device, volume, platform callback or ordinary file I/O. */
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#ifdef NDEBUG
#error "Host checks require assertions"
#endif
#define COLOUR_EMULATION 1
#define A7CR_SD260 1
enum { BIN_SIZE_V8=191452, MAX_BIN_SIZE=BIN_SIZE_V8, MAX_ATTEMPTS=3, GUARD_EXPIRED=-203 };
typedef uint32_t u32;
typedef uint64_t u64;
typedef uint8_t u8;
typedef u32 GuardWord;
typedef struct {
    GuardWord boot, owner, generation, started, decision, returned;
    int status, bin_close;
    GuardWord io, media;
} GuardState;
static GuardState sd260_guard_cell;

struct Context {
    u8 bin[BIN_SIZE_V8], scratch[1], diag[256];
    u32 bin_drive_known, bin_size;
};
static struct Context context;
static u8 pattern[BIN_SIZE_V8];

static int eq(const u8 *a,const u8 *b,u32 count) { return !memcmp(a,b,count); }
static void w32(u8 *b,u32 v) { memcpy(b,&v,4); }
static u32 r32(const u8 *b) { u32 v; memcpy(&v,b,4); return v; }
static int guard_reading(void)
{
    GuardState *g=&sd260_guard_cell;
    return g->boot && g->owner && g->generation &&
           !__atomic_load_n(&g->decision,__ATOMIC_ACQUIRE);
}

static int a7cr_sd_open(const char *,u32,void **);
static int a7cr_sd_read(void *,void *,u64,u64 *);
static int a7cr_sd_close(void *);
static int sync_validate(const u8 *,u32);

#include "continuity_sdk.c"
#include "firstframe_stream_read.c"

/* Job identity, media generation/letter and the exact per-call stamp.
 * This is a test correlation tuple, not a vendor ticket type. */
typedef struct { u32 boot, owner, job, media, stamp; } Token;
enum Mode { BASIC, STALL, RETAIN, BRIDGE, SUBMIT };
enum Point { OPENING, HEADER, BODY, EOF_READ, CLOSING };
enum Stage { IDLE, INSIDE, QUEUED, NOTIFIED, DROPPED };

struct Request {
    Token token;
    u8 page[8192];
    const u8 *retained;
    u32 offset, length, seen, cancel_requested, cancelled, accept_cancel;
    u32 queued, notified, released, joined, joined_copies;
    pthread_t thread;
};

static struct {
    enum Mode mode;
    enum Point point;
    enum Stage stage, allow;
    struct Request req;
    pthread_t worker;
    u32 opened, reads, closes, handle_live, cursor, validated, stopped, worker_joined;
    int fail_close;
} state;
static pthread_mutex_t mutex=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv=PTHREAD_COND_INITIALIZER;

static void lock(void) { assert(!pthread_mutex_lock(&mutex)); }
static void unlock(void) { assert(!pthread_mutex_unlock(&mutex)); }
static void signal_all(void) { assert(!pthread_cond_broadcast(&cv)); }
static void wait_cv(void) { assert(!pthread_cond_wait(&cv,&mutex)); }

static u32 stamp(void)
{
    return __atomic_load_n(&sd260_guard_cell.io,__ATOMIC_ACQUIRE);
}

static Token active(void)
{
    GuardState *g=&sd260_guard_cell;
    return (Token){g->boot,g->owner,g->generation,g->media,stamp()};
}

static int same(Token a,Token b)
{
    return a.boot==b.boot && a.owner==b.owner && a.job==b.job &&
           a.media==b.media && a.stamp==b.stamp;
}

/* The test driver alone advances these deterministic barriers. Waits have
 * no real cancellation or clock premise. The observer never waits on SDK. */
static void park(enum Stage next)
{
    lock();
    state.stage=next;
    signal_all();
    while (state.allow<next) wait_cv();
    unlock();
}

static void observe(enum Stage target)
{
    lock();
    while (state.stage<target) wait_cv();
    assert(state.stage==target);
    unlock();
}

static void permit(enum Stage target)
{
    lock();
    assert(state.stage==target && state.allow<target);
    state.allow=target;
    signal_all();
    unlock();
}

static void stall(enum Point where)
{
    if (state.mode==STALL && where==state.point) park(INSIDE);
}

static int sync_validate(const u8 *data,u32 size)
{
    ++state.validated;
    return size==sizeof(pattern) && eq(data,pattern,size) ? 0 : -1;
}

static int a7cr_sd_open(const char *path,u32 mode,void **handle)
{
    assert((stamp()&3)==IO_OPEN && !strcmp(path,"P:/A7CR6.BIN") && mode==1);
    assert(!*handle && !state.handle_live && !state.opened);
    ++state.opened;
    stall(OPENING);
    *handle=&context;
    state.handle_live=1;
    return 0;
}

/* A service may notify completion before its callback has finished using a
 * buffer. For RETAIN it reads long-lived storage left immutable by the test.
 * In BRIDGE it accesses only its own staging page, never a caller pointer. */
static void *service(void *arg)
{
    struct Request *r=arg;
    park(QUEUED);
    r->cancelled=r->cancel_requested && r->accept_cancel;
    if (!r->cancelled && state.mode!=RETAIN)
        memcpy(r->page,pattern+r->offset,r->length);
    r->notified=1;
    park(NOTIFIED);
    if (!r->cancelled) {
        const u8 *data=state.mode==RETAIN ? r->retained : r->page;
        for (u32 i=0;i<r->length;i++)
            assert(data[i]==pattern[r->offset+i]);
        r->seen=r->length;
    }
    r->retained=NULL;
    r->released=1;
    park(DROPPED);
    return NULL;
}

static void join_service(void)
{
    struct Request *r=&state.req;
    assert(!r->joined && !pthread_join(r->thread,NULL));
    assert(r->released && !r->retained);
    r->joined=1;
}

/* Only the first body read is queued. In the comparison run a synchronous
 * result is returned while the provider still holds a reference. The bridge
 * joins its private service before returning or copying a result. */
static int one_request(void *dst,u32 size,u64 *got)
{
    struct Request *r=&state.req;
    assert(!r->queued && size==8192 && state.cursor==64);
    r->token=active();
    r->offset=state.cursor;
    r->length=size;
    assert((r->token.stamp&3)==IO_READ);
    if (state.mode==SUBMIT) {
        park(INSIDE);
        if (!guard_reading()) return -1;
    }
    r->queued=1;
    if (state.mode==RETAIN) {
        memcpy(dst,pattern+state.cursor,size);
        r->retained=dst;
    }
    assert(!pthread_create(&r->thread,NULL,service,r));
    if (state.mode==BRIDGE || state.mode==SUBMIT) {
        join_service();
        assert(same(r->token,active()));
        if (r->cancelled || !guard_reading()) return -1;
        memcpy(dst,r->page,size);
        ++r->joined_copies;
    }
    state.cursor+=size;
    *got=size;
    return 0;
}

static int a7cr_sd_read(void *handle,void *dst,u64 n,u64 *got)
{
    assert((stamp()&3)==IO_READ && handle==&context && state.handle_live);
    assert(n && n<=8192 && got && !*got && state.cursor<=sizeof(pattern));
    ++state.reads;
    if (state.cursor==sizeof(pattern)) {
        assert(n==1 && dst==context.scratch);
        stall(EOF_READ);
        return 0;
    }
    assert(n<=sizeof(pattern)-state.cursor && dst==context.bin+state.cursor);
    if (state.cursor==64 && (state.mode==RETAIN || state.mode==BRIDGE || state.mode==SUBMIT))
        return one_request(dst,(u32)n,got);
    if (!state.cursor) stall(HEADER);
    if (state.cursor==64) stall(BODY);
    memcpy(dst,pattern+state.cursor,(size_t)n);
    state.cursor+=(u32)n;
    *got=n;
    return 0;
}

static int a7cr_sd_close(void *handle)
{
    assert((stamp()&3)==IO_CLOSE && handle==&context && state.handle_live && !state.closes);
    ++state.closes;
    stall(CLOSING);
    if (state.fail_close) return -5;
    state.handle_live=0;
    return 0;
}

static void *application(void *arg)
{
    GuardState *g=&sd260_guard_cell;
    g->started=1;
    g->status=get_bin(arg);
    g->returned=1;
    return NULL;
}

static void join_application(void)
{
    assert(!state.worker_joined && !pthread_join(state.worker,NULL));
    assert(sd260_guard_cell.returned && !(stamp()&3));
    state.worker_joined=1;
}

static int local_exit(void)
{
    GuardState *g=&sd260_guard_cell;
    return state.worker_joined && g->returned && !(stamp()&3) && state.closes==1 &&
           !g->bin_close && !state.handle_live;
}

/* A host-side gate for reusing this in-memory fixture only. For an actual
 * deployment a provider must establish the no-retention contract or provide
 * an authoritative drain for this exact session and request. Unknown means
 * no. This is independent from validation, persistence and publication. */
static int may_reuse(Token evidence,int has_contract)
{
    struct Request *r=&state.req;
    if (!local_exit() || !has_contract) return 0;
    if (!r->queued) return same(evidence,active());
    return same(evidence,r->token) && r->notified && r->released && r->joined;
}

static int stop(Token operation)
{
    if (state.worker_joined || !same(operation,active()) || !(operation.stamp&3)) return 0;
    if (__atomic_exchange_n(&sd260_guard_cell.decision,1,__ATOMIC_ACQ_REL)) return 0;
    state.stopped=1;
    return 1;
}

static int cancel(Token operation)
{
    struct Request *r=&state.req;
    if (!state.stopped || state.stage!=QUEUED || !same(operation,r->token) ||
        !same(operation,active()) || r->cancel_requested) return 0;
    r->cancel_requested=1;
    return 1;
}

static Token mismatched(Token good,unsigned field)
{
    switch (field) {
    case 0: ++good.boot; break;
    case 1: ++good.owner; break;
    case 2: ++good.job; break;
    case 3: good.media+=256; break;  /* same letter, next mount */
    case 4: good.stamp+=4; break;    /* same operation, different ticket */
    default: assert(0);
    }
    return good;
}

static void start(void)
{
    for (u32 i=64;i<sizeof(pattern);i++) pattern[i]=(u8)(i%251);
    memcpy(pattern,"A7CR6\0\0\0",8);
    w32(pattern+8,8);
    w32(pattern+20,sizeof(pattern));
    w32(pattern+48,2);
    sd260_guard_cell=(GuardState){.boot=1,.owner=2,.generation=3,.bin_close=-999,
                                  .media=(7u<<8)|'P'};
    assert(!pthread_create(&state.worker,NULL,application,&context));
}

static void ordinary(void)
{
    start();
    join_application();
    assert(local_exit() && !sd260_guard_cell.status && state.validated==1);
    assert(state.opened==1 && state.reads==26 && state.cursor==BIN_SIZE_V8);
    assert(!may_reuse(active(),0) && may_reuse(active(),1));
    printf("open=1 read=26 close=1 bytes=%u no_contract=0 with_contract=1\n",state.cursor);
}

static void blocked(enum Point point,int fail_close)
{
    state.mode=STALL;
    state.point=point;
    state.fail_close=fail_close;
    start();
    observe(INSIDE);
    Token token=active();
    u32 kind=point==OPENING ? IO_OPEN : point==CLOSING ? IO_CLOSE : IO_READ;
    assert((token.stamp&3)==kind);
    for (unsigned i=0;i<5;i++) assert(!stop(mismatched(token,i)));
    assert(stop(token) && !stop(token));
    assert(!may_reuse(token,1) && !sd260_guard_cell.returned);
    assert(state.closes==(point==CLOSING) && state.opened==1);
    /* An external test event allows the stalled operation to finish.
     * The stop request above did not do that. */
    permit(INSIDE);
    join_application();
    assert(state.closes==1 && !state.validated && !guard_reading());
    assert(sd260_guard_cell.status==(fail_close ? -133 : GUARD_EXPIRED));
    assert(!may_reuse(token,1) && may_reuse(active(),1)==!fail_close);
    assert(sd260_guard_cell.bin_close==(fail_close ? -5 : 0));
    printf("point=%u reads=%u pre_release=0 close=1 raw=%d status=%d reuse=%d\n",
           (unsigned)point,state.reads,sd260_guard_cell.bin_close,sd260_guard_cell.status,
           may_reuse(active(),1));
}

static void submitting(void)
{
    state.mode=SUBMIT;
    start();
    observe(INSIDE);
    Token token=active();
    assert((token.stamp&3)==IO_READ && same(token,state.req.token));
    assert(stop(token) && !cancel(token) && !may_reuse(token,1));
    assert(!state.req.queued && !state.closes && !sd260_guard_cell.returned);
    permit(INSIDE);
    join_application();
    assert(!state.req.queued && state.closes==1 && !state.validated && state.reads==2);
    assert(sd260_guard_cell.status==-131 && may_reuse(active(),1));
    printf("read=2 queued=0 stopped=1 close=1 returned=-131 reuse=1\n");
}

/* A close and an exited caller with an outstanding asynchronous reference. */
static void outstanding(void)
{
    state.mode=RETAIN;
    start();
    join_application();
    observe(QUEUED);
    struct Request *r=&state.req;
    assert(local_exit() && !sd260_guard_cell.status && state.validated==1);
    assert(r->retained==context.bin+64 && !r->seen && !r->notified);
    assert(!may_reuse(r->token,1) && !stop(r->token));
    permit(QUEUED);
    observe(NOTIFIED);
    assert(r->notified && !r->released && !r->seen && !may_reuse(r->token,1));
    permit(NOTIFIED);
    observe(DROPPED);
    assert(!r->retained && r->released && r->seen==8192 && !may_reuse(r->token,1));
    permit(DROPPED);
    join_service();
    assert(!may_reuse(r->token,0) && may_reuse(r->token,1));
    for (unsigned i=0;i<5;i++) assert(!may_reuse(mismatched(r->token,i),1));
    printf("local_exit=1 queued_reuse=0 notified_reuse=0 dropped_reuse=0 "
           "late_read=%u joined_reuse=1 unknown_reuse=0 wrong_tokens=5\n",r->seen);
}

enum Outcome { FINISH, CANCELLED, LATE, AFTER_NOTE, AFTER_DROP, FAILED_CLOSE };
static void bridged(enum Outcome outcome)
{
    struct Request *r=&state.req;
    state.mode=BRIDGE;
    state.fail_close=outcome==FAILED_CLOSE;
    r->accept_cancel=outcome==CANCELLED;
    start();
    observe(QUEUED);
    Token token=r->token;
    assert(same(token,active()) && !cancel(token));
    assert(!state.closes && !state.validated && !r->joined_copies);
    if (outcome==CANCELLED || outcome==LATE) {
        assert(stop(token));
        for (unsigned i=0;i<5;i++) assert(!cancel(mismatched(token,i)));
        assert(cancel(token) && !cancel(token));
        assert(!r->notified && !r->released && !may_reuse(token,1));
    }
    permit(QUEUED);
    observe(NOTIFIED);
    if (outcome==AFTER_NOTE) assert(stop(token) && !cancel(token));
    assert(r->notified && !r->released && !r->joined_copies && !state.closes);
    assert(same(token,active()) && !may_reuse(token,1));
    permit(NOTIFIED);
    observe(DROPPED);
    if (outcome==AFTER_DROP) assert(stop(token) && !cancel(token));
    assert(r->released && !r->joined_copies && !state.closes && !may_reuse(token,1));
    permit(DROPPED);
    join_application();
    assert(r->joined && state.closes==1 && !may_reuse(token,0));
    assert(r->cancelled==(outcome==CANCELLED));
    assert(r->seen==(outcome==CANCELLED ? 0u : 8192u));
    assert(r->joined_copies==!state.stopped);
    assert(state.validated==(outcome==FINISH));
    assert(sd260_guard_cell.status==(state.fail_close ? -133 : state.stopped ? -131 : 0));
    assert(may_reuse(token,1)==!state.fail_close);
    assert(state.reads==(state.stopped ? 2u : 26u));
    for (unsigned i=0;i<5;i++) assert(!may_reuse(mismatched(token,i),1));
    printf("cancel_sent=%u cancelled=%u service_read=%u copied=%u returned=%d "
           "close=1 raw=%d reuse=%d\n",r->cancel_requested,r->cancelled,r->seen,
           r->joined_copies,sd260_guard_cell.status,sd260_guard_cell.bin_close,may_reuse(token,1));
}

int main(int argc,char **argv)
{
    if (argc!=2) return 2;
    if (!strcmp(argv[1],"ordinary")) ordinary();
    else if (!strcmp(argv[1],"open")) blocked(OPENING,0);
    else if (!strcmp(argv[1],"header")) blocked(HEADER,0);
    else if (!strcmp(argv[1],"body")) blocked(BODY,0);
    else if (!strcmp(argv[1],"eof")) blocked(EOF_READ,0);
    else if (!strcmp(argv[1],"close")) blocked(CLOSING,0);
    else if (!strcmp(argv[1],"badclose")) blocked(CLOSING,1);
    else if (!strcmp(argv[1],"submit")) submitting();
    else if (!strcmp(argv[1],"outstanding")) outstanding();
    else if (!strcmp(argv[1],"finish")) bridged(FINISH);
    else if (!strcmp(argv[1],"cancelled")) bridged(CANCELLED);
    else if (!strcmp(argv[1],"late")) bridged(LATE);
    else if (!strcmp(argv[1],"notified")) bridged(AFTER_NOTE);
    else if (!strcmp(argv[1],"dropped")) bridged(AFTER_DROP);
    else if (!strcmp(argv[1],"failed")) bridged(FAILED_CLOSE);
    else return 2;
    return 0;
}

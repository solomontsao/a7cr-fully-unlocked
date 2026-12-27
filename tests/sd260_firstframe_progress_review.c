/* Standalone C11 host review. The Python driver supplies only a synthetic
 * Offer on stdin. No platform calls, mapped source images or device queues. */
#include "firstframe_progress.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#ifdef NDEBUG
#error "Assertions are required"
#endif

enum { MAIN = 11, SOURCE = 12, TRACE = 13, ORIGIN = 14, LIMIT = 32 };
enum { OK, EMPTY, ERROR, AMBIGUOUS, LOST_RELEASE };
typedef union { FfNote note; FfProgress progress; } Body;
typedef struct {
    Body body;
    Word source, size, attempts, taken, released, busy, fault;
} Inbox;

static struct {
    FfAp ap;
    FfReceiver cp;
    FfKey key;
    FfCapture c;
    Inbox main, diagnostic;
    Offer buffer;
    Word sending, sent, first, last, samples;
} x;
static Offer input;

static void time_pair(Word first, Word last)
{
    x.first = first;
    x.last = last;
    x.samples = 0;
}

static Word clock_sample(void) { return x.samples++ ? x.last : x.first; }

static Inbox *inbox(Word local)
{
    assert(local == MAIN || local == TRACE);
    return local == MAIN ? &x.main : &x.diagnostic;
}

static Inbox *address(void *p)
{
    assert(p == &x.main.body || p == &x.diagnostic.body);
    return p == &x.main.body ? &x.main : &x.diagnostic;
}

static int receive(Word local, void **p, Word wait)
{
    Inbox *q = inbox(local);
    assert(!wait && !q->busy);
    q->attempts++;
    if (q->fault == EMPTY)
        return 0;
    if (q->fault == ERROR || !q->size)
        return -1;
    q->taken++;
    q->busy = 1;
    *p = &q->body;
    return q->fault == AMBIGUOUS ? -2 : 0;
}

static int release(Word local, void *p)
{
    Inbox *q = inbox(local);
    assert(address(p) == q && q->busy);
    q->released++;
    if (q->fault == LOST_RELEASE)
        return -1;
    q->size = q->busy = 0;
    return 0;
}

static Word sender(void *p) { return address(p)->source; }
static Word length(void *p) { return address(p)->size; }
static int allocate(Word peer, void **p, Word n, Word mode)
{
    assert(peer == SOURCE && n == sizeof(Offer) && !mode && !x.sending && !x.sent);
    *p = &x.buffer;
    x.sending = 1;
    return 0;
}

static void source(void *p, Word local)
{
    assert(p == &x.buffer && local == MAIN && x.sending);
}

static int post(Word peer, void *p)
{
    assert(peer == SOURCE && p == &x.buffer && x.sending && !x.sent);
    assert(!memcmp(&input, p, sizeof(input)));
    x.sending = 0;
    x.sent = 1;
    return 0;
}

static const FfMailbox regular = {
    SOURCE, MAIN, allocate, source, post, release, receive, sender, length, clock_sample
};
static const FfMailbox diagnostic = {
    ORIGIN, TRACE, 0, 0, 0, release, receive, sender, length, clock_sample
};

static void enqueue(const FfProgress *progress)
{
    assert(!x.diagnostic.busy);
    x.diagnostic.body.progress = *progress;
    x.diagnostic.source = ORIGIN;
    x.diagnostic.size = sizeof(*progress);
}

static void put(const FfNote *note)
{
    assert(!x.main.busy);
    x.main.body.note = *note;
    x.main.size = sizeof(*note);
    x.main.source = SOURCE;
}

static Word software(Word now, const Manifest *image, FfNote *note)
{
    FfEvent event = {x.key, now, FF_SOFTWARE, 0, 1, 1};
    return ff_step(&x.cp, &event, 0, image, note);
}

static void select_slot(Word slot, Word ticket)
{
    memset(&x, 0, sizeof(x));
    x.key = (FfKey){input.image.id, ticket, 39, 249+slot};
    x.ap.local.key = x.cp.local.key = x.key;
    x.cp.reader.id = input.image.id;
    x.ap.deadline = x.cp.deadline = LIMIT;
    FfNote note = {0};
    FfEvent e = {x.key, 1, FF_READY, 0, sizeof(input), 6};
    assert(ff_step(&x.cp, &e, 0, 0, &note) == FF_READY);
    put(&note);
    time_pair(2, 2);
    assert(ff_poll(&x.ap, &regular, &input, 0) == FF_SENT);
    assert(x.main.taken == 1 && x.main.released == 1 && x.sent && !x.sending);
    e = (FfEvent){x.key, 3, FF_OFFER, sizeof(input), 0, 0};
    assert(ff_step(&x.cp, &e, &x.buffer, &input.image, 0) == FF_CHOSEN);
    Word selector[] = { 0x402f0005, x.key.serial, x.key.marker };
    e = (FfEvent){x.key, 4, FF_SELECTED, sizeof(selector), 1, x.key.marker};
    assert(ff_step(&x.cp, &e, selector, 0, 0) == FF_SELECTED);
}

static void capture(Word action, Word bank, Word cc)
{
    assert(bank < 2 && cc < 2);
    FfCapture *c = &x.c;
    memset(c, 0, sizeof(*c));
    Word *p = c->before;
    p[0]=0x314c524e; p[1]=1; p[6]=p[7]=4; p[8]=p[9]=bank;
    p[24]=p[25]=1; p[188]=6;
    p[32]=0x31434e41; p[33]=1; p[36]=3; p[38]=action==FF_R2_RESET;
    p[39]=p[41]=x.key.marker-249; p[40]=action;
    p[55]=p[56+cc]=p[58]=p[59]=action==FF_R2_RESET ? 6 : 1;
    p[91]=15; p[92]=p[94]=p[95]=1;
    p[96]=0x3150554e; p[109]=1;
    p[144]=p[145]=p[155+bank]=p[162]=1; p[148]=490; p[153]=4*FF_LUT;
    memcpy(c->after, p, sizeof(c->after));
    c->slot_epoch=c->owner_count=1;
    c->expected_action=action;
    if (action == FF_R2_ACTIVATE) {
        c->has_payload=1;
        c->bank_source=c->video_source=c->sealed_source=5+bank;
        for (unsigned i=0; i<FF_LUT; ++i)
            c->sealed[i]=c->owned[i]=c->expected[i]=(unsigned char)(1+i%253);
    }
}

static FfProgress observe(void)
{
    FfReceiver before=x.cp;
    FfProgress bank={0};
    assert(ff_observe_bank(&x.cp, &x.c, 5, &bank) == FF_BANK_LOGGED);
    assert(!memcmp(&x.cp, &before, sizeof(before)));
    assert(bank.kind == FF_BANK_R2 && bank.epoch == 1 && bank.offer_crc == input.crc);
    assert(!memcmp(&bank.key, &x.key, sizeof(x.key)));
    return bank;
}

/* A progress poll must not change the main mailbox, AP, CP or its lease. */
static Word read_note(Word action, FfProgress *logged)
{
    FfReceiver cp=x.cp;
    FfAp ap=x.ap;
    Inbox main_q=x.main;
    Word code=ff_read_progress(&x.ap, &diagnostic, action, logged);
    assert(!memcmp(&cp, &x.cp, sizeof(cp)) && !memcmp(&ap, &x.ap, sizeof(ap)));
    assert(!memcmp(&main_q, &x.main, sizeof(main_q)));
    assert(x.sent==1 && !x.sending);
    return code;
}

static void reject_capture(void)
{
    FfProgress out={0};
    assert(!ff_observe_bank(&x.cp, &x.c, 5, &out));
    assert(!out.kind && x.cp.local.phase==FF_SELECTED && x.ap.local.phase==FF_SENT);
}

static void normal(void)
{
    unsigned cases=0;
    for (Word slot=0; slot<6; slot++)
    for (Word action=2; action<=4; action+=2)
    for (Word bank=0; bank<2; bank++)
    for (Word cc=0; cc<2; cc++) {
        select_slot(slot, 8+cases++);
        capture(action, bank, cc);
        FfProgress observed=observe(), duplicate=observed, logged={0};
        assert(observed.action==action && observed.bytes==(action==4 ? FF_LUT : 0));
        assert(observed.bank_tag==(bank ? 0xaaaaaaaau : 0x55555555u));
        assert(!ff_observe_bank(&x.cp, &x.c, 5, &duplicate));
        assert(!memcmp(&observed, &duplicate, sizeof(observed)));
        enqueue(&observed);
        time_pair(6, 6);
        assert(read_note(action,&logged)==FF_BANK_LOGGED);
        assert(!memcmp(&observed,&logged,sizeof(logged)));
        enqueue(&observed);
        assert(!read_note(action,&logged));
        assert(x.diagnostic.attempts==1 && x.diagnostic.released==1);
        assert(!x.diagnostic.busy && x.ap.local.phase==FF_SENT && x.cp.local.phase==FF_SELECTED);
        FfNote done={0};
        assert(software(7, &input.image, &done)==FF_SOFTWARE);
        put(&done);
        time_pair(8,8);
        assert(ff_poll(&x.ap,&regular,0,1)==FF_SOFTWARE);
        assert(!ff_poll(&x.ap,&regular,0,1));
        FfProgress after={0};
        assert(!read_note(action,&after) && !ff_observe_bank(&x.cp,&x.c,9,&after));
        assert(x.diagnostic.attempts==1 && x.main.released==2);
    }
    printf("normal=%u\n", cases);
}

static void guards(void)
{
    unsigned negatives=0, cumulative=0;
    for (Word action=2; action<=4; action+=2)
    for (Word bank=0; bank<2; bank++) {
        select_slot(2,34+action+bank);
        capture(action,bank,0);
        x.c.before[113]=x.c.after[113]=7;
        (void)observe();
        cumulative++;
        for (unsigned i=112;i<=115;i++) {
            if (i==113)
                continue;
            capture(action,bank,0);
            x.c.before[i]=x.c.after[i]=1;
            if (i==112)
                x.c.before[113]=x.c.after[113]=1;
            reject_capture();
            ++negatives;
        }
        for (unsigned i=0;i<192;i++) {
            capture(action,bank,0);
            x.c.after[i] ^= 1;
            reject_capture();
            ++negatives;
        }
        capture(action,bank,1);
        x.c.before[56]=x.c.after[56]=action==4 ? 6 : 1;
        reject_capture();
        ++negatives;
        capture(action,bank,0);
        x.c.expected_action=6-action;
        reject_capture();
        ++negatives;
        capture(action,bank,0);
        x.c.has_payload^=1;
        reject_capture();
        ++negatives;
        capture(action,bank,0);
        x.c.slot_epoch=2;
        reject_capture();
        ++negatives;
        capture(action,bank,0);
        x.c.owner_count=0;
        reject_capture();
        ++negatives;
        capture(action,bank,0);
        unsigned char *views[]={x.c.sealed,x.c.owned,x.c.expected};
        for (unsigned view=0;view<3;view++)
        for (unsigned i=0;i<FF_LUT;i++) {
            views[view][i]^=1;
            reject_capture();
            views[view][i]^=1;
            ++negatives;
        }
        if (action==FF_R2_RESET) {
            x.c.sealed[811]=x.c.expected[811]=x.c.owned[811]=4;
            reject_capture();
            ++negatives;
        }
    }
    printf("guard_rejections=%u cumulative=%u\n",negatives,cumulative);
}

static void bit_pairs(void)
{
    unsigned rejected=0, legal=0;
    for (Word action=2;action<=4;action+=2)
    for (Word bank=0;bank<2;bank++) {
        select_slot(4,50+action+bank);
        capture(action,bank,0);
        FfProgress known=observe(), logged={0};
        time_pair(6,6);
        for (unsigned i=0;i<8*sizeof(known);i++)
        for (unsigned j=i+1;j<8*sizeof(known);j++) {
            FfProgress test=known;
            unsigned char *p=(unsigned char *)&test;
            p[i/8]^=(unsigned char)(1u<<(i%8));
            p[j/8]^=(unsigned char)(1u<<(j%8));
            enqueue(&test);
            assert(!read_note(action,&logged) && !logged.kind && !x.diagnostic.busy);
            ++rejected;
        }
        /* The receiver has no independent bank choice. A complete alternate
         * legal tag must be documented as another reported value only. */
        known.bank_tag=~known.bank_tag;
        enqueue(&known);
        assert(read_note(action,&logged)==FF_BANK_LOGGED && logged.bank_tag==known.bank_tag);
        assert(x.ap.local.phase==FF_SENT && x.cp.local.phase==FF_SELECTED);
        ++legal;
    }
    printf("two_bit_rejections=%u other_legal_tag=%u\n",rejected,legal);
}

static void stale(void)
{
    unsigned identities=0, kinds=0;
    for (Word action=2;action<=4;action+=2) {
        select_slot(4,61);
        capture(action,0,0);
        FfProgress old=observe();
        select_slot(4,62);
        capture(action,0,0);
        FfProgress current=observe(), logged={0};
        assert(current.offer_crc==old.offer_crc);
        time_pair(6,6);
        for (unsigned i=0;i<6;i++) {
            FfProgress wrong=current;
            Word *parts[]={&wrong.key.id.boot, &wrong.key.id.owner, &wrong.key.id.generation,
                           &wrong.key.ticket, &wrong.key.serial, &wrong.key.marker};
            *parts[i]+=1;
            enqueue(&wrong);
            assert(!read_note(action,&logged) && !logged.kind);
            ++identities;
        }
        enqueue(&old);
        assert(!read_note(action,&logged) && !logged.kind);
        ++identities;
        for (unsigned i=0;i<10;i++) {
            FfProgress bad=current;
            if (i==0) bad.kind=FF_READY_R2;
            if (i==1) bad.kind=FF_DONE_R2;
            if (i==2) bad.kind=FF_BANK_UNCERTAIN;
            if (i==3) bad.epoch=2;
            if (i==4) bad.bytes=bad.bytes ? 0 : FF_LUT;
            if (i==5) bad.offer_crc^=1;
            if (i==6) bad.action=6-action;
            enqueue(&bad);
            if (i==7) x.diagnostic.source=SOURCE;
            if (i==8) x.diagnostic.size=sizeof(FfNote);
            assert(!read_note(i==9 ? 6-action : action,&logged));
            assert(!logged.kind && !x.diagnostic.busy);
            ++kinds;
        }
        enqueue(&current);
        Word attempts=x.diagnostic.attempts;
        assert(!read_note(0,&logged) && !read_note(3,&logged));
        assert(x.diagnostic.attempts==attempts);
        assert(read_note(action,&logged)==FF_BANK_LOGGED);
        assert(x.ap.local.phase==FF_SENT && x.cp.local.phase==FF_SELECTED);
    }
    printf("identity=%u mismatched=%u\n",identities,kinds);
}

static void limits(void)
{
    unsigned checks=0;
    for (Word action=2;action<=4;action+=2) {
        Word wrong[]={0,1,LIMIT,0xffffffffu};
        for (unsigned i=0;i<4;i++) {
            select_slot(3,71+i);
            capture(action,1,1);
            FfProgress bank=observe(), cp={0}, ap={0};
            assert(!ff_observe_bank(&x.cp,&x.c,wrong[i],&cp));
            assert(cp.kind==FF_BANK_EXPIRED && !ff_observe_bank(&x.cp,&x.c,6,&cp));
            enqueue(&bank);
            time_pair(wrong[i],6);
            assert(!read_note(action,&ap) && ap.kind==FF_BANK_EXPIRED);
            time_pair(7,7);
            assert(!read_note(action,&ap) && !x.samples && !x.diagnostic.attempts);
            select_slot(3,81+i);
            capture(action,1,1);
            bank=observe();
            FfProgress late={0};
            enqueue(&bank);
            time_pair(6,wrong[i]);
            assert(!read_note(action,&late) && late.kind==FF_BANK_EXPIRED);
            assert(x.diagnostic.released==1 && !x.diagnostic.busy);
            time_pair(7,7);
            enqueue(&bank);
            assert(!read_note(action,&late) && !x.samples && x.diagnostic.attempts==1);
            checks+=3;
        }
        select_slot(3,87);
        capture(action,1,1);
        FfProgress bank=observe(), out={0};
        enqueue(&bank);
        time_pair(LIMIT-1,LIMIT-1);
        assert(read_note(action,&out)==FF_BANK_LOGGED);
        FfNote reply={0};
        assert(software(LIMIT,&input.image,&reply)==FF_CLOSED);
        assert(!reply.kind && !software(LIMIT-1,&input.image,&reply));
        time_pair(LIMIT,LIMIT);
        assert(ff_poll(&x.ap,&regular,0,1)==FF_UNCERTAIN);
        assert(!ff_poll(&x.ap,&regular,0,1));
        FfProgress late={0};
        enqueue(&bank);
        assert(!read_note(action,&late) && !late.kind);
        assert(x.ap.local.phase==FF_UNCERTAIN && x.cp.local.phase==FF_CLOSED);
    }
    printf("clock_rejections=%u late_completion=2\n", checks);
}

static void high_water(void)
{
    unsigned cp_cases=0, ap_cases=0, late=0, valid=0;
    for (Word action=2;action<=4;action+=2) {
        for (Word rewind=0;rewind<=1;rewind++) {
            select_slot(1,224+rewind);
            capture(action,1,1);
            FfProgress cp={0};
            x.c.owner_count=0;
            assert(!ff_observe_bank(&x.cp,&x.c,12,&cp));
            assert(!cp.kind && cp.epoch==12);
            x.c.owner_count=1;
            if (rewind) {
                assert(!ff_observe_bank(&x.cp,&x.c,11,&cp));
                assert(cp.kind==FF_BANK_EXPIRED && !ff_observe_bank(&x.cp,&x.c,13,&cp));
                ++cp_cases;
            } else {
                assert(ff_observe_bank(&x.cp,&x.c,12,&cp)==FF_BANK_LOGGED);
                assert(cp.kind==FF_BANK_R2 && cp.epoch==1);
                ++valid;
            }
        }
        /* OK receives and releases a mismatched message. EMPTY and ERROR
         * return no lease at all. All three must retain the final timestamp. */
        for (Word fault=OK;fault<=ERROR;fault++)
        for (Word mode=0;mode<4;mode++) {
            select_slot(0,235+4*fault+mode);
            capture(action,0,0);
            FfProgress bank=observe(), ap={0};
            enqueue(&bank);
            x.diagnostic.source=SOURCE;
            x.diagnostic.fault=fault;
            time_pair(8,mode==2 ? 7 : mode==3 ? LIMIT : 12);
            assert(!read_note(action,&ap) && x.samples==2);
            assert(x.diagnostic.attempts==1 && !x.diagnostic.busy);
            assert(x.diagnostic.released==(fault==OK));
            x.diagnostic.fault=OK;
            enqueue(&bank);
            if (mode>=2) {
                assert(ap.kind==FF_BANK_EXPIRED);
                ++late;
            } else {
                assert(!ap.kind && ap.epoch==12);
                if (!mode) {
                    time_pair(12,12);
                    assert(read_note(action,&ap)==FF_BANK_LOGGED);
                    assert(ap.kind==FF_BANK_R2 && ap.epoch==1);
                    ++valid;
                    continue;
                }
                time_pair(11,11);
                assert(!read_note(action,&ap) && ap.kind==FF_BANK_EXPIRED);
                ++ap_cases;
            }
            time_pair(13,13);
            assert(!read_note(action,&ap) && !x.samples && x.diagnostic.attempts==1);
        }
    }
    printf("cp_rewind=%u ap_rewind=%u delayed=%u equal_time=%u\n",cp_cases,ap_cases,late,valid);
}


static void leases(void)
{
    unsigned retired=0, empty=0, restarted=0;
    for (Word action=2;action<=4;action+=2)
    for (Word fault=EMPTY;fault<=LOST_RELEASE+1;fault++) {
        select_slot(5,90+fault);
        capture(action,1,0);
        FfProgress bank=observe(), out={0};
        enqueue(&bank);
        if (fault>LOST_RELEASE)
            x.diagnostic.body.progress.kind=FF_READY_R2;
        x.diagnostic.fault=fault>LOST_RELEASE ? LOST_RELEASE : fault;
        time_pair(6,6);
        Word code=read_note(action,&out);
        assert(x.diagnostic.attempts==1 && x.ap.local.phase==FF_SENT);
        assert(x.cp.local.phase==FF_SELECTED);
        if (fault<=ERROR) {
            assert(!code && !out.kind && !x.diagnostic.busy);
            assert(!x.diagnostic.taken && !x.diagnostic.released);
            x.diagnostic.fault=OK;
            assert(read_note(action,&out)==FF_BANK_LOGGED);
            assert(x.diagnostic.taken==1 && x.diagnostic.released==1);
            ++empty;
            continue;
        }
        assert(code==FF_BANK_UNCERTAIN && out.kind==FF_BANK_UNCERTAIN);
        assert(x.diagnostic.taken==1 && x.diagnostic.busy);
        assert(x.diagnostic.released==(fault==AMBIGUOUS ? 0u : 1u));
        assert(!read_note(action,&out) && x.diagnostic.attempts==1);
        time_pair(LIMIT,LIMIT);
        assert(ff_poll(&x.ap,&regular,0,1)==FF_UNCERTAIN);
        FfNote done={0};
        assert(software(LIMIT,&input.image,&done)==FF_CLOSED && !done.kind);
        assert(x.diagnostic.busy && x.diagnostic.attempts==1);
        ++retired;

        /* New simulation, not reclamation of the previous queue or lease. */
        select_slot(5,120+fault);
        capture(action,1,0);
        FfProgress fresh=observe(), logged={0};
        enqueue(&bank);
        time_pair(6,6);
        assert(!read_note(action,&logged) && !logged.kind);
        enqueue(&fresh);
        assert(read_note(action,&logged)==FF_BANK_LOGGED);
        assert(x.diagnostic.taken==2 && x.diagnostic.released==2);
        assert(!x.diagnostic.busy && x.ap.local.phase==FF_SENT);
        ++restarted;
    }
    printf("empty=%u quarantined=%u fresh=%u\n",empty,retired,restarted);
}

static void isolation(void)
{
    unsigned misrouted=0, wrong_queue=0, closed=0;
    for (Word action=2;action<=4;action+=2) {
        for (Word slot=0;slot<6;slot++)
        for (Word shortened=0;shortened<2;shortened++) {
            select_slot(slot,141+misrouted);
            capture(action,shortened,1);
            FfProgress bank=observe();
            x.main.body.progress=bank;
            x.main.source=SOURCE;
            x.main.size=shortened ? sizeof(FfNote) : sizeof(FfProgress);
            time_pair(6,6);
            assert(ff_poll(&x.ap,&regular,0,1)==FF_UNCERTAIN);
            assert(x.main.taken==2 && x.main.released==2 && !x.main.busy);
            FfNote done={0};
            assert(software(7,&input.image,&done)==FF_SOFTWARE);
            put(&done);
            time_pair(8,8);
            assert(!ff_poll(&x.ap,&regular,0,1) && x.main.attempts==2);
            assert(x.ap.local.phase==FF_UNCERTAIN);
            ++misrouted;
        }
        select_slot(1,181+action);
        capture(action,1,0);
        FfNote reply={0};
        assert(software(6,&input.image,&reply)==FF_SOFTWARE);
        FfProgress result={0};
        x.diagnostic.body.note=reply;
        x.diagnostic.source=ORIGIN;
        x.diagnostic.size=sizeof(reply);
        time_pair(7,7);
        assert(!read_note(action,&result) && !result.kind);
        assert(x.diagnostic.released==1 && x.ap.local.phase==FF_SENT);
        ++wrong_queue;

        select_slot(1,194+action);
        capture(action,0,1);
        FfProgress bank=observe(), out={0};
        enqueue(&bank);
        time_pair(6,6);
        assert(read_note(action,&out)==FF_BANK_LOGGED);
        Manifest changed=input.image;
        changed.items[71].digest[7]^=1;
        FfNote none={0};
        assert(software(7,&changed,&none)==FF_CLOSED && !none.kind);
        assert(!software(8,&input.image,&none) && !none.kind);
        time_pair(9,9);
        assert(ff_poll(&x.ap,&regular,0,1)==FF_UNCERTAIN);
        assert(x.ap.local.phase==FF_UNCERTAIN && x.cp.local.phase==FF_CLOSED);
        ++closed;
    }
    printf("misrouted=%u wrong_queue=%u manifest_drift=%u\n",misrouted,wrong_queue,closed);
}

/* Synchronous callbacks are serialized on the host thread. A callback may
 * notify the same actor or synchronously finish the independent main poll. */
enum { AT_START, AT_RECEIVE, AT_SENDER, AT_LENGTH, AT_RETURN, AT_END };
enum { REENTER, MAIN_FAIL, MAIN_DONE };
static struct {
    FfProgress out;
    FfMailbox mail;
    Word at, mode, action, calls;
} observer;

static Word main_tick(void) { return 7; }

static void notify(Word at)
{
    if (observer.at!=at || observer.calls) return;
    ++observer.calls;
    assert(observer.out.kind==FF_BANK_UNCERTAIN);
    if (observer.mode==REENTER) {
        FfProgress before=observer.out;
        Word attempts=x.diagnostic.attempts, samples=x.samples;
        assert(!ff_read_progress(&x.ap,&observer.mail,observer.action,&observer.out));
        assert(!memcmp(&observer.out,&before,sizeof(before)));
        assert(x.diagnostic.attempts==attempts && x.samples==samples);
        return;
    }
    FfMailbox primary=regular;
    primary.clock=main_tick;
    if (observer.mode==MAIN_DONE) {
        FfNote separate={0};
        assert(software(7,&input.image,&separate)==FF_SOFTWARE);
        put(&separate);
        assert(ff_poll(&x.ap,&primary,0,1)==FF_SOFTWARE);
    } else {
        assert(!x.main.size && ff_poll(&x.ap,&primary,0,1)==FF_UNCERTAIN);
    }
}

static Word nested_time(void)
{
    notify(x.samples ? AT_END : AT_START);
    return clock_sample();
}

static int nested_receive(Word local, void **p, Word wait)
{
    notify(AT_RECEIVE);
    return receive(local,p,wait);
}

static Word nested_sender(void *p)
{
    notify(AT_SENDER);
    return sender(p);
}

static Word nested_length(void *p)
{
    notify(AT_LENGTH);
    return length(p);
}

static int nested_release(Word local, void *p)
{
    notify(AT_RETURN);
    return release(local,p);
}

static void nested(void)
{
    unsigned ignored=0, no_borrow=0, main_failed=0, main_ok=0;
    for (Word action=2;action<=4;action+=2)
    for (Word mode=REENTER;mode<=MAIN_DONE;mode++)
    for (Word at=AT_START;at<=AT_END;at++) {
        select_slot(4,260+6*mode+at);
        capture(action,1,1);
        FfProgress bank=observe();
        enqueue(&bank);
        memset(&observer,0,sizeof(observer));
        observer.at=at;
        observer.mode=mode;
        observer.action=action;
        observer.mail=(FfMailbox){
            ORIGIN, TRACE, 0, 0, 0, nested_release, nested_receive,
            nested_sender, nested_length, nested_time
        };
        time_pair(7,7);
        Word result=ff_read_progress(&x.ap,&observer.mail,action,&observer.out);
        assert(observer.calls==1 && !x.diagnostic.busy);
        if (mode==REENTER) {
            assert(result==FF_BANK_LOGGED && !memcmp(&bank,&observer.out,sizeof(bank)));
            assert(x.diagnostic.attempts==1 && x.diagnostic.released==1);
            assert(x.ap.local.phase==FF_SENT && x.cp.local.phase==FF_SELECTED);
            ++ignored;
        } else {
            assert(!result && observer.out.kind==FF_BANK_EXPIRED);
            if (at==AT_START) {
                assert(!x.diagnostic.attempts && !x.diagnostic.released);
                ++no_borrow;
            } else {
                assert(x.diagnostic.attempts==1 && x.diagnostic.released==1);
            }
            if (mode==MAIN_FAIL) {
                assert(x.ap.local.phase==FF_UNCERTAIN && x.cp.local.phase==FF_SELECTED);
                ++main_failed;
            } else {
                assert(x.ap.local.phase==FF_SOFTWARE && x.cp.local.phase==FF_SOFTWARE);
                ++main_ok;
            }
        }
    }
    printf("nested=%u primary_failed=%u primary_done=%u no_borrow=%u\n",
           ignored,main_failed,main_ok,no_borrow);
}

static void cc1_paths(void)
{
    unsigned accepted=0, rejected=0, sources=0;
    Word pair[]={0,1,6};
    for (Word action=2;action<=4;action+=2)
    for (Word bank=0;bank<2;bank++) {
        Word ok=action==FF_R2_RESET ? 6 : 1;
        for (unsigned left=0;left<3;left++)
        for (unsigned right=0;right<3;right++) {
            select_slot(3,300+3*left+right);
            capture(action,bank,0);
            x.c.before[56]=x.c.after[56]=pair[left];
            x.c.before[57]=x.c.after[57]=pair[right];
            if ((left || right) && (!left || pair[left]==ok) && (!right || pair[right]==ok)) {
                (void)observe();
                ++accepted;
            } else {
                reject_capture();
                ++rejected;
            }
        }
        for (unsigned k=0;k<4;k++) {
            select_slot(3,320+k);
            capture(action,bank,1);
            if (k==0) ++x.c.bank_source;
            if (k==1) ++x.c.video_source;
            if (k==2) ++x.c.sealed_source;
            if (k==3)
                x.c.bank_source=x.c.video_source=x.c.sealed_source=action==FF_R2_RESET ? 1 : 0;
            reject_capture();
            ++sources;
        }
    }
    printf("cc1_ok=%u cc1_wrong=%u source_mismatches=%u\n",accepted,rejected,sources);
}

int main(int argc, char **argv)
{
    assert(sizeof(input)==2688 && sizeof(FfProgress)==48 && sizeof(FfNote)==40);
    assert(argc==2 && fread(&input,sizeof(input),1,stdin)==1 && fgetc(stdin)==EOF);
    if (!strcmp(argv[1],"normal")) normal();
    else if (!strcmp(argv[1],"guards")) guards();
    else if (!strcmp(argv[1],"pairs")) bit_pairs();
    else if (!strcmp(argv[1],"stale")) stale();
    else if (!strcmp(argv[1],"limits")) limits();
    else if (!strcmp(argv[1],"water")) high_water();
    else if (!strcmp(argv[1],"leases")) leases();
    else if (!strcmp(argv[1],"isolation")) isolation();
    else if (!strcmp(argv[1],"nested")) nested();
    else if (!strcmp(argv[1],"cc1")) cc1_paths();
    else return 2;
    return 0;
}

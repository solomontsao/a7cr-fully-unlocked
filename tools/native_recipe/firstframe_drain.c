#include "firstframe_drain.h"

typedef uint32_t Word;
enum { RETURNED=4, REJECTED=5, SOURCE_BACK=4, SOURCE_DROPPED=5 };
_Static_assert(sizeof(Word)==4, "32-bit capture words");

static Word issued(Word n)
{
    return n>=32 ? UINT32_MAX : (UINT32_C(1)<<n)-1u;
}

static int terminal(Word state)
{
    return state==RETURNED || state==REJECTED;
}

static Word timer(const Word *x, FfdReport *r)
{
    /* timer_state begins at word 116. Its counter pair measures the timer
     * invocation, while each submitted child has its own pending/running bit. */
    const Word *t=x+116;
    Word busy=0;
    r->timer_lease=t[0];
    r->timer_serial=t[1];
    r->armed=t[2];
    r->inside=t[4];
    r->next=t[5];
    r->pending=t[6];
    r->running=t[7];
    r->rejected=t[8];
    r->send_rejected=t[9];
    r->expired=t[10];
    r->returned=t[11];
    if (r->armed) busy|=FFD_TIMER_ARMED;
    if (r->inside) busy|=FFD_TIMER_INSIDE;
    if (r->pending) busy|=FFD_TIMER_PENDING;
    if (r->running) busy|=FFD_TIMER_RUNNING;
    Word held=x[29]>>31;
    if (held) busy|=FFD_TIMER_HELD;
    Word active=r->pending|r->running;
    if (r->inside>1 || r->next>32 || (r->pending&r->running) ||
        (active&~issued(r->next)) || held!=!!(r->inside|active) ||
        (r->armed && r->armed!=r->timer_serial) ||
        r->returned>r->expired || r->expired-r->returned!=r->inside ||
        ((r->armed|held) && (!r->timer_lease || r->timer_lease!=x[18])) ||
        ((r->next|r->armed|held) && !r->timer_serial))
        busy|=FFD_CONFLICT;
    for (Word i=0;i<r->next && i<32;i++) {
        Word id=(t[12+i/4]>>(8*(i%4)))&255u;
        Word bit=UINT32_C(1)<<i;
        if (!id || id>4) busy|=FFD_CONFLICT;
        else {
            r->issued_types[id-1]|=bit;
            if (active&bit) r->targets[id-1]|=bit;
        }
    }
    return busy;
}

int ffd_describe(const Word *x, size_t count, FfdReport *out)
{
    if (!out) return 0;
    *out=(FfdReport){.blockers=FFD_CONFLICT};
    if (!x || count!=FFD_WORDS) return 0;
    FfdReport *r=out;
    r->serial=x[1];
    r->active_epoch=x[2];
    r->workers[0]=x[6];
    r->workers[1]=x[7];
    r->workers_returned=x[6]==RETURNED && x[7]==RETURNED;
    r->source_serial=x[17];
    r->source_lease=x[18];
    r->pending_tick=x[21];
    r->source_phase=x[22];
    r->source_epoch=x[24];
    r->aux_pending=x[29]&31u;
    r->aux_running=(x[29]>>8)&31u;
    r->publication_lease=x[110];
    r->published_epoch=x[109];
    Word b=timer(x,r);
    if (!terminal(x[6]) || !terminal(x[7])) b|=FFD_WORKERS;
    if (x[5] || x[30] || (x[22]!=SOURCE_BACK && x[22]!=SOURCE_DROPPED))
        b|=FFD_SOURCE_PARENT;
    if (r->aux_pending) b|=FFD_AUX_PENDING;
    if (r->aux_running) b|=FFD_AUX_RUNNING;
    if (x[18] || x[110]) b|=FFD_SOURCE_OWNED;
    if (x[2]) b|=FFD_EPOCH_ACTIVE;
    if (x[28]) b|=FFD_RECOVERY_JOB;
    if (x[99] || x[100] || x[102] || x[111] || x[115] || x[90] || x[93])
        b|=FFD_COLLECTOR;
    if (x[98] || x[112]) b|=FFD_FRAME_USERS;
    if (x[137]) b|=FFD_POST_QUEUE;
    for (Word i=138;i<144;i++) if (x[i]) b|=FFD_POST_QUEUE;
    if (x[16] || x[97] || x[151]) b|=FFD_LOCKED;
    /* Joint committed collector exit or a fully discarded source from a
     * refused rearm. A pending tick alone has never acquired a source. */
    int committed=x[22]==SOURCE_BACK && x[25]==1 && x[31]==4 &&
                  r->workers_returned && !x[10] && !x[14] && !x[37] &&
                  x[36]==3 && x[80]==x[1] && x[109]==x[1] &&
                  x[91]==15 && x[92]==x[1] && x[94]==1 && x[95]==x[1];
    int discarded=x[22]==SOURCE_DROPPED && !x[25] && !x[31] &&
                  x[14]==1 && x[21]==1 && !x[36] && x[80]==x[109] && x[109]<x[1];
    if (!x[1] || !x[17] || x[24]!=x[1] || x[33]!=x[1] ||
        (!committed && !discarded)) b|=FFD_NO_EXIT;
    if (x[0]!=UINT32_C(0x314c524e) || x[32]!=UINT32_C(0x31434e41) ||
        x[96]!=UINT32_C(0x3150554e) || x[188]!=6 || x[6]>REJECTED ||
        x[7]>REJECTED || x[21]>1 || x[22]>5 || x[25]>1 || (x[31]&~7u) ||
        (x[29]&~UINT32_C(0x80001f1f)) || (r->aux_pending&r->aux_running) ||
        (x[18] && x[18]!=x[17]) || (x[110] && x[110]!=x[17]) ||
        (x[2] && x[2]!=x[1]) || (x[29] && !x[18]))
        b|=FFD_CONFLICT;
    r->blockers=b;
    return 1;
}

static int token(Word value) { return value && value!=UINT32_MAX; }

static int identified(const FfdSession *s)
{
    return s && token(s->boot) && token(s->owner) && token(s->generation) && token(s->channel);
}

static int same(const FfdKey *a, const FfdKey *b)
{
    return a->session.boot==b->session.boot && a->session.owner==b->session.owner &&
           a->session.generation==b->session.generation && a->session.channel==b->session.channel &&
           a->epoch==b->epoch && a->source==b->source;
}

static int inspect(const FfdKey *key, const FfdSample *s, FfdReport *r)
{
    if (!s || !token(s->sequence) || !token(s->captured_at) || !same(key,&s->original)) return 0;
    for (Word i=0;i<FFD_WORDS;i++) if (s->before[i]!=s->after[i]) return 0;
    const Word *x=s->before;
    return ffd_describe(x,FFD_WORDS,r) && !(r->blockers&FFD_CONFLICT) &&
           x[1]==key->epoch && x[24]==key->epoch && x[33]==key->epoch &&
           x[17]==key->source && x[116]==key->source;
}

static int forward(const FfdReport *last, const FfdReport *r)
{
    /* Slot indices are never recycled within one timer lease. New slots
     * can be admitted, but old completed bits may not come back to life. */
    Word old=issued(last->next);
    if (r->timer_serial<last->timer_serial || r->next<last->next ||
        r->expired<last->expired || r->returned<last->returned ||
        (r->pending&old&~last->pending) ||
        (r->running&old&~(last->pending|last->running)) ||
        (!last->active_epoch && r->active_epoch) ||
        (!last->source_lease && r->source_lease) ||
        (!last->publication_lease && r->publication_lease)) return 0;
    for (Word i=0;i<4;i++)
        if (last->issued_types[i]!=(old&r->issued_types[i])) return 0;
    for (Word i=0;i<2;i++)
        if (terminal(last->workers[i]) && last->workers[i]!=r->workers[i]) return 0;
    return 1;
}

static enum FfdAction quarantine(FfdWatch *w, Word state)
{
    w->state=state;
    w->remaining=0;
    return FFD_KEEP_ISOLATED;
}

enum FfdAction ffd_begin(FfdWatch *w, const FfdKey *k, const FfdSample *s,
                         Word now, Word deadline, Word budget)
{
    if (!w || w->state!=FFD_EMPTY) return FFD_NO_ACTION;
    if (!k || !identified(&k->session) || !token(k->epoch) || !token(k->source) ||
        !token(now) || !token(deadline) || now>=deadline || !budget || budget>FFD_MAX_POLLS ||
        !inspect(k,s,&w->last) || s->captured_at!=now || w->last.active_epoch!=k->epoch ||
        w->last.source_lease!=k->source || w->last.publication_lease!=k->source)
        return quarantine(w,FFD_INVALID);
    w->key=*k;
    w->clock=now;
    w->deadline=deadline;
    w->sequence=s->sequence;
    w->remaining=budget;
    w->state=FFD_WATCHING;
    return FFD_OBSERVE_AGAIN;
}

enum FfdAction ffd_poll(FfdWatch *w, const FfdSample *s, Word now)
{
    if (!w || w->state!=FFD_WATCHING) return FFD_NO_ACTION;
    if (!token(now) || now<w->clock) return quarantine(w,FFD_INVALID);
    w->clock=now;
    if (now>=w->deadline) return quarantine(w,FFD_ISOLATED);
    FfdReport r;
    if (!w->remaining || !inspect(&w->key,s,&r) || s->captured_at!=now ||
        s->sequence<=w->sequence ||
        !forward(&w->last,&r)) return quarantine(w,FFD_INVALID);
    w->last=r;
    w->sequence=s->sequence;
    if (!--w->remaining || !r.blockers) return quarantine(w,FFD_ISOLATED);
    return FFD_OBSERVE_AGAIN;
}

static int independent(const FfdSession *old, const FfdSession *fresh)
{
    return identified(fresh) && fresh->boot!=old->boot && fresh->owner!=old->owner &&
           fresh->generation!=old->generation && fresh->channel!=old->channel;
}

static int stopped(const FfdWatch *w, const FfdExit *p, Word sequence, Word now)
{
    return p && same(&w->key,&p->original) && p->sequence==sequence &&
           p->observed_at>w->deadline && p->observed_at>w->clock && p->observed_at<=now &&
           p->witnesses==FFD_ALL_WITNESSES && p->native_seen==issued(FFD_NATIVE_CHANNELS) &&
           !p->native_busy && token(p->sdk_requests) && p->sdk_requests>=4 && p->sdk_requests==p->sdk_returns &&
           token(p->users) && p->users>=p->sdk_requests && p->users==p->joined &&
           token(p->handles) && p->handles==p->closed && p->handles<=p->sdk_requests &&
           !p->pending_callbacks && !p->active_video && !p->outstanding_buffers && !p->errors;
}

enum FfdAction ffd_review(FfdWatch *w, const FfdSample *s, const FfdExit *p,
                          const FfdSession *fresh, Word now)
{
    if (!w || w->state!=FFD_ISOLATED) return FFD_NO_ACTION;
    if (!token(now) || now<w->clock) return quarantine(w,FFD_INVALID);
    /* No partial evidence is cached. Each separate late event needs a fresh
     * paired snapshot and the whole external record from that same batch. */
    FfdReport r;
    if (!inspect(&w->key,s,&r) || s->sequence<=w->sequence ||
        !forward(&w->last,&r)) return quarantine(w,FFD_INVALID);
    int recommend=!r.blockers && s->captured_at>w->deadline && s->captured_at>w->clock &&
                  stopped(w,p,s->sequence,now) && p->observed_at>=s->captured_at &&
                  independent(&w->key.session,fresh);
    w->last=r;
    w->sequence=s->sequence;
    w->clock=now;
    if (!recommend) return FFD_KEEP_ISOLATED;
    w->state=FFD_REVIEWED;
    return FFD_CONSIDER_FRESH;
}

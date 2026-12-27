#include "firstframe_colour.h"

enum { NEW, OPEN, IDLE, RUNNING, WAIT, RETRY, STOPPED };
_Static_assert(sizeof(FFCBarrier)==32 && sizeof(FFCEnd)==36 &&
               CR_CHANNELS==4 && CR_WORDS==405, "R2 transfer layout");

static int live(CRWord x) { return x && x < ~0u; }

static int same(const CRQuery *a, const CRQuery *b) {
    const CRUse *x=&a->id, *y=&b->id;
    return x->boot==y->boot && x->reset==y->reset && x->use==y->use &&
           x->epoch==y->epoch && x->channel==y->channel && x->bank==y->bank &&
           a->active==b->active;
}

static int bound(const FFC *f) {
    const volatile FFCPort *p=f->port;
    const FFCPort *b=&f->binding;
    return p && p->bank.boot==b->bank.boot && p->bank.format==8 &&
           p->bank.revision==2 && p->bank.mode==CISP_DEFERRED &&
           p->bank.request==b->bank.request && p->bank.completion==b->bank.completion &&
           p->bank.read_held==b->bank.read_held && p->fence==b->fence &&
           p->terminal==b->terminal;
}

static int leased(const FFC *f) {
    const volatile FFCImage *v=f->pinned;
    return v && v->lease==f->image.lease && v->epoch==f->image.epoch &&
           v->slot==f->image.slot && v->bank==f->image.bank &&
           v->strength==f->image.strength && v->table==f->image.table;
}

static void forget(FFC *f, unsigned ch) {
    f->client.slots[ch].active=f->client.slots[ch].holds=f->owner[ch]=0;
}

int ffc_stop(FFC *f) {
    if (f) {
        cisp_stop(&f->client);
        f->phase=STOPPED;
        f->pinned=0;
        for (unsigned i=0;i<CR_CHANNELS;i++) forget(f,i);
    }
    return FFC_STOP;
}

int ffc_open(FFC *f, CRWord format, CRWord revision, const volatile FFCPort *p) {
    if (!f || f->phase!=NEW || format!=8 || revision!=2) return ffc_stop(f);
    /* Require fresh, zeroed storage for each boot. */
    const unsigned char *raw=(const unsigned char *)f;
    for (unsigned i=0;i<sizeof *f;i++) if (raw[i]) return ffc_stop(f);
    f->phase=OPEN;
    f->port=p;
    if (!p) return 1;
    f->binding=*p;
    const FFCPort *b=&f->binding;
    f->last_event=b->event_sequence;
    if (!bound(f) || !live(f->last_event) || !live(b->bank.boot) || !live(b->bank.reset) ||
        !b->bank.request || !b->bank.completion || !b->bank.read_held ||
        !b->fence || !b->terminal || b->bank.reset!=p->bank.reset)
        return ffc_stop(f);
    return 1;
}

int ffc_publish(FFC *f, const FFCImage *v, const CRWord plan[CR_CHANNELS]) {
    if (!f || (f->phase!=OPEN && f->phase!=IDLE) || !v ||
        !live(v->lease) || !live(v->epoch) || v->epoch<=f->image.epoch || !v->slot || v->slot>6 ||
        v->strength>7 || v->bank>1 || !v->table || ((__UINTPTR_TYPE__)v->table & 3u))
        return ffc_stop(f);
    f->image=*v;
    f->pinned=v;
    for (unsigned i=0;i<CR_CHANNELS;i++) {
        forget(f,i);
        f->plan[i]=plan ? plan[i] : 0;
        f->seen[i]=f->unpaid[i]=0;
    }
    f->phase=IDLE;
    return 1;
}

int ffc_override(FFC *f, CRWord mask) {
    if (!f || f->phase!=IDLE || !leased(f) || !mask || (mask>>CR_CHANNELS)) return ffc_stop(f);
    for (unsigned i=0;i<CR_CHANNELS;i++)
        if (mask & (1u<<i)) forget(f,i);
    return 1;
}

/* A changed counter is only a reason to invalidate. To resume, require a
 * fresh receiver statement about all previous requests. CPU state alone
 * cannot establish that the old use never reached the terminal. */
static int drain(FFC *f, CRWord cancelled) {
    CRWord next=f->port->bank.reset;
    if (!live(next) || next!=f->binding.bank.reset+1 || !bound(f)) return 0;
    FFCBarrier b={~f->binding.bank.boot,~f->binding.bank.reset,~next,0,
                  ~f->client.serial,~f->consumed,~cancelled,~0u};
    if (f->binding.fence(&b,sizeof b)!=sizeof b || f->phase!=RUNNING ||
        !bound(f) || !leased(f) || next!=f->port->bank.reset || b.boot!=f->binding.bank.boot ||
        b.before!=f->binding.bank.reset || b.after!=next || !live(b.sequence) ||
        b.sequence<=f->last_event || b.sequence!=f->port->event_sequence ||
        b.issued!=f->client.serial || b.consumed!=f->consumed ||
        b.cancelled!=cancelled || b.outstanding) return 0;
    for (unsigned i=0;i<CR_CHANNELS;i++) forget(f,i);
    f->last_event=b.sequence;
    f->binding.bank.reset=next;
    /* Two consecutive verified resets without an amortized use. The
     * receiver has explicitly drained this session. Stop all extra calls
     * for this dispatcher, including further reset polling. */
    if (++f->resets_without_saving==2) {
        cisp_stop(&f->client);
        f->port=0;
    }
    return 1;
}

/* Guarded full adds 92 legacy bytes. The first held read costs 1712, also 92
 * more than a native transfer. A second hold saves 1560. A single pair
 * never earns back these charges. Do not spend on a known short tail or
 * fund a third unproductive armed cycle on a channel in this publication. */
static int worthwhile(FFC *f, CRWord ch) {
    CISPSlot *v=&f->client.slots[ch];
    if (f->unpaid[ch]>=2 || (!v->active && f->unpaid[ch])) return 0;
    if (!f->plan[ch]) return f->seen[ch]>=2;
    if (f->seen[ch]>f->plan[ch]) return 0;
    CRWord left=f->plan[ch]-f->seen[ch]+1;
    return left>=(v->active ? (v->holds ? 1u : 2u) : 3u);
}

int ffc_begin(FFC *f, CRWord ch, int current) {
    if (!f || !leased(f) || ch>=CR_CHANNELS || (current!=0 && current!=1)) return ffc_stop(f);
    if (f->phase==RETRY) {
        if (!f->retried || ch!=f->channel) return ffc_stop(f);
    } else if (f->phase==IDLE && f->seen[ch]<~0u-1) {
        f->seen[ch]++;
        f->retried=0;
    } else return ffc_stop(f);
    f->channel=ch;
    f->phase=RUNNING;
    const volatile FFCPort *p=f->port;
    if (p && (!bound(f) || (p->bank.reset!=f->binding.bank.reset && !drain(f,0))))
        return ffc_stop(f);
    p=f->port;  /* A successful drain can switch to native-only mode. */
    if (!current || f->retried) forget(f,ch);
    f->path=FFC_ORIGINAL;
    if (p && worthwhile(f,ch)) {
        int held=cisp_begin(&f->client,&p->bank,f->image.epoch,ch,
                            f->image.bank,f->image.table,current && !f->retried);
        if (f->phase!=RUNNING || f->client.retired || !bound(f) || !leased(f) ||
            f->binding.bank.reset!=f->client.reset) return ffc_stop(f);
        if (held) {
            if (f->retried || !current || !f->owner[ch]) return ffc_stop(f);
            f->path=FFC_PINNED;
        } else if (f->client.phase==CISP_UPLOAD) {
            f->owner[ch]=0;
            f->path=FFC_UPLOAD;
        }
    }
    if (f->path==FFC_ORIGINAL) forget(f,ch);
    f->phase=WAIT;
    return (int)f->path;
}

int ffc_finish(FFC *f, CRWord ch, const FFCImage *image, int current) {
    if (!f || f->phase!=WAIT || ch!=f->channel || ch>=CR_CHANNELS || current!=1 ||
        image!=f->pinned || !leased(f)) return ffc_stop(f);
    f->phase=RUNNING;
    if (f->path==FFC_ORIGINAL) {
        f->phase=IDLE;
        return FFC_ORIGINAL;
    }
    CISPState *state=&f->client;
    const volatile FFCPort *p=f->port;
    if (!bound(f) || state->retired || state->serial!=state->pending.use)
        return ffc_stop(f);
    if (p->bank.reset!=f->binding.bank.reset) {
        if (f->path!=FFC_PINNED || f->retried || !drain(f,state->pending.use))
            return ffc_stop(f);
        f->retried=1;
        f->phase=RETRY;
        return FFC_RETRY;
    }
    if (f->path==FFC_UPLOAD) {
        if (!cisp_finish(state,&p->bank,image->epoch,ch,image->bank,image->table))
            return ffc_stop(f);
        f->owner[ch]=state->serial;
    } else if (f->path!=FFC_PINNED) return ffc_stop(f);
    CISPSlot *v=&state->slots[ch];
    CRQuery use={state->pending,v->active};
    if (f->phase!=RUNNING || !bound(f) || !leased(f) || state->phase!=CISP_IDLE || state->retired ||
        !live(v->active) || v->active!=v->high || !live(f->owner[ch]) ||
        use.id.boot!=p->bank.boot || use.id.reset!=p->bank.reset ||
        use.id.epoch!=f->image.epoch || use.id.bank!=f->image.bank ||
        use.id.use!=state->serial || use.id.channel!=ch) return ffc_stop(f);
    FFCEnd done={.observed={{~use.id.boot,~use.id.reset,~use.id.use,~use.id.epoch,
                              ~use.id.channel,~use.id.bank},~use.active},
                 .sequence=0,.latched_by=~f->owner[ch]};
    CRQuery request=use;
    if (f->binding.terminal(&request,&done,sizeof done)!=sizeof done ||
        f->phase!=RUNNING || !bound(f) || !leased(f) || p->bank.reset!=use.id.reset ||
        !same(&request,&use) || !same(&done.observed,&use) ||
        done.latched_by!=f->owner[ch] || !live(done.sequence) ||
        done.sequence<=f->last_event || done.sequence!=p->event_sequence) return ffc_stop(f);
    f->last_event=done.sequence;
    f->consumed=state->serial;
    if (f->path==FFC_UPLOAD) f->unpaid[ch]++;
    if (f->path==FFC_PINNED && v->holds>=2)
        f->unpaid[ch]=f->resets_without_saving=0;
    f->phase=IDLE;
    return FFC_CONSUMED;
}

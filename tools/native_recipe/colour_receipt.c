/* Portable colour application logic only. CPU completion is a prerequisite
 * for sampling, never the data source of a peripheral completion. */
#include "colour_receipt.h"

_Static_assert(sizeof(CRWord)==4 && sizeof(CRUse)==24 && sizeof(CRQuery)==28 &&
               sizeof(CRReply)==32 && sizeof(CRDone)==32 && sizeof(CRState)==144,
               "colour receipt protocol");

static int live(CRWord value) { return value && value < ~0u; }

static int same(const CRUse *a,const CRUse *b) {
    return a->boot==b->boot && a->reset==b->reset && a->use==b->use &&
           a->epoch==b->epoch && a->channel==b->channel && a->bank==b->bank;
}

static void clear(CRState *s) {
    s->waiting=0;
    for(unsigned i=0;i<CR_CHANNELS;i++) {
        s->slots[i].active=0;
    }
}

static int synced(CRState *s, const volatile CRPort *p) {
    return !s->retired && p->revision==2 && p->mode==s->mode &&
           p->boot==s->boot && p->reset==s->reset && p->request &&
           p->completion && p->read;
}

static int retire(CRState *s) {
    clear(s);
    s->retired=1;
    return 0;
}

int cr_begin(CRState *s,const volatile CRPort *p,CRWord epoch,CRWord ch,
             CRWord bank,int cpu_current) {
    if (!s || !p) return 0;
    if (s->retired || !live(p->boot) || !live(p->reset) || !live(epoch) ||
        ch>=CR_CHANNELS || bank>1 || p->mode<CR_OBSERVE || p->mode>CR_ADAPTIVE ||
        s->serial>=~0u-1 || s->waiting) return retire(s);
    if (!s->boot) {
        s->boot=p->boot;
        s->mode=p->mode;
    }
    if (s->reset>p->reset) return retire(s);
    if (s->reset!=p->reset) {
        clear(s);
        for (unsigned i=0;i<CR_CHANNELS;i++) {
            s->slots[i].high=0;
            s->slots[i].losses=0;
            s->slots[i].epoch=0;
            s->slots[i].seen=0;
        }
        s->reset=p->reset;
    }
    if (!synced(s,p)) return retire(s);
    CRSlot *v=&s->slots[ch];
    if (epoch<v->epoch || (v->epoch==epoch && v->bank!=bank)) return retire(s);
    if (epoch!=v->epoch) {
        v->active=0;
        v->epoch=epoch;
        v->bank=bank;
        v->seen=0;
        v->losses=0;
    }
    if (!cpu_current) v->active=0;
    /* Optional traffic policy: the first use on a channel is always a
     * full, unmonitored write. Only consider a monitored upload on a
     * repeat. After two consecutive misses, stop for this epoch. */
    if (s->mode==CR_ADAPTIVE && (!v->seen || v->losses>=2)) {
        v->seen=1;
        v->active=0;
        return 0;
    }
    v->seen=1;
    CRQuery q;
    volatile CRWord *wire=(volatile CRWord *)&q;
    wire[0]=s->boot;wire[1]=s->reset;wire[2]=++s->serial;
    wire[3]=epoch;wire[4]=ch;wire[5]=bank;
    wire[6]=s->mode==CR_OBSERVE ? 0 : v->active;
    CRReply answer;
    volatile CRWord *reply=(volatile CRWord *)&answer;
    for (unsigned i=0;i<sizeof(answer)/sizeof(CRWord);i++) reply[i]=0;
    v->active=0;
    /* Response fields must all be written on success. */
    s->waiting=2; /* Service callbacks cannot reenter this state. */
    if (p->request(&q,&answer)!=1 || !synced(s,p) ||
        !same(&q.id,&answer.query.id) || answer.query.active!=q.active)
        return retire(s);
    if (answer.result==CR_HELD) {
        if (!q.active || !cpu_current || q.active!=v->high) return retire(s);
        v->active=q.active;
        v->losses=0;
        s->waiting=0;
        return 1;
    }
    if (answer.result!=CR_ARMED) return retire(s);
    if (v->losses<2) v->losses++;
    s->pending.boot=q.id.boot;
    s->pending.reset=q.id.reset;
    s->pending.use=q.id.use;
    s->pending.epoch=q.id.epoch;
    s->pending.channel=q.id.channel;
    s->pending.bank=q.id.bank;
    s->waiting=1;
    return 0;
}

int cr_finish(CRState *s, const volatile CRPort *p, CRWord epoch, CRWord ch,
              CRWord bank, const CRWord *payload) {
    if (!s || !p || s->retired) return 0;
    if (!s->waiting) {
        /* Never grant credit after a failed ordinary transfer. */
        if (!payload) clear(s);
        return 0;
    }
    if (s->waiting!=1) return retire(s);
    s->waiting=2;
    CRUse *q=&s->pending;
    if (!payload || !synced(s,p) || ch>=CR_CHANNELS || bank>1 ||
        q->epoch!=epoch || q->channel!=ch || q->bank!=bank)
        return retire(s);
    CRSlot *v=&s->slots[ch];
    const CRDone *end=p->completion();
    if (!end || !synced(s,p) || !same(&end->id,q) || end->result!=CR_COMPLETE ||
        !live(end->active) || end->active<=v->high) return retire(s);
    CRWord active=end->active;
    const CRWord *readback=p->read();
    if (!readback || readback==payload) return retire(s);
    CRWord diff=0;
    for (unsigned i=0;i<CR_WORDS;i++) diff |= readback[i]^payload[i];
    if (diff || !synced(s,p) || !same(&end->id,q) || end->active!=active ||
        end->result!=CR_COMPLETE) return retire(s);
    v->high=active;
    v->active=active;
    s->waiting=0;
    return 1;
}

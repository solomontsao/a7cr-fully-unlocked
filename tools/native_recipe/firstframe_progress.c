#include "firstframe_progress.h"

_Static_assert(sizeof(FfProgress)==48 && sizeof(FfCapture)==6424, "capture size");

static void ff_fill_progress(FfProgress *out, const FfState *s, Word action, Word bank) {
    out->key.id.boot=s->key.id.boot;
    out->key.id.owner=s->key.id.owner;
    out->key.id.generation=s->key.id.generation;
    out->key.ticket=s->key.ticket;
    out->key.serial=s->key.serial;
    out->key.marker=s->key.marker;
    out->offer_crc=s->offer_crc;
    out->epoch=1;
    out->action=action;
    out->bytes=action==FF_R2_ACTIVATE ? FF_LUT : 0;
    /* Complementary codewords distinguish banks under byte corruption.
     * This reports the CP observation. It is not independent AP readback. */
    out->bank_tag=bank ? 0xaaaaaaaau : 0x55555555u;
    out->kind=FF_BANK_R2;
}

#ifndef HANDOFF_AP
/* Offsets are word indices within the archived renderer's 192-word state.
 * The table covers the two measured R2 envelopes on route 1, not arbitrary
 * native settings. A native reset carrying another LUT is out of scope.
 */
Word ff_observe_bank(const FfReceiver *r, const FfCapture *c, Word now, FfProgress *out) {
    const FfState *s=&r->local;
    if (!c || !out || out->kind || s->phase!=FF_SELECTED) return 0;
    if (!now || now<r->clock || now<out->epoch || now>=r->deadline) {
        out->kind=FF_BANK_EXPIRED;
        return 0;
    }
    out->epoch=now;
    const Word *x=c->before;
    for (Word i=0;i<192;++i) if (x[i]!=c->after[i]) return 0;
    Word bank=x[9], action=c->expected_action;
    Word reset=action==FF_R2_RESET;
    if (!reset && action!=FF_R2_ACTIVATE) return 0;
    /* Both workers returned for the original, uncancelled first epoch.
     * Its collector dropped the active lease. The boot guard completed. */
    if (x[0]!=0x314c524eu || x[1]!=1 || x[2] || x[5] || x[6]!=4 || x[7]!=4 ||
        bank>1 || x[8]!=bank || x[10] || x[14] || x[15] || x[16] || x[18] ||
        x[24]!=1 || x[25]!=1 || x[28] || x[29] || x[30] || x[188]!=6) return 0;
    /* Original policy and requested slot, the two CC1 paths are alternatives.
     * Reject mixed statuses even if one path succeeded. */
    Word expected=reset ? 6 : 1;
    if (x[32]!=0x31434e41u || x[33]!=1 || x[36]!=3 || x[37] || x[38]!=reset ||
        x[39]>=6 || x[39]+249!=s->key.marker || x[40]!=action || x[41]!=x[39] ||
        x[55]!=expected || !(x[56]|x[57]) || (x[56] && x[56]!=expected) ||
        (x[57] && x[57]!=expected) || x[58]!=expected || x[59]!=expected) return 0;
    /* Four route-one returns, same main publication and same frame slot.
     * No readers or writers in flight while taking the paused snapshot. */
    if (x[90] || x[91]!=15 || x[92]!=1 || x[93] || x[94]!=1 || x[95]!=1 ||
        x[96]!=0x3150554eu || x[97] || x[98] || x[99] || x[102] || x[108] ||
        /* frame_copies measures active calls, frame_returns is cumulative. */
        x[109]!=1 || x[110] || x[111] || x[112] || x[114] || x[115] || x[144]!=1 ||
        x[145]!=1 || x[148]!=490 || x[151] || x[153]<4*FF_LUT ||
        x[155+bank]!=1 || x[162]!=1 || !c->owner_count || c->slot_epoch!=1 ||
        c->has_payload!=1-reset || c->bank_source!=c->video_source ||
        c->bank_source!=c->sealed_source || !!c->sealed_source==reset) return 0;
    for (Word i=0;i<FF_LUT;i++) {
        if (c->sealed[i]!=c->owned[i] || c->sealed[i]!=c->expected[i] ||
            (reset && c->expected[i])) return 0;
    }
    ff_fill_progress(out,s,action,bank);
    return FF_BANK_LOGGED;
}
#else
/* Dedicated diagnostic queue. The serialized owner must discard the
 * diagnostic actor on ambiguous ownership. It never changes FfAp. */
Word ff_read_progress(const FfAp *app, const FfMailbox *m, Word action, FfProgress *out) {
    const FfState *s=&app->local;
    if (!out || out->kind || s->phase!=FF_SENT || !m || !m->local ||
        !m->destination || m->destination==m->local || !m->clock ||
        !m->receive || !m->release || !m->sender || !m->length ||
        (action!=FF_R2_ACTIVATE && action!=FF_R2_RESET)) return 0;
    /* Even a synchronous notification from a mailbox function must wait. */
    out->kind=FF_BANK_UNCERTAIN;
    Word start=m->clock();
    if (!start || start<app->clock || start<out->epoch || start>=app->deadline ||
        s->phase!=FF_SENT) goto expired;
    void *p=0;
    Word error=m->receive(m->local,&p,0);
    if (error && p) return FF_BANK_UNCERTAIN;
    Word matched=0;
    FfProgress candidate;
    if (p && m->sender(p)==m->destination && m->length(p)==sizeof(FfProgress)) {
        const FfProgress *a=p;
        if (a->bank_tag==0x55555555u || a->bank_tag==0xaaaaaaaau) {
            ff_fill_progress(&candidate,s,action,a->bank_tag>>31);
            const unsigned char *x=(const unsigned char *)p;
            const unsigned char *y=(const unsigned char *)&candidate;
            matched=1;
            for (Word i=0;i<sizeof(candidate);++i) {
                if (x[i]!=y[i]) { matched=0; break; }
            }
        }
    }
    if (p && m->release(m->local,p)) return FF_BANK_UNCERTAIN;
    Word end=m->clock();
    if (end<start || end<app->clock || end>=app->deadline || s->phase!=FF_SENT) goto expired;
    if (!matched) {
        out->epoch=end;
        out->kind=0;
        return 0;
    }
    for (Word i=0;i<sizeof(candidate);++i)
        ((unsigned char *)out)[i]=((const unsigned char *)&candidate)[i];
    return FF_BANK_LOGGED;
expired:
    out->kind=FF_BANK_EXPIRED;
    return 0;
}
#endif

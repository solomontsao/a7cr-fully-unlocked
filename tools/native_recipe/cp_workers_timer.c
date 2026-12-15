/* Source-aware 4DC614 one-shot timer and its by-value re-entry jobs.
 * Keep original 7A7664 programming, expiry ABI and native queue transports.
 * Replaced or cancelled future arms are not completion receipts. An expired
 * descriptor can enter the original timer only for its own unsealed source.
 * Never wait for a future timer to prove an already returned job complete.
 */
typedef unsigned int u32;
#define LIFE ((volatile u32 *)0x111d00u)
#define STATE ((volatile struct timer_state *)0x111ed0u)
#define HELD (1u<<31)
struct timer_state {
    u32 lease,serial,armed,tick,inside,next,pending,running;
    u32 rejected,send_rejected,expired,returned;
    u32 targets[8];
};
_Static_assert(sizeof(struct timer_state)<=0x70,"timer state allocation");
static u32 enter(u32 *irq) { return ((u32 (*)(u32 *))(NL_TIMER_ENTER|1u))(irq); }
static void leave(u32 irq) { ((void (*)(u32))(NL_TIMER_LEAVE|1u))(irq); }
static u32 legacy(void) { return LIFE[27]==1 && !LIFE[1]; }
static void release_if_idle(void) {
    if (!STATE->inside && !STATE->pending && !STATE->running) LIFE[29]&=~HELD;
}
void nt_expire(u32 *record,u32 tick) {
    u32 irq;
    if (!enter(&irq)) return;
    u32 lease=record[3];
    if (!lease || lease!=LIFE[18] || lease!=STATE->lease || (LIFE[31]&4)
        || !STATE->armed || STATE->armed!=record[4] || STATE->tick!=tick
        || STATE->inside || record[2]!=0x4dc615u) {
        ++STATE->rejected; leave(irq); return;
    }
    STATE->armed=0; STATE->inside=1; ++STATE->expired;
    LIFE[29]|=HELD;
    leave(irq);
    ((void (*)(u32))0x4dc615u)(tick);
    if (!enter(&irq)) return;
    if (STATE->lease==lease) {
        STATE->inside=0; ++STATE->returned;
        release_if_idle();
    }
    leave(irq);
}
u32 nt_arm(u32 index,u32 tick,u32 mode,u32 *record) {
    u32 (*native)(u32,u32,u32,u32 *)=(void *)0x7a7665u;
    if (legacy()) return native(index,tick,mode,record);
    u32 irq;
    if (index!=1 || mode!=1 || !record || ((u32)record&3)
        || record[0]!=0x63728du || record[1] || record[2]!=0x4dc615u || !enter(&irq))
        return 1;
    u32 lease=LIFE[18];
    if (!lease || (LIFE[31]&4) || !(LIFE[30] || STATE->inside)) {
        ++STATE->rejected; leave(irq); return 1;
    }
    if (lease!=STATE->lease) {
        STATE->lease=lease; STATE->serial=0; STATE->next=0;
        STATE->pending=0; STATE->running=0;
    }
    if (STATE->serial==~0u) { ++STATE->rejected; leave(irq); return 1; }
    STATE->armed=++STATE->serial; STATE->tick=tick;
    record[0]=(u32)nt_expire; record[3]=lease; record[4]=STATE->armed;
    leave(irq);
    /* 7A78B2 copies all five words and the tick. Index 1 is valid. */
    return native(index,tick,mode,record);
}
static u32 target_id(u32 target) {
    static const u32 ids[]={0x4da0d9u,0x4db379u,0x4db7cdu,0xb28b19u};
    for (u32 i=0;i<4;++i) if (target==ids[i]) return i+1;
    return 0;
}
void nt_job(u32 *record,u32 arg,u32 lease) {
    u32 irq,index=record[3],target=record[2];
    if (!enter(&irq)) return;
    if (!lease || lease!=LIFE[18] || lease!=STATE->lease || index>=32 ||
        !(STATE->pending&(1u<<index)) || !target_id(target) ||
        ((STATE->targets[index>>2]>>((index&3)*8))&255)!=target_id(target)) {
        ++STATE->rejected; leave(irq); return;
    }
    u32 bit=1u<<index;
    STATE->pending&=~bit; STATE->running|=bit;
    leave(irq);
    if (target==0xb28b19u) ((void (*)(void))0xb28b19u)();
    else ((void (*)(u32))target)(arg);
    if (!enter(&irq)) return;
    if (STATE->lease==lease) { STATE->running&=~bit; release_if_idle(); }
    leave(irq);
}
u32 nt_send(u32 handle,u32 *record,u32 arg,u32 b) {
    u32 (*native)(u32,u32 *,u32,u32)=(void *)0x51013du;
    if (legacy()) return native(handle,record,arg,b);
    u32 irq;
    if (!record || ((u32)record&3) || record[1] || b || !enter(&irq)) return 0;
    u32 lease=LIFE[18],id=target_id(record[2]),index=STATE->next;
    /* Original bounded timer runs at most seven passes, at most three
     * child submissions each. Never recycle a slot within a lease. */
    if (!lease || lease!=STATE->lease || !STATE->inside || !id || index>=32 ||
        record[0]!=(id==4 ? 0x74cc93u : 0x870a91u) ||
        (handle!=0x1a69478u && !(handle==0x1a69518u && id==2))) {
        ++STATE->rejected; leave(irq); return 0;
    }
    u32 shift=(index&3)*8,bit=1u<<index;
    STATE->targets[index>>2]=(STATE->targets[index>>2]&~(255u<<shift))|(id<<shift);
    STATE->next=index+1; STATE->pending|=bit;
    record[0]=(u32)nt_job; record[3]=index;
    leave(irq);
    u32 accepted=native(handle,record,arg,lease);
    if (!accepted && enter(&irq)) {
        if (STATE->lease==lease) {
            STATE->pending&=~bit; ++STATE->send_rejected; release_if_idle();
        }
        leave(irq);
    }
    return accepted;
}

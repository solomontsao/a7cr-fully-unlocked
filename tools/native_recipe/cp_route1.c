/* Native route-one Gamma/Colour collectors, with one writer across both real
 * callbacks. Return receipts are software observations, never hardware ACKs.
 * An actual entry stack plus request/epoch owns each active original body.
 */
typedef unsigned int u32;
#define G ((volatile u32 *)0x111d80u)
#define L ((volatile u32 *)0x111d00u)
#define P ((volatile u32 *)0x111e80u)
#define B ((volatile u32 *)0x1a695ccu)
#define CALL0(a) (((u32 (*)(void))((a)|1u))())
#define CALL1(a,x) (((u32 (*)(u32))((a)|1u))(x))
#define CALL2(a,x,y) (((u32 (*)(u32,u32))((a)|1u))(x,y))
static u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
static void fail(void) { u32 old=0;
    __atomic_compare_exchange_n(G+5,&old,42,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
static u32 active(u32 entry_sp) {
    u32 epoch=load(G+1);
    return epoch && load(G+58)==epoch && entry_sp && entry_sp==load(G+61)
        && load(P+15)==1 && CALL0(0xa96c02u)==1
        && CALL1(NC_ALLOWED,0x173dd98u);
}
/* Only a complete stage set and the matching actual alternate request may
 * acquire the normal joint claim. A repeat/foreign alternate cannot consume
 * the selected Gamma bank, run its preprocessing or merge/relay it again. */
u32 n1_alternate_busy(u32 busy,u32 entry_sp,u32 request) {
    if (G[62]==1 && G[4]==1 && P[15]==1 && request==L[23]
        && !B[2] && !B[3] && !(CALL1(NC_CLAIM,0)&12)) {
        G[58]=G[1]; G[61]=entry_sp;
    }
    return active(entry_sp) ? busy : CALL1(NC_ALT_BUSY,busy);
}
void n1_return(u32 component,u32 value,u32 entry_sp) {
    if (!active(entry_sp)) return;
    if (G[59]!=component-1 || (component==1 && value!=0x203f2d8u+L[8]*0x920u)) {
        fail(); return;
    }
    G[59]|=component;
}
__attribute__((section(".route_stage")))
u32 n1_stage(u32 component,u32 owner,u32 destination,u32 entry_sp) {
    if (!active(entry_sp) && CALL1(NC_ALT_BUSY,0)) return 0;
    u32 function=component==2 ? 0x8c9a6bu : component==4 ? 0x8c9a6fu : 0x8c9a73u;
    u32 value=((u32 (*)(u32,u32))function)(owner,destination);
    n1_return(component,value,entry_sp);
    return value;
}
/* Only the actual full alternate return marks the waiting-main state. */
void n1_alternate_end(u32 entry_sp) {
    if (!entry_sp || entry_sp!=G[61] || G[58]!=G[1]) return;
    if (active(entry_sp) && G[59]==15) G[60]=G[1]; else fail();
    G[58]=G[61]=0;
}
/* The original main compares its request before any getter. Capture identity
 * before entering that body as well, so a concurrent main cannot consume the
 * current writer merely because its source request happens to be equal. */
__attribute__((section(".route_entry")))
u32 n1_main_enter(u32 request,u32 entry_sp) {
    if (G[62]!=1) return 1;
    u32 phase=G[4];
    if (phase==1) return 0;
    if (phase!=2) return 1;
    u32 old=0,epoch=G[1];
    /* Completed epoch can only be issued after all four real returns.
     * main_busy and finish independently recheck the exact receipt bits. */
    if (request!=L[23] || P[15]!=1 || G[60]!=epoch
        || !__atomic_compare_exchange_n(G+58,&old,epoch,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    G[61]=entry_sp;
    return 1;
}
void n1_main_end(u32 entry_sp) {
    if (entry_sp && entry_sp==G[61] && G[58]==G[1]) G[58]=G[61]=0;
}
__attribute__((section(".route_main")))
u32 n1_main_busy(u32 busy,u32 entry_sp) {
    if (G[62]!=1) return CALL1(NC_CLAIM,busy);
    if (G[60]==G[1] && G[59]==15 && active(entry_sp)
        && CALL2(NC_READY,G[1],busy)) return busy;
    if (G[4]==2) fail();
    return busy|12;
}
/* Waiting for a missing main is a real scheduled drain, including cancellation.
 * Reuse the lifecycle's state lock and its exact quiescence requirements; only
 * this waiting-main case tolerates its own writer. No active collector, frame
 * copy, source child or worker may be fabricated as returned. */
__attribute__((section(".route_pending_tail"),noinline))
u32 n1_pending_return(u32 irq,u32 result) {
    if (result) for (u32 i=0;i<13;++i) if (B[i]) { result=0; break; }
    CALL1(NL_LEAVE,irq);
    return result;
}
__attribute__((section(".route_pending")))
u32 n1_pending(u32 epoch) {
    u32 irq,result=0;
    if (!epoch || !CALL1(NL_ENTER,(u32)&irq)) return 0;
    if (L[2]==epoch && L[18] && L[22]==4 && L[24]==epoch && !(L[5]|L[30]|L[29])
        && L[6]==4 && L[7]==4 && (L[31]&4)
        && P[14]==L[18] && P[3]==epoch && !(P[15]|P[16]|P[2])
        && G[1]==epoch && G[4]==2 && G[60]==epoch && !(G[58]|G[61])) {
        result=1;
    }
    return n1_pending_return(irq,result);
}

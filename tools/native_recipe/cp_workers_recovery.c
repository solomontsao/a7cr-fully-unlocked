/* Requeue work through the original native task transports.  Busy words are
 * used only to avoid overlapping old native work, never as stage receipts.
 * The source lease stays owned throughout; this is not a rollback of shared
 * expanded LUT storage, nor proof of all device readers being excluded.
 */
typedef unsigned int u32;
#define LIFE ((volatile u32 *)0x111d00u)
#define BUSY ((volatile u32 *)0x1a695ccu)
#define CALL1(address,a) (((u32 (*)(u32))((address)|1u))(a))
#define CALL2(address,a,b) (((u32 (*)(u32,u32))((address)|1u))(a,b))
static u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
static u32 quiescent(u32 epoch) { return CALL1(NS_QUIESCENT,epoch); }
static void done(u32 epoch) {
    __atomic_compare_exchange_n(LIFE+28,&epoch,0,0,__ATOMIC_RELEASE,__ATOMIC_RELAXED);
}
static u32 ready(u32 epoch) { return CALL2(NC_READY,epoch,0); }

void nq_restart(u32 epoch) {
    if (load(LIFE+28)!=epoch || !quiescent(epoch) || ready(epoch)) goto finish;
    if (!CALL1(NC_DISCARD,epoch)) goto finish;
    u32 next=CALL1(NL_REARM,epoch);
    if (!next) goto finish;
    /* Discard preserves requested_slot; native-only recovery must retain
     * the original slot identity even though no custom record is applied. */
    if (!CALL2(NS_COMMIT_BEGIN,next,*(volatile u32 *)0x111d9cu)) {
        CALL1(NL_DISPATCH_END,next); goto finish;
    }
    u32 descriptor[5]={0x63728du,0,0x4de3adu,0,0};
    for (u32 i=0;i<2;++i) {
        BUSY[i+2]=1;
        ((u32 (*)(u32,u32,u32))(i ? 0x74c42fu : 0x8c9a5fu))
            (0x1a6960cu,(u32)descriptor,i+2);
    }
    CALL1(NL_DISPATCH_END,next);
finish: done(epoch);
}
void nq_collect(u32 epoch) {
    if (load(LIFE+28)==epoch && quiescent(epoch) && ready(epoch))
        CALL1(0x4dce08u,load(LIFE+23));
    done(epoch);
}
u32 nq_pump(void) {
    u32 epoch=load(LIFE+2),old=0;
    if (!quiescent(epoch) || !__atomic_compare_exchange_n(LIFE+28,&old,epoch,0,
                                        __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    u32 collect=ready(epoch);
    /* A failed native-only attempt queues only discard/retirement on the
     * parent queue. nl_source_rearm keeps recovery_pending for a fresh
     * source, never repeatedly regenerating from an unavailable input. */
    u32 descriptor[5]={0x870a91u,0,(u32)(collect ? nq_collect : nq_restart),0,0};
    u32 accepted=((u32 (*)(u32,u32,u32,u32))0x51013du)
        (collect ? 0x1a694f8u : 0x1a69478u,(u32)descriptor,epoch,0);
    if (!accepted) done(epoch);
    return accepted;
}

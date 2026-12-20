/* Source-admission adapters for the original comparator IRQ and parent.
 * This uses only the reserved lifecycle words and publication's own ABI.
 * No task, worker, allocator, event wait or completion is replaced here.
 * Failed admitted generations remain held until a separately proven drain;
 * the adapter never equates busy=0 with successful stage generation.
 */
typedef unsigned int u32;
#define LIFE ((volatile u32 *)0x111d00u)
#define SNAPSHOT 0x1733c88u
#define OWNER 0x173dd98u
#define COMMIT ((volatile u32 *)0x111d80u)
#define CALL1(address,a) (((u32 (*)(u32))((address)|1u))(a))
#define CALL0(address) (((u32 (*)(void))((address)|1u))())
static __attribute__((noinline)) u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
/* A dispatch drain check, not a recipe or hardware-success predicate. The
 * complete original parent and actual queued callbacks must have returned.
 * Source remains owned, including while real recovery work is requeued. */
u32 ns_recovery_quiescent(u32 epoch) {
    return CALL1(NL_QUIESCENT,epoch);
}
static u32 managed_pack(void) {
    /* The complete pack is RO for this CP boot. Cache only the full-window
     * zero/nonzero distinction; strict admission still validates revision,
     * schema, hashes and payload. This is not a valid-package cache. */
    if (load(LIFE+1)) return 1;
    u32 mode=load(LIFE+27);
    if (!mode) {
        u32 combined=0;
        const u32 *pack=(const u32 *)0x112000u;
        for (u32 i=0;i<0x11280u/4;++i) combined|=pack[i];
        mode=combined ? 2u : 1u;
        u32 expected=0;
        __atomic_compare_exchange_n(LIFE+27,&expected,mode,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
    }
    return mode!=1;
}

__attribute__((naked)) static void original_irq(u32 tick) {
    __asm__ volatile("push {r4-r7, lr}\nadd r7, sp, #12\n"
                     "movw r12, #0x6cb9\nmovt r12, #0x4d\nbx r12\n");
}

/* Called after np_collector_end, following a complete original callback.
 * np_source_end must observe zero active collectors and no writer/intent.
 * The earlier nc_finish boundary only records the committed source epoch.
 */
static u32 try_return(u32 completed) {
    u32 lease=CALL1(NL_DRAINED,completed);
    if (!lease) return 0;
    u32 phase=load(LIFE+22), epoch=load(LIFE+24);
    if (phase==5) {
        if (!CALL1(NP_SOURCE_END,lease)) return 0;
        return CALL1(NL_REJECTED_END,lease);
    }
    if (phase!=4 || !epoch || !load(LIFE+25)) return 0;
    if (!CALL1(NP_SOURCE_END,lease)) return 0;
    return CALL1(NL_COLLECTOR_END,epoch);
}
u32 ns_collector_return(void) { return try_return(1); }
#ifdef NF_READY
u32 ns_post_return(void) { return try_return(0); }
#endif

void ns_irq(u32 tick) {
    /* v6/v7 clear the complete pack. Preserve their never-admitted native
     * scheduling; no new lifetime ticket or fake legacy completion is made.
     * Any nonzero package, including an invalid one, enters the managed gate
     * and is classified by the strict policy after the new snapshot exists.
     */
    if (LIFE[0]!=0x314c524eu) return; /* immutable initialized boot magic */
    if (!managed_pack()) { original_irq(tick); return; }
#ifdef NS_COLD_ADMISSION
    /* Neither drain nor recovery can succeed without an existing source.
     * Do not enter their retirement locks during an idle cold tick. The
     * subsequent source try still serializes admission with the startup
     * task. If a lease races in, the new try refuses it under the lock. */
    if (load(LIFE+18)) {
        try_return(0);
        CALL0(NQ_PUMP);
    }
#else
    try_return(0);
    CALL0(NQ_PUMP);
#endif
    u32 lease=CALL1(NL_SOURCE_TRY,tick);
    if (!lease) return;
    if (!CALL1(NP_SOURCE_TRY,lease)) {
        CALL1(NL_REJECTED_END,lease); return;
    }
    __atomic_store_n(LIFE+30,1,__ATOMIC_RELEASE);
    original_irq(tick);
    __atomic_store_n(LIFE+30,0,__ATOMIC_RELEASE);
    if (load(LIFE+22)==1) {
        /* Native early exit before the first parent was submitted. */
        if (CALL1(NP_SOURCE_END,lease)) CALL1(NL_REJECTED_END,lease);
    } else try_return(0);
}

__attribute__((noinline)) u32 ns_commit_begin(u32 epoch,u32 slot) {
    ((u32 (*)(u32,u32,u32,u32))(NC_BEGIN|1u))(OWNER,epoch,slot,SNAPSHOT);
    /* INVALID policy is a legitimate mode 0, distinct from failed begin.
     * Check actual begin ownership/phase rather than interpreting r0 as bool.
     */
    /* BUILDING is the release-published commit header. Its acquire orders
     * the epoch read; the immutable boot magic above needs no extra fence. */
    if (load(COMMIT+4)!=1 || COMMIT[1]!=epoch) {
        /* No matching BUILDING owner exists, so no stage/collector can
         * accept this epoch. Recovery's caller also ends its empty dispatch. */
        return 0;
    }
    return epoch;
}
u32 ns_begin(void) {
    u32 lease=load(LIFE+18);
    if (!lease || load(LIFE+22)!=3 || load(LIFE+2)
        || CALL0(NP_SOURCE_ACTIVE)!=lease) return 0;
    u32 marker=*(const u32 *)(SNAPSHOT+0x964u), slot=marker-249u;
    u32 native=slot>=6;
#ifdef NF_READY
    /* Cold allocations can arrive after the first parent. Keep its source
     * lease and native work; recheck both allocations on each fresh input.
     * Never downgrade an admitted serial to the unmanaged legacy route. */
    if (!CALL0(NF_READY)) {
        if (!load(LIFE+1)) {
            /* bit 1 grants the never-admitted native route while this
             * source still owns the snapshot. bit 0 is reserved for the
             * subsequent real collector epilogue. Both clear at release. */
            __atomic_store_n(LIFE+31,2,__ATOMIC_RELEASE);
            return 0;
        }
        native=1;
    }
#endif
    u32 epoch=((u32 (*)(u32,u32))(NL_ADMIT_MODE|1u))(load(LIFE+23),native);
    return epoch ? ns_commit_begin(epoch,slot<6 ? slot : 0) : 0;
}

__attribute__((naked)) void ns_begin_hook(void) {
    __asm__ volatile("push {r0-r3, r12, lr}\nmrs r0, apsr\npush {r0, r1}\n"
        "bl ns_begin\npop {r0, r1}\nmsr APSR_nzcvq, r0\npop {r0-r3, r12, lr}\n"
        "movw r4, #0x19ac\nldr.w pc, 1f\n.align 2\n1: .word 0x4d9ca3\n");
}

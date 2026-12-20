/* Bounded admission and by-value queue epochs for the pinned A7CR task path.
 * No allocation, wait, hardware I/O, component-success claim or publication.
 * A returned worker is not a successfully generated recipe. The collector
 * owns its separate stage checks/decision and must explicitly retire a ticket.
 */
typedef unsigned int u32;
typedef unsigned char u8;

#ifndef NL_STATE
#define NL_STATE 0x111d00u
#endif
#define MAGIC 0x314c524eu
#define CLAIM 0xffffffffu
#define OWNER 0x173dd98u
#define VECTOR 0x1a6960cu
#define BUSY ((volatile u32 *)0x1a695ccu)
#define S ((volatile struct lifecycle *)NL_STATE)
enum { EMPTY, SUBMITTING, QUEUED, RUNNING, RETURNED, REJECTED };
struct lifecycle {
    u32 magic, serial, epoch, owner, request, dispatch_open;
    u32 worker[2], bank[2], failed, denied;
    u32 deferred_request, rejected_callbacks, recovery_pending, native_only;
    u32 lock;
    /* Optional source admission: every queued parent owns a by-value serial.
     * A pending IRQ tick is not a dispatched request or a completed stage. */
    u32 source_serial, source_lease, source_tick, source_pending_tick;
    u32 source_pending, source_phase, source_request, source_epoch;
    u32 source_committed, source_denied, source_pack_mode, recovery_queued_epoch;
    u32 source_aux, source_irq_open, source_collected;
};
_Static_assert(sizeof(struct lifecycle) == 128, "lifecycle external state ABI");

/* Share lock/barrier bodies across the additional source adapters. The
 * standalone queue experiment keeps its original code layout. */
#ifdef NL_SOURCE_GUARD
#define NL_SHARED __attribute__((noinline))
#else
#define NL_SHARED
#endif
static NL_SHARED u32 load(volatile u32 *p) { return __atomic_load_n(p, __ATOMIC_ACQUIRE); }
/* A short state-only critical section. Never call native code or wait while
 * holding it. Mask local IRQ to avoid same-core task preemption; other cores
 * contend only over these bounded field updates, not over asynchronous jobs.
 * FIQ handlers are not allowed to call this task-context ABI. */
#ifdef NL_BOUNDED_START
static NL_SHARED u32 enter_limit(u32 *saved, u32 budget) {
#else
static NL_SHARED u32 enter(u32 *saved) {
#endif
    if (load(&S->magic) != MAGIC) return 0;
    __asm__ volatile("mrs %0, cpsr\ncpsid i" : "=r"(*saved) :: "memory");
    for (;;) {
        u32 old=0;
#ifdef NL_BOUNDED_START
        if (__atomic_compare_exchange_n(&S->lock,&old,1,1,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
        if (old > 1 || (budget && !--budget)) {
#else
        if (__atomic_compare_exchange_n(&S->lock,&old,1,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
        if (old != 1) {
#endif
            __asm__ volatile("msr cpsr_c, %0" :: "r"(*saved) : "memory");
            return 0;
        }
    }
}
#ifdef NL_BOUNDED_START
static NL_SHARED u32 enter(u32 *saved) { return enter_limit(saved,0); }
#endif
static NL_SHARED void leave(u32 saved) {
    __atomic_store_n(&S->lock,0,__ATOMIC_RELEASE);
    __asm__ volatile("msr cpsr_c, %0" :: "r"(saved) : "memory");
}
static void fail(void) { S->failed=1; }
static NL_SHARED u32 live(u32 epoch) {
    return epoch && epoch != CLAIM && load(&S->magic) == MAGIC && load(&S->epoch) == epoch;
}

#ifdef NL_SOURCE_GUARD
/* One immutable-pack boot. The five native SYS_EVENT_START stages are
 * serialized by the same lock as the first source and recipe admission.
 * The original first comparator registration is the boundary *after* all
 * four child calls return. The word is initially zero, immediately after
 * the workspace mutex. No reset in a live session, even on cancellation.
 * This is an entry-order latch, NOT an allocation or readiness receipt. */
#define START (*(volatile u32 *)0x111ff0u)
enum { START_ARM = 6 };
static u32 starting(void) {
    u32 stage = START;
    return stage && stage != START_ARM;
}
u32 nl_start_claim(u32 step, u32 caller) {
    /* Do not take a spin lock across a 70,272-byte scan. The legacy route
     * requires an entirely empty immutable pack, including the last word.
     * Never let a zero pack re-open startup after a managed admission. */
    if (!load(&S->serial) && !load(&S->source_serial) && !load(&START)) {
        const u32 *pack = (const u32 *)0x112000u;
        u32 i=0;
        while (i<0x11280u/4 && !pack[i]) ++i;
        if (i==0x11280u/4) return 1;
    }
    /* Both variants of the original task have the same cold order.
     * Validate the actual link register, not only the ordinal. */
#ifdef NL_BOUNDED_START
    /* Keep the full-width comparison. Subtract the common high part in
     * 32 bits, so a different caller with the same low word is rejected. */
    caller -= 0x4b0000u;
    static const unsigned short sites[][2] = {
        {0x72abu,0x72abu}, {0x7303u,0x7323u}, {0x73a9u,0x7409u},
        {0x743bu,0x7469u}, {0x74a7u,0x74a7u}
    };
#else
    static const u32 sites[][2] = {
        {0x4b72abu,0x4b72abu}, {0x4b7303u,0x4b7323u},
        {0x4b73a9u,0x4b7409u}, {0x4b743bu,0x4b7469u},
        {0x4b74a7u,0x4b74a7u}
    };
#endif
    if (!step || step > START_ARM || (step>1 && caller!=sites[step-2][0]
            && caller!=sites[step-2][1])) return 0;
    u32 irq;
#ifdef NL_BOUNDED_START
    /* A START contender owns no worker or ticket. Never wait without a
     * limit on this path. Keep the latch intact for a later activation. */
    if (!enter_limit(&irq,32)) return 0;
#else
    if (!enter(&irq)) return 0;
#endif
    u32 ok = !S->serial && !S->source_serial && START == step-1;
    if (ok) START=step;
    leave(irq);
    return ok;
}
#endif

/* Only the initialized external 128-byte state can admit. Serial saturation
 * fails closed until a separate cold boot; epochs are never reused. */
#ifdef NL_SOURCE_GUARD
u32 nl_admit_mode(u32 request,u32 force_native) {
#else
u32 nl_admit(u32 request) {
#endif
    u32 irq;
    if (!enter(&irq)) return 0;
#ifdef NL_SOURCE_GUARD
    if (starting()) { leave(irq); return 0; }
#endif
    if (S->epoch) {
        S->deferred_request=request; ++S->denied;
        leave(irq); return 0;
    }
    u32 pointer = *(volatile u32 *)(OWNER + 4);
    if (!pointer || *(volatile u32 *)pointer != request || BUSY[2] || BUSY[3]
        || S->serial >= CLAIM-1) {
        leave(irq); return 0;
    }
    u32 epoch = ++S->serial;
    S->owner = OWNER; S->request = request; S->dispatch_open = 1;
    S->worker[0] = S->worker[1] = EMPTY;
    S->bank[0] = S->bank[1] = CLAIM;
    S->failed = 0;
    S->native_only = S->recovery_pending;
#ifdef NL_SOURCE_GUARD
    S->native_only |= !!force_native;
#endif
    S->epoch=epoch;
#ifdef NL_SOURCE_GUARD
    if (S->source_lease) S->source_epoch=epoch;
#endif
    leave(irq);
    return epoch;
}
#ifdef NL_SOURCE_GUARD
u32 nl_admit(u32 request) { return nl_admit_mode(request,0); }
#endif

void nl_dispatch_end(u32 epoch) {
    u32 irq;
    if (!enter(&irq)) return;
    if (live(epoch)) {
        for (u32 i=0; i<2; ++i) if (S->worker[i]==EMPTY) { S->worker[i]=REJECTED; fail(); }
        S->dispatch_open=0;
    }
    leave(irq);
}

static u32 pair(u32 epoch) {
    if (!live(epoch) || load(&S->dispatch_open) || load(&S->failed)
        || load(&S->worker[0]) != RETURNED || load(&S->worker[1]) != RETURNED) return 0;
    /* The native owner may update its request before the next parent hook
     * runs. Revoke publication on that change without abandoning old jobs or
     * manufacturing their native completion. Restoration cannot revive it. */
    u32 pointer=*(volatile u32 *)(OWNER+4);
    if (!pointer || *(volatile u32 *)pointer!=S->request) { fail(); return 0; }
    return 1;
}
u32 nl_pair_returned(u32 epoch) {
    u32 irq;
    if (!enter(&irq)) return 0;
    u32 result=pair(epoch); leave(irq); return result;
}

/* Cancellation revokes custom eligibility but NEVER pretends an accepted
 * queued/running task has ended or frees its referenced storage. */
u32 nl_cancel(u32 epoch) {
    u32 irq;
    if (!enter(&irq)) return 0;
    u32 result=live(epoch);
    if (result) fail();
    leave(irq); return result;
}

static u32 retire(u32 epoch, u32 committed) {
    u32 irq, result=0;
    if (!enter(&irq)) return 0;
    if (!live(epoch) || S->dispatch_open || (committed && !pair(epoch))) goto done;
    for (u32 i=0; i<2; ++i) {
        u32 state = load(&S->worker[i]);
        if (state != RETURNED && state != REJECTED) goto done;
    }
    /* Only the collector may request committed=1, after its independent
     * stage/context and full native publication checks have passed. */
    S->recovery_pending=committed ? 0 : 1;
    S->epoch=0; result=1;
#ifdef NL_SOURCE_GUARD
    /* The complete collector is the successful source-lease retirement
     * boundary. A failed generation remains held: terminal recipe workers
     * alone do not prove the other native source users have quiesced. */
    if (committed && S->source_epoch==epoch) {
        S->source_committed=1;
    }
#endif
done: leave(irq); return result;
}
u32 nl_retire(u32 epoch) { return retire(epoch,0); }
u32 nl_commit_retire(u32 epoch) { return retire(epoch,1); }
u32 nl_current_epoch(void) {
    u32 irq;
    if (!enter(&irq)) return 0;
    u32 e=S->epoch, result=live(e) ? e : 0;
    leave(irq); return result;
}

/* Called by the collector only AFTER its complete stage/context decision and
 * BEFORE native getters. Failure never selects a candidate for later reuse. */
u32 nl_publish_banks(u32 epoch) {
    u32 irq, result=0;
    if (!enter(&irq)) return 0;
    if (pair(epoch) && S->bank[0]<=1 && S->bank[1]<=1) {
        *(volatile u8 *)0x1ad32cdu = (u8)S->bank[0];
        *(volatile u8 *)0x1acc337u = (u8)S->bank[1]; result=1;
    }
    leave(irq); return result;
}

/* Preserve flags used by the original Gamma IT block, every live argument,
 * completion descriptor and exact native tail.  These hooks defer only the
 * outer worker-bank byte; internal Gamma prepared state needs its own gate. */
__attribute__((naked)) void nl_gamma_bank(void) {
    __asm__ volatile(
        "push {r1-r3, lr}\nmrs r3, apsr\n"
        "movw r1, #0x1d00\nmovt r1, #0x11\nldr r2, [r1, #8]\ncbz r2, 1f\n"
        "ldr r2, [r1, #24]\ncmp r2, #3\nbeq 2f\n"
        "1: strb r0, [r4]\n2: msr APSR_nzcvq, r3\npop {r1-r3, lr}\n"
        "add.w r0, r5, r3, asr #1\nmovw r12, #0x6fe9\nmovt r12, #0x8c\nbx r12\n");
}
__attribute__((naked)) void nl_colour_bank(void) {
    __asm__ volatile(
        "push {r1-r3, lr}\nmrs r3, apsr\n"
        "movw r1, #0x1d00\nmovt r1, #0x11\nldr r2, [r1, #8]\ncbz r2, 1f\n"
        "ldr r2, [r1, #28]\ncmp r2, #3\nbeq 2f\n"
        "1: strb r0, [r5]\n2: msr APSR_nzcvq, r3\npop {r1-r3, lr}\n"
        "add.w r0, r4, r3, asr #1\nmovw r12, #0xc4f7\nmovt r12, #0x74\nbx r12\n");
}

/* Relocate only the original four prologue bytes overwritten by B.W. */
__attribute__((naked)) static u32 original_dispatch(u32 request) {
    __asm__ volatile("push {r4-r7, lr}\nadd r7, sp, #12\n"
                     "movw r12, #0x76a5\nmovt r12, #0x4d\nbx r12\n");
}
__attribute__((naked)) static u32 original_gamma_enqueue(u32 a, u32 b, u32 c) {
    __asm__ volatile("push {r4-r7, lr}\nadd r7, sp, #12\n"
                     "movw r12, #0x6f1f\nmovt r12, #0x8c\nbx r12\n");
}
__attribute__((naked)) static u32 original_colour_enqueue(u32 a, u32 b, u32 c) {
    __asm__ volatile("push {r4-r7, lr}\nadd r7, sp, #12\n"
                     "movw r12, #0xc433\nmovt r12, #0x74\nbx r12\n");
}

/* The native request identity is owner[4][0], compared by 4D76D4 itself.
 * A timer, a repeated identical request, WB or exposure data is not a new
 * identity.  An invalid/stale invocation must retain the native reject path.
 * Always execute the complete native parent, including its health counter,
 * events and other children. This hook does not establish collector exclusion.
 */
u32 nl_dispatch(u32 request) {
#ifdef NL_SOURCE_GUARD
    /* Admission belongs to the snapshot/vector-complete hook, not the old
     * snapshot observed at parent entry. The source callback owns its serial. */
    u32 result=original_dispatch(request), epoch=load(&S->epoch);
    if (epoch) nl_dispatch_end(epoch);
    return result;
#else
    u32 irq, epoch=0, valid=0, active=0;
    if (enter(&irq)) {
        u32 pointer=*(volatile u32 *)(OWNER+4);
        valid=pointer && *(volatile u32 *)pointer==request;
        active=S->epoch;
        if (active && valid && request!=S->request) {
            S->deferred_request=request; ++S->denied; fail();
        }
        leave(irq);
    }
    if (valid && !active) epoch=nl_admit(request);
    u32 result = original_dispatch(request);
    if (epoch) nl_dispatch_end(epoch);
    return result;
#endif
}

static u32 enqueue(u32 source, u32 descriptor, u32 index, u32 component) {
    u32 irq;
    if (!enter(&irq)) return 0;
    u32 epoch = S->epoch;
    if (epoch) {
        if (!live(epoch) || source != VECTOR || index != component+2
            || !descriptor || descriptor&3
            || *(u32 *)(descriptor+8) != 0x4de3adu) {
            fail(); leave(irq); return 0;
        }
        if (S->worker[component]!=EMPTY || !S->dispatch_open) {
            /* A duplicate must not overwrite a live static descriptor, revoke
             * an otherwise valid repeated request, or clear its busy flag.
             * Once old work is terminal, clear the new rejected submission's
             * busy flag with the actual native completion. This is still not
             * evidence of any new worker execution or stage completion. */
            u32 terminal=S->worker[component]==RETURNED || S->worker[component]==REJECTED;
            leave(irq);
            if (terminal) ((void (*)(u32))0x4de3adu)(component+2);
            return 0;
        }
        S->worker[component]=SUBMITTING;
    }
    leave(irq);
    return component ? original_colour_enqueue(source,descriptor,index)
                     : original_gamma_enqueue(source,descriptor,index);
}
u32 nl_gamma_enqueue(u32 a,u32 b,u32 c) { return enqueue(a,b,c,0); }
u32 nl_colour_enqueue(u32 a,u32 b,u32 c) { return enqueue(a,b,c,1); }

static void job(u32 epoch, u32 component) {
    u32 irq;
    if (!enter(&irq)) return;
    if (!live(epoch)) {
        ++S->rejected_callbacks; leave(irq); return;
    }
    /* A fast queue may run before its sender returns from native enqueue. */
    if (S->worker[component]!=QUEUED && S->worker[component]!=SUBMITTING) {
        ++S->rejected_callbacks; leave(irq); return;
    }
    u32 selector = component ? 0x1acc337u : 0x1ad32cdu;
    S->bank[component] = *(volatile u8 *)selector ^ 1u;
    if (S->bank[component]>1) {
        S->worker[component]=REJECTED; fail(); leave(irq);
        ((void (*)(u32))0x4de3adu)(component+2); return;
    }
    S->worker[component]=RUNNING;
    leave(irq);
    /* These are the unmodified real callback bodies, including their actual
     * 351780/23CF10 worker call and native completion. Bank flips are deferred. */
    ((void (*)(void))(component ? 0x74c4b3u : 0x8c6f9fu))();
    if (enter(&irq)) {
        if (live(epoch) && S->worker[component]==RUNNING) S->worker[component]=RETURNED;
        leave(irq);
    }
}
void nl_gamma_job(u32 epoch) { job(epoch,0); }
void nl_colour_job(u32 epoch) { job(epoch,1); }

static u32 queue(u32 handle, u32 descriptor, u32 a, u32 b, u32 component) {
    u32 irq;
    if (!enter(&irq)) return 0;
    u32 epoch = S->epoch;
    u32 (*native)(u32,u32,u32,u32) = (void *)0x51013du;
    if (!epoch) { leave(irq); return native(handle,descriptor,a,b); }
    if (!live(epoch) || S->worker[component] != SUBMITTING) { fail(); leave(irq); return 0; }
    leave(irq);
    /* Native 51013C copies all 20 descriptor bytes and a/b by value.
     * Native 510240 feeds a to r1; native 870A90 forwards it to callback r0. */
    u32 local[5];
    for (u32 i=0;i<5;++i) local[i]=((u32 *)descriptor)[i];
    local[0]=0x870a91u; local[1]=0;
    local[2]=(u32)(component ? nl_colour_job : nl_gamma_job);
    u32 accepted = native(handle,(u32)local,epoch,b);
    if (enter(&irq)) {
        if (live(epoch)) {
            if (!accepted) fail();
            if (S->worker[component]==SUBMITTING) S->worker[component]=accepted ? QUEUED : REJECTED;
        }
        leave(irq);
    }
    return accepted;
}
u32 nl_gamma_queue(u32 a,u32 b,u32 c,u32 d) { return queue(a,b,c,d,0); }
u32 nl_colour_queue(u32 a,u32 b,u32 c,u32 d) { return queue(a,b,c,d,1); }

#ifdef NL_SOURCE_GUARD
/* The original 4B74A2 registers 4D6CB4 as comparator-IRQ callback 0 through
 * 7A75D6. 7A7596 ignores its return value and retains the descriptor. Thus a
 * rejected admission can defer to the next actual comparator IRQ without
 * blocking the IRQ or pretending that any queued task completed.
 *
 * This optional fragment still requires the cold-collector handshake and
 * failed-generation drain coordinator before an installer may enable it.
 * It intentionally has NO API which frees a failed source lease merely
 * because the two recipe workers returned or their busy words became zero.
 */
static u32 source_enter(u32 *saved) {
    if (load(&S->magic)!=MAGIC) return 0;
    __asm__ volatile("mrs %0, cpsr" : "=r"(*saved) :: "memory");
    if ((*saved&31)==0x10 || (*saved&31)==0x11) return 0;
    __asm__ volatile("cpsid i" ::: "memory");
    u32 old=0;
    if (__atomic_compare_exchange_n(&S->lock,&old,1,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
    __asm__ volatile("msr cpsr_c, %0" :: "r"(*saved) : "memory");
    return 0;
}
/* Timer adapter shares exactly this state lock. It does not call native
 * code or touch the timer/queue transport while holding it. */
u32 nl_timer_enter(u32 *saved) { return enter(saved); }
void nl_timer_leave(u32 saved) { leave(saved); }
u32 nl_source_try(u32 tick) {
    u32 irq, result=0;
    if (!source_enter(&irq)) return 0;
    S->source_pending_tick=tick; S->source_pending=1;
    if (starting() || S->source_lease || S->epoch || S->source_aux || S->source_irq_open
        || S->recovery_queued_epoch || BUSY[2] || BUSY[3]
        || S->source_serial==0xffffffffu) { ++S->source_denied; goto done; }
    result=++S->source_serial;
    S->source_lease=result; S->source_tick=tick; S->source_phase=1;
    S->source_request=0; S->source_epoch=0; S->source_committed=0;
    S->source_pending=0; S->source_collected=0;
done: leave(irq); return result;
}
__attribute__((naked)) static void original_irq(u32 tick) {
    __asm__ volatile("push {r4-r7, lr}\nadd r7, sp, #12\n"
                     "movw r12, #0x6cb9\nmovt r12, #0x4d\nbx r12\n");
}
u32 nl_source_rejected_end(u32 lease) {
    u32 irq, result=0;
    if (!enter(&irq)) return 0;
    if (lease && S->source_lease==lease && !S->epoch && !S->source_aux
        && !S->source_irq_open && !S->recovery_queued_epoch
        && (S->source_phase==1 || S->source_phase==5)) {
        /* Initial-parent queue rejection branches directly to the original
         * IRQ epilogue, before A0D8/companion/timer submission. Phase 1 is
         * the adapter's failed cold-collector handshake, before native IRQ
         * entry; its caller must not use this as an arbitrary cancellation. */
        S->source_collected=0;
        S->source_lease=0; S->source_pending=1; result=1;
    }
    leave(irq); return result;
}
void nl_source_irq(u32 tick) {
    u32 lease=nl_source_try(tick);
    if (!lease) return;
    original_irq(tick);
    nl_source_rejected_end(lease);
}
void nl_source_parent(u32 lease) {
    u32 irq, request;
    if (!enter(&irq)) return;
    if (!lease || lease!=S->source_lease || S->source_phase!=2) {
        ++S->rejected_callbacks; leave(irq); return;
    }
    request=S->source_request; S->source_phase=3;
    leave(irq);
    /* The full original parent's health counter and native work execute.
     * Its recipe admission is separate from this source serial. */
    nl_dispatch(request);
    if (!enter(&irq)) return;
    if (S->source_lease==lease && S->source_phase==3) {
        S->source_phase=4;
    }
    leave(irq);
}
/* This belongs AFTER the full original 4DCE08 callback returns, not at the
 * earlier two-apply/nc_finish boundary. The native epilogue remains intact. */
u32 nl_source_collector_end(u32 epoch) {
    u32 irq, result=0;
    if (!enter(&irq)) return 0;
    if (epoch && S->source_epoch==epoch && S->source_committed
        && !S->source_aux && !S->source_irq_open
        && S->source_phase==4 && !S->epoch) {
        S->source_lease=0; result=1;
    }
    leave(irq); return result;
}
u32 nl_source_queue(u32 handle,u32 descriptor,u32 request,u32 b) {
    u32 irq, lease;
    if (!enter(&irq)) return 0;
    lease=S->source_lease;
    if (!lease || S->source_phase!=1 || handle!=0x1a69478u
        || !descriptor || descriptor&3 || *(u32 *)(descriptor+8)!=0x4d76a1u) {
        leave(irq); return 0;
    }
    S->source_phase=2; S->source_request=request;
    leave(irq);
    u32 local[5];
    for (u32 i=0;i<5;++i) local[i]=((u32 *)descriptor)[i];
    local[0]=0x870a91u; local[1]=0; local[2]=(u32)nl_source_parent;
    u32 accepted=((u32 (*)(u32,u32,u32,u32))0x51013du)(handle,(u32)local,lease,b);
    if (!accepted && enter(&irq)) {
        if (S->source_lease==lease && S->source_phase==2) {
            S->source_phase=5; S->recovery_pending=1;
        }
        leave(irq);
    }
    return accepted;
}
__attribute__((naked)) void nl_source_queue_hook(void) {
    /* The same callsite is reached by never-admitted zero-pack IRQs. Tail
     * into the actual queue implementation, preserving both its result and
     * its original continue-on-rejection path through the companion send. */
    __asm__ volatile("push {r4, lr}\nldr r4, =0x111d00\nldr r12,[r4,#4]\n"
        "ldr r4,[r4,#108]\nsubs r4,#1\norrs r4,r12\nbeq 2f\n"
        "bl nl_source_queue\ncmp r0, #0\npop {r4, lr}\nbne 1f\n"
        "ldr.w pc, 3f\n1: bx lr\n2: pop {r4, lr}\nldr.w pc, 4f\n"
        ".align 2\n3: .word 0x4d737b\n4: .word 0x51013d\n");
}

/* Companion callbacks are enqueued by the same IRQ, on 9478, 94B8 and
 * sometimes 9518. The native descriptor's first word names its invocation
 * thunk, its third word holds the unchanged callback. The native transport
 * copies both arguments; use the previously zero second argument as a
 * by-value source lease and keep the first argument unchanged. */
static u32 aux_bit(u32 callback) {
    static const u32 callbacks[]={0x4da0d9u,0x4db379u,0x4db7cdu,0x4dbfa5u,0x4dc2d1u};
    for (u32 i=0;i<5;++i) if (callbacks[i]==callback) return 1u<<i;
    return 0;
}
static void aux_done(u32 lease,u32 bit) {
    u32 irq;
    if (!enter(&irq)) return;
    if (lease==S->source_lease) S->source_aux &= ~bit;
    leave(irq);
}
void nl_aux_return(u32 *descriptor,u32 request,u32 lease) {
    u32 irq,callback=descriptor[2],bit=aux_bit(callback);
    if (!enter(&irq)) return;
    if (!lease || S->source_lease!=lease || !(S->source_aux&bit)) {
        ++S->rejected_callbacks; leave(irq); return;
    }
    S->source_aux ^= bit | (bit<<8);
    leave(irq);
    ((void (*)(u32))callback)(request);
    aux_done(lease,bit<<8);
}
u32 nl_aux_queue(u32 handle,u32 *descriptor,u32 request,u32 b) {
    u32 irq,lease,bit;
    u32 (*native)(u32,u32 *,u32,u32)=(void *)0x51013du;
    if (S->source_pack_mode==1 && !S->serial)
        return native(handle,descriptor,request,b);
    if (!descriptor || (u32)descriptor&3 || descriptor[0]!=0x870a91u ||
        descriptor[1] || b || !(bit=aux_bit(descriptor[2])) || !enter(&irq)) return 0;
    lease=S->source_lease;
    if (!lease || (S->source_collected&4) || S->source_aux&(bit | (bit<<8))) {
        leave(irq); return 0;
    }
    S->source_aux |= bit;
    leave(irq);
    /* These five callers always build a fresh descriptor on their stack. */
    descriptor[0]=(u32)nl_aux_return;
    u32 accepted=native(handle,descriptor,request,lease);
    if (!accepted) aux_done(lease,bit);
    return accepted;
}
/* Caller is the queued recovery action after a matching, pre-publication
 * discard. Retry at most once on this immutable input. An ineligible
 * native retry must wait for a fresh input, with recovery_pending retained.
 * No generation, selector or task receipt is synthesized here. */
u32 nl_source_rearm(u32 epoch) {
    if (!nl_retire(epoch)) return 0;
    u32 next=S->native_only ? 0 : nl_admit_mode(S->source_request,1);
    if (!next) __atomic_store_n(&S->source_phase,5,__ATOMIC_RELEASE);
    return next;
}
static u32 native_idle(void) {
    /* Original 4DE3AC accepts exactly the thirteen indices 0..12. */
    for (u32 i=0;i<13;++i) if (load(BUSY+i)) return 0;
    return 1;
}
/* The native collector may also enter directly, without nq_pump. Close
 * future timer/companion admission under their shared lock, only after
 * both original workers have returned and the parent fully relinquished
 * the source. A live auxiliary job defers publication without cancelling. */
u32 nl_publication_seal(u32 epoch) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (pair(epoch)) {
        if (!S->source_lease) result=1;
        else if (S->source_phase==4 && S->source_epoch==epoch
                 && !S->source_irq_open && !S->source_aux && native_idle()) {
            S->source_collected|=4;
            result=1;
        }
    }
    leave(irq); return result;
}
u32 nl_source_quiescent(u32 epoch) {
    volatile u32 *pub=(volatile u32 *)0x111e80u;
    u32 irq,result=0;
    if (!epoch || !enter(&irq)) return 0;
    if (S->epoch!=epoch || !S->source_lease || S->source_phase!=4
        || S->source_epoch!=epoch || S->dispatch_open || S->source_irq_open
        || S->source_aux || load(pub+14)!=S->source_lease
        || load(pub+3) || load(pub+15) || load(pub+16)) goto done;
    for (u32 i=0;i<2;++i) if (S->worker[i]-RETURNED>1) goto done;
    result=native_idle();
    /* Synchronize with nt_expire before a queued action can discard or
     * enter the collector. An expired timer already inside held source_aux
     * above. A not-yet-started arm must not enter the draining source. */
    if (result && S->recovery_queued_epoch==epoch) S->source_collected|=4;
done: leave(irq); return result;
}
/* A cold, unadmitted parent can finish its actual native work while storage
 * opens. Its source is not reusable merely because the parent returned. A
 * complete collector after that parent and all queued returns are required.
 * Only a real collector epilogue may pass completed=1. */
u32 nl_source_drained(u32 completed) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (!S->source_lease || S->epoch) goto done;
    if (completed && S->source_phase==4 && !S->source_epoch) S->source_collected|=1;
    if (S->source_irq_open || S->source_aux ||
        (S->recovery_queued_epoch && (!S->source_committed ||
         S->recovery_queued_epoch!=S->source_epoch))) goto done;
    if (!native_idle()) goto done;
    if (S->source_phase==4 && !S->source_epoch && (S->source_collected&1)) {
        if (S->serial) S->recovery_pending=1;
        S->source_phase=5;
    }
    if (S->source_phase==5 || (S->source_phase==4 && S->source_epoch && S->source_committed)) {
        S->source_collected|=4; /* seal the lease before np_source_end */
        result=S->source_lease;
    }
done: leave(irq); return result;
}
#endif

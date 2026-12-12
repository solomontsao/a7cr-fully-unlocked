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
    u32 lock, reserved[15];
};
_Static_assert(sizeof(struct lifecycle) == 128, "lifecycle external state ABI");

static u32 load(volatile u32 *p) { return __atomic_load_n(p, __ATOMIC_ACQUIRE); }
/* A short state-only critical section. Never call native code or wait while
 * holding it. Mask local IRQ to avoid same-core task preemption; other cores
 * contend only over these bounded field updates, not over asynchronous jobs.
 * FIQ handlers are not allowed to call this task-context ABI. */
static u32 enter(u32 *saved) {
    if (load(&S->magic) != MAGIC) return 0;
    __asm__ volatile("mrs %0, cpsr\ncpsid i" : "=r"(*saved) :: "memory");
    for (;;) {
        u32 old=0;
        if (__atomic_compare_exchange_n(&S->lock,&old,1,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
        if (old != 1) {
            __asm__ volatile("msr cpsr_c, %0" :: "r"(*saved) : "memory");
            return 0;
        }
    }
}
static void leave(u32 saved) {
    __atomic_store_n(&S->lock,0,__ATOMIC_RELEASE);
    __asm__ volatile("msr cpsr_c, %0" :: "r"(saved) : "memory");
}
static void fail(void) { S->failed=1; }
static u32 live(u32 epoch) {
    return epoch && epoch != CLAIM && load(&S->magic) == MAGIC && load(&S->epoch) == epoch;
}

/* Only the initialized external 128-byte state can admit. Serial saturation
 * fails closed until a separate cold boot; epochs are never reused. */
u32 nl_admit(u32 request) {
    u32 irq;
    if (!enter(&irq)) return 0;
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
    S->epoch=epoch;
    leave(irq);
    return epoch;
}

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

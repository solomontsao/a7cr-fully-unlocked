/* Nonblocking ownership around existing software publication/read paths.
 * IRQ masking covers only this state, never a native call or asynchronous
 * worker. The caller still owes complete reader coverage and native progress.
 */
typedef unsigned int u32;
#define STATE ((volatile struct publication *)0x111e80u)
#define MAGIC 0x3150554eu
struct publication {
    u32 magic,lock,readers,writer_epoch,writer_ticket,serial,pending_epoch;
    u32 denied_read,denied_write,read_returns,write_returns,cancelled,errors;
    u32 published_epoch,source_serial,collectors;
    u32 frame_copies,frame_returns,frame_denied,reserved;
};
_Static_assert(sizeof(struct publication)==80,"publication state ABI");
static u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
#ifdef NP_BOUNDED_ADMISSION
static __attribute__((noinline)) u32 acquire_lock(u32 *saved, u32 budget) {
#else
static __attribute__((noinline)) u32 enter(u32 *saved) {
#endif
    if (load(&STATE->magic)!=MAGIC) return 0;
    __asm__ volatile("mrs %0, cpsr" : "=r"(*saved) :: "memory");
    /* FIQ cannot spin behind a task interrupted on this CPU. User mode has
     * no right to mask IRQ. Native video task/IRQ contexts remain eligible. */
    if ((*saved&31)==0x11 || (*saved&31)==0x10) return 0;
    __asm__ volatile("cpsid i" ::: "memory");
    for (;;) {
        u32 old=0;
#ifdef NP_BOUNDED_ADMISSION
        if (__atomic_compare_exchange_n(&STATE->lock,&old,1,1,
                                        __ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
        if (old>1 || (budget && !--budget)) {
#else
        if (__atomic_compare_exchange_n(&STATE->lock,&old,1,0,
                                        __ATOMIC_ACQUIRE,__ATOMIC_RELAXED)) return 1;
        if (old!=1) {
#endif
            __asm__ volatile("msr cpsr_c, %0" :: "r"(*saved) : "memory");
            return 0;
        }
    }
}
#ifdef NP_BOUNDED_ADMISSION
/* Only an unadmitted reader or source may give up without returning
 * ownership. A timeout must never drop an already-counted reader, leave
 * a partial bank switch, or falsely complete an accepted asynchronous job. */
static __attribute__((noinline)) u32 enter(u32 *s) { return acquire_lock(s,0); }
static u32 enter_new(u32 *s) { return acquire_lock(s,32); }
#else
#define enter_new enter
#endif
static __attribute__((noinline)) void leave(u32 saved) {
    __atomic_store_n(&STATE->lock,0,__ATOMIC_RELEASE);
    __asm__ volatile("msr cpsr_c, %0" :: "r"(saved) : "memory");
}
#ifdef NF_FRAME_EPOCH
/* The timer owns 0x111ED0..0x111F20. The following 32 bytes hold a
 * monotonic sequence and six pending/running queue tickets. The caller's
 * native stack is not referenced after 51013C has copied the descriptor. */
#define POST ((volatile struct post_queue *)0x111f20u)
#define LIFE ((volatile u32 *)0x111d00u)
#define QUEUE ((volatile u32 *)0x1a69498u)
#define RUNNING 0x80000000u
struct post_queue { u32 serial,active,slot[6]; };
_Static_assert(sizeof(struct post_queue)==32,"post queue allocation");

u32 np_post_managed(void) {
    if (load(LIFE+1)) return 1;
    u32 mode=load(LIFE+27);
    if (mode) return mode!=1;
    const u32 *p=(const u32 *)0x112000u;
    u32 value=0;
    for (u32 i=0;i<0x11280u/4u;i++) value|=p[i];
    return value;
}
static u32 post_end(u32 index,u32 ticket) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (POST->slot[index]==ticket && POST->active && STATE->collectors) {
        POST->slot[index]=0; --POST->active; --STATE->collectors; result=1;
    }
    leave(irq); return result;
}
u32 np_post_run(u32 *record,u32 request,u32 ticket) {
    u32 irq,index=record[3];
    if (index>=6 || !ticket || (ticket&RUNNING) || record[2]!=0x4dd5f9u
        || record[4]!=request || !enter(&irq)) return 0;
    if (POST->slot[index]!=ticket) { leave(irq); return 0; }
    POST->slot[index]=ticket|RUNNING;
    leave(irq);
    ((void (*)(u32))0x4dd5f9u)(request);
    return post_end(index,ticket|RUNNING);
}
u32 np_post_send(u32 request,u32 invoke) {
    u32 irq,index=0;
    if (QUEUE[2]!=0x510241u || QUEUE[4]!=(u32)QUEUE
        || QUEUE[5]!=0x9cu || QUEUE[6]!=0x41u || !enter(&irq)) return 0;
    if (!STATE->collectors || STATE->collectors==~0u || STATE->writer_epoch
        || STATE->pending_epoch || STATE->reserved || POST->serial>=RUNNING-1
        || (load(LIFE+1) && (load(LIFE+2) || !STATE->published_epoch))) goto deny;
    while (index<6 && POST->slot[index]) ++index;
    if (index==6) goto deny;
    u32 ticket=++POST->serial;
    POST->slot[index]=ticket; ++POST->active; ++STATE->collectors;
    leave(irq);
    u32 local[5]={invoke,0,0x4dd5f9u,index,request};
    u32 accepted=((u32 (*)(u32,u32 *,u32,u32))0x51013du)
        ((u32)QUEUE,local,request,ticket);
    if (!accepted) post_end(index,ticket);
    return accepted;
deny:
    leave(irq); return 0;
}
#endif

u32 np_read_try(void) {
    u32 irq,result=0;
    if (!enter_new(&irq)) return 0;
    if (!STATE->writer_epoch && !STATE->pending_epoch && STATE->readers!=0xffffffffu
#ifdef NF_FRAME_EPOCH
        && !STATE->reserved
#endif
       ) {
        ++STATE->readers; result=1;
    } else ++STATE->denied_read;
    leave(irq); return result;
}
u32 np_read_end(void) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (STATE->readers && !STATE->writer_epoch) {
        --STATE->readers; ++STATE->read_returns; result=1;
    } else ++STATE->errors;
    leave(irq); return result;
}
#ifdef NF_FRAME_EPOCH
/* Called after the original B2724E accepts its frame flags. Acquire before
 * checking the epoch: the writer cannot change it until the native reader
 * returns. A pre-admission frame has no owned tail. Once a source is active,
 * an absent epoch is a refusal, including a failed or incomplete copy. */
u32 np_frame_ready(u32 flags) {
    if (!np_read_try()) return 0;
    u32 epoch=load(&STATE->published_epoch);
    if (!epoch) {
        volatile u32 *life=(volatile u32 *)0x111d00u;
        u32 source=load(&STATE->source_serial);
        if ((!source || ((load(life+31)&2) && load(life+18)==source)) && !load(life+1))
            return 1;
    } else if (flags>=0x14afu && flags<=~0u-(0x2e7cu-0x14afu)
            && ((u32 (*)(u32))(NF_FRAME_EPOCH|1u))(flags+(0x2e7cu-0x14afu))==epoch)
        return 1;
    np_read_end(); return 0;
}
#endif
/* Intent prevents fresh readers starving a pending writer. Existing readers
 * finish normally. A rejected/superseded generation must cancel its intent;
 * neither intent nor a grant means a producer or hardware upload succeeded. */
u32 np_write_try(u32 epoch) {
    u32 irq,result=0;
    if (!epoch || !enter(&irq)) return 0;
    if (STATE->writer_epoch || (STATE->pending_epoch && STATE->pending_epoch!=epoch)
        || STATE->serial==0xffffffffu) goto denied;
#ifdef NF_FRAME_EPOCH
    /* A late failure can only be replaced by a distinct native generation.
     * Never reuse the failed epoch or permit an unowned custom retry. */
    if (POST->active) goto denied;
    if (STATE->reserved && (STATE->reserved==epoch ||
        load((volatile u32 *)0x111d08u)!=epoch || !load((volatile u32 *)0x111d3cu))) goto denied;
#endif
    STATE->pending_epoch=epoch;
#ifdef NF_FRAME_EPOCH
    if (STATE->frame_copies) goto denied;
#endif
    if (STATE->readers) goto denied;
    STATE->writer_epoch=epoch; STATE->writer_ticket=++STATE->serial;
    STATE->pending_epoch=0; result=STATE->writer_ticket;
    leave(irq); return result;
denied:
    ++STATE->denied_write; leave(irq); return 0;
}
/* Only a completed publication owner may release an active grant. This does
 * not roll back partial writes. Accepted metadata describes software only. */
u32 np_write_end(u32 epoch,u32 ticket,u32 accepted) {
    u32 irq,result=0;
    if (!epoch || !ticket || !enter(&irq)) return 0;
    if (STATE->writer_epoch==epoch && STATE->writer_ticket==ticket && !STATE->readers) {
        if (accepted) { STATE->published_epoch=epoch; STATE->reserved=0; }
        STATE->writer_epoch=STATE->writer_ticket=0;
        ++STATE->write_returns; result=1;
    } else ++STATE->errors;
    leave(irq); return result;
}
u32 np_cancel(u32 epoch) {
    u32 irq,result=0;
    if (!epoch || !enter(&irq)) return 0;
    if (!STATE->writer_epoch && STATE->pending_epoch==epoch) {
        STATE->pending_epoch=0; ++STATE->cancelled; result=1;
    }
    leave(irq); return result;
}
u32 np_publication_active(u32 epoch) {
    u32 irq,result;
    if (!enter(&irq)) return 0;
    result=STATE->writer_epoch && (!epoch || STATE->writer_epoch==epoch);
    leave(irq); return result;
}

/* A source lease precedes the recurring IRQ's first native source/event
 * write. A collector which entered first makes admission fail without a
 * wait. A collector entering afterwards still runs its original body; the
 * commit gates must hold native publication until this source is bound and
 * its real stages complete. The source serial is independent of an epoch. */
u32 np_source_try(u32 serial) {
    u32 irq,result=0;
    if (!serial || !enter_new(&irq)) return 0;
    if (!STATE->source_serial && !STATE->collectors && !STATE->frame_copies && !STATE->writer_epoch
        && !STATE->pending_epoch
#ifdef NF_FRAME_EPOCH
        /* Current cold readers can still reference the raw service buffer.
         * Frames from an accepted epoch already own their private data. */
        && (!STATE->readers || STATE->published_epoch)
#endif
        ) {
        STATE->source_serial=serial; result=1;
    }
    leave(irq); return result;
}
u32 np_source_end(u32 serial) {
    u32 irq,result=0;
    if (!serial || !enter(&irq)) return 0;
    if (STATE->source_serial==serial && !STATE->collectors
        && !STATE->writer_epoch && !STATE->pending_epoch) {
        STATE->source_serial=0; result=1;
    }
    leave(irq); return result;
}
u32 np_source_active(void) {
    return load(&STATE->source_serial);
}
u32 np_collector_enter(void) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (STATE->collectors!=0xffffffffu) {
        ++STATE->collectors; result=1;
    } else ++STATE->errors;
    leave(irq); return result;
}
u32 np_collector_end(void) {
    u32 irq,result=0;
    if (!enter(&irq)) return 0;
    if (STATE->collectors) {
        --STATE->collectors; result=1;
#ifdef NF_FRAME_EPOCH
        /* The writer normally ends inside nc_finish. If a full original
         * collector returned without both actual apply receipts, keep
         * readers out and return the failed work to the real recovery
         * scheduler. Never roll back a selector in isolation. No active
         * collector, caller outside this source, stale or wrong ticket
         * is allowed to force retirement of another generation. */
        volatile u32 *g=(volatile u32 *)0x111d80u;
        volatile u32 *l=(volatile u32 *)0x111d00u;
        u32 epoch=STATE->writer_epoch;
        if (!STATE->collectors && !STATE->readers && epoch && STATE->writer_ticket &&
            STATE->source_serial && STATE->source_serial==load(l+18) &&
            load(l+22)==4 && load(l+24)==epoch && load(l+2)==epoch &&
            (load(l+31)&4) && load(g+4)==2 && g[1]==epoch &&
            g[56]==STATE->writer_ticket) {
            STATE->reserved=epoch;
            STATE->writer_epoch=STATE->writer_ticket=0;
            if (!g[5]) g[5]=41;
            __atomic_store_n(g+4,1,__ATOMIC_RELEASE);
        }
#endif
    } else ++STATE->errors;
    leave(irq); return result;
}

/* 42CF40 uploads the expanded LUT referenced by the frame. Native workers
 * can reuse that storage across both banks; its payload lifetime remains a
 * separate obligation. This helper protects only the accepted-bank read,
 * solely an ACK reuse test. Refusal means the original forced-upload path,
 * with no ACK credit for a potentially different publication. Neither this
 * helper nor a bank ACK is proof that a hardware upload completed. */
u32 np_residual_reuse(u32 descriptor,u32 handle,u32 flags) {
    if (!(flags&128) || !np_read_try()) return 0;
#ifdef NA_REUSE
    u32 receipt=((u32 (*)(u32,u32))(NA_REUSE|1u))(descriptor,handle);
    if (receipt!=~0u) { np_read_end(); return receipt; }
#endif
    u32 bank=((u32 (*)(void))0x74c409u)(),result=0;
    /* 42D0F8 admits selectors 0 and 1 only. The getter adds an unsigned
     * byte times 0x19fc, so a larger result must never be dereferenced. */
    if (bank>0x2004f14u) goto done;
    u32 ack=*(const volatile unsigned char *)(bank+0x688);
    if ((ack&128) && *(const volatile u32 *)(bank+0x684)
                    ==*(const u32 *)(descriptor+0x14)) {
        u32 channel=(*(const u32 *)(handle+4)>>20)&7;
        if (channel<5 && channel!=3) {
            result=2u<<channel;
            if (ack&result) result|=0x80000000u;
        }
    }
done:
    np_read_end(); return result;
}

/* The entire 749C94 copy and its three 771930 consumers share this
 * register-carried snapshot. A source cannot recycle either bank until all
 * copies return; a collector may publish the other completed bank meanwhile.
 * Bit 0 owns a count; bit 1 enables the captured pointer. Before the first
 * source admission the original three getters remain intact, while the count
 * prevents that first admission overtaking an in-progress legacy copy. */
u32 np_frame_begin(void) {
    u32 irq,owned=0,capture;
    if (!enter(&irq)) return 0;
    if (STATE->frame_copies!=0xffffffffu) {
        ++STATE->frame_copies; owned=1;
    } else ++STATE->frame_denied;
#ifdef NF_FRAME_EPOCH
    /* Frame construction cannot simply fail: native callers assume an
     * object. Mark a copy begun during publication or withdrawal so it
     * never acquires a frame epoch, even if the writer finishes first.
     * The two original bank pointers are both below 0x80000000. */
    if (STATE->writer_epoch || STATE->reserved) owned|=0x80000000u;
#endif
    capture=STATE->source_serial || load((volatile u32 *)0x111d04u)
#ifdef NF_FRAME_EPOCH
        || STATE->published_epoch
#endif
        ;
    leave(irq);
    return capture ? ((u32 (*)(void))0x74c409u)()|2u|owned : owned;
}
void np_frame_end(u32 token) {
    u32 irq;
    if (!(token&1) || !enter(&irq)) return;
    if (STATE->frame_copies) { --STATE->frame_copies; ++STATE->frame_returns; }
    else ++STATE->errors;
    leave(irq);
}

/* A CPU transfer receipt is not an ISP latch or a confirmation by a camera.
 * In the frame-aware path a receiver holds NX and a publication read across
 * this synchronous call. Only the uploader can mint a ticket. The four
 * receipts below are private to that mutex and never change native banks.
 */
typedef unsigned int u32;
typedef volatile u32 vu32;
struct receipt { u32 epoch, payload, target; };
struct transfers {
    struct receipt channel[4];
    u32 serial, pending;
    struct receipt request;
};
_Static_assert(sizeof(struct transfers)==68,"colour workspace tail ABI");
#define A ((volatile struct transfers *)0x111facu)
#define NX ((vu32 *)0x111f90u)
#define NP ((vu32 *)0x111e80u)
#define NF ((vu32 *)0x111f40u)
#define LIFE ((vu32 *)0x111d00u)
#define SELECTOR (*(volatile unsigned char *)0x1acc337u)
#define LEGACY (~0u)
static u32 load(vu32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
static void put(vu32 *p,u32 x) { __atomic_store_n(p,x,__ATOMIC_RELEASE); }

/* Only the empty pack before first managed use may use the older bank
 * bits. During initialization the storage classifier may not have run.
 * Check the complete immutable pack until its decision is available. */
static __attribute__((noinline)) u32 legacy(void) {
    if (load(NP+13) || load(LIFE+1)) return 0;
    u32 mode=load(NF);
    if (mode) return mode==2;
    const u32 *p=(const u32 *)0x112000u;
    for (u32 i=0;i<0x11280u/4;i++) if (p[i]) return 0;
    return 1;
}

#ifdef NR_SD260
/* The original four-CPU transfer interlock treats this RAM flag as an
 * abort while waiting for peers. It is not a peripheral status word.
 * A failure can arrive after that last poll or between two frames.
 * Invalidate the outstanding ticket first, exactly as resource withdrawal
 * does. Never rewind serial, so a delayed return cannot consume a retry.
 * This is also an explicit cancellation entry for offline reset tests, not
 * a claim that an independent ISP reset has been observed on hardware. */
__attribute__((noinline)) void na_invalidate(void) {
    put(&A->pending,0);
    for (u32 i=0;i<4;i++) put(&A->channel[i].epoch,0);
}
static u32 aborted(void) {
    if (load((vu32 *)0x1a9d2a4u)!=1) return 0;
    na_invalidate();
    return 1;
}
#endif

static volatile struct receipt *channel(u32 target) {
    u32 id=(target>>20)&7;
#ifdef NR_SD260
    /* Only the four complete destinations covered by the transfer tests
     * can record a CPU completion. A shifted address in the same
     * channel can overlap the LUT without being the same destination. */
    if ((target & ~(7u<<20))!=0xf3830000u) return (volatile struct receipt *)0;
#endif
    if (!target || id==3 || id>4) return (volatile struct receipt *)0;
    return &A->channel[id==4 ? 3 : id];
}
/* The owner descriptor in the parameter table is separate from the frame
 * passed to the video constructor. Only either stable BOOT snapshot can
 * qualify. An alternate builder may instead produce a scratch pointer. */
static __attribute__((noinline)) u32 current(u32 payload) {
    u32 cpu;
    __asm__ volatile("mrc p15,0,%0,c0,c0,5" : "=r"(cpu));
    vu32 *block=(vu32 *)((vu32 *)0x1b2f308u)[cpu&3];
    u32 bank=SELECTOR, epoch=load(NP+13);
    if (!epoch || bank>1 || !block || block[16] || !block[0] || block[0]!=load(NX+3)
        || load(NX+6) || !load(NP+2)
        || load(NP+3) || load(NP+19) || NF[0]!=1 || NF[1]!=1 || !load(NF+8)
        || NF[11+bank]!=epoch || payload!=0x10f000u+bank*0x654u) return 0;
    u32 owner=0x2003518u+bank*0x19fcu;
    if (*(vu32 *)(owner+0x62cu)!=payload || *(vu32 *)(owner+0x684u)!=payload ||
        !(*(volatile unsigned char *)(owner+0x630u)&128) ||
        !(*(volatile unsigned char *)(owner+0x688u)&128)) return 0;
    return epoch;
}

/* The short ACK-lookup lease is nested inside the reader that owns NX.
 * An invalid key always follows the original forced transfer route. */
u32 na_reuse(u32 descriptor,u32 handle) {
#ifndef NR_SD260
    if (legacy()) return LEGACY;
#endif
    u32 target=*(vu32 *)(handle+4), payload=*(vu32 *)(descriptor+0x14);
    volatile struct receipt *r=channel(target);
#ifdef NR_SD260
    if (aborted()) return 0;
#endif
    if (!r || load(NP+2)<2) return 0;
    u32 epoch=current(payload);
    if (!epoch) return 0;
    u32 mask=2u<<((target>>20)&7);
#ifndef NR_SD260
    if (!load(&A->pending) && load(&r->epoch)==epoch &&
        r->payload==payload && r->target==target) mask|=0x80000000u;
#endif
    /* R2 has no verified peripheral retention signal. A CPU completion,
     * even from this frame, never grants the skip bit. The target mask
     * still binds the next synchronous transfer to its exact channel. */
    return mask;
}

/* Called immediately before 78AC38 for every actual transfer, even a
 * forced/native one. Erase old target credit before the first write. Only
 * an empty pack before first managed admission preserves the 2.53 path. */
u32 na_begin(vu32 *handle,vu32 *packet,u32 mask) {
    if (legacy()) return LEGACY;
    u32 target=handle[1],payload=packet[1];
    volatile struct receipt *r=channel(target);
#ifdef NR_SD260
    /* Preserve the original transfer route for unknown destinations,
     * but never retain or reissue credit for a possible alias. */
    if (!r) { na_invalidate(); return 0; }
    if (aborted()) return 0;
#endif
    put(&A->pending,0);
    if (!r) return 0;
    put(&r->epoch,0);
    if (mask!=(2u<<((target>>20)&7)) || A->serial>=LEGACY-1) return 0;
    u32 epoch=current(payload);
    if (!epoch) return 0;
    u32 ticket=++A->serial;
    A->request.epoch=epoch;
    A->request.payload=payload;
    A->request.target=target;
    put(&A->pending,ticket);
    return ticket;
}

/* Reached after native gate clear, not at submission or at the eighth
 * copy. Reject errors, duplicates, old transaction returns, selector ABA
 * across generations, changed transfer addresses and withdrawn work. */
u32 na_finish(u32 ticket,vu32 *handle,vu32 *packet,u32 error) {
    if (!ticket || ticket!=load(&A->pending)) return 0;
#ifdef NR_SD260
    if (error) { na_invalidate(); return 0; }
    if (aborted()) return 0;
#endif
    u32 target=handle[1],payload=packet[1];
    volatile struct receipt *r=channel(target);
    if (error || !r || target!=A->request.target || payload!=A->request.payload) goto refuse;
    u32 epoch=current(payload);
    if (!epoch || epoch!=A->request.epoch) goto refuse;
#ifdef NR_SD260
    /* Order the CPU's final gate store before publishing the RAM receipt.
     * The barrier does not tell us when the ISP consumes the LUT. */
    __asm__ volatile("dsb sy" ::: "memory");
    if (aborted()) return 0;
#endif
    r->target=target;
    r->payload=payload;
    put(&r->epoch,epoch);
    /* The close path cancels pending before clearing the four receipts.
     * NX excludes any successor read until a losing finish retracts its
     * tentative epoch. Never retire a later ticket on a stale return. */
    if (__atomic_compare_exchange_n(&A->pending,&ticket,0,0,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED))
        return 1;
    put(&r->epoch,0);
    return 0;
refuse:
    __atomic_compare_exchange_n(&A->pending,&ticket,0,0,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED);
    return 0;
}

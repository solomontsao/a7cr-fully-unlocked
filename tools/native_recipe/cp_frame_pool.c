/* Bounded original-stride pool and stable snapshots. A source must check capacity
 * before admitting work. The publication caller holds its copy lease from
 * the first native frame read through the final frame-owned copy.
 */
typedef unsigned int u32;
typedef volatile u32 vu32;
#ifndef NF_STATE
#define NF_STATE 0x111f40u
#endif
struct pool { u32 head, total, free, handle, base, bytes; };
struct state { u32 want, ready, base, bytes, count, handle, storage, lock;
               u32 shared, shared_bytes, descriptor, epoch[2];
               u32 segment_handle, physical_low, physical_high; };
#define S ((volatile struct state *)NF_STATE)
#define P ((volatile struct pool *)0x110d7bcu)
#define G ((vu32 *)0x111d80u)
#define L ((vu32 *)0x111d00u)
#define CAP ((vu32 *)0x111f88u)
#define OLD 0x67b8u
#define FRAMES 490u
#define SLOTS 56u
#define SNAPSHOT 0x10f000u
#define PAYLOAD 0x654u
#define WORDS (0x654u/4u)
struct slot { u32 users, epoch, has_payload; u32 data[WORDS]; };
struct storage { u32 frame[FRAMES], bank[2]; struct slot slots[SLOTS]; };
#define A ((volatile struct storage *)S->storage)
_Static_assert(sizeof(struct storage)==93360,"tail ABI");
_Static_assert(FRAMES*OLD+sizeof(struct storage)<=0xc80000u,"2B4 capacity");
_Static_assert(SNAPSHOT+2*PAYLOAD<=0x110000u,"snapshot page");
static void barrier(void) { __asm__ volatile("dmb sy" ::: "memory"); }
_Static_assert(sizeof(struct state)==64,"frame state ABI");
_Static_assert(NF_STATE==0x111f40u && __builtin_offsetof(struct state,shared)==32
               && __builtin_offsetof(struct state,epoch)==44,"close trampoline ABI");


/* Independent of admission. A nonzero immutable boot window reserves
 * space only. The recipe policy still validates its own full contract. */
static __attribute__((noinline)) u32 wanted(void) {
    if (!S->want) {
        const u32 *pack=(const u32 *)0x112000u;
        u32 bits=0;
        for (u32 i=0;i<0x11280u/4;i++) bits|=pack[i];
        S->want=bits?1:2;
    }
    return S->want==1;
}

static int bank_index(u32 bank) {
    return bank == 0x2003518u ? 0 : bank == 0x2004f14u ? 1 : -1;
}

u32 nf_expanded_ready(void) {
    u32 p=S->shared;
    barrier();
    u32 d=S->descriptor;
    return S->want == 1 && d && p && !(p&3) && p <= ~0u-S->shared_bytes
        && S->shared_bytes >= 4*PAYLOAD
        && *(vu32 *)(0x1ffdc60u+0x6b0u) == p
        && *(vu32 *)(d+8u) == S->segment_handle
        && *(volatile unsigned short *)(d+0xcu) == 1
        && *(volatile unsigned char *)(d+0xeu) == 1
        && *(vu32 *)(d+0x10u) == 0x39du
        && *(vu32 *)(d+0x18u) == S->physical_low
        && *(vu32 *)(d+0x1cu) == S->physical_high
        && *(vu32 *)(d+0x20u) == S->shared_bytes;
}

/* At the original 23D208 successful epilogue. The length and
 * segment count come from its validated persistent service descriptor,
 * never from page alignment. Native access coverage is a separate proof. */
u32 nf_expanded_bind(u32 view) {
    if (!view || view&3 || !wanted()) return 0;
    u32 d=*(vu32 *)(view+0x14u), work=*(vu32 *)(view+0xcu);
    if (S->shared) return d==S->descriptor && work==0x1ffdc60u && nf_expanded_ready();
    if (!d || (d&3) || work != 0x1ffdc60u) return 0;
    u32 p=*(vu32 *)(work+0x6b0u), bytes=*(vu32 *)(d+0x20u);
    if (!p || (p&3) || p > ~0u-bytes || bytes < 4*PAYLOAD
        || *(vu32 *)(d+8u) == ~0u || *(volatile unsigned short *)(d+0xcu) != 1
        || *(volatile unsigned char *)(d+0xeu) != 1
        || *(vu32 *)(d+0x10u) != 0x39du || S->want != 1) return 0;
    S->descriptor=d; S->shared_bytes=bytes; S->epoch[0]=0; S->epoch[1]=0;
    S->segment_handle=*(vu32 *)(d+8u); S->physical_low=*(vu32 *)(d+0x18u);
    S->physical_high=*(vu32 *)(d+0x1cu);
    barrier(); S->shared=p;
    return 1;
}

/* The pinned epilogue has already performed its native pointer store and
 * unwound local storage. Preserve its mapped-pointer return value. */
__attribute__((naked)) void nf_expanded_bound(void) {
    __asm__ volatile("push {r0, lr}\nmov r0, r8\nbl nf_expanded_bind\n"
                     "pop {r0, lr}\nldr r8, [sp], #4\npop {r4-r7, pc}\n");
}

/* Invalidate a pending CPU transfer and all cached target receipts on
 * either resource close. Never reset the ticket sequence. A losing finish
 * must retract its tentative credit before releasing the workspace. */
__attribute__((used,noinline)) static void invalidate_transfers(void) {
    if (*(vu32 *)0x111fa4u!=0x314d584eu) return;
    vu32 *ack=(vu32 *)0x111facu;
    __atomic_store_n(ack+13,0,__ATOMIC_RELEASE);
    for (u32 i=0;i<4;i++) __atomic_store_n(ack+3*i,0,__ATOMIC_RELEASE);
}

/* Revoke the retired resource before its original close path can return
 * the segment to the OS. A later bind starts with no published snapshots. */
__attribute__((naked)) void nf_expanded_close(void) {
    __asm__ volatile("push {r4, r6, r7, lr}\nadd r7, sp, #8\n"
                     "movw r2, #0x1f40\nmovt r2, #0x11\nmovs r3, #0\n"
                     "str r3, [r2, #32]\ndmb sy\nstrd r3, r3, [r2, #44]\n"
                     "push {r0-r3}\nbl invalidate_transfers\npop {r0-r3}\n"
                     "ldr.w pc, 1f\n.align 2\n1: .word 0x23d319\n");
}

u32 nf_pool_ready(void) {
    if (S->want != 1 || S->ready != 1) return 0;
    barrier();
    return S->base==P->base && S->bytes==P->bytes && S->handle==P->handle
        && P->handle!=~0u && S->count==FRAMES && P->total==FRAMES && P->free<=FRAMES
        && !(P->base & 7) && P->base && P->base<=~0u-P->bytes
        && P->bytes>=FRAMES*OLD+sizeof(struct storage) && S->storage==P->base+FRAMES*OLD;
}

/* IRQ preflight only reads persistent descriptors. Neither frame count nor
 * stride changes. 39D is a native input, never snapshot storage. */
u32 nf_admission_ready(void) {
    /* Sticky task-context failure in cp_publication_mutex, STATE+24. */
    if (__atomic_load_n((vu32 *)0x111fa8u,__ATOMIC_ACQUIRE)) return 0;
    if (!nf_pool_ready() || !nf_expanded_ready()) return 0;
    return S->base+S->bytes<=S->shared || S->shared+S->shared_bytes<=S->base;
}

static u32 acquire(void) {
    u32 old=0;
    return __atomic_compare_exchange_n(&S->lock,&old,1,0,__ATOMIC_ACQUIRE,__ATOMIC_RELAXED);
}
static void unlock(void) { __atomic_store_n(&S->lock,0,__ATOMIC_RELEASE); }
static u32 load(vu32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
static void put(vu32 *p,u32 value) { __atomic_store_n(p,value,__ATOMIC_RELEASE); }
static void copy(u32 target,u32 source) {
    for (u32 i=0;i<WORDS;i++) ((vu32 *)target)[i]=((vu32 *)source)[i];
}

/* A slot has one reference per frame and one while bound to a bank.
 * A positive count pins both epoch and payload. Reserving a slot never
 * waits on a reader and never mutates another generation's data. */
static u32 find_free(u32 reserve) {
    for (u32 i=0;i<SLOTS;i++) {
        vu32 *users=&A->slots[i].users;
        if (load(users)) continue;
        u32 old=0;
        if (!reserve || __atomic_compare_exchange_n(users,&old,1,0,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED))
            return i+1;
    }
    return 0;
}
static void release(u32 id) {
    if (id && id<=SLOTS) __atomic_fetch_sub(&A->slots[id-1].users,1,__ATOMIC_RELEASE);
}
#ifdef NR_SD260
/* The high bit belongs to the frame link, never the shared snapshot.
 * Keep the id pinned until the actual last reference returns to the pool. */
#define ALTERNATE_FRAME 0x80000000u
#endif
static void unbind(vu32 *owner) {
    u32 id=__atomic_exchange_n(owner,0,__ATOMIC_ACQ_REL);
#ifdef NR_SD260
    id &= ~ALTERNATE_FRAME;
#endif
    release(id);
}
static void bind_bank(u32 index,u32 id,u32 epoch,u32 source) {
    volatile struct slot *slot=&A->slots[id-1];
    slot->epoch=epoch; slot->has_payload=!!source;
    if (source) copy((u32)slot->data,source);
    release(__atomic_exchange_n(&A->bank[index],id,__ATOMIC_ACQ_REL));
}

/* Once under the writer grant, before staging. A full arena is a retry,
 * not a failed worker, recipe rejection, or permission to reuse an old slot. */
u32 nf_snapshot_available(void) {
    if (!acquire()) return 0;
    u32 result=nf_admission_ready() && find_free(0);
    unlock();
    return result;
}

/* 74C830 -> 75E0BA builds the video table from the mirror at 2DC+350.
 * It is separate from the descriptor in the per-frame copy at 640+44. */
static __attribute__((noinline)) u32 aliases_match(u32 bank,u32 source) {
    return *(vu32 *)(bank+0x62cu)==source &&
        *(volatile unsigned char *)(bank+0x630u)==*(volatile unsigned char *)(bank+0x688u);
}

/* Only a worker belonging to the still-live transaction may seal an
 * inactive BOOT image. The selector is read before the original tail
 * records the candidate index. A 0x201 descriptor is not a native reset. */
static __attribute__((noinline)) u32 owns(u32 bank,u32 epoch,u32 phase) {
    int index=bank_index(bank);
    if (index<0 || *(volatile unsigned char *)0x1acc337u!=((u32)index^1)
        || !epoch || G[0]!=0x31434e41u || G[1]!=epoch || G[2]!=0x173dd98u
        || G[4]!=phase || G[5] || !G[14] || G[20]!=bank+0x664
        || L[0]!=0x314c524eu || L[2]!=epoch || L[3]!=G[2] || L[10]) return 0;
    u32 status=G[27],source=*(vu32 *)(bank+0x684),raw=*(vu32 *)(bank+0x7e8);
    u32 tag=*(volatile unsigned short *)(bank+0x7ec);
    u32 flag=*(volatile unsigned char *)(bank+0x688);
    if (!aliases_match(bank,source)) return 0;
    u32 enable=*(volatile unsigned char *)(bank+0x67c);
    if (!source) return status==6 && G[6] && !flag && !enable && !raw && !tag;
    if (source!=S->shared || !raw || enable!=1) return 0;
    if (status==1) return raw==G[21] && tag==0x201 && flag==0x81;
    return status==6 && G[6] && tag==1 && flag==1;
}

/* Called after 23CF10 returns and before the native workspace is unlocked.
 * Neither this copy nor its token publishes a selector or grants a reader. */
u32 nf_worker_capture(void) {
    u32 epoch=L[2],bank=G[20]-0x664u;
    if (L[7]!=3 || !owns(bank,epoch,1) || !nf_admission_ready()) return 0;
    u32 source=*(vu32 *)(bank+0x684);
    if (source) copy(SNAPSHOT+(u32)bank_index(bank)*PAYLOAD,source);
    CAP[1]=source;
    put(CAP,epoch);
    return 1;
}

/* A candidate can only consume raw native scratch or an explicitly empty
 * descriptor. BOOT snapshots outlive pool close. Frame payloads live in the
 * unused tail of the original service segment and retain independent users. */
u32 nf_expanded_stage(u32 bank,u32 epoch) {
    int index=bank_index(bank);
    if (index<0 || !epoch || !acquire()) return 0;
    u32 result=0;
    if (!nf_admission_ready()) goto out;
    u32 source=*(vu32 *)(bank+0x684u), p=S->shared;
    if (!aliases_match(bank,source)) goto out;
    if (!source) {
        if (*(volatile unsigned char *)(bank+0x688u)) goto out;
    } else if (source!=p && source!=p+PAYLOAD && source!=p+2*PAYLOAD) goto out;
    u32 managed=G[0] || L[1];
    if (managed && (load(CAP)!=epoch || CAP[1]!=source || L[7]!=4
                    || !owns(bank,epoch,4))) goto out;
    u32 id=find_free(1);
    if (!id) goto out;
    u32 target=source ? SNAPSHOT+(u32)index*PAYLOAD : 0;
    /* A component-only, never-admitted CPU fixture invokes this function
     * directly. Production reaches it only from the claimed collector. */
    if (!managed && target) copy(target,source);
    bind_bank((u32)index,id,epoch,target);
    S->epoch[index]=epoch; barrier();
    *(vu32 *)(bank+0x684u)=target;
    *(vu32 *)(bank+0x62cu)=target;
    barrier();
    result=1;
out:
    unlock();
    return result;
}

/* 23CF64 first copies the old active descriptor, including its snapshot.
 * Returning to native with an unchanged 23D82C key may never replace it.
 * A later custom cache hit can then alias the native scratch output. Only
 * force the original expander inside the current real worker, after the
 * owning descriptor callback accepted the raw pointer and tag. */
__attribute__((used,noinline))
static u32 refresh(u32 context,u32 view,u32 state,u32 receipt) {
    vu32 *life=(vu32 *)0x111d00u, *g=(vu32 *)0x111d80u;
    if (g[0]!=0x31434e41u || !g[1] || g[4]!=1 || g[5]
        || g[14]!=context || g[20]!=state || g[27]!=receipt
        || life[0]!=0x314c524eu || life[2]!=g[1] || life[7]!=3 || life[10]
        || *(vu32 *)(view+8)!=state || *(vu32 *)(view+12)!=0x1ffdc60u
        || *(volatile unsigned char *)(*(vu32 *)context+1)
        || *(volatile unsigned char *)(*(vu32 *)(context+4)+6)
        || *(volatile unsigned char *)(*(vu32 *)(view+16)+11)
        || *(volatile unsigned char *)0x1ffdc87u) return 0;
    u32 raw=*(vu32 *)(state+0x184);
    u32 tag=*(volatile unsigned short *)(state+0x188);
    if (!raw || (receipt==6 ? (!g[6] || tag!=1) : (tag!=0x201 || g[21]!=raw))) return 0;
    return nf_admission_ready();
}

/* The original 23D512..23D586 handles native tag 1 and custom tag 0201,
 * including the distinct 42CF68 ACK decision. No worker return, pointer,
 * flag or cache result is synthesized here. */
#define REFRESH_PROLOGUE "push {r0-r3,r12,lr}\nmov r0,r9\nmov r1,r8\nmov r2,r5\n"
#define REFRESH_RETURN "bl refresh\ncmp r0,#0\npop {r0-r3,r12,lr}\nbne 1f\n"
#define REFRESH_REPLAY "ldr.w pc, 2f\n1: ldr.w pc, 3f\n.align 2\n3: .word 0x23d513\n"
__attribute__((naked)) void nf_native_refresh(void) {
    __asm__ volatile(REFRESH_PROLOGUE "movs r3,#6\n" REFRESH_RETURN
                     REFRESH_REPLAY "2: .word 0xc2f521\n");
}
__attribute__((naked)) void nf_custom_refresh(void) {
    /* 42D0E6 has already reset pending state. Execute 23D82C in full and
     * preserve its normal dirty route. Override only a managed cache hit. */
    __asm__ volatile("cmp r0,#1\nbeq 1f\n" REFRESH_PROLOGUE "movs r3,#1\n"
                     REFRESH_RETURN REFRESH_REPLAY "2: .word 0x23d55b\n");
}

u32 nf_pool_open(struct pool *pool,u32 handle,u32 limit) {
    u32 was_closed=pool->handle==~0u;
    u32 n=((u32 (*)(struct pool *,u32,u32))0x479799u)(pool,handle,limit);
    if (pool!=P || !was_closed) return n;
    S->ready=0;
    barrier();
    if (!wanted() || limit!=FRAMES || n!=FRAMES || pool->total!=n
        || pool->free!=n || pool->handle!=handle || !pool->base
        || (pool->base&7) || pool->base>~0u-pool->bytes
        || pool->bytes<FRAMES*OLD+sizeof(struct storage) || pool->head!=pool->base) return n;
    /* Keep every native link and frame byte untouched. The factory mutex is
     * still held and there are no outstanding frames on this new segment. */
    for (u32 i=0;i<n;i++) {
        u32 expected=i+1==n ? 0 : pool->base+(i+1)*OLD;
        if (*(vu32 *)(pool->base+i*OLD)!=expected) return n;
    }
    S->base=pool->base; S->bytes=pool->bytes; S->count=n;
    S->handle=handle; S->storage=pool->base+FRAMES*OLD;
    for (u32 i=0;i<FRAMES;i++) A->frame[i]=0;
    for (u32 i=0;i<SLOTS;i++) A->slots[i].users=0;
    for (u32 i=0;i<2;i++) {
        A->bank[i]=0;
        u32 epoch=S->epoch[i],bank=0x2003518u+i*0x19fcu;
        u32 source=*(vu32 *)(bank+0x684u);
        if (epoch && source!=SNAPSHOT+i*PAYLOAD
            && (source || *(volatile unsigned char *)(bank+0x688u))) {
            S->epoch[i]=0;
        } else if (epoch) {
            A->slots[i].users=1;
            bind_bank(i,i+1,epoch,source);
        }
    }
    barrier(); S->ready=1;
    return n;
}

u32 nf_pool_close(struct pool *pool) {
    /* The OS allocation is never returned under an active snapshot copier.
     * A contended last close is deferred to the next real final release. */
    if (pool!=P || !S->ready || pool->free!=pool->total)
        return ((u32 (*)(struct pool *))0x4798c1u)(pool);
    if (!acquire()) return 0;
    u32 result=((u32 (*)(struct pool *))0x4798c1u)(pool);
    if (pool->handle==~0u) { S->ready=0; barrier(); invalidate_transfers(); }
    unlock();
    return result;
}

static __attribute__((noinline)) vu32 *link_for(u32 frame) {
    if (!nf_pool_ready() || frame<S->base) return (vu32 *)0;
    u32 delta=frame-S->base;
    if (delta>=FRAMES*OLD || delta%OLD) return (vu32 *)0;
    return &A->frame[delta/OLD];
}

u32 nf_frame_alloc(void) {
    u32 frame=((u32 (*)(void))0xb0f16bu)();
    vu32 *link=link_for(frame);
    if (link) unbind(link);
    return frame;
}

/* 47400C has decremented the native reference count and run any destructor.
 * B0F6DE is inside the native pool mutex, before B0F71C recycles this frame. */
u32 nf_frame_free(struct pool *pool,u32 frame) {
    if (pool==P) {
        vu32 *link=link_for(frame);
        if (link && !*(vu32 *)(frame+4)) unbind(link);
    }
    return ((u32 (*)(struct pool *,u32))0xb0f71du)(pool,frame);
}

static vu32 *live_link(u32 frame) {
    vu32 *link=link_for(frame);
    if (!link || *(vu32 *)frame!=0xe78088u || !*(vu32 *)(frame+4)) return (vu32 *)0;
    return link;
}

#ifdef NR_SD260
/* NX and a publication reader cover this call and the original builder.
 * Its writes can change other colour data even if the residual pointer
 * later looks unchanged. Only a fresh frame can acquire a new main epoch.
 * Before first publication, leave the original cold-start path untouched. */
u32 nf_frame_alternate(u32 destination) {
    if (!load((vu32 *)0x111e80u+13)) return 1;
    vu32 *link=live_link(destination-0x2e7cu);
    if (!link) return 0;
    u32 id=load(link);
    if (!id || id>SLOTS) return 0;
    return __atomic_compare_exchange_n(link,&id,id|ALTERNATE_FRAME,0,
                                       __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
#endif

/* 749C94 owns a copy lease until after this call. The source cannot begin
 * another generation under that lease. Re-entry first revokes old credit.
 * Cold frames may get a private slot but never a managed epoch. */
u32 nf_frame_copy(u32 destination,u32 bank) {
    u32 frame=destination-0x2e7cu;
    vu32 *link=live_link(frame);
    if (!link) return 0;
#ifdef NR_SD260
    /* A partial copy must not resurrect a frame already used for another
     * domain. Claim the old id atomically before dropping its reference. */
    u32 prior=load(link);
    if (prior>SLOTS || !__atomic_compare_exchange_n(link,&prior,0,0,
                                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    release(prior);
#else
    unbind(link);
#endif
    if (!nf_admission_ready()) return 0;
    u32 source=*(vu32 *)(frame+0x33f4u),id;
    if (!source && *(volatile unsigned char *)(frame+0x33f8u)) return 0;
    if (bank) {
        int index=bank_index(bank);
        if (index<0 || source!=*(vu32 *)(bank+0x684u)
            || (!source && *(volatile unsigned char *)(bank+0x688u))
            || (source && source!=SNAPSHOT+(u32)index*PAYLOAD)) return 0;
        id=load(&A->bank[index]);
        if (!id || id>SLOTS) return 0;
        volatile struct slot *slot=&A->slots[id-1];
        if (!S->epoch[index] || S->epoch[index]!=slot->epoch
            || slot->has_payload!=!!source || !load(&slot->users)) return 0;
        __atomic_fetch_add(&slot->users,1,__ATOMIC_ACQ_REL);
    } else {
        if (!source) return 1;
        u32 p=S->shared;
        if (source!=p && source!=p+PAYLOAD && source!=p+2*PAYLOAD) return 0;
        id=find_free(1);
        if (!id) return 0;
        volatile struct slot *slot=&A->slots[id-1];
        slot->epoch=0; slot->has_payload=1;
        copy((u32)slot->data,source);
    }
    if (source) *(vu32 *)(frame+0x33f4u)=(u32)A->slots[id-1].data;
    put(link,id);
    return 1;
}

u32 nf_frame_epoch(u32 destination) {
    u32 frame=destination-0x2e7cu;
    vu32 *link=live_link(frame);
    if (!link) return 0;
    u32 id=load(link);
    if (!id || id>SLOTS) return 0;
    volatile struct slot *slot=&A->slots[id-1];
    u32 payload=*(vu32 *)(frame+0x33f4u);
    if (!load(&slot->users) || slot->has_payload!=!!payload
        || (payload ? payload!=(u32)slot->data : *(volatile unsigned char *)(frame+0x33f8u))) return 0;
    return slot->epoch;
}

#ifdef NR_SD260
/* The frame can keep its private pixels after its service closed. A new
 * reader, however, must also belong to one of the currently staged banks.
 * The original close clears both epochs before returning the segment. */
u32 nf_frame_readable(u32 destination) {
    if (!nf_admission_ready()) return 0;
    u32 epoch = nf_frame_epoch(destination);
    return (epoch == load(S->epoch) || epoch == load(S->epoch+1)) ? epoch : 0;
}
#endif

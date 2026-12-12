/* Actual-consumer accounting and pre-collection gate for the pinned CP.
 * This does not replace the original workers or upload functions. Incomplete
 * generations remain unpublished and must retire through native recovery.
 * Installation still requires the parent/reader ownership contract.
 */
typedef unsigned int u32;
typedef unsigned char u8;

#define LIFE ((volatile u32 *)0x111d00u)
#define STATE ((volatile struct generation *)0x111d80u)
#define MAGIC 0x31434e41u
#define OWNER 0x173dd98u
#define WORK 0x2012838u
#define INNER 0x206e198u
enum { INVALID, LEGACY, RESET, RESIDUAL_ONLY, NATIVE };
enum { IDLE, BUILDING, COLLECTING, PUBLISHED, CLAIM_COLLECTING, INITIALIZING, CLAIM_DISCARD };
enum { APPLIED=1, NATIVE_ONLY=6 };

struct policy { u32 mode,slot,crc,record,grid,route; };
struct binding { u32 record,tail,result,backup; };
struct generation {
    u32 magic,epoch,owner,snapshot,phase,failure,native_only,requested_slot;
    struct policy policy;
    u32 colour_context,colour_output,gamma_input,gamma_domain,gamma_selected;
    u32 inner_bank,residual_state,grid,grid_fnv;
    u32 status[5]; /* matrix, primary CC1, secondary CC1, Gamma, residual */
    struct binding bindings[3];
    u8 secondary_tail[32];
    u32 published_epoch,published_mode,published_slot,published_crc;
    u32 published_colour_bank,published_gamma_bank,published_grid,published_native_only;
    u32 reserved[8];
};
_Static_assert(sizeof(struct generation)==256,"commit state ABI");

static u32 load(volatile u32 *p) { return __atomic_load_n(p,__ATOMIC_ACQUIRE); }
static void put(volatile u32 *p,u32 v) { __atomic_store_n(p,v,__ATOMIC_RELEASE); }
static __attribute__((noinline)) u32 claim(u32 next) {
    u32 previous=load(&STATE->phase);
    if (previous==COLLECTING || previous>=CLAIM_COLLECTING
        || !__atomic_compare_exchange_n(&STATE->phase,&previous,next,0,
                                        __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return 0;
    return previous+1;
}
static u32 live(void) {
    return STATE->magic==MAGIC && STATE->epoch && STATE->owner==OWNER
        && load(LIFE)==0x314c524eu && load(LIFE+2)==STATE->epoch
        && load(LIFE+3)==OWNER && !load(LIFE+10) && !load(&STATE->failure);
}
static void fail(u32 why) {
    u32 old=0;
    __atomic_compare_exchange_n(&STATE->failure,&old,why,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
static u32 fnv(const u8 *p,u32 count) {
    u32 h=2166136261u;
    while(count--) h=(h^*p++)*16777619u;
    return h;
}
static void status(u32 index,u32 value) {
    u32 old=load(&STATE->status[index]);
    for (;;) {
        if (old && old!=APPLIED && old!=NATIVE_ONLY) return;
        u32 next=old && old!=value ? 7u : value;
        if (__atomic_compare_exchange_n(&STATE->status[index],&old,next,0,
                                       __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    }
}

/* Call after real lifecycle admission, before either worker can start. */
u32 nc_begin(u32 owner,u32 epoch,u32 slot,u32 snapshot) {
    if (owner!=OWNER || !epoch || slot>=6 || !snapshot || snapshot&3) return 0;
    u32 acquired=claim(INITIALIZING);
    if (!acquired) return 0;
    u32 previous=acquired-1;
    if (load(LIFE)!=0x314c524eu || load(LIFE+2)!=epoch
        || load(LIFE+3)!=owner || !load(LIFE+5) || load(LIFE+10)
        || (STATE->magic==MAGIC && STATE->epoch==epoch)) {
        put(&STATE->phase,previous); return 0;
    }
    volatile u32 *words=(volatile u32 *)STATE;
    /* Keep INITIALIZING visible throughout the reset. Published metadata at
     * words 48..55 remains the previous generation's recovery baseline. */
    for (u32 i=0;i<48;++i) if (i!=4) words[i]=0;
    STATE->magic=MAGIC; STATE->owner=owner; STATE->epoch=epoch;
    STATE->snapshot=snapshot; STATE->requested_slot=slot;
    ((u32 (*)(volatile struct policy *,u32))(NR_CLASSIFY|1u))(&STATE->policy,slot);
    STATE->native_only=load(LIFE+15) || STATE->policy.mode!=NATIVE;
    STATE->inner_bank=*(volatile u8 *)(INNER+0x3f88);
    for (u32 i=0;i<32;++i) STATE->secondary_tail[i]=*(volatile u8 *)(0x1793860u+i);
    for (u32 i=0;i<3;++i) {
        STATE->bindings[i].record=STATE->native_only ? 0 : STATE->policy.record;
        STATE->bindings[i].tail=(u32)STATE->secondary_tail;
        STATE->bindings[i].result=(u32)&STATE->status[i];
    }
    STATE->grid=STATE->policy.grid;
    if (STATE->grid) STATE->grid_fnv=fnv((const u8 *)STATE->grid,1215);
    put(&STATE->phase,BUILDING);
    return STATE->policy.mode;
}

static u32 colour(u32 context) {
    if (!live() || load(&STATE->phase)!=BUILDING || load(LIFE+7)!=3 || !context || context&3)
        return 0;
    u32 root=*(const u32 *)context;
    if (!root || root&3) { fail(10); return 0; }
    u32 source=*(const u32 *)(root+4);
    if (!source || source&3 || *(const u32 *)source!=STATE->snapshot) {
        fail(11); return 0;
    }
    if (STATE->colour_context && STATE->colour_context!=context) { fail(12); return 0; }
    STATE->colour_context=context;
    if (!STATE->native_only && *(const u8 *)(root+0x2e)!=249+STATE->requested_slot) {
        fail(13); return 0;
    }
    return root;
}

/* Exact absolute-consumer callback ABI. A zero record explicitly requests
 * NATIVE_ONLY; status 6 is written only after the original consumer wrote. */
u32 nc_absolute_acquire(u32 context,u32 parameter,u32 stage,u32 domain) {
    if (stage<1 || stage>3 || !colour(context)) return 0;
    if (!STATE->native_only && (parameter || (stage==3 && domain>1))) {
        fail(14); return 0;
    }
    return (u32)&STATE->bindings[stage-1];
}

/* The full original Gamma builder wrapper, not a queue completion, records
 * entry and return. Its selector callback is separately context validated. */
void nc_gamma_enter(u32 input,u32 builder_mode) {
    if (!live() || load(&STATE->phase)!=BUILDING || load(LIFE+6)!=3
        || input!=INNER+0x1dc || builder_mode) {
        fail(20); return;
    }
    /* AD4F00 -> AD7444 supplies this exact input and mode. Route domain is
     * independently computed by the original AD6662, not builder r0. */
    u32 domain=((u32 (*)(u32))0xad6663u)(input);
    if (domain>1) { fail(20); return; }
    if (STATE->gamma_input && (STATE->gamma_input!=input || STATE->gamma_domain!=domain)) {
        fail(21); return;
    }
    STATE->gamma_input=input; STATE->gamma_domain=domain; STATE->gamma_selected=0;
}
u32 nc_gamma_acquire(u32 input,u32 domain,u32 auxiliary,u32 stage) {
    (void)auxiliary;
    if (!live() || load(&STATE->phase)!=BUILDING || load(LIFE+6)!=3 || stage!=4
        || input!=STATE->gamma_input || domain!=STATE->gamma_domain) { fail(22); return 0; }
    const u8 *p=(const u8 *)input;
    if (STATE->native_only) return 0;
    if (*(const u32 *)(p+12)!=249+STATE->requested_slot || p[6]!=1 || p[5]
        || *(const u32 *)0xe04dd8u==2 || p[17] || *(const u32 *)(p+24)
        || *(const u32 *)(p+28) || *(const u32 *)(p+32)==2
        || (p[4] && *(const u32 *)(p+40)<=2) || p[45]==1 || p[52]) {
        fail(23); return 0;
    }
    STATE->gamma_selected=1;
    return STATE->policy.route;
}
void nc_gamma_return(u32 input,u32 builder_mode,u32 output,u32 auxiliary) {
    u32 bank=INNER+0x1fcc+(STATE->inner_bank^1)*0xa94;
    if (!live() || load(&STATE->phase)!=BUILDING || load(LIFE+6)!=3 || builder_mode
        || input!=STATE->gamma_input || output!=bank+0x1b0 || auxiliary!=bank) {
        fail(24); return;
    }
    if (!STATE->native_only && !STATE->gamma_selected) { status(3,4); return; }
    status(3,STATE->native_only ? NATIVE_ONLY : APPLIED);
}

/* The existing A7L6 hook still owns native priority and fallback values. */
u32 nc_residual_acquire(u32 context,u32 root,u32 native_state,u32 slot) {
    if (colour(context)!=root || !root || !native_state || slot!=STATE->requested_slot)
        return 0;
    if (STATE->residual_state && STATE->residual_state!=native_state) { fail(30); return 0; }
    STATE->residual_state=native_state;
    if (load(LIFE+15) || STATE->policy.mode==INVALID || STATE->policy.mode==RESET) return 0;
    if (STATE->policy.mode==LEGACY) return 0xffffffffu;
    return (u32)&STATE->grid;
}
void nc_residual_completed(u32 context,u32 native_state,u32 pointer,u32 tag) {
    if (!colour(context) || native_state!=STATE->residual_state) { fail(31); return; }
    if (load(LIFE+15) || STATE->policy.mode==INVALID || STATE->policy.mode==RESET) {
        if (tag==0x201) { status(4,5); return; }
        status(4,NATIVE_ONLY); return;
    }
    if (tag!=0x201 || pointer!=STATE->grid || !pointer
        || fnv((const u8 *)pointer,1215)!=STATE->grid_fnv) { status(4,5); return; }
    status(4,APPLIED);
}

static u32 stages(void) {
    u32 expected=STATE->native_only ? NATIVE_ONLY : APPLIED;
    u32 primary=load(&STATE->status[1]),secondary=load(&STATE->status[2]);
    if (load(&STATE->status[0])!=expected || load(&STATE->status[3])!=expected) return 0;
    /* CC1 paths are alternatives; any executed rejection poisons the pair. */
    if ((primary && primary!=expected) || (secondary && secondary!=expected)
        || (primary!=expected && secondary!=expected)) return 0;
    u32 residual=(load(LIFE+15) || STATE->policy.mode==INVALID || STATE->policy.mode==RESET)
        ? NATIVE_ONLY : APPLIED;
    return load(&STATE->status[4])==residual;
}

static __attribute__((noinline)) u32 eligible(u32 epoch,u32 busy) {
    return live() && STATE->epoch==epoch && !(busy&12)
        && ((u32 (*)(u32))(NL_PAIR|1u))(epoch) && stages()
        && *(volatile u8 *)(WORK+0x5d)==1 && STATE->inner_bank<=1
        && *(volatile u8 *)(INNER+0x3f88)==STATE->inner_bank
        && *(volatile signed char *)0x1ad2e99u>=0;
}
/* Called at the actual aggregate-busy store BEFORE either native getter.
 * No stage-reuse shortcut is provided without a proved accepted-bank copy. */
u32 nc_collector_mask(u32 busy) {
    u32 epoch=load(&STATE->epoch);
    if (load(&STATE->phase)!=BUILDING || !eligible(epoch,busy)) return busy|12;
    u32 old=BUILDING;
    if (!__atomic_compare_exchange_n(&STATE->phase,&old,CLAIM_COLLECTING,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return busy|12;
    /* The phase may have gone through another generation before this CAS.
     * Revalidate the captured epoch and actual results while holding it. */
    if (!eligible(epoch,busy) || !((u32 (*)(u32))(NL_PUBLISH|1u))(epoch)) {
        fail(40); put(&STATE->phase,BUILDING); return busy|12;
    }
    put(&STATE->phase,COLLECTING);
    return busy;
}

/* Checked before the native debug override can bypass the busy merge gate. */
u32 nc_prepared_allowed(u32 owner) {
    return live() && load(&STATE->phase)==COLLECTING && !STATE->failure && owner==STATE->owner;
}

/* Only the combined collector owner may call this after the original apply
 * calls and all software publication checks. It does not imply MMIO success. */
u32 nc_finish(u32 owner,u32 epoch) {
    if (!live() || load(&STATE->phase)!=COLLECTING || STATE->failure
        || owner!=STATE->owner || epoch!=STATE->epoch
        || *(volatile u8 *)(INNER+0x3f88)!=(STATE->inner_bank^1)) return 0;
    STATE->published_epoch=epoch; STATE->published_mode=STATE->policy.mode;
    STATE->published_slot=STATE->requested_slot; STATE->published_crc=STATE->policy.crc;
    STATE->published_colour_bank=load(LIFE+9); STATE->published_gamma_bank=load(LIFE+8);
    STATE->published_grid=(load(LIFE+15) || STATE->policy.mode==INVALID || STATE->policy.mode==RESET)
        ? 0 : STATE->grid;
    STATE->published_native_only=STATE->native_only;
    put(&STATE->phase,PUBLISHED);
    return 1;
}

/* Discard is bookkeeping only. It does not restore software already
 * published; callers must never use it as a rollback of COLLECTING state. */
u32 nc_discard(u32 epoch) {
    u32 acquired=claim(CLAIM_DISCARD);
    if (!acquired) return 0;
    u32 previous=acquired-1;
    if (STATE->magic!=MAGIC || STATE->epoch!=epoch) {
        put(&STATE->phase,previous); return 0;
    }
    put(&STATE->phase,IDLE);
    return 1;
}

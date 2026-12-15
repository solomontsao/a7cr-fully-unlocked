/* Explicit immutable-package admission modes. This is not a producer hook. */
typedef unsigned char u8;
typedef unsigned int u32;
#define PACK ((const u8 *)0x112000u)
#define PACK_N 0x11280u
#define OLD ((const u8 *)0x110000u)
#define GRID_N 1215u
enum { INVALID=0, LEGACY=1, RESET=2, RESIDUAL_ONLY=3, NATIVE=4 };
struct nr_admission { u32 mode, slot, pack_crc, record, grid, route; };
static u32 rd(const u8 *p) {
    return p[0] | (u32)p[1]<<8 | (u32)p[2]<<16 | (u32)p[3]<<24;
}
static int zero(const u8 *p, u32 n) {
    while(n--) if (*p++) return 0;
    return 1;
}
static u32 fnv(const u8 *p, u32 n) {
    u32 h=2166136261u;
    while(n--) h=(h^*p++)*16777619u;
    return h;
}
static int old_valid(void) {
    u32 slot,i;
    if(rd(OLD)!=0x364c3741u || rd(OLD+4)!=0x10006u) return 0;
    for(slot=0;slot<6;slot++) {
        const u8 *grid=OLD+32+slot*GRID_N;
        if(rd(OLD+8+4*slot)!=fnv(grid,GRID_N)) return 0;
        for(i=0;i<GRID_N;i++) if(grid[i]>=64 && grid[i]<192) return 0;
    }
    return 1;
}
/* out is trusted caller-owned RAM. Slot is validated before all indexing.
 * PACK is fixed-address read-only data during production use; file mutations
 * by the AP do not update the already loaded CP image. */
__attribute__((used)) u32 nr_classify(struct nr_admission *out, u32 slot) {
    u32 i,mode;
    const u8 *grid;
    for(i=0;i<6;i++) ((volatile u32 *)out)[i]=0;
    if(slot>=6) return INVALID;
#if defined(NR_SD270)
    if(rd(PACK+8)!=4u || !((int (*)(void))(NR_VALIDATOR|1u))()) return INVALID;
#elif defined(NR_SD260)
    /* An empty pack is never permission to expose an old A7L6 mirror.
     * A deliberate reset is a full, checksummed RUN2 pack with empty slots. */
    if(rd(PACK+8)!=2u || !((int (*)(void))(NR_VALIDATOR|1u))()) return INVALID;
#else
    if(zero(PACK,PACK_N)) {
        if(!old_valid()) return INVALID;
        out->mode=LEGACY; out->slot=slot;
        out->grid=(u32)(OLD+32+slot*GRID_N);
        return LEGACY;
    }
    /* Revision 1 promised live basis equality. The absolute producer does
     * not provide that promise and must not silently reinterpret old v8. */
    if(rd(PACK+8)-2u>1u || !((int (*)(void))(NR_VALIDATOR|1u))()) return INVALID;
#endif
    grid=PACK+0xf400+slot*GRID_N;
#ifdef NR_SD270
    if (!(rd(PACK+16)&(1u<<slot)) && !zero(grid,GRID_N)) return INVALID;
    mode=rd(PACK+16)&(1u<<slot) ? NATIVE : RESET;
#else
    mode=rd(PACK+16)&(1u<<slot) ? NATIVE : zero(grid,GRID_N) ? RESET : RESIDUAL_ONLY;
#endif
    out->mode=mode; out->slot=slot; out->pack_crc=rd(PACK+64);
    if(mode!=RESET) out->grid=(u32)grid;
    if(mode==NATIVE) {
        out->record=(u32)(PACK+0x1000+slot*0x2600);
        out->route=(u32)(PACK+0x8a8+slot*8);
    }
    return mode;
}

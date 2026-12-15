/* Caller-owned native update transaction. No global marker or global token.
 *
 * Integration must call prepare while the owning native update is serialized,
 * keep request/token immutable until all four producers finish, then end it.
 * These functions alone do not establish that native scheduling contract.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed short s16;

#define PACK ((const u8 *)0x112000u)
#define PACK_N 0x11280u
#define REC_N 0x2600u
#define REC_AT 0x1000u
#define GRID_AT 0xf400u
#define GRID_N 1215u
#define GAMMA_AT 912u
#define BASIS_M 8976u
#define BASIS_C 9552u
#define TABLE ((const u8 *)0x1208220u)
#define ROUTES ((const u8 *)0x12087d0u)

struct nr_request { u32 owner, epoch, context, slot, parameter, domain; };
struct nr_token {
    u32 valid;
    struct nr_request request;
    u32 pack_crc, record, grid, route, seal;
};

#ifdef NR_IMMUTABLE
static const u8 profile_abi[32] = NR_PROFILE_ABI_BYTES;
#else
static const u8 abi[32] = NR_ABI_BYTES;
#endif
static const u8 absolute_abi[32] = NR_ABSOLUTE_ABI_BYTES;
#ifdef NR_SD270
static const u8 sd270_abi[32] = NR_SD270_ABI_BYTES;
#endif
static const u8 cp_hash[32] = NR_CP_BYTES;
static const u32 templates[3] = {0xe050c4u, 0xe05304u, 0xe062c4u};

static u32 rd(const u8 *p) {
    return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24;
}
static int equal(const u8 *a, const u8 *b, u32 n) {
    u32 d = 0;
    while (n--) d |= *a++ ^ *b++;
    return d == 0;
}
static int zero(const u8 *a, u32 n) {
    u32 d = 0;
    while (n--) d |= *a++;
    return d == 0;
}
static u32 fnv(const u8 *a, u32 n) {
    u32 h = 2166136261u;
    while (n--) h = (h ^ *a++) * 16777619u;
    return h;
}
static u32 crc32(const u8 *p, u32 n, u32 clear_at) {
    u32 crc = ~0u, i, b;
    for (i = 0; i < n; ++i) {
        crc ^= i >= clear_at && i - clear_at < 4 ? 0 : p[i];
        for (b = 0; b < 8; ++b) crc = crc >> 1 ^ (0xedb88320u & (0u - (crc & 1)));
    }
    return ~crc;
}
static int deltas_valid(const u8 *r) {
    const s16 *d = (const s16 *)r;
    const s16 *basis = (const s16 *)(r+BASIS_M);
    const s16 *cc = (const s16 *)(r+BASIS_C);
    u32 selector, plane, j;
    static const u8 off[6] = {1,2,3,5,6,7};
    for (selector = 0; selector < 16; ++selector) for (plane = 0; plane < 3; ++plane) {
        const s16 *v = d + (selector*3+plane)*9;
        for (j = 0; j < 9; j += 3) if ((int)v[j]+v[j+1]+v[j+2]) return 0;
        for (j = 0; j < 6; ++j) {
            int target = basis[plane*96+selector*6+j] - (int)v[off[j]];
            if (target < -32768 || target > 32767) return 0;
        }
    }
    for (plane = 0; plane < 3; ++plane) for (j = 0; j < 8; ++j) {
        int old = plane ? (s16)((int)cc[j]+cc[plane*8+j]) : cc[j];
        int target = old + d[432+plane*8+j];
        if (target < (j < 4 ? -32768 : 0) || target > (j < 4 ? 32767 : 1023)) return 0;
    }
    return 1;
}

/* Validate addresses before dereferencing any authored field. Native templates
 * and table/route bytes are always read from immutable pinned CP locations. */
#ifdef NR_IMMUTABLE
__attribute__((noinline,used)) int nr_validate_full(void) {
#else
__attribute__((used)) int nr_validate_pack(void) {
#endif
    const u8 *p = PACK;
    u32 mask, slot, c, j, version = rd(p+8);
    /* Only the immutable frame-linked runtime has the extended consumers.
     * The earlier mutable experiment retains its revision-1/2 validator. */
#if defined(NR_SD270)
    if (version != 4) return 0;
    const u8 *expected = sd270_abi;
#elif defined(NR_SD260)
    if (version != 2) return 0;
    const u8 *expected = absolute_abi;
#elif defined(NR_IMMUTABLE)
    if (version != 2 && version != 3) return 0;
    const u8 *expected = version == 2 ? absolute_abi : profile_abi;
#else
    if (version != 1 && version != 2) return 0;
    const u8 *expected = version == 1 ? abi : absolute_abi;
#endif
    if (!equal(p, (const u8 *)"A7NRRUN", 7) || p[7] != '0' + version || rd(p+12) != PACK_N ||
        rd(p+20) != 6 || rd(p+24) != REC_N || rd(p+28) ||
        !equal(p+32, expected, 32) || !equal(p+80, cp_hash, 32) ||
        !zero(p+72, 8) || !zero(p+140, 116)) return 0;
    mask = rd(p+16);
    if (mask & ~63u || rd(p+112) != 0x112100u || rd(p+116) != 52 ||
        rd(p+120) != 64 || rd(p+124) != 0x112800u ||
        rd(p+128) != 0x1128a8u || rd(p+132) != 0x113000u || rd(p+136) != 0x121400u ||
        !equal(p+0x100, TABLE, 1456) || !equal(p+0x800, ROUTES, 168) ||
        !zero(p+0x8d8, 40) || !zero(p+0x960, 0x6a0) ||
        !zero(p+GRID_AT+6*GRID_N, PACK_N-GRID_AT-6*GRID_N)) return 0;
    for (slot = 0; slot < 6; ++slot) {
        const u8 *r = p + REC_AT + slot*REC_N;
        const u8 *g = p + GRID_AT + slot*GRID_N;
        const u8 *d = p + 0x900 + slot*16;
        if (rd(d) != (u32)g || rd(d+4) != (u32)r || rd(d+8) != fnv(r,REC_N) ||
            rd(d+12) != fnv(g,GRID_N) || rd(p+0x8a8+slot*8) != 52+slot*2 ||
            rd(p+0x8ac+slot*8) != 53+slot*2 || !zero(r+9616, REC_N-9616)) return 0;
        for (j = 0; j < GRID_N; ++j) if (g[j] >= 64 && g[j] < 192) return 0;
        for (c = 0; c < 14; ++c)
            if (rd(p+0x100+52*28+slot*56+c*4) != (u32)(r+GAMMA_AT+c*576)) return 0;
        if (!(mask & (1u << slot))) {
            if (!zero(r, REC_N)) return 0;
#ifdef NR_SD270
            /* Revision 4 has only a complete recipe or an explicit reset.
             * A residual with no native record is not a partial recipe. */
            if (!zero(g, GRID_N)) return 0;
#endif
            continue;
        }
        if (!deltas_valid(r)) return 0;
        for (c = 0; c < 14; ++c) {
            const u8 *gamma = r+GAMMA_AT+c*576;
            const u8 *original = (const u8 *)templates[c < 6 ? 0 : c < 13 ? 1 : 2];
            u32 old = 0;
            if (rd(gamma) || !equal(gamma+516,original+516,28) ||
                !equal(gamma+548,original+548,28)) return 0;
            for (j = 0; j < 129; ++j) {
                u32 y = rd(gamma+j*4);
                if (y < old || y > 0x3ffffu) return 0;
                old = y;
            }
            if (rd(gamma+544) != old) return 0;
        }
    }
    return rd(p+68) == crc32(TABLE, 1456, ~0u) &&
           rd(p+64) == crc32(PACK, PACK_N, 64);
}

#ifdef NR_IMMUTABLE
/* Only the linked, read-only pack variant may use this per-boot receipt.
 * The legacy API accepts mutable probe inputs and has no cache. Never cache
 * a negative verdict, mutable native references or a live admission. A new
 * CP load zeroes both words together with the rest of the ticket window. */
__attribute__((used)) int nr_validate_pack(void) {
    volatile u32 *receipt=(volatile u32 *)0x111f80u;
#if defined(NR_SD270)
    if (rd(PACK+8)!=4u) return 0;
#elif defined(NR_SD260)
    /* Check the revision even on the immutable-pack receipt fast path. */
    if (rd(PACK+8)!=2u) return 0;
#else
    if (rd(PACK+8)-2u>1u) return 0;
#endif
    if (__atomic_load_n(receipt,__ATOMIC_ACQUIRE)!=0x3256524eu
        || receipt[1]!=rd(PACK+64)) {
        if (!nr_validate_full()) return 0;
        receipt[1]=rd(PACK+64);
        __atomic_store_n(receipt,0x3256524eu,__ATOMIC_RELEASE);
        return 1;
    }
    /* These tables live outside the immutable pack pages. Recheck every
     * external dependency of the full verifier, including template tails. */
    if (!equal(PACK+0x100,TABLE,1456) || !equal(PACK+0x800,ROUTES,168)) return 0;
    for (u32 slot=0;slot<6;++slot) {
        if (!(rd(PACK+16)&(1u<<slot))) continue;
        const u8 *base=PACK+REC_AT+slot*REC_N+GAMMA_AT;
        /* All curves of a given template were proved equal in the full
         * validation. Their immutable representatives are 0, 6 and 13. */
        for (u32 j=0;j<3;++j) {
            const u8 *curve=base+(j==0 ? 0u : j==1 ? 6u : 13u)*576;
            const u8 *original=(const u8 *)templates[j];
            if (!equal(curve+516,original+516,28) ||
                !equal(curve+548,original+548,28)) return 0;
        }
        break;
    }
    return 1;
}
#else
/* Original 7512AA uses a 768-byte matrix bank stride, with 576 literal basis
 * bytes. Compact banks >=32 are outside this explicit 16-selector ABI.
 * Primary CC1's context-dependent override must reject secondary CC1 and all
 * other custom components together, even if its selected bank happens to fit. */
static int basis_matches(const struct nr_request *q, const u8 *record) {
    const u8 *m = (const u8 *)0x1794e60u;
    const u8 *c = (const u8 *)0x1792960u;
    const u8 *root;
    u32 bank = m[0x196], chroma = c[0x1200];
    if (!q->context || q->context & 3u) return 0;
    root = *(const u8 * const *)q->context;
    if (!root) return 0;
    if (bank > 55) bank = 0;
    if (chroma > 39) chroma = 0;
    if (bank >= 32 || (root[3] && (*(const u8 *)0x1794961u & 1) &&
        rd(root+0x1e0) && root[0x6b] == 2)) return 0;
    return equal(m+0x1e0+bank*768, record+BASIS_M, 576) &&
           equal(c+0x1250+chroma*64, record+BASIS_C, 64);
}

__attribute__((used)) void nr_end(struct nr_token *t) {
    u32 *p = (u32 *)t, n;
    for (n = 0; n < sizeof(*t)/4; ++n) p[n] = 0;
}

/* Return 1 iff one complete recipe + residual is eligible. Every error erases
 * the caller's previous token, so a legacy/reset package cannot retain it. */
__attribute__((used)) int nr_prepare(struct nr_token *t, const struct nr_request *q) {
    const u8 *r;
    u32 i;
    nr_end(t);
    if (!q->owner || !q->epoch || q->slot >= 6 || q->parameter || q->domain > 1 ||
        rd(PACK+8) != 1 || !nr_validate_pack() || !(rd(PACK+16) & (1u << q->slot))) return 0;
    r = PACK + REC_AT + q->slot*REC_N;
    if (!basis_matches(q, r)) return 0;
    /* Volatile word stores prohibit backend memcpy lowering to NEON. Native
     * callers must not acquire a new floating-point register dependency. */
    for (i = 0; i < sizeof(*q)/4; ++i)
        ((volatile u32 *)&t->request)[i] = ((const u32 *)q)[i];
    t->pack_crc = rd(PACK+64);
    t->record = (u32)r;
    t->grid = (u32)(PACK+GRID_AT+q->slot*GRID_N);
    t->route = (u32)(PACK+0x8a8+q->slot*8);
    t->seal = fnv((const u8 *)&t->request, 40);
    t->valid = 0x314b544eu;
    return 1;
}

/* component 0=matrix, 1=CC1, 2=Gamma route, 3=residual grid. No component
 * accepts a marker alone, or a request from another owner/epoch/context.
 * Any rejected use revokes this transaction until prepare succeeds again.
 * Rechecking live basis can stop later writes, but cannot undo earlier native
 * output. Production integration still requires one serialized, prechecked
 * update and a joint commit/restore boundary across all four components. */
__attribute__((used)) u32 nr_component(struct nr_token *t,
                                      const struct nr_request *q, u32 component) {
    if (component > 3 || t->valid != 0x314b544eu ||
        !equal((const u8 *)&t->request, (const u8 *)q, sizeof(*q)) ||
        t->seal != fnv((const u8 *)&t->request, 40) || t->pack_crc != rd(PACK+64) ||
        !basis_matches(q, (const u8 *)t->record)) {
        nr_end(t);
        return 0;
    }
    return component < 2 ? t->record : component == 2 ? t->route : t->grid;
}
#endif

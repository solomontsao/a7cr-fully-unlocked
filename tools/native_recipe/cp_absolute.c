/* Absolute post-processing of actual native consumer results.
 *
 * The wrapper executes the native body once. CC1 captures that body's real
 * 7515DA adjustment output in owned stack storage. No live matrix/chroma
 * coefficient bank is read here. The binding and record are caller-owned and
 * must remain immutable for this invocation; result/backup are owned outputs.
 * This is a component, not a producer, pack validator or commit mechanism.
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

struct binding {
    const u8 *record;                 /* existing 9728-byte compiled record */
    const u16 *secondary_tail;         /* private 32-byte domain 0/1 snapshot */
    volatile u32 *result;              /* one caller-owned word per invocation */
    volatile u16 *native_backup;       /* optional exact native output backup */
};
struct capture {
    u16 adjustment[8];                /* actual 7515DA result, not a second call */
    u32 primary_override;
};
_Static_assert(sizeof(struct binding) == 16, "binding ABI");
_Static_assert(sizeof(struct capture) == 20, "capture ABI");
_Static_assert(sizeof(u32) == 4, "32-bit ARM word ABI");
enum { PENDING = 0, APPLIED = 1, NATIVE_PARAMETER = 2, NATIVE_DOMAIN = 3,
       NATIVE_OVERRIDE = 4, INVALID_BINDING = 5, NATIVE_ONLY = 6, MODE_CONFLICT = 7 };

/* One producer generation may call a stage more than once. A failed call
 * cannot be erased by a later success, including concurrently finishing calls.
 * Candidate and native-recovery calls must use separate result words/epochs. */
static void result(volatile u32 *word, u32 value) {
    u32 previous = __atomic_load_n(word, __ATOMIC_ACQUIRE);
    for (;;) {
        if ((previous >= NATIVE_PARAMETER && previous <= INVALID_BINDING) || previous == MODE_CONFLICT) return;
        u32 next = value;
        if (previous != PENDING && previous != value
                && (value == APPLIED || value == NATIVE_ONLY)) next = MODE_CONFLICT;
        if (__atomic_compare_exchange_n(word, &previous, next, 1, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
    }
}

static u16 get16(const u8 *p) { return *(const u16 *)p; }

void nr_absolute_finish(u32 stage, const u32 *args, const struct binding *b,
                        const struct capture *captured) {
    if (!b || !b->result || ((u32)b->result & 3)) return;
    if (stage < 1 || stage > 3) { result(b->result, INVALID_BINDING); return; }
    volatile u16 *out = (volatile u16 *)args[0];
    u32 count = stage == 1 ? 27 : stage == 2 ? 24 : 16;
    if (b->native_backup) {
        for (u32 i = 0; i < count; ++i) b->native_backup[i] = out[i];
    }
    u32 parameter = stage == 1 ? args[3] : args[1];
    if (!b->record) {
        if (stage != 1 && (parameter == 53 || parameter > 56)) result(b->result, NATIVE_PARAMETER);
        else if (stage == 3 && args[2] > 1) result(b->result, NATIVE_DOMAIN);
        else result(b->result, NATIVE_ONLY);
        return;
    }
    if (parameter != 0) {
        result(b->result, NATIVE_PARAMETER); return;
    }
    if (stage == 3 && args[2] > 1) {
        result(b->result, NATIVE_DOMAIN); return;
    }
    if (stage == 2 && captured->primary_override) {
        result(b->result, NATIVE_OVERRIDE); return;
    }
    if (((u32)b->record & 3)
            || (stage == 3 && (!b->secondary_tail || ((u32)b->secondary_tail & 1)))) {
        result(b->result, INVALID_BINDING); return;
    }
    const u8 *record = b->record;
    if (stage == 1) {
        u32 selector = args[1] <= 15 ? args[1] : 0;
        /* Native row sums cancel its bank coefficients modulo 16 bits, even
         * when a bank event changes those coefficients during the native call.
         * 7512AA snapshots one set of three dynamic sums for all planes. */
        u16 s0 = out[0] + out[1] + out[2];
        u16 s1 = out[3] + out[4] + out[5];
        u16 s2 = out[6] + out[7] + out[8];
        for (u32 plane = 0; plane < 3; ++plane) {
            const u8 *basis = record + NR_MATRIX_BASIS + plane * 192 + selector * 12;
            const u8 *delta = record + selector * 54 + plane * 18;
            u16 a = get16(basis) - get16(delta + 2);
            u16 b0 = get16(basis + 2) - get16(delta + 4);
            u16 c = get16(basis + 4) - get16(delta + 6);
            u16 d = get16(basis + 6) - get16(delta + 10);
            u16 e = get16(basis + 8) - get16(delta + 12);
            u16 f = get16(basis + 10) - get16(delta + 14);
            volatile u16 *p = out + plane * 9;
            p[0] = s0 + a + b0; p[1] = -a; p[2] = -b0;
            p[3] = -c; p[4] = s1 + c + d; p[5] = -d;
            p[6] = -e; p[7] = -f; p[8] = s2 + e + f;
        }
    } else {
        u32 planes = stage == 2 ? 3 : 1;
        for (u32 plane = 0; plane < planes; ++plane) {
            for (u32 channel = 0; channel < 8; ++channel) {
                u32 value = get16(record + NR_CC1_BASIS + channel * 2);
                if (plane) value += get16(record + NR_CC1_BASIS + plane * 16 + channel * 2);
                value += get16(record + NR_CC1_DELTA + plane * 16 + channel * 2);
                out[plane * 8 + channel] = value + captured->adjustment[channel];
            }
        }
        if (stage == 3) {
            for (u32 i = 0; i < 8; ++i) out[8 + i] = b->secondary_tail[args[2] * 8 + i];
        }
    }
    result(b->result, APPLIED);
}

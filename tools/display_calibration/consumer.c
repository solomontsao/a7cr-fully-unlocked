/* Independently implemented ordinary display compensation for A7CR research.
 * No device protocol, updater, authentication, signing or deployment code.
 * Configuration is fixed in the candidate image.  Native input buffers remain
 * untouched; all non-panel logical slots retain their native values.
 */
#include <stdint.h>

#define DC_CONFIG_ADDRESS 0x0010b000u
#define DC_STATE_ADDRESS  0x0010c800u
#define DC_CHANNEL_TABLE  0x01a7d5b8u
#define DC_CONFIG_MAGIC   0x314c4344u /* DCL1 */
#define DC_STATE_MAGIC    0x31534344u /* DCS1 */
#define DC_PANEL_SLOT 0u
#define DC_DISPLAY_CHANNEL 1u
#define DC_POINTS 2048u

typedef struct {
    uint32_t magic, version, bytes, enabled;
    uint32_t panel_slot, points, reserved0, reserved1;
    uint32_t gains[3];
    int32_t matrix[9];
    uint16_t curve[DC_POINTS];
} dc_config;

typedef struct {
    uint32_t magic, active, generation;
    uint16_t matrix[12];
    uint16_t gamma[147];
    uint8_t gains[3];
    uint8_t reserved[3];
} dc_state;

_Static_assert(sizeof(dc_config) == 4176, "fixed display configuration ABI");
_Static_assert(sizeof(dc_state) == 336, "fixed display state ABI");

typedef void (*matrix_consumer)(const uint16_t *, uint32_t);
typedef void (*gain_consumer)(uint32_t, uint32_t, uint32_t, uint32_t);
typedef uint32_t (*gain_getter)(uint8_t *, uint8_t *, uint8_t *, uint32_t);
typedef uint32_t (*slot_reader)(uint32_t);

static const dc_config *config(void) { return (const dc_config *)DC_CONFIG_ADDRESS; }
static volatile dc_state *state(void) {
    volatile dc_state *s = (volatile dc_state *)DC_STATE_ADDRESS;
    if (s->magic != DC_STATE_MAGIC) {
        s->active = 0;
        s->generation = 0;
        s->magic = DC_STATE_MAGIC;
    }
    return s;
}
static void native_matrix(const uint16_t *p, uint32_t channel) {
    ((matrix_consumer)0x00be6cb1u)(p, channel);
}
static void native_gamma(const uint16_t *p, uint32_t channel) {
    ((matrix_consumer)0x00be7565u)(p, channel);
}
static void native_gain(uint32_t r, uint32_t g, uint32_t b, uint32_t channel) {
    ((gain_consumer)0x00be7413u)(r, g, b, channel);
}
static uint32_t native_get_gain(uint8_t *r, uint8_t *g, uint8_t *b, uint32_t slot) {
    return ((gain_getter)0x00bcea71u)(r, g, b, slot);
}

static int enabled(void) {
    const dc_config *c = config();
    return c->magic == DC_CONFIG_MAGIC && c->version == 1 && c->bytes == sizeof(*c)
        && c->enabled == 1 && c->panel_slot == DC_PANEL_SLOT && c->points == DC_POINTS
        && c->reserved0 == 0 && c->reserved1 == 0;
}

/* Restore every previously modified stage, including a gain-only transition.
 * This uses the normal native consumers; it never reads or writes a device
 * interface.  Mark inactive before invoking them to avoid stale ownership.
 */
void dc_restore(void) {
    volatile dc_state *s = state();
    if (s->active != 1) return;
    s->active = 0;
    native_matrix((const uint16_t *)s->matrix, DC_DISPLAY_CHANNEL);
    native_gamma((const uint16_t *)s->gamma, DC_DISPLAY_CHANNEL);
    native_gain(s->gains[0], s->gains[1], s->gains[2], DC_DISPLAY_CHANNEL);
    s->generation++;
}

static int selected(uint32_t slot, uint32_t channel) {
    if (!enabled()) {
        dc_restore();
        return 0;
    }
    if (channel != DC_DISPLAY_CHANNEL) {
        /* A panel remap must release its previous display-engine ownership. */
        if (slot == DC_PANEL_SLOT) dc_restore();
        return 0;
    }
    if (slot != DC_PANEL_SLOT) {
        dc_restore();
        return 0;
    }
    if (((slot_reader)0x00bc9eb3u)(slot) != 1u) {
        dc_restore();
        return 0;
    }
    return 1;
}

static int32_t signed_coefficient(uint16_t value) {
    uint32_t code = value & 1023u;
    return code >= 512u ? (int32_t)code - 1024 : (int32_t)code;
}
static int32_t round_q16(int32_t value) {
    return value < 0 ? -(int32_t)(((uint32_t)(-value) + 32768u) >> 16)
                     : (int32_t)(((uint32_t)value + 32768u) >> 16);
}

/* Called at the existing Matrix2 upload, with a fresh native Gamma buffer.
 * The assembly entry obtains the already-live logical slot and stack-relative
 * Gamma pointer.  Native caller buffers stay unchanged, including all offsets.
 */
void dc_matrix(const uint16_t *matrix, uint32_t channel, uint32_t slot,
               const uint16_t *gamma) {
    uint16_t result[12];
    volatile dc_state *s = state();
    const dc_config *c = config();
    if (!selected(slot, channel)) {
        native_matrix(matrix, channel);
        return;
    }
    /* Header and coefficient bounds protect all 32-bit arithmetic. */
    for (uint32_t i = 0; i < 3; i++) if (c->gains[i] > 65536u) goto fallback;
    for (uint32_t i = 0; i < 9; i++) if (c->matrix[i] < -262144 || c->matrix[i] > 262144) goto fallback;
    for (uint32_t row = 0; row < 3; row++) {
        for (uint32_t col = 0; col < 3; col++) {
            int32_t sum = 0;
            for (uint32_t k = 0; k < 3; k++)
                sum += signed_coefficient(matrix[row * 3 + k]) * c->matrix[k * 3 + col];
            int32_t value = round_q16(sum);
            if (value < -512 || value > 511) goto fallback;
            result[row * 3 + col] = (uint16_t)value;
        }
    }
    for (uint32_t i = 0; i < 147; i++)
        if (gamma[i] > 2047u || c->curve[gamma[i]] > 2047u) goto fallback;
    for (uint32_t i = 9; i < 12; i++) result[i] = matrix[i];
    /* Original gain getter only reads native state and writes these bytes. */
    uint8_t r, g, b;
    native_get_gain(&r, &g, &b, slot);
    for (uint32_t i = 0; i < 12; i++) s->matrix[i] = matrix[i];
    for (uint32_t i = 0; i < 147; i++) s->gamma[i] = gamma[i];
    s->gains[0] = r; s->gains[1] = g; s->gains[2] = b;
    s->generation++;
    s->active = 1;
    native_matrix(result, channel);
    return;
fallback:
    dc_restore();
    native_matrix(matrix, channel);
}

/* The actual Gamma upload is separately guarded.  A late Gamma call after
 * another output has taken the same channel cannot reapply stale adjustment.
 */
void dc_gamma(const uint16_t *gamma, uint32_t channel, uint32_t slot) {
    volatile dc_state *s = state();
    if (!selected(slot, channel) || s->active != 1) {
        native_gamma(gamma, channel);
        return;
    }
    uint16_t result[147];
    const dc_config *c = config();
    for (uint32_t i = 0; i < 147; i++) {
        if (gamma[i] > 2047u || c->curve[gamma[i]] > 2047u) {
            dc_restore();
            native_gamma(gamma, channel);
            return;
        }
        result[i] = c->curve[gamma[i]];
    }
    for (uint32_t i = 0; i < 147; i++) s->gamma[i] = gamma[i];
    native_gamma(result, channel);
}

/* Adjust only the native upload arguments.  The original getter, its stack
 * outputs and subsequent native state bookkeeping all retain native values.
 * The entry adapter obtains the caller's live logical slot in r4.
 */
void dc_rgb(uint32_t r, uint32_t g, uint32_t b, uint32_t channel, uint32_t slot) {
    volatile dc_state *s = state();
    if (slot >= 5u || !selected(slot, channel) || s->active != 1) goto native;
    const dc_config *c = config();
    if (c->gains[0] > 65536u || c->gains[1] > 65536u || c->gains[2] > 65536u) {
        dc_restore();
        goto native;
    }
    s->gains[0] = (uint8_t)r; s->gains[1] = (uint8_t)g; s->gains[2] = (uint8_t)b;
    r = (r * c->gains[0] + 32768u) >> 16;
    g = (g * c->gains[1] + 32768u) >> 16;
    b = (b * c->gains[2] + 32768u) >> 16;
native:
    native_gain(r, g, b, channel);
}

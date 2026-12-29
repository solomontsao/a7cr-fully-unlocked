/* a7apwrite_logic.h — round7 Stage2 AP writer worker: pure logic layer.
 *
 * Included by:
 *   1. a7apwrite.c        — the aarch64 camera-side payload (bare syscalls)
 *   2. tests/host_test.c  — host x86_64 unit test (POSIX shim)
 *   3. tests/a7ap_host_shim.c
 *
 * No syscalls / libc / stdio here: constants, structs and static inline pure
 * functions only.
 *
 * WHAT THIS WORKER IS
 * -------------------
 * The G1 worker (round3/g1/g1write.c) was hard-coded to one 18 MB target
 * (/cp/cpapp-b.bin) and could only rewrite equal-length sparse windows.
 * Stage2 needs to touch THREE files of nflasha15 (mounted at /usr on the
 * camera), two of which CHANGE LENGTH:
 *
 *   target 0: /usr/lib/appFw.so                               (99,960,744 B, size unchanged)
 *   target 1: /usr/share/app/string_english_f.uxc        (V4: 145,660 -> 146,472 B)
 *   target 2: /usr/share/app/string_simplifiedchinese_f.uxc (V4: 125,912 -> 126,640 B)
 *                                                             (138,300 -> 139,188 B)
 *
 * Request / result paths:
 *   /tmp/jiritsu/a7cr.s2.request  — magic "A7S2W001"
 *   /tmp/jiritsu/a7cr.s2.result   — magic "A7S2R001", exactly 256 B
 *   /tmp/jiritsu/libJit.so        — self (self-deleted, best effort)
 *
 * CONTRACT v1 (little-endian, byte offsets below are in the raw blob)
 * ------------------------------------------------------------------
 * Header = 128 B:
 *   0   char[8] magic "A7S2W001"
 *   8   u32 version = 1
 *   12  u32 mode        0 = verify only (before checks + hashes; no write)
 *                       1 = write (before checks -> resize? -> pwrite after ->
 *                                   fsync -> per-window readback -> whole sha ->
 *                                   on ANY failure: rollback)
 *   16  u32 target_id   0 = appFw, 1 = uxc_en, 2 = uxc_zh (whitelist table in
 *                       a7apwrite.c; the request cannot name any other path)
 *   20  u32 flags       bit0 = A7AP_FLAG_ZERO_CHANGE
 *   24  u32 window_count           1..64
 *   28  u32 total_before_bytes     sum(before_len)
 *   32  u32 total_after_bytes      sum(after_len)
 *   36  u32 reserved0 = 0
 *   40  u64 file_size_before       exact size before (fstat gate)
 *   48  u64 file_size_after        exact size after   (may differ; grow/shrink)
 *   56  u32 body_fnv1a32           FNV-1a over raw[128:]
 *   60  u32 reserved1 = 0
 *   64  u8[32] expect_before_sha256
 *   96  u8[32] expect_after_sha256
 *  128  end of header
 *
 * Window table (window_count x 16 B) at 128:
 *   +0  u64 offset          file offset (same coordinate space in both images;
 *                           our UXC edits only touch offsets < before_size and
 *                           append at exactly before_size, so this is enough)
 *   +8  u32 before_len      bytes of `before` at offset (0 allowed: append-only)
 *   +12 u32 after_len       bytes of `after`  at offset (0 allowed: truncated)
 *
 * Then: before_blob (total_before_bytes), after_blob (total_after_bytes), in
 * window order (concatenated before_len / after_len).
 *
 * Validation invariants:
 *   - offset+before_len <= file_size_before ; offset+after_len <= file_size_after
 *   - before ranges pairwise disjoint; after ranges pairwise disjoint
 *   - if file_size_after > file_size_before: after ranges must cover the whole
 *     [file_size_before, file_size_after) growth area (its pre-write content is
 *     unknown, so the request must supply every byte)
 *   - if file_size_after < file_size_before: before ranges must cover the whole
 *     [file_size_after, file_size_before) area (rollback needs those bytes)
 *   - ZERO_CHANGE: file_size_after == file_size_before, expect_after == expect_before,
 *     every window before_len == after_len and before bytes == after bytes
 *   - request length <= 65517 B (the cmd16 single-packet host limit); the
 *     worker's own buffer is 65536 B and rejects anything >= cap
 *
 * Semantics after the before gates pass (mode=1):
 *   a. if file_size_after != file_size_before: ftruncate(fd, file_size_after)
 *      (grow: before writing; shrink: after writing the in-range windows)
 *   b. for every window with after_len>0: pwrite64(after) ; fsync
 *   c. fstat: same inode, st_size == file_size_after
 *   d. per-window pread64 == after bytes
 *   e. whole-file sha256 == expect_after_sha (and == before sha for ZERO_CHANGE)
 *   f. on ANY failure after the file was touched: restore every before window,
 *      ftruncate(fd, file_size_before), fsync, per-window before readback,
 *      whole-file sha256 == before sha (the before hash recorded at step 3).
 *      `rollback_status` is 0 only if ALL of that verified.
 *
 * Result = 256 B, magic "A7S2R001".  `after_sha` is the whole-file sha at the
 * END of the operation: on success == expect_after; after a verified rollback
 * == before sha; otherwise whatever was last hashed.
 */
#ifndef A7APWRITE_LOGIC_H
#define A7APWRITE_LOGIC_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef long long i64;

/* ------------------------------------------------------------------ sizes */
#define A7AP_HDR_SIZE 128u
#define A7AP_ENTRY_SIZE 16u
#define A7AP_RES_SIZE 256u
#define A7AP_MAX_WINDOWS 64u
#define A7AP_MAX_WINDOW_LEN 65536u
#define A7AP_MAX_TOTAL_BYTES 65536u
#define A7AP_REQ_BUF_CAP 65536u
#define A7AP_MAX_FILE_SIZE 268435456ull /* 256 MiB sanity bound (appFw ~100 MB) */
#define A7AP_MAX_REQUEST_HOST 65517u    /* cmd16 data cap: 65520 - 3 prefix bytes */

/* target ids (the ONLY three data paths the worker can ever open) */
#define A7AP_TARGET_APPFW 0u
#define A7AP_TARGET_UXC_EN 1u
#define A7AP_TARGET_UXC_ZH 2u
#define A7AP_TARGET_COUNT 3u

/* request modes */
#define A7AP_MODE_VERIFY_ONLY 0u
#define A7AP_MODE_WRITE 1u

/* request flags */
#define A7AP_FLAG_ZERO_CHANGE 1u
#define A7AP_FLAG_KNOWN_MASK 1u

/* --------------------------------------------------- request header layout */
#define A7AP_REQ_OFF_MAGIC 0u
#define A7AP_REQ_OFF_VERSION 8u
#define A7AP_REQ_OFF_MODE 12u
#define A7AP_REQ_OFF_TARGET 16u
#define A7AP_REQ_OFF_FLAGS 20u
#define A7AP_REQ_OFF_WINDOW_COUNT 24u
#define A7AP_REQ_OFF_TOTAL_BEFORE 28u
#define A7AP_REQ_OFF_TOTAL_AFTER 32u
#define A7AP_REQ_OFF_RESERVED0 36u
#define A7AP_REQ_OFF_FILE_SIZE_BEFORE 40u
#define A7AP_REQ_OFF_FILE_SIZE_AFTER 48u
#define A7AP_REQ_OFF_BODY_FNV 56u
#define A7AP_REQ_OFF_RESERVED1 60u
#define A7AP_REQ_OFF_EXPECT_BEFORE 64u
#define A7AP_REQ_OFF_EXPECT_AFTER 96u

/* -------------------------------------------------------- result layout */
#define A7AP_RES_OFF_MAGIC 0u
#define A7AP_RES_OFF_VERSION 8u
#define A7AP_RES_OFF_PHASE 12u
#define A7AP_RES_OFF_STATUS 16u
#define A7AP_RES_OFF_MODE 20u
#define A7AP_RES_OFF_TARGET 24u
#define A7AP_RES_OFF_FLAGS 28u
#define A7AP_RES_OFF_WINDOW_COUNT 32u
#define A7AP_RES_OFF_WINDOW_BEFORE_BYTES 36u
#define A7AP_RES_OFF_WINDOW_AFTER_BYTES 40u
#define A7AP_RES_OFF_WRITES 44u
#define A7AP_RES_OFF_READBACK_WINDOWS 48u
#define A7AP_RES_OFF_READBACK_BYTES 52u
#define A7AP_RES_OFF_ROLLBACK_STATUS 56u
#define A7AP_RES_OFF_ROLLBACK_WINDOWS 60u
#define A7AP_RES_OFF_ERRNO 64u
#define A7AP_RES_OFF_REQUEST_BYTES 68u
#define A7AP_RES_OFF_FILE_SIZE_BEFORE 72u
#define A7AP_RES_OFF_FILE_SIZE_AFTER 80u
#define A7AP_RES_OFF_INODE 88u
#define A7AP_RES_OFF_EUID 96u
#define A7AP_RES_OFF_PID 104u
#define A7AP_RES_OFF_ZERO_CHANGE 112u
#define A7AP_RES_OFF_CLEANUP_STATUS 116u
#define A7AP_RES_OFF_ST_BLOCKS_AFTER 120u
#define A7AP_RES_OFF_BEFORE_SHA 128u
#define A7AP_RES_OFF_AFTER_SHA 160u
#define A7AP_RES_OFF_EXPECT_BEFORE 192u
#define A7AP_RES_OFF_EXPECT_AFTER 224u

/* phase = last step attempted/completed (informational) */
#define A7AP_PHASE_START 0u
#define A7AP_PHASE_REQ_READ 1u
#define A7AP_PHASE_FILE_OPEN 2u
#define A7AP_PHASE_BEFORE_SHA 3u
#define A7AP_PHASE_BEFORE_WINDOWS 4u
#define A7AP_PHASE_WRITE 5u
#define A7AP_PHASE_FSYNC 6u
#define A7AP_PHASE_READBACK 7u
#define A7AP_PHASE_AFTER_SHA 8u
#define A7AP_PHASE_ROLLBACK 9u
#define A7AP_PHASE_DONE 10u
/* stage2-remount additions (see a7apwrite_remount.h) */
#define A7AP_PHASE_REMOUNT_RW 11u
#define A7AP_PHASE_REMOUNT_RO 12u

/* status codes (0 = OK; result.status) */
#define A7AP_ST_OK 0u
#define A7AP_ST_ERR_REQ_READ 1u
#define A7AP_ST_ERR_MAGIC 2u
#define A7AP_ST_ERR_VERSION 3u
#define A7AP_ST_ERR_PARAM 4u
#define A7AP_ST_ERR_ZERO_CHANGE 5u
#define A7AP_ST_ERR_OPEN 6u
#define A7AP_ST_ERR_STAT 7u
#define A7AP_ST_ERR_FILE_SIZE 8u
#define A7AP_ST_ERR_BEFORE_SHA 9u
#define A7AP_ST_ERR_WINDOW_BEFORE 10u
#define A7AP_ST_ERR_PREAD 11u
#define A7AP_ST_ERR_PWRITE 12u
#define A7AP_ST_ERR_FSYNC 13u
#define A7AP_ST_ERR_WINDOW_READBACK 14u
#define A7AP_ST_ERR_AFTER_SHA 15u
#define A7AP_ST_ERR_INODE 16u
#define A7AP_ST_ERR_ROLLBACK 17u
#define A7AP_ST_ERR_EUID 18u
#define A7AP_ST_ERR_TARGET 19u  /* target_id not in the 3-path whitelist */
#define A7AP_ST_ERR_TRUNCATE 20u
#define A7AP_ST_ERR_SIZE_AFTER 21u
/* stage2-remount: /usr ro->rw remount failed (no target file was opened), or
 * the write finished but /usr could not be remounted back to ro. */
#define A7AP_ST_ERR_REMOUNT_RW 22u
#define A7AP_ST_ERR_REMOUNT_RO 23u

/* modest errno constants we explicitly recognise (Linux asm-generic) */
#define A7AP_EINTR 4L
#define A7AP_ENOENT 2L

/* --------------------------------------------------------- little-endian */
static inline u32 a7ap_ld32(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}
static inline u64 a7ap_ld64(const u8 *p) {
    return (u64)a7ap_ld32(p) | ((u64)a7ap_ld32(p + 4) << 32);
}
static inline void a7ap_st32(u8 *p, u32 v) {
    p[0] = (u8)(v & 0xFFu);
    p[1] = (u8)((v >> 8) & 0xFFu);
    p[2] = (u8)((v >> 16) & 0xFFu);
    p[3] = (u8)((v >> 24) & 0xFFu);
}
static inline void a7ap_st64(u8 *p, u64 v) {
    a7ap_st32(p, (u32)(v & 0xFFFFFFFFu));
    a7ap_st32(p + 4, (u32)((v >> 32) & 0xFFFFFFFFu));
}

static inline int a7ap_same(const u8 *a, const u8 *b, u32 n) {
    u32 i;
    for (i = 0; i < n; i++) {
        if (a[i] != b[i]) return 0;
    }
    return 1;
}

/* aarch64 Linux struct stat (128 B) — same layout the Studio installer and
 * g1write use.  Only st_mode / st_ino / st_size / st_blocks are read. */
struct a7ap_stat {
    u64 st_dev;
    u64 st_ino;
    u32 st_mode;
    u32 st_nlink;
    u32 st_uid;
    u32 st_gid;
    u64 st_rdev;
    u64 pad1;
    i64 st_size;
    u32 st_blksize;
    u32 pad2;
    u64 st_blocks;
    u64 unused[7];
};

static inline u32 a7ap_fnv1a32(const u8 *p, u32 n) {
    u32 h = 2166136261u;
    u32 i;
    for (i = 0; i < n; i++) {
        h ^= (u32)p[i];
        h *= 16777619u;
    }
    return h;
}

/* ------------------------------------------------------- parsed request */
struct a7ap_request {
    const u8 *raw;
    u32 raw_len;
    u32 mode;
    u32 target_id;
    u32 flags;
    u32 window_count;
    u32 total_before;
    u32 total_after;
    u64 file_size_before;
    u64 file_size_after;
    u32 table_off;   /* == A7AP_HDR_SIZE */
    u32 before_off;  /* == 128 + 16*N */
    u32 after_off;   /* == before_off + total_before */
};

static inline u64 a7ap_win_offset(const struct a7ap_request *r, u32 i) {
    return a7ap_ld64(r->raw + r->table_off + i * A7AP_ENTRY_SIZE);
}
static inline u32 a7ap_win_before_len(const struct a7ap_request *r, u32 i) {
    return a7ap_ld32(r->raw + r->table_off + i * A7AP_ENTRY_SIZE + 8u);
}
static inline u32 a7ap_win_after_len(const struct a7ap_request *r, u32 i) {
    return a7ap_ld32(r->raw + r->table_off + i * A7AP_ENTRY_SIZE + 12u);
}
/* cumulative blob offsets, computed on the fly (window_count <= 64) */
static inline u32 a7ap_win_before_off(const struct a7ap_request *r, u32 i) {
    u32 at = 0u, k;
    for (k = 0; k < i; k++) at += a7ap_win_before_len(r, k);
    return r->before_off + at;
}
static inline u32 a7ap_win_after_off(const struct a7ap_request *r, u32 i) {
    u32 at = 0u, k;
    for (k = 0; k < i; k++) at += a7ap_win_after_len(r, k);
    return r->after_off + at;
}
static inline const u8 *a7ap_win_before(const struct a7ap_request *r, u32 i) {
    return r->raw + a7ap_win_before_off(r, i);
}
static inline const u8 *a7ap_win_after(const struct a7ap_request *r, u32 i) {
    return r->raw + a7ap_win_after_off(r, i);
}

/* Is [lo, hi) fully covered by the union of the chosen range per window? */
static inline int a7ap_cover_range(const u8 *raw, u32 table_off, u32 n,
                                   u64 lo, u64 hi, int use_after) {
    u64 cur = lo;
    if (lo >= hi) return 1;
    while (cur < hi) {
        u64 best = cur;
        u32 i;
        for (i = 0; i < n; i++) {
            u64 o = a7ap_ld64(raw + table_off + i * A7AP_ENTRY_SIZE);
            u32 l = a7ap_ld32(raw + table_off + i * A7AP_ENTRY_SIZE
                              + (use_after ? 12u : 8u));
            if (l == 0u) continue;
            if (o <= cur && o + (u64)l > best) best = o + (u64)l;
        }
        if (best <= cur) return 0;
        cur = best;
    }
    return 1;
}

/* Parse + fully validate a request blob.  Returns A7AP_ST_OK or an error code. */
static inline u32 a7ap_req_parse(const u8 *raw, u32 len, struct a7ap_request *r) {
    u32 i, j, sum_b = 0u, sum_a = 0u;
    if (len < A7AP_HDR_SIZE) return A7AP_ST_ERR_PARAM;
    if (raw[0] != (u8)'A' || raw[1] != (u8)'7' || raw[2] != (u8)'S' || raw[3] != (u8)'2'
        || raw[4] != (u8)'W' || raw[5] != (u8)'0' || raw[6] != (u8)'0' || raw[7] != (u8)'1')
        return A7AP_ST_ERR_MAGIC;
    if (a7ap_ld32(raw + A7AP_REQ_OFF_VERSION) != 1u) return A7AP_ST_ERR_VERSION;

    r->raw = raw;
    r->raw_len = len;
    r->mode = a7ap_ld32(raw + A7AP_REQ_OFF_MODE);
    r->target_id = a7ap_ld32(raw + A7AP_REQ_OFF_TARGET);
    r->flags = a7ap_ld32(raw + A7AP_REQ_OFF_FLAGS);
    r->window_count = a7ap_ld32(raw + A7AP_REQ_OFF_WINDOW_COUNT);
    r->total_before = a7ap_ld32(raw + A7AP_REQ_OFF_TOTAL_BEFORE);
    r->total_after = a7ap_ld32(raw + A7AP_REQ_OFF_TOTAL_AFTER);
    r->file_size_before = a7ap_ld64(raw + A7AP_REQ_OFF_FILE_SIZE_BEFORE);
    r->file_size_after = a7ap_ld64(raw + A7AP_REQ_OFF_FILE_SIZE_AFTER);
    r->table_off = A7AP_HDR_SIZE;

    if (r->mode != A7AP_MODE_VERIFY_ONLY && r->mode != A7AP_MODE_WRITE)
        return A7AP_ST_ERR_PARAM;
    if (r->target_id >= A7AP_TARGET_COUNT) return A7AP_ST_ERR_TARGET;
    if (r->flags & ~A7AP_FLAG_KNOWN_MASK) return A7AP_ST_ERR_PARAM;
    if (r->window_count == 0u || r->window_count > A7AP_MAX_WINDOWS)
        return A7AP_ST_ERR_PARAM;
    if (r->total_before == 0u || r->total_before > A7AP_MAX_TOTAL_BYTES)
        return A7AP_ST_ERR_PARAM;
    if (r->total_after == 0u || r->total_after > A7AP_MAX_TOTAL_BYTES)
        return A7AP_ST_ERR_PARAM;
    if (r->file_size_before == 0u || r->file_size_before > A7AP_MAX_FILE_SIZE)
        return A7AP_ST_ERR_PARAM;
    if (r->file_size_after == 0u || r->file_size_after > A7AP_MAX_FILE_SIZE)
        return A7AP_ST_ERR_PARAM;
    if (raw[A7AP_REQ_OFF_RESERVED0] || raw[A7AP_REQ_OFF_RESERVED0 + 1]
        || raw[A7AP_REQ_OFF_RESERVED0 + 2] || raw[A7AP_REQ_OFF_RESERVED0 + 3])
        return A7AP_ST_ERR_PARAM;
    if (raw[A7AP_REQ_OFF_RESERVED1] || raw[A7AP_REQ_OFF_RESERVED1 + 1]
        || raw[A7AP_REQ_OFF_RESERVED1 + 2] || raw[A7AP_REQ_OFF_RESERVED1 + 3])
        return A7AP_ST_ERR_PARAM;
    if (len != A7AP_HDR_SIZE + r->window_count * A7AP_ENTRY_SIZE
              + r->total_before + r->total_after)
        return A7AP_ST_ERR_PARAM;
    if (a7ap_ld32(raw + A7AP_REQ_OFF_BODY_FNV)
        != a7ap_fnv1a32(raw + A7AP_HDR_SIZE, len - A7AP_HDR_SIZE))
        return A7AP_ST_ERR_PARAM;

    r->before_off = A7AP_HDR_SIZE + r->window_count * A7AP_ENTRY_SIZE;
    r->after_off = r->before_off + r->total_before;

    for (i = 0; i < r->window_count; i++) {
        u64 off = a7ap_win_offset(r, i);
        u32 bl = a7ap_win_before_len(r, i);
        u32 al = a7ap_win_after_len(r, i);
        if (bl == 0u && al == 0u) return A7AP_ST_ERR_PARAM;
        if (bl > A7AP_MAX_WINDOW_LEN || al > A7AP_MAX_WINDOW_LEN)
            return A7AP_ST_ERR_PARAM;
        if (off > r->file_size_before || (u64)bl > r->file_size_before - off)
            return A7AP_ST_ERR_PARAM;
        if (off > r->file_size_after || (u64)al > r->file_size_after - off)
            return A7AP_ST_ERR_PARAM;
        sum_b += bl;
        sum_a += al;
        for (j = 0; j < i; j++) {
            u64 o2 = a7ap_win_offset(r, j);
            u32 b2 = a7ap_win_before_len(r, j);
            u32 a2 = a7ap_win_after_len(r, j);
            if (bl && b2 && off < o2 + (u64)b2 && o2 < off + (u64)bl)
                return A7AP_ST_ERR_PARAM;
            if (al && a2 && off < o2 + (u64)a2 && o2 < off + (u64)al)
                return A7AP_ST_ERR_PARAM;
        }
    }
    if (sum_b != r->total_before || sum_a != r->total_after)
        return A7AP_ST_ERR_PARAM;

    /* growth area must be fully supplied by after windows; shrink area must be
     * fully supplied by before windows (rollback needs those bytes). */
    if (r->file_size_after > r->file_size_before) {
        if (!a7ap_cover_range(raw, r->table_off, r->window_count,
                              r->file_size_before, r->file_size_after, 1))
            return A7AP_ST_ERR_PARAM;
    } else if (r->file_size_after < r->file_size_before) {
        if (!a7ap_cover_range(raw, r->table_off, r->window_count,
                              r->file_size_after, r->file_size_before, 0))
            return A7AP_ST_ERR_PARAM;
    }

    if (r->flags & A7AP_FLAG_ZERO_CHANGE) {
        if (r->file_size_after != r->file_size_before) return A7AP_ST_ERR_ZERO_CHANGE;
        if (!a7ap_same(raw + A7AP_REQ_OFF_EXPECT_BEFORE,
                       raw + A7AP_REQ_OFF_EXPECT_AFTER, 32u))
            return A7AP_ST_ERR_ZERO_CHANGE;
        for (i = 0; i < r->window_count; i++) {
            if (a7ap_win_before_len(r, i) != a7ap_win_after_len(r, i))
                return A7AP_ST_ERR_ZERO_CHANGE;
            if (!a7ap_same(a7ap_win_before(r, i), a7ap_win_after(r, i),
                           a7ap_win_before_len(r, i)))
                return A7AP_ST_ERR_ZERO_CHANGE;
        }
    }
    return A7AP_ST_OK;
}

/* ---------------------------------------------------------- result struct */
struct a7ap_result {
    u32 phase;
    u32 status;
    u32 mode;
    u32 target_id;
    u32 flags;
    u32 window_count;
    u32 window_before_bytes;
    u32 window_after_bytes;
    u32 writes;
    u32 readback_windows_ok;
    u32 readback_bytes;
    u32 rollback_status;
    u32 rollback_windows_ok;
    u32 errno_value;
    u32 request_bytes;
    u32 zero_change;
    u32 cleanup_status;
    u64 file_size_before;
    u64 file_size_after;
    u64 inode;
    u64 euid;
    u64 pid;
    u64 st_blocks_after;
    u8 before_sha[32];
    u8 after_sha[32];
    u8 expected_before_sha[32];
    u8 expected_after_sha[32];
};

static inline void a7ap_result_init(struct a7ap_result *r) {
    u32 i;
    r->phase = A7AP_PHASE_START;
    r->status = A7AP_ST_OK;
    r->mode = 0u;
    r->target_id = 0u;
    r->flags = 0u;
    r->window_count = 0u;
    r->window_before_bytes = 0u;
    r->window_after_bytes = 0u;
    r->writes = 0u;
    r->readback_windows_ok = 0u;
    r->readback_bytes = 0u;
    r->rollback_status = 0u;
    r->rollback_windows_ok = 0u;
    r->errno_value = 0u;
    r->request_bytes = 0u;
    r->zero_change = 0u;
    r->cleanup_status = 0u;
    r->file_size_before = 0u;
    r->file_size_after = 0u;
    r->inode = 0u;
    r->euid = 0u;
    r->pid = 0u;
    r->st_blocks_after = 0u;
    for (i = 0; i < 32u; i++) {
        r->before_sha[i] = 0u;
        r->after_sha[i] = 0u;
        r->expected_before_sha[i] = 0u;
        r->expected_after_sha[i] = 0u;
    }
}

static inline void a7ap_res_serialize(u8 *out, const struct a7ap_result *r) {
    u32 i;
    for (i = 0; i < A7AP_RES_SIZE; i++) out[i] = 0u;
    out[0] = (u8)'A'; out[1] = (u8)'7'; out[2] = (u8)'S'; out[3] = (u8)'2';
    out[4] = (u8)'R'; out[5] = (u8)'0'; out[6] = (u8)'0'; out[7] = (u8)'1';
    a7ap_st32(out + A7AP_RES_OFF_VERSION, 1u);
    a7ap_st32(out + A7AP_RES_OFF_PHASE, r->phase);
    a7ap_st32(out + A7AP_RES_OFF_STATUS, r->status);
    a7ap_st32(out + A7AP_RES_OFF_MODE, r->mode);
    a7ap_st32(out + A7AP_RES_OFF_TARGET, r->target_id);
    a7ap_st32(out + A7AP_RES_OFF_FLAGS, r->flags);
    a7ap_st32(out + A7AP_RES_OFF_WINDOW_COUNT, r->window_count);
    a7ap_st32(out + A7AP_RES_OFF_WINDOW_BEFORE_BYTES, r->window_before_bytes);
    a7ap_st32(out + A7AP_RES_OFF_WINDOW_AFTER_BYTES, r->window_after_bytes);
    a7ap_st32(out + A7AP_RES_OFF_WRITES, r->writes);
    a7ap_st32(out + A7AP_RES_OFF_READBACK_WINDOWS, r->readback_windows_ok);
    a7ap_st32(out + A7AP_RES_OFF_READBACK_BYTES, r->readback_bytes);
    a7ap_st32(out + A7AP_RES_OFF_ROLLBACK_STATUS, r->rollback_status);
    a7ap_st32(out + A7AP_RES_OFF_ROLLBACK_WINDOWS, r->rollback_windows_ok);
    a7ap_st32(out + A7AP_RES_OFF_ERRNO, r->errno_value);
    a7ap_st32(out + A7AP_RES_OFF_REQUEST_BYTES, r->request_bytes);
    a7ap_st64(out + A7AP_RES_OFF_FILE_SIZE_BEFORE, r->file_size_before);
    a7ap_st64(out + A7AP_RES_OFF_FILE_SIZE_AFTER, r->file_size_after);
    a7ap_st64(out + A7AP_RES_OFF_INODE, r->inode);
    a7ap_st64(out + A7AP_RES_OFF_EUID, r->euid);
    a7ap_st64(out + A7AP_RES_OFF_PID, r->pid);
    a7ap_st32(out + A7AP_RES_OFF_ZERO_CHANGE, r->zero_change);
    a7ap_st32(out + A7AP_RES_OFF_CLEANUP_STATUS, r->cleanup_status);
    a7ap_st64(out + A7AP_RES_OFF_ST_BLOCKS_AFTER, r->st_blocks_after);
    for (i = 0; i < 32u; i++) {
        out[A7AP_RES_OFF_BEFORE_SHA + i] = r->before_sha[i];
        out[A7AP_RES_OFF_AFTER_SHA + i] = r->after_sha[i];
        out[A7AP_RES_OFF_EXPECT_BEFORE + i] = r->expected_before_sha[i];
        out[A7AP_RES_OFF_EXPECT_AFTER + i] = r->expected_after_sha[i];
    }
}

/* Parse a 256 B result blob.  Returns 1 on structural success (magic/len). */
static inline int a7ap_res_parse(const u8 *raw, u32 len, struct a7ap_result *r) {
    u32 i;
    if (len != A7AP_RES_SIZE) return 0;
    if (raw[0] != (u8)'A' || raw[1] != (u8)'7' || raw[2] != (u8)'S' || raw[3] != (u8)'2'
        || raw[4] != (u8)'R' || raw[5] != (u8)'0' || raw[6] != (u8)'0' || raw[7] != (u8)'1')
        return 0;
    if (a7ap_ld32(raw + A7AP_RES_OFF_VERSION) != 1u) return 0;
    r->phase = a7ap_ld32(raw + A7AP_RES_OFF_PHASE);
    r->status = a7ap_ld32(raw + A7AP_RES_OFF_STATUS);
    r->mode = a7ap_ld32(raw + A7AP_RES_OFF_MODE);
    r->target_id = a7ap_ld32(raw + A7AP_RES_OFF_TARGET);
    r->flags = a7ap_ld32(raw + A7AP_RES_OFF_FLAGS);
    r->window_count = a7ap_ld32(raw + A7AP_RES_OFF_WINDOW_COUNT);
    r->window_before_bytes = a7ap_ld32(raw + A7AP_RES_OFF_WINDOW_BEFORE_BYTES);
    r->window_after_bytes = a7ap_ld32(raw + A7AP_RES_OFF_WINDOW_AFTER_BYTES);
    r->writes = a7ap_ld32(raw + A7AP_RES_OFF_WRITES);
    r->readback_windows_ok = a7ap_ld32(raw + A7AP_RES_OFF_READBACK_WINDOWS);
    r->readback_bytes = a7ap_ld32(raw + A7AP_RES_OFF_READBACK_BYTES);
    r->rollback_status = a7ap_ld32(raw + A7AP_RES_OFF_ROLLBACK_STATUS);
    r->rollback_windows_ok = a7ap_ld32(raw + A7AP_RES_OFF_ROLLBACK_WINDOWS);
    r->errno_value = a7ap_ld32(raw + A7AP_RES_OFF_ERRNO);
    r->request_bytes = a7ap_ld32(raw + A7AP_RES_OFF_REQUEST_BYTES);
    r->file_size_before = a7ap_ld64(raw + A7AP_RES_OFF_FILE_SIZE_BEFORE);
    r->file_size_after = a7ap_ld64(raw + A7AP_RES_OFF_FILE_SIZE_AFTER);
    r->inode = a7ap_ld64(raw + A7AP_RES_OFF_INODE);
    r->euid = a7ap_ld64(raw + A7AP_RES_OFF_EUID);
    r->pid = a7ap_ld64(raw + A7AP_RES_OFF_PID);
    r->zero_change = a7ap_ld32(raw + A7AP_RES_OFF_ZERO_CHANGE);
    r->cleanup_status = a7ap_ld32(raw + A7AP_RES_OFF_CLEANUP_STATUS);
    r->st_blocks_after = a7ap_ld64(raw + A7AP_RES_OFF_ST_BLOCKS_AFTER);
    for (i = 0; i < 32u; i++) {
        r->before_sha[i] = raw[A7AP_RES_OFF_BEFORE_SHA + i];
        r->after_sha[i] = raw[A7AP_RES_OFF_AFTER_SHA + i];
        r->expected_before_sha[i] = raw[A7AP_RES_OFF_EXPECT_BEFORE + i];
        r->expected_after_sha[i] = raw[A7AP_RES_OFF_EXPECT_AFTER + i];
    }
    return 1;
}

/* Human-readable names (host tests / diagnostics; no libc). */
static inline const char *a7ap_status_name(u32 status) {
    switch (status) {
    case A7AP_ST_OK: return "OK";
    case A7AP_ST_ERR_REQ_READ: return "REQ_READ";
    case A7AP_ST_ERR_MAGIC: return "MAGIC";
    case A7AP_ST_ERR_VERSION: return "VERSION";
    case A7AP_ST_ERR_PARAM: return "PARAM";
    case A7AP_ST_ERR_ZERO_CHANGE: return "ZERO_CHANGE";
    case A7AP_ST_ERR_OPEN: return "OPEN";
    case A7AP_ST_ERR_STAT: return "STAT";
    case A7AP_ST_ERR_FILE_SIZE: return "FILE_SIZE";
    case A7AP_ST_ERR_BEFORE_SHA: return "BEFORE_SHA";
    case A7AP_ST_ERR_WINDOW_BEFORE: return "WINDOW_BEFORE";
    case A7AP_ST_ERR_PREAD: return "PREAD";
    case A7AP_ST_ERR_PWRITE: return "PWRITE";
    case A7AP_ST_ERR_FSYNC: return "FSYNC";
    case A7AP_ST_ERR_WINDOW_READBACK: return "WINDOW_READBACK";
    case A7AP_ST_ERR_AFTER_SHA: return "AFTER_SHA";
    case A7AP_ST_ERR_INODE: return "INODE";
    case A7AP_ST_ERR_ROLLBACK: return "ROLLBACK";
    case A7AP_ST_ERR_EUID: return "EUID";
    case A7AP_ST_ERR_TARGET: return "TARGET";
    case A7AP_ST_ERR_TRUNCATE: return "TRUNCATE";
    case A7AP_ST_ERR_SIZE_AFTER: return "SIZE_AFTER";
    case A7AP_ST_ERR_REMOUNT_RW: return "REMOUNT_RW";
    case A7AP_ST_ERR_REMOUNT_RO: return "REMOUNT_RO";
    default: return "UNKNOWN";
    }
}

#endif /* A7APWRITE_LOGIC_H */

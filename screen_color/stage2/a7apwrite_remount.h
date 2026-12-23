/* a7apwrite_remount.h — round7 stage2-remount: /usr remount report + /proc/mounts
 * parsing (pure logic: constants, structs, static inline helpers only).
 *
 * WHY THIS EXISTS
 * ---------------
 * G1-AP attempt #1 failed before touching a byte:
 *   s2-result-appfw.bin: status=6 (OPEN), errno=30 (EROFS)
 * because /usr (nflasha15, ext2) is mounted read-only (docs/14 §4.1 T1:
 * "`/usr` 需 remount rw→ro").  The stage2-remount worker therefore does:
 *
 *   write mode:  /proc/mounts -> /usr line -> mount(MS_REMOUNT, rw flags)
 *                -> open target -> [unchanged window/hash/rollback logic]
 *                -> mount(MS_REMOUNT, ro flags) -> verify via /proc/mounts
 *
 * This header defines the *report* that is written to
 *   /tmp/jiritsu/a7cr.s2.remount   ("A7S2M001", 896 B)
 * after every worker run (write worker and the standalone remount probe), and
 * the /proc/mounts /usr-line parser shared by both workers and the host tests.
 *
 * The 256 B A7S2R001 write result is NOT changed: it still carries the write
 * outcome exactly as the previously audited worker did.  The remount outcome
 * travels in this separate report file (see a7apwrite.c -> a7ap_emit_remount_report).
 *
 * /proc/mounts line format (Linux):
 *   <source> <mountpoint> <fstype> <options> <dump> <pass>
 * e.g. from research/partitions/ap/02-ap-system-usr-rootfs.md §10.1:
 *   /dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0
 *
 * Remount flags: we rebuild the numeric MS_* flags from the option names of
 * the /usr line and pass  MS_REMOUNT | <flags>  (with MS_RDONLY cleared for
 * the rw step, set for the ro step).  This preserves noatime/nodiratime/sync
 * across the remount (mount(2) replaces user-settable per-mount flags).
 * This is the same shape the A7C2 community SCRP tool uses
 * (work/screencolor-port/round2/apk/evidence/ELF-PROTOCOL-NOTES.md §2.2:
 *  mount(NULL, path, NULL, flags | MS_REMOUNT, NULL), restore ro at the end).
 */
#ifndef A7APWRITE_REMOUNT_H
#define A7APWRITE_REMOUNT_H

/* Linux asm-generic MS_* bits (same values on aarch64; include/uapi/linux/mount.h) */
#define A7AP_MS_RDONLY 1u
#define A7AP_MS_NOSUID 2u
#define A7AP_MS_NODEV 4u
#define A7AP_MS_NOEXEC 8u
#define A7AP_MS_SYNCHRONOUS 16u
#define A7AP_MS_REMOUNT 32u
#define A7AP_MS_MANDLOCK 64u
#define A7AP_MS_DIRSYNC 128u
#define A7AP_MS_NOATIME 1024u
#define A7AP_MS_NODIRATIME 2048u
#define A7AP_MS_RELATIME 2097152u    /* 1 << 21 */
#define A7AP_MS_STRICTATIME 16777216u /* 1 << 24 */
#define A7AP_MS_LAZYTIME 33554432u   /* 1 << 25 */

/* errno values we care about (Linux asm-generic; A7AP_EINTR/ENOENT live in
 * a7apwrite_logic.h) */
#define A7AP_EPERM 1u
#define A7AP_EIO 5u
#define A7AP_EACCES 13u
#define A7AP_EROFS 30u

/* ------------------------------------------------------------------ report */
#define A7AP_RM_MAGIC "A7S2M001"
#define A7AP_RM_VERSION 1u
#define A7AP_RM_SIZE 896u

#define A7AP_RM_KIND_PROBE 0u   /* standalone remount probe (a7remountprobe.so) */
#define A7AP_RM_KIND_WRITE 1u   /* a7apwrite.so write-mode run */

/* report.status (why the remount cycle ended the way it did) */
#define A7AP_RM_ST_OK 0u
#define A7AP_RM_ST_NOT_ATTEMPTED 1u     /* never reached remount (e.g. req/euid error) */
#define A7AP_RM_ST_MOUNTS_UNREADABLE 2u
#define A7AP_RM_ST_USR_NOT_FOUND 3u
#define A7AP_RM_ST_RW_FAILED 4u
#define A7AP_RM_ST_RW_VERIFY_FAILED 5u
#define A7AP_RM_ST_RO_FAILED 6u
#define A7AP_RM_ST_RO_VERIFY_FAILED 7u
#define A7AP_RM_ST_BAD_REQUEST 8u
#define A7AP_RM_ST_EUID 9u
/* probe-only: remount rw worked but the appFw O_RDWR open still failed, or
 * after the ro restore that O_RDWR open did not fail with EROFS again */
#define A7AP_RM_ST_OPEN_RW_FAILED 10u
#define A7AP_RM_ST_OPEN_RO_UNEXPECTED 11u

/* report header offsets (little-endian) */
#define A7AP_RM_OFF_MAGIC 0u
#define A7AP_RM_OFF_VERSION 8u
#define A7AP_RM_OFF_KIND 12u
#define A7AP_RM_OFF_STATUS 16u
#define A7AP_RM_OFF_TARGET 20u
#define A7AP_RM_OFF_MODE 24u
#define A7AP_RM_OFF_PHASE 28u
#define A7AP_RM_OFF_USR_FOUND 32u
#define A7AP_RM_OFF_INITIAL_RO 36u
#define A7AP_RM_OFF_RW_ATTEMPTED 40u
#define A7AP_RM_OFF_RW_ERRNO 44u
#define A7AP_RM_OFF_RW_VERIFIED 48u
#define A7AP_RM_OFF_RO_ATTEMPTED 52u
#define A7AP_RM_OFF_RO_ERRNO 56u
#define A7AP_RM_OFF_RO_VERIFIED 60u
#define A7AP_RM_OFF_RW_FLAGS 64u
#define A7AP_RM_OFF_RO_FLAGS 68u
#define A7AP_RM_OFF_MOUNTS_READ_ERRNO 72u
#define A7AP_RM_OFF_MOUNTS_BYTES 76u
#define A7AP_RM_OFF_EUID 80u
#define A7AP_RM_OFF_PID 84u
#define A7AP_RM_OFF_BEFORE_LEN 88u
#define A7AP_RM_OFF_AFTER_RW_LEN 92u
#define A7AP_RM_OFF_AFTER_RO_LEN 96u
#define A7AP_RM_OFF_OPEN_RW_ATTEMPTED 100u
#define A7AP_RM_OFF_OPEN_RW_ERRNO 104u
#define A7AP_RM_OFF_OPEN_RO_ATTEMPTED 108u
#define A7AP_RM_OFF_OPEN_RO_ERRNO 112u
#define A7AP_RM_OFF_BEFORE_LINE 128u
#define A7AP_RM_OFF_AFTER_RW_LINE 384u
#define A7AP_RM_OFF_AFTER_RO_LINE 640u
#define A7AP_RM_LINE_CAP 256u

#define A7AP_RM_MAX_LINE 255u /* NUL-terminated copy kept in the report */

struct a7ap_remount_report {
    u32 version, kind, status, target_id, mode, phase;
    u32 usr_found, initial_ro;
    u32 rw_attempted, rw_errno, rw_verified;
    u32 ro_attempted, ro_errno, ro_verified;
    u32 rw_flags, ro_flags, mounts_read_errno, mounts_bytes;
    u32 euid, pid;
    u32 before_len, after_rw_len, after_ro_len;
    u32 open_rw_attempted, open_rw_errno;
    u32 open_ro_attempted, open_ro_errno;
    u8 before_line[A7AP_RM_LINE_CAP];
    u8 after_rw_line[A7AP_RM_LINE_CAP];
    u8 after_ro_line[A7AP_RM_LINE_CAP];
};

/* parsed /usr line from /proc/mounts */
struct a7ap_mount_line {
    u32 found;
    u32 flags;      /* MS_* bits rebuilt from the option names */
    u32 is_ro;      /* 1 if the option list carries the "ro" token */
    u32 line_len;
    char line[A7AP_RM_LINE_CAP];
};

static inline u32 a7ap_rm_len(const char *s, u32 cap) {
    u32 n = 0;
    while (n < cap && s[n] != '\0') n++;
    return n;
}

static inline int a7ap_rm_token_is(const char *p, u32 n, const char *lit) {
    u32 i = 0;
    while (lit[i] != '\0') i++;
    if (i != n) return 0;
    for (i = 0; i < n; i++) {
        if (p[i] != lit[i]) return 0;
    }
    return 1;
}

/* Map a comma-separated /proc/mounts option list to MS_* bits.
 * Only the generic flags that mount(2) MS_REMOUNT accepts are kept; unknown
 * option names (fs-specific options such as errors=remount-ro) are ignored. */
static inline u32 a7ap_rm_opts_to_flags(const char *s, u32 n, u32 *is_ro) {
    u32 flags = 0u, ro = 0u, i = 0u;
    while (i < n) {
        u32 j = i;
        while (j < n && s[j] != ',' && s[j] != '\n' && s[j] != ' '
               && s[j] != '\t' && s[j] != '\r') j++;
        u32 tl = j - i;
        if (tl > 0u) {
            if (a7ap_rm_token_is(s + i, tl, "ro")) { flags |= A7AP_MS_RDONLY; ro = 1u; }
            else if (a7ap_rm_token_is(s + i, tl, "nosuid")) flags |= A7AP_MS_NOSUID;
            else if (a7ap_rm_token_is(s + i, tl, "nodev")) flags |= A7AP_MS_NODEV;
            else if (a7ap_rm_token_is(s + i, tl, "noexec")) flags |= A7AP_MS_NOEXEC;
            else if (a7ap_rm_token_is(s + i, tl, "sync")) flags |= A7AP_MS_SYNCHRONOUS;
            else if (a7ap_rm_token_is(s + i, tl, "dirsync")) flags |= A7AP_MS_DIRSYNC;
            else if (a7ap_rm_token_is(s + i, tl, "mand")) flags |= A7AP_MS_MANDLOCK;
            else if (a7ap_rm_token_is(s + i, tl, "noatime")) flags |= A7AP_MS_NOATIME;
            else if (a7ap_rm_token_is(s + i, tl, "nodiratime")) flags |= A7AP_MS_NODIRATIME;
            else if (a7ap_rm_token_is(s + i, tl, "relatime")) flags |= A7AP_MS_RELATIME;
            else if (a7ap_rm_token_is(s + i, tl, "strictatime")) flags |= A7AP_MS_STRICTATIME;
            else if (a7ap_rm_token_is(s + i, tl, "lazytime")) flags |= A7AP_MS_LAZYTIME;
        }
        i = j + 1u;
    }
    if (is_ro) *is_ro = ro;
    return flags;
}

/* Find the /usr line in the contents of /proc/mounts.
 * Returns 1 (and fills out) when a line whose 2nd field is exactly "/usr" is
 * found; 0 otherwise.  The full line (without the newline) is copied into
 * out->line (capped at A7AP_RM_MAX_LINE). */
static inline int a7ap_rm_find_usr(const char *buf, u32 len, struct a7ap_mount_line *out) {
    u32 pos = 0u, i;
    out->found = 0u; out->flags = 0u; out->is_ro = 0u; out->line_len = 0u;
    for (i = 0; i < A7AP_RM_LINE_CAP; i++) out->line[i] = 0;
    while (pos < len) {
        u32 ls = pos, le = pos, p, field = 0u;
        u32 f2s = 0u, f2e = 0u, f4s = 0u, f4e = 0u;
        while (le < len && buf[le] != '\n') le++;
        p = ls;
        while (p < le) {
            u32 s, e;
            while (p < le && (buf[p] == ' ' || buf[p] == '\t')) p++;
            if (p >= le) break;
            s = p;
            while (p < le && buf[p] != ' ' && buf[p] != '\t') p++;
            e = p;
            field++;
            if (field == 2u) { f2s = s; f2e = e; }
            else if (field == 4u) { f4s = s; f4e = e; }
        }
        if (field >= 4u && (f2e - f2s) == 4u && buf[f2s] == '/' && buf[f2s + 1] == 'u'
            && buf[f2s + 2] == 's' && buf[f2s + 3] == 'r') {
            u32 ll = le - ls;
            out->found = 1u;
            out->flags = a7ap_rm_opts_to_flags(buf + f4s, f4e - f4s, &out->is_ro);
            if (ll > A7AP_RM_MAX_LINE) ll = A7AP_RM_MAX_LINE;
            out->line_len = ll;
            for (i = 0; i < ll; i++) out->line[i] = buf[ls + i];
            out->line[ll] = 0;
            return 1;
        }
        pos = le + 1u;
    }
    return 0;
}

/* Does an option list / full mount line contain the "ro" token? */
static inline int a7ap_rm_line_is_ro(const char *line, u32 len) {
    u32 i = 0u;
    (void)len;
    /* skip the three leading fields (source, mountpoint, fstype) */
    for (int f = 0; f < 3; f++) {
        while (line[i] == ' ' || line[i] == '\t') i++;
        while (line[i] != '\0' && line[i] != ' ' && line[i] != '\t') i++;
    }
    while (line[i] == ' ' || line[i] == '\t') i++;
    while (line[i] != '\0' && line[i] != ' ' && line[i] != '\t') {
        u32 s = i;
        while (line[i] != '\0' && line[i] != ',' && line[i] != ' '
               && line[i] != '\t') i++;
        if (i - s == 2u && line[s] == 'r' && line[s + 1] == 'o') return 1;
        if (line[i] == ',') i++;
        else break;
    }
    return 0;
}

static inline const char *a7ap_rm_status_name(u32 st) {
    switch (st) {
    case A7AP_RM_ST_OK: return "OK";
    case A7AP_RM_ST_NOT_ATTEMPTED: return "NOT_ATTEMPTED";
    case A7AP_RM_ST_MOUNTS_UNREADABLE: return "MOUNTS_UNREADABLE";
    case A7AP_RM_ST_USR_NOT_FOUND: return "USR_NOT_FOUND";
    case A7AP_RM_ST_RW_FAILED: return "RW_FAILED";
    case A7AP_RM_ST_RW_VERIFY_FAILED: return "RW_VERIFY_FAILED";
    case A7AP_RM_ST_RO_FAILED: return "RO_FAILED";
    case A7AP_RM_ST_RO_VERIFY_FAILED: return "RO_VERIFY_FAILED";
    case A7AP_RM_ST_BAD_REQUEST: return "BAD_REQUEST";
    case A7AP_RM_ST_EUID: return "EUID";
    case A7AP_RM_ST_OPEN_RW_FAILED: return "OPEN_RW_FAILED";
    case A7AP_RM_ST_OPEN_RO_UNEXPECTED: return "OPEN_RO_UNEXPECTED";
    default: return "UNKNOWN";
    }
}

static inline void a7ap_rm_report_init(struct a7ap_remount_report *r, u32 kind) {
    u32 i;
    r->version = A7AP_RM_VERSION;
    r->kind = kind;
    r->status = A7AP_RM_ST_NOT_ATTEMPTED;
    r->target_id = 0u;
    r->mode = 0u;
    r->phase = 0u;
    r->usr_found = 0u;
    r->initial_ro = 0u;
    r->rw_attempted = 0u;
    r->rw_errno = 0u;
    r->rw_verified = 0u;
    r->ro_attempted = 0u;
    r->ro_errno = 0u;
    r->ro_verified = 0u;
    r->rw_flags = 0u;
    r->ro_flags = 0u;
    r->mounts_read_errno = 0u;
    r->mounts_bytes = 0u;
    r->euid = 0u;
    r->pid = 0u;
    r->before_len = 0u;
    r->after_rw_len = 0u;
    r->after_ro_len = 0u;
    r->open_rw_attempted = 0u;
    r->open_rw_errno = 0u;
    r->open_ro_attempted = 0u;
    r->open_ro_errno = 0u;
    for (i = 0; i < A7AP_RM_LINE_CAP; i++) {
        r->before_line[i] = 0u;
        r->after_rw_line[i] = 0u;
        r->after_ro_line[i] = 0u;
    }
}

static inline void a7ap_rm_report_serialize(u8 *out, const struct a7ap_remount_report *r) {
    u32 i;
    for (i = 0; i < A7AP_RM_SIZE; i++) out[i] = 0u;
    out[0] = (u8)'A'; out[1] = (u8)'7'; out[2] = (u8)'S'; out[3] = (u8)'2';
    out[4] = (u8)'M'; out[5] = (u8)'0'; out[6] = (u8)'0'; out[7] = (u8)'1';
    a7ap_st32(out + A7AP_RM_OFF_VERSION, r->version);
    a7ap_st32(out + A7AP_RM_OFF_KIND, r->kind);
    a7ap_st32(out + A7AP_RM_OFF_STATUS, r->status);
    a7ap_st32(out + A7AP_RM_OFF_TARGET, r->target_id);
    a7ap_st32(out + A7AP_RM_OFF_MODE, r->mode);
    a7ap_st32(out + A7AP_RM_OFF_PHASE, r->phase);
    a7ap_st32(out + A7AP_RM_OFF_USR_FOUND, r->usr_found);
    a7ap_st32(out + A7AP_RM_OFF_INITIAL_RO, r->initial_ro);
    a7ap_st32(out + A7AP_RM_OFF_RW_ATTEMPTED, r->rw_attempted);
    a7ap_st32(out + A7AP_RM_OFF_RW_ERRNO, r->rw_errno);
    a7ap_st32(out + A7AP_RM_OFF_RW_VERIFIED, r->rw_verified);
    a7ap_st32(out + A7AP_RM_OFF_RO_ATTEMPTED, r->ro_attempted);
    a7ap_st32(out + A7AP_RM_OFF_RO_ERRNO, r->ro_errno);
    a7ap_st32(out + A7AP_RM_OFF_RO_VERIFIED, r->ro_verified);
    a7ap_st32(out + A7AP_RM_OFF_RW_FLAGS, r->rw_flags);
    a7ap_st32(out + A7AP_RM_OFF_RO_FLAGS, r->ro_flags);
    a7ap_st32(out + A7AP_RM_OFF_MOUNTS_READ_ERRNO, r->mounts_read_errno);
    a7ap_st32(out + A7AP_RM_OFF_MOUNTS_BYTES, r->mounts_bytes);
    a7ap_st32(out + A7AP_RM_OFF_EUID, r->euid);
    a7ap_st32(out + A7AP_RM_OFF_PID, r->pid);
    a7ap_st32(out + A7AP_RM_OFF_BEFORE_LEN, r->before_len);
    a7ap_st32(out + A7AP_RM_OFF_AFTER_RW_LEN, r->after_rw_len);
    a7ap_st32(out + A7AP_RM_OFF_AFTER_RO_LEN, r->after_ro_len);
    a7ap_st32(out + A7AP_RM_OFF_OPEN_RW_ATTEMPTED, r->open_rw_attempted);
    a7ap_st32(out + A7AP_RM_OFF_OPEN_RW_ERRNO, r->open_rw_errno);
    a7ap_st32(out + A7AP_RM_OFF_OPEN_RO_ATTEMPTED, r->open_ro_attempted);
    a7ap_st32(out + A7AP_RM_OFF_OPEN_RO_ERRNO, r->open_ro_errno);
    for (i = 0; i < r->before_len && i < A7AP_RM_MAX_LINE; i++)
        out[A7AP_RM_OFF_BEFORE_LINE + i] = r->before_line[i];
    for (i = 0; i < r->after_rw_len && i < A7AP_RM_MAX_LINE; i++)
        out[A7AP_RM_OFF_AFTER_RW_LINE + i] = r->after_rw_line[i];
    for (i = 0; i < r->after_ro_len && i < A7AP_RM_MAX_LINE; i++)
        out[A7AP_RM_OFF_AFTER_RO_LINE + i] = r->after_ro_line[i];
}

/* Parse an 896 B A7S2M001 report.  Returns 1 on structural success. */
static inline int a7ap_rm_report_parse(const u8 *raw, u32 len, struct a7ap_remount_report *r) {
    u32 i;
    if (len != A7AP_RM_SIZE) return 0;
    if (raw[0] != (u8)'A' || raw[1] != (u8)'7' || raw[2] != (u8)'S' || raw[3] != (u8)'2'
        || raw[4] != (u8)'M' || raw[5] != (u8)'0' || raw[6] != (u8)'0' || raw[7] != (u8)'1')
        return 0;
    r->version = a7ap_ld32(raw + A7AP_RM_OFF_VERSION);
    if (r->version != A7AP_RM_VERSION) return 0;
    r->kind = a7ap_ld32(raw + A7AP_RM_OFF_KIND);
    r->status = a7ap_ld32(raw + A7AP_RM_OFF_STATUS);
    r->target_id = a7ap_ld32(raw + A7AP_RM_OFF_TARGET);
    r->mode = a7ap_ld32(raw + A7AP_RM_OFF_MODE);
    r->phase = a7ap_ld32(raw + A7AP_RM_OFF_PHASE);
    r->usr_found = a7ap_ld32(raw + A7AP_RM_OFF_USR_FOUND);
    r->initial_ro = a7ap_ld32(raw + A7AP_RM_OFF_INITIAL_RO);
    r->rw_attempted = a7ap_ld32(raw + A7AP_RM_OFF_RW_ATTEMPTED);
    r->rw_errno = a7ap_ld32(raw + A7AP_RM_OFF_RW_ERRNO);
    r->rw_verified = a7ap_ld32(raw + A7AP_RM_OFF_RW_VERIFIED);
    r->ro_attempted = a7ap_ld32(raw + A7AP_RM_OFF_RO_ATTEMPTED);
    r->ro_errno = a7ap_ld32(raw + A7AP_RM_OFF_RO_ERRNO);
    r->ro_verified = a7ap_ld32(raw + A7AP_RM_OFF_RO_VERIFIED);
    r->rw_flags = a7ap_ld32(raw + A7AP_RM_OFF_RW_FLAGS);
    r->ro_flags = a7ap_ld32(raw + A7AP_RM_OFF_RO_FLAGS);
    r->mounts_read_errno = a7ap_ld32(raw + A7AP_RM_OFF_MOUNTS_READ_ERRNO);
    r->mounts_bytes = a7ap_ld32(raw + A7AP_RM_OFF_MOUNTS_BYTES);
    r->euid = a7ap_ld32(raw + A7AP_RM_OFF_EUID);
    r->pid = a7ap_ld32(raw + A7AP_RM_OFF_PID);
    r->before_len = a7ap_ld32(raw + A7AP_RM_OFF_BEFORE_LEN);
    r->after_rw_len = a7ap_ld32(raw + A7AP_RM_OFF_AFTER_RW_LEN);
    r->after_ro_len = a7ap_ld32(raw + A7AP_RM_OFF_AFTER_RO_LEN);
    r->open_rw_attempted = a7ap_ld32(raw + A7AP_RM_OFF_OPEN_RW_ATTEMPTED);
    r->open_rw_errno = a7ap_ld32(raw + A7AP_RM_OFF_OPEN_RW_ERRNO);
    r->open_ro_attempted = a7ap_ld32(raw + A7AP_RM_OFF_OPEN_RO_ATTEMPTED);
    r->open_ro_errno = a7ap_ld32(raw + A7AP_RM_OFF_OPEN_RO_ERRNO);
    if (r->before_len > A7AP_RM_MAX_LINE) r->before_len = A7AP_RM_MAX_LINE;
    if (r->after_rw_len > A7AP_RM_MAX_LINE) r->after_rw_len = A7AP_RM_MAX_LINE;
    if (r->after_ro_len > A7AP_RM_MAX_LINE) r->after_ro_len = A7AP_RM_MAX_LINE;
    for (i = 0; i < A7AP_RM_LINE_CAP; i++) {
        r->before_line[i] = (i < r->before_len) ? raw[A7AP_RM_OFF_BEFORE_LINE + i] : 0u;
        r->after_rw_line[i] = (i < r->after_rw_len) ? raw[A7AP_RM_OFF_AFTER_RW_LINE + i] : 0u;
        r->after_ro_line[i] = (i < r->after_ro_len) ? raw[A7AP_RM_OFF_AFTER_RO_LINE + i] : 0u;
    }
    r->before_line[r->before_len] = 0;
    r->after_rw_line[r->after_rw_len] = 0;
    r->after_ro_line[r->after_ro_len] = 0;
    return 1;
}

#endif /* A7APWRITE_REMOUNT_H */

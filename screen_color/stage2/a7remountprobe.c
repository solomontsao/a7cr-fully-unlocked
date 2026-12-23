/* a7remountprobe.c — round7 stage2-remount capability probe (aarch64 ET_DYN,
 * freestanding, bare syscalls only, no libc / PLT / GOT / undefined symbols).
 *
 * Loaded via dlopen("/tmp/jiritsu/libJit.so") exactly like a7apwrite.so.
 * It answers ONE question, cheaply and without writing a single data byte:
 *
 *   Can this euid-0 service process remount /usr (nflasha15 ext2) rw and
 *   then back to ro via mount(2) MS_REMOUNT, and does a write-open of the
 *   appFw target work while rw / fail with EROFS again after ro?
 *
 * Steps (write nothing except the report file):
 *   1. read + check the 16 B probe request  /tmp/jiritsu/a7cr.s2.request
 *      ("A7RPW001", version 1, flags 0)
 *   2. read /proc/mounts -> find the line whose 2nd field is "/usr";
 *      record the full line + rebuild MS_* flags from its option names
 *   3. mount(NULL, "/usr", NULL, MS_REMOUNT | rw_flags, NULL)   (rw, errno)
 *      -> re-read /proc/mounts -> the /usr line must no longer say ro
 *   4. open("/usr/lib/appFw.so", O_RDWR) -> must succeed (no write, just open)
 *      -> close
 *   5. mount(NULL, "/usr", NULL, MS_REMOUNT | ro_flags, NULL)  (ro, errno)
 *      -> re-read /proc/mounts -> the /usr line must say ro again
 *   6. open("/usr/lib/appFw.so", O_RDWR) -> must fail with EROFS(30) again
 *      -> close if it unexpectedly succeeded
 *   7. write a 896 B "A7S2M001" report (kind=0) to
 *      /tmp/jiritsu/a7cr.s2.remount   (read by stage2_driver.py remount-probe)
 *
 * Paths touched (the complete list):
 *   /tmp/jiritsu/a7cr.s2.request   O_RDONLY
 *   /tmp/jiritsu/a7cr.s2.remount   O_WRONLY|O_CREAT|O_TRUNC 0x241
 *   /tmp/jiritsu/libJit.so         unlinkat (self delete, best effort)
 *   /proc/mounts                   O_RDONLY
 *   /usr/lib/appFw.so              O_RDWR (capability probe only; no pwrite)
 *   /usr                           mount(2) MS_REMOUNT target (not a file)
 *
 * Syscalls (Linux aarch64 asm-generic unistd.h):
 *   unlinkat=35, mount=40, openat=56, close=57, read=63, write=64,
 *   fsync=82, getpid=172, geteuid=175.
 *
 * Build: python3 build_a7apwrite.py --src a7remountprobe.c
 *          --out a7remountprobe.so --layout layout_probe.json
 * Host x86_64 shim test: tests/test_remount_probe_host.py.
 */
#include "a7apwrite_logic.h"
#include "a7apwrite_remount.h"

/* ==========================================================================
 * syscall layer (same conventions as a7apwrite.c)
 * ========================================================================== */
#ifdef A7AP_HOST_SHIM
long a7ap_host_openat(long dirfd, const char *path, long flags, long mode);
long a7ap_host_close(long fd);
long a7ap_host_read(long fd, void *buf, long count);
long a7ap_host_write(long fd, const void *buf, long count);
long a7ap_host_fsync(long fd);
long a7ap_host_unlinkat(long dirfd, const char *path, long flags);
long a7ap_host_geteuid(void);
long a7ap_host_getpid(void);
long a7ap_host_mount(const char *source, const char *target,
                     const char *filesystemtype, long flags, const void *data);
#define a7ap_openat a7ap_host_openat
#define a7ap_close a7ap_host_close
#define a7ap_read a7ap_host_read
#define a7ap_write a7ap_host_write
#define a7ap_fsync a7ap_host_fsync
#define a7ap_unlinkat a7ap_host_unlinkat
#define a7ap_geteuid a7ap_host_geteuid
#define a7ap_getpid a7ap_host_getpid
#define a7ap_mount a7ap_host_mount
#else
static inline long a7ap_sys6(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a0;
    register long x1 __asm__("x1") = a1;
    register long x2 __asm__("x2") = a2;
    register long x3 __asm__("x3") = a3;
    register long x4 __asm__("x4") = a4;
    register long x5 __asm__("x5") = a5;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory");
    return x0;
}
static inline long a7ap_openat(long dirfd, const char *path, long flags, long mode) {
    return a7ap_sys6(56, dirfd, (long)path, flags, mode, 0, 0);
}
static inline long a7ap_close(long fd) { return a7ap_sys6(57, fd, 0, 0, 0, 0, 0); }
static inline long a7ap_read(long fd, void *buf, long count) {
    return a7ap_sys6(63, fd, (long)buf, count, 0, 0, 0);
}
static inline long a7ap_write(long fd, const void *buf, long count) {
    return a7ap_sys6(64, fd, (long)buf, count, 0, 0, 0);
}
static inline long a7ap_fsync(long fd) { return a7ap_sys6(82, fd, 0, 0, 0, 0, 0); }
static inline long a7ap_getpid(void) { return a7ap_sys6(172, 0, 0, 0, 0, 0, 0); }
static inline long a7ap_geteuid(void) { return a7ap_sys6(175, 0, 0, 0, 0, 0, 0); }
static inline long a7ap_unlinkat(long dirfd, const char *path, long flags) {
    return a7ap_sys6(35, dirfd, (long)path, flags, 0, 0, 0);
}
static inline long a7ap_mount(const char *source, const char *target,
                              const char *filesystemtype, long flags,
                              const void *data) {
    return a7ap_sys6(40, (long)source, (long)target, (long)filesystemtype, flags,
                     (long)data, 0);
}
#endif /* A7AP_HOST_SHIM */

#define A7RP_O_RDONLY 0
#define A7RP_O_RDWR 2
#define A7RP_O_WRONLY 1
#define A7RP_O_CREAT 0100
#define A7RP_O_TRUNC 01000
#define A7RP_AT_FDCWD (-100)
#define A7RP_MODE_0644 0644

#define A7RP_REQ_SIZE 16u
#define A7RP_REQ_MAGIC "A7RPW001"
#define A7RP_MOUNTS_BUF_CAP 8192u

#ifdef A7AP_HOST_SHIM
#define A7RP_ENTRY a7ap_host_entry
#else
#define A7RP_ENTRY _init
#endif

/* ------------------------------------------------------------- paths */
static const char A7RP_P_REQUEST[] = "/tmp/jiritsu/a7cr.s2.request";
static const char A7RP_P_REPORT[] = "/tmp/jiritsu/a7cr.s2.remount";
static const char A7RP_P_SELF[] = "/tmp/jiritsu/libJit.so";
static const char A7RP_P_PROC_MOUNTS[] = "/proc/mounts";
static const char A7RP_P_USR[] = "/usr";
static const char A7RP_P_PROBE_TARGET[] = "/usr/lib/appFw.so";

/* ------------------------------------------------------- static storage */
static u8 a7rp_req[A7RP_REQ_SIZE + 1u];
static u8 a7rp_mounts_buf[A7RP_MOUNTS_BUF_CAP];
static u8 a7rp_rm_raw[A7AP_RM_SIZE];
static struct a7ap_remount_report a7rp_rm;

/* ==========================================================================
 * small IO helpers
 * ========================================================================== */
static int a7rp_write_all(long fd, const u8 *buf, u32 n, u32 *err) {
    u32 off = 0u;
    while (off < n) {
        long w = a7ap_write(fd, buf + off, (long)(n - off));
        if (w < 0) {
            if (w == -A7AP_EINTR) continue;
            *err = (u32)(-w);
            return -1;
        }
        if (w == 0) { *err = 0u; return -1; }
        off += (u32)w;
    }
    return 0;
}

static int a7rp_fsync_retry(long fd, u32 *err) {
    u32 retries = 0u;
    for (;;) {
        long v = a7ap_fsync(fd);
        if (v == 0) return 0;
        if (v == -A7AP_EINTR && retries++ < 4u) continue;
        *err = (u32)(-v);
        return -1;
    }
}

/* read the whole file (<= cap-1) into buf; NUL terminated. 0 ok / -1 err.
 * always_inline: every call site keeps its literal path next to its openat,
 * so the ELF audit can prove the complete openat path set (no opaque wrapper). */
static inline __attribute__((always_inline))
int a7rp_read_small(const char *path, u8 *buf, u32 cap, u32 *len_out, u32 *err) {
    long fd;
    u32 len = 0u, retries = 0u;
    *len_out = 0u;
    *err = 0u;
    fd = a7ap_openat(A7RP_AT_FDCWD, path, A7RP_O_RDONLY, 0);
    if (fd < 0) { *err = (u32)(-fd); return -1; }
    while (len + 1u < cap) {
        long n = a7ap_read(fd, buf + len, (long)(cap - 1u - len));
        if (n < 0) {
            if (n == -A7AP_EINTR && retries++ < 4u) continue;
            *err = (u32)(-n);
            (void)a7ap_close(fd);
            return -1;
        }
        if (n == 0) break;
        len += (u32)n;
    }
    (void)a7ap_close(fd);
    buf[len] = 0u;
    *len_out = len;
    return 0;
}

static void a7rp_set_line(u8 *dst, u32 *dst_len, const struct a7ap_mount_line *ml) {
    u32 i, n = ml->line_len;
    if (n > A7AP_RM_MAX_LINE) n = A7AP_RM_MAX_LINE;
    for (i = 0; i < n; i++) dst[i] = (u8)ml->line[i];
    for (; i < A7AP_RM_LINE_CAP; i++) dst[i] = 0u;
    *dst_len = n;
}

/* write the 896 B A7S2M001 remount report (best effort). */
static void a7rp_emit_report(void) {
    u32 err = 0u;
    long fd;
    a7ap_rm_report_serialize(a7rp_rm_raw, &a7rp_rm);
    fd = a7ap_openat(A7RP_AT_FDCWD, A7RP_P_REPORT,
                     A7RP_O_WRONLY | A7RP_O_CREAT | A7RP_O_TRUNC, A7RP_MODE_0644);
    if (fd < 0) return;
    (void)a7rp_write_all(fd, a7rp_rm_raw, A7AP_RM_SIZE, &err);
    (void)a7rp_fsync_retry(fd, &err);
    (void)a7ap_close(fd);
}

/* ==========================================================================
 * probe logic
 * ========================================================================== */
static void a7rp_do_work(void) {
    struct a7ap_mount_line ml;
    u32 len = 0u, err = 0u;
    u32 i;
    long rc, fd;

    /* ---- 1. read + check the probe request ---------------------------- */
    if (a7rp_read_small(A7RP_P_REQUEST, a7rp_req, sizeof(a7rp_req), &len, &err) != 0
        || len != A7RP_REQ_SIZE) {
        a7rp_rm.status = A7AP_RM_ST_BAD_REQUEST;
        return;
    }
    for (i = 0; i < 8u; i++) {
        if (a7rp_req[i] != (u8)A7RP_REQ_MAGIC[i]) {
            a7rp_rm.status = A7AP_RM_ST_BAD_REQUEST;
            return;
        }
    }
    if (a7ap_ld32(a7rp_req + 8) != 1u || a7ap_ld32(a7rp_req + 12) != 0u) {
        a7rp_rm.status = A7AP_RM_ST_BAD_REQUEST;
        return;
    }

    /* ---- 2. /proc/mounts: the /usr line ------------------------------- */
    if (a7rp_read_small(A7RP_P_PROC_MOUNTS, a7rp_mounts_buf,
                        (u32)sizeof(a7rp_mounts_buf), &len, &err) != 0) {
        a7rp_rm.mounts_read_errno = err;
        a7rp_rm.status = A7AP_RM_ST_MOUNTS_UNREADABLE;
        return;
    }
    a7rp_rm.mounts_bytes = len;
    if (!a7ap_rm_find_usr((const char *)a7rp_mounts_buf, len, &ml)) {
        a7rp_rm.status = A7AP_RM_ST_USR_NOT_FOUND;
        return;
    }
    a7rp_rm.usr_found = 1u;
    a7rp_rm.initial_ro = ml.is_ro;
    a7rp_set_line(a7rp_rm.before_line, &a7rp_rm.before_len, &ml);
    a7rp_rm.rw_flags = ml.flags & ~A7AP_MS_RDONLY;
    a7rp_rm.ro_flags = ml.flags | A7AP_MS_RDONLY;

    /* ---- 3. remount rw + verify via /proc/mounts ---------------------- */
    a7rp_rm.rw_attempted = 1u;
    rc = a7ap_mount((const char *)0, A7RP_P_USR, (const char *)0,
                    (long)(a7rp_rm.rw_flags | A7AP_MS_REMOUNT), (const void *)0);
    if (rc < 0) a7rp_rm.rw_errno = (u32)(-rc);
    if (a7rp_read_small(A7RP_P_PROC_MOUNTS, a7rp_mounts_buf,
                        (u32)sizeof(a7rp_mounts_buf), &len, &err) == 0
        && a7ap_rm_find_usr((const char *)a7rp_mounts_buf, len, &ml)) {
        a7rp_rm.rw_verified = ml.is_ro ? 0u : 1u;
        a7rp_set_line(a7rp_rm.after_rw_line, &a7rp_rm.after_rw_len, &ml);
    }
    if (a7rp_rm.rw_errno != 0u) {
        a7rp_rm.status = A7AP_RM_ST_RW_FAILED;
    } else if (!a7rp_rm.rw_verified) {
        a7rp_rm.status = A7AP_RM_ST_RW_VERIFY_FAILED;
    } else {
        a7rp_rm.status = A7AP_RM_ST_OK;   /* rw remount verified */
        /* ---- 4. O_RDWR open probe while rw (no data is written) ------- */
        a7rp_rm.open_rw_attempted = 1u;
        fd = a7ap_openat(A7RP_AT_FDCWD, A7RP_P_PROBE_TARGET, A7RP_O_RDWR, 0);
        if (fd < 0) {
            a7rp_rm.open_rw_errno = (u32)(-fd);
            a7rp_rm.status = A7AP_RM_ST_OPEN_RW_FAILED;
        } else {
            (void)a7ap_close(fd);
        }
    }

    /* ---- 5. remount back to ro (always once /usr was found) ----------- */
    a7rp_rm.ro_attempted = 1u;
    rc = a7ap_mount((const char *)0, A7RP_P_USR, (const char *)0,
                    (long)(a7rp_rm.ro_flags | A7AP_MS_REMOUNT), (const void *)0);
    if (rc < 0) a7rp_rm.ro_errno = (u32)(-rc);
    if (a7rp_read_small(A7RP_P_PROC_MOUNTS, a7rp_mounts_buf,
                        (u32)sizeof(a7rp_mounts_buf), &len, &err) == 0
        && a7ap_rm_find_usr((const char *)a7rp_mounts_buf, len, &ml)) {
        a7rp_rm.ro_verified = ml.is_ro ? 1u : 0u;
        a7rp_set_line(a7rp_rm.after_ro_line, &a7rp_rm.after_ro_len, &ml);
    }
    if (a7rp_rm.status == A7AP_RM_ST_OK) {
        if (a7rp_rm.ro_errno != 0u) a7rp_rm.status = A7AP_RM_ST_RO_FAILED;
        else if (!a7rp_rm.ro_verified) a7rp_rm.status = A7AP_RM_ST_RO_VERIFY_FAILED;
    }

    /* ---- 6. O_RDWR open probe after ro: must be EROFS again ----------- */
    if (a7rp_rm.status == A7AP_RM_ST_OK) {
        a7rp_rm.open_ro_attempted = 1u;
        fd = a7ap_openat(A7RP_AT_FDCWD, A7RP_P_PROBE_TARGET, A7RP_O_RDWR, 0);
        if (fd >= 0) {
            (void)a7ap_close(fd);
            a7rp_rm.open_ro_errno = 0u;
            a7rp_rm.status = A7AP_RM_ST_OPEN_RO_UNEXPECTED;
        } else {
            a7rp_rm.open_ro_errno = (u32)(-fd);
            if (a7rp_rm.open_ro_errno != A7AP_EROFS)
                a7rp_rm.status = A7AP_RM_ST_OPEN_RO_UNEXPECTED;
        }
    }
}

/* ==========================================================================
 * entry
 * ========================================================================== */
#ifndef A7AP_HOST_SHIM
__attribute__((visibility("default")))
#endif
void A7RP_ENTRY(void) {
    long rc;
    a7ap_rm_report_init(&a7rp_rm, A7AP_RM_KIND_PROBE);
    a7rp_rm.euid = (u32)a7ap_geteuid();
    a7rp_rm.pid = (u32)a7ap_getpid();
    if (a7rp_rm.euid != 0u) {
        a7rp_rm.status = A7AP_RM_ST_EUID;
        a7rp_emit_report();
        return;
    }
    rc = a7ap_unlinkat(A7RP_AT_FDCWD, A7RP_P_SELF, 0);
    (void)rc;
    a7rp_do_work();
    a7rp_emit_report();
}

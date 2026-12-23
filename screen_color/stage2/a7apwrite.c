/* a7apwrite.c — round7 stage2-remount "AP writer" payload (aarch64 ET_DYN, freestanding,
 * bare syscalls only, no libc / PLT / GOT / undefined symbols).
 *
 * Loaded by the Sony ILCE-7CR service process (euid 0) via
 * dlopen("/tmp/jiritsu/libJit.so"); ld.so calls _init() via DT_INIT.
 * Same execution model as the audited work/live/worker (a7cr-partdump.so),
 * round3/g1/g1write.c and the Studio 2.11 installer.
 *
 * Contract: see a7apwrite_logic.h (request "A7S2W001", 128 B header + N*16 B
 * window table + before blob + after blob; result "A7S2R001", 256 B always).
 *
 * WHITELIST — the ONLY three data paths this worker can ever open:
 *   target_id 0  /usr/lib/appFw.so
 *   target_id 1  /usr/share/app/string_english_func_j.uxc
 *   target_id 2  /usr/share/app/string_simplifiedchinese_func_j.uxc
 * (all three are files of the ext2 partition nflasha15, mounted at /usr on
 * the camera; the request only carries a target_id, never a path string.)
 * The only other paths it ever touches:
 *   /tmp/jiritsu/a7cr.s2.request  (O_RDONLY)
 *   /tmp/jiritsu/a7cr.s2.result   (O_WRONLY|O_CREAT|O_TRUNC, 0x241)
 *   /proc/mounts                  (O_RDONLY; read the /usr mount line)
 *   /tmp/jiritsu/a7cr.s2.remount  (O_WRONLY|O_CREAT|O_TRUNC, 0x241; A7S2M001)
 *   /tmp/jiritsu/libJit.so        (unlinkat, best effort self delete)
 *
 * stage2-remount delta (G1-AP attempt #1 failed at open(): EROFS because /usr
 * is mounted ro — docs/14 §4.1 T1 "`/usr` 需 remount rw→ro"):
 *   write mode only:  read /proc/mounts -> /usr line -> mount(MS_REMOUNT, rw)
 *   -> verify rw via /proc/mounts -> [the audited open/window/hash/rollback
 *   logic, UNCHANGED] -> mount(MS_REMOUNT, ro) -> verify ro.  Both try-sets
 *   are recorded in the A7S2M001 report; the A7S2R001 write result is unchanged.
 *
 * New vs g1write.c:
 *   - 3-target whitelist selected by target_id (not one hard-coded target)
 *   - before_len / after_len per window -> sparse edits AND whole-file
 *     extension/shrink (ftruncate64 syscall 46) for the variable-length UXC
 *     resources; the growth area must be fully supplied by after windows
 *   - rollback restores every before window, ftruncates back to the old size,
 *     fsyncs and re-verifies all before windows + the whole-file before sha
 *
 * Syscall numbers (Linux aarch64 asm-generic unistd.h; same set as the Studio
 * 2.11 installer / work/live worker, plus ftruncate):
 *   unlinkat=35, mount=40, ftruncate=46, openat=56, close=57, read=63, write=64,
 *   pread64=67, pwrite64=68, fstat=80, fsync=82, getpid=172, geteuid=175.
 * open flags: O_RDONLY=0, O_RDWR=2, O_WRONLY=1, O_CREAT=0100, O_TRUNC=01000
 *   -> only two write-open flag values ever appear: `0x241` (result) and `2`
 *      (target file, O_RDWR). AT_FDCWD=-100.
 *
 * Build: python3 build_a7apwrite.py  (clang -c + the g1 custom ELF packer).
 * Host x86_64 shim test: tests/run_tests.py.
 */
#include "a7apwrite_logic.h"
#include "a7apwrite_remount.h"
#include "a7ap_sha256.h"

/* ==========================================================================
 * syscall layer
 * ========================================================================== */
#ifdef A7AP_HOST_SHIM
/* Host test mode: POSIX implementations in tests/a7ap_host_shim.c (path
 * redirected to a temp root). Same return convention as Linux: >=0 or -errno. */
long a7ap_host_openat(long dirfd, const char *path, long flags, long mode);
long a7ap_host_close(long fd);
long a7ap_host_read(long fd, void *buf, long count);
long a7ap_host_write(long fd, const void *buf, long count);
long a7ap_host_pread(long fd, void *buf, long count, long offset);
long a7ap_host_pwrite(long fd, const void *buf, long count, long offset);
long a7ap_host_ftruncate(long fd, long length);
long a7ap_host_fsync(long fd);
long a7ap_host_fstat(long fd, void *st);
long a7ap_host_unlinkat(long dirfd, const char *path, long flags);
long a7ap_host_geteuid(void);
long a7ap_host_getpid(void);
long a7ap_host_mount(const char *source, const char *target,
                     const char *filesystemtype, long flags, const void *data);
#define a7ap_openat a7ap_host_openat
#define a7ap_close a7ap_host_close
#define a7ap_read a7ap_host_read
#define a7ap_write a7ap_host_write
#define a7ap_pread a7ap_host_pread
#define a7ap_pwrite a7ap_host_pwrite
#define a7ap_ftruncate a7ap_host_ftruncate
#define a7ap_fsync a7ap_host_fsync
#define a7ap_fstat a7ap_host_fstat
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
static inline long a7ap_pread(long fd, void *buf, long count, long offset) {
    return a7ap_sys6(67, fd, (long)buf, count, offset, 0, 0);
}
static inline long a7ap_pwrite(long fd, const void *buf, long count, long offset) {
    return a7ap_sys6(68, fd, (long)buf, count, offset, 0, 0);
}
static inline long a7ap_ftruncate(long fd, long length) {
    return a7ap_sys6(46, fd, length, 0, 0, 0, 0);
}
static inline long a7ap_fstat(long fd, void *st) {
    return a7ap_sys6(80, fd, (long)st, 0, 0, 0, 0);
}
static inline long a7ap_fsync(long fd) { return a7ap_sys6(82, fd, 0, 0, 0, 0, 0); }
static inline long a7ap_getpid(void) { return a7ap_sys6(172, 0, 0, 0, 0, 0, 0); }
static inline long a7ap_geteuid(void) { return a7ap_sys6(175, 0, 0, 0, 0, 0, 0); }
static inline long a7ap_unlinkat(long dirfd, const char *path, long flags) {
    return a7ap_sys6(35, dirfd, (long)path, flags, 0, 0, 0);
}
/* mount(2): source=x0 target=x1 fstype=x2 mountflags=x3 data=x4 (aarch64 #40) */
static inline long a7ap_mount(const char *source, const char *target,
                              const char *filesystemtype, long flags,
                              const void *data) {
    return a7ap_sys6(40, (long)source, (long)target, (long)filesystemtype, flags,
                     (long)data, 0);
}
#endif /* A7AP_HOST_SHIM */

#define A7AP_O_RDONLY 0
#define A7AP_O_WRONLY 1
#define A7AP_O_RDWR 2
#define A7AP_O_CREAT 0100    /* 0x40  */
#define A7AP_O_TRUNC 01000   /* 0x200 */
#define A7AP_AT_FDCWD (-100)
#define A7AP_MODE_0644 0644

/* entry symbol: _init on the camera (DT_INIT target), a7ap_host_entry in tests */
#ifdef A7AP_HOST_SHIM
#define A7AP_ENTRY a7ap_host_entry
#else
#define A7AP_ENTRY _init
#endif

/* ------------------------------------------------------------- paths */
static const char A7AP_P_REQUEST[] = "/tmp/jiritsu/a7cr.s2.request";
static const char A7AP_P_RESULT[] = "/tmp/jiritsu/a7cr.s2.result";
static const char A7AP_P_SELF[] = "/tmp/jiritsu/libJit.so";
static const char A7AP_P_REMOUNT[] = "/tmp/jiritsu/a7cr.s2.remount";
static const char A7AP_P_PROC_MOUNTS[] = "/proc/mounts";
static const char A7AP_P_USR[] = "/usr";
/* the three whitelisted data targets (nflasha15 ext2 is mounted at /usr) */
static const char A7AP_P_APPFW[] = "/usr/lib/appFw.so";
static const char A7AP_P_UXC_EN[] = "/usr/share/app/string_english_func_j.uxc";
static const char A7AP_P_UXC_ZH[] = "/usr/share/app/string_simplifiedchinese_func_j.uxc";

static const char *a7ap_target_path(u32 target_id) {
    switch (target_id) {
    case A7AP_TARGET_APPFW: return A7AP_P_APPFW;
    case A7AP_TARGET_UXC_EN: return A7AP_P_UXC_EN;
    case A7AP_TARGET_UXC_ZH: return A7AP_P_UXC_ZH;
    default: return 0;
    }
}

/* ------------------------------------------------------- static storage */
static u8 a7ap_req_buf[A7AP_REQ_BUF_CAP];
static u8 a7ap_io_buf[65536];
static u8 a7ap_winbuf[A7AP_MAX_WINDOW_LEN];
static u8 a7ap_res_raw[A7AP_RES_SIZE];
static struct a7ap_result a7ap_r;
static u8 a7ap_mounts_buf[8192];
static u8 a7ap_rm_raw[A7AP_RM_SIZE];
static struct a7ap_remount_report a7ap_rm;

/* ==========================================================================
 * small IO helpers
 * ========================================================================== */
static int a7ap_write_all(long fd, const u8 *buf, u32 n, u32 *err) {
    u32 off = 0;
    while (off < n) {
        long w = a7ap_write(fd, buf + off, (long)(n - off));
        if (w < 0) {
            if (w == -A7AP_EINTR) continue;
            *err = (u32)(-w);
            return -1;
        }
        if (w == 0) {
            *err = 0;
            return -1;
        }
        off += (u32)w;
    }
    return 0;
}

static int a7ap_pread_exact(long fd, u8 *buf, u32 n, u64 off, u32 *err) {
    u32 done = 0, retries = 0;
    while (done < n) {
        long v = a7ap_pread(fd, buf + done, (long)(n - done), (long)(off + done));
        if (v < 0) {
            if (v == -A7AP_EINTR && retries++ < 4u) continue;
            *err = (u32)(-v);
            return -1;
        }
        if (v == 0 || (u64)v > (u64)(n - done)) {
            *err = 0;   /* unexpected EOF / impossible count */
            return -1;
        }
        done += (u32)v;
    }
    return 0;
}

static int a7ap_pwrite_exact(long fd, const u8 *buf, u32 n, u64 off, u32 *err) {
    u32 done = 0, retries = 0;
    while (done < n) {
        long v = a7ap_pwrite(fd, buf + done, (long)(n - done), (long)(off + done));
        if (v < 0) {
            if (v == -A7AP_EINTR && retries++ < 4u) continue;
            *err = (u32)(-v);
            return -1;
        }
        if (v == 0 || (u64)v > (u64)(n - done)) {
            *err = 0;
            return -1;
        }
        done += (u32)v;
    }
    return 0;
}

static int a7ap_fsync_retry(long fd, u32 *err) {
    u32 retries = 0;
    for (;;) {
        long v = a7ap_fsync(fd);
        if (v == 0) return 0;
        if (v == -A7AP_EINTR && retries++ < 4u) continue;
        *err = (u32)(-v);
        return -1;
    }
}

static int a7ap_ftruncate_retry(long fd, u64 length, u32 *err) {
    u32 retries = 0;
    for (;;) {
        long v = a7ap_ftruncate(fd, (long)length);
        if (v == 0) return 0;
        if (v == -A7AP_EINTR && retries++ < 4u) continue;
        *err = (u32)(-v);
        return -1;
    }
}

static int a7ap_hash_file(long fd, u64 size, u8 out[32], u32 *err) {
    SHA256 s;
    u64 at = 0;
    sha_init(&s);
    while (at < size) {
        u32 n = (size - at) > (u64)sizeof(a7ap_io_buf) ? (u32)sizeof(a7ap_io_buf)
                                                       : (u32)(size - at);
        if (a7ap_pread_exact(fd, a7ap_io_buf, n, at, err) != 0) return -1;
        sha_add(&s, a7ap_io_buf, n);
        at += (u64)n;
    }
    sha_end(&s, out);
    return 0;
}

/* read the whole request file into a7ap_req_buf (up to A7AP_REQ_BUF_CAP). */
static u32 a7ap_read_request(u32 *out_len, u32 *err) {
    long fd = a7ap_openat(A7AP_AT_FDCWD, A7AP_P_REQUEST, A7AP_O_RDONLY, 0);
    u32 len = 0;
    *out_len = 0;
    *err = 0;
    if (fd < 0) {
        *err = (u32)(-fd);
        return A7AP_ST_ERR_REQ_READ;
    }
    while (len < A7AP_REQ_BUF_CAP) {
        long n = a7ap_read(fd, a7ap_req_buf + len, (long)(A7AP_REQ_BUF_CAP - len));
        if (n < 0) {
            if (n == -A7AP_EINTR) continue;
            *err = (u32)(-n);
            (void)a7ap_close(fd);
            return A7AP_ST_ERR_REQ_READ;
        }
        if (n == 0) break;
        len += (u32)n;
    }
    (void)a7ap_close(fd);
    *out_len = len;
    if (len == A7AP_REQ_BUF_CAP) return A7AP_ST_ERR_PARAM; /* >= cap: impossible valid request */
    return A7AP_ST_OK;
}

/* write the 256 B result (best effort; result is the only error channel). */
static void a7ap_emit_result(void) {
    u32 err = 0;
    long fd;
    a7ap_res_serialize(a7ap_res_raw, &a7ap_r);
    fd = a7ap_openat(A7AP_AT_FDCWD, A7AP_P_RESULT,
                     A7AP_O_WRONLY | A7AP_O_CREAT | A7AP_O_TRUNC, A7AP_MODE_0644);
    if (fd < 0) return;
    (void)a7ap_write_all(fd, a7ap_res_raw, A7AP_RES_SIZE, &err);
    (void)a7ap_fsync_retry(fd, &err);
    (void)a7ap_close(fd);
}

/* ==========================================================================
 * stage2-remount: /usr ro <-> rw (G1-AP EROFS fix)
 *
 *   read /proc/mounts -> find the "/usr" line -> rebuild MS_* flags from its
 *   option names -> mount(NULL, "/usr", NULL, MS_REMOUNT | flags, NULL)
 *   -> re-read /proc/mounts to verify -> ... -> remount back to ro -> verify.
 *
 * Every outcome is recorded in a7ap_rm (A7S2M001, 896 B) which is written to
 * /tmp/jiritsu/a7cr.s2.remount *before* the A7S2R001 result file, so the
 * driver can read it as soon as the result appears.
 * ========================================================================== */
static void a7ap_rm_set_line(u8 *dst, u32 *dst_len, const struct a7ap_mount_line *ml) {
    u32 i, n = ml->line_len;
    if (n > A7AP_RM_MAX_LINE) n = A7AP_RM_MAX_LINE;
    for (i = 0; i < n; i++) dst[i] = (u8)ml->line[i];
    for (; i < A7AP_RM_LINE_CAP; i++) dst[i] = 0u;
    *dst_len = n;
}

/* read() the whole /proc/mounts into a7ap_mounts_buf (NUL-terminated).
 * Returns 0 on success (len_out = bytes read) or -1 on error (err = errno). */
static int a7ap_read_mounts(u32 *len_out, u32 *err) {
    long fd;
    u32 len = 0u, retries = 0u;
    *len_out = 0u;
    *err = 0u;
    fd = a7ap_openat(A7AP_AT_FDCWD, A7AP_P_PROC_MOUNTS, A7AP_O_RDONLY, 0);
    if (fd < 0) {
        *err = (u32)(-fd);
        return -1;
    }
    while (len + 1u < (u32)sizeof(a7ap_mounts_buf)) {
        long n = a7ap_read(fd, a7ap_mounts_buf + len,
                           (long)((u32)sizeof(a7ap_mounts_buf) - 1u - len));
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
    a7ap_mounts_buf[len] = 0u;
    *len_out = len;
    return 0;
}

/* Read /proc/mounts, find /usr, remount it rw, verify.  Returns 0 on success
 * (report.status == OK); on failure -1 with report.status/rw_errno set. */
static int a7ap_remount_rw_usr(struct a7ap_remount_report *rm) {
    struct a7ap_mount_line ml;
    u32 len = 0u, err = 0u;
    long rc;

    if (a7ap_read_mounts(&len, &err) != 0) {
        rm->mounts_read_errno = err;
        rm->status = A7AP_RM_ST_MOUNTS_UNREADABLE;
        return -1;
    }
    rm->mounts_bytes = len;
    if (!a7ap_rm_find_usr((const char *)a7ap_mounts_buf, len, &ml)) {
        rm->status = A7AP_RM_ST_USR_NOT_FOUND;
        return -1;
    }
    rm->usr_found = 1u;
    rm->initial_ro = ml.is_ro;
    a7ap_rm_set_line(rm->before_line, &rm->before_len, &ml);
    rm->rw_flags = ml.flags & ~A7AP_MS_RDONLY;
    rm->ro_flags = ml.flags | A7AP_MS_RDONLY;

    rm->rw_attempted = 1u;
    rc = a7ap_mount((const char *)0, A7AP_P_USR, (const char *)0,
                    (long)(rm->rw_flags | A7AP_MS_REMOUNT), (const void *)0);
    if (rc < 0) rm->rw_errno = (u32)(-rc);

    /* re-read /proc/mounts: the /usr line must no longer carry "ro" */
    if (a7ap_read_mounts(&len, &err) == 0
        && a7ap_rm_find_usr((const char *)a7ap_mounts_buf, len, &ml)) {
        rm->rw_verified = ml.is_ro ? 0u : 1u;
        a7ap_rm_set_line(rm->after_rw_line, &rm->after_rw_len, &ml);
    } else {
        rm->rw_verified = 0u;
    }
    if (rm->rw_errno != 0u) {
        rm->status = A7AP_RM_ST_RW_FAILED;
        return -1;
    }
    if (!rm->rw_verified) {
        rm->status = A7AP_RM_ST_RW_VERIFY_FAILED;
        return -1;
    }
    rm->status = A7AP_RM_ST_OK;
    return 0;
}

/* Remount /usr back to ro and verify.  Always attempted once /usr was found
 * (also when the rw remount or the write itself failed: "无论成败"). */
static void a7ap_remount_ro_usr(struct a7ap_remount_report *rm) {
    struct a7ap_mount_line ml;
    u32 len = 0u, err = 0u;
    long rc;
    if (!rm->usr_found || rm->ro_flags == 0u) return;
    rm->ro_attempted = 1u;
    rc = a7ap_mount((const char *)0, A7AP_P_USR, (const char *)0,
                    (long)(rm->ro_flags | A7AP_MS_REMOUNT), (const void *)0);
    if (rc < 0) rm->ro_errno = (u32)(-rc);
    if (a7ap_read_mounts(&len, &err) == 0
        && a7ap_rm_find_usr((const char *)a7ap_mounts_buf, len, &ml)) {
        rm->ro_verified = ml.is_ro ? 1u : 0u;
        a7ap_rm_set_line(rm->after_ro_line, &rm->after_ro_len, &ml);
    } else {
        rm->ro_verified = 0u;
    }
    /* Only downgrade a clean remount status; a primary rw failure keeps its
     * status and the ro_* fields independently record the restore result. */
    if (rm->status == A7AP_RM_ST_OK) {
        if (rm->ro_errno != 0u) rm->status = A7AP_RM_ST_RO_FAILED;
        else if (!rm->ro_verified) rm->status = A7AP_RM_ST_RO_VERIFY_FAILED;
    }
}

/* write the 896 B A7S2M001 remount report (best effort). */
static void a7ap_emit_remount_report(void) {
    u32 err = 0u;
    long fd;
    a7ap_rm_report_serialize(a7ap_rm_raw, &a7ap_rm);
    fd = a7ap_openat(A7AP_AT_FDCWD, A7AP_P_REMOUNT,
                     A7AP_O_WRONLY | A7AP_O_CREAT | A7AP_O_TRUNC, A7AP_MODE_0644);
    if (fd < 0) return;
    (void)a7ap_write_all(fd, a7ap_rm_raw, A7AP_RM_SIZE, &err);
    (void)a7ap_fsync_retry(fd, &err);
    (void)a7ap_close(fd);
}

/* ==========================================================================
 * main logic
 * ========================================================================== */
static void a7ap_do_work(void) {
    struct a7ap_request q;
    struct a7ap_stat st;
    const char *path;
    long fd;
    long fr;
    u32 status = A7AP_ST_OK, err = 0;
    u32 i;
    u8 rb_hash[32];

    /* ---- 1. read + validate request ---------------------------------- */
    a7ap_r.phase = A7AP_PHASE_REQ_READ;
    status = a7ap_read_request(&a7ap_r.request_bytes, &err);
    if (status != A7AP_ST_OK) {
        a7ap_r.status = status;
        a7ap_r.errno_value = err;
        return;
    }
    status = a7ap_req_parse(a7ap_req_buf, a7ap_r.request_bytes, &q);
    if (status != A7AP_ST_OK) {
        a7ap_r.status = status;
        a7ap_r.errno_value = 0;
        return;
    }
    a7ap_r.mode = q.mode;
    a7ap_r.target_id = q.target_id;
    a7ap_r.flags = q.flags;
    a7ap_r.window_count = q.window_count;
    a7ap_r.window_before_bytes = q.total_before;
    a7ap_r.window_after_bytes = q.total_after;
    a7ap_r.zero_change = (q.flags & A7AP_FLAG_ZERO_CHANGE) ? 1u : 0u;
    for (i = 0; i < 32u; i++) {
        a7ap_r.expected_before_sha[i] = q.raw[A7AP_REQ_OFF_EXPECT_BEFORE + i];
        a7ap_r.expected_after_sha[i] = q.raw[A7AP_REQ_OFF_EXPECT_AFTER + i];
    }
    a7ap_rm.target_id = q.target_id;
    a7ap_rm.mode = q.mode;

    /* ---- 2. resolve target; write mode: remount /usr rw first --------- */
    a7ap_r.phase = A7AP_PHASE_FILE_OPEN;
    path = a7ap_target_path(q.target_id);
    if (!path) {
        a7ap_r.status = A7AP_ST_ERR_TARGET;
        return;
    }
    if (q.mode == A7AP_MODE_WRITE) {
        a7ap_r.phase = A7AP_PHASE_REMOUNT_RW;
        if (a7ap_remount_rw_usr(&a7ap_rm) != 0) {
            a7ap_r.status = A7AP_ST_ERR_REMOUNT_RW;
            a7ap_r.errno_value = a7ap_rm.rw_errno ? a7ap_rm.rw_errno
                                                   : a7ap_rm.mounts_read_errno;
            goto finish;   /* finish restores ro if the rw attempt was made */
        }
        a7ap_r.phase = A7AP_PHASE_FILE_OPEN;
    }
    fd = a7ap_openat(A7AP_AT_FDCWD, path,
                     (q.mode == A7AP_MODE_WRITE) ? A7AP_O_RDWR : A7AP_O_RDONLY, 0);
    if (fd < 0) {
        a7ap_r.status = A7AP_ST_ERR_OPEN;
        a7ap_r.errno_value = (u32)(-fd);
        goto finish;
    }
    fr = a7ap_fstat(fd, &st);
    if (fr < 0) {
        a7ap_r.status = A7AP_ST_ERR_STAT;
        a7ap_r.errno_value = (u32)(-fr);
        (void)a7ap_close(fd);
        goto finish;
    }
    a7ap_r.file_size_before = (u64)st.st_size;
    a7ap_r.inode = st.st_ino;
    a7ap_r.st_blocks_after = st.st_blocks;
    if ((st.st_mode & 0170000u) != 0100000u || st.st_size != (i64)q.file_size_before) {
        a7ap_r.status = A7AP_ST_ERR_FILE_SIZE;
        (void)a7ap_close(fd);
        goto finish;
    }

    /* ---- 3. whole-file before sha ------------------------------------ */
    a7ap_r.phase = A7AP_PHASE_BEFORE_SHA;
    if (a7ap_hash_file(fd, q.file_size_before, a7ap_r.before_sha, &err) != 0) {
        a7ap_r.status = A7AP_ST_ERR_PREAD;
        a7ap_r.errno_value = err;
        (void)a7ap_close(fd);
        goto finish;
    }
    if (!a7ap_same(a7ap_r.before_sha, q.raw + A7AP_REQ_OFF_EXPECT_BEFORE, 32u)) {
        a7ap_r.status = A7AP_ST_ERR_BEFORE_SHA;
        (void)a7ap_close(fd);
        goto finish;
    }

    /* ---- 4. per-window before bytes ---------------------------------- */
    a7ap_r.phase = A7AP_PHASE_BEFORE_WINDOWS;
    for (i = 0; i < q.window_count; i++) {
        u32 bl = a7ap_win_before_len(&q, i);
        u64 off = a7ap_win_offset(&q, i);
        if (bl == 0u) continue;   /* append-only window: no pre-image */
        if (a7ap_pread_exact(fd, a7ap_winbuf, bl, off, &err) != 0) {
            a7ap_r.status = A7AP_ST_ERR_PREAD;
            a7ap_r.errno_value = err;
            (void)a7ap_close(fd);
            goto finish;
        }
        if (!a7ap_same(a7ap_winbuf, a7ap_win_before(&q, i), bl)) {
            a7ap_r.status = A7AP_ST_ERR_WINDOW_BEFORE;
            (void)a7ap_close(fd);
            goto finish;
        }
    }

    if (q.mode == A7AP_MODE_VERIFY_ONLY) {
        /* verify-only: no write at all; after_sha := before_sha */
        for (i = 0; i < 32u; i++) a7ap_r.after_sha[i] = a7ap_r.before_sha[i];
        a7ap_r.phase = A7AP_PHASE_DONE;
        a7ap_r.status = A7AP_ST_OK;
        (void)a7ap_close(fd);
        return;
    }

    /* ---- 5. resize (grow first) + pwrite every after window ---------- */
    a7ap_r.phase = A7AP_PHASE_WRITE;
    if (q.file_size_after > q.file_size_before) {
        if (a7ap_ftruncate_retry(fd, q.file_size_after, &err) != 0) {
            a7ap_r.status = A7AP_ST_ERR_TRUNCATE;
            a7ap_r.errno_value = err;
            goto rollback;
        }
    }
    for (i = 0; i < q.window_count; i++) {
        u32 al = a7ap_win_after_len(&q, i);
        u64 off = a7ap_win_offset(&q, i);
        if (al == 0u) continue;   /* truncate-only window */
        if (a7ap_pwrite_exact(fd, a7ap_win_after(&q, i), al, off, &err) != 0) {
            a7ap_r.status = A7AP_ST_ERR_PWRITE;
            a7ap_r.errno_value = err;
            goto rollback;
        }
        a7ap_r.writes++;
    }
    if (q.file_size_after < q.file_size_before) {
        if (a7ap_ftruncate_retry(fd, q.file_size_after, &err) != 0) {
            a7ap_r.status = A7AP_ST_ERR_TRUNCATE;
            a7ap_r.errno_value = err;
            goto rollback;
        }
    }

    /* ---- 6. fsync ---------------------------------------------------- */
    a7ap_r.phase = A7AP_PHASE_FSYNC;
    if (a7ap_fsync_retry(fd, &err) != 0) {
        a7ap_r.status = A7AP_ST_ERR_FSYNC;
        a7ap_r.errno_value = err;
        goto rollback;
    }

    /* ---- 7. size/inode + per-window readback == after ---------------- */
    a7ap_r.phase = A7AP_PHASE_READBACK;
    fr = a7ap_fstat(fd, &st);
    if (fr < 0) {
        a7ap_r.status = A7AP_ST_ERR_STAT;
        a7ap_r.errno_value = (u32)(-fr);
        goto rollback;
    }
    a7ap_r.file_size_after = (u64)st.st_size;
    a7ap_r.st_blocks_after = st.st_blocks;
    if (st.st_ino != a7ap_r.inode) {
        a7ap_r.status = A7AP_ST_ERR_INODE;
        goto rollback;
    }
    if (st.st_size != (i64)q.file_size_after) {
        a7ap_r.status = A7AP_ST_ERR_SIZE_AFTER;
        goto rollback;
    }
    for (i = 0; i < q.window_count; i++) {
        u32 al = a7ap_win_after_len(&q, i);
        u64 off = a7ap_win_offset(&q, i);
        if (al == 0u) continue;
        if (a7ap_pread_exact(fd, a7ap_winbuf, al, off, &err) != 0) {
            a7ap_r.status = A7AP_ST_ERR_PREAD;
            a7ap_r.errno_value = err;
            goto rollback;
        }
        if (!a7ap_same(a7ap_winbuf, a7ap_win_after(&q, i), al)) {
            a7ap_r.status = A7AP_ST_ERR_WINDOW_READBACK;
            goto rollback;
        }
        a7ap_r.readback_windows_ok++;
        a7ap_r.readback_bytes += al;
    }

    /* ---- 8. whole-file after sha ------------------------------------- */
    a7ap_r.phase = A7AP_PHASE_AFTER_SHA;
    if (a7ap_hash_file(fd, q.file_size_after, a7ap_r.after_sha, &err) != 0) {
        a7ap_r.status = A7AP_ST_ERR_PREAD;
        a7ap_r.errno_value = err;
        goto rollback;
    }
    if (!a7ap_same(a7ap_r.after_sha, q.raw + A7AP_REQ_OFF_EXPECT_AFTER, 32u)) {
        a7ap_r.status = A7AP_ST_ERR_AFTER_SHA;
        goto rollback;
    }
    if ((q.flags & A7AP_FLAG_ZERO_CHANGE) &&
        !a7ap_same(a7ap_r.after_sha, a7ap_r.before_sha, 32u)) {
        a7ap_r.status = A7AP_ST_ERR_AFTER_SHA;
        goto rollback;
    }

    a7ap_r.status = A7AP_ST_OK;
    (void)a7ap_close(fd);
    a7ap_r.phase = A7AP_PHASE_REMOUNT_RO;
    goto finish;

rollback:
    /* ---- 9. failure after the file was touched: restore before -------- */
    a7ap_r.phase = A7AP_PHASE_ROLLBACK;
    {
        int bad = 0;
        u32 rb_err = 0;
        u32 k;
        /* Restore EVERY before window (idempotent: they were validated). */
        for (k = 0; k < q.window_count; k++) {
            u32 bl = a7ap_win_before_len(&q, k);
            u64 off = a7ap_win_offset(&q, k);
            if (bl == 0u) continue;
            if (a7ap_pwrite_exact(fd, a7ap_win_before(&q, k), bl, off, &rb_err) != 0)
                bad = 1;
        }
        /* Restore the original length (undo grow, or finish undoing shrink
         * after the truncated tail was written back above). */
        if (a7ap_ftruncate_retry(fd, q.file_size_before, &rb_err) != 0) bad = 1;
        if (a7ap_fsync_retry(fd, &rb_err) != 0) bad = 1;
        for (k = 0; k < q.window_count; k++) {
            u32 bl = a7ap_win_before_len(&q, k);
            u64 off = a7ap_win_offset(&q, k);
            if (bl == 0u) continue;
            if (a7ap_pread_exact(fd, a7ap_winbuf, bl, off, &rb_err) != 0 ||
                !a7ap_same(a7ap_winbuf, a7ap_win_before(&q, k), bl)) {
                bad = 1;
                continue;
            }
            a7ap_r.rollback_windows_ok++;
        }
        if (a7ap_hash_file(fd, q.file_size_before, rb_hash, &rb_err) != 0) {
            bad = 1;
        } else if (!a7ap_same(rb_hash, a7ap_r.before_sha, 32u)) {
            bad = 1;
        }
        if (!bad) {
            /* whole file is back to the pre-write bytes: record that hash */
            for (k = 0; k < 32u; k++) a7ap_r.after_sha[k] = rb_hash[k];
        }
        fr = a7ap_fstat(fd, &st);
        if (fr == 0) {
            a7ap_r.file_size_after = (u64)st.st_size;
            a7ap_r.st_blocks_after = st.st_blocks;
        } else {
            a7ap_r.file_size_after = q.file_size_before;
        }
        a7ap_r.rollback_status = bad ? A7AP_ST_ERR_ROLLBACK : A7AP_ST_OK;
    }
    (void)a7ap_close(fd);
    goto finish;

finish:
    /* ---- 10. write mode: remount /usr back to ro, whatever happened ---- */
    if (q.mode == A7AP_MODE_WRITE) {
        int main_ok = (a7ap_r.status == A7AP_ST_OK);
        a7ap_remount_ro_usr(&a7ap_rm);
        if (main_ok) {
            if (a7ap_rm.status != A7AP_RM_ST_OK) {
                a7ap_r.status = A7AP_ST_ERR_REMOUNT_RO;
                a7ap_r.errno_value = a7ap_rm.ro_errno;
            } else {
                a7ap_r.phase = A7AP_PHASE_DONE;
            }
        }
    }
}

/* ==========================================================================
 * entry: called by ld.so with no arguments (DT_INIT).
 * ========================================================================== */
#ifndef A7AP_HOST_SHIM
__attribute__((visibility("default")))
#endif
void A7AP_ENTRY(void) {
    long rc;
    a7ap_result_init(&a7ap_r);
    a7ap_rm_report_init(&a7ap_rm, A7AP_RM_KIND_WRITE);
    a7ap_r.euid = (u64)a7ap_geteuid();
    a7ap_r.pid = (u64)a7ap_getpid();
    a7ap_rm.euid = (u32)a7ap_r.euid;
    a7ap_rm.pid = (u32)a7ap_r.pid;

    if (a7ap_r.euid != 0u) {
        a7ap_r.status = A7AP_ST_ERR_EUID;
        a7ap_rm.status = A7AP_RM_ST_EUID;
        a7ap_rm.phase = a7ap_r.phase;
        a7ap_emit_remount_report();
        a7ap_emit_result();
        return;
    }

    /* best-effort self delete (same as the audited dump worker). Record only. */
    rc = a7ap_unlinkat(A7AP_AT_FDCWD, A7AP_P_SELF, 0);
    a7ap_r.cleanup_status = (rc < 0) ? (u32)(-rc) : 0u;

    a7ap_do_work();
    a7ap_rm.phase = a7ap_r.phase;
    a7ap_emit_remount_report();   /* report first: the result's presence means it is complete */
    a7ap_emit_result();
}

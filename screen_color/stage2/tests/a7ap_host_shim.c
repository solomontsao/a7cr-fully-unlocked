/* a7ap_host_shim.c — POSIX implementations of the aarch64 syscalls a7apwrite.c
 * uses, redirected under a temp root (see a7ap_host_shim.h).
 *
 * Flags mapping mirrors the worker's only three legal open flag values:
 *   0      -> O_RDONLY
 *   2      -> O_RDWR
 *   0x241  -> O_WRONLY|O_CREAT|O_TRUNC
 * Any other value is recorded in a7ap_shim_bad_open_flags() and fails with -EINVAL.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "a7ap_host_shim.h"
#include "a7apwrite_logic.h"
#include "a7apwrite_remount.h"

#define SHIM_MAX_OPENS 256
#define SHIM_MAX_PATH 900

static char a7ap_root[SHIM_MAX_PATH];
static long a7ap_fake_euid = 0;
static int a7ap_fail_pwrite_at = 0, a7ap_fail_pread_at = 0, a7ap_fail_fsync_at = 0;
static int a7ap_fail_ftruncate_at = 0;
static int a7ap_corrupt_pread_at = 0;
static int a7ap_pwrite_calls = 0, a7ap_pread_calls = 0, a7ap_fsync_calls = 0;
static int a7ap_ftruncate_calls = 0;
static int a7ap_open_calls = 0;
static char a7ap_open_paths[SHIM_MAX_OPENS][256];
static long a7ap_open_flags[SHIM_MAX_OPENS];
static int a7ap_bad_open_flags = 0;
static int a7ap_mount_calls = 0;
static long a7ap_mount_last_flags = 0;
static int a7ap_fail_mount_at = 0;
static long a7ap_fail_mount_errno = EPERM;
static int a7ap_mount_noop_at = 0;

void a7ap_shim_init(const char *root) {
    snprintf(a7ap_root, sizeof(a7ap_root), "%s", root);
    a7ap_shim_reset_faults();
}

void a7ap_shim_reset_faults(void) {
    a7ap_fail_pwrite_at = a7ap_fail_pread_at = a7ap_fail_fsync_at = 0;
    a7ap_fail_ftruncate_at = 0;
    a7ap_corrupt_pread_at = 0;
    a7ap_pwrite_calls = a7ap_pread_calls = a7ap_fsync_calls = 0;
    a7ap_ftruncate_calls = 0;
    a7ap_open_calls = 0;
    a7ap_bad_open_flags = 0;
    a7ap_mount_calls = 0;
    a7ap_mount_last_flags = 0;
    a7ap_fail_mount_at = 0;
    a7ap_fail_mount_errno = EPERM;
    a7ap_mount_noop_at = 0;
    a7ap_fake_euid = 0;
}

void a7ap_shim_set_euid(long euid) { a7ap_fake_euid = euid; }
void a7ap_shim_fail_mount_at(int call) { a7ap_fail_mount_at = call; }
void a7ap_shim_fail_mount_errno(long err) { a7ap_fail_mount_errno = err; }
void a7ap_shim_mount_noop_at(int call) { a7ap_mount_noop_at = call; }
void a7ap_shim_fail_pwrite_at(int call) { a7ap_fail_pwrite_at = call; }
void a7ap_shim_fail_pread_at(int call) { a7ap_fail_pread_at = call; }
void a7ap_shim_fail_fsync_at(int call) { a7ap_fail_fsync_at = call; }
void a7ap_shim_fail_ftruncate_at(int call) { a7ap_fail_ftruncate_at = call; }
void a7ap_shim_corrupt_pread_at(int call) { a7ap_corrupt_pread_at = call; }
int a7ap_shim_pwrite_calls(void) { return a7ap_pwrite_calls; }
int a7ap_shim_pread_calls(void) { return a7ap_pread_calls; }
int a7ap_shim_fsync_calls(void) { return a7ap_fsync_calls; }
int a7ap_shim_ftruncate_calls(void) { return a7ap_ftruncate_calls; }
int a7ap_shim_open_calls(void) { return a7ap_open_calls; }
int a7ap_shim_bad_open_flags(void) { return a7ap_bad_open_flags; }
int a7ap_shim_mount_calls(void) { return a7ap_mount_calls; }
long a7ap_shim_mount_last_flags(void) { return a7ap_mount_last_flags; }

const char *a7ap_shim_open_path(int i) {
    if (i < 0 || i >= a7ap_open_calls || i >= SHIM_MAX_OPENS) return "";
    return a7ap_open_paths[i];
}
long a7ap_shim_open_flags(int i) {
    if (i < 0 || i >= a7ap_open_calls || i >= SHIM_MAX_OPENS) return -1;
    return a7ap_open_flags[i];
}

/* Translate an allow-listed Linux path to the sandbox path. Returns 1 on
 * success, 0 if the path is not one of the six known worker paths. */
static int translate(const char *path, char *out, size_t cap) {
    if (strcmp(path, "/usr/lib/appFw.so") == 0) {
        snprintf(out, cap, "%s/usr/lib/appFw.so", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/usr/share/app/string_english_func_j.uxc") == 0) {
        snprintf(out, cap, "%s/usr/share/app/string_english_func_j.uxc", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/usr/share/app/string_simplifiedchinese_func_j.uxc") == 0) {
        snprintf(out, cap, "%s/usr/share/app/string_simplifiedchinese_func_j.uxc", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/tmp/jiritsu/a7cr.s2.request") == 0) {
        snprintf(out, cap, "%s/tmp/jiritsu/a7cr.s2.request", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/tmp/jiritsu/a7cr.s2.result") == 0) {
        snprintf(out, cap, "%s/tmp/jiritsu/a7cr.s2.result", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/tmp/jiritsu/libJit.so") == 0) {
        snprintf(out, cap, "%s/tmp/jiritsu/libJit.so", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/tmp/jiritsu/a7cr.s2.remount") == 0) {
        snprintf(out, cap, "%s/tmp/jiritsu/a7cr.s2.remount", a7ap_root);
        return 1;
    }
    if (strcmp(path, "/proc/mounts") == 0) {
        snprintf(out, cap, "%s/proc/mounts", a7ap_root);
        return 1;
    }
    return 0;
}

/* ------------------------------------------------------------------------
 * stage2-remount: mock /usr mount state lives in <root>/proc/mounts.
 * a7ap_host_mount() emulates mount(2) MS_REMOUNT: the /usr option list is
 * rebuilt from the numeric flags the worker passed (so a lost noatime/
 * nodiratime/sync is visible in the next read), and O_RDWR opens under /usr
 * return -EROFS while that line says "ro" (what the camera did on G1-AP #1).
 * ---------------------------------------------------------------------- */
static int shim_read_mounts(char *buf, size_t cap, size_t *len_out) {
    char hp[SHIM_MAX_PATH];
    FILE *f;
    size_t n;
    snprintf(hp, sizeof(hp), "%s/proc/mounts", a7ap_root);
    f = fopen(hp, "rb");
    if (!f) return -1;
    n = fread(buf, 1, cap - 1, f);
    fclose(f);
    buf[n] = '\0';
    *len_out = n;
    return 0;
}

static int shim_usr_is_ro(void) {
    char buf[16384];
    size_t n = 0;
    struct a7ap_mount_line ml;
    if (shim_read_mounts(buf, sizeof(buf), &n) != 0) return 0;
    if (!a7ap_rm_find_usr(buf, (u32)n, &ml)) return 0;
    return ml.is_ro ? 1 : 0;
}

static void shim_opt_add(char *opts, size_t cap, size_t *used, long flags,
                         long bit, const char *name) {
    if (flags & bit) {
        size_t u = *used;
        if (u < cap) {
            int w = snprintf(opts + u, cap - u, ",%s", name);
            if (w > 0) *used = u + (size_t)w;
        }
    }
}

static int shim_usr_rewrite_mounts(long flags) {
    char buf[16384], out[16384], opts[256], hp[SHIM_MAX_PATH];
    size_t n = 0, pos, ls = 0, le = 0, os = 0, oe = 0, used = 0, olen, total;
    int found = 0;
    FILE *f;
    if (shim_read_mounts(buf, sizeof(buf), &n) != 0) return -1;
    pos = 0;
    while (pos < n) {
        size_t l = pos, e = pos, p, f2s = 0, f2e = 0, f4s = 0, f4e = 0;
        int field = 0;
        while (e < n && buf[e] != '\n') e++;
        p = l;
        while (p < e) {
            size_t ss;
            while (p < e && (buf[p] == ' ' || buf[p] == '\t')) p++;
            if (p >= e) break;
            ss = p;
            while (p < e && buf[p] != ' ' && buf[p] != '\t') p++;
            field++;
            if (field == 2) { f2s = ss; f2e = p; }
            else if (field == 4) { f4s = ss; f4e = p; }
        }
        if (field >= 4 && f2e - f2s == 4 && memcmp(buf + f2s, "/usr", 4) == 0) {
            ls = l; le = e; os = f4s; oe = f4e; found = 1; break;
        }
        pos = e + 1;
    }
    if (!found) return -1;
    (void)ls;
    used = (size_t)snprintf(opts, sizeof(opts), "%s",
                            (flags & A7AP_MS_RDONLY) ? "ro" : "rw");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_NOSUID, "nosuid");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_NODEV, "nodev");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_NOEXEC, "noexec");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_NODIRATIME, "nodiratime");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_NOATIME, "noatime");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_SYNCHRONOUS, "sync");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_DIRSYNC, "dirsync");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_MANDLOCK, "mand");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_RELATIME, "relatime");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_STRICTATIME, "strictatime");
    shim_opt_add(opts, sizeof(opts), &used, flags, A7AP_MS_LAZYTIME, "lazytime");
    olen = used;
    if (os + olen + (le - oe) + (n - le) + 1 >= sizeof(out)) return -1;
    memcpy(out, buf, os);
    memcpy(out + os, opts, olen);
    memcpy(out + os + olen, buf + oe, le - oe);
    memcpy(out + os + olen + (le - oe), buf + le, n - le);
    total = os + olen + (le - oe) + (n - le);
    out[total] = '\0';
    snprintf(hp, sizeof(hp), "%s/proc/mounts", a7ap_root);
    f = fopen(hp, "wb");
    if (!f) return -1;
    if (fwrite(out, 1, total, f) != total) { fclose(f); return -1; }
    fclose(f);
    return 0;
}

long a7ap_host_mount(const char *source, const char *target,
                     const char *filesystemtype, long flags, const void *data) {
    int call = ++a7ap_mount_calls;
    (void)source;
    (void)filesystemtype;
    (void)data;
    a7ap_mount_last_flags = flags;
    if (a7ap_fail_mount_at && call == a7ap_fail_mount_at)
        return -a7ap_fail_mount_errno;
    if (!target || strcmp(target, "/usr") != 0) return -ENOENT;
    if (a7ap_mount_noop_at && call == a7ap_mount_noop_at) return 0; /* accepted, no state change */
    if (shim_usr_rewrite_mounts(flags) != 0) return -EIO;
    return 0;
}

long a7ap_host_openat(long dirfd, const char *path, long flags, long mode) {
    char hp[SHIM_MAX_PATH];
    int hf, fd;
    (void)dirfd;
    if (a7ap_open_calls < SHIM_MAX_OPENS) {
        snprintf(a7ap_open_paths[a7ap_open_calls], 256, "%s", path ? path : "");
        a7ap_open_flags[a7ap_open_calls] = flags;
    }
    a7ap_open_calls++;
    if (flags == 0) hf = O_RDONLY;
    else if (flags == 2) hf = O_RDWR;
    else if (flags == 0x241) hf = O_WRONLY | O_CREAT | O_TRUNC;
    else { a7ap_bad_open_flags = 1; return -EINVAL; }
    if (!path || !translate(path, hp, sizeof(hp))) return -ENOENT;
    /* stage2-remount: O_RDWR under /usr while mock /usr is ro -> EROFS(30) */
    if (flags == 2 && strncmp(path, "/usr/", 5) == 0 && shim_usr_is_ro())
        return -EROFS;
    fd = open(hp, hf, (mode_t)mode);
    return fd < 0 ? -(long)errno : (long)fd;
}

long a7ap_host_close(long fd) { return close((int)fd) < 0 ? -(long)errno : 0; }

long a7ap_host_read(long fd, void *buf, long count) {
    ssize_t r = read((int)fd, buf, (size_t)count);
    return r < 0 ? -(long)errno : (long)r;
}
long a7ap_host_write(long fd, const void *buf, long count) {
    ssize_t r = write((int)fd, buf, (size_t)count);
    return r < 0 ? -(long)errno : (long)r;
}
long a7ap_host_pread(long fd, void *buf, long count, long offset) {
    long call = ++a7ap_pread_calls;
    ssize_t r;
    if (a7ap_fail_pread_at && call == a7ap_fail_pread_at) return -5;
    r = pread((int)fd, buf, (size_t)count, (off_t)offset);
    if (r < 0) return -(long)errno;
    if (a7ap_corrupt_pread_at && call == a7ap_corrupt_pread_at && r > 0)
        ((unsigned char *)buf)[0] ^= 0xFF;
    return (long)r;
}
long a7ap_host_pwrite(long fd, const void *buf, long count, long offset) {
    long call = ++a7ap_pwrite_calls;
    ssize_t r;
    if (a7ap_fail_pwrite_at && call == a7ap_fail_pwrite_at) return -5;
    r = pwrite((int)fd, buf, (size_t)count, (off_t)offset);
    if (r < 0) return -(long)errno;
    return (long)r;
}
long a7ap_host_ftruncate(long fd, long length) {
    long call = ++a7ap_ftruncate_calls;
    if (a7ap_fail_ftruncate_at && call == a7ap_fail_ftruncate_at) return -5;
    return ftruncate((int)fd, (off_t)length) < 0 ? -(long)errno : 0;
}
long a7ap_host_fsync(long fd) {
    long call = ++a7ap_fsync_calls;
    if (a7ap_fail_fsync_at && call == a7ap_fail_fsync_at) return -5;
    return fsync((int)fd) < 0 ? -(long)errno : 0;
}
long a7ap_host_fstat(long fd, void *stp) {
    struct stat st;
    struct a7ap_stat *out = (struct a7ap_stat *)stp;
    if (fstat((int)fd, &st) != 0) return -(long)errno;
    memset(out, 0, sizeof(*out));
    out->st_dev = (u64)st.st_dev;
    out->st_ino = (u64)st.st_ino;
    out->st_mode = (u32)st.st_mode;
    out->st_nlink = (u32)st.st_nlink;
    out->st_uid = (u32)st.st_uid;
    out->st_gid = (u32)st.st_gid;
    out->st_rdev = (u64)st.st_rdev;
    out->st_size = (i64)st.st_size;
    out->st_blksize = (u32)st.st_blksize;
    out->st_blocks = (u64)st.st_blocks;
    return 0;
}
long a7ap_host_unlinkat(long dirfd, const char *path, long flags) {
    char hp[SHIM_MAX_PATH];
    (void)dirfd;
    (void)flags;
    if (!path || !translate(path, hp, sizeof(hp))) return -ENOENT;
    return unlink(hp) < 0 ? -(long)errno : 0;
}
long a7ap_host_geteuid(void) { return a7ap_fake_euid; }
long a7ap_host_getpid(void) { return 4242; }

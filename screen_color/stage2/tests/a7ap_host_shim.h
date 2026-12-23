/* a7ap_host_shim.h — x86_64/macOS POSIX shim for a7apwrite.c host tests.
 *
 * The very same a7apwrite.c is compiled with -DA7AP_HOST_SHIM: its bare
 * aarch64 syscall wrappers map to the a7ap_host_* functions implemented in
 * a7ap_host_shim.c.  Paths are translated below a temp root:
 *   /usr/lib/appFw.so                                    -> <root>/usr/lib/appFw.so
 *   /usr/share/app/string_english_func_j.uxc             -> <root>/usr/share/app/...
 *   /usr/share/app/string_simplifiedchinese_func_j.uxc   -> <root>/usr/share/app/...
 *   /tmp/jiritsu/a7cr.s2.request                         -> <root>/tmp/jiritsu/...
 *   /tmp/jiritsu/a7cr.s2.result                          -> <root>/tmp/jiritsu/...
 *   /tmp/jiritsu/a7cr.s2.remount                         -> <root>/tmp/jiritsu/...
 *   /tmp/jiritsu/libJit.so                               -> <root>/tmp/jiritsu/libJit.so
 *   /proc/mounts                                         -> <root>/proc/mounts
 * Everything else is refused (open fails with ENOENT).
 *
 * stage2-remount: a7ap_host_mount() emulates mount(2) MS_REMOUNT on the mock
 * /usr line of <root>/proc/mounts (rebuilds the options from the numeric
 * flags passed, so dropping noatime/nodiratime/sync is detected), and
 * a7ap_host_openat() returns -EROFS for an O_RDWR open of a /usr target while
 * that mock /usr line still says "ro" -- mirroring what the camera did on
 * G1-AP attempt #1.
 *
 * Fault injection (1-based call numbers, 0 = off):
 *   a7ap_shim_fail_pwrite_at(n)    -> nth pwrite returns -EIO (5)
 *   a7ap_shim_fail_pread_at(n)     -> nth pread returns -EIO (5)
 *   a7ap_shim_fail_fsync_at(n)     -> nth fsync returns -EIO (5)
 *   a7ap_shim_fail_ftruncate_at(n) -> nth ftruncate returns -EIO (5)
 *   a7ap_shim_corrupt_pread_at(n)  -> nth successful pread flips byte 0
 *   a7ap_shim_fail_mount_at(n)     -> nth mount() returns -errno (default EPERM)
 *   a7ap_shim_fail_mount_errno(e)  -> errno used by the above
 *   a7ap_shim_mount_noop_at(n)     -> nth mount() returns 0 WITHOUT touching
 *                                     /proc/mounts (kernel "accepted" it but
 *                                     the state did not change)
 */
#ifndef A7CR_A7AP_HOST_SHIM_H
#define A7CR_A7AP_HOST_SHIM_H

void a7ap_shim_init(const char *root);
void a7ap_shim_reset_faults(void);
void a7ap_shim_set_euid(long euid);
void a7ap_shim_fail_pwrite_at(int call);
void a7ap_shim_fail_pread_at(int call);
void a7ap_shim_fail_fsync_at(int call);
void a7ap_shim_fail_ftruncate_at(int call);
void a7ap_shim_corrupt_pread_at(int call);
void a7ap_shim_fail_mount_at(int call);
void a7ap_shim_fail_mount_errno(long err);
void a7ap_shim_mount_noop_at(int call);
int a7ap_shim_pwrite_calls(void);
int a7ap_shim_pread_calls(void);
int a7ap_shim_fsync_calls(void);
int a7ap_shim_ftruncate_calls(void);
int a7ap_shim_open_calls(void);
const char *a7ap_shim_open_path(int i);
long a7ap_shim_open_flags(int i);
int a7ap_shim_bad_open_flags(void);
int a7ap_shim_mount_calls(void);
long a7ap_shim_mount_last_flags(void);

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

#endif /* A7CR_A7AP_HOST_SHIM_H */

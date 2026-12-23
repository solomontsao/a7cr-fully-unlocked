/* host_runner.c — run the x86_64-shimmed a7apwrite.c against a temp root.
 *
 *   host_runner <root> [--fail-pwrite-at N] [--fail-pread-at N]
 *               [--fail-fsync-at N] [--fail-ftruncate-at N]
 *               [--corrupt-pread-at N] [--euid N]
 *               [--fail-mount-at N] [--fail-mount-errno E] [--mount-noop-at N]
 *
 * The same runner binary text is linked with either a7apwrite.c or
 * a7remountprobe.c (both define a7ap_host_entry under -DA7AP_HOST_SHIM).
 *
 * <root> must contain:
 *   usr/lib/appFw.so
 *   usr/share/app/string_english_func_j.uxc
 *   usr/share/app/string_simplifiedchinese_func_j.uxc
 *   tmp/jiritsu/a7cr.s2.request
 * and optionally tmp/jiritsu/libJit.so (dummy, to exercise self-unlink).
 * The result is written to <root>/tmp/jiritsu/a7cr.s2.result.
 *
 * Used by tests/test_worker_host.py (synthetic + real-copy files) — the same
 * worker C code as a7apwrite.so, only the syscall layer is POSIX.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "a7ap_host_shim.h"

void a7ap_host_entry(void);

int main(int argc, char **argv) {
    int i;
    if (argc < 2) {
        fprintf(stderr, "usage: %s <root> [fault flags...]\n", argv[0]);
        return 2;
    }
    a7ap_shim_init(argv[1]);
    for (i = 2; i < argc; i++) {
        const char *a = argv[i];
        if (strcmp(a, "--fail-pwrite-at") == 0 && i + 1 < argc) {
            a7ap_shim_fail_pwrite_at(atoi(argv[++i]));
        } else if (strcmp(a, "--fail-pread-at") == 0 && i + 1 < argc) {
            a7ap_shim_fail_pread_at(atoi(argv[++i]));
        } else if (strcmp(a, "--fail-fsync-at") == 0 && i + 1 < argc) {
            a7ap_shim_fail_fsync_at(atoi(argv[++i]));
        } else if (strcmp(a, "--fail-ftruncate-at") == 0 && i + 1 < argc) {
            a7ap_shim_fail_ftruncate_at(atoi(argv[++i]));
        } else if (strcmp(a, "--corrupt-pread-at") == 0 && i + 1 < argc) {
            a7ap_shim_corrupt_pread_at(atoi(argv[++i]));
        } else if (strcmp(a, "--euid") == 0 && i + 1 < argc) {
            a7ap_shim_set_euid(atol(argv[++i]));
        } else if (strcmp(a, "--fail-mount-at") == 0 && i + 1 < argc) {
            a7ap_shim_fail_mount_at(atoi(argv[++i]));
        } else if (strcmp(a, "--fail-mount-errno") == 0 && i + 1 < argc) {
            a7ap_shim_fail_mount_errno(atol(argv[++i]));
        } else if (strcmp(a, "--mount-noop-at") == 0 && i + 1 < argc) {
            a7ap_shim_mount_noop_at(atoi(argv[++i]));
        } else {
            fprintf(stderr, "unknown argument: %s\n", a);
            return 2;
        }
    }
    a7ap_host_entry();
    return 0;
}

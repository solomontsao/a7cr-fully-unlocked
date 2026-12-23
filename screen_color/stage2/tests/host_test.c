/* host_test.c — pure-logic tests for a7apwrite_logic.h (no FS, no syscalls).
 *
 * Covers the request parser / validator (A7S2W001) and result serialization
 * (A7S2R001): good same-size edit, grow/shrink coverage rules, zero-change
 * rule, overlaps, out-of-range windows, bad magic/version/target/flags/fnv,
 * reserved bytes, length mismatch, result round-trip.
 *
 * Built and run by tests/run_tests.py (clang -DA7AP_HOST_SHIM, x86_64 macOS).
 */
#include <stdio.h>
#include <string.h>

#include "a7apwrite_logic.h"
#include "a7apwrite_remount.h"

static int g_total = 0, g_fail = 0;

static void ck(const char *name, int cond) {
    g_total++;
    if (!cond) g_fail++;
    printf("%s  %s\n", cond ? "PASS" : "FAIL", name);
}

struct win {
    u64 off;
    const u8 *b;
    u32 bl;
    const u8 *a;
    u32 al;
};

static u32 build_req(u8 *out, u32 cap, u32 target, u32 mode, u32 flags,
                     const struct win *w, u32 n, u64 fb, u64 fa,
                     const u8 *bsha, const u8 *asha) {
    u32 i, tb = 0, ta = 0, off;
    memset(out, 0, cap);
    if (cap < A7AP_HDR_SIZE + n * A7AP_ENTRY_SIZE) return 0;
    for (i = 0; i < n; i++) { tb += w[i].bl; ta += w[i].al; }
    if (cap < A7AP_HDR_SIZE + n * A7AP_ENTRY_SIZE + tb + ta) return 0;
    out[0] = 'A'; out[1] = '7'; out[2] = 'S'; out[3] = '2';
    out[4] = 'W'; out[5] = '0'; out[6] = '0'; out[7] = '1';
    a7ap_st32(out + A7AP_REQ_OFF_VERSION, 1u);
    a7ap_st32(out + A7AP_REQ_OFF_MODE, mode);
    a7ap_st32(out + A7AP_REQ_OFF_TARGET, target);
    a7ap_st32(out + A7AP_REQ_OFF_FLAGS, flags);
    a7ap_st32(out + A7AP_REQ_OFF_WINDOW_COUNT, n);
    a7ap_st32(out + A7AP_REQ_OFF_TOTAL_BEFORE, tb);
    a7ap_st32(out + A7AP_REQ_OFF_TOTAL_AFTER, ta);
    a7ap_st64(out + A7AP_REQ_OFF_FILE_SIZE_BEFORE, fb);
    a7ap_st64(out + A7AP_REQ_OFF_FILE_SIZE_AFTER, fa);
    memcpy(out + A7AP_REQ_OFF_EXPECT_BEFORE, bsha, 32u);
    memcpy(out + A7AP_REQ_OFF_EXPECT_AFTER, asha, 32u);
    off = A7AP_HDR_SIZE;
    for (i = 0; i < n; i++) {
        a7ap_st64(out + off + i * A7AP_ENTRY_SIZE, w[i].off);
        a7ap_st32(out + off + i * A7AP_ENTRY_SIZE + 8u, w[i].bl);
        a7ap_st32(out + off + i * A7AP_ENTRY_SIZE + 12u, w[i].al);
    }
    off += n * A7AP_ENTRY_SIZE;
    for (i = 0; i < n; i++) { if (w[i].bl) memcpy(out + off, w[i].b, w[i].bl); off += w[i].bl; }
    for (i = 0; i < n; i++) { if (w[i].al) memcpy(out + off, w[i].a, w[i].al); off += w[i].al; }
    a7ap_st32(out + A7AP_REQ_OFF_BODY_FNV, a7ap_fnv1a32(out + A7AP_HDR_SIZE,
                                                         off - A7AP_HDR_SIZE));
    return off;
}

static u8 buf[131072];
static u8 bsha[32], asha[32];
static struct a7ap_request q;

static u32 parse(void) {
    return a7ap_req_parse(buf, (u32)(A7AP_HDR_SIZE + a7ap_ld32(buf + A7AP_REQ_OFF_WINDOW_COUNT) * A7AP_ENTRY_SIZE + a7ap_ld32(buf + A7AP_REQ_OFF_TOTAL_BEFORE) + a7ap_ld32(buf + A7AP_REQ_OFF_TOTAL_AFTER)), &q);
}

int main(void) {
    u8 B1[4] = {'A','A','A','A'}, A1[4] = {'B','B','B','B'}, T[8] = {1,2,3,4,5,6,7,8};
    u32 n, i;
    struct win w[4];
    memset(bsha, 0x11, 32); memset(asha, 0x22, 32);

    /* 1. good same-size edit */
    w[0].off = 10; w[0].b = B1; w[0].bl = 4; w[0].a = A1; w[0].al = 4;
    n = build_req(buf, sizeof(buf), 0, A7AP_MODE_WRITE, 0, w, 1, 100, 100, bsha, asha);
    ck("good same-size edit parses OK", parse() == A7AP_ST_OK);
    ck("good parse: window bytes", q.window_count == 1 && q.total_before == 4 &&
       q.total_after == 4 && a7ap_win_offset(&q,0) == 10 &&
       a7ap_same(a7ap_win_before(&q,0), B1, 4) && a7ap_same(a7ap_win_after(&q,0), A1, 4));

    /* 2. magic */
    buf[0] = 'X'; ck("bad magic -> MAGIC", parse() == A7AP_ST_ERR_MAGIC); buf[0] = 'A';
    /* 3. version */
    a7ap_st32(buf + A7AP_REQ_OFF_VERSION, 2u);
    ck("bad version -> VERSION", parse() == A7AP_ST_ERR_VERSION);
    a7ap_st32(buf + A7AP_REQ_OFF_VERSION, 1u);
    /* 4. target */
    a7ap_st32(buf + A7AP_REQ_OFF_TARGET, 3u);
    ck("target_id 3 -> TARGET", parse() == A7AP_ST_ERR_TARGET);
    a7ap_st32(buf + A7AP_REQ_OFF_TARGET, 2u);
    ck("target_id 2 accepted", parse() == A7AP_ST_OK);
    a7ap_st32(buf + A7AP_REQ_OFF_TARGET, 0u);
    /* 5. fnv */
    buf[n - 1] ^= 0xFF;
    ck("body fnv mismatch -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    buf[n - 1] ^= 0xFF;
    /* 6. overlap */
    w[0].off = 10; w[1].off = 12; w[1].b = B1; w[1].bl = 4; w[1].a = A1; w[1].al = 4;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 2, 100, 100, bsha, asha);
    ck("overlapping windows -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    /* 7. out of range */
    w[0].off = 98; w[1].off = 90; w[1].b = B1; w[1].bl = 4; w[1].a = A1; w[1].al = 4;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 2, 100, 100, bsha, asha);
    ck("window past EOF -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    /* 8. bad mode / flags */
    w[0].off = 10; w[0].b = B1; w[0].bl = 4; w[0].a = A1; w[0].al = 4;
    n = build_req(buf, sizeof(buf), 0, 2, 0, w, 1, 100, 100, bsha, asha);
    ck("mode 2 -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    n = build_req(buf, sizeof(buf), 0, 1, 2, w, 1, 100, 100, bsha, asha);
    ck("unknown flag -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    n = build_req(buf, sizeof(buf), 0, A7AP_MODE_VERIFY_ONLY, 0, w, 1, 100, 100, bsha, asha);
    ck("verify-only mode parses OK", parse() == A7AP_ST_OK && q.mode == 0);
    /* 9. zero-change */
    w[0].a = B1;
    n = build_req(buf, sizeof(buf), 0, 1, A7AP_FLAG_ZERO_CHANGE, w, 1, 100, 100, bsha, bsha);
    ck("zero-change valid -> OK", parse() == A7AP_ST_OK);
    w[0].a = A1;
    n = build_req(buf, sizeof(buf), 0, 1, A7AP_FLAG_ZERO_CHANGE, w, 1, 100, 100, bsha, asha);
    ck("zero-change with differing after -> ZERO_CHANGE", parse() == A7AP_ST_ERR_ZERO_CHANGE);
    w[0].a = B1;
    n = build_req(buf, sizeof(buf), 0, 1, A7AP_FLAG_ZERO_CHANGE, w, 1, 100, 100, bsha, bsha);
    ck("zero-change parse OK (after==before)", parse() == A7AP_ST_OK);
    /* 10. grow coverage */
    w[0].a = A1;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 1, 100, 110, bsha, asha);
    ck("grow area uncovered -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    w[1].off = 100; w[1].b = T; w[1].bl = 0; w[1].a = T; w[1].al = 8;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 2, 100, 108, bsha, asha);
    ck("grow area fully covered -> OK", parse() == A7AP_ST_OK);
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 2, 100, 110, bsha, asha);
    ck("grow area partially covered -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    /* 11. shrink coverage */
    w[0].a = A1;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 1, 110, 100, bsha, asha);
    ck("shrink area uncovered -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    w[1].off = 100; w[1].b = T; w[1].bl = 8; w[1].a = T; w[1].al = 0;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 2, 108, 100, bsha, asha);
    ck("shrink area fully covered -> OK", parse() == A7AP_ST_OK);
    /* 12. empty window / both lens zero */
    w[0].b = B1; w[0].bl = 0; w[0].a = A1; w[0].al = 0;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 1, 100, 100, bsha, asha);
    ck("zero-length window -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    /* 13. reserved bytes */
    w[0].bl = 4; w[0].al = 4;
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 1, 100, 100, bsha, asha);
    buf[A7AP_REQ_OFF_RESERVED0] = 1;
    ck("reserved0 nonzero -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    buf[A7AP_REQ_OFF_RESERVED0] = 0;
    buf[A7AP_REQ_OFF_RESERVED1] = 1;
    ck("reserved1 nonzero -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    buf[A7AP_REQ_OFF_RESERVED1] = 0;
    /* 14. length mismatches */
    ck("one byte short -> PARAM", a7ap_req_parse(buf, n - 1, &q) == A7AP_ST_ERR_PARAM);
    ck("short header -> PARAM", a7ap_req_parse(buf, 100, &q) == A7AP_ST_ERR_PARAM);
    /* 15. window_count bounds */
    a7ap_st32(buf + A7AP_REQ_OFF_WINDOW_COUNT, 0);
    ck("window_count 0 -> PARAM", parse() == A7AP_ST_ERR_PARAM);
    n = build_req(buf, sizeof(buf), 0, 1, 0, w, 1, 100, 100, bsha, asha);
    /* 16. window_count 65 without body fails */
    a7ap_st32(buf + A7AP_REQ_OFF_WINDOW_COUNT, 65);
    ck("window_count > 64 -> PARAM", a7ap_req_parse(buf, n, &q) == A7AP_ST_ERR_PARAM);
    /* 17. result round-trip */
    {
        struct a7ap_result r, r2;
        u8 raw[A7AP_RES_SIZE];
        a7ap_result_init(&r);
        r.phase = A7AP_PHASE_DONE; r.status = A7AP_ST_OK; r.mode = 1;
        r.target_id = 1; r.flags = 0; r.window_count = 3;
        r.window_before_bytes = 46; r.window_after_bytes = 910;
        r.writes = 3; r.readback_windows_ok = 3; r.readback_bytes = 910;
        r.rollback_status = 0; r.rollback_windows_ok = 0;
        r.errno_value = 0; r.request_bytes = 1100;
        r.file_size_before = 158100; r.file_size_after = 158964; r.inode = 83866;
        r.euid = 0; r.pid = 4242; r.zero_change = 0; r.cleanup_status = 0;
        r.st_blocks_after = 312;
        for (i = 0; i < 32; i++) { r.before_sha[i] = (u8)i; r.after_sha[i] = (u8)(255-i); }
        for (i = 0; i < 32; i++) { r.expected_before_sha[i] = r.before_sha[i]; r.expected_after_sha[i] = r.after_sha[i]; }
        a7ap_res_serialize(raw, &r);
        ck("result magic + size", raw[0]=='A' && raw[7]=='1' && memcmp(raw,"A7S2R001",8)==0);
        ck("result parses", a7ap_res_parse(raw, A7AP_RES_SIZE, &r2) == 1);
        ck("result round-trip fields", r2.phase == r.phase && r2.status == r.status &&
           r2.target_id == 1 && r2.window_before_bytes == 46 &&
           r2.window_after_bytes == 910 && r2.writes == 3 &&
           r2.file_size_before == 158100 && r2.file_size_after == 158964 &&
           r2.inode == 83866 && r2.st_blocks_after == 312 &&
           r2.before_sha[5] == 5 && r2.after_sha[5] == 250);
        ck("result wrong len rejected", a7ap_res_parse(raw, 255, &r2) == 0);
        {
            u8 bad[A7AP_RES_SIZE];
            memcpy(bad, raw, A7AP_RES_SIZE); bad[0] = 'X';
            ck("result bad magic rejected", a7ap_res_parse(bad, A7AP_RES_SIZE, &r2) == 0);
        }
    }
    /* 17b. stage2-remount: /proc/mounts /usr-line parser + flag rebuild */
    {
        struct a7ap_mount_line ml;
        const char *mnts =
            "/dev/nflasha10 /tmp vfat rw,nodiratime,noatime,sync 0 0\n"
            "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0\n"
            "/dev/nflasha18 /lens vfat rw,relatime 0 0\n";
        u32 ro = 0, fl;
        fl = a7ap_rm_opts_to_flags("ro,nodiratime,noatime,sync", (u32)strlen("ro,nodiratime,noatime,sync"), &ro);
        ck("rm opts ro,nodiratime,noatime,sync -> 0xc11 + is_ro",
           fl == 0xC11u && ro == 1u);
        fl = a7ap_rm_opts_to_flags("rw,nodiratime,noatime,sync", (u32)strlen("rw,nodiratime,noatime,sync"), &ro);
        ck("rm opts rw,nodiratime,noatime,sync -> 0xc10 + !is_ro",
           fl == 0xC10u && ro == 0u);
        ck("rm /usr line found in multi-line /proc/mounts",
           a7ap_rm_find_usr(mnts, (u32)strlen(mnts), &ml) == 1
           && ml.is_ro == 1u && ml.flags == 0xC11u
           && ml.line_len == (u32)strlen("/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0")
           && strcmp(ml.line, "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0") == 0);
        ck("rm line_is_ro()", a7ap_rm_line_is_ro(ml.line, ml.line_len) == 1);
        {
            struct a7ap_mount_line ml2;
            const char *no_usr = "/dev/nflasha10 /tmp vfat rw 0 0\n";
            ck("rm no /usr line -> 0",
               a7ap_rm_find_usr(no_usr, (u32)strlen(no_usr), &ml2) == 0);
            {
                /* a /usr prefix is not a /usr mount point (field-2 exact) */
                const char *pref = "/dev/x /usrdata ext2 rw 0 0\n";
                ck("rm /usrdata is not /usr",
                   a7ap_rm_find_usr(pref, (u32)strlen(pref), &ml2) == 0);
            }
        }
        /* report init / serialize / parse round-trip */
        {
            struct a7ap_remount_report r, r2;
            u8 raw[A7AP_RM_SIZE];
            const char *lb = "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0";
            const char *lr = "/dev/nflasha15 /usr ext2 rw,nodiratime,noatime,sync 0 0";
            struct a7ap_mount_line mb;
            a7ap_rm_report_init(&r, A7AP_RM_KIND_WRITE);
            ck("rm report init: NOT_ATTEMPTED/kind", r.status == A7AP_RM_ST_NOT_ATTEMPTED
               && r.kind == A7AP_RM_KIND_WRITE && r.version == 1u);
            a7ap_rm_find_usr(lb, (u32)strlen(lb), &mb);
            r.status = A7AP_RM_ST_OK; r.target_id = 2; r.mode = 1; r.phase = 10;
            r.usr_found = 1; r.initial_ro = 1;
            r.rw_attempted = 1; r.rw_verified = 1; r.ro_attempted = 1; r.ro_verified = 1;
            r.rw_flags = 0xC10u; r.ro_flags = 0xC11u;
            r.euid = 0; r.pid = 518; r.mounts_bytes = 58;
            r.before_len = (u32)strlen(lb); r.after_rw_len = (u32)strlen(lr);
            r.after_ro_len = (u32)strlen(lb);
            memcpy(r.before_line, lb, r.before_len);
            memcpy(r.after_rw_line, lr, r.after_rw_len);
            memcpy(r.after_ro_line, lb, r.after_ro_len);
            a7ap_rm_report_serialize(raw, &r);
            ck("rm report magic + size 896",
               raw[0] == 'A' && memcmp(raw, "A7S2M001", 8) == 0);
            ck("rm report parses", a7ap_rm_report_parse(raw, A7AP_RM_SIZE, &r2) == 1);
            ck("rm report round-trip fields",
               r2.status == A7AP_RM_ST_OK && r2.target_id == 2 && r2.mode == 1
               && r2.usr_found == 1 && r2.initial_ro == 1 && r2.rw_verified == 1
               && r2.ro_verified == 1 && r2.rw_flags == 0xC10u
               && r2.ro_flags == 0xC11u && r2.mounts_bytes == 58
               && r2.before_len == (u32)strlen(lb)
               && strcmp((const char *)r2.after_rw_line, lr) == 0
               && strcmp((const char *)r2.before_line, lb) == 0);
            ck("rm report wrong len rejected",
               a7ap_rm_report_parse(raw, A7AP_RM_SIZE - 1, &r2) == 0);
            {
                u8 bad[A7AP_RM_SIZE];
                memcpy(bad, raw, A7AP_RM_SIZE); bad[0] = 'X';
                ck("rm report bad magic rejected",
                   a7ap_rm_report_parse(bad, A7AP_RM_SIZE, &r2) == 0);
            }
        }
        ck("rm status names", strcmp(a7ap_rm_status_name(A7AP_RM_ST_OK), "OK") == 0
           && strcmp(a7ap_rm_status_name(A7AP_RM_ST_RW_FAILED), "RW_FAILED") == 0
           && strcmp(a7ap_rm_status_name(A7AP_RM_ST_RO_VERIFY_FAILED),
                     "RO_VERIFY_FAILED") == 0);
    }

    /* 18. status names */
    ck("status name OK", strcmp(a7ap_status_name(A7AP_ST_OK), "OK") == 0);
    ck("status name TARGET", strcmp(a7ap_status_name(A7AP_ST_ERR_TARGET), "TARGET") == 0);
    ck("status name TRUNCATE", strcmp(a7ap_status_name(A7AP_ST_ERR_TRUNCATE), "TRUNCATE") == 0);
    ck("status name REMOUNT_RW", strcmp(a7ap_status_name(A7AP_ST_ERR_REMOUNT_RW), "REMOUNT_RW") == 0);
    ck("status name REMOUNT_RO", strcmp(a7ap_status_name(A7AP_ST_ERR_REMOUNT_RO), "REMOUNT_RO") == 0);

    printf("\nhost_test: %d/%d PASS\n", g_total - g_fail, g_total);
    return g_fail ? 1 : 0;
}

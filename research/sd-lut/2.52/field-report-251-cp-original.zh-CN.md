# A7CR 2.51 真机实测报告：`stage_files` 在 `target 70 (/cp/cpapp-b.bin)` 返回 `-147` 根因定位与修复建议

> **测试固件**：`firmware-v2.51`（`BODYDATA.DAT` SHA-256：`c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`）  
> **测试源码分支**：`bin-studio-v1.0.0-rc1`（`tools/sd_lut/runtime/sync_worker.c`）  
> **测试机身**：Sony **ILCE-7CR**（region 0，真机冷启动）  
> **隐私说明**：本文已去除本机路径用户名与机身专属信息，仅保留官方 `inspect_sd_diagnostics.py` 解析出的标准诊断数据与源码定位。

---

## 一、核心结论

在真实 A7CR 机身上测试 `2.51` 并放入修改后的 v7 `A7CR6.BIN`（136,026 B，替换了槽位色表、名称及 24 图标）冷启动后，SD 卡成功导出了 256 字节官方诊断快照 `A7CRSYN.LOG`：

1. **重大进展（前 10 个阶段与 70 个 `/usr` 目标全部真机通过！）**：
   * `allocation`、`mount_inspect`（原始 `/usr` flags = `0x0c11`）、`startup_recovery`、`bin_validate`（v7 136,026 B 校验通过）、`preflight`（识别出 71/71 目标需更新）、`sidecars`、`space_before`（`/usr` 空闲 59,690 块 / 需求 29,579 块，空闲 inode 186,512 / 需求 74）、`remount`（成功挂载可写）、`space_after`、`journal_prepare` **全部 `passed (0)`**；
   * Stage 10（`stage_files`）中 **目标 `0..69`（全部 68 个语言 `.uxc` + `image_00_32_IPSX.uxc` + `image_01_32_IPSX.uxc`）均已成功暂存并校验通过**；
   * 失败后的 Stage 15 `rollback = 0`、Stage 16 `restore_mount = 0`（`/usr` 恢复为 `0x0c11` 只读）、Stage 17 `finished = 0` **全部安全通过，机身无任何异常**。
2. **唯一阻断点（1 行代码 Bug）**：
   * Stage 10（`stage_files`）在最后一个目标 **`target = 70 (/cp/cpapp-b.bin)`** 处返回 **`-147`**，导致整笔 71 文件事务回滚，新滤镜无法提交生效。
   * 根因位于 `tools/sd_lut/runtime/sync_worker.c` **第 49 行** 与 **第 282 行**：`stage_files` 对 `i == 70` 多调用了一次 `directory_sync(70)`，尝试对真机 `/cp`（FAT 分区/挂载点）执行 `openat(AT_FDCWD, "/cp", O_DIRECTORY | O_NOFOLLOW)` + `fsync(dir_fd)` 失败。

---

## 二、真机 `A7CRSYN.LOG` 官方解析结果

使用仓库 `tools/sd_lut/diagnostics.py` 解码 SD 卡导出的 `A7CRSYN.LOG`（256 字节，CRC 校验通过，`record_sha256: 5470a089d9cdbe97f0f043de6ce2184ef0298076276deda51f8d48b258c98e3e`）：

```json
{
  "ok": true,
  "record_valid": true,
  "firmware_bcd": "0x00000251",
  "firmware_version": "2.51",
  "flags": {
    "raw": 7,
    "valid_bin": true,
    "mount_known": true,
    "worker_finished": true
  },
  "transaction_ok": false,
  "final_status": -147,
  "primary_status": -147,
  "initial_recovery_status": 0,
  "rollback_status": 0,
  "restore_mount_status": 0,
  "first_failure": {
    "stage_id": 10,
    "stage": "stage_files",
    "result": -147,
    "target": {
      "index": 70,
      "kind": "cp",
      "path": "/cp/cpapp-b.bin"
    }
  },
  "changed_targets": 71,
  "targets": 71,
  "bin": {
    "validated": true,
    "format_version": 7,
    "size": 136026,
    "whole_crc32": "f7109ffe",
    "drive": "A"
  },
  "capacity": {
    "available": true,
    "block_size": 1024,
    "free_blocks": 59690,
    "required_blocks": 29579,
    "free_inodes": 186512,
    "required_inodes": 74
  },
  "mount": {
    "known": true,
    "original_flags": 3089,
    "final_flags": 3089
  }
}
```

### 各阶段执行表

| Stage ID | 阶段名称 | 结果 | 状态 |
|---:|---|---:|---|
| 0–9 | `allocation` → `mount_inspect` → `startup_recovery` → `bin_validate` → `preflight` → `sidecars` → `space_before` → `remount` → `space_after` → `journal_prepare` | `0` | ✅ `passed` |
| **10** | **`stage_files`（卡在 `target 70: /cp/cpapp-b.bin`）** | **`-147`** | ❌ **`failed`** |
| 11–14 | `commit_files` / `verify_live` / `commit_marker` / `cleanup` | `2147483647` | `not_reached` |
| 15–17 | `rollback` / `restore_mount` / `finished` | `0` | ✅ `passed` |

---

## 三、源码根因定位

查看 `tools/sd_lut/runtime/sync_worker.c`：

```c
// 第 49 行：
static int directory_sync(int which) {
    const char* p = which == 70 ? "/cp" : "/usr/share/app";
    i64 fd = open_file(p, 0x10000, 0);   // openat(AT_FDCWD, p, O_DIRECTORY | O_NOFOLLOW)
    if (fd < 0) return -101;
    i64 r = fsync_file(fd), c = close_file(fd);
    return r || c ? -102 : 0;
}

// 第 177–184 行（commit/rollback 阶段）：
static int restore_or_commit(struct Context* c, u32 i, const char* source, const char* live) {
    if (i != 70) return rename_file(source, live) || directory_sync(i) ? -163 : 0;
    // 注意：i == 70 时直接对 /cp/cpapp-b.bin 做 pwrite + fsync(file_fd)，并未调用 directory_sync(70)！
    ...
}

// 第 274–283 行（stage_files 阶段）：
phase(c, 10);
for (u32 i = 0; i < COUNT; i++) {
    const u8* e = c->journal + 28 + 16*i;
    if (!entry_changed(e)) continue;
    c->target = i;
    char live[180], back[180], stage[180];
    path_for(i, 0, live); path_for(i, 1, stage); path_for(i, 2, back);
    ...
    status = create_file(c, stage, c->buffer, n, &meta);
    if (status) goto rollback;
    if (directory_sync(0) || directory_sync(i)) { status = -147; goto rollback; } // <--- 根因！
}
```

### 问题分析
1. **`stage_files` 阶段 `i == 70` 的两个新文件都在 `/usr/share/app/`，不在 `/cp/`**：
   由 `path_for(70, 1/2, ...)` 可见，CP 窗口的备份和暂存路径分别为 `/usr/share/app/.a7cr-sync2-cp.back` 和 `/usr/share/app/.a7cr-sync2-cp.stage`，都在 Ext2 `/usr/share/app/` 中；此时 `/cp` 目录内**没有任何新目录项或修改**。
2. **对真机 `/cp` 目录调用 `directory_sync(70)` 必然触发 `-147`**：
   第 282 行在循环内对每个 `i` 执行了 `directory_sync(0) || directory_sync(i)`。当 `i == 0..69` 时两次都同步 `/usr/share/app`（Ext2）顺利通过；当 `i == 70` 时会去对真机 `/cp`（FAT 分区/挂载点）执行 `openat(AT_FDCWD, "/cp", O_DIRECTORY | O_NOFOLLOW)` 与 `fsync(dir_fd)`，在真机上返回错误（`-101` 或 `-102`），导致第 282 行直接置 `status = -147` 并回滚整个事务。
3. **离线测试未复现的原因**：
   离线环境中的模拟 `/cp` 位于宿主 Ext2/普通目录（支持 `O_DIRECTORY|O_NOFOLLOW` 与目录 `fsync`），而真机 `/cp` 所在文件系统/挂载行为不同。并且 `restore_or_commit()` 在第 178 行提交 `i == 70` 时本来就没有调用 `directory_sync(70)`，说明 `directory_sync(70)` 在全流程中仅被第 282 行误调用了一次。

---

## 四、修复建议

1. **最小修复（1 行）**：
   在 `tools/sd_lut/runtime/sync_worker.c` 第 282 行，`stage_files` 仅需持久化 `/usr/share/app` 目录项：
   ```c
   if (directory_sync(0)) { status = -147; goto rollback; }
   ```
   （同时第 49 行 `directory_sync()` 中 `which == 70 ? "/cp"` 分支在全文件内也不再被需要，可清理以免误用。）
2. **离线回归测试补充**：
   建议在 ARM64 模拟测试中为 `/cp` 目录的 `openat(..., O_DIRECTORY|O_NOFOLLOW)` 或 `fsync(dir_fd)` 增加返回 `-EINVAL` / `-ELOOP` 的测试约束，验证更新全部 71 个目标（含 `target 70` `/cp/cpapp-b.bin`）时不再依赖对 `/cp` 目录本身的 `fsync`。
3. **备注（与 BIN 生成工具无关）**：
   只要新 `A7CR6.BIN` 改动了任意一个槽位的色表（使 `target 70` 标记为 `changed`），无论是官方 BIN Studio 还是第三方工具生成的合规 v6/v7 `A7CR6.BIN`，在 `2.51` 上都会触发第 282 行的 `-147`，因此需通过更新固件 worker（如 `2.52`）解决。

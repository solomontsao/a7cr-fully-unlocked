# 2.51 SD 同步诊断记录

2.51 在一次同步事务退出、尝试恢复 `/usr` 原挂载状态后，导出一份固定 **256 字节**的诊断快照。它记录各阶段状态、第一次失败的位置、BIN 元数据、容量预算，以及恢复过程的独立结果。原有 32 字节 `A7CSYN02` 结果文件与解析方式保持不变。

新记录写入 Sony 文件接口对应盘符的 `A7CRSYN.LOG`；找到 BIN 时使用该 BIN 的 Sony 盘符，没有找到时尝试 `A:/A7CRSYN.LOG`。这里的 `A:` 是相机内部 Sony 文件接口的盘符，**不是 Windows 电脑分配给存储卡的盘符**。机内另保留 `/tmp/jiritsu/a7cr.sd-diagnostic` 副本。

这是一份**结束时快照**。阶段状态先保存在 RAM，事务退出后才写日志；它不提供掉电前的实时进度，不替代 `/usr/share/app/.a7cr-sync2.journal` 恢复日志。没有卡、卡只读、SD 写入失败，或本次执行尚未到达日志导出时，卡上可能没有新文件，也可能仍是旧启动留下的文件。格式正确和 CRC 正确都不能证明它来自本次启动。

## macOS / Windows 本地解读

先将卡上的 `A7CRSYN.LOG` 复制到电脑的一个普通目录，保留原件。如果已经通过现有只读流程取得机内 `a7cr.sd-diagnostic` 副本，也可以把该副本作为输入。解析器只读本地文件，不连接相机、不安装驱动、不挂载分区，也不执行文件中的任何内容。

在完整源码或包含这些工具的研究包根目录运行。需要 Python 3.12；该解析器和 `--bin` 校验只用 Python 标准库及随包的 `tools/sd_lut/a7cr6.py`，不需要 Pillow、NumPy、Unicorn 或相机驱动。

macOS：

```sh
python3 scripts/inspect_sd_diagnostics.py "$HOME/Desktop/a7cr-diagnostics/A7CRSYN.LOG"
python3 scripts/inspect_sd_diagnostics.py "$HOME/Desktop/a7cr-diagnostics/A7CRSYN.LOG" --bin "$HOME/Desktop/a7cr-diagnostics/A7CR6.BIN"
```

Windows PowerShell：

```powershell
py -3.12 scripts/inspect_sd_diagnostics.py ".\diagnostics\A7CRSYN.LOG"
py -3.12 scripts/inspect_sd_diagnostics.py ".\diagnostics\A7CRSYN.LOG" --bin ".\diagnostics\A7CR6.BIN"
```

可以将 JSON 输出保存为一个新的文件，方便提交问题报告：

```sh
python3 scripts/inspect_sd_diagnostics.py ./diagnostics/A7CRSYN.LOG --bin ./diagnostics/A7CR6.BIN > ./diagnostics/decoded.json
```

PowerShell 对应命令：

```powershell
py -3.12 scripts/inspect_sd_diagnostics.py ".\diagnostics\A7CRSYN.LOG" --bin ".\diagnostics\A7CR6.BIN" | Out-File -Encoding utf8 ".\diagnostics\decoded.json"
```

输出文件名应选一个尚未使用的名字；以上 shell 重定向会覆盖同名文件，解析工具本身不写文件。

旧 32 字节结果继续使用原命令：

```sh
python3 scripts/inspect_sd_sync_result.py ./diagnostics/a7cr.sync2.result
```

Windows 可将上面的 `python3` 换成 `py -3.12`。新解析器拒绝把旧 32 字节结果当成 256 字节记录。

## 如何解释输出

| 字段 | 含义 |
| --- | --- |
| `ok` / `record_valid` | 记录格式、长度、CRC 和字段约束通过。并非事务成功。 |
| `transaction_ok` | 记录的 worker 已结束且 `final_status == 0`；仍不能证明这份记录来自本次启动。 |
| `final_status` | 与旧结果相同口径的最终状态；恢复失败可影响这个值。 |
| `primary_status` | 原始主流程结果，后续回滚或挂载恢复失败不会覆盖它。 |
| `initial_recovery_status` | 本次开始时检查、恢复已有事务日志的结果。 |
| `rollback_status` | 本次事务失败后，回滚尝试的结果；未执行时为 `2147483647`。 |
| `restore_mount_status` | 事务退出后恢复原挂载状态的结果；未执行时为 `2147483647`。 |
| `first_failure` | 首次失败的阶段、返回值及目标。后续失败不会覆盖该位置。 |
| `changed_targets` | 预检过程中识别出的待修改目标数，最多 71；不是已经提交或修改成功的文件数。预检提前失败时可能只是已遍历部分。 |
| `capacity` | 最近一次有效容量计算：块大小、可用/需求块数、可用/需求 inode 数。`available=false` 表示尚未取得有效数据。 |
| `mount` | 原挂载状态及最终已知状态；`null` 表示未知，不能推断已恢复。 |
| `bin_comparison` | 仅在提供 `--bin` 时出现：本地 BIN 的严格格式校验，以及版本、大小、整文件 CRC 比对。 |

CLI 退出码 `0` 表示**成功解读记录，且可选的本地 BIN 比对通过**；即使记录的是一次失败事务，成功解读仍返回 `0`。退出码 `1` 表示记录无效、文件读取失败、BIN 无效或比对不一致。检查同步结果时应看 `transaction_ok` 和各阶段状态，不能只看命令退出码。

`--bin` 输出本地 BIN 的 SHA-256，便于与发布清单或问题报告核对。**相机记录中只有 BIN CRC32，没有 BIN SHA-256**。CRC32 适合检查意外损坏或常见文件混用，不能作为安全身份认证；版本、大小和 CRC 全部相同也不等于密码学证明文件相同。`local_sha256` 只标识这次提供给解析器的本地文件。

例如：`primary_status=-148`、`rollback_status=0`、`restore_mount_status=0` 表示提交阶段出错，随后回滚和挂载恢复成功，不能把后两个 `0` 误认为主事务成功。`changed_targets=0`、`final_status=0` 可表示预检发现资源已经一致。`finished` 阶段为 `0` 仅表示 worker 到达结束位置。

## SD 与 `/tmp` 两种快照

记录的 `sink` 区分写入目的地：

- `sd`：已成功打开 SD 日志，但记录内容必须在调用写入之前构造。因此 `sd_io.open_result=0`，`write_result` 与 `close_result` 固定为 `2147483647`，表示这两个结果尚未包含在这份快照中。不能从这些哨兵推断写入失败。
- `tmp`：SD 写入和关闭尝试后保存的机内副本，包含当时已取得的三项 SDK 结果。打开失败时写入与关闭保持未执行；打开返回成功却没有有效句柄时记为 `-201`。

SDK 返回值允许正数或负数，`0` 表示对应调用返回成功。SD 写入或关闭错误只影响诊断信息，不改变原事务结果，也不会再修改 CP 或 `/usr` 目标来重试日志。两个副本的 `sink`、I/O 结果和记录 CRC 可以不同。

当前日志没有额外的 SD flush 调用或掉电持久性保证。即使记录某个 SDK 调用返回成功，也不能据此证明断电后文件一定存在。若需要判断本次执行，问题报告应同时记录人工操作顺序、看到的现象、所用 BIN 的 SHA-256，并保留复制到电脑的原始日志；不要仅凭文件名或 CRC 给记录附加启动时间。

## 二进制格式：A7CSDG01 / schema 1

所有整数都是 little endian，记录总长必须恰好为 256 字节，不接受拼接记录、尾随字节或截断文件。解析器以有界读取处理输入，并拒绝非普通文件。

| 偏移 | 类型 / 长度 | 内容 |
| --- | --- | --- |
| 0 | 8 bytes | 魔术 `A7CSDG01` |
| 8 | u32 | schema，固定 `1` |
| 12 | u32 | 记录长度，固定 `256` |
| 16 | u32 | 固件 BCD，固定 `0x251`，表示 `2.51` |
| 20 | u32 | flags：bit 0 BIN 已验证；bit 1 原挂载状态已知；bit 2 worker 已结束。其他位必须为零。 |
| 24 / 28 | i32 / i32 | 最终状态 / 主流程状态，必须为 `0` 或负数 |
| 32 / 36 / 40 | i32 × 3 | 启动恢复 / 本次回滚 / 最终挂载恢复状态 |
| 44 / 48 | u32 / u32 | 首次失败阶段 / 目标；无失败或没有具体目标时为 `0xffffffff` |
| 52 | u32 | 预检识别出的待修改目标数，范围 `0..71` |
| 56 / 60 / 64 | u32 × 3 | 已验证 BIN 格式版本 / 字节数 / 整文件 CRC32；未验证时三项必须为零 |
| 68 | u32 | Sony 盘符 ASCII，`A..Z`；未找到 BIN 时默认 `A` |
| 72 | u64 | 容量计算的块大小；未知为零，否则为 `512..65536` 内的二次幂 |
| 80 / 88 | u64 / u64 | 可用块数 / 需求块数 |
| 96 / 104 | u64 / u64 | 可用 inode / 需求 inode |
| 112 / 120 | u64 / u64 | 原挂载 flags / 最终已知挂载 flags；未知为 `0xffffffffffffffff` |
| 128..199 | i32 × 18 | 下表 18 个阶段的结果，没有可变长度阶段目录 |
| 200 | u32 | sink：`0` SD 快照，`1` `/tmp` 快照 |
| 204 / 208 / 212 | i32 × 3 | SD open / write / close SDK 结果；初始为未执行哨兵 |
| 216..251 | 36 bytes | 保留，必须全零 |
| 252 | u32 | 前 252 字节的 CRC32，与 Python `zlib.crc32` 相同口径 |

阶段结果及三项恢复结果使用：`0x7fffffff`（`2147483647`）=未到达，`0x7ffffffe`（`2147483646`）=执行中，`0`=该阶段通过，负数=该阶段失败。SDK I/O 结果属于独立字段，允许 SDK 返回正数，不能按阶段结果的限制解析。

| ID | 名称 | 观察范围 |
| --- | --- | --- |
| 0 | `allocation` | worker 上下文与工作缓冲区分配 |
| 1 | `mount_inspect` | 读取并确认 `/usr` 挂载状态 |
| 2 | `startup_recovery` | 开始新事务前处理已有恢复日志 |
| 3 | `bin_validate` | 寻找、完整读取并严格验证 BIN |
| 4 | `preflight` | 逐目标读取、变换及确定待修改资源 |
| 5 | `sidecars` | 拒绝未知、冲突或残留的旁文件 |
| 6 | `space_before` | 挂载切换前的容量与 inode 预算 |
| 7 | `remount` | 必要时切换 `/usr` 为可写 |
| 8 | `space_after` | 挂载切换后再次计算容量预算 |
| 9 | `journal_prepare` | 建立并安装持久事务日志 |
| 10 | `stage_files` | 备份及准备全部待提交目标 |
| 11 | `commit_files` | 替换目标，CP 位于最后 |
| 12 | `verify_live` | 核对提交后的全部目标 |
| 13 | `commit_marker` | 持久化已提交标记 |
| 14 | `cleanup` | 清理本事务备份、stage 与日志 |
| 15 | `rollback` | 失败后的回滚尝试 |
| 16 | `restore_mount` | 恢复原挂载状态的尝试 |
| 17 | `finished` | worker 到达退出位置，阶段值为零；事务成败另看最终状态 |

目标编号是从零开始的固定顺序：`0..67` 对应 [languages.c](../tools/sd_lut/runtime/languages.c) 中的 68 个语言资源，`68` 对应 `image_00_32_IPSX.uxc`，`69` 对应 `image_01_32_IPSX.uxc`，`70` 对应 `/cp/cpapp-b.bin`。全局性错误可以有失败阶段而没有具体目标。

没有取得有效容量数据时，块大小及四个容量计数全为零。挂载状态未知时原始与最终 flags 都使用未知哨兵；原状态已知而最终状态无法确认时，仅最终 flags 可以为未知。日志不读取 `boot_id` 或 `uptime`，不依赖 `/proc` 文件的 `stat()` 长度来生成启动身份。

## 验证范围

格式测试使用独立构造的字节向量，覆盖字段偏移、CRC、保留区、长度、正负状态、64 位容量、目标边界、SD 与 `/tmp` 差异、旧 32 字节读取兼容，以及 v6/v7 本地 BIN 比对。worker 的 ARM64 离线测试另外检查实际执行分支和日志写入故障。

格式测试与离线 worker 测试均不能替代真机显示、滤镜效果、拍摄、关机再开机和原厂恢复验收；最终真机结论应以实际读回与观察记录为准。

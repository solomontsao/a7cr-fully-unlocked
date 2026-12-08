# Windows 1.1.0-rc2 发布验收记录

> 本文保留 Windows rc2 的历史行为与验收。当前 Mac / Windows 统一版本为 rc4，新增权限与 FAT 时间字兼容，最新步骤见 [rc4 真机报告核对](RC4-FIELD-REPORT.zh-CN.md)。

2026-12-08 已发布 [Windows x64 v1.1.0-rc2](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc2)，对应源码提交 [`6de7b3d8b2fd02e3d45bfad6c0d2035a73ba5793`](https://github.com/solomontsao/a7cr-fully-unlocked/commit/6de7b3d8b2fd02e3d45bfad6c0d2035a73ba5793)。该 tag 直接指向此提交；发布后的 main 文档补充不改变 tag 或已发布附件。

## Windows 原生构建与安装验收

[GitHub Actions 48028565529](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48028565529) 的测试、构建、安装核验、卸载、归档与发布步骤全部成功。原始记录随同版 validation ZIP 提供。

| 项目 | 实际结果 |
|---|---|
| 运行环境 | Windows Server 2022 `10.0.20348` AMD64、CPython 3.12.10 AMD64 |
| 源码测试 | **126 passed、1 skipped、105 subtests passed**，45.87 秒 |
| 唯一跳过 | `test_backup_file_permissions_and_sudo_owner`：POSIX sudo 所有者检查不适用于 Windows ACL；Windows ACL 测试独立执行 |
| 警告 | 2 项既有 vendor 正则转义 `SyntaxWarning`，原始日志保留 |
| 程序架构 | 132 个应用／运行库 PE 文件均为 AMD64 |
| 打包引擎 | 软件自检、真实 Sony 原始 2.01 DAT 完整校验通过；缺失 DAT 正确失败 |
| 冻结程序集成 | 5 项通过：自检回执、重放拒绝、错误请求 SHA 拒绝、未知命令拒绝、GUI 离线维护按钮状态 |
| 真实安装 | 安装退出码 0；**1,158 个文件**逐一核验大小与 SHA-256；安装后引擎自检通过 |
| 覆盖保护 | 非空目标目录再次安装返回 1，已有用户文件保持不变 |
| 真实卸载 | 卸载退出码 0；包内文件移除，用户新增文件、合成任务备份保留，卸载注册项清除 |
| 相机与权限交互 | `camera_io=false`，硬件验收 `pending`；本次未执行真实 UAC 交互或相机操作 |

GUI 在该 runner 的约 96 DPI 下检查默认和最小窗口、4 页滚动与 23 个控件可达性。旧 Windows 11 ARM64 / 200% DPI / UAC 记录保存在 [rc1 历史报告](WINDOWS-VALIDATION.zh-CN.md)，不能作为 rc2 在该环境已验收的证据。

## 修复回归与安装遗漏

boot_id 成功空响应在旧版会触发“相机启动标识格式不符”，阻止 updater 分区备份；rc2 记录诊断不可用后继续必要检查。生产文件适配器的同输入离线对照、无效内容和通信故障拒绝详见 [修复及真机复验说明](WINDOWS-BOOT-ID-FIX.zh-CN.md) 与 [对照 JSON](validation/windows-rc2/boot-id-baseline-comparison.json)。该对照不是相机抓包。

本地 macOS 对最终生产源码的完整测试为 **120 passed、7 skipped、105 subtests passed**（9.50 秒）；Windows 平台相关测试由上述原生 runner 另行运行，两个计数不合并。

第一轮候选构建曾在安装核验时发现 `docs/firmware/2.30/validation.json` 被 NSIS 的递归同名目录排除规则遗漏，因此没有发布。最终版本采用精确安装／卸载文件清单，增加 5 项清单回归测试，并保留原有逐文件校验；本次成功核验包含该文件。只有根目录 `firmware/BODYDATA-2.01.DAT` 关闭压缩。

机型、序列号、实时版本、updater 精确白名单、两份备份、写入窗口、整分区回读与任务不重放约束保留。USB 超时、错误状态、短包等故障仍失败停止。日志中的 boot_id 不可用不代表冷启动通过。

## 固定附件清单

这些大小与 SHA-256 已与 GitHub Release 元数据及同版 `SHA256SUMS.txt` 核对（清单自身哈希由 Release 元数据提供）。下载后仍须在本机核验原始字节。

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-Setup.exe` | 1199262325 | `0da74bf764741219b68fbe4de357c991346b138acde418529d6eb841d049b8ba` |
| `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-portable.zip` | 1206812031 | `aedaa28016f316211367214970c4764ca1b9e3e03a18e2542565ee187e3bafb9` |
| `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-source.zip` | 37226616 | `6219e5d99c75a3a2019c7138c8d1aa0c3894d5539978e764df7d472ed20a8bfb` |
| `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-validation.zip` | 109957 | `4b563871696f300aaa3851feb731f6fe63c7a513c4b3fd807dae68cb20a0fcaa` |
| `WINDOWS-USAGE.zh-CN.txt` | 21216 | `69e8e8e725623911a1e9c2b0a760879754128e9b23adf85c67201ed5b3109f3b` |
| `SHA256SUMS.txt` | 580 | `06b8525b74522f842d31e1561491e67aa630d61414f3bb055609356b5b227889` |

`validation/provenance.json` 的 `source_commit` 与 tag 一致，记录 142 个源码文件的 SHA-256；其中 `engine/device.py` 为 `31877fef17d6cbb7be84d65819fa31ae401433731d93c9e70c2d986bf56f39be`。对本次 20 个变更文件的清单核对一致。下载的 validation ZIP、说明与校验清单原始字节也已按 Release digest 核验；Windows 大型安装／便携附件的摘要由构建日志、发布 API 和清单交叉核对，安装内容由上述原生 CI 验收。

## 后续真机验收

本次完成软件修复与发布，未执行相机 USB 连接、驱动安装、updater 写入、升级卡复制、相机菜单更新或冷启动。用户准备好相机后，先按 [rc1→rc2 更新和读取备份复验](WINDOWS-BOOT-ID-FIX.zh-CN.md) 使用新任务验证，再依据当时真实机身状态开展后续操作。不能把软件自检或备份成功描述为完整升级／恢复验收。

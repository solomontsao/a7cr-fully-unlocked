# 1.1.0-rc4：Mac / Windows 软件验收范围与证据索引

本文件随候选构建源码保存，说明 rc4 需要核验的内容和证据边界，**不预先宣告两平台原生 CI、安装包或真机验收通过**。本版实际构建提交、CI run、环境、通过/跳过/警告数量和产物摘要，以同版 `*-validation.zip` 为准；构建及发布完成后，将在 main 的本文件补充实际索引。源码归档和 Release tag 仍绑定实际构建提交，后续文档提交不冒充安装包来源。

## 本轮变化与已完成的报告重建

rc3 已修复成功空读 boot_id、Windows UAC 后旧 jobs ACL 失去普通用户访问，以及 DAT2/DAT3 固定 FAT 时间字导致的原厂 updater 误拒绝。本轮逐项审查没有发现需要再修改生产运行时的缺陷；rc4 补充准确报告证据和 32 项回归，并重新构建两个平台。

| 新增范围 | 用例数 | 验证内容与边界 |
|---|---:|---|
| 共享引擎精确报告回归 | 26 | 完整报告 SHA 重建、成功空 boot_id、双原始备份、145/146 窗口比较、原始写前/写后检查、新会话读取、updater-only 恢复和拒绝边界；相机与 worker 使用模拟后端 |
| Windows 报告描述符回归 | 6 | 单接口 `054C:0E86` 的 ILCE-7CR 识别及五个拒绝条件；PnP 和 USB 描述符由测试替身提供，没有实际安装驱动 |

原报告、四个完整镜像 SHA、逐字节偏移和 145/146 对照见 [逐项核对](RC4-FIELD-REPORT.zh-CN.md)。[重建 JSON](validation/rc4/field-report-reproduction.json)记录本机已执行的共享测试和来源文件 SHA；其本机结果不能代替下面的两平台原生构建结果。

新增回归位于 [test_field_report.py](../tests/test_field_report.py)和 [test_windows_engine.py](../tests/test_windows_engine.py)。原有 boot_id 协议错误、严格 updater 识别、Windows 权限、任务互斥和跨平台测试继续执行，不以新增用例代替既有检查。

本机完整源码测试已在 macOS arm64 / CPython 3.12.15 执行：287 项通过、12 项跳过、105 项子测试通过，用时 34.95 秒。这是本地源码测试结果，不是 Windows 原生结果，也不代表本版两平台冻结程序和安装包检查已经结束。

## 两平台构建时的验收要求

[原生构建工作流](../.github/workflows/cross-platform-native.yml)分别在 macOS arm64 与 Windows x64 运行。同一候选源码需在两平台独立完成测试、冻结、程序检查和产物校验；实际运行环境以附件记录为准。

| 范围 | macOS Apple Silicon | Windows 原生 x64 |
|---|---|---|
| 源码回归 | 共享引擎、报告 fixture、任务与 POSIX 路径；Windows 专项跳过须记录 | 共享引擎、报告 fixture、Windows API、进程 token、ACL 和任务路径；平台跳过须记录 |
| 发布程序 | 实际冻结引擎、自检、Sony 2.01 DAT 校验、缺失输入拒绝、GUI 和依赖检查 | 实际冻结引擎、GUI、Task Runner、自检、Sony 2.01 DAT 校验及 AMD64 PE 检查 |
| 权限协议 | 从实际 Swift 源码生成的 Terminal 协议检查；sudo 和相机端使用明确替身 | 真实受限 token、旧 ACL 修复、新任务、源码及冻结 helper；错误身份、硬链接、junction 和重放拒绝 |
| 安装载体 | ad-hoc 签名检查、DMG 校验、只读挂载后文件与链接核对 | 实际安装、逐文件校验、非空目标拒绝、卸载和用户数据保留 |
| 来源一致性 | 归档完整候选源码和固定资产，记录逐文件 SHA 与构建提交 | 同一候选源码和固定资产；两平台 provenance 须逐项相符 |

以上是验收项目，不是预填的执行结果。实际错误、失败、跳过和警告需在原始日志及 JUnit 中保留；不能复制 rc3 数量、忽略失败项目，或把另一平台的结果作为本平台通过依据。

## 验证附件如何复核

本版预定附件为：

- `A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-validation.zip`
- `A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-validation.zip`

先核对同版 Release 的 `SHA256SUMS.txt`，再检查附件中的 `provenance.json`、`result.json`、`pytest.xml` 和原始测试输出。macOS 另检查 `terminal-protocol/result.json`；Windows 另检查 `frozen-entrypoints/result.json`、`windows-permissions/result.json` 和 `installer/result.json`。具体文件清单和原生环境由实际构建记录提供。

两份 provenance 应记录同一个完整源码提交、相同源树逐文件摘要及固定资产摘要，并明确 `camera_io=false`、`hardware_acceptance=pending`。对应 `*-source.zip` 必须与该提交及 provenance 一致。GitHub Actions 外层 artifact ZIP 的 digest 与 Release 内部安装包的 SHA 是不同对象，应分别核对。

发布流程使用已完成构建的固定 artifact ID/digest，重验两平台成功状态、源码归档及验证附件后创建新 tag 和 Release，再核对上传结果。这里说明发布约束，不表示该流程已在写下本文件时完成。

## 原生 API、模拟相机与用户报告的边界

Windows 真实受限 token/API 和冻结 helper 检查可以验证本机 ACL 行为，不能代表人工完成了真实或跨账号 UAC 对话框。macOS Terminal 协议替身检查不能代表真实 sudo 密码交互。两个平台的冻结程序、签名或安装载体检查，也不能代替相机 USB 通信和机身更新。

精确报告测试根据四字节差异重建输入，完整 SHA 与报告相同；没有原机 dump，也没有在本轮重新读取相机。新 backend 会话只验证后续调用的识别与日志，不能证明物理冷启动。updater-only 恢复测试保留当前时间、原始目标字节及实时 2.30 的 `dat4`，不证明机身程序已恢复 2.01。

用户报告的硬件流程是在本地修改过的 rc1 上完成，且明确未测完整 2.01 恢复与 `verify-factory`。该报告作为外部实测材料保留，不能充当 rc4 安装包的硬件验收。再次连接时以实时机身版本为准，报告已升级到 2.30 的机身不能重复执行要求 2.01 的 pin 安装/修正。

本版仍需后续实际确认 USB、两种身份驱动绑定、机身回读、updater 写入、卡升级、物理冷启动、完整恢复及功能检查。Mac 包采用 ad-hoc 签名，未 Apple 公证；Windows 包未 Authenticode 签名。软件构建结果、签名状态和硬件验收分别记录。

## 发布后待补充的实际索引

构建结束后补充：完整构建提交、两平台 CI run/job、OS/CPU/Python、测试和子测试计数、跳过原因、警告、包清单、平台专项结果、artifact ID 与 digest。发布结束后再补充：实际 tag 指向、Release 附件大小与 SHA、公开下载复核结果。任何尚未完成的步骤保持未完成状态，不使用历史 rc3 记录填充。

# 1.1.0-rc4：Mac / Windows 软件验收范围与证据索引

## 已发布版本的实际原生结果

经三位智能体独立审查，以下候选通过软件发布验收：源码 **5597eb186095e1cebbdc67838d828fa598219599**，[原生构建 run 48046949260](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48046949260)。macOS job 147410451803 与 Windows job 147410452174 均为 success，且使用同一源码。已核验 v1.1.0-rc4 tag 与二进制均绑定此提交；本段及审查回执属于构建后文档。

| 项目 | macOS | Windows |
|---|---|---|
| 原生环境 | macOS 15.8.2 / arm64 / CPython 3.12.10 | Windows Server 2022 / AMD64 / CPython 3.12.10 |
| 主测试 | 290 passed、12 Windows 专用项 skipped | 301 passed、1 POSIX 专用项 skipped |
| 子测试与警告 | 105 passed、2 条 vendor 正则转义警告 | 105 passed、2 条 vendor 正则转义警告 |
| 报告与新增诊断 | 26 个报告案例及 3 个诊断案例实际通过 | 26 个报告案例、6 个 USB 描述符案例及 3 个诊断案例实际通过 |
| 程序和包 | 114 个 arm64 Mach-O、227 项包清单、4 页 / 19 按钮 GUI、15 项 Terminal 协议、签名及 DMG 只读挂载内容核对通过 | 132 个 AMD64 PE、源码及冻结 ACL helper、冻结入口、1,171 文件安装卸载与用户数据保留通过 |

两个原生包的官方 DAT 均通过签名、1,113,527 个加密块，以及 file_stability 的前后五项身份和最终新句柄完整 SHA/EOF 检查；两次原始摘要均为 6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128，读取长度均为 1,140,252,120 字节。首轮 Mac 失败在本轮未复现；这不反推首轮根因，也没有移除任何检查。

两平台 174 项源树摘要完全相同，对应 171 个 Git 文件与 3 项固定资产。独立下载的 validation 外层 ZIP SHA/CRC 与其 76 / 86 个文件已逐字节核对。发布器已对两份完整 distribution 下载、源码 ZIP、全部载荷和 Release 上传结果完成核验。

- [机器可读原生结果](validation/rc4/native-results.json)
- [共享引擎审查回执](validation/rc4/final-engine-agent-review.json)
- [Mac 审查回执](validation/rc4/final-mac-agent-review.json)
- [Windows 审查回执](validation/rc4/final-windows-agent-review.json)
- [绑定不可变 artifact 摘要的发布批准](validation/rc4/release-approval.json)

审批仅覆盖上述候选的原生软件。Windows Server 2022 不冒充用户的 Windows 11 Home 26100；人工 UAC/跨账号 UAC、真实 sudo、相机 I/O、物理冷启动、菜单升级和完整原厂恢复仍待实际验收。上述新结果没有替代用户 rc1 本地补丁的历史实测。

## 构建时保留的范围说明

本文件随候选构建源码保存，说明 rc4 需要核验的内容和证据边界，**不预先宣告两平台原生 CI、安装包或真机验收通过**。本版实际构建提交、CI run、环境、通过/跳过/警告数量和产物摘要，以同版 `*-validation.zip` 为准；构建及发布完成后，将在 main 的本文件补充实际索引。源码归档和 Release tag 仍绑定实际构建提交，后续文档提交不冒充安装包来源。

## 本轮变化与已完成的报告重建

rc3 已修复成功空读 boot_id、Windows UAC 后旧 jobs ACL 失去普通用户访问，以及 DAT2/DAT3 固定 FAT 时间字导致的原厂 updater 误拒绝。针对报告三个问题的逐项审查没有发现 rc3 修复后仍需改变设备行为的缺陷；rc4 补充准确报告证据和 32 项回归，并重新构建两个平台。

| 新增范围 | 用例数 | 验证内容与边界 |
|---|---:|---|
| 共享引擎精确报告回归 | 26 | 完整报告 SHA 重建、成功空 boot_id、双原始备份、145/146 窗口比较、原始写前/写后检查、新会话读取、updater-only 恢复和拒绝边界；相机与 worker 使用模拟后端 |
| Windows 报告描述符回归 | 6 | 单接口 `054C:0E86` 的 ILCE-7CR 识别及五个拒绝条件；PnP 和 USB 描述符由测试替身提供，没有实际安装驱动 |

原报告、四个完整镜像 SHA、逐字节偏移和 145/146 对照见 [逐项核对](RC4-FIELD-REPORT.zh-CN.md)。[重建 JSON](validation/rc4/field-report-reproduction.json)记录本机已执行的共享测试和来源文件 SHA；其本机结果不能代替下面的两平台原生构建结果。

新增回归位于 [test_field_report.py](../tests/test_field_report.py)和 [test_windows_engine.py](../tests/test_windows_engine.py)。原有 boot_id 协议错误、严格 updater 识别、Windows 权限、任务互斥和跨平台测试继续执行，不以新增用例代替既有检查。

首轮诊断增强前的本地完整源码测试在 macOS arm64 / CPython 3.12.15 执行：287 项通过、12 项跳过、105 项子测试通过，用时 34.95 秒。这是本地源码测试结果，不是 Windows 原生结果，也不代表本版两平台冻结程序和安装包检查已经结束。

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

## 构建源码中的后续索引约定

构建结束后补充：完整构建提交、两平台 CI run/job、OS/CPU/Python、测试和子测试计数、跳过原因、警告、包清单、平台专项结果、artifact ID 与 digest。发布结束后再补充：实际 tag 指向、Release 附件大小与 SHA、公开下载复核结果。任何尚未完成的步骤保持未完成状态，不使用历史 rc3 记录填充。

## 原生构建追加的 DAT 稳定性诊断

首轮候选提交 `5e77223411b77b626c58921b3138bb1a45d698d7` 的 [原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48045006498)中，Windows 全流程成功；Mac 源码测试、Terminal 协议、构建与签名检查后，包内官方 DAT 在最终稳定性检查返回失败，因此该候选未发布。保留的 [首轮失败证据](validation/rc4/first-build-history.json)包含原始结果和附件摘要。

首轮的官方 SHA、签名和解密结果来自前序读取，不能单独证明最后阶段文件未变。旧提示由两处身份比较与一次完整 SHA/EOF 复读共用，原始证据不足以归因到某个字段或 APFS。本版据此补充 `file_stability` 结构化诊断：命名的初始/原句柄/重开句柄快照、失败阶段、最终读取长度与 SHA、EOF 状态。原有 dev/inode/size/mtime/ctime、原始内容和 EOF 检查全部保留，没有增加自动重试或容错放行。

另新增三项稳定性回归，验证复读前/后 ctime 变化仍拒绝、仅 atime 变化仍接受；既有内容变化、短读、尾随数据用例补充了精确诊断断言。

这些诊断适用于 Mac 和 Windows。若遇到同类失败，保留完整任务结果中的 `file_stability` 与原文件，不因首轮 SHA 正确而忽略最后检查；后续重新选择稳定文件应作为一次新的只读校验。最终发布必须由包含该诊断的同一源码重新通过两平台原生构建，首轮 Windows 成功不能代替最终结果。

## 已完成发布与公开下载回核

[v1.1.0-rc4 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4) 已公开发布为 Pre-release，Release ID 473629362。发布来自审批提交 `2ee7e0d7a3526c0d5f8009a90f5bd95623063831`，经 [发布 run 48048680935](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48048680935) 成功执行。实际 tag 指向 `5597eb186095e1cebbdc67838d828fa598219599`；不把审批或后续文档提交当作二进制源码。

发布器下载并核对两份不可变 distribution artifact 的 SHA，检查全部载荷、两个 source ZIP 的174项内容、实际JUnit及平台结果，再创建新tag并核对GitHub实际上传大小/摘要。所有10个附件均为uploaded，且与发布回执相符。

本机随后从公开Release资产接口重新下载两份validation、两份使用说明及SHA256SUMS，共5项。每项实际大小/SHA匹配API；验证包76/86个文件与已审阅CI证据逐字节相同，使用说明与构建源码一致，清单精确覆盖其余9个附件。大体积程序包与完整源码ZIP的实际载荷验证由上述发布workflow完成，本机没有再次下载它们。机器可读结果见 [published-assets.json](validation/rc4/published-assets.json)。

| 附件 | 原始字节数 | SHA-256 |
|---|---:|---|
| [A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe) | 1199357684 | `b802bf3a4208a75d2c7af683286b5b9e6375a3150a8ae199c894fd84e40d28d7` |
| [A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-portable.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-portable.zip) | 1206911505 | `be706e2d5fde4853e01a747f05f95a2f283f317cf0133da81f591792fc5771a5` |
| [A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-source.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-source.zip) | 38189752 | `3dd39559e3064a56579ff33eaf814ef900604e78e1de2ab54702d933e5b83119` |
| [A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-validation.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-validation.zip) | 127781 | `ba52e37389442dbb708e330884d192112d6082954c89196f3672560e6972da87` |
| [A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-source.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-source.zip) | 38189752 | `46098bf85983570ab83645f86cb03637ddb173f36977e8c17df4e763e0767e0a` |
| [A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-validation.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-validation.zip) | 62174 | `678b510234f80f3c9838e8cea20033eb3c493ff292040dd14fe44fc58b2e827f` |
| [A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg) | 1206653832 | `0ee52c9956e7450697d7a1d30a56b4f62f22a3ec34305145fc5a5e04b9f8cb8d` |
| [MACOS-USAGE.zh-CN.txt](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/MACOS-USAGE.zh-CN.txt) | 9543 | `22eb365c3fff3185119ab21cc41d4e6a6dbc4c425e7ca53a1a586992e92a906d` |
| [SHA256SUMS.txt](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/SHA256SUMS.txt) | 1020 | `a79b47edef9dd543b3402451e5a100c847f33641a582a6ed4e6c034c22ac1178` |
| [WINDOWS-USAGE.zh-CN.txt](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/WINDOWS-USAGE.zh-CN.txt) | 23118 | `08f840638d90feda99965b81e06cdb1d2d3dc7a4fbd2b5cb50bc949f86a5453b` |

# A7CR Fully Unlocked · Firmware Studio

Sony **ILCE-7CR** updater 与自定义固件升级研究，以及 macOS / Windows 桌面维修测试应用。
macOS Apple Silicon 与 Windows 原生 x64 已统一发布 **1.1.0-rc3** 预发布版，包含三项问题修复并通过两平台原生软件验收；真机 USB 接管、驱动配合、卡升级、冷启动和完整恢复验收留待连接相机后执行。

**[下载自定义固件 2.30](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30)** · **[2.30 版本及使用说明](docs/FIRMWARE-2.30.zh-CN.md)**

**[下载 Windows 安装程序与便携版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc3)** · **[下载 macOS App](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc3)**

[Windows 使用与详细驱动安装说明](docs/WINDOWS.zh-CN.md) · [本版修复步骤](docs/RC3-FIXES.zh-CN.md) · [两平台原生验收记录](docs/RC3-VALIDATION.zh-CN.md) · [macOS 使用说明](docs/USAGE.zh-CN.txt)

在另一台电脑复现，可复制 **[Mac / Windows 通用 AI agent 提示词](docs/AI-AGENT-PROMPT.zh-CN.md)**，按本机平台选择对应 Release、源码与验证流程。

## 自定义固件 2.30

用户提供的 2.3 版本在 DAT 头中记录为 **2.30**，本次独立发布为 `firmware-v2.30`。文件适用于 ILCE-7CR、region 0，大小 1,140,252,120 字节，SHA-256 为 `248f4032381a81dd64796dabc6a1cf3f44d339856f5dd0bd603b7c7ab2e311d7`。现有 Mac / Windows App 通过选择 DAT 导入；安装包版本和内置 Sony 2.01 恢复文件保持原来的发布基线。

随包研究说明将本版标为 GR3X Positive/Negative cube 版，槽 3/4 为 Ricoh Negative / Positive。本次完整离线验签、全部加密块和文件哈希检查通过；滤镜画面、相机更新和从本版恢复原厂尚待真机验收，因此标记为 Pre-release。首次安装 pin 与已有 pin 的升级路径、SD 制卡、版本限制和恢复步骤见 [2.30 专用说明](docs/FIRMWARE-2.30.zh-CN.md)。

## Windows 安装

**rc3 修复 boot_id 空读、UAC 后旧 jobs ACL 锁死，以及 DAT2/DAT3 固定 FAT 时间字导致的原厂镜像误拒绝。** Windows 新增“说明与记录 → 修复旧任务目录权限”，只处理本机日志权限，不连接相机或重放任务。升级、日志字段及精确兼容范围见 [三项修复说明](docs/RC3-FIXES.zh-CN.md)。

Windows 版是 x64 应用，提供 `Setup.exe` 与便携 ZIP；两者均包含运行时、USB 库、两种 updater、验证公钥及 Sony 原始 2.01 DAT，无需另装 Python。下载后先核对同一 Release 的 `SHA256SUMS.txt`，安装或完整解压，再运行 `A7CR Firmware Studio.exe` 的“软件自检”。

普通 A7CR 身份与临时服务身份 `054C:0336` **分别需要 WinUSB**。工具提供只读“驱动诊断”和独立的“准备服务模式驱动”流程；首次连接时按 [Windows 驱动说明](docs/WINDOWS.zh-CN.md)选择实际设备和接口，通过 Zadig 安装。安装程序不会给其他设备自动替换驱动。

Windows GUI 正常以普通用户运行，设备维护任务单独通过可见 UAC 启动。每次任务记录保存在 `%LOCALAPPDATA%\A7CR Firmware Studio\jobs`，失败后不会自动重放。安装器拒绝覆盖非空目录，卸载保留任务备份和用户新增文件。当前候选版未进行 Authenticode 签名。

Windows 软件验证覆盖真实 Windows 进程、任务互斥与 ACL、冻结后的引擎/界面/任务程序、官方 DAT、安装与卸载。具体 OS、架构、通过和跳过项目见同一 Release 的 validation ZIP 与 [Windows 发布说明](docs/RELEASE-1.1.0-rc3.zh-CN.md)。这些结果不替代相机验收。

## macOS 安装

本次重新构建 macOS **1.1.0-rc3**，包含共享 boot_id 与 FAT 时间字兼容修复。旧 Mac 1.0.0-rc1 包保持历史原件，须下载完整新 DMG 才能获得修复。Mac 使用 Terminal/sudo 与 POSIX 所有权路径，不使用 Windows ACL 修复入口。

适用于 **Apple Silicon Mac、macOS 14 或更新版本**。DMG 约 1.2 GB，包含运行时、USB 库、两种 updater、验证公钥和 Sony 原始 2.01 固件；无需安装 Python 或 Homebrew。

1. 从上方 Release 下载 `A7CR-Firmware-Studio-1.1.0-rc3-macOS-arm64.dmg`。
2. 打开 DMG，将 `A7CR Firmware Studio.app` 拖入“应用程序”，推出 DMG 后启动。
3. 本版本使用 ad-hoc 签名，尚未 Apple 公证。若系统拦截，在“系统设置 → 隐私与安全性”中对本应用选择“仍要打开”；无需关闭系统保护。
4. 先运行“软件自检”。不连接相机也能校验固件。

本版 DMG 及全部附件的大小与 SHA-256，以 **v1.1.0-rc3** Release 的资产记录和 `SHA256SUMS.txt` 为准；两者交叉核对后再安装。历史 v1.0.0-rc1 的 DMG 哈希只用于旧构建素材，不适用于新版安装包。

## 功能与使用流程

| 功能 | 实现范围 |
|---|---|
| 识别与备份 | 被动 USB 识别；设备任务实时绑定机身；保存两份 updater 备份和操作证据 |
| 安装研究 updater | 校验候选 DAT 与实时版本，变化窗口写入并整分区回读 |
| 修正 updater | 将已审阅的旧 stub / 原厂 / pin 状态修正为指定研究 pin |
| 准备升级卡 | DAT 机型、区域、RSA 签名、BCD 版本及全部加密块校验；复制后回读，拒绝覆盖不同文件 |
| 恢复原厂 2.01 | 恢复原厂 updater，准备版本标记，再使用内置 Sony 原始 DAT 在机身执行卡升级 |
| 核验原厂文件 | 比较 `/system`、`/cp`、`/usr` 共 1,050 个官方普通文件，缺失或不一致不会算作通过 |

**自定义升级：** 识别并备份 → 选择研究签名 DAT → 核对当前 updater；需要安装/修正时，仅在受支持的 2.01 状态执行并冷启动后核验；已有指定 pin 且版本低于目标时读回核验后继续 → 通过独立读卡器准备升级卡 → 相机菜单执行升级 → 检查实际功能。2.30 的具体分支见上方专用说明。

**原厂恢复：** 恢复原厂 updater → 冷启动后核验 → 选择“使用内置原厂 2.01” → 准备原厂恢复（更新版本标记设为 2.00）→ 准备官方升级卡 → 相机菜单执行 2.01 更新 → 冷启动 → 重新读取及核验原厂程序文件 → 完成拍摄、对焦、视频、回放等验收。

macOS 设备操作使用可见 Terminal 请求管理员授权，记录保存在 `~/Library/Application Support/A7CR Firmware Studio/jobs`；Windows 使用可见 Task Runner 按需请求 UAC，记录保存在 `%LOCALAPPDATA%\A7CR Firmware Studio\jobs`。密码不会交给 App。每次任务只执行一次；重新打开应用只读取已有结果，不重放命令。两份本机备份通常在同一磁盘，应另存一份到其他介质。

## 支持条件与验证状态

- 安装／修正研究 updater 要求实时版本标记 **2.01**；安装时所选研究 DAT 必须属于 A7CR、region 0，且版本严格高于当前版本。
- updater 接受原始整镜像精确匹配，或仅 DAT2/DAT3 四个有效 FAT 时间字不同、其余全部字节仍规范化匹配已审阅镜像。原始备份、写前比较、写后整分区回读不归一化；其他变化会备份后停止。
- App 导入已有自定义 DAT。本版本不提供任意固件补丁或创意外观编辑器。
- “版本标记已修改”“updater 已回读”“升级卡已复制”“官方文件匹配”和“整机验收通过”分别记录，不能相互替代。
- 原厂文件参考不覆盖所有分区、rootfs、WBI、全部设置或校准数据；机身专属数据不被通用镜像替换。

macOS 1.0.0-rc1 基线验证包括 **63 tests + 80 subtests**、12 项 Terminal 协议检查、最终包内引擎 10 项验收；实际 AArch64 写入／读取 worker 的离线模拟分别通过 6 项／3 项。官方参考中的 1,050 个文件已从实际 Sony 2.01 DAT 独立全量核对，零差异。

历史 macOS 1.0.0-rc1 的代码签名完整性、DMG 校验、挂载后 138 个文件／链接比对通过。这些旧版结果不作为 rc3 的包验收；rc3 的实际证据见 v1.1.0-rc3 Release 的 validation ZIP。

历史 Windows **1.1.0-rc2** 已通过原生 x64 CI：126 项测试、105 项子测试通过，1 项平台条件跳过；安装后 1,158 个文件核验及实际卸载通过。详情与固定附件哈希见 [rc2 验收记录](docs/WINDOWS-RC2-VALIDATION.zh-CN.md)。真机读取、升级与完整恢复仍待验收。

rc3 使用提交 `c68d3f144f46583635397c954f35381945c522c6` 的同一份源码，[原生 CI run 48039718330](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48039718330) 两平台全部通过：Mac 为 **255 passed、12 skipped、105 subtests passed**；Windows 为 **266 passed、1 skipped、105 subtests passed**。两平台共享引擎测试均实际执行，没有失败或错误。

三位智能体分别核对共享引擎、Windows 权限/实际安装包与 Mac App/DMG，并交叉验证 163 项源码 provenance。具体包文件数、跳过原因、警告和验证边界见 [本版原生验收记录](docs/RC3-VALIDATION.zh-CN.md)；原始结果随本版两个 validation ZIP 提供。构建后的文档记录不改变安装包/tag 所绑定的源码提交。

## 源码与重建

仓库提供 Swift/AppKit 前端、Python 引擎、测试、原始 worker C 源码与第三方声明。体积较大的 updater 镜像及图标保存在 Release 的完整 source ZIP 中。

Windows 重建见 [Windows 使用说明第 9 节](docs/WINDOWS.zh-CN.md#9-从源码重建-windows-包) 和 [构建说明](docs/BUILD.md)。GitHub Actions 在 Windows x64 runner 中构建并执行软件验收，发布资产附带对应源码与证据。

复现本次 macOS 1.1.0-rc3 时检出 `v1.1.0-rc3`，准备 Xcode Command Line Tools 与 Python 3.12，下载对应 source ZIP 后执行：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python scripts/restore_release_assets.py --source-archive /absolute/path/A7CR-Firmware-Studio-1.0.0-rc1-source.zip
.venv/bin/python -m pytest -q tests
.venv/bin/python scripts/build_macos.py --official-dat /absolute/path/BODYDATA.DAT --output /absolute/path/fresh-output --dmg
```

构建所需官方 DAT SHA-256 为 `6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`。可使用已发布 App 内 `Contents/Resources/firmware/BODYDATA-2.01.DAT`，或参照 [Sony 2.01 官方页面](https://service.sony.com.cn/download/firm/00003057.html)取得并校验。

| 路径 | 内容 |
|---|---|
| `ui/App.swift` | 原生界面与一次性 Terminal 任务 |
| `engine/main.py` | CLI、资产校验及设备任务锁 |
| `engine/firmware.py` | 流式 DAT 验签与完整块校验 |
| `engine/device.py` | 实时身份、备份、严格协议、写入及恢复流程 |
| `engine/card.py` | 存储卡文件准备与回读 |
| `tests/` | 离线测试 |
| `worker-source/` | 随研究材料提供的原生 worker C 源码 |
| `licenses/` | 来源与第三方权利声明 |

## 研究来源

参考 [QAQLeonard/a7c2-tools 固定提交](https://github.com/QAQLeonard/a7c2-tools/tree/af4228d38fb7aa0577d13b38fd986622dff9f009)的 updater trust、Mac Terminal 授权、卡升级及分阶段恢复设计。A7CR 资产来自本项目提供的 Mac 与 Windows 研究材料，并经过独立比对；未将 A7C2 的机型、分区内容或 AP/CP 哈希直接当作 A7CR 参数。

本版本用于内部维修测试。第三方代码与 Sony 固件保留各自权利，见 [来源声明](licenses/NOTICE.txt)；仓库名称和本软件不构成 Sony 或 Apple 的认证或背书。研究私钥和机身专属备份不作为发布资产。

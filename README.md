# A7CR Fully Unlocked · Firmware Studio

Sony **ILCE-7CR** updater 与自定义固件升级研究，以及原生 macOS 内部维修测试应用。
当前交付为 **A7CR Firmware Studio 1.0.0-rc1**：软件与离线验证已完成，新 App 的真机 USB 接管、卡升级、冷启动和完整恢复验收待执行。

**[下载 macOS App 与研究成果](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.0.0-rc1)** · [详细使用说明](docs/USAGE.zh-CN.txt) · [交叉验证报告](docs/VALIDATION.zh-CN.txt)

在另一台电脑复现，可复制 **[Mac / Windows 通用 AI agent 提示词](docs/AI-AGENT-PROMPT.zh-CN.md)**。它会按本机平台选择安装、构建和验证流程；Windows 路径包含尚需完成的原生移植工作，当前没有已验收的 Windows 安装包。

## 安装

适用于 **Apple Silicon Mac、macOS 14 或更新版本**。DMG 约 1.2 GB，包含运行时、USB 库、两种 updater、验证公钥和 Sony 原始 2.01 固件；无需安装 Python 或 Homebrew。

1. 从上方 Release 下载 `A7CR-Firmware-Studio-1.0.0-rc1-macOS-arm64.dmg`。
2. 打开 DMG，将 `A7CR Firmware Studio.app` 拖入“应用程序”，推出 DMG 后启动。
3. 本版本使用 ad-hoc 签名，尚未 Apple 公证。若系统拦截，在“系统设置 → 隐私与安全性”中对本应用选择“仍要打开”；无需关闭系统保护。
4. 先运行“软件自检”。不连接相机也能校验固件。

DMG SHA-256：

```text
9277ffa7872abdcb047e85b99169b86eb613dd6de104e04083d239314f2e338c
```

全部附件的哈希见 Release 中的 `SHA256SUMS.txt`。

## 功能与使用流程

| 功能 | 实现范围 |
|---|---|
| 识别与备份 | 被动 USB 识别；设备任务实时绑定机身；保存两份 updater 备份和操作证据 |
| 安装研究 updater | 校验候选 DAT 与实时版本，变化窗口写入并整分区回读 |
| 修正 updater | 将已审阅的旧 stub / 原厂 / pin 状态修正为指定研究 pin |
| 准备升级卡 | DAT 机型、区域、RSA 签名、BCD 版本及全部加密块校验；复制后回读，拒绝覆盖不同文件 |
| 恢复原厂 2.01 | 恢复原厂 updater，准备版本标记，再使用内置 Sony 原始 DAT 在机身执行卡升级 |
| 核验原厂文件 | 比较 `/system`、`/cp`、`/usr` 共 1,050 个官方普通文件，缺失或不一致不会算作通过 |

**自定义升级：** 识别并备份 → 选择研究签名 DAT → 安装研究 updater → 冷启动后核验 → 通过独立读卡器准备升级卡 → 相机菜单执行升级 → 检查实际功能。

**原厂恢复：** 恢复原厂 updater → 冷启动后核验 → 选择“使用内置原厂 2.01” → 准备原厂恢复（更新版本标记设为 2.00）→ 准备官方升级卡 → 相机菜单执行 2.01 更新 → 冷启动 → 重新读取及核验原厂程序文件 → 完成拍摄、对焦、视频、回放等验收。

设备操作使用可见 Terminal 请求管理员授权，密码不会交给 App。每次任务只执行一次；重新打开应用只读取已有结果，不重放命令。记录默认保存在 `~/Library/Application Support/A7CR Firmware Studio/jobs`。两份本机备份通常在同一磁盘，应另存一份到其他介质。

## 支持条件与验证状态

- 安装／修正研究 updater 要求实时版本标记 **2.01**；安装时所选研究 DAT 必须属于 A7CR、region 0，且版本严格高于当前版本。
- 当前只接受已审阅的精确 updater 镜像。未知构建会备份后停止；没有为未经实测的 FAT 时间戳变化放宽校验。
- App 导入已有自定义 DAT。本版本不提供任意固件补丁或创意外观编辑器。
- “版本标记已修改”“updater 已回读”“升级卡已复制”“官方文件匹配”和“整机验收通过”分别记录，不能相互替代。
- 原厂文件参考不覆盖所有分区、rootfs、WBI、全部设置或校准数据；机身专属数据不被通用镜像替换。

本轮验证包括 **63 tests + 80 subtests**、12 项 Terminal 协议检查、最终包内引擎 10 项验收；实际 AArch64 写入／读取 worker 的离线模拟分别通过 6 项／3 项。官方参考中的 1,050 个文件已从实际 Sony 2.01 DAT 独立全量核对，零差异。

代码签名完整性、DMG 校验、挂载后 138 个文件／链接比对通过。上述结果均不代表新 App 已完成真机升级和恢复验收。详细证据见 Release 的 validation ZIP。

## 源码与重建

仓库提供 Swift/AppKit 前端、Python 引擎、测试、原始 worker C 源码与第三方声明。体积较大的 updater 镜像及图标保存在 Release 的完整 source ZIP 中。

在 macOS Apple Silicon 上，准备 Xcode Command Line Tools 与 Python 3.12，下载对应 source ZIP 后执行：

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

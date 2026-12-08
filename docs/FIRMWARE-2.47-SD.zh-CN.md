# A7CR 2.47 外置 SD 六槽滤镜完整使用说明

> **历史原件，已发现图像不一致。** 本页保留用户提供的 2.47，完整 SHA 不变。进一步逐像素核对确认：六槽名称和顺序对应，但普通 / 选中共 12 图标全部与 BIN 不同；紧凑和纵向视图不能随任意 BIN 同步。请使用 [2.48 修复版及完整说明](FIRMWARE-2.48-SD.zh-CN.md)。本页的“修复”描述仅指原 2.47 相对 2.46 的历史改动，不代表通过当前一致性要求。

本页合并此前的 updater、2.30 固件、原厂 2.01 恢复方案与新增的 **2.47 + A7CR6.BIN** 研究。适用于 Sony **ILCE-7CR / region 0**，配合 [Mac / Windows Firmware Studio 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)。App 版本与固件版本相互独立。

**[下载 2.47 固件及 SD 色表](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.47)**。这是离线验证的研究预发布；本次未连接相机、未写 USB/SD，也没有完成 2.47 的机身升级、实拍或恢复验收。

## 1. 两个文件如何配合

| 文件 | 用途 | 字节数 | SHA-256 |
|---|---|---:|---|
| `BODYDATA.DAT` | 2.47 固件：保留 2.46 的 SD 加载器，修复新六槽静态名称和图标 | 1140252120 | `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf` |
| `A7CR6.BIN` | 六个 CP 色彩校正表、名称、短码及 12 个普通/选中图标 | 83802 | `731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7` |

两者最终均放在 SD 卡**根目录**，不是 DCIM 或压缩包内。`A7CR-2.47-SD-companion.zip` 包含 BIN、说明及校验清单，**不含约 1.14 GB 的 DAT**；DAT 需另行下载。不要把完整 research ZIP 或 `.xz` 重建差分放入相机，也不要把任意 `.cube` 改名成 BIN。

加载器会查找 `X:/A7CR6.BIN`（研究代码扫描 A–Z），校验后导入 `/cp/cpapp-b.bin` 并处理机内菜单资源。这里包含**机内文件写入**，不是已证实的逐张照片临时读取 SD LUT。删除 BIN、换卡或取卡不等于恢复原厂；自动撤销、热换卡生效时机、掉电行为尚待真机验证。保留这份匹配的 BIN，升级后先按下文检查。

## 2. 六槽与旧方案的关系

| 槽 | 2.30 研究名称 | 2.47 配套 BIN 名称 | 新短码 |
|---:|---|---|---|
| 1 | Leica M9 | Hasselblad X1D II | X1D |
| 2 | Leica M240 | Kodak 5207 Standard Pro-S | 5207 |
| 3 | Ricoh Negative | LL Teal | TEL |
| 4 | Ricoh Positive | Leica M9 Standard | M9 |
| 5 | Classic Negative | CLASSIC Neg. (GFX100S II) | NC |
| 6 | Classic Chrome | Ricoh Negative | RN |

仍为六槽，不能将两版叠加理解为十二槽。名称记录了研究包的目标风格，未证明原品牌相机色彩、原生标定或实拍等效。2.30 的 Ricoh cube 拟合路线继续保留在 [2.30 文档](FIRMWARE-2.30.zh-CN.md)，并未被重新命名为 2.47。

2.47 相对 **2.46** 的变更是：68 个语言资源中六个名称、普通/选中/紧凑共 18 个静态图标，以及对应分区校验。AP 加载器、CP 和色表在 **2.46 → 2.47** 之间未变；这句话不适用于与 2.30 的比较。2.47 不自动证明旧研究所有 FL2/FL3、卡槽记忆及设置行为得到保留，验收时仍需检查。

![2.47 六槽静态普通图标](../research/sd-lut/2.47/upstream/icons/contact_normal.png)

## 3. 下载与离线检查

在新建的 `A7CR-2.47` 本机目录中保存 Release 的 DAT、BIN、`SHA256SUMS.txt`、使用说明及验证附件，避免与 Sony 原厂同名 DAT 混放。先检查 Release API 的文件大小和 digest，再与本页固定摘要比较。ZIP 解压后也要核验实际 BIN。

macOS（在下载目录打开终端）：

```sh
shasum -a 256 BODYDATA.DAT A7CR6.BIN
```

Windows PowerShell：

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\BODYDATA.DAT
Get-FileHash -Algorithm SHA256 -LiteralPath .\A7CR6.BIN
(Get-Item -LiteralPath .\BODYDATA.DAT).Length
(Get-Item -LiteralPath .\A7CR6.BIN).Length
```

结果必须与第 1 节一致。Windows 大写哈希与小写等价。`SHA256SUMS.txt` 覆盖发布的全部其他附件；只有下载齐全部附件时才对整个清单运行 `shasum -c`。

1. 安装 rc4 App 并运行“软件自检”。Mac 为 Apple Silicon / macOS 14+，Windows 为原生 x64；普通使用无需安装 Python。
2. 在“固件与升级卡”选择本版 DAT，执行“校验所选固件”。确认 **research、ILCE-7CR、region 0、2.47**，签名及全部加密块校验通过，最终 SHA 与上表一致。
3. App 包内 Sony `BODYDATA-2.01.DAT` 继续用于原厂恢复，不能用 2.47 替换它。rc4 已发布安装包没有重新打包；最新研究说明以本仓库及 firmware-v2.47 附件为准。
4. 可选开发验证：在完整仓库根目录运行下列标准库工具（Python 3.10+；Windows 可用 `py -3` 代替 `python3`）：

```sh
python3 scripts/inspect_sd_lut.py research/sd-lut/2.47/sd/A7CR6.BIN --release
```

检查 `ok`、`matches_published_247_companion`、`literal_reencoding_identical` 均为 true。检查自己下载的 BIN 时，将路径换成该文件。输出是纯 JSON，无相机操作。结构校验不能代替整文件摘要：BIN 内的三处 CRC 不覆盖六个色表载荷，合法系数被改动仍可能通过结构检查。

## 4. 根据机身现状选择 updater 路径

连接相机后的操作需由用户开始真机验收。先确认实时版本、ILCE-7CR 产品名、稳定序列号、updater 整分区原始回读及备份；每次只连接一台相机，USB 直连、大容量存储 MSC，电量至少 75%。保留已有 jobs 和双份原始备份，并另存一份。

| 实时状态 | 进入 2.47 的路径 |
|---|---|
| 2.01，updater 为已审阅原厂 / pin | 读取与备份 → 选择并校验 2.47 DAT → 按 App 的“安装研究 updater”流程 → 任务结束后冷启动 → 重新读取核验 → 制卡 |
| 2.01，已审阅旧 stub | 读取备份 → “修正研究 updater”到指定 pin → 任务结束后冷启动 → 重新读取核验 → 制卡 |
| 已具备本项目指定 pin，实时版本低于 2.47，例如 2.30 / 2.46 | 读取备份并确认 pin 与实时版本 → 准备 2.47 卡；无需重复安装 / 修正 pin |
| 已是 2.47 或更高 | 当前直接升级路径不支持同版重刷或降级；保留状态并按恢复需要另行处理 |
| updater 未知，或非 2.01 且未具备指定 pin | 当前 App 不支持直接安装 / 修正；保留证据，不能跳过校验 |

指定 pin 的参考 / canonical SHA 为 `266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3`。DAT2/DAT3 时间兼容时 raw SHA 可以不同，原始备份与写后完整回读仍使用真实原始字节；详见 [rc4 修复记录](RC4-FIELD-REPORT.zh-CN.md)。原厂 updater 不接受本研究签名 DAT。

Windows 驱动沿用 [详细安装说明](WINDOWS.zh-CN.md)：普通实际相机接口与临时服务身份 `054C:0336` 分别绑定 WinUSB，普通 PID 以实机为准。用 App“驱动诊断”和独立“准备服务模式驱动”任务，在任务结束后再用 Zadig 绑定服务身份并按提示冷启动。不要在设备任务进行中改驱动。仅下载、校验与独立读卡器操作不需要相机 WinUSB。Mac 沿用 [macOS 说明](USAGE.zh-CN.txt) 的 Terminal/sudo 流程。

## 5. 准备包含 DAT 和 BIN 的 SD 卡

1. 先保存卡内数据。使用经相机格式化的 FAT32/exFAT SD 卡，取出后接独立读卡器；App 不负责格式化。
2. 在 App 中选中已验证的 **2.47 DAT** 和实际 SD 卷根目录，执行“校验并复制到升级卡”，等待完整复制及回读成功。当前 rc4 这一步**只复制 DAT**。
3. 另外用 Finder / 文件资源管理器，将已核验的 **A7CR6.BIN** 复制到同一 SD 根目录。若卡上已有不同 BIN，先保存它并记录哈希，再由用户决定替换；不要无提示覆盖研究数据。DAT 已存在且不同也应先备份，App 会拒绝覆盖。
4. 从读卡器重新读取卡上两个文件的 SHA-256，与第 1 节逐一比较。macOS 将下面 `/Volumes/实际卡名` 替换成实际路径；Windows 将 `E:` 替换成实际 SD 盘符，不能照抄目标盘。

```sh
shasum -a 256 '/Volumes/实际卡名/BODYDATA.DAT' '/Volumes/实际卡名/A7CR6.BIN'
```

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\BODYDATA.DAT'
Get-FileHash -Algorithm SHA256 -LiteralPath 'E:\A7CR6.BIN'
```

5. 根目录必须是以下两个实际文件，检查系统没有隐藏额外扩展名（例如 `.BIN.bin`）。不要复制成子目录，也不要只把 ZIP 放在卡上。

```text
SD 根目录/
  BODYDATA.DAT    ← 2.47，1140252120 B
  A7CR6.BIN       ← 配套六槽，83802 B
```

6. 安全推出，装回相机。在机身版本 / 软件更新菜单确认目标 **2.47**，由用户开始更新，保持供电，按机身提示完成并冷启动。具体菜单显示和该加载器首次执行时机仍需现场记录，不假定一次复制就已安装色表。
7. 升级后检查第 6 节。建议继续保留配套 BIN；DAT 可在确认升级完成并保存证据后单独归档，切勿把原厂恢复 DAT 与研究 DAT 混用。

## 6. 真机验收与排查

本次仅离线验证。首次真机验收记录以下结果及原始日志，失败时先读取证据，不自动重放刷写任务：

- 实际版本 2.47、机身身份、pin 完整回读和备份；相机正常拍摄、自动对焦、视频、回放。
- 六槽顺序 X1D / 5207 / TEL / M9 / NC / RN；普通、选中、紧凑视图以及简介 / tab 标题，分别拍照记录。静态图标正确本身不能证明 CP 表已经导入。
- 在相同场景、曝光、白平衡和设置下逐槽拍摄；保存 JPEG/RAW 和设置。记录滤镜效果、切槽与冷启动后的行为，不用风格名代替实拍证明。
- 由获授权的研究工具只读核对 `/cp/cpapp-b.bin@0x8008` 六个 FNV 和 `0x8020` 的 7290 B 是否对应 BIN；本仓库的 BIN 工具输出期望 FNV，但 rc4 GUI 尚无专用 SD 加载器状态按钮。
- 如出现 `A7CRIC.LOG`，先保存原文件；它可能含错误诊断，缺失日志不能直接判定成功或失败。按需要只读保存 `/tmp/jiritsu/a7cr.ic.result`、`a7cr.ic-h2.result` 和机内资源状态，不自动删除 `.a7cr-ic-*`。
- 取卡、换卡、二次启动、异常中断及 2.47 → 2.01 完整恢复尚未验证。首次成功也不能推导全部这些场景都通过。

若菜单无法识别 DAT，核对机型、根目录、文件名、SHA、实时版本和 pin。若图名不一致，先核对 BIN 是否为本页精确摘要，再检查运行时覆盖与机内资源；不要只换名字来掩盖表或图标顺序问题。

## 7. 恢复 Sony 原厂 2.01 / 返回旧研究

删除 BIN 或恢复 updater 不足以恢复原厂程序。2.47 固件和配套 BIN 都不是原厂恢复输入。使用已有 [分阶段原厂恢复流程](FIRMWARE-2.30.zh-CN.md#6-从-230-恢复-sony-原厂-201)：

1. 备份当前状态，准备一张不含 `A7CR6.BIN` / 研究 DAT 的独立恢复卡，先保存原 SD 数据。对当前加载器何时重导入仍有疑问时应先定位，不能靠删除文件推断撤销成功。
2. “恢复原厂 updater”并核对整分区回读；正常结束任务，按提示冷启动，再重新核验。
3. “使用内置原厂 2.01”，核对 Sony DAT 摘要 `6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`；在原厂 updater 已核实后，“准备原厂 2.01 恢复”将版本标记准备为 2.00。这只准备升级条件，不是已恢复。
4. 独立读卡器复制并回读 Sony 原始 DAT，然后由机身菜单执行 2.01 更新、冷启动，检查版本与 updater。
5. 运行“核验原厂程序文件”，比较 `/system`、`/cp`、`/usr` 的 1050 个官方普通文件；另外检查色表 / 菜单、设置和整机功能。该清单不覆盖所有分区、校准及所有新增运行时文件，本次没有验证从 2.47 完整恢复。

若需要返回 2.30，不能直接将低版本 DAT 当作升级；应先完成并验收原厂恢复，再按 2.30 的已定义研究路径处理。不要为了绕过版本检查单独手改 dat4、改日志或放宽镜像白名单。

## 8. 自定义其他六槽与证据范围

[研究整合说明](../research/sd-lut/2.47/README.md) 包含格式、源报告、纠错、离线验证及原文件精确重建方法。`tools/sd_lut/a7cr6.py` 提供无设备 I/O 的格式解析 / 编码库；自定义表、长名、短码、普通 / 选中图标必须逐槽一起审阅。

A7IC 只有 12 个普通 / 选中图标，没有紧凑 / 竖屏图标。2.47 的六个紧凑图标是固件静态资源：任意替换 BIN 后，它们不会保证跟着新短码更新。当前随包只交付这组固定六槽，不宣称支持任意 `.cube` 一键转换或完全动态改名。三平面系数的物理轴、ISP 映射和风格等效仍有未证实部分。

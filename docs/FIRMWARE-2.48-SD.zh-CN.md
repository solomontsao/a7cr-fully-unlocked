# A7CR 2.48：BIN 驱动的全部已定位标签视图同步

本页合并此前的 updater、2.30 固件、原厂 2.01 恢复方案与新增的 **2.48 + A7CR6.BIN** 研究。适用于 Sony **ILCE-7CR / region 0**，配合 [Mac / Windows Firmware Studio 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)。App 版本与固件版本相互独立。

**[下载 2.48 固件及 SD 色表](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.48)**。这是离线验证的研究预发布；本次未连接相机、未写 USB/SD，也没有完成 2.48 的机身升级、实拍或恢复验收。

## 1. 两个文件如何配合

| 文件 | 用途 | 字节数 | SHA-256 |
|---|---|---:|---|
| `BODYDATA.DAT` | 2.48 固件：新同步 worker；名称、24 图标窗口及默认色表与 BIN 统一 | 1140252120 | `d2e1d455b2cebe46effb789c096b0ccbb73ce275cc857d9a7583badf76ab58f1` |
| `A7CR6.BIN` | 六个 CP 色彩校正表、名称、短码及 12 个普通/选中图标 | 83802 | `731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7` |

两者最终均放在 SD 卡**根目录**，不是 DCIM 或压缩包内。`A7CR-2.48-SD-companion.zip` 包含 BIN、说明及校验清单，**不含约 1.14 GB 的 DAT**；DAT 需另行下载。不要把完整 research ZIP 或 `.xz` 重建差分放入相机，也不要把任意 `.cube` 改名成 BIN。

2.48 使用新 `A7CRIC02` 同步 worker，沿用现有的开机单次线程钩子与 Sony SD 读接口，扫描 `A:/A7CR6.BIN` 至 `Z:/A7CR6.BIN`。有效 BIN 是名称、图像和色表的来源：68 个横向 / 纵向语言资源的 408 个名称、两个图像资源内的 24 个窗口、CP 中六张表一起规划、备份、暂存、提交和回读。

这会持久改写机内文件。相同 BIN 再启动不重复改写；无卡或无效 BIN 保留已安装内容，删除 BIN 不会恢复原厂。**不支持运行中热换 BIN 后立即刷新**。文件同步与 UI 缓存刷新是两件事；现有钩子的实际触发时机、机内写权限、首次启动后的缓存表现仍需真机验收。首次更换后应完成同步核验，再完整关机重启，确认所有视图及拍摄效果。

## 2. 六槽与旧方案的关系

| 槽 | 2.30 研究名称 | 2.48 配套 BIN 名称 | 新短码 |
|---:|---|---|---|
| 1 | Leica M9 | Hasselblad X1D II | X1D |
| 2 | Leica M240 | Kodak 5207 Standard Pro-S | 5207 |
| 3 | Ricoh Negative | LL Teal | TEL |
| 4 | Ricoh Positive | Leica M9 Standard | M9 |
| 5 | Classic Negative | CLASSIC Neg. (GFX100S II) | NC |
| 6 | Classic Chrome | Ricoh Negative | RN |

仍为六槽，不能将两版叠加理解为十二槽。名称记录了研究包的目标风格，未证明原品牌相机色彩、原生标定或实拍等效。2.30 的 Ricoh cube 拟合路线继续保留在 [2.30 文档](FIRMWARE-2.30.zh-CN.md)，并未被重新命名为 2.48。

原 2.47 的六槽名称顺序已经正确，但普通 / 选中图标由字体重新绘制，和 BIN 原图的可见区域各差 **367–423 像素**。新 2.48 直接复制 BIN 的 12 个图像载荷；紧凑 6 个用选中图、纵向 6 个用普通图，将完整 70×35 图按固定最近邻规则缩为 58×30，并清零 stride 填充。不依赖字体、OCR 或写死的六个名字。

| 视图 | 资源与槽 k=0..5 | 与 BIN 的关系 |
|---|---|---|
| 普通 | image_00，0x6c5+k | 普通原始载荷逐字节一致 |
| 选中 | image_00，0x8ef+13k | 选中原始载荷逐字节一致 |
| 紧凑 | image_00，0x181a+13k | 选中原图按 70×35 → 58×30 派生 |
| 纵向 | image_01，0x13a3+k | 普通原图按 70×35 → 58×30 派生 |

紧凑 / 纵向尺寸不同，不能称为与原图逐字节相同；保证的是来源和确定的像素变换。此处“全部”指当前固件中已定位的这四类、共 24 个窗口；不能推广到未来未知资源或所有显示状态已经真机验收。新 DAT 的静态名称、图标及默认 CP 表也取自随包 BIN，无卡时不会再回到旧的另一组默认表。

相对原 2.47，仅 n8 的 CP 表窗口、n15 的 AP worker / 68 个名称文件 / 两个图像文件，以及分区校验发生变化。2.30 旧研究、rc4 App 和原厂 2.01 恢复资产继续保留。FL2/FL3、卡槽记忆和设置仍需功能验收。

## 3. 下载与离线检查

在新建的 `A7CR-2.48` 本机目录中保存 Release 的 DAT、BIN、`SHA256SUMS.txt`、使用说明及验证附件，避免与 Sony 原厂同名 DAT 混放。先检查 Release API 的文件大小和 digest，再与本页固定摘要比较。ZIP 解压后也要核验实际 BIN。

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
2. 在“固件与升级卡”选择本版 DAT，执行“校验所选固件”。确认 **research、ILCE-7CR、region 0、2.48**，签名及全部加密块校验通过，最终 SHA 与上表一致。
3. App 包内 Sony `BODYDATA-2.01.DAT` 继续用于原厂恢复，不能用 2.48 替换它。rc4 已发布安装包没有重新打包；最新研究说明以本仓库及 firmware-v2.48 附件为准。
4. 可选开发验证：在完整仓库根目录运行下列标准库工具（Python 3.10+；Windows 可用 `py -3` 代替 `python3`）：

```sh
python3 scripts/inspect_sd_lut.py research/sd-lut/2.47/sd/A7CR6.BIN --release
```

检查 `ok`、`matches_published_247_companion`、`literal_reencoding_identical` 均为 true。检查自己下载的 BIN 时，将路径换成该文件。输出是纯 JSON，无相机操作。结构校验不能代替整文件摘要：BIN 内的三处 CRC 不覆盖六个色表载荷，合法系数被改动仍可能通过结构检查。

## 4. 根据机身现状选择 updater 路径

连接相机后的操作需由用户开始真机验收。先确认实时版本、ILCE-7CR 产品名、稳定序列号、updater 整分区原始回读及备份；每次只连接一台相机，USB 直连、大容量存储 MSC，电量至少 75%。保留已有 jobs 和双份原始备份，并另存一份。

| 实时状态 | 进入 2.48 的路径 |
|---|---|
| 2.01，updater 为已审阅原厂 / pin | 读取与备份 → 选择并校验 2.48 DAT → 按 App 的“安装研究 updater”流程 → 任务结束后冷启动 → 重新读取核验 → 制卡 |
| 2.01，已审阅旧 stub | 读取备份 → “修正研究 updater”到指定 pin → 任务结束后冷启动 → 重新读取核验 → 制卡 |
| 已具备本项目指定 pin，实时版本低于 2.48，例如 2.30 / 2.46 / 2.47 | 读取备份并确认 pin 与实时版本 → 准备 2.48 卡；无需重复安装 / 修正 pin |
| 已是 2.48 或更高 | 当前直接升级路径不支持同版重刷或降级；保留状态并按恢复需要另行处理 |
| updater 未知，或非 2.01 且未具备指定 pin | 当前 App 不支持直接安装 / 修正；保留证据，不能跳过校验 |

指定 pin 的参考 / canonical SHA 为 `266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3`。DAT2/DAT3 时间兼容时 raw SHA 可以不同，原始备份与写后完整回读仍使用真实原始字节；详见 [rc4 修复记录](RC4-FIELD-REPORT.zh-CN.md)。原厂 updater 不接受本研究签名 DAT。

Windows 驱动沿用 [详细安装说明](WINDOWS.zh-CN.md)：普通实际相机接口与临时服务身份 `054C:0336` 分别绑定 WinUSB，普通 PID 以实机为准。用 App“驱动诊断”和独立“准备服务模式驱动”任务，在任务结束后再用 Zadig 绑定服务身份并按提示冷启动。不要在设备任务进行中改驱动。仅下载、校验与独立读卡器操作不需要相机 WinUSB。Mac 沿用 [macOS 说明](USAGE.zh-CN.txt) 的 Terminal/sudo 流程。

## 5. 准备包含 DAT 和 BIN 的 SD 卡

1. 先保存卡内数据。使用经相机格式化的 FAT32/exFAT SD 卡，取出后接独立读卡器；App 不负责格式化。
2. 在 App 中选中已验证的 **2.48 DAT** 和实际 SD 卷根目录，执行“校验并复制到升级卡”，等待完整复制及回读成功。当前 rc4 这一步**只复制 DAT**。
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
  BODYDATA.DAT    ← 2.48，1140252120 B
  A7CR6.BIN       ← 配套六槽，83802 B
```

6. 安全推出，装回相机。在机身版本 / 软件更新菜单确认目标 **2.48**，由用户开始更新，保持供电，按机身提示完成并冷启动。具体菜单显示和该加载器首次执行时机仍需现场记录，不假定一次复制就已安装色表。
7. 升级后检查第 6 节。建议继续保留配套 BIN；DAT 可在确认升级完成并保存证据后单独归档，切勿把原厂恢复 DAT 与研究 DAT 混用。

## 6. 今后更换任意合规 BIN

1. 在电脑备份当前 BIN。新 BIN 必须仍是 83,802 B 的 A7CR6 / A7NM v2 / A7IC v2 固定布局，六槽长名 1–31 个可打印 ASCII，短码 2–4 个大写字母或数字；色表、名称、两种原图按槽位一起编排。A7IC 冗余短码必须等于 A7NM 对应槽。程序不能判断图片里画的文字是否真的等于名称、或色表是否符合某品牌风格，这些由制作者审阅。
2. 用 `python3 scripts/inspect_sd_lut.py /实际路径/A7CR6.BIN` 检查结构与解码，**自定义 BIN 不加 `--release`**；记录整文件 SHA。三处格式 CRC 不覆盖 LUT 载荷，结构通过不能代替 SHA 核验。
3. 相机完整关机后取卡，在独立读卡器替换根目录 BIN 并回读 SHA；安全推出再装回。已经安装 2.48 时，更换 BIN 不必重新刷 DAT，也不必再改 updater。避免放置同名不同内容的多份包。
4. 开机后进入创意外观相关菜单，保持供电，核查同步结果与资源。成功记录位于 `/tmp/jiritsu/a7cr.sync2.result`，32 B，magic `A7CSYN02`，offset 12 为有符号状态，**0 才表示本次文件同步成功**；offset 16 是实际变化文件数、offset 20 为 71、offset 28 是前 28 B 的 CRC32。由获授权的研究工具只读保存该文件后，可用 `scripts/inspect_sd_sync_result.py` 解析。rc4 GUI 尚无此专用状态按钮。
5. 在确认同步完成后完整关机、再次开机，以重新加载已经持久保存的资源；逐槽检查普通、选中、紧凑、纵向及标题。相同 BIN 第二次同步应为状态 0、变化 0。不要靠等待固定秒数或只看一个图标判断成功；首次运行时机与缓存行为留待真机确认。
6. 检查 CP `0x8008` 的六个 FNV 及 `0x8020` 的 7290 B 与新 BIN 相符，再做同场景拍摄、切槽、回放和冷启动测试。后续无需为每组图名重新生成 DAT。

写入事务先验证全部 71 个目标，再保存日志与全部备份 / 暂存文件，逐个提交，CP 的 7314 B 内容窗口最后写入，完成后再回读。资源使用有界、可复用尾部，重复更换不会不断追加。未完成事务下次启动会先尝试恢复；已提交事务会继续清理残留。文件系统只读、空间不足、未知资源、冲突旁车或损坏日志均停止并保留诊断；不要手工删除事务旁车来跳过检查。

已有断电模拟覆盖文件系统操作完成后的中断，**不证明真实闪存扇区撕裂、硬件掉电或坏块可恢复**。首次真机验收还要记录升级至 2.48、全部视图、名称 / CP 回读、不同 BIN 切换、拍摄 / 对焦 / 视频 / 回放、无卡行为及完整原厂恢复。当前均待完成。

## 7. 恢复 Sony 原厂 2.01 / 返回旧研究

删除 BIN 或恢复 updater 不足以恢复原厂程序。2.48 固件和配套 BIN 都不是原厂恢复输入。使用已有 [分阶段原厂恢复流程](FIRMWARE-2.30.zh-CN.md#6-从-230-恢复-sony-原厂-201)：

1. 备份当前状态，准备一张不含 `A7CR6.BIN` / 研究 DAT 的独立恢复卡，先保存原 SD 数据。对当前加载器何时重导入仍有疑问时应先定位，不能靠删除文件推断撤销成功。
2. “恢复原厂 updater”并核对整分区回读；正常结束任务，按提示冷启动，再重新核验。
3. “使用内置原厂 2.01”，核对 Sony DAT 摘要 `6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`；在原厂 updater 已核实后，“准备原厂 2.01 恢复”将版本标记准备为 2.00。这只准备升级条件，不是已恢复。
4. 独立读卡器复制并回读 Sony 原始 DAT，然后由机身菜单执行 2.01 更新、冷启动，检查版本与 updater。
5. 运行“核验原厂程序文件”，比较 `/system`、`/cp`、`/usr` 的 1050 个官方普通文件；另外检查色表 / 菜单、设置和整机功能。该清单不覆盖所有分区、校准及所有新增运行时文件，本次没有验证从 2.48 完整恢复。

若需要返回 2.30，不能直接将低版本 DAT 当作升级；应先完成并验收原厂恢复，再按 2.30 的已定义研究路径处理。不要为了绕过版本检查单独手改 dat4、改日志或放宽镜像白名单。

## 8. 离线复现与研究资料

[2.48 运行时研究与验证](../research/sd-lut/2.48/README.md) 公开 C 源码、固定 Zig 0.13.0 工具链、AArch64 执行模拟、独立资源读取器、失败注入测试、逐像素核对及原件精确重建差分。[原 2.47 研究](../research/sd-lut/2.47/README.md) 保留来源与不一致证据。

Mac / Windows 的 Python 3.12 环境可运行：

```sh
python -m pip install -r requirements-sd-lut.txt
python -m pytest tests/test_sd_runtime.py tests/test_sd_lut.py tests/test_firmware.py -q
python -m tools.sd_lut.runtime.build --output outputs/runtime-build
python scripts/reconstruct_firmware_248.py --base /已核验的2.30/BODYDATA.DAT --output /新目录/BODYDATA.DAT
```

Windows 可用 `py -3.12`，路径换成实际本机路径。BIN 检查本身只需标准库；运行时测试需要固定依赖。重建结果必须等于本页 SHA，保留本次发布的签名，无需私钥；它只复现固定发布物，不能生成任意新的签名固件。完整研究 ZIP 包含相关工具和证据，SD companion ZIP 只含 BIN / 说明 / 校验清单。

所有本次运行均未连接相机、未写 USB/SD。原生 Mac / Windows 回归证明相应主机环境执行通过；AArch64 模拟证明被模拟接口上的程序行为；DAT 验签与分区核对证明文件内容。这些与真机启动、菜单刷新、实拍和恢复验收分别记录。

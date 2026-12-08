# A7CR 自定义固件 2.30 使用说明

发布日期：2026-12-08。用户称本版为“2.3”；DAT 固件头的两位版本为 **2.30**，本文、下载页和验收记录统一使用 **2.30**。

本版是用户提供的 **GR3X Positive/Negative cube 研究签名固件**，适用于 **Sony ILCE-7CR、region 0**。它单独发布为 `firmware-v2.30`，与当前 Mac / Windows 应用 **v1.1.0-rc4** 分别编号。使用当前完整 App 通过“选择 DAT 文件”导入；软件修复不重新修改或签名本 DAT。原始离线校验使用当时的引擎 1.1.0-rc1。后续用户提供的 [Windows 真机报告](reports/windows-rc1-field-report.zh-CN.md) 自述 rc1 本地补丁已完成升级至 2.30；报告未执行完整原厂恢复，该结果也不冒充 rc4 二进制真机验收。

**[下载固件与随包说明](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30)** · **[直接下载 BODYDATA.DAT](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.30/BODYDATA.DAT)**

## 1. 文件身份与验证状态

| 项目 | 本次发布值 |
|---|---|
| 文件名 | `BODYDATA.DAT` |
| 实际固件版本 | **2.30** |
| 机型 / 区域 | ILCE-7CR / region 0 |
| 机型 ID | `0x20030013` |
| 签名类型 | 本项目研究公钥签名，`kind=research` |
| 大小 | **1,140,252,120 字节**（约 1.14 GB） |
| SHA-256 | `248f4032381a81dd64796dabc6a1cf3f44d339856f5dd0bd603b7c7ab2e311d7` |
| 发布性质 | Pre-release；已有用户补丁升级成功报告，当前包真机/功能/完整恢复仍待独立验收 |

本次发布保留用户原始 DAT 字节，未重新修改或签名。2026-12-08 使用仓库引擎 `1.1.0-rc1` 在 macOS 对该文件执行了完整离线检查：容器 CRC32、RSA PKCS#1 v1.5 / SHA-256、**1,113,527 个加密块**的校验和、FDAT 头 CRC32、区域边界与最终文件 SHA-256 均通过。完整结果见 [validation.json](firmware/2.30/validation.json)，Release 另附 `FIRMWARE-VALIDATION.json`。

上述结果证明本文件符合本项目校验规则；本次未连接相机、未写入 USB/SD，也未验证滤镜画面或完整原厂恢复。两个平台安装后均应在本机再次执行 App 的“软件自检”和“校验所选固件”。

## 2. 本版研究内容

以下内容依据用户随 DAT 提供的研究说明整理，属于版本来源记录，尚未在本次发布过程中通过相机实拍确认：

- 槽 3 为 **Ricoh Negative**，来源为 `Ricoh_GR3X_NEG_33_sRGB.cube`；槽 4 为 **Ricoh Positive**，来源为 `Ricoh_GR3X_POSI_33_sRGB.cube`。
- 两个 cube 为 33×33×33、DOMAIN 0..1；研究记录的拟合链为 Sony ST sRGB → cube 三线性采样 → native 1215 B 表。槽 3/4 替换上一版对应表，槽 1/2/5/6 保留。
- 研究说明列出的六个外观名称为 Leica M9、Leica M240、Ricoh Negative、Ricoh Positive、Classic Negative、Classic Chrome；菜单图标代号为 M9 / M240 / RN / RP / CN / CC。
- 菜单图标与 tab 文本由不同路径生成。如果 A7CR 的 tab 仍显示 `1ST…6ST`，不能据此断言固件未安装，也不能把图标替换当作 tab 文本已替换的证据。
- 随包说明还记录保留六槽设置、FL2/FL3 绑定及此前卡槽修复。DAT 验签本身不验证这些行为，应在真机验收中逐项确认。

本次附件不包含 cube 源文件、签名私钥或这些功能的完整重建工程；下载和验签本 DAT 不等于可从源码重建全部自定义效果。

## 3. 下载与离线校验（Mac / Windows）

从本版 Release 下载 `BODYDATA.DAT`、`SHA256SUMS.txt`、`FIRMWARE-USAGE.zh-CN.txt` 和 `FIRMWARE-VALIDATION.json`，放入独立目录。不要把本版同名 DAT 与 Sony 原厂恢复 DAT 混放。

macOS：在终端切换到该目录后运行：

```sh
shasum -a 256 BODYDATA.DAT
shasum -a 256 -c SHA256SUMS.txt
```

Windows：在该目录打开 PowerShell，运行：

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\BODYDATA.DAT
(Get-Item -LiteralPath .\BODYDATA.DAT).Length
```

核对结果与第 1 节一致；PowerShell 输出的大写哈希与小写哈希含义相同。大小应为 `1140252120`。下载成 `BODYDATA (1).DAT` 等名称时先识别并校验正确文件；升级卡根目录最终文件名必须是 **`BODYDATA.DAT`**。

1. 安装 [Mac / Windows v1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4) 的完整包，先运行“软件自检”。Mac 版要求 Apple Silicon、macOS 14+；Windows 为原生 x64。
2. 在“固件与升级卡”选择本版 DAT，执行“校验所选固件”。
3. 确认报告为 ILCE-7CR、region 0、research、2.30，签名和全部块校验通过，SHA-256 与上表一致。
4. 不连接相机也能完成以上步骤。安装包内 `BODYDATA-2.01.DAT` 是原厂恢复输入，不应被本文件替换；App 构建也继续使用 Sony 原始 2.01。

## 4. 连接相机后的适用路径

真机步骤在用户连接相机并开始验收后执行。电量至少 75%，USB 直连、每次仅一台 ILCE-7CR，使用大容量存储 MSC；先确认实时版本、目标身份、updater 完整回读及本机备份，并将备份另存到其他介质。

Windows 设备任务需为**实际普通相机接口**与临时服务身份 **`054C:0336`** 分别准备 WinUSB。普通身份的 PID 以实机为准，不能照搬 A7C2。按 [Windows 详细驱动说明](WINDOWS.zh-CN.md)操作：普通身份驱动 → 识别相机 → 独立“准备服务模式驱动”任务 → 任务结束后绑定服务身份 → 按提示冷启动 → 新任务。不要在设备任务运行时替换驱动；仅离线校验 DAT 不需要安装相机驱动。

| 当前机身状态 | 使用本版的路径 |
|---|---|
| 实时标记 2.01，updater 为本项目已审阅原厂 / pin | 备份 → 选择并校验 2.30 DAT → “安装研究 updater” → 任务结束后冷启动 → 重新读取并核验 → 制卡 |
| 实时标记 2.01，updater 为已审阅旧 stub | 备份 → “修正研究 updater”到指定 pin → 任务结束后冷启动 → 重新读取并核验 → 确认 2.30 DAT 后制卡 |
| 已是本项目指定研究 pin，实时版本低于 2.30（例如 2.20） | 读取备份并核对 pin 身份、原始/规范化哈希及实时版本后使用 2.30 升级卡；无需重新安装 pin |
| 实时版本已经为 2.30 或更高 | 本流程不支持同版本重刷或直接降级；保留状态，按实际恢复需求评估 |
| updater 未知，或非 2.01 且尚未具备指定研究 pin | 停止安装/修正步骤并保留备份；当前 App 不支持在这种状态下直接安装 pin |

指定研究 pin 参考镜像（以及时间字段兼容时的 canonical SHA-256）：

```text
266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3
```

时间字段兼容时，原始 raw SHA 可以不同：报告源镜像按当前保留时间策略得到的 pin raw SHA 为 `24506fed20d6c5ae5158076a0faf78266796af535046212f6ab37369f87209b0`，canonical SHA 为上值。不能要求原始备份必须等于参考 SHA，也不能用 canonical SHA 代替实际写入目标的精确回读比较。详细偏移、145/146 窗口差异及原始证据归属见 [真机报告逐项核对](RC4-FIELD-REPORT.zh-CN.md)。

当前 App 的**安装/修正研究 updater 限定实时版本标记 2.01**。因此已经运行 2.20 且 pin 正确的机身应采用“读取核验 → 制卡”路径；再次点击安装/修正会被版本检查拒绝。不要为通过检查而手改日志、放宽哈希白名单或修改版本标记。原厂 updater 不能直接使用本研究签名 DAT。

## 5. 准备升级卡并在机身更新

1. 使用已由相机格式化的 FAT32/exFAT SD 卡，将卡从相机取出并接入**独立读卡器**。先保存卡中已有数据，App 不自动格式化。
2. 确认所选仍是第 1 节哈希的 **2.30** DAT，并在 App 中选择真实 SD 卷根目录；不要选择系统盘、普通 USB 硬盘或相机 USB 存储连接。
3. 点击“校验并复制到升级卡”，等待完整复制和回读校验成功。卡根目录目标为 `BODYDATA.DAT`；若已有不同内容的同名文件，App 会拒绝覆盖，应先确认并由用户保存旧文件后再准备。
4. Windows 读卡器需被识别为可移动介质（或受支持的 SD/MMC 总线）。被报告为固定磁盘而遭拒绝时更换合适的读卡器，不修改程序判断来绕过。
5. 安全推出卡，装回相机。进入机身的版本/软件更新菜单，核对更新文件与目标版本 **2.30**，由用户确认开始，并按机身提示完成；更新期间保持供电。
6. 更新结束后按提示关机再开机，记录实际版本 **2.30**。分别检查拍摄、自动对焦、视频、回放，再检查 Ricoh Negative / Positive、其他四槽、图标和设置保持情况。

如果菜单不识别文件或提示版本不适用，先核对机型、文件名、SD 根目录、文件哈希、实时版本及 pin 状态。不要把复制成功或验签通过当成相机已经升级，也不要自动重试状态不明的设备任务。

## 6. 从 2.30 恢复 Sony 原厂 2.01

本版 `BODYDATA.DAT` 是自定义升级文件，**不能作为原厂恢复输入**。也不能在机身仍为 2.30 时直接放入旧 2.01 文件就视为可降级。按 App 已有分阶段恢复流程执行：

1. 识别并备份当前机身，执行“恢复原厂 updater”，核对整分区回读；未知 updater 会停止，不能强行通过。
2. 正常结束设备任务，按提示冷启动，再重新识别和核验原厂 updater。
3. 点击“使用内置原厂 2.01”，校验其 SHA-256 为下列官方值，再执行“准备原厂 2.01 恢复”。该步骤只在原厂 updater 已核实后将版本标记准备为 **2.00**；此时机身程序尚未恢复。
4. 用独立读卡器准备 **Sony 原始 2.01** 升级卡，完成复制和回读，安全推出。
5. 在相机菜单执行官方 2.01 更新，完成冷启动，再读取版本和 updater 状态并“核验原厂程序文件”。
6. 参考核验覆盖 `/system`、`/cp`、`/usr` 中的 **1,050 个普通文件**。另行完成拍摄、对焦、视频、回放等功能验收后记录结果。

Sony 原始 2.01 DAT SHA-256：

```text
6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128
```

版本标记准备、updater 回读、官方卡升级、程序文件核验和完整整机验收是不同阶段。1,050 个文件清单不覆盖所有分区、rootfs、WBI、设置或校准数据；本次未执行从本 2.30 文件到原厂 2.01 的真机恢复。

## 7. 记录与相关说明

- macOS 任务目录：`~/Library/Application Support/A7CR Firmware Studio/jobs`。
- Windows 任务目录：`%LOCALAPPDATA%\A7CR Firmware Studio\jobs`。
- 失败或结果不明时保留任务、备份与错误记录，不自动重放。分享日志时去除机身专属信息，不上传私钥或机身备份。
- [macOS 使用说明](USAGE.zh-CN.txt) · [Windows 使用及驱动说明](WINDOWS.zh-CN.md) · [Mac / Windows 通用 AI agent 提示词](AI-AGENT-PROMPT.zh-CN.md)。

Release 附件：原始 `BODYDATA.DAT`、本说明的独立文本版 `FIRMWARE-USAGE.zh-CN.txt`、离线校验结果 `FIRMWARE-VALIDATION.json`、逐文件 `SHA256SUMS.txt`。GitHub 自动生成的 Source code 归档不包含这个约 1.14 GB 的 DAT；请下载 Assets 中的 `BODYDATA.DAT`。


新增 2.48 外置 SD 六槽同步修复：完整说明见 docs/FIRMWARE-2.48-SD.zh-CN.md（仓库路径），下载 https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.48 。原 2.47 存在图像差异；2.48 同步 408 个名称、24 个图标窗口及六张色表。rc4 制卡只复制 DAT，BIN 另复制并回读；更换 BIN 按新说明关机换卡及冷启动核对。真机升级、缓存、实拍与完整恢复待验收。

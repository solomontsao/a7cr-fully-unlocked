# A7CR 2.50：Mac / Windows 使用、换 BIN 与恢复说明

2.50 修复 2.49 完整换 BIN 时复制备份和暂存同时占用空间的限制：70 个 `/usr` 资源以同文件系统硬链接保存旧 inode，CP 窗口仍独立复制，全部新内容仍先暂存和回读。空间预检覆盖数据、间接块、目录项、新 inode 和保留空间。继续支持 v6 / v7、事务恢复、挂载状态恢复和四种已定位视图。**这是研究预发布；相机安装、菜单缓存、实拍和完整恢复仍待真机验收。**

[2.50 固件与配套工具下载](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50) · [源码与离线证据](../research/sd-lut/2.50/README.md) · [三平台最终验收记录](FIRMWARE-2.50-VALIDATION.zh-CN.md) · [Mac / Windows App 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)。App 版本与固件版本独立；本次不重打包已有 rc4 DMG / EXE，也不改变原厂 2.01 恢复资产。

## 1. 下载内容和固定身份

适用于 **Sony ILCE-7CR、region 0**。

| 文件 | 作用 | 字节数 | SHA-256 |
|---|---|---:|---|
| BODYDATA.DAT | 2.50 研究固件 | 1140252120 | `0a797c10374813e54d4cf08cc91bc24565d40b291a7c0e448a5cb0ef2b22b676` |
| A7CR6.BIN | v7 六表、名称、短码及 24 张四视图图像 | 136026 | `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3` |

`A7CR-2.50-SD-companion.zip` 只包含 BIN、说明和校验清单，**不含 DAT**；DAT 要单独下载。`A7CR-2.50-research.zip` 是研究源码和离线工具，不是卡更新包。`VALIDATION.zip`、`PUBLICATION.json` 和 `SHA256SUMS.txt` 记录实际源提交、Mac/Windows 原生结果、Linux 精确重建及真实固件资源的 ARM64 模拟。GitHub 自动 Source code ZIP 不包含大体积 DAT。

先在新的 `A7CR-2.50` 电脑目录保存附件，避免与 Sony 恢复 DAT 混放。检查下载附件的大小、Release digest 和本页固定摘要。macOS：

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

然后在 rc4 App 的“固件与升级卡”选择 DAT，执行“校验所选固件”，确认 **research / ILCE-7CR / region 0 / 2.50**，签名与全部加密块通过，最终 SHA 相同。ZIP 解压后的 BIN 也必须重新核对。

## 2. 六槽、四种视图与兼容性

| 槽 | 默认名称 | 短码 |
|---:|---|---|
| 1 | Hasselblad X1D II | X1D |
| 2 | Kodak 5207 Standard Pro-S | 5207 |
| 3 | LL Teal | TEL |
| 4 | Leica M9 Standard | M9 |
| 5 | CLASSIC Neg. (GFX100S II) | NC |
| 6 | Ricoh Negative | RN |

仍为六槽，名称不代表品牌色彩等效证明。随包六张 1215B 色表、长名和 12 张普通/选中大图与 2.48 默认 BIN 相同；新增的是各槽独立的紧凑/纵向图像，并非新色彩算法、增加槽位或 LUT 精度。

| 输入 | 字节数 / 图像格式 | 普通、选中 | 紧凑、纵向 |
|---|---|---|---|
| v6 BIN | 83802 / A7IC v2，12 图 | 原样复制 70×35 图像载荷 | 从对应原图作确定的 70×35→58×30 最近邻派生 |
| v7 BIN | 136026 / A7IC v3，24 图 | 原样复制各自载荷 | 原样复制作者提供的 58×30 图像载荷 |

v6/v7 是 BIN 头字段 @8，不是槽数或固件版本；槽数 @12 都为 6。名称、短码、图像与色表按同一槽排列。检查器验证格式、系数范围、尺寸、目录、CRC 和解码，**不能识别图片上的文字或鉴定滤镜风格**；制作者仍要确认语义一致。现有 section CRC 不覆盖 LUT 本体，应另外保留并核验整文件 SHA。

“全部视图”在这里指当前版本中已定位的普通、选中、紧凑和纵向，共 24 个图像窗口，以及 68 个横/纵向语言文件的 408 个名称。标题、菜单缓存及其他显示状态要在真机逐项观察。

2.50 默认 DAT 与随包 v7 BIN 保持预同步。相对 2.49，只改变 n15 的 AP 及 n15 分区校验；68 个语言文件、两个图像文件、CP 和整份 BIN 都逐字节不变。2.30、2.47、2.48、2.49 与 rc4 发布物保留，2.49 已列为有已知空间限制的历史版本。旧 2.48 loader 不能读取 v7 BIN；不要只给旧固件换上本版 BIN。

## 3. Mac / Windows 与 updater 路径

先完成不连接相机的下载和 App 自检。Mac 适用 Apple Silicon / macOS 14+；Windows 为原生 x64。普通 App 使用无需安装 Python。

开始真机验收时，再读实时版本、ILCE-7CR 产品名、稳定序列号和 updater 整分区，保留新任务的两份原始备份并另存一份。每次只接一台相机，直连 USB，选择“大容量存储/MSC”，电量至少 75%。历史记录不能代替当前读取。

| 实时状态 | 2.50 路径 |
|---|---|
| 2.01，已审阅原厂 updater | 读取备份 → 完整校验 2.50 DAT → App“安装研究 updater” → 正常结束、冷启动 → 重新读取核验 → 制卡 |
| 2.01，已审阅旧 stub | 读取备份 → App“修正研究 updater” → 正常结束、冷启动 → 重新核验 → 制卡 |
| 已有本项目指定 pin，实时版本低于 2.50，例如 2.30 / 2.47 / 2.48 / 2.49 | 新读取备份、确认 pin 与实时版本 → 准备 2.50 卡；不重复仅限 2.01 的安装/修正 |
| 已是 2.50 或更高 | 当前直接升级流程不支持同版重刷/降级；先保留状态和证据 |
| updater 未知，或非 2.01 且没有指定 pin | 当前 App 不支持直接安装/修正；不能跳过身份、版本或镜像检查 |

指定 pin 的参考 / canonical SHA 为 `266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3`。DAT2/DAT3 四个时间字兼容时 raw SHA 可以不同，原始备份、写前绑定和写后整分区回读仍使用真实原始字节；见 [rc4 修复记录](RC4-FIELD-REPORT.zh-CN.md)。不要为升级 2.50 手改 dat4、日志或白名单。

Windows 驱动完整步骤见 [WINDOWS.zh-CN.md](WINDOWS.zh-CN.md)：

1. 普通用户启动 App，执行“驱动诊断”，以真实产品名、MSC 接口、序列号识别当前相机；普通 PID 以实机为准。
2. 普通相机接口和临时服务身份 **054C:0336** 分别需要 WinUSB。根据诊断，用 Zadig 只选择核实后的实际相机目标，不选择读卡器或其他 USB 设备。
3. 需要服务驱动时，单独运行“准备服务模式驱动”。等任务结束，再按详细文档为该临时身份绑定 WinUSB，随后按提示冷启动。设备任务执行中不更换驱动。
4. GUI 保持普通用户，维护任务使用可见 UAC。旧 jobs 权限问题走“说明与记录 → 修复旧任务目录权限”，保留备份，不删除目录或重放旧任务。

Mac 沿用 [macOS 使用说明](USAGE.zh-CN.txt) 的可见 Terminal/sudo 操作，不安装 Windows 驱动。只下载、校验及用独立读卡器准备文件不需要相机 WinUSB。

## 4. 制卡与首次升级

1. 保存卡内数据，用相机格式化的 FAT32/exFAT SD 卡接独立读卡器。App 不格式化；核对实际卷、容量和目录，不能选系统盘或相机 USB 卷。
2. App 选择已核验的 **2.50 DAT** 和 SD 根目录，执行“校验并复制到升级卡”，等待复制与完整回读成功。**rc4 只复制 DAT。**
3. 用 Finder / 文件资源管理器，另外把已核验的 **A7CR6.BIN** 放进同一 SD 根目录。卡上已有不同 DAT/BIN 时先备份，不无提示覆盖研究数据；App 会拒绝覆盖不同 DAT。
4. 重新读取卡上的两个文件计算 SHA，而不是只看电脑来源副本。Mac 可用 `shasum -a 256 '/Volumes/实际卡名/BODYDATA.DAT' '/Volumes/实际卡名/A7CR6.BIN'`；Windows 对实际盘符使用 `Get-FileHash -LiteralPath 'E:\BODYDATA.DAT'` 和 `'E:\A7CR6.BIN'`。
5. 根目录应为两个实际文件，检查没有隐藏的重复扩展名或子目录：

```text
SD 根目录/
  BODYDATA.DAT    2.50，1140252120 B
  A7CR6.BIN       v7，136026 B
```

6. 安全推出，装回关机相机，在版本/软件更新菜单确认目标 2.50 后由用户开始升级。保持供电，按机身提示完成和冷启动。仅复制成功不代表固件已安装或色表已启用。
7. 进入创意外观相关菜单，按下一节检查同步日志与所有视图。初次具体触发时机和缓存行为保留真机记录，不靠固定等待秒数推断通过。

## 5. 今后更换 BIN、日志和异常处理

完成 2.50 安装后，换合规 v6/v7 BIN 不必再刷 DAT 或 updater。流程如下：

1. 备份当前 BIN，记录 SHA。新文件必须符合上表两种固定布局之一；不要把 `.cube` 改扩展名，不接受额外尾随字节。
2. 在电脑用配套检查器核验。源码/研究 ZIP 根目录，Mac Python 3.12 示例：

```sh
python scripts/inspect_sd_lut.py /实际路径/A7CR6.BIN
```

Windows 使用 `py -3.12 scripts/inspect_sd_lut.py 'E:\实际路径\A7CR6.BIN'`。随包文件可加 `--release` 强制匹配该格式的固定发布 SHA；自定义合法文件不要加此选项。
3. 相机完全关机后取卡，用独立读卡器换 SD 根目录的 BIN，再回读 SHA、安全推出、装回、开机。不支持运行中热换卡立即刷新。
4. 通过已授权的只读研究流程保存 `/tmp/jiritsu/a7cr.sync2.result` 的本次 32B 副本，再在电脑解析：

```sh
python scripts/inspect_sd_sync_result.py /本机保存/a7cr.sync2.result
```

rc4 GUI 尚无这个专用结果按钮。**status=0** 表示本次文件同步完成；`changed=0` 表示输入与已有内容一致。诊断文件不存在、状态为负或来源不是本次启动时，不能宣告成功；也不能把状态 0 当作实际 UI/拍摄已经刷新。原生两平台工具只解析本机副本，不自动连接相机。
5. 确认同步完成后，再完整关机冷启动，逐槽观察名称、普通/选中/紧凑/纵向及标题；同 BIN 再启动应为状态 0、变化 0。核对 CP 的六个 FNV 和 7290B 色表，再做同场景拍摄、切槽、回放等验证。

worker 会先处理未完成事务，再读新 BIN。正常改动前验证全部 71 个目标，检查挂载条件和本轮块/inode需求，再以硬链接保留 `/usr` 原资源并创建独立新暂存文件、回读、提交；CP 的 7322B 备份/暂存保持独立复制，最后更新 CP 窗口。初始日志原子安装，已提交状态通过原子切换记录；备份按事务生命周期清理，不长期保留 disk2 的 70 份 `.original`。资源采用有界尾部，重复切换不会无限追加。只在需要时打开 `/usr` 写入窗口，结束后恢复入口时的挂载状态，包含无卡恢复路径。

### 5.1 2.49 的已知空间限制与 2.50 的边界

2.49 对完整 71 目标变化采用“旧内容复制备份 + 新内容暂存”，在已核验默认资源大小下需要 **58072 个 1KiB 块（59465728B）**。默认 n15 空闲 59690 块，仅剩 1618 块余量；已有额外文件、先前状态或仍被其他线程持有的旧 inode 都可能降低实际可用空间，触发 `-190`。这不是“任何第二次冷启动都会失败”：相同 BIN 的 `changed=0` 不进入该事务，实际设备原因仍需当次日志和文件系统数据确认。

2.50 保留全部新内容暂存、回读和恢复能力，将同一完整 71 目标案例的预检门槛降为 **29579 个 1KiB 块（30288896B）**，同时区分最多 144 个临时目录名和 74 个新增 inode；70 个硬链接备份与原文件共用 inode，不重复占数据块。门槛按本轮真正变化的目标计算，以上数字不是任何输入或任何机身状态的固定常量。日志、目录/间接块及 1MiB 保留量继续计入。

硬链接不是另一份独立内容副本。loader 只允许核验后的常规资源、验证源/备份 inode 绑定和内容，随后通过独立 stage 的 rename 替换目标；CP 位于另一文件系统，不能采用这种备份。旧 inode 若仍被读取方通过 FD 或 mmap 持有，移除最后一个名字也不会立即释放空间，预检不能提前扣除这部分占用。新测试区分模型、Linux 临时 Ext2 文件系统与真实相机；没有把 Linux 通过写成相机冷启动、缓存或掉电通过。

低空间仍应停止并保留状态，不删备份来绕过门槛。不要手工删除文件、扩大分区、关闭校验或重刷同版尝试“解锁”。从已是 2.49 且有指定 pin 的机身升级 2.50，仍按本页读取备份、核验版本与 updater、制卡的正常升级路径执行。

日志、旁车、未知资源、挂载/空间错误应保留供定位；不要手工删除 `.a7cr-sync2*` 或 `.original/.stage` 来越过检查。旧 disk2 的旁车不是 2.50 日志，不应凭文件名猜测清理。旧版本已损坏的主日志仍需要人工分析，本版原子安装不等于自动修复任意旧损坏状态。

事务预检会拒绝预先存在的未知旁车。实现假设每次启动的单个 worker 独占固定旁车目录；外部进程在预检之后并发创建或改写旁车的所有权隔离尚未实现，不能声称所有并发污染都会被安全拒绝。这是继承的并发边界，不是本次空间根因；研究时不要让其他工具同时写该目录。

无卡/无效 BIN 不会自动恢复原厂；已有事务恢复与是否有卡是两回事。同步会持久写机内资源，删除 BIN 也不会撤销效果。离线中断测试模拟 syscall 完成后的状态，不证明真实闪存扇区撕裂、掉电、坏块、缓存时序或温度/电量条件下的行为。

## 6. 完整恢复 Sony 原厂 2.01

2.50 和 BIN 均不是原厂恢复输入。沿用 [原厂恢复流程](FIRMWARE-2.30.zh-CN.md#6-从-230-恢复-sony-原厂-201)，保留每阶段证据：

1. 保存当前机身状态、原始备份和 SD 数据，准备不含研究 BIN / 研究 DAT 的独立恢复卡。
2. App“恢复原厂 updater”，核对整分区回读；正常结束、按提示冷启动，再重新读取核验。
3. 选择“使用内置原厂 2.01”，Sony DAT SHA 为 `6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`。在原厂 updater 已核实后执行“准备原厂 2.01 恢复”，把版本条件准备为 2.00；这一步本身不是恢复完成。
4. 独立读卡器复制并回读 Sony 原始 DAT，由机身菜单完成 2.01 更新、冷启动，检查版本及 updater。
5. “核验原厂程序文件”比较 `/system`、`/cp`、`/usr` 的 1050 个官方普通文件，再检查菜单、色表、拍摄/对焦/视频/回放、设置和其他功能。清单不覆盖所有分区、校准或新增运行时文件，不能单凭文件匹配宣告完整恢复。

本次没有验证从 2.50 完整恢复；不会把 updater 恢复、dat4 准备、制卡或离线匹配单独写成真机恢复通过。返回较低研究版本也不能直接降级，应先完成并验收定义好的恢复路径。

## 7. 配套工具与离线复现

使用固定 `firmware-v2.50` tag 的完整 Git checkout（含 `.git`），Python 3.12 安装固定依赖：

```sh
python -m pip install -r requirements-sd-lut.txt
python scripts/inspect_sd_lut.py research/sd-lut/2.50/sd/A7CR6.BIN --release
python scripts/verify_sd_lut_native.py --firmware-version 2.50 --output outputs/native-250
python -m tools.sd_lut.runtime.build --output outputs/runtime-250
python scripts/reconstruct_firmware_250.py --base /已核验2.30/BODYDATA.DAT --output /新目录/BODYDATA.DAT
```

研究 ZIP 可独立执行 BIN 检查/导出/打包/绘图、worker 编译和 DAT 重建；`verify_sd_lut_native.py` 与完整 publication preflight 为绑定实际 source_commit，要求 Git checkout。

Windows 可把 `python` 换为 `py -3.12`，路径换为实际目录。Mac 原生检查必须为 arm64，Windows 必须为 AMD64；兼容层不能冒充原生。输出目录必须新建。检查 BIN 本身只需标准库，完整测试/重建需要固定依赖。

配套工具也支持导出和制作新 BIN（所有输出必须是新文件/目录）：

```sh
python scripts/inspect_sd_lut.py export research/sd-lut/2.50/sd/A7CR6.BIN outputs/bin-250 --png
python scripts/inspect_sd_lut.py render research/sd-lut/2.50/sd/A7CR6.BIN outputs/contact-250.png
python scripts/inspect_sd_lut.py build outputs/bin-250/manifest.json outputs/Custom-A7CR6.BIN --format-version 7
python scripts/inspect_sd_lut.py validate outputs/Custom-A7CR6.BIN
```

导出 manifest 中每槽含 name、code、table 和 icons.normal/selected/compact/portrait。RAW 可保持像素和字节精确往返；PNG 必须维持原尺寸，默认拒绝不能精确表示的通道值，只有明确使用 `--quantize` 才允许量化。v7 必须提供四张图，不自动用另一视图顶替，不自动绘字或 OCR。若更改图像/名称/表，先由制作者检查槽位语义，再保存新 SHA；工具不直接复制到 SD 或操作相机。PNG/绘图需要固定依赖中的 Pillow，纯检查和 RAW 打包使用标准库。

新 DAT 必须精确等于本页 SHA。重建器以固定公开 2.30 为输入，保留本次签名后的精确字节，不需要也不包含私钥；它不是任意固件签名工具。完整内容和真实资源执行复核可运行：

```sh
sudo "$(command -v python)" scripts/verify_sd_ext2_transactions.py --output /新证据目录/ext2.json
python scripts/verify_sd_publication_250.py --base-230 /已核验2.30/BODYDATA.DAT --ext2-result /新证据目录/ext2.json --output outputs/preflight-250
```

完整 preflight 的 Ext2 子步骤仅限可执行 sudo 的隔离 Linux 测试环境，创建并挂载全新临时镜像，完成后卸载和清理；缺少工具或权限会失败，不能以跳过冒充通过。Mac/Windows 可执行原生测试、BIN 工具、精确重建和独立内容审计；Linux 文件系统证据须来自同一干净提交。上面命令中的 Python 必须属于已安装依赖的环境，输出证据目录必须预先存在且结果文件不存在。此步骤不访问相机。先重建已归档 2.49 作为固定字节基底，再重建并验证 2.50；**不会用新 runtime 源码重新编译旧 2.49 然后冒称旧验收**。若复现历史 2.47/2.48/2.49 的原编译，必须使用各自不可变 tag 的源码和对应工具链。

公开的 `PUBLICATION.json` / `VALIDATION.zip` 才是本次实际 CI 平台、测试数（JUnit testsuite 聚合含 subtests，另列 pytest 摘要）、worker SHA 与源码提交证据。离线 Mac/Windows、ARM64 模拟、完整 DAT 验签和真机验收四种证据分开记录，不照抄历史 PASS。

# A7CR Fully Unlocked · Firmware Studio

> [!CAUTION]
> **A7CR 固件 2.70 停止安装**  
> 已收到多起严重真机反馈，停止推荐安装；已安装用户先停手、保留证据，等待更新。
>
> 已有机身在安装后出现冷启动后不认卡、菜单与关机无响应、电脑无法识别或屏幕切换异常。根因仍在调查，真机验收未通过。**不要新装、重刷或为对照安装 2.70。**
>
> 已安装请停止使用，保持机身与 SD 卡原状。不要为取证再开机，不要换卡或插拔卡、换删 BIN、运行 `six-reset`、清理日志、格式化、反复开关机、拔电池、断电或重连 USB，也不要尝试服务模式。仅保留已有记录。
>
> **目前没有已验证的 2.70 回滚或救砖路径。** 不要尝试 2.53 DAT/BIN、旧 v8、原厂 2.01 或通过 USB 服务身份恢复。下方及历史文档中的安装、换表、复位与试机步骤对 2.70 全部暂停。原文件仅作历史存档。

## 2.80 离线滤镜库与故障调查

**仅提供电脑端源码和离线测试。2.80 尚未发布固件，2.70 继续停推。** 请只使用电脑上的已有副本。六槽库支持跨工程选槽、四视图核对和配方差异比较，编辑器修正小数强度输入与舍入。机身冻结根因及恢复路径仍待验证。

[下载 2.80 离线工具源码 ZIP](https://github.com/solomontsao/a7cr-fully-unlocked/raw/main/docs/examples/sd280/A7CR-2.80-Offline.zip) · [SHA-256](docs/examples/sd280/SHA256SUMS.txt) · [macOS / Windows 使用说明](docs/A7CR-2.80-OFFLINE.zh-CN.md) · [A7R V 对照与故障报告](research/sd-lut/2.80/README.md)

Sony **ILCE-7CR** updater 与自定义固件升级研究，以及 macOS / Windows 桌面维修测试应用。

## Display Studio：全局后屏调色研究

**[Display Studio 1.0.0-rc1 · Mac / Windows](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/display-studio-v1.0.0-rc1)** · [使用说明](docs/DISPLAY-STUDIO.zh-CN.md) · [上游对照与色彩含义](docs/DISPLAY-STUDIO-RESEARCH.zh-CN.md) · [A7CR 原生显示消费者与未完成范围](docs/DISPLAY-STUDIO-RUNTIME.zh-CN.md) · [源码构建](docs/DISPLAY-STUDIO-BUILD.zh-CN.md)

新增独立桌面研究工具，提供相对显示参数预览、可重开的工程、标准 sRGB 色卡、仪器/合成测量导入、ΔE 评估与报告，并从固定 A7CR CP/AP 生成普通后屏显示消费者的 CP 研究候选及精确还原记录。Mac 为 macOS 15+ Apple Silicon，Windows 提供 x64 安装与便携版；离线使用无需相机驱动。配套输入 ZIP 从既有 2.70 DAT 完整校验后只读提取。

**这是研究预发布，机身安装、全模式效果及恢复验收待连接相机完成。** 原始 A7CR 指令证据区分逻辑后屏与 EVF，消费者保留原生动态通道映射及原始显示基线。App 输出的是 CP 研究文件，不是可直接升级的 DAT；参数固定在每次候选中，没有机内实时菜单、签名或相机刷写功能。软件回放、实际打包 App 和[原始证据](research/display-calibration/README.md)分别记录范围；电脑 sRGB 预览不等于实测 A7CR 面板模型。

[双平台软件验收与三份审阅](docs/validation/display-studio/1.0.0-rc1/README.md)记录实际安装包、完整文件恢复和跨平台数值结果，以及 Windows 构建侧模拟器的 98 条未完成 C 层归因的诊断。实际 App 不包含该模拟器。机身写入未接入，2.01 与其他未核对版本不因版本号较大而自动兼容；所缺的接口依据见[官方接口核查](docs/validation/display-studio/1.0.0-rc1/OFFICIAL-WRITE-INTERFACE.zh-CN.md)。

## 机内屏幕校色：后屏实时色温 / 色彩模式（V3）

**研究预发布 · 仅 Studio 2.11 build pair · 真机 CP+AP write/verify PASS · 菜单拍照测试按机主指示跳过 · 验收完成（2026-12-24）** · [使用与上机说明](docs/SCREEN-COLOR.zh-CN.md) · [验证记录](docs/SCREEN-COLOR-VALIDATION.zh-CN.md) · [方案与研究](research/screen-color/README.md) · [screen_color 产物快照](screen_color/README.md)

A7CR 后屏机内实时校色：复用 `设置 > ★可访问性 > 屏幕色彩调节` 的「色温 (A-B)」「色彩模式 (0-15)」两行，由 AP helper / UXC 与 CP live 引擎把菜单值实时送到后屏 LCD 的 RGB gain。来自 Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）的 A7CR 移植；A7CR 的 Matrix2 在 `through=0` 时整屏洋红，已永久停用，因此没有饱和度 / 色相档。

- **V3 16 档**：0 原厂直通（absolute `{}`）；1–7 偏绿 G+6 → G+0.5；**8 固件默认**（`BOOT_DEFAULT`）；9–15 偏品 M+0.5 → M+6。`BOOT_PROFILE_RAW=7`，state 零默认 display 8 = 固件默认（neutral boot 下与 d0 同为 128/128/128）。
- **色温 7 档（未改）**：A4 / A3 / A2 / A1 / 标准 / B1 / B2 → `temp_ab` +10 / +7.5 / +5 / +2.5 / 0 / −2.5 / −5；4 暖 2 冷来自原 7 槽与出厂默认 raw 4。
- 两轴相乘：profile 28 B 的前 3 字节 gain × 色温表；16 档全 identity、through=1、无 `FLAG_MAT2`（只走已验的 gain 路径）。
- **写入面（V3）**：`/cp/cpapp-b.bin` 10 窗 / 1,241 B（157 diff runs / 792 B）→ **`7e6b3763…`**；`/usr` 三件 → UXC EN **`fdee59ba…`**（158,972 B）/ ZH **`39b84476…`**（139,172 B），appFw `10eee311…`→`262977cd…`（14 窗 255 B，未变）。
- **兼容 stock**：CP `7ae3e710…`、appFw `10eee311…`、UXC `9609ba79…`/`35f7f7ed…`；stock 不符即停。**不要用于 2.70 或其他版本。**
- **V3 vs V2-B（已被取代，历史）**：cpapp 只差 16 B / 15 段（16 档 lookup 表）+ UXC 2 条文案；**0/8 语义换位、幅度约 1.8×**（V2-B 的产物/实测不能当 V3 用）。
- 不写 state 页、NOR、`/setting`；`0x7d1` 开关仍恒关（voice lock；总开关分析已做、**未 build**）。
- **离线**：live 65/65、`verify_candidate --rebuild` 47×2×2（manifest 30/30）、CP driver 113/113 + 42/42 + 41/41、stage2 check 48/48 + selftest 96/96 + tests 10/10 + roundtrip 70/70；独立复核 206/206（快照 `PASS_WITH_REQUIRED_FIXES` → 文档同步后 206/206）。

- **真机（2026-12-24 CST）**：CP V3 write → 冷启 → CP verify **PASS**（readback `7e6b3763…`）；AP V3 install → 冷启 → AP verify **PASS**（三件 candidate）。
- **菜单拍照测试：按机主指示跳过** — 无照片、无量化、无逐档肉眼；**没有 V3 实测颜色数字**，色度/亮度只有离线预测；**不得写「菜单测试 PASS」**。
- **验收完成**（机主 2026-12-24）。**设备记录时 = V3 candidate、未回滚**（`rollback=null`）；回滚由机主按使用说明执行。

- **边界**：V3 未做菜单定量；EVF / 录制 / HDMI 未单独验证；G2 恢复仅纸面；V2-B 的菜单照片量化是历史、不是 V3 证据；`d0 ≡ d8` 只在 neutral boot 成立；无仪器测色。

- **`screen_color/` 是产物快照**（候选、UXC、窗口、驱动、测试；158 文件 / 21.46 MB）：写驱动依赖未随仓库发布的工作树 orchestrator，**不能从 clone 直接运行**；上机命令、判读表与停手条件见[使用说明](docs/SCREEN-COLOR.zh-CN.md)。
- clone 后可直接做的是 `cd screen_color && shasum -a 256 -c SHA256SUMS`（157 条全 OK）；原始数据见 [research/screen-color/data/](research/screen-color/data/README.md)（`v3-table.json`、`v3-grid-7x16.json`、`v3-prediction-table.json`、`hashes.json`、`validation-summary.json`）。

## 2.70 已停推 · 完整原生配方与残差 LUT（历史资料）

**[2.70 停推公告与历史附件，请勿安装](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.70)** · **[Recipe Studio 2.0.0-rc1：Mac / Windows](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/recipe-studio-v2.0.0-rc1)** · [固件使用说明](docs/FIRMWARE-2.70.zh-CN.md) · [制作工具使用说明](docs/RECIPE-STUDIO.zh-CN.md) · [验收状态](docs/NATIVE-SD-BIN-STATUS.zh-CN.md) · [连接后的验收计划](docs/FIRMWARE-2.70-ACCEPTANCE.zh-CN.md) · [跨平台 AI agent 提示词](docs/AI-AGENT-PROMPT.zh-CN.md)

2.70 使用重新设计的 **v9 / native contract 4**：每个槽位包含完整 Gamma、CC1、矩阵和残差 LUT，六槽共 24 张标签图。固件的 AP 文件事务与 CP 原生消费者使用同一契约，处理统一代次提交、错误后的整套原生重生成和历史未完成事务恢复。新工具与新固件不接收旧 v6/v7/v8 BIN；旧软件、固件和文件继续保留在对应历史发布中。

Recipe Studio 提供 macOS 14+ Apple Silicon DMG、Windows x64 安装版与便携版。工程保存完整基准，0% 整套复位，恢复强度后可重新生成原配方；默认配套六槽都是参考原生配方与零残差，**不包含旧 NC、X1D 等六种风格**。制作工具不访问相机 USB，无需驱动，固件与桌面软件分别下载。

DCP/CUBE 联合拟合已接入明确的实验入口，需要纯 JSON 响应模型；目前没有经 A7CR 实拍标定的完整像素模型，误差属于模型评价，不能解释为机内色彩精度。研究预发布保留原生软件测试、实际安装包、固定 DAT 全量校验及多智能体交叉审查证据。**真机安装、ISP 实际生效、照片/视频画质与恢复验收待连接相机后进行。**

Mac 与两组 Windows 固件验证各通过同一组 1422 项测试；完整 CP/AP、worker 代码与默认/RESET 文件一致。两平台制作工具各通过 100 项源码测试，实际冻结 GUI、Windows 安装和卸载均有独立记录。Windows 仿真诊断及硬件证据边界详见[2.70 软件验收](docs/FIRMWARE-2.70-VALIDATION.zh-CN.md)，原始证据和发布摘要随包提供。

## 既有 Firmware Studio 维修工具

**1.1.0-rc4** 面向 macOS Apple Silicon 和 Windows 原生 x64，继承 rc3 三项修复，并将新收到的 rc1 真机报告纳入精确回归：空 boot_id、UAC 后旧 jobs 权限、DAT2/DAT3 四字节 FAT 时间差异。报告完整 updater SHA 已通过四个字节的离线重建精确复现。原生构建另发现 DAT 最后阶段失败信息不够明确，本版补充文件稳定性诊断，保留全部身份和内容检查。

**[下载 macOS / Windows 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)** · **[下载自定义固件 2.30](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30)**

已发布并核对全部 10 项附件：[Mac DMG](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg) · [Windows 安装版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe) · [Windows 便携版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-portable.zip) · [SHA256SUMS](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/SHA256SUMS.txt)。完整大小和摘要见 [公开附件清单](docs/validation/rc4/published-assets.json)。

[逐项定位与修复说明](docs/RC4-FIELD-REPORT.zh-CN.md) · [本版软件验收](docs/RC4-VALIDATION.zh-CN.md) · [Windows 使用与详细驱动安装](docs/WINDOWS.zh-CN.md) · [macOS 使用说明](docs/USAGE.zh-CN.txt) · [Mac / Windows 通用 AI agent 提示词](docs/AI-AGENT-PROMPT.zh-CN.md)

## 历史 2.60 离线研究（v8 revision 2）

下述 2.60 候选与离线包保留作历史对照；2.70 已停推，请勿安装或换表。**2.60 研究使用 BIN Studio 1.1.0-rc3 制作的 v8 revision 2 BIN。** 2.60 即 2.6，候选加载器只接收这一种格式。v6、v7、v8 revision 1 和 revision 3 均不进入新事务。旧事务日志仍能恢复。

[离线准备包](docs/examples/sd260/A7CR-2.60-offline-kit.zip) · [两平台使用说明](docs/FIRMWARE-2.60.zh-CN.md) · [六槽项目](docs/examples/sd260/six-slot-r2.a7crproject) · [成品示例](docs/examples/sd260/A7CR6.BIN) · [浏览器检查页](docs/tools/A7CR-2.60-check.html) · [交叉验收](docs/validation/sd260/README.md)

**尚无可刷的 2.60 DAT。** 已发布的 [firmware-v2.53](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53) 仍使用 v6/v7。请保留原卡。六槽在颜色参数 0 下通过离线联测，参数 21 下均会恢复为整套原生。备用显影后的帧已限制复用，真实视频路径和 ISP 生效仍待核对。

## 历史 BIN Studio：为旧固件制作六槽滤镜

**[下载 A7CR BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)** · **[使用说明](docs/BIN-STUDIO.zh-CN.md)** · [v8 迁移指南](docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [历史验收范围](docs/NATIVE-SD-BIN-STATUS-2.60-ARCHIVE.zh-CN.md) · [转换范围与误差](docs/BIN-STUDIO-LIMITATIONS.zh-CN.md) · [源码复现与打包](docs/BIN-STUDIO-BUILD.zh-CN.md) · [保留的 1.0 发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.0.0-rc1)

独立的 macOS Apple Silicon / Windows x64 桌面工具，无需 Python、相机连接或 USB 驱动。六个槽位可分别选择 CUBE 或支持的 DCP，设置名称、短码与强度，预览模型效果，保存可独立重开的项目，再导出 `A7CR6.BIN`。短码同步生成普通、选中、紧凑与竖屏四种标签；默认导出 24 图 v7，也支持旧 12 图 v6。给原发布版 2.53 使用时选择 v7 或 v6。准备 2.60 时从上方六槽项目另存副本，再导出 v8 revision 2。

现有 DCP/CUBE 转换采用固定 1215 字节色彩修正网格拟合。DCP 提取受支持的 LookTable / ToneCurve，不包含完整 Adobe RAW 处理；强烈色调、HDR 和需要矩阵或其他管线阶段的效果有明确限制。预览与误差属于软件模型，不能替代 A7CR 实拍验收。BIN Studio 是独立制作工具，不刷写固件；硬件效果验收仍待连接相机完成。

1.1.0-rc3 提供 macOS 14+ Apple Silicon DMG、Windows x64 便携 ZIP 与安装 EXE、源码和验证附件。[同一源码](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c5f7a6005c05de6b303a0288039f427de999debb)在[两平台](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49470044596)各通过 315 项测试。Mac、Windows 便携版和安装版各通过 25 项打包后界面检查。Mac 使用临时签名，未经 Apple 公证。Windows 包未签名。请核对[九项附件与摘要](docs/validation/bin-studio/1.1.0-rc3/published-assets.json)。

## 原生配方与残差 SD BIN 的历史研究

[运行、恢复与双平台验收](docs/NATIVE-RUNTIME.zh-CN.md) · [历史版本记录](docs/NATIVE-SD-BIN-STATUS-2.60-ARCHIVE.zh-CN.md) · [开发说明](docs/NATIVE-SD-BIN.zh-CN.md) · [v8 格式契约](tools/native_recipe/FORMAT.md) · [原指令与交叉审阅证据](research/native-bin/README.md)

以下内容对应历史 v8 研究阶段。**在 2.53 上请继续使用 v7 或 v6；2.53 及以前版本不能加载 v8。当时没有发布 v8 DAT，新的 2.70 使用独立 v9 格式。** BIN Studio RC3 支持三种 v8 修订。原工程保留原修订。需要离线试验参数 21 时，先另存副本，按顺序从 revision 1 迁移到 revision 2，再用“文件 → 启用参数 21（v8 revision 3）…”并另存。

[固件候选 54a8dc4](docs/validation/native-runtime-r3/README.md)在指定参数 21 输入上通过六槽原始算法对照。队列中断时等候全部工作完成，重复初始化不会清除正在使用的颜色缓冲。注入后期错误后，下一代重算整套原生结果。四阶段的同代提交与恢复范围见[运行说明](docs/NATIVE-RUNTIME.zh-CN.md)。

[macOS、Windows 与 Windows 独立对照](docs/validation/native-runtime-r3/README.md)各通过 760 项，16 个组件机器码一致。常规 Windows 模拟器运行记录了 1,304 段访问异常诊断，对照组测试标准错误流为空，尚未逐条归因。

视频侧核对了 15 个直接调用点、10 个队列回调和 5 组备用入口。主路径有与代次和目标地址绑定的 CPU 传输回执。备用工作域仍需确认用途和相应配方，模拟器无法确认真实 ISP 是否已采用数据。当前不签发可安装的 v8 能力记录。[上一版验收](docs/validation/native-runtime/README.md)保留参数 21 回退及重复初始化的原始对照。

上一阶段的 `535e6e3` 在 macOS arm64 与 Windows x64 各通过 207 项测试。[历史 CI 与证据归档](research/native-bin/firmware/ci/README.md)保留该版的 Windows 异常诊断。请按源码提交查看对应的验收数据。

联合优化内核已实现，原生 DCP/CUBE 自动拟合与照片预览仍需经验证的 A7CR 全阶段像素模型。当前界面不会把旧网格转换显示成原生联合拟合。源码测试、原生安装包验收、固件指令回放与真实机身验收分别记录；真机验收待连接相机后进行。

## 已发布的 2.53（v6/v7）自定义滤镜视频 LUT 上传时序修复

**[下载 2.53 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.53-SD.zh-CN.md)** · [视频问题与上游对照](research/sd-lut/2.53/VIDEO-ANALYSIS.zh-CN.md) · [发布验收记录](docs/FIRMWARE-2.53-VALIDATION.zh-CN.md)

针对用户确认的 **2.52 + 默认 BIN、NC 槽、4K/60、S35 关闭**、机身屏幕和原视频均有底部闪线的现场问题，恢复 A7CR 原生 LUT 上传条件，并在四个硬件目标完成上传后确认当前 bank，避免重复上传、提前消费或误用旧状态。只在通过校验的自定义外观接管后结束对应原生更新状态；无效输入保留原生路径。实际指令、旧版负控、上传/解锁顺序及独立交叉审阅支持本修复方向。

默认六槽色表、BIN、70 项 UI 资源不变；无需降低 NC 强度或重新制作合规 BIN。CP 代码使用固定审阅窗口，AP 仅更新诊断版本标识，继承 2.52 的 SD 启动/CP 暂存修复和现有事务、容量与恢复机制。日志解析工具兼容 2.51 / 2.52 / 2.53。2.53 发布时配套版本为 Firmware Studio 1.1.0-rc4 与 BIN Studio 1.0.0-rc1；新版 BIN Studio 1.1 仍须导出 v6/v7 供该固件使用。机身代码修复通过 **2.53 DAT** 交付。

**研究预发布；横线是否在真机消失、快速切槽、监看与原始录制画面仍待复验。** 指令仿真没有模拟真实 ISP/DMA 或帧边界，不能以离线通过替代画质验收。已有指定 updater pin 的 2.52 机身，重新读取备份并核验后按指南升级；2.52 及更早 Release 保留。

## 2.52：修复换 BIN 的 CP 暂存失败与 SD 启动加载

**[下载 2.52 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.52)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.52-SD.zh-CN.md)** · [现场报告核对](research/sd-lut/2.52/FIELD-ANALYSIS.zh-CN.md) · [启动与阶段日志](docs/SD-DIAGNOSTICS.zh-CN.md) · [发布验收记录](docs/FIRMWARE-2.52-VALIDATION.zh-CN.md)

本版以 2.51 为基础，合并两份现场报告的修复。针对换 BIN 时 `stage_files / target 70 / -147`，移除 CP 暂存阶段没有目录项变更却调用的 `/cp` 目录同步；只同步真正存放备份和暂存文件的 `/usr/share/app`。CP 普通文件写入后的 fsync、完整窗口回读、最后提交和失败恢复全部保留。详见 [2.51 CP 暂存分析与负控](research/sd-lut/2.52/CP-STAGING-ANALYSIS.zh-CN.md)。

同时修复线程创建失败后永久锁定、SD 只扫描一次和临时日志依赖 `/tmp/jiritsu` 的问题。启动状态改为 ELF 明确独占的零初始化尾部区域；仅找不到 BIN 时最多额外等待 30 次，每次请求 1 秒，等待前恢复原挂载。无效 BIN、未知挂载、资源/空间/恢复错误仍停止。

新增 64B 线程启动快照和阶段中的 `/tmp` 快照；卡上的 `A7CRSYN.LOG` 保留最终诊断，工具兼容 2.51 日志。默认 71 项资源、六槽 BIN、事务、容量预算及 CP 最后提交保持不变；仍支持 v6 12 图和 v7 24 图。现场报告不足以确定唯一根因，新版用于修复可复现缺陷并补足下一次真机定位证据。

Mac / Windows Firmware Studio 保持 1.1.0-rc4，BIN Studio 保持 1.0.0-rc1。已有指定 updater pin 且实时版本低于 2.52（含 2.50 / 2.51），重新读取备份核验后按指南制卡。**研究预发布；真机 SD 时序、菜单刷新、实拍与完整恢复待连接相机后验收。** 旧版本附件保留。

## 2.51：SD 诊断快照与分阶段状态

**[下载 2.51 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.51)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.51-SD.zh-CN.md)** · [日志解析与字段](docs/SD-DIAGNOSTICS.zh-CN.md) · [源码和离线证据](research/sd-lut/2.51/README.md) · [发布验收记录](docs/FIRMWARE-2.51-VALIDATION.zh-CN.md)

三平台最终验证均为 479 项测试与 26 项子测试通过，另有实际资源与恢复专项检查。[文档修订包 r1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.51/A7CR-2.51-documentation-r1.zip) 同步本页链接的完整指南、日志格式、AI agent 提示词与验收记录，修正 Python 环境和复现输出目录说明；不含固件或程序。原始八项附件保持发布时摘要，离线阅读请以修订包中的说明为准。

以 2.50 为基底，借鉴 d3 的 SD 诊断思路，加入卡根目录 `A7CRSYN.LOG` 与 18 个阶段结果，记录首个失败阶段/目标、原始错误、回滚与挂载恢复结果、BIN 格式/长度/CRC、块及 inode 需求与可用量。配套 ZIP 含 Mac / Windows 可运行的 Python 标准库日志解析工具。

事务、容量公式、70 个资源的硬链接备份、CP 独立备份与最后提交、旧 journal 恢复机制保持不变；v6 的 12 图与 v7 的 24 图继续兼容，默认资源和随包 BIN 与 2.50 逐字节相同。原 32B 结果仍可读。日志仅在事务退出、挂载恢复尝试之后覆盖写出，SD 写入返回错误不改变事务结果；它不是实时掉电日志，旧文件也不能证明本次启动成功。

App 保持 1.1.0-rc4。已有指定 pin 且版本低于 2.51（包括 2.50）按指南重新读取备份核验，再制卡；rc4 只复制 DAT，BIN 另复制并回读。**真机安装、SD SDK 时序、菜单缓存、拍摄与完整原厂恢复等待连接相机后验收。**旧 tag 与发布附件全部保留。

## 2.50：降低外置 SD 资源事务的空间需求

**[下载 2.50 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.50-SD.zh-CN.md)** · [源码与离线验证](research/sd-lut/2.50/README.md) · [三平台最终验收记录](docs/FIRMWARE-2.50-VALIDATION.zh-CN.md)

2.50 修复 2.49 完整换 BIN 时复制备份与暂存的空间叠加：70 个 `/usr` 资源使用同文件系统硬链接保留旧 inode，CP 仍独立复制；全部新内容仍先暂存、回读，CP 最后提交。默认资源完整 71 目标变化时门槛从 58072 降至 29579 个 1KiB 块，保留目录/inode、日志与余量检查。相同 BIN 的 no-op 不进入完整替换，不能把限制说成所有第二次冷启动都失败。

相对 2.49，只修改 AP 与分区校验。71 个默认资源、配套 v7 BIN 和 n8 完全不变；继续支持 v6 大图与派生小图、v7 四视图 24 图。六槽为 **X1D / 5207 / TEL / M9 / NC / RN**，没有新增色彩算法或品牌等效承诺。Mac/Windows 工具支持检查、RAW/PNG 导出、显式四图打包与对照图。

App 保持 1.1.0-rc4。已有指定 pin 且实时版本低于 2.50（包括 2.49）先重新读取备份核验，再制卡；不重复仅支持 2.01 的 pin 安装/修正。rc4 制卡只复制 DAT，**BIN 另复制到 SD 根目录并回读**；换 BIN 要关机换卡、核验当次日志、再冷启动看各槽视图。取卡不自动恢复原厂，不承诺热插即时刷新。

**研究预发布，真机验收待完成。** Mac arm64 / Windows x64 原生离线测试、Linux 新临时 Ext2 镜像、精确 DAT 重建与真实资源 ARM64 模型分别记录。实际提交、计数口径、环境与摘要见同版 `VALIDATION.zip` / `PUBLICATION.json`。相机安装、缓存、实拍、物理掉电和完整 2.01 恢复尚未完成。

[2.49 已知限制](docs/FIRMWARE-2.49-SD.zh-CN.md)、[2.48](research/sd-lut/2.48/README.md) 与 [2.47](research/sd-lut/2.47/README.md) 历史资产保留。复现旧源码必须用相应 tag，不能用当前 runtime 编译并冒称旧 worker。2.49 的已有离线证据不等于所有设备空间状态或完整硬件验收通过。

## 报告核对结果

| 问题 | 当前处理与回归 |
|---|---|
| procfs boot_id 返回 0 字节 | 仅作为可选诊断，记为 unavailable 后继续；真实 USB、协议、机型、序列号与版本错误仍停止 |
| UAC 后旧 jobs ACL 锁死 | 新任务显式保留实际用户 SID；Windows 提供“说明与记录 → 修复旧任务目录权限”，独立修复历史目录，保留原文件和执行标记 |
| 原厂 2.01 与参考镜像仅四字节不同 | 精确核对 0x82ae / 0x82b6 / 0x82ee / 0x82f6 的 45 → 52；完整 SHA 命中报告 8b5ae0ac…6c63，其余字节仍须符合完整镜像校验 |

兼容范围仍限于 DAT2/DAT3 四个有效的 16 位创建/写入时间字；没有采用报告建议的每目录项 11 字节宽泛归一化。原始备份、写前绑定和写后整分区回读始终使用原始字节。

本案例保留原时间字段后的 pin 写入为 **145 个窗口 / 9,351,168 字节**，比报告旧补丁的 146 个窗口少写 0x8000 的 4 KiB FAT 目录块；其余窗口内容相同，0xf80000 校验块仍最后写入。原始 pin SHA 为 24506fed…09b0，canonical SHA 为既有 266479f9…9fdb3。完整值、断言与证据见[分析报告](docs/RC4-FIELD-REPORT.zh-CN.md)。

用户报告记录了 rc1 加本地补丁后的备份、pin 写入、2.01 冷启动读回和菜单升级至 2.30；未测试完整恢复 2.01。这些是**用户报告的历史真机结果**，新 rc4 原生软件验收与待做的相机验收分别记录。

## 既有 Firmware Studio rc4：Windows 安装

下载 A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe 或完整 portable ZIP，先与同版 SHA256SUMS.txt 核对。无需另装 Python。便携版解压到新目录；安装版正常卸载旧版、保留任务数据，再安装到空目录。启动后运行“软件自检”，确认版本为 1.1.0-rc4。

GUI 以普通用户运行，设备维护通过可见 UAC 执行。若旧 jobs 拒绝访问，使用原用户普通启动新版，从“说明与记录”执行权限修复；不要删除旧 jobs 或重放任务。修复只处理本机目录，不连接相机。

普通相机与临时服务身份 **054C:0336** 分别需要 WinUSB。报告观察到普通身份 **054C:0E86**、单个 USBSTOR 接口，无 MI_xx；这是该机身当时的观察，识别仍需真实产品名 ILCE-7CR、MSC 接口和稳定序列号。使用“驱动诊断”和“准备服务模式驱动”，按 [Windows 详细说明](docs/WINDOWS.zh-CN.md)通过 Zadig 绑定实际目标。安装程序不自动替换驱动。

包包含运行时、USB 库、两种 updater、验证公钥和 Sony 原始 2.01 DAT。Windows 包未进行 Authenticode 签名。任务记录在用户 LocalAppData 的 A7CR Firmware Studio/jobs；卸载保留备份和用户新增文件。

## 既有 Firmware Studio rc4：macOS 安装

适用于 **Apple Silicon、macOS 14+**。下载 A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg 并核对同版清单，将 App 拖入“应用程序”，推出 DMG 后启动，运行“软件自检”。包已包含运行时与 Sony 原始 2.01 DAT，无需安装 Python 或 Homebrew。

本版采用 ad-hoc 签名、未 Apple 公证。若系统拦截，对已经核验的本应用在“系统设置 → 隐私与安全性”选择“仍要打开”。Mac 使用可见 Terminal/sudo 和 POSIX 所有权路径；共享 boot_id 与 FAT 兼容逻辑相同，Windows ACL 修复入口不适用于 Mac。

## 既有 Firmware Studio rc4：功能与固件

| 功能 | 实现范围 |
|---|---|
| 识别与备份 | 实时绑定机身，保存两份完整 updater 原始备份与操作证据 |
| 安装或修正研究 updater | 均要求实时版本 2.01 与已审阅的源镜像；安装时另校验所选研究 DAT；按变化窗口写入并整分区回读 |
| 已有 pin 后升级 | 重新读取确认指定 pin、实时版本低于目标后制卡；例如 2.20 → 2.30，不再重复 2.01 限定的安装操作 |
| 准备升级卡 | 验证机型、区域、签名、BCD 版本与全部加密块；独立读卡器复制并回读 |
| 恢复原厂 2.01 | 恢复原厂 updater、准备版本标记、Sony 原始 DAT 制卡，再由机身菜单更新 |
| 核验原厂文件 | 比较 /system、/cp、/usr 共 1,050 个官方普通文件，整机功能另行验收 |

自定义 **2.30**（用户称 2.3）单独发布为 firmware-v2.30，适用于 ILCE-7CR / region 0。DAT 大小 **1,140,252,120 字节**，SHA-256：

248f4032381a81dd64796dabc6a1cf3f44d339856f5dd0bd603b7c7ab2e311d7

研究说明标为 GR3X Positive/Negative cube 版，槽 3/4 为 Ricoh Negative / Positive；签名和离线检查不证明画面效果，详见 [2.30 使用说明](docs/FIRMWARE-2.30.zh-CN.md)。软件更新不修改该 DAT 或包内 Sony 原始 2.01 DAT。

再次连接时以实时版本为准。若已是 2.30，不能沿直接升级路径重刷同版，也不能重复仅允许 2.01 的 pin 安装/修正。恢复 updater、修改 dat4、复制卡或匹配普通文件，均不单独代表完成原厂 2.01 恢复。

## rc4 App 源码与验证

rc4 App 的发布候选为 [5597eb186095e1cebbdc67838d828fa598219599](https://github.com/solomontsao/a7cr-fully-unlocked/commit/5597eb186095e1cebbdc67838d828fa598219599)，[两平台原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48046949260)和三智能体验收通过：Mac **290 passed / 12 skipped**，Windows **301 passed / 1 skipped**，各 **105 subtests passed**。Mac 实际 DMG 与 Windows 1,171 文件安装卸载通过，两平台 174 项源码和固定资产一致。详见验收记录中的原始证据、跳过范围和首轮失败记录。

两平台由同一源码构建。完整平台 source ZIP 包含 Git checkout 省略的三项固定大资产；GitHub 自动生成的 Source code ZIP 不包含它们。构建方法、固定输入和依赖见 [BUILD.md](docs/BUILD.md)。本版原生构建结果、实际测试计数、跳过项及多智能体复核见 [rc4 验收记录](docs/RC4-VALIDATION.zh-CN.md)及同版 validation ZIP。

新 rc4 未进行相机 USB、真实 UAC/sudo 人工交互、卡升级或完整恢复验收。原生 OS 进程与权限测试、模拟协议、报告离线重建和用户历史真机结果均分别标注。[rc3 历史验收](docs/RC3-VALIDATION.zh-CN.md)与既有 Release 保留。

技术路径参考 [QAQLeonard/a7c2-tools](https://github.com/QAQLeonard/a7c2-tools)，A7CR 资产与协议边界以本仓库实际检查为准。见 [第三方许可说明](licenses/NOTICE.txt)及随包许可证。

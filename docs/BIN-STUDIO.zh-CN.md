# A7CR BIN Studio 1.1.0-rc3 使用说明

> **准备 2.60 请先下载[离线准备包](examples/sd260/A7CR-2.60-offline-kit.zip)。** 按[新版说明](FIRMWARE-2.60.zh-CN.md)在升级前打开 R2 项目并重新导出，检查最终文件为 v8 revision 2。仅选 v8 可能得到 revision 1，启用参数 21 会变成 revision 3。2.60 DAT 尚未发布。下文 v6/v7 制卡步骤只适用于原发布版。

A7CR BIN Studio 是离线六槽滤镜编辑器。它把本地 `.cube` 或受支持的 `.dcp` 外观近似拟合成每槽 1215 字节色表，管理名称、短码、四种标签图片与强度，保存项目，再导出 `A7CR6.BIN`。1.1.0-rc3 增加 **v8 revision 3 参数 21 的显式选择**，同时保留 revision 1、2 的读取、编辑和无损保存。Gamma、CC1、矩阵与残差色表仍放在同一个槽位里。

**固件兼容性与软件版本分开管理。已发布的 2.53 及以前加载器不支持 v8。** 给现有固件使用时继续导出 v6/v7。v8 的文件制作成功不表示机身能够加载，也不表示四阶段已经在相机中统一生效；新加载器的进度与验收边界见 [原生配方开发说明](NATIVE-SD-BIN.zh-CN.md)。

现有 DCP/CUBE 按钮继续使用有限网格近似。新版联合优化内核已经实现，但缺少经过验证的 A7CR 全阶段像素模型，因此 **原生联合拟合和原生配方照片预览尚未开放**；导入已有原生配方不受此限制。请先阅读 [转换范围与误差](BIN-STUDIO-LIMITATIONS.zh-CN.md)。平台构建证据随对应发布提供，机身加载与实拍效果仍等待连接相机验收。

## 下载与安装

从 [BIN Studio 1.1.0-rc3 发布页](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) 下载对应平台的软件。请在该版本的发布页下载 `SHA256SUMS.txt` 并核对安装包的 SHA-256。使用安装包无需安装 Python。软件不访问相机，无需 USB 驱动、管理员权限或固件文件。

| 文件 | 用途 |
| --- | --- |
| `A7CR-BIN-Studio-1.1.0-rc3-macOS-arm64.dmg` | macOS 14 或更新版本，Apple Silicon 芯片 |
| `A7CR-BIN-Studio-1.1.0-rc3-Windows-x64-Setup.exe` | Windows x64 当前用户安装版 |
| `A7CR-BIN-Studio-1.1.0-rc3-Windows-x64-portable.zip` | Windows x64 便携版，完整解压后运行 |
| `A7CR-BIN-Studio-1.1.0-rc3-source.zip` | 本工具的对应源码、依赖清单、许可与示例 |
| 两个 `*-validation.zip` | 对应平台的自动验证、真实 GUI 截图、原生文件身份与测试日志 |
| `PUBLICATION.json` / `SHA256SUMS.txt` | 固定源码、构建运行、审查及资产摘要 |

macOS：打开 DMG，将 `A7CR BIN Studio.app` 拖入“应用程序”，推出 DMG 后从“应用程序”启动。此版为 ad-hoc 签名，没有 Apple Developer ID 签名及公证；若系统拦截已确认来源的应用，可依 Apple 的“系统设置 → 隐私与安全性 → 仍要打开”流程逐个授权。Intel Mac 没有本次发布的预编译包。

Windows：运行 Setup，保留默认当前用户目录或选择空目录。通过开始菜单启动，卸载可使用 Windows“已安装的应用”或开始菜单中的 Uninstall。便携版必须先解压整个文件夹，再打开 `A7CR BIN Studio.exe`；请保留同级 `_internal` 目录。此版没有 Authenticode 签名，SmartScreen 可能显示未知发布者；先核对发布页与 SHA256，再按所在单位的应用运行策略处理。Windows 11 x64 为用户使用目标，原生自动验收使用 Windows Server 2022 x64 runner；尚未逐一覆盖所有 Windows 10/11 桌面环境。

**BIN Studio 不安装 WinUSB、libusb 或相机服务模式驱动。** 先前 Firmware Studio 的 Windows 驱动安装仅用于相机 updater 操作，按 [既有固件指南](FIRMWARE-2.51-SD.zh-CN.md) 单独执行。

可以使用 macOS `shasum -a 256 <下载文件>` 或 PowerShell `Get-FileHash -Algorithm SHA256 <下载文件>` 与同版 `SHA256SUMS.txt` 比较。安装包拒绝覆盖非空目录；升级此独立工具时先退出、备份自有项目并卸载旧版，再安装新包。卸载只删除发布清单中的程序文件；项目建议保存到“文稿”等普通个人目录。

## 制作六槽 BIN

1. 打开软件，左侧显示六个槽位。“新建项目”载入本仓库随包默认 v7 BIN，不代表六个中性滤镜，也不包含原生配方。如需从零开始，可选“文件 → 新建六个中性槽位”。只修改一个槽位时，其余五个仍会一并导出。
2. 选中一个槽位，填写“机身名称”和“短码”。名称使用 1–31 个可打印 ASCII 字符；短码为 2–4 个大写英文字母或数字。点击“更新四视图标签”，预览普通、选中、紧凑及竖屏图片。长名称与图片短码承担不同显示位置，短码由同一生成器写入全部四图。
3. 点击“选择 DCP / CUBE”，选择一个本地文件。选择本身不替换已有槽位。CUBE 需要明确选择滤镜设计时的输入与输出空间，例如普通照片 LUT 通常为 sRGB → sRGB；S-Log3 / S-Gamut3.Cine LUT 需要按其作者说明选择输入和输出，不能靠文件名推断。
4. 点击“仅色表转换”。转换完成后检查状态和“查看转换报告”。失败或取消保持原槽位的完整有效内容，修正输入再试。DCP 使用固定的 sRGB / ProPhoto 外观参考，CUBE 空间选项不参与 DCP 计算。
5. 通过“色表强度”设置 0–100%。100% 为本次拟合得到的完整有界系数；较低百分比缩放保存的原始系数并重新量化，0% 为该色表不增加修正。强度不会改写原始 DCP/CUBE。报告中的拟合误差以 100% 为基准，不能当作其他强度的重新评估结果。
6. 点击“打开照片”查看原图与已编译 BIN 模型预览。支持常见 JPG、PNG、WebP、TIFF、BMP；带有效 ICC 的图片按 sRGB 转换，未知色彩空间的图片按 sRGB 解释。不支持直接把 ARW 当预览图。预览仅用于比较软件模型，曝光、白平衡、机身 Creative Look 参数和实际场景仍会影响实拍。
7. 对其余槽位重复上述操作。选择“保存项目”，得到 `.a7crproject`。项目保存六槽色表、强度基表、名称、标签图片和来源摘要；原始 DCP/CUBE 移走后仍能重开项目、调整强度、修改标签和导出。
8. 按固件选格式。2.49 至 2.53 可选 v7 的 24 图或 v6 的 12 图，2.47 和 2.48 选 v6。点击“导出六槽 BIN”，保存到电脑新路径 `A7CR6.BIN`。软件验证六槽、标签和校验值，写入后会读回。请先保留可用旧文件。

软件不会扫描 SD 卡或自动制卡。先在电脑完成项目和 BIN 导出，再按下一节复制。

## 制作 v8 原生配方项目

1. 新建六个中性槽位或打开已有项目，选择目标槽位，点击 **“导入原生配方”**。输入必须是本项目 `a7cr-native-recipe/1`、`a7cr-native-recipe/2` 或 `a7cr-native-recipe/3` 配方 JSON，或者用 **“导出原生槽位”** 得到的槽位 JSON。准备 2.60 时只选择 revision 2。同一项目不能混合两个原生契约；导入旧文件不会自动改变其契约。不能直接把 DCP、CUBE、其他机型的 Gamma 数据或任意 CP 内存片段作为原生配方。
2. 单独导入配方 JSON 会把残差色表设为零。槽位 JSON 同时恢复配方、残差基表和强度，覆盖目标槽的旧残差。它不保存名称、短码或原图，导入时会按当前槽号和短码重绘。保留原图需要备份整个项目。程序严格检查 A7CR 参数基底、14 列 Gamma、3 平面 CC1/矩阵及整数范围，不会自动忽略不认识的字段。14 列是原生表结构的列数，不表示 14 种已实拍确认的模式。
3. **整套参数强度** 同时调整所选槽的原生配方与残差。0% 清空该槽本次导出的原生记录并将残差归零。中间值按保存的基底插值、取整并再次验证。保留 `.a7crproject` 后可调回原强度。随包六槽示例的初始强度为 100%。只重新打开已复位的 BIN 无法找回强度历史。参数插值与视觉变化不一定成正比。
4. 保存 `.a7crproject`。新版项目保存当前配方及完整强度基底，可跨 Mac/Windows 重开、复制或交换槽位。**“清除原生配方”** 仅移除原生配方及其强度历史，保留当前残差；它与整套强度调到 0% 不同。
5. 选择 **“v8 · 原生配方 + 24 图（离线）”**，导出电脑上的 `A7CR6.BIN`。该文件为 191,452 字节，含完整 v7 载荷和六份原生记录。原生配方还在项目中时，导出 v6/v7 会明确拒绝，防止静默丢失 Gamma、CC1 和矩阵。即使强度是 0%，仍需显式清除原生配方才能降级导出。
6. 原生槽位不显示未经校准的照片预览。若对它使用现有 DCP/CUBE“仅色表转换”，成功后会用新色表替换残差并清除旧原生配方。失败或取消将保留原槽。它不会把仅色表转换冒充原生联合拟合。

迁移前先使用 **文件 → 项目另存为…** 创建副本，确认项目路径，再执行 **文件 → 迁移旧 v8 原生配方契约…**。RC3 成功迁移后会清除当前保存路径。再次保存时，请选用新文件名。迁移保留原生整数、强度基底和残差，去掉原基底相等的要求，使用配方内绝对系数并保留原生动态行和及用户调整。两种契约的实拍外观仍需验证。请把新 BIN 也导出到新文件。完整步骤见[契约迁移说明](NATIVE-CONTRACT-MIGRATION.zh-CN.md)。

可用[单槽 revision 2 配方示例](examples/recipe-v8-r2.json)演练。RC3 源码 ZIP 已附此文件和[参数 21 示例](examples/recipe-v8-r3.json)。这个示例从仓库历史基底生成，残差为零，用于检查格式和导出，不承诺在不同机身基底下保持视觉中性。Mac 与 Windows 均可在源码虚拟环境中运行以下四条命令。请使用新的输出路径。

```sh
python -m bin_studio --cli new --neutral --format 8 --output six.a7crproject
python -m bin_studio --cli native-import six.a7crproject docs/examples/recipe-v8-r2.json --slot 1 --output six-native.a7crproject
python -m bin_studio --cli export six-native.a7crproject --format 8 --output A7CR6.BIN
python -m bin_studio --cli inspect A7CR6.BIN
```

示例输出为 191,452 字节，检查结果应包含 `format_version=8`、`native_contract=2`、`native_slots=[1]`。本例 BIN 的 SHA-256 为 `ef01f0830da75ebe39fb9251eff61a75aac48958296217a5f8235a99a1a3eeb0`。该示例只在电脑上使用。若另有旧项目或旧 BIN，按需要选择对应的迁移命令。最后一条用于查看标定进度。

```sh
python -m bin_studio --cli migrate-native old-native.a7crproject --output absolute.a7crproject
python scripts/inspect_sd_lut.py migrate-native old-v8.BIN absolute-v8.BIN
python -m bin_studio --cli model-check
```

`model-check` 会明确返回原生联合拟合不可用及所需证据。`convert --native` 在没有经过验证的模型时拒绝写出结果；校准输入文件的哈希检查通过也不能解锁拟合。完整命令参数可用 `python -m bin_studio --cli --help` 查询。

## 显式启用颜色参数 21

1. 打开已有 v8 项目。旧 revision 1 请先选择 **文件 → 迁移旧 v8 原生配方契约…**，保存独立的 revision 2 副本。已有 revision 2 可以直接使用。
2. 在副本中选择 **文件 → 启用参数 21（v8 revision 3）…**，确认后另存工程。每份 v8 文件只允许一种契约。导入的各槽 JSON 也须使用同一版本。
3. 选择 v8 导出到新路径，重新导入检查 revision 3、有效槽位、四种视图和残差。所有强度归零后仍保留 revision 3，原始强度基准只由工程保存。
4. 参数编号由 A7CR 算法决定。仅当选中参数 21、Gamma 域 1 且两份对应基底通过核对时，才允许使用这一新增路径。启用选项不会强制切换拍摄参数，也不保证不同场景输出同色。2.53 机身继续选择 v6 或 v7。

也可以用下列命令把上文的 revision 2 工程和 BIN 分别迁移。两种方式导出的新 BIN 应当完全相同。请使用不同的输出路径。

```sh
python -m bin_studio --cli enable-profile21 six-native.a7crproject --output six-profile.a7crproject
python -m bin_studio --cli export six-profile.a7crproject --format 8 --output profile.BIN
python scripts/inspect_sd_lut.py enable-profile21 A7CR6.BIN converted.BIN
python -m bin_studio --cli inspect converted.BIN
```

## BIN 格式、旧文件与现有固件

| 格式 | 内容 | 用途 |
| --- | --- | --- |
| v8 revision 1，191,452 字节 | 原始基底相等契约；rc1 已导出文件保持该身份 | 保留读取和无损保存；给绝对 runtime 使用须显式迁移 |
| v8 revision 3，191,452 字节 | 参数 0 及已核对基底的参数 21 | 仅供离线验证，旧版软件无法打开 |
| v8 revision 2，191,452 字节 | 绝对参数契约；同一 v7 载荷与六槽原生记录范围 | 原生配方研究；2.53 及以前固件不支持 |
| v7，136,026 字节 | 6 张色表、6 组名称/短码、24 张图片，每槽四图 | 现有支持 24 图 BIN 的自定义固件 |
| v6，83,802 字节 | 6 张色表、6 组名称/短码、12 张图片，每槽普通/选中图 | 旧 12 图格式兼容；紧凑与竖屏视图由兼容固件派生 |

“导入已有 BIN”严格验证 v6/v7/v8 并保留原有标签图片；软件不把图片内容当成 OCR 证据。导入的文本短码与原有图片可能原本不一致；点击“更新四视图标签”或成功应用新的转换后，将以当前短码重新生成四图。v6 转 v7 时旧文件缺少的视图会按兼容规则生成；如果需要可确认的一致新标签，显式更新四视图并检查预览。v1/v2 项目继续可以打开；revision 1 原生项目仍保存为项目 v2，revision 2 保存为带明确 `native_contract: 2` 的项目 v3。rc1 无法读取 revision 2 或项目 v3；不要覆盖仅有的旧版原件。全复位的 revision 2 文件也保留该契约标识。

发布包不含 `BODYDATA.DAT`，也不升级固件。现有 v6/v7 的安装和冷启动流程按机身对应版本的固件指南执行，例如 [2.53 指南](FIRMWARE-2.53-SD.zh-CN.md)。已有兼容方案时，使用读卡器把电脑上的旧格式 `A7CR6.BIN` 复制到相机 SD 卡根目录，保持文件名准确，复制后回读校验，再安全推出。2.51 起可检查卡上的 `A7CRSYN.LOG`。在 2.53 上请完全关机换卡，开机让同步结束，关机后核对当次日志与目标 BIN，再冷启动检查槽位及效果。不要在相机正在访问卡时替换文件。原厂 2.01 本身不支持此扩展 BIN 加载器。**本节的现有固件操作不适用于 v8。**

同一 `A7CR6.BIN` 可以由 Mac 或 Windows 制作；项目也可跨平台重开。BIN Studio 版本不改变既有 worker 的事务、空间预算、恢复或日志机制。若加载被拒绝，保留 BIN 的 SHA256、软件版本、固件版本及 SD 诊断记录，按固件文档检查；“导出成功”不等于“机身已载入”。

## 转换报告怎么读

报告给出来源类型、文件名、SHA256、实际使用与未应用的 DCP 标签、模型版本、有限整数拟合及独立合成样本的误差、系数饱和比例和裁切比例。RGB MAE/RMSE 等以归一化 0–1 RGB 计，不是 ΔE，也不是 A7CR 实拍色差。质量提示为模型内的启发式判断；即使模型误差很小，真实传感器/ISP 响应误差仍未计入。

如果强度很高、出现明显色阶、饱和或裁切警告，先用较温和的输入 LUT 或降低色表强度并检查预览；需要完整曲线、矩阵、局部蒙版或 HDR 处理的效果无法仅靠这份 BIN 完整还原。详细支持边界和不支持输入见 [转换限制](BIN-STUDIO-LIMITATIONS.zh-CN.md)。

## 文件与隐私

程序离线处理本地文件，没有遥测、上传、自动更新或相机 I/O。项目保留来源 basename、SHA256、处理元数据与报告，不内嵌原始 DCP/CUBE 或照片，也不保存源文件的完整本机路径。分享项目仍会分享六槽色表与名称，请按滤镜来源的授权范围分享。软件许可与依赖声明位于程序的 `licenses` 目录；源码和复现方法见 [构建说明](BIN-STUDIO-BUILD.zh-CN.md)。

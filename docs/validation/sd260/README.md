# A7CR 2.60 离线交叉验收（历史基线）

本目录保留 [a9695ec 的对照证据](https://github.com/solomontsao/a7cr-fully-unlocked/tree/a9695ecbe8db5c18ee32e558375bf2076a0c92dd/docs/validation/sd260)。本页以下结论和脚本仅对应那个版本，包含旧检查页和旧包摘要。请在原快照复验旧结果。当前分支请读[本轮 2.60 说明](../../FIRMWARE-2.60-RUNTIME.zh-CN.md)，使用[新的复验工具](../sd260-runtime/check_runtime.py)。

[制作与检查说明](../../FIRMWARE-2.60.zh-CN.md) · [组件与桌面测试提交 1719a5e](https://github.com/solomontsao/a7cr-fully-unlocked/commit/1719a5ea49decbd4289b4f9ecde51606d0eba1a5) · [双平台正式包运行记录](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49483899836)

## 结论

**2.60 即本轮目标 2.6。** 早期分支中的「2.53-R2」为临时名称。新验证提交重新编译了采用 2.60 诊断版本的组件。原版 2.53 仅用于提取回放输入。测试记录按提交分开，以下只统计新候选。

**文件兼容性和组件回归已通过，整机固件尚不能发布。** 本次交付只包含代码、工具、离线样本与验收证据。原发布版 `firmware-v2.53` 的 DAT 和配套 v7 BIN 保持原样。没有安装、制卡或连接相机。

| 项目 | 结果 | 依据 |
| --- | --- | --- |
| 新输入范围 | AP 新事务仅接受完整的 v8 revision 2，要求配套能力为 2。CP 独立核对 revision 2，空白配方区不能启用旧镜像 | [AP 构建](ap-build.json) · [CP 布局](cp-layout.json) |
| 编辑器 | 正式发布的 RC3 macOS ARM64 DMG 和 Windows x64 便携 ZIP 各执行 19 次内置 CLI 调用。原样导出、六槽归零、恢复到 100% 三个成品逐字节一致 | [GitHub 运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49483899836) · [Mac](studio-darwin.json) · [Windows](studio-windows.json) |
| Mac 界面 | 从正式源码包载入 Qt 窗口，重放 7 次导出。测试按钮、菜单和强度联动，模拟文件选择与确认弹窗。验证清零工程重开后仍能恢复、普通工程导出 revision 1、迁移后为 2 和启用参数 21 后为 3 | [界面回放](studio-gui.json) · [脚本](check_studio_gui.py) |
| 浏览器与 Python | 离线 Chrome 与 Python 对 30 个输入的通过和拒绝结果一致，包含混合槽、损坏数据及其他修订。没有发起网络请求 | [浏览器记录](browser.json) · [检查脚本](check_browser.py) |
| 历史事务 | 先恢复已开始的 v2 / v3 日志，再判定当前卡片。拒绝新事务时不修改目标或事务文件，仍允许输出诊断 | [AP 回归](../../../tests/test_sd_260.py) |
| 六槽参数 0 | 指定输入的 6 个槽均在第一代提交四阶段结果。反序放置旧表后，主路径仍上传 R2 指定的残差 | [独立调度和视频回放](strict-consumer-review.json) |
| 六槽参数 21 | 6 个槽在第一代均返回错误 14，第二代完整提交原生结果。自定义效果未生效 | [运行时判定](../../../tools/native_recipe/cp_commit.c) · [修订定义](../../../tools/native_recipe/schema.py) |
| 视频帧复用 | 经备用显影的帧不能因回填指针、回写帧内容或再次复制局部颜色区而恢复主路径资格。最后一次归还时释放引用，新分配的帧可重新获取当前代次 | [专项联测](../../../tests/test_native_cp_sd260.py) · [帧管理](../../../tools/native_recipe/cp_frame_pool.c) |
| 真实安装和成像 | 原版 CP 没有新版能力声明，严格 AP 在原始输入上返回 `-88`。真实启动、备用工作域映射、全部间接读取入口和 ISP 锁存仍缺证据 | [AP 资源验证](ap-resource-review.json) · [组件边界](cp-layout.json) |

### 为什么不发布 DAT

1. **激活条件有明确差异。** R2 只定义参数 0。参数 21 对照在域 1 下复现了整套回退。保留 R2 意味着无法承诺该输入下的自定义配方生效。此前的 revision 3 对照有独立激活条件，本轮不接收它。不能仅修改修订号或假设参数 21 总是对应某个帧率。
2. **组件组合仍缺少可部署的启动与恢复验证。** 正例在模拟环境中提供能力读取结果。原版 CP 的能力字段始终是零，单换 AP 不可用。组件报告中的 `installable`、`joint_runtime_accepted` 和 `capability_descriptor_issued` 均为 false。同会话的重复初始化保护不能证明整机断电重启或 ISP 单独重启后的恢复。
3. **备用路径仍有输出差异。** 域 1、2 的两个入口读取独立的原生工作区，域 3 的三组入口在此输入下拿到空描述符。拒绝复用受影响的旧帧解决了错误放行。后续还需确认每个入口是否进入监看或编码链，并验证后继帧能及时替换。不能从拒绝次数推断无丢帧、无横线或画面颜色正确。

### 本轮覆盖

[本地 JUnit](local-tests.xml) 的 81 项包括 62 个严格 AP 用例、8 个严格联测、8 个制作及检查用例、3 个通用回归。另一次[独立 AP 回归](ap-tests.xml)运行 304 项。两个集合共享 62 项，按模块和测试名去重后共 **323 项**。零失败、零错误、零跳过。两个文件都移除了主机名和时间戳。下方跨平台测试另计。

[GitHub 组件工作流](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49483899747)中，三个任务各通过 **839 项**，覆盖相同的 40 个测试模块。三份归档的测试名称、166 个源文件与固定输入的清单、原始 2.53 输入、AP worker 和 16 个 CP 组件的机器码摘要均一致。零失败、零错误、零跳过。完整校验值见[三组归档比较](final-ci.json)。

| 环境 | 测试通过 | 标准错误字节 | 访问冲突诊断块 | 原始 ZIP 的 SHA-256 前缀 |
| --- | ---: | ---: | ---: | --- |
| macOS 15 · ARM64 | 839 | 0 | 0 | `dde3842303f86ae8…` |
| Windows Server 2022 · x64 | 839 | 6,335,388 | 1,457 | `251cd7baa4e17b7f…` |
| Windows Server 2022 · x64 对照 | 839 | 0 | 0 | `1e0be21956ac21db…` |

Windows 常规组在模拟器测试期间输出 1,457 个访问冲突诊断块。首个可见调用帧中有 1,176 条在 `mem_map`，另有 281 条在 `emu_start`。测试进程正常退出。单独的 Windows 对照组关闭 pytest 的 faulthandler 后标准错误为空，控制程序在两种配置下得到相同寄存器与内存摘要，故意触发的模拟地址异常均返回预期的 `UcError`。常规组每条异常的原因仍未逐一归属，不能把它们视为已经修复，也不能据此认定 BIN Studio 用户程序发生了同样的异常。

### 从文件到帧的交叉核对

- **输入**　[桌面核对](desktop-review.json)同时固定 RC3 源码、项目、完整包和每槽残差的 SHA-256。六槽共用一个参数 0 示例配方。默认 v7 的六套网格和 24 张标签图全部保留。普通 DCP 或 CUBE 仅色表转换替换第 5 槽后，活动掩码从 63 变为 47。第 5 槽变为仅残差。
- **版本标记**　启动记录使用 schema 1，SD 诊断使用 schema 3，二者版本码均为 `0x00000260`。严格版覆盖启动失败重试、正常加载、拒绝旧 BIN 和无卡场景。普通构建继续写 2.53。九场景中，七个完整运行的本地快照均为 2.60，其中五个场景同时验证了卡上日志。两个无卡场景没有卡上日志，另两个中断场景没有最终记录。
- **AP**　严格 worker 占用 31,640 / 32,768 字节。用原 2.53 的 70 个界面文件、完整 CP 和桌面样本执行 9 个场景。原始输入无能力，写入数为零。模拟能力读取后，首次、重复、归零、还原的变化目标数依次为 1、0、1、1。只有 CP 变化，因为示例名称和图标已经与原资源相同。
- **中断恢复**　另以合成对照改变全部界面资源。在 CP 窗口写入 40,000 字节时模拟断电，两个故障场景分别涉及 1 和 71 项变更。重启后均在第一次探卡前逐字节恢复所有目标，复原挂载状态并清除日志。最后的 `-130` 代表恢复后未找到卡。每个场景还核对 CP 事务窗口外的 18,006,560 字节。
- **CP**　16 个组件合计 24,572 字节。联测把 AP 实际生成的数据窗口交给 CP，与独立编译的包比较。六次换槽后故障代不能取代前一帧，整套原生重算与恢复自定义分别在第 8、9 代完成。另测 Gamma 和颜色工作队列运行中重复触发初始化、跨队列抢占及同代回执复用。模拟器按指令交错暂停任务，不能据此推断真实多核时序。
- **视频**　独立回放覆盖 15 个直接调用点和 10 个队列回调，记录 24 次主路径 CPU 传输、192 次底层复制及 125 次过期读取拒绝。五组备用显影后，整帧字节回填、再次局部复制各有 75 次主读被拒绝，额外主上传为零。零包保留原生调度与原生回执逻辑，实验没有将旧色表识别为新配方。

## 如何复核

在仓库根目录使用 Python 3.12，关闭优化模式。制作和查看本地文件无需连接设备。第一条只比较归档、源码和已有证据，后续命令才会重新执行测试。

```sh
python -I -B -S docs/validation/sd260/check_evidence.py --ci docs/validation/sd260/final-ci.json
python -I -B -S scripts/package_sd_260.py --output r2-rebuilt.zip
python -B scripts/verify_sd_260_studio.py --package "<RC3 的 DMG 或便携 ZIP>" --output studio-local.json
```

最后一条只使用与当前系统匹配且摘要正确的原发布附件。Mac 会只读装载安装镜像，运行结束后卸载。Windows 只运行临时目录中的便携版。这项测试核对打包应用的命令行操作。界面回放独立使用同版的项目发布的源码 ZIP，在电脑上新建的 Python 3.12 环境中运行以下两条命令。文件对话框由脚本提供临时路径，保留用户工程原件。测试没有运行安装向导或控制打包应用的图形窗口。

```sh
python -m pip install -r requirements-bin-studio.txt
python -I -B docs/validation/sd260/check_studio_gui.py --source "<RC3 的 source.zip>" --output gui-local.json
```

浏览器回放是独立的可选测试。安装 Playwright 1.66.0 后，对本机已有的 Chrome 可运行 `python docs/validation/sd260/check_browser.py --chrome "<Chrome 可执行文件>" --output browser-local.json`。直接使用检查页无需安装 Playwright。

### 固件组件开发复核

使用独立 Python 3.12 环境和[原版 2.53 DAT](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53)。这里的 DAT 只用于提取已发布版本的对照资源。以 `<旧版DAT>` 表示电脑上这份原文件的路径。使用新输出目录。保留提取的组件供本地复验，避免上传机身文件。

在当前终端固定测试使用的汇编工具。macOS 用 `export A7CR_THUMB_ASSEMBLER=zig`，Windows PowerShell 用 `$env:A7CR_THUMB_ASSEMBLER='zig'`。如 Python 入口不同，请换成当前虚拟环境中的解释器。

```sh
python -m pip install -r requirements-sd-lut.txt
python scripts/verify_native_firmware.py --source-dat "<旧版DAT>" --output build/r2-tests
python -m tools.sd_lut.runtime.build --sd260 --output build/r2-ap
python -m tools.native_recipe.cp_bundle --frames --sd260 --cp build/r2-tests/inputs/target-cp.bin --json build/r2-layout.json
python -B docs/validation/sd260/verify_sd260_resources.py --source-dat "<旧版DAT>" --worker-directory build/r2-ap --bin docs/examples/sd260/A7CR6.BIN --output build/r2-ap-review.json
python -B docs/validation/sd260/strict_consumer_review.py --cp build/r2-tests/inputs/target-cp.bin --output build/r2-cp-review.json
```

组件测试命令中的 `--output` 指向新目录。自动复核会记录 Git 提交和工作目录状态，请使用包含 Git 历史的仓库副本。只做离线文件和已发布证据检查，可以直接解压源码与证据包。

独立脚本分别位于 [AP 资源回放](verify_sd260_resources.py) 和 [CP 消费者回放](strict_consumer_review.py)。本轮的 AP 与 CP 两侧都要指定 `--sd260`。CP 同时需要 `--frames`。保留原通用构建用于历史回归。解压完整离线包后，`CI` 目录保留三份组件归档、两份编辑器归档及 `archives.json`。如果从 GitHub 下载，请选择同一提交的三个 `native-firmware` 归档并保留压缩格式。下面的比较命令不需要连接相机。

```sh
python -I -B -S scripts/compare_native_runs.py "<Mac 组件 ZIP>" "<Windows 常规 ZIP>" "<Windows 对照 ZIP>" --output comparison.json
python -I -B -S docs/validation/sd260/check_evidence.py --ci comparison.json
```

[归档比较脚本](../../../scripts/compare_native_runs.py)核对测试名、异常、提交、工具链、固定输入、布局、SD 输入限制与组件摘要。[离线核对脚本](check_evidence.py)另外对照本地源码、工程、导出、状态和未完成项。公开的测试归档可能到期，本文和仓库中的 `final-ci.json` 会保留摘要。

## 后续验收

在准备任何安装包前，先解决参数 21 的生效约束，核对真实启动中的完整生命周期、资源归属、同步和替换帧的可用性。之后才可确认配套能力、生成可追溯的新 DAT，并核对与原发布版不同的摘要及实际升级路径。待连接机身后，再做原卡备份核对、冷启动、热重启、六槽换入和复位。重点复测第 5 槽 NC、4K/60、S35 关闭，同时观察机身屏幕和原始录制文件。

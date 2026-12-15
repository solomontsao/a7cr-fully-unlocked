# Recipe Studio 2.0.0-rc1 双平台验收

[软件发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/recipe-studio-v2.0.0-rc1) · [完整使用说明](../../../RECIPE-STUDIO.zh-CN.md) · [源码构建](../../../RECIPE-STUDIO-BUILD.zh-CN.md)

原生构建来自同一源码 `791230c66b49ce367d17fa63d20a3cf08250e249`，对应 [run 49519706230](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49519706230)。发布流程在复核三份独立审阅后直接取出这些安装包，不重新编译或替换内部文件。[发布 run 49522787997](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49522787997)已通过，9项附件的大小与摘要均与受审文件相符，17个既有发布记录及附件未变。实际公开附件见[文件清单](published-assets.json)、[发布收据](PUBLICATION.json)、[摘要](SHA256SUMS.txt)及[额外 API 复核](release-api-verification.json)。

| 范围 | 已执行的结果 | 边界 |
| --- | --- | --- |
| macOS arm64 | 100 项唯一源码测试零失败/错误/跳过；13 项冻结 GUI 检查；DMG 与受测 App 一致；211 个 arm64 Mach-O；下载 DMG 在本机只读挂载并再次实际运行通过 | Apple Silicon、临时签名、未公证；不代表 Intel Mac 或相机行为 |
| Windows x64 | 同一 100 项测试通过；便携与安装后各 13 项冻结 GUI 检查；216 个 AMD64 PE；425 个安装文件逐字节核对；安装、卸载、既有目录/记录和用户文件保护通过 | 执行证据来自 Windows Server 2022 原生 CI，本机 Mac 另做文件与 PE 头复核；包未签名 |
| 跨平台内容 | 142 个源码文件一致；三份真实程序输出的完整、复位、恢复、实验 BIN 与 CP pack 分别逐字节一致；逐槽及六槽一起复位/保存/重开/恢复通过 | 纯数据与实际桌面行为，不是机身 ISP 生效或实拍颜色 |
| 独立配方复算 | 六槽 10836 个 Gamma 点、1728 个矩阵系数、144 个 CC1 值、7290 字节残差及 24 图；从实际归档项目独立重算 CP 记录并核对 | 参数消费者及数据契约审阅，完整固件另有独立验收 |

三份工件审阅：[格式与数值](format-studio-native-791.json)、[恢复与运行契约](runtime-studio-native-791.json)、[原生软件包及实际 Mac 复验](studio-native-791.json)。它们分别绑定准确 run、artifact ID、原始 ZIP 摘要及源码，不以通用的 passed 字段替代实物检查。[补充摘要](studio-additional-summary-791.json)记录本机 DMG 复验与实验报告差异。

实验工程的报告中有 33 个浮点字段差异（最大绝对差约 7.43×10⁻¹⁶）、三个抽样摘要和随之变化的工程摘要；原生整数、残差、标签与最终 BIN 一致。不能声称实验 JSON 跨架构逐字节相同。每个平台的实验工程分别能够精确重建其 BIN，Windows 便携和安装后的工程也一致。

DCP/CUBE 联合拟合入口使用未经过 A7CR 实拍标定的响应模型。输出明确保持 `actual_camera_accuracy_verified=false` 与 `native_fit_export_eligible=false`；模型误差不是机内色差。所有记录保持 `camera_io=false`、`hardware_acceptance=pending`。这份软件验收不代替 2.70 DAT 的独立发布验收。

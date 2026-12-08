A7CR BIN Studio 1.0.0-rc1 是独立的六槽 BIN 制作桌面软件，提供 macOS Apple Silicon DMG、Windows x64 便携 ZIP 和当前用户安装 EXE。

- 从本地 CUBE 或受支持的 DCP LookTable/ToneCurve 拟合六槽色表，支持明确选择 CUBE 输入/输出空间、0–100% 强度和已编译模型预览。
- 名称和短码同步生成每槽四视图标签；项目可以在原始 LUT 移走后重开，默认导出 v7 24 图 BIN，并兼容旧 v6 12 图格式。
- 原生软件验证覆盖冻结程序实际 GUI、DCP/CUBE 转换、失败保留原槽、项目保存重开、BIN 严格回读、中文路径、DMG 挂载比较，以及 Windows 安装、运行与卸载。各平台实际测试摘要、截图、版本/架构/签名状态与来源在 validation ZIP 和 PUBLICATION.json。

[完整使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.0.0-rc1/docs/BIN-STUDIO.zh-CN.md) · [转换限制](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.0.0-rc1/docs/BIN-STUDIO-LIMITATIONS.zh-CN.md) · [源码复现](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.0.0-rc1/docs/BIN-STUDIO-BUILD.zh-CN.md)

Mac 要求 macOS 14+、Apple Silicon；应用为 ad-hoc 签名，未获 Apple Developer ID 签名和公证。Windows 包为 x64，未作 Authenticode 签名。此工具离线运行，无需相机、USB 驱动或管理员权限；它不刷写固件。推荐配合现有 2.51 自定义固件，原有 Firmware Studio 及固件发布附件均保留。

转换是固定 1215 字节网格的近似，不能完整还原 DCP/Adobe RAW、原生矩阵/Gamma 及 HDR 完整管线。模型预览和自动测试不代表机身实拍效果。真机加载、冷启动和色彩验收等待用户连接相机后进行，因此本工具以独立预发布版本交付。

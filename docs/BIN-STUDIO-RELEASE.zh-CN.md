A7CR BIN Studio 1.1.0-rc3 提供 v8 revision 3 的参数 21 迁移，兼容旧 revision 1、2，包含 macOS Apple Silicon DMG、Windows x64 便携 ZIP 和当前用户安装 EXE。

- 使用“文件 → 启用参数 21（v8 revision 3）…”迁移 revision 2 项目。成功后会提示另存。项目保留完整基准，便于从 0% 恢复。随附两个版本的示例 JSON。
- 六槽可保存 Gamma、CC1、矩阵和残差色表，导入/导出原生配方 JSON，整套强度 0% 复位、100% 逐字节恢复，并复制、交换槽位。
- revision 1→2 必须显式确认或运行 `migrate-native`；整数与残差保留，语义变化在迁移报告中记录，旧文件不会被静默改释。
- v8 文件为 191,452 字节，项目跨 Mac/Windows 保存重开；旧 v6/v7 文件与项目继续支持。带原生配方的项目不能静默降级为旧格式。
- 现有 DCP/CUBE 色表转换继续可用。原生联合优化内核已经实现，但当前缺少经验证的 A7CR 像素模型，原生联合拟合与原生照片预览仍关闭。
- 本候选的原生构建验收要求包含冻结 GUI 的 25 项交互、v7/v8 独立回读、项目字节重建、中文目录、DMG 挂载比较，以及 Windows 安装、运行与卸载。实际 JUnit、截图、来源和构建身份以对应 validation ZIP 与 PUBLICATION.json 为准。

**2.53 及以前固件不支持 v8，本软件发布不包含新的原生配方 DAT。** 现有机身请继续使用 v6/v7。新固件的统一生效、恢复与验收进度见开发说明；文件导出成功不代表相机已加载。

[完整使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.1.0-rc3/docs/BIN-STUDIO.zh-CN.md) · [转换限制](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.1.0-rc3/docs/BIN-STUDIO-LIMITATIONS.zh-CN.md) · [契约迁移](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.1.0-rc3/docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [源码复现](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.1.0-rc3/docs/BIN-STUDIO-BUILD.zh-CN.md) · [原生配方开发说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v1.1.0-rc3/docs/NATIVE-SD-BIN.zh-CN.md)

Mac 要求 macOS 14+、Apple Silicon；应用为 ad-hoc 签名，未获 Apple Developer ID 签名和公证。Windows 包为 x64，未作 Authenticode 签名。工具离线运行，无需相机、USB 驱动或管理员权限，不刷写固件。真机加载、冷启动、实际恢复与色彩验收等待用户连接相机后进行。

# A7CR Recipe Studio 2.0.0-rc1

面向 A7CR 2.70 的独立原生配方编辑器。提供 macOS 14+ Apple Silicon DMG、Windows x64 便携 ZIP 与当前用户安装 EXE；旧 BIN Studio 可继续保留。

- 新 v9 / native contract 4，六槽完整 Gamma、CC1、矩阵与残差 LUT，24 张标签图；不导入旧 BIN。
- 工程保存强度调整前的完整基准，0% 整套复位，重新打开工程可恢复原强度和精确字节。
- DCP/CUBE 联合拟合提供明确的实验入口，使用纯 JSON 响应模型。未具备经实拍验证的 A7CR 全阶段像素模型，输出不得称为已经验证的机身色彩复现。
- 发布保留两平台源码测试、实际冻结 GUI、DMG/安装/卸载证据与独立字节复核；数量与精确源码见 PUBLICATION.json。

Mac 包采用临时签名、未公证；Windows 包未签名。下载后核对 SHA256SUMS.txt。使用说明见 RECIPE-STUDIO-USAGE.zh-CN.txt 与仓库 docs/RECIPE-STUDIO.zh-CN.md。工具无相机 USB 操作、无需驱动；2.70 固件是单独的研究预发布。真机验收按约定待连接相机后进行。

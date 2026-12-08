# A7CR 固件 2.47 + 外置 SD 六槽色表

**历史原件归档：已确认 12 个普通 / 选中图标与 BIN 原图不一致，且不能动态同步紧凑 / 纵向。请优先使用 [2.48 修复版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.48)。** 本附件保留用户提供的 2.47 原始字节与签名。

本研究发布包含原始 **2.47 BODYDATA.DAT**、配套 **A7CR6.BIN**、SD companion ZIP、完整研究归档、两平台离线验证与中文使用说明。与现有 Mac / Windows **Firmware Studio 1.1.0-rc4** 配合，App 无需因本研究另升版本。

六槽依次为 **X1D / 5207 / TEL / M9 / NC / RN**（Hasselblad X1D II、Kodak 5207 Standard Pro-S、LL Teal、Leica M9 Standard、CLASSIC Neg. (GFX100S II)、Ricoh Negative）。名称不构成实拍风格等效证明。

- [完整 Mac / Windows 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.47-SD.zh-CN.md)
- [研究格式、源报告及纠错](https://github.com/solomontsao/a7cr-fully-unlocked/tree/main/research/sd-lut/2.47)
- [App 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4) · [旧固件 2.30](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30)

`BODYDATA.DAT`：1140252120 B，SHA256 `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf`。

`A7CR6.BIN`：83802 B，SHA256 `731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7`。

下载 DAT 和 BIN 后校验，按说明确认研究 pin 与实时版本；卡根目录同时放两个文件。**rc4 制卡只复制 DAT，BIN 需另行复制并回读摘要。SD-companion ZIP 不含 DAT。** 已为指定 pin 的 2.30 / 2.46 机身走读取核验后制卡路径；不重复仅支持实时 2.01 的安装 / 修正。

2.47 相对 2.46 修复 68 个语言资源及普通 / 选中 / 紧凑共 18 图标，AP/CP 不变。SD 加载器会导入机内 CP 和资源文件，删除 BIN 不代表恢复原厂。仍为六槽，不是叠加为十二槽。恢复 2.01 继续使用独立官方 DAT 和分阶段恢复流程。

发布前通过原生 Mac / Windows 离线回归、BIN 逐字节重编码、固件精确重建与完整验签；完整计数和提交见 `VALIDATION.zip` / `PUBLICATION.json`。重建保留所提供 DAT 的原始签名，不需要私钥。所有附件摘要见 `SHA256SUMS.txt`。

**真机验收待完成**：本次未连接相机、未写 USB/SD，未验证 2.47 实机升级、色表导入、实拍、取卡持久性或完整恢复。原研究报告中的 agent PASS 亦限离线，不能替代这些项目。

# A7CR 2.48：BIN 驱动的名称、图标与色表同步

修复原 2.47 的图像差异，并支持以后更换合规 A7CR6.BIN 时同步所有已定位的六槽视图。固件默认内容也与随包 BIN 一致。

- 68 个横向 / 纵向语言资源，共 408 个名称。
- 普通 / 选中各 6 个图标直接复制 BIN 图像载荷；紧凑 / 纵向各 6 个从对应原图确定缩放，共 24 个窗口。
- 六张 CP 色表、名称和图标统一规划、备份、暂存、回读；提供启动恢复与提交后清理，重复输入不重复改写。
- 固件版本升为 2.48，已具备指定 pin 的 2.47 机身可按正常向上升级流程处理。App 仍使用 Mac / Windows 1.1.0-rc4。

**[完整 Mac / Windows 使用与更换 BIN 说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.48-SD.zh-CN.md)** · [运行时源码、逐像素复核和证据](https://github.com/solomontsao/a7cr-fully-unlocked/tree/main/research/sd-lut/2.48) · [App 下载](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)

`BODYDATA.DAT`：1,140,252,120 B；SHA256 `d2e1d455b2cebe46effb789c096b0ccbb73ce275cc857d9a7583badf76ab58f1`。

`A7CR6.BIN`：83,802 B；SHA256 `731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7`。随包六槽为 X1D / 5207 / TEL / M9 / NC / RN，风格名称不是色彩等效证明。

下载并校验 DAT 和 BIN，按说明核验机身和 pin，再准备 SD 根目录两个文件。**rc4 制卡只复制 DAT，BIN 另复制并回读。SD companion ZIP 不含 DAT。** 安装 2.48 后更换合规 BIN 不必再刷 DAT：关机换卡，确认同步完成后冷启动核验全部视图与 CP。不支持热换卡即时刷新；取卡不自动恢复原厂。

原生 Mac / Windows 离线回归、ARM64 worker 的真实固件资源模拟、独立分区 / 像素复核、固件精确重建和完整验签通过；计数、源码提交和每项附件摘要见 `VALIDATION.zip`、`PUBLICATION.json`、`SHA256SUMS.txt`。公开源码与固定工具链能编译出 DAT 内相同 worker，精确重建 DAT 无需私钥。

**研究预发布，真机验收待完成。** 本次未连接相机、未写 USB/SD。相机上的实际触发时机、资源写权限、UI 缓存刷新、实拍、物理掉电行为和完整原厂 2.01 恢复尚未验证。断电模拟不代表物理闪存掉电安全。此前 2.30 / 原 2.47 及 rc4 软件资产保留。

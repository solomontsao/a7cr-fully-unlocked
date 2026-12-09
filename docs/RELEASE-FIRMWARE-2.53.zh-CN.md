# A7CR 2.53：自定义滤镜视频 LUT 上传时序修复

以 2.52 为基底，针对用户确认的默认 BIN / NC / 4K60 / S35 关闭、机身监看与原视频均有底部闪线的问题，恢复 A7CR 原生 LUT 上传条件，加入当前 bank 的四目标完成确认，并仅在有效自定义外观接管后清理原生更新状态。实际 CP 指令执行、旧版负控与多个代理交叉复核支持本修复。

默认 BIN、六槽色表、名称和图像保持一致；AP 只更新诊断身份，现有 SD 事务、空间校验、挂载恢复、CP 暂存与最后提交机制保留。仍支持 v6 12 图 / v7 24 图。日志工具兼容 2.51 / 2.52 / 2.53。

**研究预发布，真机视频验收待完成。** 本次没有连接或写入相机。离线指令执行不能模拟 ISP/DMA、缓存与真实帧时序；不能据此声称横线已在真机消失。首先按相同 NC / 4K60 / S35 关闭条件保存机身监看与原始 Sony 视频作对照。

BODYDATA.DAT：1,140,252,120 B，SHA256 `27b037f52d113d32f23a397dbaf7f063a4fbde7f79c781f73b4582021e22dadd`。
A7CR6.BIN：136,026 B，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。

[完整 Mac / Windows 指南](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.53/docs/FIRMWARE-2.53-SD.zh-CN.md) · [根因分析及上游对照](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.53/research/sd-lut/2.53/VIDEO-ANALYSIS.zh-CN.md) · [验收边界与证据](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.53/docs/FIRMWARE-2.53-VALIDATION.zh-CN.md)。

已有指定 updater pin 的 2.52 机身，重新读取备份并核验后按高版本升级流程制卡；不重复安装仅适用于2.01的updater。Firmware Studio 保持1.1.0-rc4、BIN Studio保持1.0.0-rc1。`SD-companion.zip` 含BIN、说明及本地工具，不含DAT；`research.zip` 含源码与精确重建材料。实际提交、原生平台测试及工件摘要见同版 `PUBLICATION.json`、`VALIDATION.zip` 和 `SHA256SUMS.txt`。旧Release全部保留。

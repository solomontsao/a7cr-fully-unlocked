# A7CR 2.53：视频 LUT 上传时序修复研究

本目录交付相对精确 2.52 的 CP 视频修复、AP 诊断身份更新、独立审计、跨平台工具及固件重建材料。用户报告的是默认 BIN 的 NC / 4K60 / S35 关闭场景，机身监看与原视频均有底部闪线；本次实际分析附件为手机拍屏。新的硬件验收仍待进行。

- [视频问题分析、上游对照与证据边界](VIDEO-ANALYSIS.zh-CN.md)
- [完整 Mac / Windows 使用说明](../../../docs/FIRMWARE-2.53-SD.zh-CN.md)
- [发布验收与复跑](../../../docs/FIRMWARE-2.53-VALIDATION.zh-CN.md)
- [AI agent 完整提示词](../../../docs/AI-AGENT-PROMPT.zh-CN.md)
- [CP 严格补丁](../../../tools/video_lut/patch_cp.py)、[可审阅汇编](../../../tools/video_lut/assembler.py)、[精确前后字节](../../../tools/video_lut/a7cr_253.json)
- [AP 严格版本补丁](../../../tools/sd_lut/runtime/patch_ap_253.py)

`build-report.json` 绑定最终 DAT、plaintext、AP、CP、worker、分区与默认 BIN。`firmware-validation.json` 记录完整容器、签名及加密块检查。`content-audit.json` 是独立 FAT/Ext2 映射与内容审计，默认 70 项 UI 资源和 CP 完整 A7L6 数据窗口必须保持一致；只有明确 CP 代码窗口、AP 标记/诊断身份与分区校验允许变化。

`fixtures/legacy-252-worker.elf` 来自已发布 2.52 的实际 ELF，其 code 段与旧 AP 精确绑定。旧版本的恢复验证不使用新 C 源重编旧 worker；两份归档 2.52 C 仅用于检验历史发布门禁。2.49/2.50/2.51 的既有归档也继续独立绑定。

`sd/A7CR6.BIN` 与 2.52 随包默认 BIN 完全相同，不降低强度，不修改默认颜色。Mac / Windows Firmware Studio 与 BIN Studio 保持既有版本；本次视频修复在机身 CP 内，通过 2.53 DAT 交付。

`reconstruction/` 是从公开固定 2.30 DAT 到本版已签名 DAT 的无损传输材料，保留完整工件身份；不包含私钥，不提供任意签名能力。源码和模型无相机 I/O。完整依赖、Mac/Windows 命令与 Linux 新临时 Ext2 镜像验证见使用指南。

本次离线结果无法证明 ISP/DMA、真实帧边界、原始视频画质、热插卡或完整原厂恢复。真机复验先保持原现场 BIN 与拍摄条件，保存 Sony 原片与当次日志，再覆盖快速切槽、原生槽及换合法 v6/v7 BIN。

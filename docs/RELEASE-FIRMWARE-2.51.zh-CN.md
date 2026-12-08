# A7CR 2.51：SD 诊断与阶段状态

以 2.50 为基底，为结束后的同步结果增加 SD 卡根目录 `A7CRSYN.LOG`。固定 256B 快照记录 18 阶段、首个失败目标、原始错误/回滚/挂载恢复结果、BIN 信息和块/inode 预算。Mac / Windows 配套 ZIP 含标准库日志解析器，可直接读取本地日志并对照 BIN。

2.50 的事务、容量计算、硬链接备份、CP 独立备份与最后提交、旧 journal 恢复及挂载还原机制保留。默认资源与随包 BIN 不变，继续支持 v6 12 图和 v7 24 图。原 32B 结果兼容；App 仍为 1.1.0-rc4。

- [完整 Mac / Windows 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.51-SD.zh-CN.md)
- [日志格式、阶段和解析方法](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/SD-DIAGNOSTICS.zh-CN.md)
- [Mac / Windows 完整 AI agent 提示词](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/AI-AGENT-PROMPT.zh-CN.md)
- [研究源码与修改边界](https://github.com/solomontsao/a7cr-fully-unlocked/tree/firmware-v2.51/research/sd-lut/2.51)
- [发布验收记录](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.51-VALIDATION.zh-CN.md)

BODYDATA.DAT：1140252120B，SHA-256 `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`。

A7CR6.BIN：136026B，SHA-256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。

DAT 单独下载；SD-companion ZIP 不含 DAT，解压在电脑上，卡根目录只复制 DAT 与 BIN。配套 Python 工具不需要相机驱动；App 的 Windows 原生驱动安装/服务模式流程见完整说明。

发布门禁要求同提交 Mac arm64 / Windows x64 零失败、零错误、零跳过测试；Linux 完整 DAT 重建、签名与分区审计、6 项隔离 Ext2 验证、33 项实际资源事务测试、35 项诊断测试以及额外 5 项 2.50↔2.51 恢复测试。实际平台、测试摘要、worker SHA、源码提交和附件摘要记录于 PUBLICATION.json / VALIDATION.zip；不是照抄历史通过数。

最终 [三平台工作流](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021) 已通过：各为 479 passed + 26 subtests passed，固件标签固定源提交 `cd14a2d4a368d23d7c569e4e154cad181297de14`。Windows 原始模拟器 stderr 与首轮 DLL 测试夹具修复均如实保留在验收记录。

**文档修订 r1：** 下载追加的 [A7CR-2.51-documentation-r1.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.51/A7CR-2.51-documentation-r1.zip)。它修正 Mac Python 命令、虚拟环境/输出目录及诊断字段用语，补齐最终验收记录和完整 AI agent 提示词，以 `DOCUMENTATION.json` 绑定文档提交和内部摘要；不含 DAT、BIN 或可执行程序。原始八项附件、固件标签与 SHA256SUMS 保留不动，离线阅读以此修订包为准。

**研究预发布，硬件验收待连接相机。** 日志仅在事务退出并尝试恢复挂载后覆盖写出，不是实时或掉电持久日志。SD 写入错误不覆盖事务结果，实际 SDK 延迟尚待真机验证。无时间/启动 UUID，旧日志即使 CRC 正确也不能证明本次运行；未调用额外 Fsys_Flush，不保证断电落盘。未执行相机升级、菜单/实拍、物理掉电或完整 2.01 恢复验收。所有旧 tag 和发布附件保留。

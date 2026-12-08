# A7CR Firmware Studio 1.1.0-rc3 · macOS + Windows

> 历史记录：以下材料范围对应 rc3 发布时。后续已收到含准确四字节偏移、完整 SHA 和用户真机结果的报告；更新核对见 [rc4 真机报告分析](RC4-FIELD-REPORT.zh-CN.md)。旧版发布产物和当时验收记录不改写为新版真机结果。

本次同时更新 macOS Apple Silicon 与 Windows 原生 x64，修复用户测试反馈中的三项问题：boot_id 成功空读导致提前停止、Windows UAC 后旧 jobs ACL 失去普通用户访问、DAT2/DAT3 固定 FAT 时间字变化导致已知原厂 updater 被误判为未知。

boot_id 作为可选诊断处理，真实 USB/协议错误仍停止。Windows 新任务绑定实际用户 SID，并提供“说明与记录 → 修复旧任务目录权限”的独立本机修复入口，使用可见 UAC，保留原日志、备份和执行标记，不连接相机或重放设备任务。

updater 兼容范围严格限定为 DAT2/DAT3 的四个有效 16 位创建/写入时间字，共 8 个固定字节位置；其余全部分区字节规范化后仍须精确命中既有完整镜像 SHA。原始备份和回读不归一化，目标保留当前时间字，不扩大写入窗口。用户所述四个实际差异字节尚需具体 diff 才能逐项核对，不能把本次离线构造样例当作该机身验收。

## 下载与更新

- macOS：`A7CR-Firmware-Studio-1.1.0-rc3-macOS-arm64.dmg`，macOS 14+、Apple Silicon。
- Windows：`A7CR-Firmware-Studio-1.1.0-rc3-Windows-x64-Setup.exe` 或完整 `...-portable.zip`。
- 两个平台分别附带 `...-source.zip`、`...-validation.zip`，另有中文说明和统一 `SHA256SUMS.txt`。

下载后先核对本版校验清单。Windows 便携版解压到新目录；安装版先保留数据、卸载旧版再安装。Mac 关闭旧 App 后安装完整新版。运行软件自检确认版本为 1.1.0-rc3。

旧 Windows jobs 拒绝访问时，用原用户普通方式启动 rc3，再从 App 的独立权限修复入口触发 UAC；不要删除日志目录或把整个 App 以另一个账号启动。相机就绪后的第一项复验应为新的“读取并备份”。

详细步骤：[三项修复与复验](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/RC3-FIXES.zh-CN.md)、[Windows 使用及驱动安装](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS.zh-CN.md)、[通用 AI agent 提示词](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/AI-AGENT-PROMPT.zh-CN.md)。

## 验证与范围

发布使用同一源码 `c68d3f144f46583635397c954f35381945c522c6` 的 macOS arm64 与 Windows x64 原生构建。[CI run 48039718330](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48039718330) 的两个原生任务均成功。先保存两平台测试/安装产物，经多智能体复核后，发布流程再次核对成功 run、固定源码、两份不可变候选附件摘要、源码归档及验收报告，再统一创建新 tag/Release，不覆盖历史版本。

- macOS 15.8.2 / arm64 / Python 3.12.10：255 项测试、105 项子测试通过，12 项 Windows 平台测试跳过；114 个 arm64 Mach-O、218 项包清单、15 项 Terminal 协议、实际引擎/DAT/GUI/签名/DMG 挂载比对通过。
- Windows Server 2022 / AMD64 / Python 3.12.10：266 项测试、105 项子测试通过，1 项 POSIX 测试跳过；132 个 AMD64 PE、1,162 个安装文件校验、实际安装卸载、用户数据保留，以及源码/冻结 Task Runner 的旧 ACL 修复全部通过。
- 两平台 163 项源码 provenance 逐文件相同。两平台各保留 2 条 vendor 正则转义警告，零测试错误/失败。完整索引见 [本版原生软件验收](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/RC3-VALIDATION.zh-CN.md)。

实际通过、跳过、警告和环境见各自 validation ZIP；历史 rc1/rc2 的结果不代替本版。Windows 真实受限 token/冻结 helper 检查不冒充人工 UAC 交互；Mac Terminal 协议模拟不冒充真实 sudo。相机 USB、驱动绑定、updater 写入、卡升级、冷启动和完整恢复仍待实际验收。

Mac 包采用 ad-hoc 签名、未 Apple 公证；Windows 包未 Authenticode 签名。内置 Sony 原始 2.01 DAT 和独立发布的自定义固件 2.30 均未因本次软件修复而改变。

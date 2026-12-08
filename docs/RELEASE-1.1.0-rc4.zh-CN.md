# A7CR Firmware Studio 1.1.0-rc4 · macOS + Windows

rc4 将用户提供的 Windows rc1 真机报告纳入可重复回归，并更新两个平台的软件包及说明。**boot_id 空读、UAC 后旧 jobs ACL 锁死和 DAT2/DAT3 时间字兼容三项运行时修复已在 rc3；rc4 新增 26 项共享引擎回归、6 项 Windows 描述符回归、准确报告重建与操作说明。** 针对报告的三个问题，未发现 rc3 修复后仍需改变设备行为的缺陷，没有放宽机型、版本、整分区哈希或原始回读条件。

根据报告的四字节变化重建出的完整 SHA 与报告一致。当前保留时间字段的目标为 145 个窗口 / 9,351,168 字节，比报告本地补丁的 146 个窗口 / 9,355,264 字节少一个 FAT 目录块；其余窗口一致，P1CHKSUM 仍最后写入。完整偏移、四个 SHA、根因和证据边界见 [rc4 真机报告核对](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/RC4-FIELD-REPORT.zh-CN.md)及 [报告原文](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/reports/windows-rc1-field-report.zh-CN.md)。

## 下载文件

本版的三个程序包为：

- `A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg`：macOS 14+、Apple Silicon。
- `A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe`：Windows 原生 x64 安装版。
- `A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-portable.zip`：Windows 原生 x64 完整便携版。

配套文件包括：

- `A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-source.zip`、`A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-source.zip`。
- `A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64-validation.zip`、`A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-validation.zip`。
- `MACOS-USAGE.zh-CN.txt`、`WINDOWS-USAGE.zh-CN.txt`。
- 统一 `SHA256SUMS.txt`，用于核对其余所有附件。

下载以本版 Release 实际附件为准。源码归档、验证记录和程序包应来自同一构建提交；不要混用旧版说明或校验清单。研究固件 `firmware-v2.30` 单独发布，软件版本 `1.1.0-rc4` 不表示机身固件版本改变。

## 更新与首次使用

先保存旧日志和备份，核对下载摘要。Mac 关闭旧 App 后安装完整 DMG；Windows 便携版完整解压到新目录，安装版用原卸载程序卸载旧版后安装到空目录。不要只替换主 EXE 或混用运行库。安装后运行“软件自检”，确认界面及引擎为 `1.1.0-rc4`。

Windows 旧 jobs 拒绝访问时，**用原用户普通方式启动 rc4**，从“说明与记录 → 修复旧任务目录权限”发起独立 UAC 修复。保留旧日志、备份及执行标记，不重放旧任务，也不把整个 App 换成另一个账号运行。该动作只修复本机权限，不连接相机。

用户报告当时已成功升级到 2.30，再次连接须先重新识别并建立新的只读备份任务，以实时版本为准。实时 2.30 下禁止重复“安装研究 updater”或“修正研究 updater”；两项仍要求 2.01。已知 pin 的读回、原厂 updater 恢复、官方 2.01 卡刷和完整恢复验收分别处理。

操作指南：[Windows 使用与详细驱动安装](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS.zh-CN.md)、[Mac 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/USAGE.zh-CN.txt)、[2.30 固件说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.30.zh-CN.md)、[Mac / Windows 通用 AI agent 提示词](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/AI-AGENT-PROMPT.zh-CN.md)。

## 验收记录与限制

两平台原生构建和发布按同一候选源码执行；具体构建提交、CI run、测试数量、跳过、警告及产物摘要以本版两个 validation ZIP 为准。[rc4 验收记录](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/RC4-VALIDATION.zh-CN.md)在构建时记录验收范围，并在 main 补充构建和发布完成后的实际索引。此说明不预填未发生的 CI 成功或软件审批结论。

报告精确重建和新会话/写入回归使用模拟相机；Windows 描述符回归也不实际安装驱动。原生 ACL/token 与冻结程序检查、Mac Terminal 协议检查各有边界。用户本地修补 rc1 的硬件结果不能当作 rc4 安装包已完成真机验收；本轮没有新增相机刷写、物理冷启动或完整恢复结论。

Mac 包为 ad-hoc 签名、未 Apple 公证；Windows 包未 Authenticode 签名。内置 Sony 原始 2.01 DAT 与独立发布的研究固件 2.30 未因本轮软件更新而改变。

首轮 Mac 原生包的 DAT 稳定性检查曾阻止发布；原始证据不足以区分身份检查与最终内容复读。本版另增加三项回归及两平台共用的 file_stability 诊断，保留全部严格判断，并要求同一更新源码重新通过两平台验收。首轮失败及后续结果见上述 rc4 验收记录。

最终发布候选固定为 `5597eb186095e1cebbdc67838d828fa598219599`，来自 [run 48046949260](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48046949260)，三位智能体已独立验收：Mac 290 passed / 12 skipped，Windows 301 passed / 1 skipped；两边各 105 subtests passed、2 条 vendor 警告，无失败/错误。Mac 实际包含 114 个 arm64 Mach-O、227 项清单，Windows 132 个 AMD64 PE、1,171 文件安装卸载通过。两平台 174 项源树完全一致，包内官方 DAT 的最终身份和完整 SHA/EOF 复读均通过。首轮 Mac 失败原因仍未确定，原证据与后续通过结果一并保留，不以第二轮成功反推原因。

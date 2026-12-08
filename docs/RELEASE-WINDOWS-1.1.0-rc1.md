# A7CR Firmware Studio 1.1.0-rc1 · Windows

Windows x64 桌面版支持 A7CR 研究 DAT 校验、已审阅 updater 的安装/修正、原厂 updater 恢复、Sony 2.01 升级卡准备和分阶段回读。提供中文界面、可见 UAC 一次性设备任务、WinUSB 驱动诊断及独立服务身份驱动准备入口。

## 下载与使用

- `A7CR-Firmware-Studio-1.1.0-rc1-Windows-x64-Setup.exe`：当前用户安装程序。
- `A7CR-Firmware-Studio-1.1.0-rc1-Windows-x64-portable.zip`：完整解压后运行的便携版。
- `...-source.zip`：源码及构建大资产，不包含研究私钥或机身备份。
- `...-validation.zip`：本次构建、原生进程、安装卸载及冻结程序验收记录。
- `WINDOWS-USAGE.zh-CN.txt` 与 `SHA256SUMS.txt`：使用/驱动说明和附件校验和。

安装程序与便携包均内置 Sony 原始 2.01 DAT 和运行时，无需另装 Python。先核对校验和，再启动“软件自检”。正常相机与 `054C:0336` 服务身份分别安装 WinUSB，详细步骤见 [Windows 使用及驱动说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS.zh-CN.md)。本候选版未进行 Authenticode 签名。

## 验证范围

验证在 Windows 11 ARM64 的 x64 兼容层和 GitHub Actions 的 Windows x64 环境分别执行。Release 的 validation ZIP 记录发布构建的 `environment.json`、`tests.stdout.txt` 和各项 JSON；本地 Windows 11、实际 UAC 与高 DPI 补充验收见 [Windows 软件验收记录](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS-VALIDATION.zh-CN.md)。应用的 EXE、DLL 与 PYD 逐个检查为 AMD64；安装器自身可使用兼容的 32 位启动程序。

测试包括 DAT 签名与全部加密块、Windows 互斥锁/ACL/重解析点、一次性请求与重放拒绝、实际冻结的引擎/GUI/任务程序、官方 DAT 校验、GUI 初始门禁、安装文件哈希一致性、拒绝覆盖非空安装目录，以及卸载后保留任务备份和用户新增文件。中文路径与输出编码也纳入检查。

本次修复了 NTFS 上不同文件查询 API 的时间戳语义差异：通过一致的句柄查询核对文件身份与变化，继续保留设备号、文件号、大小、修改时间及变更时间检查；结束时从新句柄流式复读完整 SHA-256，覆盖元数据尚未更新的原地改写。同时隔离 PowerShell 7 传入的模块路径，并通过 `.gitattributes` 保持已固定哈希资产的原始字节。

**按用户安排，尚未连接相机进行本版验收。** 驱动与实际机身配合、USB 服务接管、updater 写入、读卡器实卡复制、相机菜单升级、冷启动和完整恢复验收均待执行。通过 1,050 个普通文件的核对也不代表所有分区、设置或校准数据已恢复为原厂。

macOS 已发布包仍位于 [v1.0.0-rc1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.0.0-rc1)。

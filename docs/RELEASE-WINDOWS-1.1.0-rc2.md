# A7CR Firmware Studio 1.1.0-rc2 · Windows

修复 Windows `v1.1.0-rc1` 在已读取机身版本标记后，因可选 `boot_id` 诊断内容不可用而提前结束设备任务的问题。用户提供的截图显示流程停在“相机启动标识格式不符”；本版把启动标识与必要的机身及 updater 校验分别处理。

## 修复范围

相机的普通文件读取接口不保证能够返回 `/proc/sys/kernel/random/boot_id` 这类虚拟文件的内容。启动标识用于诊断日志，不应仅因内容为空就阻止后续 updater 读取和备份。修复版会如实记录诊断字段不可用，不生成假的 UUID；真实 USB 通信或协议错误仍会停止任务。

不可用时，任务记录为 `source_boot_id: null`、`source_boot_id_status: "unavailable"`，并通过 `source_boot_id_reason` 区分 `empty`、`missing`、`non_ascii` 或 `invalid_uuid`。合法 UUID 仍会保存。启动标识始终是诊断信息，冷启动结果仍需单独验收。

实时机型、目标序列号绑定、两字节版本标记、已审阅 updater 的精确 SHA-256、变化窗口、备份及完整回读检查继续执行。新版没有增加自动重试、放宽 updater 白名单或扩大设备写入范围。

同时修复 Windows 安装器对 `firmware` 同名目录的递归排除：安装/卸载改为精确文件清单，完整纳入 `docs/firmware/2.30/validation.json` 等嵌套文档；只有根目录的 Sony 官方 DAT 单独以不压缩方式打包。安装后继续按完整清单逐文件核对，不减少检查项。

## 下载及从 rc1 更新

- `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-Setup.exe`：当前用户安装程序。
- `A7CR-Firmware-Studio-1.1.0-rc2-Windows-x64-portable.zip`：完整解压后运行的便携版。
- `...-source.zip`：本次源码和已校验构建资产。
- `...-validation.zip`：实际 Windows 构建、测试、冻结程序及安装卸载证据。
- `WINDOWS-USAGE.zh-CN.txt`、`SHA256SUMS.txt`：使用/驱动说明和各附件哈希。

1. 先保留 rc1 的失败任务目录与备份，确认旧设备任务已经结束，再关闭旧 App。不要重新执行结果不明的写入任务。
2. 下载 rc2 后核对本 Release 的 `SHA256SUMS.txt`。便携版解压到新的空目录，不覆盖旧版本；安装版先卸载旧 App，再安装到新的空目录，非空目标目录仍会被拒绝。卸载保留用户任务日志与备份。
3. 启动后确认界面版本为 **1.1.0-rc2**，先运行“软件自检”。运行原来的 rc1 EXE 不会自动获得本修复。
4. 真机验收时重新确认当前机身、驱动和 USB 状态；针对本问题先验证“读取并备份”，保存新任务结果、完整 updater 哈希和两份备份核对结果，再决定后续维护步骤。

两个相机 USB 身份分别准备 WinUSB 的要求不变，详见 [Windows 使用及详细驱动说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS.zh-CN.md)。安装包仍内置 Sony 原始 2.01 DAT 和运行时，无需另装 Python；本候选版未进行 Authenticode 签名。

## 验证状态

本次修复的回归测试和实际 Windows x64 CI 结果在构建执行后记录；发布流程要求源码测试、实际冻结程序验收、安装/核验/卸载以及最终验收汇总全部成功，随后才创建此 Release。具体通过、失败、跳过及运行环境应以本版 validation ZIP 的记录为准，不能沿用 rc1 的测试数字。

用户的截图提供了 rc1 的问题线索，不代表本 rc2 已在该机身完成升级或恢复。**修复版真机读取备份、updater 写入、卡升级、冷启动和完整恢复仍需实际验收。**

macOS 的既有发布基线仍为 [v1.0.0-rc1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.0.0-rc1)，该历史安装包不包含本次 boot_id 修复。修复已进入共享源码，本次重新打包的是 Windows。自定义固件 [2.30](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30) 是独立 DAT 发布，其文件和固件版本不随本次 Windows 软件修复改变。

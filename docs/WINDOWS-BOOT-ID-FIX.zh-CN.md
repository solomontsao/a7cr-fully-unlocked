# Windows 1.1.0-rc2：boot_id 空读修复与复验

> 本文保留 Windows rc2 的历史行为与验收。当前 Mac / Windows 统一版本为 rc4，新增权限与 FAT 时间字兼容，最新步骤见 [rc4 真机报告核对](RC4-FIELD-REPORT.zh-CN.md)。

## 问题与修复范围

用户报告 Windows 1.1.0-rc1 已进入服务模式并读取 2.01 版本标记后，任务报“相机启动标识格式不符”。源码检查发现，设备流程随后通过 Sony 普通文件服务读取 `/proc/sys/kernel/random/boot_id`，并强制要求返回 UUID；如果文件服务成功返回空内容，程序就在读取 updater 分区前终止。

`source_boot_id` 仅用于事务日志，没有参与机型、序列号、版本、updater 白名单或回读校验。原来的模拟相机始终返回一个正常 UUID，未覆盖成功响应但内容为空的情况。用户截图提出 procfs 的文件大小语义导致空读；本次修复依据可复现的空响应处理错误，不将机内服务的具体实现解释写成已经真机证实的结果。

**[下载 Windows 1.1.0-rc2](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc2)**。本版将 boot_id 作为可选诊断处理：

| 读取结果 | rc2 行为 |
|---|---|
| 有效 UUID | 保留 UUID，记录 `source_boot_id_status=available` |
| 明确缺失或成功返回空内容 | 记录 `source_boot_id=null`、`status=unavailable` 和原因，继续原有 updater 读取与检查 |
| 成功返回非 ASCII 或无效 UUID 内容 | 记录诊断不可用，继续原有检查，不生成替代 UUID |
| USB 超时、错误状态、短包或其他协议错误 | 继续失败停止；不会将通信异常改成可选诊断或自动重试 |

日志字段全名为 `source_boot_id`、`source_boot_id_status`、`source_boot_id_reason`；原因包括 `missing`、`empty`、`non_ascii`、`invalid_uuid`。字段不可用不表示冷启动已完成；`updater_boot_verified` 与硬件验收状态不会因此自动变成成功。

机型与目标身份绑定、两种序列号、dat4 格式及动作对应版本条件、updater 精确白名单、两份备份、写入前状态复核、整分区回读，以及任务不自动重放的逻辑继续执行。`optional=True` 只允许文件服务明确的缺失状态；其他服务错误仍失败。

## 从 rc1 换到 rc2

1. 保留 rc1 的任务日志与备份。确认原任务进程已经结束，不在同一个未完成任务上再次点击写入。
2. 从 rc2 Release 下载便携 ZIP 或 Setup、`SHA256SUMS.txt` 和说明，先核对哈希。**便携版推荐完整解压到新的目录**，避免混用 rc1 的引擎和运行库；不要只替换主 EXE。
3. 使用安装版时，先通过原卸载程序卸载旧版，再安装 rc2。安装器继续拒绝非空目标目录；先卸载可避免多个安装目录共用同一卸载注册项。不要通过覆盖目录等方式绕过保护。卸载保留任务备份和用户新增文件，仍应提前另存一份备份。
4. 启动新目录中的应用并运行“软件自检”，确认应用/引擎版本为 **1.1.0-rc2**。仅校验包与 DAT 时无需连接相机或改变驱动。
5. 此修复不要求重新安装已有正常工作的 WinUSB。若出现新的驱动错误，依据 [Windows 双身份驱动说明](WINDOWS.zh-CN.md)检查实际设备，不因 boot_id 错误反复替换驱动。

## 连接相机后的第一次复验

本节是用户准备好相机后执行的验收步骤，不表示发布构建已经完成这些动作。

1. 保存旧任务的 `result.json` 和实时日志，确认旧任务已结束。按机身与任务状态恢复到正常连接，重新观察到 ILCE-7CR 大容量存储身份后再创建新任务；不要在未知写入状态下直接断电或重试。
2. 使用 rc2 重新“识别相机”，核对唯一目标、电量与实时身份，然后只执行一次 **“读取并备份”**。该动作不写 updater 分区或 dat4；底层仍需服务认证和临时读取 worker。
3. 正常情况下，即使日志显示 `source_boot_id=null` / `unavailable`，也应继续到 updater 读取。确认任务实际达到 `READBACK_COMPLETE`，并检查 `backup_verified=true`、两份备份、实际版本及 `updater_kind`，不能只凭错误消息消失宣布通过。
4. 完整 updater 备份每份应为 **25,100,288 字节**。两份 SHA-256 应相同；原厂应匹配 `273817df8362f94add8606b1cbc84afa8dcd46ad4ad7eb5b82ca027b54548b01`，指定研究 pin 应匹配 `266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3`。未知内容可以保存备份，但不能当作已审阅的写入来源。
5. 将备份另存到其他介质，保存这次的新任务结果，再决定后续安装 updater、升级或恢复验收。读取备份成功不等于卡升级、冷启动或完整原厂恢复完成。

如果仍失败，保留具体失败阶段、`engine.log`、`engine-stdout.json`、`result.json` 和 `exit-code.txt`；不要修改报告使其通过，也不要自动重放旧任务。任务目录为 `%LOCALAPPDATA%\A7CR Firmware Studio\jobs`。

## 验证证据与平台范围

原版与修复版的同输入离线对照见 [boot-id-baseline-comparison.json](validation/windows-rc2/boot-id-baseline-comparison.json)。该证据通过生产文件适配器接收模拟 Senser 响应，宿主为 macOS，不是相机抓包。

源码回归覆盖有效 UUID、空读、缺失、畸形内容以及通信错误，另行检查关键身份/版本/updater 校验仍能拒绝错误输入。发布流程在 Windows x64 runner 上执行完整测试、实际冻结 EXE 检查、官方 DAT 校验、安装/卸载及文件哈希验收，全部成功后才生成 Release。实际结果与构建提交见 rc2 的 validation ZIP；不要把旧 rc1 的测试数字当作本次通过结果。

2026-12-08 发布验收已完成：[原生 CI](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48028565529) 为 **126 passed、1 skipped、105 subtests passed**，保留 2 项既有警告；安装后 **1,158 个文件**逐一核验，实际安装／卸载通过。固定提交、附件 SHA-256 与检查范围见 [rc2 验收记录](WINDOWS-RC2-VALIDATION.zh-CN.md)。

本次重新打包的是 **Windows x64 1.1.0-rc2**。修复也进入共享引擎源码；历史 **macOS 1.0.0-rc1 安装包不包含本次改动**，不能仅因 main 已更新就视为旧包已经修复。固件 2.30 的 DAT 与本次软件版本分别编号。

本次未进行相机 USB、updater 写入、存储卡复制或冷启动验收。用户截图中的 rc1 问题报告、离线回归、Windows 软件验收和后续真机结果分别记录。

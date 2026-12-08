# BIN Studio 1.0.0-rc1 双平台验收

本次独立 BIN 制作工具的固定源码为 `be225447aaac3f65b7be0dbc9c1cf739a5b0644d`。2026-12-09 完成 [原生构建 run 48160202614](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48160202614)，macOS 与 Windows job 均为 `success`。发布流程使用这一次运行的原始附件，核对摘要后发布，不另行重建。

已公开 [BIN Studio 1.0.0-rc1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.0.0-rc1)，release ID 为 `474338052`。九个公开资产的大小、SHA256 和上传状态均与本地完整发布预演一致；旧固件 2.51 和 Firmware Studio rc4 的标签、release ID 与资产身份保持不变。[最终公开流程 run 48164127627](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48164127627) 成功，服务器回执见 [finalization-receipt.json](native/finalization-receipt.json)。

## 实际验证范围

| 检查 | macOS | Windows |
| --- | --- | --- |
| 原生环境 | macOS 15、Apple Silicon arm64 | Windows Server 2022、x64 |
| 实际 pytest / JUnit | 179 通过，0 失败、错误或跳过 | 179 通过，0 失败、错误或跳过 |
| 冻结程序 GUI | Cocoa 窗口实际执行十项检查 | Windows 窗口实际执行十项检查；安装后另执行同样十项 |
| 中文路径、独立运行 | 清除 Python/Qt 注入环境，空工作目录启动；正常退出 0 | 同左，便携与安装后程序均通过 |
| 拒绝覆盖自测证据 | 已有目录退出 2，原文件保留 | 便携与安装后程序均通过 |
| 原生运行库 | 213 个 Mach-O 均为 arm64 | 218 个 EXE/DLL/PYD 均为 AMD64 |
| 发行容器 | DMG 校验、只读挂载与 App 逐文件核对 | ZIP 与测试对象逐文件核对；安装 408 个文件与便携包逐字节一致 |
| 安装与卸载 | DMG 内容、ad-hoc 签名通过 | 非空目录及已注册安装拒绝；真实卸载删除程序/注册表/快捷方式，保留用户自建文件 |
| 来源 | 67 份分发源码与固定 Git blob 一致 | 同左，两端源码清单一致 |

源测试包含 CUBE/DCP 解析与数值转换、非法输入、项目事务和原子导出、六槽与四视图图标、强度基表、真实 GUI 工作线程、取消/失败保留、中文路径与 CP1252 子进程，以及打包和发布检查。179 是每个平台实际执行的测试数，不把两个平台的重复执行描述成 358 个不同测试。

Mac 应用为 ad-hoc 签名，未作 Apple Developer ID 签名或公证。Windows 实际 EXE 和 Setup 版本资源均为 `1.0.0-rc1`，真实 Authenticode 检查均为 `NotSigned`、无签名证书。安装器为当前用户安装，GUI 与运行库为 x64；NSIS 安装引导器自身允许使用 x86 stub。

Windows CI 账户是 GitHub runner 管理员账户，不能把这次结果冒称所有 Windows 10/11 普通账户、企业策略或 SmartScreen 情况均已验收。软件没有相机 I/O、驱动安装或自动提权功能。

## 产物与固件兼容证据

Mac、Windows 便携程序、Windows 安装后程序的实际导出均为 v7、六槽、24 图、136,026 字节，整文件 SHA256 相同：

```text
b0514bffa5c7ee73741c08b60795d1dba10e2261f93218db5835bd9784f8ca2c
```

每份保存项目重开后逐字节还原对应 BIN。独立转换审查还从实际自测 CUBE/DCP 重新拟合，核对色表、报告与未修改槽位；历史固定上游数值比对另见 [转换审查](CONVERSION-AGENT-REVIEW.zh-CN.md)。

跨平台相同的是最终 BIN，不要求项目 JSON 或全部诊断字段字节相同。自测生成的 CUBE 在 Mac 为 LF、Windows 为 CRLF，来源文件长度与 SHA256 因此不同，归一换行后内容一致。拟合误差数值存在浮点尾数差；DCP 的模型裁切边界计数分别为 59 / 13083 与 61 / 13083，质量警告和最终色表不变。此边界计数差不能被笼统称作所有统计量都在同一个极小容差内。详细比较保存在转换智能体正式记录中。

上述 BIN 与先前执行实际 2.51 ARM64 worker 指令的输入逐字节相同，绑定记录见 [worker-binding.json](native/worker-binding.json)。[原 worker 回放](WORKER-REPLAY.zh-CN.md)覆盖 v7 加载、重复模型冷启动、v6 加载、返回 v7，以及名称、图像、色表、只读恢复和无事务残件。这是固件指令的模拟环境证据，不是相机运行、菜单缓存、真实 SD 时序、实拍颜色或断电恢复验收。本次没有刷写相机。

## 多智能体独立验收

三份正式记录都绑定同一 source commit、run ID、两份原始 artifact 的 ID / 名称 / SHA256：

- [转换智能体](native/conversion.json)：源码和模型来源、实际转换、BIN 与项目、跨平台字节一致性。
- [桌面智能体](native/desktop.json)：真实 GUI 结果、截图目视、正常退出与拒绝覆盖、项目和导出。
- [交付智能体](native/delivery.json)：容器和摘要、原生二进制身份、Mac 下载 DMG 的本机只读复验、Windows 安装和卸载证据。

主智能体另对两个原始 artifact 执行完整发布门禁，核对外层下载摘要、内层 SHA256 清单、JUnit、来源和实际输出。发布程序将完整审查记录写入 `PUBLICATION.json`，再对比 GitHub 服务端资产摘要和既有固件/软件发布身份。

## 本轮发现并修复的问题

此前失败或被替代的构建不计入发布通过结果：

1. 首轮 YAML 中含冒号的命令需要块标量；修复后 workflow 可正常创建两个原生 job。
2. 原生 Windows 揭示两个测试夹具的平台差异：ZIP 写入器先归一化反斜杠，以及 Windows 路径排序差异。修正夹具而保留非法路径拒绝和卸载目标检查。
3. 真实 Windows 冻结程序在十项 GUI 检查结束后，因 CP1252 stdout 无法编码中文路径而异常。标准输出 JSON 改为 ASCII 转义，磁盘 JSON 保持 UTF-8，新增实际 CP1252 子进程回归；最终两个 Windows GUI 运行都正常退出 0。详见 [代码页修复证据](GUI-SELFTEST-STDOUT-FIX.zh-CN.md)。
4. 已有自测目录在 Qt 创建前返回明确退出码 2；安装器枚举非空目录前清理 NSIS 错误标志，原目录拒绝行为在最终安装流程实测通过。
5. 原 Windows 签名检查脚本自动加载 `Microsoft.PowerShell.Security` 失败。失败日志没有记录内部 Import-Module 异常，不能断言单一底层原因。修复固定系统 Windows PowerShell、清理继承模块搜索路径、显式导入系统模块并设置仅子进程执行策略。最终 EXE/Setup 都在真实 PowerShell `5.1.20348.5773` 下完成检查，模块路径及策略有日志记录；没有跳过或伪造签名检查，也不更改用户持久执行策略。

6. 首次发布合并检查在 [run 48159225169](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48159225169) 拒绝了同名使用说明附件：Windows 默认 CRLF、Mac LF，归一换行后文字完全相同。失败发生在创建 tag/release 之前。构建器已显式输出统一 UTF-8/LF；回归测试模拟两种宿主默认换行，并确认移除修复会失败。新双平台包重新完成原生测试与签收；实际说明均为 9188 字节、SHA256 `f1746dc1f1e9d6c2925c0a81dd4b4d695825bc4c7695c348ebc3f8db4a8f264b`。严格发布字节门禁保持不变。

7. [后续上传 run 48161849542](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48161849542) 已完成九个附件上传，但按标签读取草稿返回 404。改由新增的独立公开工具按 release ID 读取草稿，核验真实小型 `PUBLICATION.json`、全部资产身份、源标签、原生成功构建与三份审查，再只修改草稿公开状态。其 15 项针对性测试与独立 [桌面智能体审查](native/finalizer-desktop-review.json) 通过；CI 实时核验及公开后的双路检查成功。这个修复没有重建 App、移动标签或替换附件。回执明确区分 App 源码提交与公开工具提交，不能把失败的上传协调 run 算作成功运行。

用户下载与操作见 [完整使用说明](../../BIN-STUDIO.zh-CN.md)，软件转换能力边界见 [转换范围与误差](../../BIN-STUDIO-LIMITATIONS.zh-CN.md)。真机加载、全部视图、重复冷启动及实拍色彩验收仍等待用户连接相机。

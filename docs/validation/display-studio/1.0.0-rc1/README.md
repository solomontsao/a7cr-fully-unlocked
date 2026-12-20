# Display Studio 1.0.0-rc1 软件验收

本次验收覆盖独立的 **macOS 15+ Apple Silicon / Windows x64 离线研究应用**，包括工程、相对预览、色卡、测量、固定 CP/AP 身份核验、CP 候选生成和完整文件还原。**机身写入尚未接入，真机显示、安装及恢复验收待完成；不承诺适用所有 2.01 及以上固件。**

应用源提交为 `d13b4b43f1bb387e463741797fa1efdc4f8f9fb4`，对应 [原生构建 49585116285](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49585116285)。构建于 2026-12-15 UTC，最终审阅继续于 2026-12-20 UTC。发布使用该次构建中已审阅的原始包，不重新编译应用。

[发布流程 50557889154](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/50557889154)已完成。公开研究预发布包含 10 个附件，逐项大小和 SHA-256 与审阅包一致，标签指向上述源提交；[发布回执](published-assets.json)保存实际附件身份。发布器也核对了既有发布、标签和附件没有被本次操作改变。完整发布审查收据随发布页的 `PUBLICATION.json` 提供。

## 实际运行与检查

| 项目 | macOS 原生构建 | Windows 原生构建 |
|---|---|---|
| 实际系统 | macOS 15.8.3 / arm64 | Windows Server 2022 / AMD64 |
| 运行库 | Python 3.12.10，Qt / PySide / Shiboken 6.10.2 | Python 3.12.10，Qt / PySide / Shiboken 6.10.2 |
| 普通源码测试 | 220，失败/错误/跳过均为 0 | 220，失败/错误/跳过均为 0 |
| 固定 2.70 消费者审计 | 4，失败/错误/跳过均为 0 | 4，失败/错误/跳过均为 0 |
| 固定 2.70 指令回放与负控 | 62，失败/错误/跳过均为 0 | 62，失败/错误/跳过均为 0 |
| 冻结应用 | 13 项普通 GUI + 12 项候选/恢复检查 | 13 项普通 GUI + 12 项候选/恢复检查；安装后再执行 |
| 分发实物 | DMG 只读挂载、402 项 App 清单、121 个 Mach-O | portable 全文件、131 个 AMD64 PE、实际 Setup 安装和卸载 |

以上 JUnit 数量按实际唯一 testcase 核对。2.53 的离线研究证据与这次限定 2.70 的 CI 分开记录；被筛选排除的其他研究用例不计入通过数量。Windows Setup 自身使用 NSIS 的 x86 引导程序，实际被安装的 App 和原生运行库为 x64。

Mac 的全部实际 Mach-O 最低部署版本均不高于 15.0，App 声明亦为 15.0。Mac 采用临时签名、未做 Apple 公证；Windows 未做 Authenticode 签名。安装器核对非空目录与既有安装保护，卸载核对用户新增文件保留及注册表/快捷方式清理。

## 跨平台一致性的准确范围

- 两包来自相同的 110 项源码文件集合，逐项 Git blob 和文件摘要一致。
- 两边固定输入的 CP/AP 全文件一致。`fixtures.json` 的 JSON 内容一致，但 Windows 的 CRLF 与 Mac 的 LF 编码不同，不能称其原始字节相同。
- 同一 GUI 工程产生的候选 CP、还原记录、候选报告和完整还原 CP 逐字节一致；还原 CP 全文件等于原始输入。Windows 安装后的结果再次对应相同文件。
- 60 幅色卡图像解码后的全部 RGB 像素一致。ICC 的平台标记 `APPL` / `MSFT` 及对应 profile ID 不同，导致 ICC、带该配置的图像和清单的编码摘要不同；不能把所有色卡原始文件称为跨平台字节相同。
- 测量报告由原始 CSV 独立重算，固定工程上下文精确相同；浮点数按 `rel_tol=1e-12`、`abs_tol=1e-10` 比较。报告 JSON 不保证编码字节相同。

## Windows 宿主模拟器诊断

Windows 的两组研究回放保留 **98 条** `Windows fatal exception: access violation` 文本：`consumer-audit.stderr.txt` 为 1 条，`consumer-replay.stderr.txt` 为 97 条。它们的实际 Python 栈顶均在 `unicorn.py:831` 的 `mem_map`：前者来自 boot/MMU 测试的初始映射，后者来自 `ConsumerReplay` 构造时的模拟 RAM 映射。当前文本没有显示这些诊断发生在显示消费者的指令执行阶段。

两组测试进程实际退出码均为 0，4 + 62 个唯一用例及相关断言完整通过。**这些事实不能证明全部 C 层异常的底层原因**；现有日志未提供足够的原生异常地址与模块信息，不能将历史 SEH 解释当作本次所有诊断已归因的证明，也不将整体 CI 写为“零诊断”。原始 stderr 随 Windows validation ZIP 完整保留。

实际分发 App 的 PYZ 和二进制清单不包含 Unicorn / Capstone。Windows portable 与已安装 App 的四次普通/原生 GUI 自检 stderr 均为 0 字节；该模拟器用于构建侧研究回放。当前发布验收限定在离线研究应用及已观察到的文件结果，不将宿主回放或本地文件还原转换为相机已生效、无风险或机身恢复成功的结论。

## 独立审阅与机身写入

三份审阅记录绑定相同源提交、CI run、原始 artifact ID 与 SHA-256：[格式与分发](reviews/format-review.json)、[消费者与诊断](reviews/runtime-review.json)、[原生应用与安装](reviews/studio-review.json)。补充检查记录保留在同目录；[98 条诊断逐项记录](reviews/runtime-windows-diagnostics.json)保存原始块摘要及对应源码栈，发布收据 `PUBLICATION.json` 同时保存三份最终审阅内容。

[官方写入接口核查](OFFICIAL-WRITE-INTERFACE.zh-CN.md)记录了目前可公开核验的依据和局限。要继续机身写入，需要明确支持 ILCE-7CR 的官方维修 SDK 或接口资料，核对参数定义、版本组合、读回及恢复契约。用户手册中的亮度、EVF 色温、Gamma 显示辅助或视频 Display LUT 不能直接当作任意全局后屏校准表写入接口。

[使用说明](../../../DISPLAY-STUDIO.zh-CN.md) · [显示消费者适配证据](../../../DISPLAY-STUDIO-RUNTIME.zh-CN.md) · [发布页](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/display-studio-v1.0.0-rc1)

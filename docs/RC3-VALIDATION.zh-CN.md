# 1.1.0-rc3：Mac / Windows 原生软件验收记录

> 历史记录：以下材料范围对应 rc3 发布时。后续已收到含准确四字节偏移、完整 SHA 和用户真机结果的报告；更新核对见 [rc4 真机报告分析](RC4-FIELD-REPORT.zh-CN.md)。旧版发布产物和当时验收记录不改写为新版真机结果。

本记录绑定同一源码提交 `c68d3f144f46583635397c954f35381945c522c6` 和 [原生 CI run 48039718330](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48039718330)。两个原生任务均为 completed / success。它是构建后补充的证据索引，不把后续 main 文档提交冒充安装包源码。

## 本版实际结果

| 项目 | macOS Apple Silicon | Windows 原生 x64 |
|---|---|---|
| 原生环境 | macOS 15.8.2 / arm64 | Windows Server 2022 / AMD64 |
| CPython | 3.12.10 | 3.12.10 |
| 源码测试 | 255 passed、12 skipped | 266 passed、1 skipped |
| 子测试 | 105 passed | 105 passed |
| 错误 / 失败 | 0 / 0 | 0 / 0 |
| 包清单 | 218 项；114 个 arm64 Mach-O 路径 | 1,162 个文件；132 个 AMD64 PE 文件 |
| 平台专项 | 15 项 Terminal 协议；实际引擎、DAT、GUI、签名与 DMG 挂载比对 | 5 项实际冻结程序检查；源码及冻结 helper 权限恢复；安装、卸载与数据保留 |

两平台各有 2 条 vendor 正则字符串转义 SyntaxWarning，保留在原始输出中，没有删掉警告或跳过失败检查。Mac 的 12 个跳过均为 Windows 原生 API 项；Windows 的 1 个跳过是 POSIX sudo 所有权测试。Windows 的 8.3 短路径、硬链接、junction、进程 token 绑定和 ACL 不向既有子项传播等原生用例实际执行并通过。

## 三项问题与验证边界

- **boot_id**：成功空响应、明确缺失和不可解析内容仅作为诊断不可用；USB/协议错误继续停止。两平台使用相同共享引擎和回归测试。
- **Windows jobs ACL**：真实受限 token 重现 BA-only 旧目录不可读；源码 helper 和发布用 Task Runner 都恢复访问，保留旧日志、备份和一次性标记，并完成新的普通用户任务。两条路径均拒绝错误发起进程、外部硬链接和 junction；拒绝前后根 ACL、外部 ACL 与文件字节不变。旧设备任务及旧修复请求不能重放。8.3 临时路径与展开后的长路径实际指向同一目录，冻结程序正常完成任务。
- **DAT2/DAT3**：只兼容四个有效 16 位创建/写入时间字段，共 8 个固定位置；其余 25,100,280 字节规范化后仍须命中既有完整镜像 SHA。原始双备份、写前比较、具体目标摘要和最终原始整分区回读没有放宽。[对照 JSON](validation/rc3/updater-comparison.json) 为合成样例；用户报告的那次四字节实际 diff 尚未提供，不能称已核对该机身原始 dump。

具体修复范围、原用户启动方式、旧目录修复入口与首次读取步骤见 [三项修复与复验](RC3-FIXES.zh-CN.md)。

## 实际安装包检查

Mac 的冻结引擎自检、内置 Sony 2.01 DAT 完整校验、缺失 DAT 拒绝、Swift GUI（4 页签 / 19 按钮）、Mach-O 和依赖检查、严格 ad-hoc 签名、DMG 校验、只读挂载后的全部文件/链接比对均通过。Terminal 协议从实际 Swift 源码生成，但 sudo 与相机引擎使用明确测试替身。CI 的 Python.framework 布局与本机 Python 3.12.15 standalone 独立构建不同，因此文件数量与二进制哈希不同；不把本机包当作本次发布附件。

Windows 安装后核对全部 1,162 个文件的大小和 SHA，并运行安装后的引擎自检；重复安装到非空目录被拒绝。卸载后应用文件、原卸载程序、两处注册表记录及三个快捷方式全部消失，用户新增文本和合成备份 SHA 不变。验证器采用 [NSIS 官方复制卸载程序及 `_?=` 协议](https://nsis.sourceforge.io/Docs/AppendixD.html#D.1)，核对复制件字节后等待真实卸载进程，避免把启动器提前退出当作卸载结束；没有手工删除注册表来制造成功。

Mac 为 ad-hoc 签名、未 Apple 公证；Windows 未 Authenticode 签名。报告明确记录 `camera_io=false`、`hardware_acceptance=pending`。Windows 的真实受限 token/API 测试不代表已人工操作真实或跨账号 UAC 对话框；Mac Terminal 替身测试不代表实际 sudo。相机 USB、驱动绑定、updater 写入、卡升级、冷启动及完整原厂恢复仍待真机验收。

## 来源和附件

两个 validation 的 provenance 均覆盖 **160 个候选 Git 文件 + 3 个固定资产 = 163 项**，两份源树逐文件 SHA 完全相同；对应 Git blob 与候选提交逐项一致。

| 原生 CI 附件 | Artifact ID | 外层 ZIP SHA-256 |
|---|---:|---|
| Windows distribution | 16158782321 | `2497da56244a06d340e19a819172c65f364234f007e02fa40d64492ae0b3b301` |
| Windows validation | 16158341914 | `06843297b580b8050cb7d9a14c57e60b69b6025431d4747bde366a9aac2ea6d6` |
| macOS distribution | 16157113267 | `559517c62920657e1e7cc1ad3b0e594b80e6e94dead73a62c6aa2f0c0fc12aff` |
| macOS validation | 16157103243 | `87841cfc000e703934deaf2d438f344ad34b07ac66bd95ee52c183dbef7e4a32` |

这些是 GitHub Actions 外层 ZIP 的摘要，不是 Release 内每个安装包的摘要。发布流程消费固定 artifact ID / digest，重新核对原生结果、完整源码归档和来源后，创建新 tag 并上传既有产物；最终下载文件以同版 Release 的 `SHA256SUMS.txt` 和资产 digest 为准。

原始环境、JUnit、进程回执、平台专项结果、包清单及 provenance 随 [v1.1.0-rc3 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc3) 的两个 validation ZIP 保存。

## 发布后核对

[发布 run 48041214363](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48041214363) 已成功完成；Release 为非草稿 Pre-release，共 10 个附件。`v1.1.0-rc3` 的实际 Git ref 指向上述 `c68d3f1…` 构建提交，未使用 Release 的 `target_commitish` 文本代替标签核验。

发布流程对两份固定 CI distribution ZIP 重新下载、验摘要并检查全部载荷，核对完整 source ZIP 与 Git blob/provenance 一致后上传。上传后全部 10 项附件的大小、SHA-256、uploaded 状态与发布前回执逐项相同。[最终附件清单](validation/rc3/published-assets.json) 保留固定值；[通用 AI agent 提示词](AI-AGENT-PROMPT.zh-CN.md) 已补齐固定提交、构建记录、下载文件大小和 SHA。

另从公开 Release 下载两个 validation ZIP、两份中文说明和统一 `SHA256SUMS.txt`，重新计算原始文件大小与 SHA。公开 Mac / Windows 验证包中的 76 / 86 个文件逐字节等于三方审阅的原生 CI 证据；说明文件与对应源码文档相同，统一清单与全部 9 个其他附件的发布摘要一致。

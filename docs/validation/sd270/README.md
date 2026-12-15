# 2.70 软件与发布证据索引

[完整验收说明](../../FIRMWARE-2.70-VALIDATION.zh-CN.md) · [使用说明](../../FIRMWARE-2.70.zh-CN.md) · [真机待执行计划](../../FIRMWARE-2.70-ACCEPTANCE.zh-CN.md)

固件原生源码固定为 `791230c66b49ce367d17fa63d20a3cf08250e249`。Mac、Windows 常规和 Windows 独立对照均通过同一组 1422 项唯一测试，57 模块、零失败/错误/跳过，组件机器码和完整映像相同。工件 ID、原始 ZIP 摘要及运行身份见 [native-build-inputs.json](native-build-inputs.json)。原始 XML、stdout/stderr、verification、布局与组件报告保留在固件 Release 的 `VALIDATION.zip`，不从中删除 Windows 的 1990 条诊断。

## 三份独立审阅

- [格式、数字配方、源码与字节保真](format-firmware-native-791.json)
- [CP/AP 消费、事务、完整成品与恢复](runtime-firmware-native-791.json)
- [制作工具配合、实际原生工件与独立复核](studio-firmware-native-791.json)

三份记录均绑定最终 DAT、三份 native 工件和发布专用源码摘要。`ok=true` 只表示记录中列出的软件与固定成品检查通过；`hardware_acceptance=pending`、`camera_io=false` 不变。不得把软件批准解释为真实机身安装、完整硬件启动、ISP 锁存或色彩精度验收。

## 发布检查器的独立修正

发布器旧版会改写 Windows JUnit 换行。修正后在临时副本上检查 JUnit，所有原始证据在检查与打包前后逐文件校验。只有以下三文件作为独立发布范围，原生闭包的其他关键源码和文件集合保持严格一致：

| 文件 | SHA-256 |
| --- | --- |
| scripts/publish_firmware_270.py | `2b16623b875eb6fc82084303dc0bebedbe16aaebc9f3c5249f61a17524cf39d2` |
| tests/test_firmware_270_publication.py | `1502aec8256c02c2a402d216ad3b3c9bd850e89121ea7496615e5b6e4af65ca6` |
| .github/workflows/publish-firmware-270.yml | `7103b90e4826cd5182bbf7a0933c088d48ce524e836cd524717cd744fe4c3838` |

修正审阅记录：[runtime](runtime-publication-fix-review.json)、[format](format-publication-fix-review-791.json)、[studio](studio-publication-fix-cross-review.json)。其中较早的本机审阅如实记录当时新测试尚未跟踪；后续 Linux 预检使用已提交的 `a12d43ec0af2219e599947e7e12f10d1d90cbc63`，验证跟踪状态和三项精确摘要。

[Linux 发布预检身份](publication-preflight/artifact-metadata.json)、[验收](publication-preflight/acceptance.json)、[三份工件逐文件保真](publication-preflight/preflight.json)、[34 项原始测试](publication-preflight/tests.xml)。预检归档包含 61 个被摘要覆盖的证据文件，另有 `acceptance.json`，共 62 个成员；验收回执保留全部证据摘要；本目录归档其中的汇总、原始专项测试和身份记录。完整远端归档受 Actions 保留期限约束，三份 native 工件的原始内容另随 Release 归档保留。

## 其他证据与范围

- [本机最终原生验证](local-macos-verification.json)：同组 1422 项；不冒充远端 Python 3.12.10 工件。
- Linux 固定成品预检：[运行身份](linux-preflight/artifact-metadata.json)、[重建](linux-preflight/preflight.json)、[完整明文审计](linux-preflight/audit.json)、[隔离 Ext2 原语检查](linux-preflight/ext2.json)。正式发布在实际标签提交上再次检查，见下方正式发布证据。
- [Windows 诊断与官方源码](windows-faulthandler-official-source-review-791.md)：受控 on/off 结果保留非法访问错误，但没有逐一归因普通组全部 1990 条诊断。
- [双平台 Recipe Studio 验收](../recipe-studio/2.0.0-rc1/README.md)：独立的 100 项源码测试和实际 GUI/安装验收，不与固件测试相加当作覆盖率。

正式发布已成功：[发布回执](publication/PUBLICATION.json)、[8 项附件](publication/published-assets.json)、[SHA256SUMS](publication/SHA256SUMS.txt)、[公开 API 与原始证据复核](publication/release-api-verification.json)、[智能体独立只读复核](publication/studio-postpublication-remote-review.json)。标签指向 `421f49b93e6e9eee8bc893fa22a0829c9d3b4d38`。同次 34 项发布回归和 Ext2 六项检查通过，全部隔离清理完成；三份最终归档的 native 成员与原始 ZIP 逐字节相同。此前 18 个 Release 的标签、附件与状态均保持一致。

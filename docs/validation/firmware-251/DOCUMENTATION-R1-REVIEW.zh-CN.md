# 2.51 文档修订 r1 独立验收补充

独立审阅者：`/root/disk2_design_review`。结论：新增文档附件通过验收，原始 8 个发布附件及固件标签保持不变。本报告补充 `CI-RELEASE-REVIEW.zh-CN.md` 与 `ci-release-review.json`，不修改其固件离线验收结论，也不将文档发布算作新一轮固件测试。

受审文档提交为 `3d8c426c8aa581bb5590c7257895274c92c80b5a`，父提交正是已完成三平台验收的 `cd14a2d4a368d23d7c569e4e154cad181297de14`。GitHub API 与本地 Git 对象的 tree 都为 `0385c091a43be8baa9065912a1666508c68dd7a7`；两提交间的 17 项变化全部位于 README 或 docs，没有固件、BIN、程序代码变动。

[文档发布工作流 48139335641](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48139335641) 的 job `147736345792` 成功。独立下载 artifact `16202238873`，39,916 字节，SHA-256 `51c5f65d391097430b3fce0cdbcae22092c1a74e1838d1ff78de3810c7426c68`，与 GitHub 摘要一致；其原始 `published-documentation.json` 已保存，未改写。

公开新增 [A7CR-2.51-documentation-r1.zip](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.51/A7CR-2.51-documentation-r1.zip) 的资产 ID 为 `851896834`，38,294 字节，SHA-256 为 `b8f16f1a510c905a9fa49e66235cecd2197038a77ce6fa4ba19647872d1a5889`。独立从公开资产 API 下载后重新计算摘要，并与 workflow artifact 内的 ZIP 逐字节比较，完全相同。

包内恰好有 4 份 Markdown、`DOCUMENTATION.json` 和 `SHA256SUMS.txt`，不含 DAT、BIN 或可执行程序。对完整使用说明、日志说明、完整 AI agent 提示词及最终验收记录，分别读取固定文档提交的 Git blob，验证 source SHA-256；再独立重建相对链接转换后的文档字节，核对 ZIP 内容、大小与输出 SHA-256。全部 4 份相符，内部 SHA256SUMS 的 5 项记录也全部相符。Mac 的 `python3.12` 与 Windows 的 `py -3.12` 独立解析命令、SD 副本写入/关闭结果尚未记录的字段，以及 `initial_recovery_status` 的准确用语均已包含。

Release 现有 9 个附件。将新增前的独立 API 快照、包内原 8 项清单、发布 receipt 与新增后的公开 API 逐项比较，原始 8 项的 ID、名称、大小、SHA-256、下载地址保持相同，状态仍为 uploaded。`firmware-v2.51` 仍指向 `cd14a2d4a368d23d7c569e4e154cad181297de14`，Release 仍为已公开的 prerelease。新的说明文本与固定文档提交的预期内容相符，明确指向 r1 ZIP、固定文档提交和 ZIP 摘要；说明文本 SHA-256 为 `a7ed59f5a4f84a8fee4669d403444a18dc5d5af062fce8d896b14dfe92ad343e`。

发布脚本此前经只读审阅；提出的末次检查已落实：更新 Release 说明后，不仅再次核对原始 8 项，也再次核对第 9 附件的 ID、名称、大小、摘要、状态和下载地址，再生成成功 receipt。实际 workflow 内嵌脚本与审阅版本仅有固定 DOCS 提交替换，未扩大发布范围。

完整可机读结果为 `documentation-r1-review.json`；原始 workflow receipt 为 `published-documentation.json`。此补充没有相机 I/O，真机验收状态仍为 pending。

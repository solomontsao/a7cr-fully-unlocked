# BIN Studio 草稿公开与服务器回执

2026-12-09 已公开 [A7CR BIN Studio 1.0.0-rc1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.0.0-rc1)。此文说明发布协调的恢复步骤，不是普通用户制作 BIN 时需要执行的流程。

- App 固定源码：`be225447aaac3f65b7be0dbc9c1cf739a5b0644d`；两平台各 179 项原生测试通过，三份独立审查绑定同一组实际产物。
- 上传准备提交：`196714c6b320555850eed9d5fbaf723d0813d1ab`。该运行已经上传完整九个附件，但读取草稿的标签接口返回 404，未完成公开。
- 独立公开工具提交：`28d5be18dd95406c9f73892ade18b271113f53e8`。
- 成功公开运行：[48164127627](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48164127627)；release ID `474338052`。

新增 `scripts/finalize_bin_studio_draft.py` 从精确 release ID 读取草稿，核对九个附件的 ID、名称、大小、SHA256 和状态，下载并检查小型 `PUBLICATION.json`，核对原发布请求、三份审查、源标签、实际成功的原生构建和对应 artifact，以及原有固件/软件发布身份。全部通过后唯一远程写操作是该 release 的 `PATCH draft=false`，保持预发布状态并不设为 latest。公开后分别按 ID 与标签核验，同时检查原有发布未变。

`--check-only` 会执行同样的只读预检而不公开。工具只接受仍为草稿且身份完全匹配的目标，当前已公开版本再次执行会拒绝；不应重新上传附件、移动标签或手工替换请求中的摘要来绕过拒绝。普通用户只需要安装发布包并阅读 [使用说明](../../BIN-STUDIO.zh-CN.md)。

协调工具的 15 项针对性单测覆盖错误身份、构建/审查/回执不匹配时提前拒绝、只读模式零写操作，以及公开后资产变化不能产生成功回执。测试与独立审查属于新增发布工具验证，不冒称被纳入原 App 的 179 项原生测试。原生 App、源码 ZIP 与全部附件保持为已验收的原始字节。

可审计记录：

- [服务器实际回执](native/finalization-receipt.json)
- [独立协调工具审查](native/finalizer-desktop-review.json)
- [完整原生验收与已修复问题](NATIVE-ACCEPTANCE.zh-CN.md)
- 发布页的 `PUBLICATION.json` 与 `SHA256SUMS.txt`

主智能体最后再次读取公开 release，九个服务端摘要与本地发布预演逐项相同；原 `firmware-v2.51` 和 `v1.1.0-rc4` 的标签、release ID、资产 ID/名称/大小/摘要/状态均未改变。所有证据继续标记 `camera_io=false`、`hardware_acceptance=pending`。

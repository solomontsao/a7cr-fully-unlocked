# R7-V3D 交叉验收必改项落实（lead）

`VERIFY-REPORT.md` / `verdict.json` 保留修复前快照：`PASS_WITH_REQUIRED_FIXES`（206 checks，205 PASS / 1 FAIL = D-15 文档同步）。
4 条必改均为文档同步（无代码/字节/pin/测试缺陷），lead 已处置：

| ID | 修复 |
|---|---|
| F01 | root `v3/SHA256SUMS`「旧副本/已过期」说法 → 已重建 **160 条**（含 verify/；排除 out/；`shasum -a 256 -c` 全 OK）；5 份文档相关行同步改口 |
| F02 | `measure_plate.py` docstring → 已改 V3（预测值 d1 R/G ×0.914 … d15 ×1.085）；文档里「docstring 仍旧」说法已改 |
| F03 | 「独立 verifier 未做」→ 指向 `verify/VERIFY-REPORT.md`（206 checks） |
| F04 | lead 重建 root SHA（纳入 `verify/**`）并复跑 `verify/recompute.py` → **206/206 PASS，0 FAIL** |

重建后：`v3/SHA256SUMS` 161 条（含本 RESOLUTION）全 OK；`v3/verify/SHA256SUMS` 27 条全 OK；三个子目录 SHA 未变（live 36 / cp-driver 20 / stage2 66）。
`verify/evidence/recompute.json` 为 206/206 那次运行（`generated_utc` 02:21Z，早于本 RESOLUTION 的加入）的快照。

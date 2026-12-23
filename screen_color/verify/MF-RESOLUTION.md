# V2-B 离线交叉验收的 4 条必改项（MF-1..4）— 处理记录

> 2026-12-23 · lead · 原文 `VERIFY-REPORT.md` / `verdict.json`（结论 `PASS_WITH_REQUIRED_FIXES` /
> `release_gate=HOLD_UNTIL_REQUIRED_FIXES`）原样保留、未重写；本文件记录 4 条必改项如何落实、
> 以及之后真机 V2-B 写入的结果。

4 条必改都属 **文档/清单层**，不改候选字节。由 lead 在验收后（2026-12-23 23:0x–23:2x CST）修完：

| ID | 问题（验收原文摘要）| 处理 |
|---|---|---|
| MF-1 | `v2b/RUNBOOK.md` 未合并 stage2（16 处 `task-74` 占位；无 AP 绝对路径命令）；REPORT 同 | RUNBOOK §3.4 / 3.6 / 3.9–3.11 换成 stage2 实际命令；§0 流程 / §2 预检 / §7 收尾 同步；REPORT 清占位并加 POSTSCRIPT |
| MF-2 | AP out 路径不一致（`v2b/out/...` vs `v2b/stage2/out/...`）| 统一为 `work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1` |
| MF-3 | 回滚顺序冲突（stage2 RUNBOOK §0 vs §8 注）| 统一为 G4-redo 真机验证过的顺序：**AP rollback → 冷启 #3 → AP rollback-verify → CP rollback → 冷启 #4 → CP rollback-verify**（两次冷启，不是共用一次）|
| MF-4 | 顶层 `v2b/SHA256SUMS` 陈旧（59 条；无 stage2）| 重建 **164 条**（含 stage2 76 条、verify），`shasum -a 256 -c` 全 OK |

修复后自检（修复当刻）：`v2b/SHA256SUMS` 164/164 OK；`v2b/stage2/SHA256SUMS` 76/76；
`v2b/live/SHA256SUMS` 35/35；`v2b/cp-driver/SHA256SUMS` 19/19；`v2b/verify/SHA256SUMS` OK。
（本仓库快照 `screen_color/` 由上述修后状态复制而来，见顶层 `SHA256SUMS`。）

## 之后的真机 V2-B 运行（2026-12-23 UTC；CST=UTC+8）

| 步 | 时段（UTC）| 结果 |
|---|---|---|
| CP V2-B write（`--wbi-drop`）| 15:27:28–15:28:10 | PASS（after `5822a911…`；request 10 窗 / 1241 B）|
| 冷启 #1 | — | — |
| CP verify | 15:30:58–15:31:24 | PASS（readback `5822a911…`；屏幕 stock 中性）|
| AP install（`--plan install --wbi-drop`）| 15:31:47–15:33:03 | PASS（appFw `262977cd…`；UXC EN `c810ec67…` 158,964；UXC ZH `611a4b73…` 139,180）|
| 冷启 #2 | — | — |
| AP verify `--expect candidate` | 15:40:59–15:41:56 | PASS（final_state=candidate）|
| 菜单测试（滑块页照片 6413–6419）| 15:42:41–15:43:26 | **PASS**：R/G 相对 d0 = 0.945 / 0.957 / 0.992 / 1.000 / 1.017 / 1.035（d1/4/7/0/9/12），d15=1.043（整屏去滑块）→ 单调、符合预测 |
| **回滚** | **未执行** | **`rollback=null`（待机主自行执行）** → 不是 `ROLLED_BACK` |

- 设备状态截至本记录：**V2-B candidate 已装、verify PASS、未回滚**。回滚步骤与判读见
  `docs/SCREEN-COLOR.zh-CN.md` 的「回滚」节；预期 `ROLLED_BACK / stock`。
- 证据：`../cp-driver/out/v2b-cponly-run1/`、`../stage2/out/v2b-ap-install-1/`、`../out/v2b-menu-test-1/`
  （摘要 `README.md` + `slider-measurements.json`）、`../../research/screen-color/data/`。

## 验收文里已记的非阻断项（照旧）

- 严格 8-bit gain 单调在主轴上成立；d12→d13 的 B/G 有 1.0323→1.0242 的量化回落（G 占比 0.32632→0.32718）。
- `display 0 = 固件预设` 为用户未指定的假设（沿用原「固件预设」BOOT_DEFAULT；neutral boot 下 ≡ d8）。
- 真机照片是「色彩模式」滑块页（非主菜单大灰板页）；`measure_plate.py` 主菜单 ROI 不适用，改用「未填充灰格」位置归一化法。
- B/G 幅度噪声大（±2pp），判读以 R/G 单调性为主；AA 文字法不可靠（n 1212–2160 像素集偏移）。
- 无同 run 的 d8 照片：以 d0（固件预设）为基线（neutral boot 下 d0 与 d8 28 B 逐字节相同，已断言）。
- `--force` / `--no-readback` 仍在 driver 里（RUNBOOK 禁用）。

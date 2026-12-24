# round7/v3/cp-driver — CP-only 写 / 回读 / 回滚 driver（V3 `live_cp_v3` = `7e6b3763…`）

> Round7 R7-V3B（task-88）· 离线交付 · **未碰相机** · 真机执行由机主按 `../RUNBOOK.md` 照抄。
> 本目录从 `round7/v2b/cp-driver/` 复制并 **re-pin 到 V3**：候选换成 `live_cp_v3`
> （`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`），并更新所有 v3 路径 / 文案 / manifest checks 数。
> `round7/v2b/`、`round7/cp-only/`、`round7/v2/` 原件一个字节未动（V2-B 已废、保留作历史）。

## 候选（pinned；`candidate_index.json` → `live_cp_v3`）

| 项 | 值 |
|---|---|
| candidate | `round7/v3/live/out/studio211/cpapp-menu.bin` |
| sha256 | `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`（18,085,024 B） |
| stock (before) | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| manifest | `round7/v3/live/out/studio211/candidate-manifest.json` → `ab8a9417…`（50,455 B；checks **30/30 true**） |
| diff | **157 runs / 792 B**，全部在 7 hook 字 + 176 B cave + 1044 B live_code 内；`live_state` 0 改动 |
| windows | **10 个 G1 request windows / 1241 B**（7×4 + 176 + 1020 + 17；G1 上限 32 窗 / 1024 B/窗 / 4096 B） |
| live_code sha | `f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef`（neutral） |
| boot cfg | flags `0xA1`（through=1, no MAT2）、gain 128/128/128、gamma 0、identity；**state=0 → color_idx 7 → display 8 = 固件默认（Firmware Default）** → 默认 boot neutral，冷启后应 **stock 观感** |
| V3 档位 | **0 原厂直通 / 8 固件默认 / 1–7 偏绿 G+6..G+0.5 / 9–15 偏品 M+0.5..M+6**（`BOOT_PROFILE_RAW=7` 未改） |
| UXC | V3 新文案：EN `fdee59ba…`（158,972 B）/ ZH `39b84476…`（139,172 B）；appFw 不变（`262977cd…`）→ 归 stage2 |

与 V2-B（`5822a911…`，已废）相比：**只换 16 档 lookup 表 = 16 B / 15 runs**（`0xB27750..0xB278D9`，live_code 内）；
hook / cave / state / boot cfg 字节相同；diff 几何不变（157/792 → 10/1241）；UXC 文案 + 大小变（新 sha 见 `../live/REPORT.md`）。
V3 语义：display 0 = 原厂直通（absolute `{}`），display 8 = 固件默认（`BOOT_DEFAULT`）。

## 目录

| 路径 | 说明 |
|---|---|
| `cp_only_driver.py` | `write` / `verify` / `rollback` / `rollback-verify` / `wbi-drop` / `status` / `windows` / `check` / `selftest`（文件名为兼容旧 `cp-only` 而保留） |
| `build_cp_only.py` | 从 V3 候选现算 diff / windows / index / evidence（确定性，无相机） |
| `candidate_index.json` | 唯一候选 `live_cp_v3`（sha、157 diff spans、10/1241、allowed regions、boot/state） |
| `candidates/live_cp_v3/windows.json` | `a7cr-cponly-windows/v1`：10 request windows / 1241 B + 157 diff runs / 792 B |
| `tests/`、`run_tests.py` | 离线测试（offline 42 + mock-session 41 checks） |
| `build/host_runner` | host shim（沿用 cp-only 同字节 `a75f63fb…`） |
| `evidence/` | diff-spans / windows-summary / revert-proof / dependency-shas / selftest / check / run-tests |
| `REPORT.md` | V3 一页结论、与 V2-B 差异、windows 表、测试、复现 |
| `../RUNBOOK.md` | **真机执行顺序**（CP V3 write → 冷启 → verify → AP stage2 → 冷启 → verify → 菜单测试 → 回滚） |

## 快速命令（离线，非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" selftest
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin"
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/run_tests.py"
```

期望：`selftest: 113/113 PASS`；`check: PASS — candidate=live_cp_v3 sha256=7e6b3763… windows=10 bytes=1241 diff_runs=157 diff_bytes=792`；
`unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → `RESULT: PASS`。

## 状态（如实）

- 离线：`selftest 113/113`、`check` PASS（candidate / candidate-name / windows）、`test_cponly_driver_offline` 42/42、
  mock-session 41/41、`run_tests.py` → **RESULT: PASS**。**全部非真机**。
- 真机：**未执行**（V3 新候选尚未上机）。真机步骤 / 判读 / 停手 → **`../RUNBOOK.md`**；`--out` 用新目录
  `round7/v3/cp-driver/out/v3-cponly-run1`（不要写 v2b 的 out）。
- 真机预期：verify readback == `7e6b3763…`；**CP-only 阶段屏幕保持 stock 观感**（state=0 → display 8 = 固件默认，
  默认 boot neutral）。若 verify 不符 / 整屏偏色 / 黑屏 / 不认卡 / 0D68 → **停手**（`../RUNBOOK.md` §5）。

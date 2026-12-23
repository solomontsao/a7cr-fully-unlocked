# round7/v2b/cp-driver — CP-only 写 / 回读 / 回滚 driver（V2-B `live_cp_v2b` = `5822a911…`）

> Round7 R7-W V2-B · 只读离线交付 · **未碰相机** · 真机执行由机主按 `../RUNBOOK.md` 照抄。
> 本目录是 `round7/v2/cp-driver/`（V2-A）的**副本**，把 pinned 候选从 `live_cp_v2a`
> （`319411a9…`）换成 **V2-B** `live_cp_v2b`（`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`）。
> `round7/cp-only/`、`round7/v2/` 原件一个字节未动。

## 候选（pinned；`candidate_index.json` → `live_cp_v2b`）

| 项 | 值 |
|---|---|
| candidate | `round7/v2b/live/out/studio211/cpapp-menu.bin` |
| sha256 | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`（18,085,024 B） |
| stock (before) | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| diff | **157 runs / 792 B**，全部在 7 hook 字 + 176 B cave + 1044 B live_code 内；`live_state` 0 改动 |
| windows | **10 个 G1 request windows / 1241 B**（7×4 + 176 + 1020 + 17；G1 上限 32 窗 / 1024 B/窗 / 4096 B） |
| live_code sha | `2ee6ef3c5fd5f284090cc13a41dba5d2e32b347c59825a31a59dca10074400bf`（neutral） |
| boot cfg | flags `0xA1`（through=1, no MAT2）、gain 128/128/128、gamma 0、identity；**state=0 → color_idx 7 → display 8 = 原厂直通** → 冷启后应 **stock 中性** |
| UXC | V2-B 新文案：EN `c810ec67…`（158,964 B）/ ZH `611a4b73…`（139,180 B）；appFw 不变 |

与旧 `live_cp_v2a`（`319411a9…`，160/829）相比：**只有 live_code 的 76 B 变了**（2 B 机器码 BOOT_PROFILE_RAW
8→7 + 74 B tint 查表）；cave / hook / state 相同；UXC 文案 + 大小变（新 sha 见 `../REPORT.md`）。

## 目录

| 路径 | 说明 |
|---|---|
| `cp_only_driver.py` | `write` / `verify` / `rollback` / `rollback-verify` / `wbi-drop` / `status` / `windows` / `check` / `selftest`（文件名为兼容旧 `cp-only` 而保留） |
| `build_cp_only.py` | 从 V2-B 候选现算 diff / windows / index / evidence（确定性，无相机） |
| `candidate_index.json` | 唯一候选 `live_cp_v2b`（sha、157 diff spans、10/1241、allowed regions、boot/state） |
| `candidates/live_cp_v2b/windows.json` | `a7cr-cponly-windows/v1`：10 request windows / 1241 B + 157 diff runs / 792 B |
| `tests/`、`run_tests.py` | 离线测试（offline 42 + mock-session 41 checks） |
| `build/host_runner` | host shim（沿用 cp-only 同字节 `a75f63fb…`） |
| `evidence/` | diff-spans / windows-summary / revert-proof / dependency-shas / selftest / check / run-tests |
| `../RUNBOOK.md` | **真机执行顺序**（CP V2-B write → 冷启 → verify → AP（task-74）→ 冷启 → verify → 菜单测试 → 回滚） |

## 快速命令（离线，非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" selftest
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin"
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/run_tests.py"
```

期望：`selftest: 113/113 PASS`；`check: PASS — candidate=live_cp_v2b sha256=5822a911… windows=10 bytes=1241 diff_runs=157 diff_bytes=792`；
`unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → `RESULT: PASS`。

## 状态（如实）

- 离线：`selftest 113/113`、`check` PASS（candidate / candidate-name / windows）、`test_cponly_driver_offline` 42/42、
  mock-session 41/41、`run_tests.py` → **RESULT: PASS**。**全部非真机**。
- 真机：**未执行**（V2-B 新候选尚未上机）。真机步骤 / 判读 / 停手 → **`../RUNBOOK.md`**。
- 真机预期：verify readback == `5822a911…`；**CP-only 阶段屏幕保持 stock 观感**（state=0 → display 8 = 原厂直通）。
  若 verify 不符 / 整屏偏色 / 黑屏 / 不认卡 / 0D68 → **停手**（`../RUNBOOK.md` §5）。

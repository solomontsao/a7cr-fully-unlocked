# V4-E — V4 stage2 AP 写入驱动 re-pin 报告

> 2026-12-29 · lead 接续（原代理 ACCOUNT_QUOTA 中断；沿用其 R′ stage2 模板）· **离线，未碰相机**

## 1. V4 写入内容（仅 Studio 2.11）

| 目标 | runtime / partition | stock → candidate | 窗口 | 请求 |
|---|---|---|---|---:|
| appFw | `/usr/lib/appFw.so` / `/lib/appFw.so` | `10eee311…` → **`26ca5183…`**，99,960,744 B（不变） | **64 窗 / 697 B**（105 raw runs/527 B 合并；changed 697） | 2,546 B |
| UXC EN `_f` | `/usr/share/app/string_english_f.uxc` / `/share/app/string_english_f.uxc` | `1474d39e…`（145,660）→ **`81887923…`**（146,472） | 3 窗：2 edits 62 B + append 812 B @145,660 | 1,112 B |
| UXC ZH `_f` | `/usr/share/app/string_simplifiedchinese_f.uxc` / `/share/app/string_simplifiedchinese_f.uxc` | `64530df8…`（125,912）→ **`37e982c8…`**（126,640） | 3 窗：2 edits 62 B + append 728 B @125,912 | 1,028 B |

- zero-change：appFw **64 窗/697 B identity**（flags=1/changed 0/req 2,546 B）；`_f` EN/ZH **2 窗/62 B**（flags=1/req 284 B each）。install/rollback total 4,686 B；zero total 3,114 B（均 ≪ 65,517 B）。
- ext2（1024 B 块）：EN inode 83666：143→144 data blocks，i_blocks **288→290**（+1 块）；ZH inode 83657：123→124 data blocks，i_blocks **248→250**（+1 块）；appFw inode 171602：97,618 blocks 不变、i_blocks 196,006 不变。
- **func_j 不写**：保持 stock（EN `9609ba79…` / ZH `35f7f7ed…`）；V4 appFw 的行标签改用 `_f`。
- CP 仍 V3 `7e6b3763…`（`v3/live/out/studio211/cpapp-menu.bin`），本计划不写 CP。

## 2. 相对 R′ stage2 的改动

1. 目标 UXC 从 func_j 改为 `_f`：runtime/partition paths、inodes（83666/83657）、stock/candidate shas、sizes、ext2 块数、窗口几何与期望请求全部 re-pin。
2. appFw：candidate `f7a1f651…`→`26ca5183…`；窗口 31/293（未合并）→ **64/697**（105 raw runs/527 B 最小 gap 合并；`stage2_abi.APPFW_V4_EXPECTED_WINDOWS` 64 条；`coalesce_windows` 由 derive 与 ABI 提供）。`install/rollback/zero-change` 用同一组 64 偏移。
3. worker `a7apwrite.c`：`A7AP_P_UXC_EN/ZH` 路径改为 `_f`；`a7apwrite.so` 重建（`8ee1254f…`→**`bc9a6ccb…`**，**17,048 B**；较 R′/V3 的 17,056 B 减 8 B，因 `_f` 路径比 `func_j` 短）。`a7remountprobe.so` 不变（`92b5a6c4…`）。
4. `stage2_driver.py`：WORKER_SHA、STAGE2_TOOL、check/selftest 全部期望（64/697、2546；`_f` 62+812/728、1112/1028、284；i_blocks 290/250、rollback 288；candidate 26ca5183、`_f` shas）re-pin。
5. 测试/工具：`tests/mock_camera.py` 修复「两个增长文件分配同一 free block」的 mock bug（标记 bitmap 位），并路径→`_f`；`test_driver_mock.py`、`test_worker_host.py`、host shim/mock、`verify_roundtrip.py`、`verify_stage2_elf.py`、`run_mock_offline.py` 全部更新为 V4 期望与 `v4` 路径/out。
6. derive/manifest：V4 文案/notes、V4 geometry/coalesce、`_f` 窗口断言、参考窗口对比（忽略 sources 文案）全部更新。

## 3. 测试结果（离线）

| 测试 | 结果 |
|---|---|
| `stage2_driver.py check` | **67/67 PASS** |
| `stage2_driver.py selftest` | **91/91 PASS** |
| `tests/run_tests.py` | **10/10 steps PASS**（syntax、selftest、check、build_host_test、host_test 50/50、test_worker_host 183/183、remount 34/34、driver_mock 94/94、ELF 57/57、SHA） |
| `tools/verify_roundtrip.py` | **39/39 PASS**（stock↔candidate replay；V4 参考窗口；`_f` 几何） |
| `tools/run_mock_offline.py --clean` | **PASS**：install→verify(candidate)→rollback→rollback-verify = ROLLED_BACK/stock；zero-change = PASS/stock_after_zero_change；mock root 回 stock |
| `shasum -a 256 -c SHA256SUMS` | 全 OK（见清单） |

Mock out：`out/v4-ap-mock-1/`、`out/v4-ap-mock-zero-1/`（均含 `MOCK-OFFLINE.md`、step JSON `mock: true`；**非真机**）。真机 out `out/v4-ap-install-1/` **未创建**。

## 4. 关键 sha

- driver `15eda93455bfe0a7b30185ef521d4979b83e56ac1e0f4010db86bb6e96704236`；abi `1c9430938e490133c0af6700ff6e68d82652b08706451e4a263277eeaa847621`；derive `cc9ade1a8464dc3155d6ff4bef7752274de281904f9e57dbe119f17b3b488b2f`；manifest 见 `SHA256SUMS`；worker `bc9a6ccb96bfc50724e3f7844c569b3b002bf5e480138ec13a9daa0b013910c8`；probe `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d`。
- 候选：appFw `26ca5183…`、uxc_en `81887923…`、uxc_zh `37e982c8…`；stock：appFw `10eee311…`、`_f` `1474d39e…`/`64530df8…`。

## 5. 风险 / 未决

- **未上机**；mock/host 测试 ≠ 真机。V4 菜单/S-A 真开关/持久化/非语音读屏副作用全部待真机验证。
- `/usr` ext2 无 journal；两个 UXC 各新分配 1 块；rw 窗口（毫秒–秒级）勿断电/拔线。
- WBI drop 超时事故沿用：`--wbi-drop` 超时不要重跑 rollback，补 `wbi-drop --after-step rollback`；见 `RUNBOOK-STAGE2.md`。
- 菜单/标签风险见 `v4/appfw/REPORT.md`（ui_type、loader、stale SR、旧 raw 15）与 `v4/ap-switch/REPORT.md`（非语音读屏副作用）。
- func_j 不被本计划修改：要求相机当前 func_j = stock；若曾装 V3/R′ 请先回滚到 stock 再按 V4 流程。

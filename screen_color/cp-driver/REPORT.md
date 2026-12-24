# round7/v3/cp-driver — CP-only 写 / 回读 / 回滚 driver（V3 `live_cp_v3` = `7e6b3763…`）

> 2026-12-24 · task-88（R7-V3B）· `v3-driver-builder` · **全离线：未碰相机、未写设备、未改 delivery**
> 只写 `work/screencolor-port/round7/v3/cp-driver/`；`v2b/`、`v3/live/`、`round7/cp-only/`、`round7/v2/` 只读。
> 上游：`round7/v3/live/out/studio211/`（V3 cpapp `7e6b3763…`、新 UXC、manifest `ab8a9417…`）。
> 状态：**离线产物就绪、测试全过；V3 的 CP-only 尚未上真机**（真机步骤见 `../RUNBOOK.md`）。

---

## 0. 一页结论

| 项 | 值 |
|---|---|
| 候选（pinned） | `round7/v3/live/out/studio211/cpapp-menu.bin`，sha256 **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B） |
| stock (before) | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| candidate-manifest | `round7/v3/live/out/studio211/candidate-manifest.json`，sha256 `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229`（50,455 B；checks **30/30 true**） |
| diff | **157 runs / 792 B**，全部在 7 hook 字 (25 B) + 176 B cave (89 B) + 1044 B live_code (678 B) 内；`live_state` 0 改动 |
| **windows** | **10 个 G1 request windows / 1241 B**（7×4 + 176 + 1020 + 17；G1 上限 32 窗 / 1024 B/窗 / 4096 B）；request = 128 + 10×16 + 2×1241 = **2770 B** |
| allowed 区 | 7 个 hook 字 + `cave 0xB273E0..0xB27490` + `live_code 0xB274E0..0xB278F4`；**不含** `live_state 0x4800..0x4840`（必须保持 stock 零） |
| live_code sha | **`f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef`**（neutral；manifest layout）／demo `49dcf691…06d864` |
| boot cfg | flags `0xA1`（through=1, no MAT2）、gain (R,G,B)=(128,128,128)、gamma 0、identity；**state=0 → color_idx 7 → display 8 = 固件默认 / Firmware Default**（默认 boot 为 neutral → 冷启后应 **stock 观感**） |
| UXC | V3 新文案：EN `fdee59ba…`（158,972 B）/ ZH `39b84476…`（139,172 B）；appFw 不变（`262977cd…`）→ 归 stage2 |
| driver | `cp_only_driver.py` sha256 `5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818`（167,146 B） |
| builder | `build_cp_only.py` sha256 `039feaf8715e71349ab1186c4d6a47ada3a93d499d632a4650366053da8a5295`（15,283 B） |
| `candidate_index.json` | sha256 `ac6e8027124ce5fea0510ae3a55df85495e1668c59bec1603533e755656bc509`（25,025 B） |
| `candidates/live_cp_v3/windows.json` | sha256 `572c7dcfe780433f09bc1885c1c7a4b275a9a6918ffb8dd3340a2f6aa6548385`（80,667 B） |
| 测试 | `cp_only_driver.py selftest` **113/113 PASS**；`check` PASS（candidate / candidate-name / windows）；`run_tests.py`：unittest **42/42** + mock-session **41/41** → **RESULT: PASS** |
| SHA | `v3/cp-driver/SHA256SUMS`（本目录全部交付文件；`shasum -a 256 -c` 全 OK） |
| 真机 | **未执行**；命令/判读/停手 → `../RUNBOOK.md` |

**一句话**：V3 的 cpapp（`7e6b3763…`）相对 V2-B（`5822a911…`）只在 16 档 lookup 表换了 16 B / 15 段
（`0xB27750..0xB278D9`），diff 几何未变（157 runs / 792 B → 10 windows / 1241 B）；
driver 重新 pin 到 V3，state=0 → display 8 = 固件默认（默认 boot neutral → stock 观感）；测试全过。

---

## 1. 与 V2-B 的差异（V3 到底改了什么）

| 项 | V2-B（已废/已发布） | **V3（本次 pin）** |
|---|---|---|
| studio211 cpapp | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** |
| golden201 cpapp | `2ffa7bd2…` | `d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a` |
| live_code sha | `2ee6ef3c…` | **`f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef`** |
| 档位语义 | 0=固件预设、8=原厂直通、1–7 G+3.5..G+0.5、9–15 M+0.5..M+3.5 | **0=原厂直通、8=固件默认、1–7 G+6..G+0.5、9–15 M+0.5..M+6** |
| boot state | temp 4 / color_idx 7 / display 8 / 原厂直通 | temp 4 / color_idx 7 / **display 8 = 固件默认**（`BOOT_PROFILE_RAW=7` 未改） |
| manifest checks | 28 | **30** |
| UXC | EN `c810ec67…` 158,964 / ZH `611a4b73…` 139,180 | **EN `fdee59ba…` 158,972 / ZH `39b84476…` 139,172**（appFw 不变） |
| V2-B → V3 字节差 | — | **16 B / 15 runs**，全部在 lookup 表 `0xB27750..0xB278D9`（live_code 内）；boot cfg / cave / hook / state 字节相同 |

- **V3 与 V2-B 的 diff**：`cmp` 逐字节 16 B / 15 runs；全在 `live_code` 的 lookup 表区，不触及 hook/cave/state。
- **V3 候选自己的 diff（对 stock）**：仍 **157 runs / 792 B**、coalesce 后 **10 windows / 1241 B**（与 V2-B 相同）。
  分 region：hooks 25 B（`4+3+3+4+4+4+3`）、cave 89 B、live_code 678 B；`live_state` 0。
- 候选生成与验证见 `../live/REPORT.md`（`verify_candidate.py --rebuild` 47 checks / 0 failed；`run_tests.py` 65/65）。

---

## 2. 输入与 pin

| 输入 | 路径 | sha256 | size |
|---|---|---|---|
| stock | `work/screencolor-port/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| V3 candidate | `round7/v3/live/out/studio211/cpapp-menu.bin` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** | 18,085,024 |
| manifest | `round7/v3/live/out/studio211/candidate-manifest.json` | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229` | 50,455 |
| live engine | `round7/v3/live/a7cr_live_cp.py` | `513cf6b2c9cd475fb37eafc181e21663fe9cad87337a2a79b48631c61ea2d9c7` | 60,032 |
| live common | `round7/v3/live/a7cr_sc_common.py` | `0921e9b0ec3cf04c…` | 36,812 |

- 依赖（未改）：`g1write.so` `f5ef8fc7…`、`wbi.so` `e8b98ff5…`、`a7cr-partdump.so` `593c89e5…`、
  `g1_driver.py` `ee7c0fca…`、`build/host_runner` `a75f63fb…`（= cp-only 同字节）。
- 逐项 sha：`evidence/dependency-shas.json`；候选记录：`candidate_index.json`。

---

## 3. windows 表（`build_cp_only.py` 现算 → `candidates/live_cp_v3/windows.json`）

coalesce 规则：按 allowed region 分组，逐 run 贪心扩展，`next_run_end - window_start <= 1024`；不跨 region。

| # | region | offset (hex) | offset (dec) | length | changed | diff runs |
|---:|---|---|---:|---:|---:|---:|
| 0 | `hook_ipc_0xbc5ea` | `0xBC5EA` | 771,562 | 4 | 4 | 1 |
| 1 | `hook_mat2_0x4515a8` | `0x4515A8` | 4,527,528 | 4 | 3 | 2 |
| 2 | `hook_gain1_0x4516e2` | `0x4516E2` | 4,527,842 | 4 | 3 | 2 |
| 3 | `hook_gain2_0xad975a` | `0xAD975A` | 11,376,474 | 4 | 4 | 1 |
| 4 | `hook_gain3_0xad9808` | `0xAD9808` | 11,376,648 | 4 | 4 | 1 |
| 5 | `hook_gain4_0xad9e60` | `0xAD9E60` | 11,378,272 | 4 | 4 | 1 |
| 6 | `hook_tick_0xada6fa` | `0xADA6FA` | 11,380,474 | 4 | 3 | 2 |
| 7 | `cave` | `0xB273E0` | 11,695,072 | 176 | 89 | 69 |
| 8 | `live_code` | `0xB274E0` | 11,695,328 | 1020 | 675 | 75 |
| 9 | `live_code` | `0xB278E3` | 11,695,843 | 17 | 3 | 3 |
| | **合计** | | | **1241** | **792** | **157** |

- **覆盖**：每个 diff run 都完整落在一个 window 内；1241 B 的 window 字节里 792 B 是变更、449 B 是同一 allowed
  区内的未变字节；没有任何 window 越出 allowed 区。
- **请求**：`A7G1W001` = 128 B header + 10×16 B 表 + 2×1241 B = **2770 B**。
- `live_state 0x4800..0x4840`（VA `0x10C800`）**不在 allowed**，必须保持 stock 零；候选若把 state 烘进文件会被拒。
- `candidate_index.json` 记 `diff_span_count 157 / changed_bytes 792 / window_count 10 / window_bytes 1241` +
  allowed regions + boot/state + manifest/ live engine sha。

### 3.1 策略 / 硬校验（未放宽）

- candidate sha 钉死 `7e6b3763…`；18,085,024 B；全部 diff 必须落在 7 hook + cave + live_code 内。
- `manifest` 交叉校验：changed_ranges == 现算 diff（157）、`changed_bytes_total=792`、regions == ALLOWED、
  `inspect` flags `0xA1` / neutral gain / identity / through=1 / no MAT2、`inspect_state` = temp 4 / color_idx 7 /
  display 8 / dirty 0、**checks 30/30 true**、`output.sha256 == candidate`。
- `inspect_cp_live(candidate)` OK；`patch_cp_live(candidate, enabled=False) == stock`（revert 逐字节相等）。
- driver 的 write / verify / rollback / rollback-verify 仍沿用同一状态机：before/after sha 硬校验 → 逐窗 before →
  写 → 逐窗读回 → 整文件 sha → 失败自动回滚；**没有 `--force` 之类的绕过**。

---

## 4. 测试（全部离线、可复跑）

| 套件 | 结果 | 证据 |
|---|---|---|
| `cp_only_driver.py selftest` | **113/113 PASS** | `evidence/selftest.txt` |
| `cp_only_driver.py check --candidate …` | **PASS** | `evidence/check-candidate.txt` |
| `cp_only_driver.py check --candidate-name live_cp_v3` | **PASS** | `evidence/check-candidate-name.txt` |
| `cp_only_driver.py check --windows …` | **PASS** | `evidence/check-windows.txt` |
| `tests/test_cponly_driver_offline.py`（unittest） | **42/42** | `evidence/run-tests.txt` |
| `tests/test_cponly_driver_mock_session.py`（fake JIRITSU + host shim） | **41/41 PASS** | `evidence/run-tests.txt` |
| `run_tests.py` | **RESULT: PASS** | `evidence/run-tests.txt` |
| `build_cp_only.py`（重新 derive） | policy==0、manifest==0、revert==stock、157/792、10/1241 | `evidence/*.json` |
| `sha256sums -c` | 全 OK（见 `SHA256SUMS`） | — |

- `check` 实际输出：`check: PASS — candidate=live_cp_v3 sha256=7e6b3763… windows=10 bytes=1241 diff_runs=157 diff_bytes=792`。
- 关键断言：boot state `temp_idx 4 / color_idx 7 / display 8 (Firmware Default / 固件默认) / dirty 0`；
  live_code bytes sha == manifest layout `f7b7d7e5…`；manifest checks == 30；candidate == index sha。
- **边界**：以上**全部非真机**（fake session / host shim / 文件副本）；未验证真机写入/冷启/回读。

---

## 5. 真机执行（详见 `../RUNBOOK.md`）

- 前置：机主确认；相机 stock（`7ae3e710…`）、AP 侧 stock（CP-only 阶段不装 appFw/UXC）。
- `write --wbi-drop` → 冷启（拔 USB → 关机 → 取电池 ≥60 s → 开机 → 接 USB → 确认 MSC 054c:0e86）→
  `verify`（readback == `7e6b3763…`）→ 确认屏幕保持 stock 观感（state=0 → display 8 固件默认，默认 boot neutral）→
  后续 AP stage2 → 菜单测试 → 回滚 CP。
- **停手**：verify 不符 / 整屏偏色 / 黑屏 / 不认卡 / 0D68 → 不重试，按 RUNBOOK 的 rollback/停止条款处理。

---

## 6. 未做 / 风险（如实）

1. **未上真机**：V3 的 CP-only write / 冷启 / verify / rollback 尚无真机结果；本轮仅离线重 pin + 测试。
2. **未改**：driver 的写/读回/回滚逻辑、白名单、G1 ABI、worker 均未改；只改 pin 值、候选路径/名称、manifest checks 数、
   少量 V3 标签文案。
3. **`--out` 用新目录**：`round7/v3/cp-driver/out/v3-cponly-run1/`（不要写 `v2b/` 的 out）。
4. **不要混用旧目录**：`v2b/cp-driver`（pin `5822a911…`）、`v2/cp-driver`（`319411a9…`）、`cp-only/`（`66f3cf78…`）都作废。
5. **候选来源**：`v3/live/out/studio211/` 是 V3 的当前构建（未经独立 verifier 复核——由 lead 安排）。
6. 顶层 `v3/SHA256SUMS`（若存在）由 v3-docs-writer 生成，不含本目录；本目录 `SHA256SUMS` 自洽。

---

## 7. 复现（完整绝对路径命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver"

# 1) 从 V3 live out 重新 derive windows / candidate_index / evidence
/usr/local/bin/python3 build_cp_only.py

# 2) 离线预检 + selftest
/usr/local/bin/python3 cp_only_driver.py check \
  --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin"
/usr/local/bin/python3 cp_only_driver.py check --candidate-name live_cp_v3
/usr/local/bin/python3 cp_only_driver.py selftest

# 3) 全量离线测试
/usr/local/bin/python3 run_tests.py

# 4) 重算 / 校验 SHA256SUMS
/usr/local/bin/python3 tools/make_sha256sums.py
shasum -a 256 -c SHA256SUMS
```

# R7-V3D — round7/v3 独立交叉验收报告（V3 16 档 tint 阶梯）

> **task-90 · R7-V3D** · 独立验收代理：`v3-verifier` · 2026-12-24 10:16 CST（02:16Z）
> 验收对象：`work/screencolor-port/round7/v3/`（V3）；对照：`round7/v2b/`（只读历史）
> **写入范围：仅 `work/screencolor-port/round7/v3/verify/**`** —— 未碰相机、未写 v3 其它目录、未改 v2b、未改 delivery。
> 复算脚本：`verify/recompute.py` → `verify/evidence/recompute.json`（**206 checks：205 PASS / 1 FAIL**；唯一 FAIL = D-15 文档同步，见 §0.1）
> 运行日志：`verify/evidence/logs/`；文档必改结构化清单：`verify/evidence/doc-fixes.json`。

---

## 0. 结论（给 lead）

### **VERDICT: `PASS_WITH_REQUIRED_FIXES`**

**实质对象全部通过独立复算/复核，零代码/字节/pin/测试缺陷；必改只有「文档同步」+ lead 的 root SHA 收尾重建。**

- **16 档表**逐行 = 机主规格（0 原厂直通 / 1–7 G+6..G+0.5 / 8 固件默认 / 9–15 M+0.5..M+6）；`BOOT_PROFILE_RAW=7`、`BOOT_TEMP_RAW=4`、`decode_live_state(0)` → **display 8 = 固件默认**。**PASS**
- **候选字节**：studio `7e6b3763…e9e7` / golden `d5c6cd49…1a5a`；对 stock **792 B / 157 runs**；对 V2-B **16 B / 15 runs**（10 档 lookup 表）；state 0；重建 == 输出；`verify_candidate --rebuild` **47×2×2**；全表 **336/336**。**PASS**
- **UXC**：EN `fdee59ba…626d` 158,972 B / ZH `39b84476…429f` 139,172 B；0x02008790 / 0x02008778 为 V3 文案；旧文案无残留（仅 2 条相对 V2-B 变）。**PASS**
- **pins**：cp-driver + stage2 全部自洽（candidate / manifest / windows / live engine / driver / abi / appFw 262977cd / UXC / 14+3+3 窗 / 1,140+1,140+862 B / roundtrip）；子目录 SHA 全 OK；根 `v3/SHA256SUMS` 133 条全 OK 且未含 out/。**PASS**
- **文档预测**：EXPECTED-TABLE §2/§3/§4、RUNBOOK §4、REPORT §1.1、README §2 的 gain/R/G/B/G/Y/Δ% 逐项 = engine；RUNBOOK 路径/out 正确（5 个待生成 out 路径除外）；写清 V3 未上机；当前 AP+CP stock 证据为真。**PASS**
- **测试**：抽查重跑全部通过（见 §7）：live 65、verify 47×2×2、cp driver 113 + 42 + 41、stage2 96/48/50/183/34/92/57 + roundtrip 70。**PASS**
- **v2b 未改**：`shasum -a 256 -c SHA256SUMS` **164/164 OK**；SHA 覆盖文件 0 个在 00:00 后修改；仅未覆盖的 `out/`(25) 与 `__pycache__`(7) 较新。**PASS**

### 0.1 必改清单（唯一 FAIL = D-15 文档同步；行号是本次验收快照）

> lead 在 10:01 **已经**把 `v3/SHA256SUMS` 重建成 133 条（全 OK）并把 `measure_plate.py` 更新为 V3 文案，
> 但 10:00 定稿的 5 份根文档仍写着旧状态（“旧副本 / 过期 / 不要用 / 待重生成”“docstring 仍是 V2-B”“verifier 未做”）。

| # | 位置（当前行号） | 现在仍写 | 必须改成 |
|---|---|---|---|
| **F01** | `README.md:121–122`；`REPORT.md:100, 229, 274–275, 326, 345③`；`RUNBOOK.md:151, 532`；`OUT-INDEX.md:81` | `v3/SHA256SUMS` 是旧副本/已过期/**不要用**/待重生成 | root SHA **已重建**（本次验收快照 133 条，`shasum -a 256 -c` 全 OK；覆盖 v3/ 除 `out/`、`__pycache__` 外全部文件）。**把“不要用 root SHA”删掉**；lead 纳入 `verify/**` 后再重建一次并写新条数。 |
| **F02** | `README.md:34, 122`；`REPORT.md:270, 276, 325`；`RUNBOOK.md:294`；`EXPECTED-TABLE.md:189` | `measure_plate.py` 的 docstring/--help 仍是 V2-B 文字（测量代码未变） | lead 10:01 已更新：`--help` 已是 **V3** 文案并列出 V3 判读值（d1 0.914/0.930…d15 1.085/1.076）；删掉“V2-B docstring”告警并同步 REPORT §5.4 / 文件树注记。`RUNBOOK.md:296` 的 V2-B 实测经验是历史说明、**保留**。 |
| **F03** | `README.md:120`；`REPORT.md:242, 277, 345②` | “独立 verifier 复核未做 / 无独立 verifier 复核 / 待办 ②（可选）” | 已做：指向 `v3/verify/VERIFY-REPORT.md`（task-90 / R7-V3D：**PASS_WITH_REQUIRED_FIXES**；recompute 205/206，唯一 FAIL 即本文档同步项），并刷新 README“验收状态”。 |
| **F04** | lead 收尾（非缺陷） | 根 `v3/SHA256SUMS` 133 条尚未含 `v3/verify/**` | 按 task-90：在 F01–F03 改完后**重建根 SHA 纳入 verify**（排除 `out/`、`__pycache__`），`shasum -a 256 -c` 全 OK，更新文档里的条数；再跑 `python3 v3/verify/recompute.py` → 应 **206/206**（D-15 随 F01–F03 自动转 PASS）。 |

**逐字替换建议**（例）：`README.md:121–122` 整段“已知遗留”可删，改为一句话：
“`v3/SHA256SUMS` 已重建（133 条，`shasum -a 256 -c` 全 OK；覆盖 v3/ 除 `out/`、`__pycache__` 与 `verify/` 外全部文件）；独立验收后由 lead 重建纳入 `v3/verify/**`。”
`REPORT.md:229` 改为：“| 全量 `v3/SHA256SUMS` | **133 条全 OK**（排除 out/、`__pycache__`；`verify/` 待 lead 重建纳入）| 见 §5.4 |”。
其余同类行见 `verify/evidence/doc-fixes.json`。

**除此之外没有发现需要修改代码/候选/UXC/pin/测试的地方。**

### 0.2 不阻断的观察（不是必改）

- **`stage2/tests/run_tests.py` 在镜像副本里是 9/10 步**：唯一失败是最后一步 `SHA256SUMS -c`，原因是该测试会**重写 `stage2/evidence/*`**，而镜像路径（`/private/tmp/v3vws/...`）被写进了 9 个 evidence 文本 → 与原 SHA 不符。把镜像路径归一化为真实路径后，**9 个文件与交付 evidence 逐字节相同**；**原树** `stage2/SHA256SUMS` 66/66 全 OK，原 `evidence/run_tests.txt` 亦记录 10/10。**不是缺陷**（见 `evidence/logs/STAGE2-MIRROR-NOTE.txt`）。
- **`stage2/a7ap_sha256.h` 不是 pin 表**：它只是 SHA-256 实现（FIPS 180-4，`b9c8ef08…`，与 v2b 相同）；UXC / appFw / request 的 pin 在 `stage2_abi.py` 的 `TARGETS` 与 `stage2_manifest.json`（均已核对）。任务描述里“a7ap_sha256.h 的 UXC sha”按实况记录：该文件无 hash 常量。
- **`measure_plate.py` 的测量代码确实未变**（与 v2b diff 只有 docstring）：它已在 10:01 更新为 V3 文案；docstring 的预测值经核对与 engine 一致。
- **v2b 的 `live/__pycache__`、`live/tests/__pycache__`（7 个 .pyc）与 `out/`（25 文件）较新**：均不属于 v2b `SHA256SUMS` 的 164 条覆盖范围；其中 `out/` 是 09:22–09:41 真机 rollback/事故恢复的产物。SHA 覆盖的 164 个文件全部 OK 且无 00:00 后修改。**v2b 未被本轮改**。
- **`v3/SHA256SUMS` 当前不含 `verify/`**（符合 task-90“lead 之后重建”的约定）→ F04。

---

## 1. 复核方法与独立性

1. **不是转述**：`verify/recompute.py` 自己重算 16 档表、28 B 块、448 B lookup 表、diff runs、窗口覆盖、UXC 解码（自写 UXC-v7 解码器）、stage2 window 重放（含 truncate 语义）、pins、文档表数字；再与交付物 / manifest / docs 对照。
2. **独立重建**：用 `patch_cp_live(stock, config)` 与**完整 `build_candidate.build_manifest`（temp 目录）**重建候选；两路都逐字节等于交付候选，manifest 也逐字段相等。
3. **自己解 28 B 块**：`parse_block` 自己 `struct.unpack`（不走 `sc.decode_config`）→ 得到 gain/flags/poly/matrix，并校验 through=1、无 MAT2、identity。
4. **测试在镜像里跑**（只读保护）：`cp-driver`、`stage2` 的 runner 会写 evidence → 复制到 `/tmp/v3vws/.../v3/{cp-driver,stage2}` 运行；原树不动（SHA 已复核全 OK）。
5. **对抗性探针**（§N）：篡改 1 个 gain 字节 → `inspect_cp_live` 拒绝；through 位清 0 / FLAG_MAT2 → `decode_live_cfg` 拒绝；篡改候选 → `verify_candidate` exit≠0；state dirty 不改 display。
6. **文档不轻信**：`EXPECTED-TABLE` §2/§3/§4、`RUNBOOK` §4、`REPORT` §1.1、`README` §2 的每个数字都解析出来与 engine 对比（不只看是否“写了个表”）。

检查计数：**206 = T13 + E29 + C54 + U28 + P37 + D18 + S6 + N6 + L15**；**205 PASS / 1 FAIL（D-15）**。
重跑：`cd work/screencolor-port/round7/v3/verify && python3 recompute.py`（当前因 D-15 退出码 1；D-15 清掉后应 0）。

---

## 2. 16 档表 / boot 语义（T01–T13、E01–E27）

`v3/live/a7cr_live_cp.py::COLOR_PROFILES` 共 16 行、display 0..15；逐行对机主规格（`OWNER_SPEC` 原文）**完全一致**：

| d | 中文 / EN | cfg | neutral boot 实得 gain (R,G,B) | R/G | B/G | Y/128 |
|---:|---|---|---|---:|---:|---:|
| 0 | 原厂直通 / Stock Neutral | `absolute {}` | (128,128,128) | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+6 / Tint Green G+6 | `tint_gm: -6.0` | (117,128,119) | 0.9141 | 0.9297 | 0.9767 |
| 2 | 偏绿 G+5 / Tint Green G+5 | `tint_gm: -5.0` | (119,128,120) | 0.9297 | 0.9375 | 0.9805 |
| 3 | 偏绿 G+4 / Tint Green G+4 | `tint_gm: -4.0` | (121,128,122) | 0.9453 | 0.9531 | 0.9850 |
| 4 | 偏绿 G+3 / Tint Green G+3 | `tint_gm: -3.0` | (123,128,123) | 0.9609 | 0.9609 | 0.9889 |
| 5 | 偏绿 G+2 / Tint Green G+2 | `tint_gm: -2.0` | (124,128,125) | 0.9688 | 0.9766 | 0.9917 |
| 6 | 偏绿 G+1 / Tint Green G+1 | `tint_gm: -1.0` | (126,128,126) | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 / Tint Green G+0.5 | `tint_gm: -0.5` | (127,128,127) | 0.9922 | 0.9922 | 0.9978 |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128) | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 / Tint Magenta M+0.5 | `tint_gm: +0.5` | (128,127,128) | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 / Tint Magenta M+1 | `tint_gm: +1.0` | (128,126,128) | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+2 / Tint Magenta M+2 | `tint_gm: +2.0` | (128,124,128) | 1.0323 | 1.0323 | 0.9777 |
| 12 | 偏品 M+3 / Tint Magenta M+3 | `tint_gm: +3.0` | (128,123,127) | 1.0407 | 1.0325 | 0.9715 |
| 13 | 偏品 M+4 / Tint Magenta M+4 | `tint_gm: +4.0` | (128,121,127) | 1.0579 | 1.0496 | 0.9603 |
| 14 | 偏品 M+5 / Tint Magenta M+5 | `tint_gm: +5.0` | (128,119,127) | 1.0756 | 1.0672 | 0.9491 |
| 15 | 偏品 M+6 / Tint Magenta M+6 | `tint_gm: +6.0` | (128,118,127) | 1.0847 | 1.0763 | 0.9436 |

- `COLOR_PROFILES[0] = {'cfg': {}, 'absolute': True}`；`[8] = {'cfg': 'BOOT_DEFAULT'}`（不含 absolute）；
  1–7 = `tint_gm −6.0…−0.5`（负 = 偏绿，G 相对高）；9–15 = `+0.5…+6.0`（正 = 偏品，G 相对低）。**全 16 行 tint-only**（无 gamma/contrast/saturation/hue/gain 键；identity matrix、through=1、无 MAT2、gamma 0；gain_en 仅 d0/d8=False）。
- `BOOT_PROFILE_RAW = 7`、`BOOT_TEMP_RAW = 4`；`BK4_DEFAULTS = (TEMP=4, PROFILE=7)`、`bk4_wanted()` 为 1 字节 4/7。
- **`decode_live_state(bytes(64))`**：`temp_idx 4 / color_idx 7 / display 8 / dirty 0`、`temp_ab 0.0`、`Standard (0)`、`Firmware Default` / `固件默认`。
- `encode_live_state()`（默认 4,7,0）== 64 个零；7×16 状态往返 `display = 15 − color_idx` 全部成立。
- 残留场景：V2-B 最后 stored raw=0 → AP 发 `0xB0|0` → CP 存 `color_idx 0` → **display 15 = 偏品 M+6**（与 RUNBOOK §1 提醒一致；状态字节为 0x07 而不是 0）。
- `d0` 块 == `d8` 块（neutral boot，两者都是 0xA1+128/128/128+gamma 0；`d0 == encode_boot_config(None)`，`d8 == encode_boot_config(installed boot)`，且 == cave 尾部 28 B）→ **d0≡d8 是预期**，不是 bug。tint 行 `live_flags=0xB9` / 解码后 `0xA9`；d0/d8 `0xB1`/`0xA1`。
- 独立 gain 复算：`white_point_gains(0, tint_gm, tone=1)` → `round(128·w)` clamp 32..240 == 表；独立 28 B 打包 == `encode_lookup_tables()`（temp 28 B / profile 448 B）。
- **`compute_active_config` 全表**：neutral boot 7 temp × 16 display = 112 组合，自己的 combiner（`clamp((entry*temp+64)>>7)`）== engine 全 112；3 boots（neutral/demo/verified）×7×16 = **336** 全部 `through=1 / no MAT2 / identity / gains∈[32,240]`；与 `full-table-7x16.json` 逐字段相等（`counts={configs:336, through1:336, no_mat2:336, identity:336, gains_in_range:336}`）。
- 方向：d1 R/G 0.914 < d4 0.961 < d7 0.992 < d8 1.000 < d9 1.008 < d12 1.041 < d15 1.085；1–7 均 R/G<1（G 相对高），9–15 均 >1；端点幅度达到约 1.8×V2-B。
- 非 neutral 示例（`EXPECTED-TABLE` §6）：demo boot d8 gain `(125,128,125)` γ `(220,−287,596)`；verified boot d8 `(127,128,119)` γ `(220,−287,596)`；demo 的 d0 `(128,128,128)` γ 0 — 全部复算一致。

---

## 3. 候选字节 / diff（C01–C54）

| variant | stock sha | candidate sha | size | manifest sha / size |
|---|---|---|---:|---|
| studio211 | `7ae3e710…d38f306` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** | 18,085,024 | `ab8a9417…a229` / 50,455 |
| golden201 | `21606032…416d67` | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`** | 18,085,024 | `63d3ebe7…8565` / 50,446 |

- V2-B 候选 sha：studio `5822a911…` / golden `2ffa7bd2…`（均实际读取核对）。
- **独立 diff（maximal runs）**：studio 与 golden 相同——**157 runs / 792 B**；与 manifest 的 `changed_ranges`（157 条）逐条相同。
  分 region changed：7 hook 字 **25 B**（`4+3+3+4+4+4+3`）+ cave **89 B** + live_code **678 B** + live_state **0 B** = **792**；所有改动均在 manifest 已声明 region 内；无 region 外改动。
- **V3 vs V2-B**：**15 runs / 16 B**（两 variant 相同；offset `0xB27750…0xB278D9`），全在 448 B lookup 表（`profile_table_va 0xC2F734` → file `0xB27734`..`0xB278F3`）内；
  改到的行 = **d1,d2,d3,d4,d5,d11,d12,d13,d14,d15**（10 行）；d0/d6/d7/d8/d9/d10 的 28 B 行与 V2-B 逐字节相同；
  每行改的字节：d1–d5 各 2 B（R、B），d11 1 B（G），d12 2 B（G、B），d13/d14/d15 各 1 B（G）→ 10+1+2+3=16。
  hook / cave / 机器码（除该 448 B 表外）/ state 与 V2-B **逐字节相同**；`live_code` 1044 B 因这 16 B 表项换 sha（V2-B `2ee6ef3c…` → V3 `f7b7d7e5…`；demo `49dcf691…` 亦复算一致）。
- **state**：`0x4800..0x4840` 在 stock 与 candidate 全零；candidate diff 不含它；`inspect` 的 state 是 `temp_idx 4 / color_idx 7 / display 8 / Firmware Default / dirty 0`。
- **重建**：① `patch_cp_live(stock, manifest.config) == candidate`；② `patch_cp_live(candidate, enabled=False) == stock`；③ temp 里 `build_candidate.build_manifest()` 完整重建 == candidate 且 manifest 逐字段相等（含 `profile_rows` 16 行 == 自己独立解出的 16 行）。
- **`verify_candidate --rebuild`**：studio ×2、golden ×2 → 每次 **47 checks / 0 failed**（日志 `evidence/logs/verify-*-run{1,2}.txt`）；不带 `--rebuild` 两种各 43/0。
- candidates 的 `profile_table` @ `0xB27734` 与 temp_table @ `0xB27718` == 独立构造的 448/28 字节；cave 尾部 28 B == neutral boot cfg == d8 行；candidate `live_code` == `assemble_live_cp(neutral)` 的 1044 B。
- manifest 自检：`checks` **30/30 true**；`changed_bytes_total=792`、`changed_ranges_count=157`；所有 16 行 manifest `profile_rows` 与自己独立解析一致。
- 探针：翻 d1 gain 字节 → `inspect_cp_live` 抛 `Live screen-color engine differs at 0xb274e0`；through 清 0 / 置 FLAG_MAT2 → `decode_live_cfg` 拒绝；复制候选后改 1 字节 → `verify_candidate` exit=1（43 checks, 4 failed）。

---

## 4. UXC（U01–U28）

| 文件 | V3 sha / size | stock sha / size | 相对 stock 字节差 |
|---|---|---|---:|
| `string_english_func_j.uxc` | **`fdee59ba…82626d`** / 158,972 | `9609ba79…4aaaec` / 158,100 | 3 runs / **918 B** |
| `string_simplifiedchinese_func_j.uxc` | **`39b84476…e663429f`** / 139,172 | `35f7f7ed…bfd3c2` / 138,300 | 3 runs / **918 B** |

- studio/golden 的 UXC 输出逐字节相同。自己写的 UXC-v7 decoder：**count 3932 / group 4 / 2531 entries**（两语言），全 entries 的文本 == `m.decode_uxc` 结果。
- **23 条 label**（0x02008776..0x02008790 中 23 个 id）逐条 == V3 `UXC_LABELS_*` 表；相对 stock 正是这 23 条文本变了；**相对 V2-B 只变 2 条**：`0x02008778` 与 `0x02008790`。
- **0x02008790**（V3 映射）：
  - ZH：`0原厂直通 / 8固件默认 / 1-7偏绿：G+6、G+5、G+4、G+3、G+2、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+2、M+3、M+4、M+5、M+6`
  - EN：`0 Stock Neutral / 8 Firmware Default / 1-7 Green: G+6, G+5, G+4, G+3, G+2, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+2, M+3, M+4, M+5, M+6`
- **0x02008778**：ZH `…标准色温加模式0为原厂直通。`；EN `…Standard color temp with profile 0 is stock.` —— 明确是 **mode 0 = stock**（不是 8）。0x02008777 无 gamma 字样；0x0200878F `Color Profile (0-15)`。
- **残留检查**：menu 区（0x02008770..0x02008797）无 `G+3.5 / G+2.5 / G+1.5 / M+1.5 / M+2.5 / M+3.5 / 模式8为原厂 / profile 8 is stock / 0 Preset / 0固件预设 / 固件预设`，也无 saturation/hue/gamma 字样；全文件 decode 后仍能找到的 `saturation`（0x0208741）、`gamma`（0x020836c、0x0208ae7、0x0208eec）都是 **stock 原有、与 stock 文本逐字节相同**的无关菜单，不是旧文案残留。
- **几何**：2 个前缀编辑窗 `0xEFC`(42 B) + `0xF2E`(4 B) = 46 B 编辑；+872 B 尾部 append（EN @158,100；ZH @138,300）；`invert_uxc(candidate) == stock`；`relabel_uxc(stock)` 逐字节复现 candidate；`plan.changes` 23 条。
- 大小变化：EN +872 B（→158,972）、ZH +872 B（→139,172）；V2-B 为 158,964 / 139,180（相对 V2-B EN +8 / ZH −8）。

---

## 5. pins 一致性（P01–P37、S01–S06）

**cp-driver**（`v3/cp-driver/`）
- `candidate_index.json`（`ac6e8027…`）→ `live_cp_v3`：candidate sha `7e6b3763…` / 18,085,024 B；manifest `ab8a9417…`；windows json `572c7dcf…`；live_engine `513cf6b2…`（== 实际 `a7cr_live_cp.py`）；diff 157/792、windows 10/1241。
- `candidates/live_cp_v3/windows.json`：candidate/stock sha 正确；`windows` 10 条合计 1241 B；`diff_runs` 157 条合计 792 B == 独立 max-runs；**792 个 changed byte 全部被窗口覆盖、窗口全部落在 allowed regions 内**（窗口本身 1241 B，含 449 B 未变缓冲）；request = `128 + 10×16 + 2×1241 = 2770 B`。
- `cp_only_driver.py` 内部常量：`EXPECTED_STOCK_SHA=7ae3e710…`、`EXPECTED_CANDIDATE_SHA=7e6b3763…`、`EXPECTED_CANDIDATE_NAME=live_cp_v3`、`EXPECTED_DIFF_RUN_COUNT=157`、`EXPECTED_CHANGED_BYTES=792`、`EXPECTED_WINDOW_COUNT=10`、`EXPECTED_WINDOW_BYTES=1241`、`MANIFEST_CHECKS_REQUIRED=30` — 全部与实物一致。driver sha `5bcaff10…`；builder sha `039feaf8…`。
- index `allowed_regions` == manifest 9 个改动 region（顺序无关，集合一致）。

**stage2**（`v3/stage2/`）
- `stage2_driver.py` `3251ede3…` == `manifest.driver.sha256`；`stage2_abi.py` `a85acee3…` == `manifest.driver.abi_sha256`；`stage2_manifest.json` `974ffdd1…`、`generated_utc 2026-12-24T01:52:00+00:00`。
- worker `a7apwrite.so` `8ee1254f…`、probe `a7remountprobe.so` `92b5a6c4…` == manifest；与 v2b 逐字节相同（连同 `.c/.h`、`a7ap_sha256.h`）。
- `stage2_abi.TARGETS`：appFw stock `10eee311…` / studio `262977cd…` / golden `205b1297…`；UXC EN `fdee59ba…` 158,972 / ZH `39b84476…` 139,172；stock UXC `9609ba79…` / `35f7f7ed…` —— 全部 == 实际文件 + manifest。
- **windows**：appFw 14 窗（install/rollback 同 14；zero 14）；UXC EN 3 / 3 / zero 2；UXC ZH 3 / 3 / zero 2（14+3+3=20 安装窗；9 个 JSON/variant）。`stage2/windows/*.json` 的 before/after sha、sizes、window_count 全部一致。
- **request size（用 `stage2_abi.build_request` 自己构造）**：install & rollback = appFw **862** + EN **1,140** + ZH **1,140** = **3,142 B**；zero-change = 862 + 252 + 252 = **1,366 B**；与文档一致。UXC geometry：EN/ZH 各 46 B 编辑 + 872 B append @158,100 / @138,300，after_bytes 918。
- **独立重放**（6 targets ×4 变换）：`install(stock)==candidate`、`rollback(candidate)==stock`、`zero-change(stock)==stock`、`reverse(install)(candidate)==stock` —— 全部逐字节相等（含 rollback 的 truncate 语义）。`tools/verify_roundtrip.py` 重跑 **70/70 PASS**。
- **a7ap_sha256.h**：SHA-256 实现（无 pin 常量，`b9c8ef08…`，在 stage2 SHA 中；与 v2b 相同）。`stage2_abi.py` + `stage2_manifest.json` 承载全部 UXC/appFw pin。

**SHA256SUMS**
- `live/SHA256SUMS` **36** 条、`cp-driver/SHA256SUMS` **20** 条、`stage2/SHA256SUMS` **66** 条：各从自己目录 `shasum -a 256 -c` → **全 OK**。
- **根 `v3/SHA256SUMS`**：**133 条全 OK**（`shasum -a 256 -c` rc=0），**0 条 out/、0 条 `__pycache__`**；覆盖 = v3 下所有文件（除 `out/`、`__pycache__`、`SHA256SUMS` 自身、以及新加的 `verify/`）；**与 disk 一致**。当前 **不含 `verify/`** → F04。
- 备注：root 133 条是 10:01 重建版本，`search` 未见根 SHA 的残留旧条目。

---

## 6. 文档复核（D01–D18）

**预测数字 vs engine（逐表解析，非抽查）**
- `EXPECTED-TABLE.md` §2 主表 16 行：gain、R/G、B/G、Y/128、相对 d0 的 3 列、相对 d8 的 3 列、名字 → 全对（4 位小数容差 1.1e-4）。
- `EXPECTED-TABLE.md` §3 Δ% 表 16 行 ×6 列（vs d0 / vs d8）→ 全对（2 位小数）。
- `EXPECTED-TABLE.md` §4 采样 9 行（d8,d0,d1,d4,d7,d9,d12,d15,d8b）→ 全对（3 位小数容差 6e-4）。
- `RUNBOOK.md` §4 判读表 8 行 → 全对；阈值串 `≤0.93 / ≥1.06 / ≤0.98 / ≥1.02` 与单调链 `d1 (0.914) … d15 (1.085)` 存在且与 engine 一致。
- `REPORT.md` §1.1 V3 表 16 行 → 名字/cfg/gain 全对；“12 行 cfg 变 / 4 行同”与 V2-B cfg 对比一致；V2-B 列 gain 也与 v2b 产物一致（如 d1 122,128,123；d15 128,122,127）。
- `README.md` §2 16 行 gain/名字 → 全对；§2 文案数字（d1 0.9141/0.9297/0.9767、d15 1.0847/1.0763/0.9436 等）全对。
- `v3-prediction-table.json` 16 行 & `full-table-7x16.json` 336 行 → 与 engine 一致；`manifest.profile_rows` 16 行 == 独立 16 行。

**RUNBOOK 路径**
- 15 个不同的绝对路径：10 个存在；仅 5 个“待生成 out 路径”不存在（`v3/cp-driver/out/v3-cponly-run1`、`v3/stage2/out/v3-ap-install-1`、`v3/out/v3-menu-test-1/photo`、`.../photo/d8.jpg`、`.../plate-measurements.json`）→ 正确（这些是上机后产生）。
- RUNBOOK 对 v2b 的引用只在 **只读起点核对**（§2.1 脚本读 v2b out）与 **不要用 v2b** 的警告里；所有真机命令都是 `round7/v3/...`；out 目录是 v3 的。`v3/out`、`v3/cp-driver/out`、`v3/stage2/out` 均不存在（没有“已上机”痕迹）。

**未上机声明 / 语义 / 状态**
- README「全离线构建；V3 尚未上真机」、REPORT「未执行」、RUNBOOK「本 runbook 未执行、未碰相机」、EXPECTED「未上真机」——4 份均写明；无任何 V3 真机 out / 照片 / 实测声称。
- default=8、neutral boot 下 `d0≡d8`（并明确“不能拿 d0==d8 判没生效”）在 README §0/§2、EXPECTED §1/§6、RUNBOOK §4 写给到位；d0/d8 语义（0=absolute {}、8=BOOT_DEFAULT）与 engine 一致。
- 当前 = CP+AP stock 的起点证据核对：v2b `cponly-result.json` = `ROLLED_BACK/stock/stock` + `cponly-rollback-verify` readback `7ae3e710…`；`s2-rollback-verify.json` PASS/stock，三件 equal_expected true（appFw `10eee311…`、UXC `9609ba79…` / `35f7f7ed…`）；`s2-rollback-wbi-drop.json` PASS（'2\n'→'0\n'，fresh_drop_log=1）；`s2-result.json` 确实仍 FAIL/`rollback:worker_result_not_ok` 且 `AP-ROLLBACK-INCIDENT.md` 存在 —— 文档把它定性为事故账面残留、不是当前状态：**核对属实**。

**矛盾 / 残留旧 sha**
- V2-B 旧 sha 在根文档里只出现在“已废/历史/对照”语境；无未标注的旧候选被当成 V3 使用。
- `measure_plate.py` 的 docstring 已是 V3 且数值一致；docs 说它“仍是 V2-B”——**是必改项 F02**。
- `v3/SHA256SUMS` 现状与 docs 描述不符——**必改项 F01**。
- verifier 未做 → **F03**。
- 除上述外未发现过度声称/自相矛盾。

---

## 7. 测试抽查（全部重跑；日志在 `evidence/logs/`）

| 套件（自己跑） | 结果 | 日志 |
|---|---|---|
| `v3/live/run_tests.py`（原地，只读） | **65/65 OK**（anchors 11 + live_engine 22 + tables 17 + contract 15；4.3 s） | `live-run_tests.txt` |
| `verify_candidate.py --dir out/studio211 --rebuild` ×2 | **47 checks / 0 failed** ×2 | `verify-studio211-run{1,2}.txt` |
| `verify_candidate.py --dir out/golden201 --rebuild` ×2 | **47 checks / 0 failed** ×2 | `verify-golden201-run{1,2}.txt` |
| 不带 `--rebuild`（两 variant） | 43 checks / 0 failed ×2 | `verify-*-norebuild.txt` |
| 自己 temp 重建（两 variant） | candidate 字节 + manifest 全等 | `recompute.json` C-*-25/26 |
| `v3/cp-driver/run_tests.py`（镜像） | unittest **42/42** + mock-session **41/41** → RESULT PASS | `cp-driver-run_tests.txt` |
| `cp_only_driver.py selftest`（镜像） | **113/113 PASS** | `cp-driver-selftest.txt` |
| `cp_only_driver.py check --candidate-name live_cp_v3` / `--windows …`（镜像） | 各 `check: PASS`（窗口 10/1241，diff 157/792） | `cp-driver-check-*.txt` |
| `v3/stage2/tests/run_tests.py`（镜像） | 9/10 步；**唯一失败 = SHA256SUMS（镜像路径导致，见 §0.2）**；内容：selftest **96/96**、check **48/48**、host_test **50/50**、worker host-shim **183/183**、probe **34/34**、driver mock **92/92**、ELF **57/57**（write 30 + probe 27） | `stage2-run_tests-mirror.txt`、`stage2-verify_stage2_elf-original.txt`、`stage2-run_tests-original.txt`（原树 10/10） |
| `stage2/tools/verify_roundtrip.py`（镜像） | **70/70 PASS** | `stage2-roundtrip.txt` |
| `cd v3 && shasum -a 256 -c SHA256SUMS` | **133/133 OK** | `root-shasum-check.txt` |
| `live` / `cp-driver` / `stage2` SHA | **36 / 20 / 66 OK** | `*-shasum-check.txt` |
| `cd v2b && shasum -a 256 -c SHA256SUMS` | **164/164 OK** | `v2b-shasum-check.txt` |

另：`manifest.checks` 30/30 true；`inspect_cp_live` 与 manifest inspect 一致。

---

## 8. v2b 未被本轮修改

- `cd work/screencolor-port/round7/v2b && shasum -a 256 -c SHA256SUMS` → **164/164 OK**（`v2b-shasum-check.txt`）。
- v2b `SHA256SUMS` 自身 mtime `2026-12-23 23:01:40`、sha `0a3389bf…`；其列出的 **164 个 SHA 覆盖文件无一个 mtime 晚于 2026-12-24 00:00**。
- 晚于 00:00 的文件只有 **25 个 `out/` 文件**（v2b 真机 / rollback / 事故恢复产物）与 **7 个 `__pycache__/*.pyc`**（解释器缓存）——均**不在** v2b SHA 覆盖内（`SHA256SUMS` 只收 `live/out` 候选等；不收 `out/` 与 `__pycache__`）。v2b docs/live/cp-driver/stage2 → 未改。
- 本次验收只写 `v3/verify/**`；未触碰 v2b 与 v3 其它目录。

---

## 9. 未验证 / 边界（如实）

- **V3 未上真机**：本次全部为离线复算/复核；没有 V3 的写入、冷启、readback、照片、R/G、B/G 实测。RUNBOOK 的预测是零噪声定点数理想值；真机需按 RUNBOOK §4 拍照判读。
- 未审 3000 行的 driver 全部代码逻辑；只核对 pin / windows / 协议 request 尺寸 / mock 测试 / offline 重放 + 真实文件往返。真机通路（G2 fastboot、G3 state 实写、G4 0x0164 路由）沿用前轮结论，本轮未新验。
- `measure_plate.py` 的像素测量算法未重跑（无 V3 照片；与 v2b 只差 docstring，已 diff）。
- 本次重点是“本轮 V3 的 16 档表/候选/UXC/pins/文档/测试”；delivery / round6 等其它目录不在范围。
- 根 `v3/SHA256SUMS` 尚未含 `verify/**`（F04，lead 收尾）。

---

## 10. 复现

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
# 1) 独立复算（当前仅 D-15 文档项 FAIL，退出码 1；写完文档+重建 root SHA 后应 206/206）
/usr/local/bin/python3 "work/screencolor-port/round7/v3/verify/recompute.py"

# 2) 自测（本人已跑；日志在 verify/evidence/logs/）
cd "work/screencolor-port/round7/v3/live"
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild

# 3) 子目录 SHA（各从自己目录跑）
for d in live cp-driver stage2; do (cd "work/screencolor-port/round7/v3/$d" && shasum -a 256 -c SHA256SUMS); done
cd "work/screencolor-port/round7/v3" && shasum -a 256 -c SHA256SUMS
cd "work/screencolor-port/round7/v2b" && shasum -a 256 -c SHA256SUMS
```

> `stage2/tests/run_tests.py` 会重写 `stage2/evidence/`，请用镜像跑（或跑完重生成 stage2/SHA256SUMS）；
> `v3/verify/recompute.py` 只写 `verify/evidence/recompute.json`，不写其它目录。

---

## 11. 证据清单（`v3/verify/`）

| 路径 | 内容 |
|---|---|
| `VERIFY-REPORT.md` | 本报告 |
| `verdict.json` | 机器可读结论：verdict、必改 F01–F04、关键数字、检查计数、证据 sha |
| `recompute.py` | 独立复算脚本（206 checks；唯一 FAIL=D-15 文档同步） |
| `evidence/recompute.json` | 全部 206 checks + 事实（16 档表/候选/UXC/pins/docs/sums/日志指纹） |
| `evidence/doc-fixes.json` | 必改清单（含 file:line、现文、必改） |
| `evidence/logs/*` | 重跑日志：live/cp-driver/stage2 自测、47×2×2、43×2、roundtrip、SHA 校验、v2b shasum、`STAGE2-MIRROR-NOTE.txt` |
| `SHA256SUMS` | 本 verify 目录自校验（生成后 `shasum -a 256 -c` 全 OK；不纳入 root，由 lead 重建 root 时纳入） |

**一句话**：V3 的 **16 档表 / 候选 / UXC / pins / 预测数字 / 测试 / v2b 未改** 独立复算全部通过（206 检查中 205 PASS），**唯一必改是根文档同步**——lead 10:01 已重建 root SHA 与更新 measure_plate 但 5 份根文档仍写旧状态；按 F01–F04 同步后即 **PASS**。

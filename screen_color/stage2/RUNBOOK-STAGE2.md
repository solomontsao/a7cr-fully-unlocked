# round7/v2b/stage2 RUNBOOK-STAGE2 — V2-B AP install / verify / rollback（`/usr` 三件）

> 2026-12-23 · task-74（R7-X）· `v2b-stage2-builder` · **离线交付；本 runbook 未执行、未碰相机**
> 适用：**Studio 2.11** 机身（`/usr` appFw stock `10eee311…`；UXC stock `9609ba79…` / `35f7f7ed…`）。
> 配套：`round7/v2b/RUNBOOK.md`（CP V2-B + 菜单测试判读 §4）。**本文件只写 AP 的 3 件**（appFw + 2×UXC）。
> driver：`.../round7/v2b/stage2/stage2_driver.py` · sha256 **`9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b`**
> 全量 sha 校验：`.../round7/v2b/stage2/SHA256SUMS`。
>
> ⛔ **不要用 `round7/stage2-remount/stage2_driver.py`**：它 pin 的 UXC 是 V2-A（`42e73a39…` / `62942a0f…`），
> 与 V2-B 新 UXC `c810ec67…` / `611a4b73…` 不符 → 会装错文案 / 在 before-sha 处被拒。也不要用更老的 `round7/stage2/`。
>
> **起点**：按 `round7/v2b/RUNBOOK.md` 已完成 **CP V2-B** 的 write → 冷启动 #1 → `cponly verify` **PASS**（§3.1–3.3）；
> 此刻 AP 仍是 stock（appFw `10eee311…`、UXC `9609ba79…`/`35f7f7ed…`）。若不确认 AP 是 stock → **先停，回 lead**。
> 本 runbook 对应 `v2b/RUNBOOK.md` 的 §3.4 / §3.5 / §3.6 / §3.9（`v2b/RUNBOOK.md` 已并入同一组命令；两处一致）。
>
> 所有命令都从 `cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"` 开始；路径全是绝对路径，照抄即可。

---

## ⚠️ 必读三件事

1. **AP verify `--expect candidate` 必须跑，不能跳！**（G4-redo 曾漏掉这一步。）
   `write` 的 in-session readback 不能代替冷启后的 `verify`；**没跑 `verify` 就没有 `s2-result.json` 的
   `verdict=PASS / final_state=candidate`**（会停在 `INCOMPLETE / awaiting_cold_boot_verify`），且菜单测试不算有效验收。
2. **`out` 必须是新目录** `.../v2b/stage2/out/v2b-ap-install-1`；已存在就 **停手**（不要复用/覆盖，不要 `--force`）。
3. **任一命令 `exit != 0` → 停手、不重试**（不重跑同一条、不 `--force`、不 `--no-readback`）；保留 `out/` + `events.jsonl`，看 `stop_reason` 回 lead。

---

## 0. 一页流程（衔接 `v2b/RUNBOOK.md`）

| # | 动作 | 输出 | 判定 |
|---:|---|---|---|
| 0 | 前置：CP V2-B verify PASS（`v2b/RUNBOOK.md` §3.3）| — | 后屏仍是 stock 中性；CP `5822a911…` |
| 1 | 离线预检（非 root，不碰相机）| `check` / `run_tests` / `shasum` | 见 §2 全 PASS |
| 2 | **AP install**（`write --plan install --wbi-drop`）→ **`v2b/stage2/out/v2b-ap-install-1`** | `s2-write.json` PASS；三件 = 候选 | §3 |
| 3 | **冷启动 #2**（手工）| 回 MSC `054c:0e86` | §4 |
| 4 | **AP verify `--expect candidate`**（**必跑**）| `s2-verify.json` PASS；`s2-result.json` = **PASS / candidate** | §5 |
| 5 | 菜单测试（`v2b/RUNBOOK.md` §3.7 / §4）| 照片 + `plate-measurements.json` | 按 v2b RUNBOOK 判读 |
| 6 | 回中性 → **AP rollback**（`rollback --wbi-drop`，同一 out）| `s2-rollback.json` PASS；三件 = stock | §6 |
| 7 | **冷启动 #3**（手工）| 回 MSC `054c:0e86` | §7 |
| 8 | **AP rollback-verify**（同一 out）| `s2-result.json` = **ROLLED_BACK / stock** | §8 |
| 9 | 接 `v2b/RUNBOOK.md` §3.12–3.14：回滚 CP → 冷启 #4 → CP rollback-verify | 两边 `ROLLED_BACK / stock` | v2b RUNBOOK |

**一句话判据**：步骤 1、2、4、6、8 全 exit 0；`s2-result.json` 依次 `INCOMPLETE → PASS(candidate) → INCOMPLETE → ROLLED_BACK(stock)`；
三件 sha/size 与 §9 表一致；**verify 一定在冷启后跑过**。

---

## 1. 本次会写什么（台账）

| 目标（`/usr` 内）| before（stock）| after（V2-B 候选）| 窗口 |
|---|---|---|---|
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a`（99,960,744 B）| `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`（99,960,744 B，**未变**）| 14 窗 / 255 B |
| `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100 B）| **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（**158,964 B**）| 3 窗：2 编辑 46 B + append 864 B @158,100 |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300 B）| **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（**139,180 B**）| 3 窗：2 编辑 46 B + append 880 B @138,300 |

- 写通道：`a7apwrite.so`（sha `8ee1254f…`，**与 stage2-remount 同一 worker**）在 open 前 `mount(MS_REMOUNT, rw)`、
  写后（无论成败）回 `ro`（`/usr`；报告 `/tmp/jiritsu/a7cr.s2.remount` `A7S2M001` 896 B）；`A7S2R001` 256 B 写结果不变。
- **不写**：`/cp`（由 `v2b/cp-driver/cp_only_driver.py` 单独负责）、`live_state`、NOR、nflasha1、`/setting`。
- ext2：EN 需分配 **1** 个新数据块（155→156 块，i_blocks 312→314）；ZH 不分配（136 块，i_blocks 274 不变）；appFw 不变。
- 三个 request 大小：appFw 862 B、UXC EN 1,132 B、UXC ZH 1,148 B（install/rollback 合计 3,142 B）。

---

## 2. 离线预检（非 root，不碰相机；先跑）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" check

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/tests/run_tests.py"

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2"
shasum -a 256 -c SHA256SUMS
```

期望：

- `check` → **`[s2] check: 48/48 PASS`**（plan install/rollback/zero-change 均 valid；requests 862/1132/1148；whitelist 11）
- `selftest` → **`selftest: 96/96 PASS`** / `RESULT: PASS`
- `tests/run_tests.py` → **`steps: 10/10 PASS`** / `RESULT: PASS`（含 `SHA256SUMS -c`）
- `shasum` → 全 `OK`

**任何一条 FAIL → 不要开始真机。**

---

## 3. AP install（sudo；一条命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" write \
    --plan install \
    --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

**期望（全部满足）**：**exit 0**；输出末尾出现
`[s2] write step: PASS stop_reason=OK` 与 `NEXT: cold boot … verify --expect candidate …`。

- `out/v2b-ap-install-1/s2-write.json`：`status=PASS`、`stop_reason=OK`、`plan=install`、`variant=studio211`、
  `targets=[appfw,uxc_en,uxc_zh]`。
  - `s2-plan.json` 的 3 条 `before_sha256` → `after_sha256` 分别 = §1 表（`10eee311…→262977cd…`、`9609ba79…→c810ec67…`、`35f7f7ed…→611a4b73…`）。
  - `results` 3 个 `status=0`：
    - `appfw`：`writes=14`、`readback_windows_ok=14`、`readback_bytes=255`、`after_sha256=262977cd…`
    - `uxc_en`：`writes=3`、`readback_windows_ok=3`、`readback_bytes=910`、`after_sha256=c810ec67…`、`file_size_after=158964`
    - `uxc_zh`：`writes=3`、`readback_windows_ok=3`、`readback_bytes=926`、`after_sha256=611a4b73…`、`file_size_after=139180`
  - `remount.<t>`（3 个）：`status=0 (OK)`、`rw_errno=0`、`ro_errno=0`、`rw_verified=1`、`ro_verified=1`；
    `s2-remount-appfw.bin` / `s2-remount-uxc_en.bin` / `s2-remount-uxc_zh.bin` 各 896 B。
  - `readback.all_ok=true`、`expected_state=candidate`；`readback.targets.uxc_en.i_blocks_sectors=314`（+2 = 1 新块）、
    `uxc_zh.i_blocks_sectors=274`；三件 sha/size = 候选。
- `s2-wbi-drop.json`：`status=PASS`。
- `s2-result.json`：**`verdict=INCOMPLETE`、`stop_reason=awaiting_cold_boot_verify`**（**这是正常的**，等着冷启后 verify）。

**exit != 0 → 停手**（不重复写；保留 out + events；看 `s2-write.json.stop_reason` → §10 / 回 lead）。
**写事务期间不要拔线、不要断电、不要关机。**

---

## 4. 冷启动 #2（手工；AP install 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认电脑能看到 MSC 054c:0e86（唯一一台）
```

---

## 5. AP verify `--expect candidate`（**必跑！G4-redo 曾漏**；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" verify \
    --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

**期望（全部满足）**：**exit 0**；`[s2] verdict=PASS stop_reason=OK … final_state=candidate`。

- `s2-verify.json`：`status=PASS`、`expected_state=candidate`；`readback.all_ok=true`；`readback.targets`：
  - `appfw`：`sha256=262977cd…`、`size=99960744`、`equal_expected=true`
  - `uxc_en`：`sha256=c810ec67…`、`size=**158964**`、`equal_expected=true`
  - `uxc_zh`：`sha256=611a4b73…`、`size=**139180**`、`equal_expected=true`
- `s2-result.json`：**`verdict=PASS`、`final_state=candidate`**（`step_status`：write/wbi_drop/verify 均 PASS）。

**verify FAIL / exit != 0 → 停手，不进入菜单测试**；不要重写、不 `--force`；保留 out 与 `events.jsonl`，看
`s2-verify.json.stop_reason`（如 `readback_mismatch`）→ 回 lead。

> **提醒：这一步不跑，后面 `s2-result.json` 永远不会变成 `PASS / candidate`；菜单测试结果也不算通过验收。**

---

## 6. 菜单测试 → 回中性 → AP rollback（sudo；`--wbi-drop`）

菜单测试（**此时 AP 已装，才做**）：完全按 `round7/v2b/RUNBOOK.md` §3.7 与 §4 执行 ——
`设置 > ★可访问性 > 屏幕色彩调节`；`色温 标准(0)` + **`色彩模式 8`（原厂直通）** 基线 d8 → **1 → 4 → 7 → 9 → 12 → 15** → 8（d8b）；
每档回主菜单大灰板拍 1 张；照片放 `.../round7/v2b/out/v2b-menu-test-1/photo/`，用 `v2b/measure_plate.py` 量化。
（**先把 stored `色彩模式` 设 8 / `色温` 标准**；`屏幕色彩调节` 开关始终「关」是 voice lock 预期，不要反复试。）

**回中性**：菜单里 `色彩模式` 设回 **8**、`色温` 设回 **标准（0）** → 按 MENU 回主菜单页拍 d8b（应与 d8 差 <±3%）。

**回滚 AP**（无论菜单测试结果如何都要回滚；除非 §10「停手」要求先取证）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback \
    --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

**期望（全部满足）**：**exit 0**；`[s2] rollback step: PASS stop_reason=OK`；`NEXT: cold boot … rollback-verify …`。

- `s2-rollback.json`：`status=PASS`；3 个 `results` `status=0`，`after_sha256` 回 stock（`10eee311…` / `9609ba79…` / `35f7f7ed…`）；
  `uxc_en` writes=**2**（截断窗不 pwrite）、`uxc_zh` writes=2、`appfw` writes=14；`file_size_after` 158,100 / 138,300。
- `remount.<t>` 3 个 `status=OK`、`rw_verified=1`、`ro_verified=1`；`readback.all_ok=true`、`expected_state=stock`；
  `readback.targets.uxc_en.i_blocks_sectors=312`（回 stock）。
- `s2-rollback-wbi-drop.json`：`status=PASS`。
- `s2-result.json`：`verdict=INCOMPLETE`、`stop_reason=awaiting_rollback_cold_boot_verify`（正常，等冷启后 rbv）。

**exit != 0 → 停手**（不重复写；保留 out；看 `stop_reason`，回 lead）。

> 此时 CP 仍是 V2-B 候选（`5822a911…`）；下一步回滚 CP（`v2b/RUNBOOK.md` §3.12）→ 冷启动 #4 → CP rollback-verify（§3.13–3.14）。

---

## 7. 冷启动 #3（手工；AP rollback 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

---

## 8. AP rollback-verify（只读；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

**期望（全部满足）**：**exit 0**；`[s2] verdict=ROLLED_BACK stop_reason=OK … final_state=stock`。

- `s2-rollback-verify.json`：`status=PASS`、`expected_state=stock`、`readback.all_ok=true`；三件 `equal_expected=true`：
  appFw `10eee311…`（99,960,744）、UXC EN `9609ba79…`（158,100）、UXC ZH `35f7f7ed…`（138,300）。
- `s2-result.json`：**`verdict=ROLLED_BACK`、`final_state=stock`**、`exit_code=0`；`step_status` = write / wbi_drop / verify /
  rollback / rollback_wbi_drop / rollback_verify **6 个全 PASS**；`recovery` 无异常。

**FAIL → 停手、只读取证**；不要再次写；回 lead。

**接着**：按 `v2b/RUNBOOK.md` §3.12 回滚 CP（`--wbi-drop`）→ §3.13 冷启动 #4 → §3.14 CP rollback-verify。
最终两边都应为 `ROLLED_BACK / stock`。

> 注：本文件 §7 的冷启动 #3 只用于 AP rollback-verify；CP 回滚与冷启动 #4 在 `v2b/RUNBOOK.md` §3.12–3.14。统一顺序（G4-redo 真机验证过）：**AP rollback → 冷启 #3 → AP rbv → CP rollback → 冷启 #4 → CP rbv**。

---

## 9. 关键 sha 速查

| 项 | sha256 |
|---|---|
| **stage2 driver** | `9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b` |
| stage2 abi | `90aefad32fbe85cda17b02731b2ecc6e0a503717f96a25d8b707191bafd30b99` |
| stage2 manifest | `f70da1a99ce1ad3e8d86ce018d8cb74fca63b229705a4100226323763d0da6f4` |
| a7apwrite.so（worker）| `8ee1254f59cd547d90589deb39d9ad9ccfc9df7be9bd6e1c84f8ccc1546b6415` |
| a7remountprobe.so | `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d` |
| appFw stock / candidate | `10eee311…` / `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| UXC EN stock / **V2-B candidate** | `9609ba79…`（158,100 B）/ **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（**158,964 B**）|
| UXC ZH stock / **V2-B candidate** | `35f7f7ed…`（138,300 B）/ **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（**139,180 B**）|
| CP V2-B（配套）| `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b` |
| 全量 sha | `.../round7/v2b/stage2/SHA256SUMS`（`shasum -a 256 -c`）|

---

## 10. 判读 / 停手（按 `stop_reason`；**任何 FAIL 先停，不重试**）

退出码：`0` OK · `2` preflight 拒绝（未写）· `3` 协议/传输/主机 IO 中断（**结局未知**）· `4` 校验不匹配/步骤 FAIL · `130` 中断。

| `stop_reason`（看 `s2-write.json` / `s2-rollback.json`）| 含义 | 动作 |
|---|---|---|
| `euid_not_root` | 忘记 `sudo -E`（**未碰相机**）| 停手；用**新** out（如 `…-2`）前回 lead（旧 out 已写失败 JSON，不要 `--force`）|
| `out_dir_not_empty` | out 已有旧证据 | 停手；不要 `--force`；回 lead 用新 out |
| `leftover_tmp_jiritsu` | 相机 `/tmp/jiritsu` 有残留（未写）| 停手；不要自行 clean；回 lead（必要时 lead 决定 `--cleanup-leftovers`）|
| `remount_rw_failed` | `/usr` remount rw 失败（EPERM…）；**未 open 目标、0 写入** | 停手；看 `results.<t>.errno_value` / `remount.<t>.rw_errno`；回 lead（可重跑 `remount-probe`，见附录）|
| `remount_ro_failed` | 写完成但**回 ro 失败**（`/usr` 可能留 rw）| **停手，不继续**；不写任何东西；冷启（fstab 重新 ro）后再查；回 lead |
| `remount_report_missing` / `_malformed` / `_stale` / `_check_failed` | `A7S2M001` 报告异常 | 停手；核对 worker sha；回 lead |
| `worker_result_not_ok`（status 9/10/12/13/14/15/16/20/21…）| worker 失败；多数已自动回滚（看 `rollback_status`）| 停手；看 `s2-result-<t>.bin` / `results.<t>`；回 lead |
| `result_validation_failed` | worker 返回 0 但契约检查不过 | 停手；回 lead |
| `readback_mismatch`（write 或 verify）| 同会话/冷启后读回与期望不符 | **停手**；不重写；不进入菜单；回 lead（verify 阶段则不要继续）|
| `request_staged_mismatch` / `result_missing` / `result_malformed` | 传输/结果问题（未确认写入）| 停手；保留 events；回 lead |
| verify exit 4 / `readback_mismatch` | 冷启后三件不是候选 | **停手，不进入菜单测试**；回 lead（是否回滚由 lead 定）|
| rollback 的 `worker_result_not_ok` / `prior_write_evidence_missing` | 回滚失败/前置证据缺 | 停手；保留 out；回 lead |

**通用**：

- 写入事务期间（AP install / AP rollback）：**不要拔线、不要断电、不要关机**。
- 后屏出现 **黑屏 / 花屏 / 不认卡 / 0D68 / 0E86 不可达** → 停手、只读取证；能连 MSC 就照 §6→§8 回滚，否则回 lead（G2 仅纸面）。
- **AP install 部分成功（exit 4，某 target 已 status=0）**：停手，**不要重跑 write**；保留 out 与 `events.jsonl`；回 lead。
  若 lead 决定回滚，用 §6 的 `rollback --wbi-drop --out <同一 out>`——driver 会按 `s2-write.json.results` 中 `status=0` 的
  target 自动做 partial rollback（`partial_rollback_auto_targets`）。
- **不要**：`--force`、`--no-readback`、手动改文件、重复发写、自行换 UXC/worker。

---

## 11. 附录：可选命令

**（可选）remount 能力探针** — 上一次 G1-AP 已 PASS（`round7/stage2-remount/G1AP-RESULT.md`：`/usr` 可 rw→ro），
G4 两次 AP install 也走同一 worker；**本轮无需重跑**。若怀疑挂载状态，可只读探针（不写数据字节）：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" remount-probe \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-remount-probe-1"
```

期望：exit 0、`status=PASS`、`report.status=0`、`rw_errno=0`、`rw_verified=1`、`open_rw_errno=0`、`ro_errno=0`、
`ro_verified=1`、`open_ro_errno=30 (EROFS)`。

**（可选）离线重聚合**（无相机；当 `s2-result.json` 缺失/想重算时）：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" status \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

**（可选）安装后检查 `s2-result.json` 期望**：`verdict=PASS` / `final_state=candidate` / `expected_after_sha256` 三件 = 候选；
回滚后 `verdict=ROLLED_BACK` / `final_state=stock`。

---

## 12. 收尾（全部完成后交 lead）

- [ ] `v2b/stage2/out/v2b-ap-install-1/`：`s2-write.json`、`s2-wbi-drop.json`、**`s2-verify.json`（必须有！）**、
      `s2-rollback.json`、`s2-rollback-wbi-drop.json`、`s2-rollback-verify.json`、`s2-result.json`（`verdict=ROLLED_BACK`）、
      `s2-request-*.bin`、`s2-result-*.bin`、`s2-remount-*.bin`（896 B）。
- [ ] 照片 + `menu-log.md` + `plate-measurements.json`（`v2b/out/v2b-menu-test-1/`；按 v2b RUNBOOK §4）。
- [ ] `s2-result.json` 里 `verdict` 轨迹：`INCOMPLETE → PASS(candidate) → INCOMPLETE → ROLLED_BACK(stock)`；
      **确认曾真正跑过 `verify --expect candidate` 且 PASS**。
- [ ] CP rollback-verify 也 PASS（`v2b/cp-driver/out/v2b-cponly-run1/` 的 `cponly-result.json` = ROLLED_BACK / stock）。
- [ ] 任何 FAIL：交 `events.jsonl` 末尾 + 对应 step JSON + `stop_reason`。

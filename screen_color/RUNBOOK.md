# round7/v3 RUNBOOK — V3 真机执行（16 档 V3 tint 映射；0 原厂直通 · 8 固件默认 · 默认显示 8）

> 2026-12-24 · task-89（R7-V3C）· `v3-docs-writer` · 构建时为全离线准备；**发布快照（task-92）已按 2026-12-24 最终执行结果同步**
> 适用：**Studio 2.11** 机身（`/cp/cpapp-b.bin` stock `7ae3e710…`；`/usr` appFw stock `10eee311…`；
> UXC stock `9609ba79…` / `35f7f7ed…`）。
> **起点（已核实）**：执行前相机为 **AP + CP 均 stock**（证据见下）→ 本轮**从「CP V3 write」开始**；**不要再跑任何 v2b rollback**。
> **最终结果（2026-12-24）**：CP V3 write → 冷启 → verify **PASS**；AP V3 install → 冷启 → verify **PASS**；**菜单拍照测试按机主指示跳过**（无照片）；**验收完成**；**设备 = V3 candidate、未回滚**（`rollback=null`；§3.9–3.14 回滚步骤保留，由机主自行执行）。详见 `ACCEPTANCE.md`。
> 若你不能确认相机是 stock → **先停**，回报 lead（§2.1 有只读核对脚本）。
> **所有命令都从 `cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"` 开始；路径全是绝对路径，照抄即可。**
> 本轮**只写** `/cp/cpapp-b.bin`（10 窗 / 1241 B）与 `/usr` 三件（appFw + 2×UXC）；
> **不写 state**（`0x4800..0x4840` 保持 stock-zero）、不写 NOR / nflasha1 / setting。


> **状态更新（2026-12-24，最终）**：V3 真机运行完成 —— CP+AP write/verify **PASS**；**菜单拍照测试按机主指示跳过**；**验收完成**（机主宣布）。
> 设备当前为 **V3 candidate、未回滚**。**实际执行**：§0 步骤 1–8 已完成（见 `ACCEPTANCE.md` 时间线、`cp-driver/out/v3-cponly-run1/`、`stage2/out/v3-ap-install-1/`）；步骤 9（菜单测试）跳过；步骤 10–15（回滚）**未执行**。
> 本文件运行前部分的「未执行 / 尚未上真机」等表述为当时快照；最新状态见 `ACCEPTANCE.md`。**包内路径注**：本文件是 `v3/RUNBOOK.md` 的发布快照副本；文中 `v3/…` 路径在包内对应 `screen_color/…`；包内 `SHA256SUMS` 已按包布局重建（见 `README.md` §5）。

---

## 当前状态（最终）：**V3 candidate 已装、未回滚**；执行起点 = **AP + CP stock**

> **最终状态（2026-12-24）**：CP `7e6b3763…`、appFw `262977cd…`、UXC `fdee59ba…` / `39b84476…`；`cponly-result.json` / `s2-result.json` = `PASS / final_state=candidate`、`rollback=null`。
> 下表「就绪」为构建时快照；实际执行结果以 `ACCEPTANCE.md` 为准。**菜单测试已跳过（无照片）；回滚步骤（§3.9–3.14）尚未执行，机主自行执行。**

| 部分 | 驱动 | 状态 |
|---|---|---|
| CP V3 write → 冷启 → verify → rollback → 冷启 → rbv | `v3/cp-driver/cp_only_driver.py`（`5bcaff10…`） | **write / 冷启 / verify = PASS（已执行）**；rollback 未执行（§3.12–3.14 保留） |
| AP（appFw helper + **V3 2×UXC**）install / verify / rollback / rbv | `v3/stage2/stage2_driver.py`（`3251ede3…`） | **install / 冷启 / verify = PASS（已执行）**；rollback 未执行（§3.9–3.11 保留） |
| 菜单测试 | §3.7 / §4 | **按机主指示跳过**（无照片；不声称 PASS） |

**起点证据（2026-12-24 09:35 CST 后状态；只读）**：

| 项 | 值 / 文件 |
|---|---|
| CP | `v2b/cp-driver/out/v2b-cponly-run1/cponly-result.json` → `verdict=ROLLED_BACK`、`final_state=stock`、`verified_state=stock`；`cponly-rollback-verify.json` readback = `7ae3e710…` |
| AP | `v2b/stage2/out/v2b-ap-install-1/s2-rollback-verify.json` → **PASS**（`expected_state=stock`；三件 `equal_expected=true`：appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`；27 窗 / 226,492,416 B） |
| WBI | `v2b/stage2/out/v2b-ap-install-1/s2-rollback-wbi-drop.json` → PASS（`wbi.before_mode "2\n"` → `after_mode "0\n"`；`fresh_drop_log=1`） |
| 事故记录 | `v2b/stage2/out/v2b-ap-install-1/AP-ROLLBACK-INCIDENT.md`（09:22–09:35 的 wbi-drop 超时 → 恢复成功；见 §6-D） |

> ⚠️ **不要被旧的 `s2-result.json` 吓到**：`v2b/stage2/out/v2b-ap-install-1/s2-result.json` 的聚合仍是
> `FAIL / rollback:worker_result_not_ok` —— 那是 09:23 wbi-drop 超时 + 09:25 重跑 rollback 被 `BEFORE_SHA` 拒（0 写入）的**账面假象**；
> 实际 AP 三件 = stock（`s2-rollback-verify.json` PASS + `AP-ROLLBACK-INCIDENT.md` 的恢复结果）。**不是当前状态**，不要据此重跑 v2b rollback。
> 本轮**不用** v2b 的 out（新 out = `v3/cp-driver/out/v3-cponly-run1`、`v3/stage2/out/v3-ap-install-1`）。

> ⛔ **不要用** `round7/v2b/`、`round7/stage2-remount/`、`round7/v2/`、`round7/stage2/` 的任何 driver / UXC / cpapp：
> 它们分别 pin V2-B / V2-A 旧候选（旧 cppapp / 旧 UXC）。`round7/cp-only/` 也是旧候选。
> **只用 `round7/v3/` 的 `live/out/studio211`、`cp-driver`、`stage2`**。

---

## 0. 一页流程

> **执行结果（2026-12-24）**：步骤 1–8 已执行且 PASS；步骤 9（菜单拍照测试）按机主指示跳过；步骤 10–15（回滚）**未执行**（`rollback=null`）。下表保留原流程，供机主后续按 §3.9–3.14 回滚。

| # | 动作 | 输出 / 判定 |
|---:|---|---|
| 0 | 只读核对当前 = stock（§2.1） | CP `ROLLED_BACK/stock`；AP rbv PASS；三件 stock |
| 1 | 离线预检（非 root） | 全 PASS（§2） |
| 2 | **CP V3 write**（`--wbi-drop`）→ `v3/cp-driver/out/v3-cponly-run1` | `cponly-write.json` PASS；after = **`7e6b3763…`** |
| 3 | **冷启动 #1**（手工） | 回 MSC `054c:0e86` |
| 4 | **CP verify** | `cponly-verify.json` PASS；readback = **`7e6b3763…`**；屏幕应保持 stock 观感（state=0 → display 8 固件默认 → neutral） |
| 5 | **AP install**（`write --plan install --wbi-drop`）→ `v3/stage2/out/v3-ap-install-1` | `s2-write.json` PASS；appFw `262977cd…` + **V3 UXC** `fdee59ba…` / `39b84476…` |
| 6 | **冷启动 #2**（手工） | 回 MSC `054c:0e86` |
| 7 | **AP verify `--expect candidate`**（**不要跳过**） | `s2-verify.json` PASS；三件 = 候选（UXC 新 sha/size） |
| 8 | **菜单测试**（§4）：`色温 标准(0)` + **`色彩模式 8`（固件默认）** 基线 → **0**（原厂直通；应 = d8）→ **1 → 4 → 7 → 9 → 12 → 15** → 8 | 每档主菜单灰板拍照；见 §4 判读表（V3 幅度约 V2-B 的 2 倍） |
| 9 | **回中性**：色彩模式 **8**、色温 标准 0 | 屏幕回 stock 中性（拍 d8b） |
| 10 | **回滚 AP**（`stage2_driver.py rollback --wbi-drop`） | `s2-rollback.json` PASS；三件 after = stock |
| 11 | **冷启动 #3**（手工） | 回 MSC `054c:0e86` |
| 12 | **AP rollback-verify** | `s2-rollback-verify.json` PASS；`s2-result.json` → `ROLLED_BACK` / stock |
| 13 | **回滚 CP**（`cp_only_driver.py rollback --wbi-drop`） | `cponly-rollback.json` PASS |
| 14 | **冷启动 #4**（手工） | 回 MSC `054c:0e86` |
| 15 | **CP rollback-verify** | `cponly-result.json` → `ROLLED_BACK`、`final_state=stock` |

**通过判据（一句话）**：步骤 1–7、10–15 全 exit 0；**菜单里 8 = 固件默认 = stock 中性（与 d8b 回中性一致）、0 = 原厂直通 = 与 d8 同观感**；
**1/4/7 偏绿（R/G、B/G 从 0.914 到 0.992），9/12/15 偏品（R/G 1.008 → 1.085），顺序单调** → **V3 PASS**。

> **V3 幅度**：d1 R/G ×0.914（R −8.6%、B −7.0%）、d15 R/G ×1.085（G −7.8%）、B/G ×1.076；
> 比 V2-B（0.953 / 1.049）大近一倍 → 肉眼两端应明显可辨；仍**建议照片量化**（§4），不要只凭「有没有变」。
> ⚠️ **0 与 8 在本构建（neutral boot）数值相同**（都 128/128/128、gamma 0）→ 两者观感应一致；**不要**把「d0 = d8」当失败（见 §4 注）。

---

## 1. 本次会写什么（台账）

| 目标 | 本次写入 | before（stock） | after（V3 候选） |
|---|---|---|---|
| `/cp/cpapp-b.bin` | V3 `live_cp_v3`：`/cp` 10 窗 / 1241 B（157 diff runs / 792 B，只在 7 hook 字 + 176 B cave + 1044 B live_code） | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** |
| `/usr/lib/appFw.so` | appFw 候选（与 V2-B 相同；V3 不改 AP 代码） | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`（未变） |
| `/usr/share/app/string_english_func_j.uxc` | **V3 UXC EN**（模式0为原厂直通 / V3 阶梯） | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100 B） | **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（**158,972 B**） |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | **V3 UXC ZH** | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300 B） | **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（**139,172 B**） |

- V3 相对 V2-B：**只改 16 档 tint 表**（live_code 内 16 B / 15 段）+ **2 条 UXC 文案**（+872 B 尾部 append；EN +8 B / ZH −8 B）；
  hook / cave / 机器码 / state / boot cfg 不变（`BOOT_PROFILE_RAW=7`、`BOOT_TEMP_RAW=4`）。
- 候选 boot cfg：`flags 0xA1`（through=1、无 MAT2）、gain 128/128/128、gamma `(0,0,0)`、identity；**state==0 → color_idx 7 →
  display 8 = 固件默认（BOOT_DEFAULT）**（默认 boot = neutral → 原厂观感）；**display 0 = 原厂直通（absolute `{}`）**。
- **不写**：`live_state`（`0x4800..0x4840` 必须保持 stock-zero）、`/setting`、nflasha1、NOR。
- （构建时风险提示；**最终菜单测试已跳过、未实测**）**stored setting 提醒**：V2-B 菜单测试最后停在 **d15**（无复位记录）→ 装 V3 AP 后冷启，AP helper 会把 stored 值发给 CP →
  CP 按 V3 解释 = **display 15 = 偏品 M+6（整屏偏品）**。这是**预期**，不是故障；§3.7 先把 `色彩模式` 设 8、`色温` 设 标准。
  **菜单显示数字 = display；内部 0x7d3 raw 是反序的（`display = 15 − raw`；菜单 8 ↔ raw 7）**。

---

## 2. 离线预检（非 root、不碰相机；先跑）

### 2.1 只读核对「当前 = stock」（先做）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 - <<'PY'
import json
from pathlib import Path
ws = Path("/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev")
r = ws / "work/screencolor-port/round7/v2b"
cp = json.loads((r / "cp-driver/out/v2b-cponly-run1/cponly-result.json").read_text())
ap = json.loads((r / "stage2/out/v2b-ap-install-1/s2-rollback-verify.json").read_text())
wbi = json.loads((r / "stage2/out/v2b-ap-install-1/s2-rollback-wbi-drop.json").read_text())
t = ap["readback"]["targets"]
print("CP :", cp.get("verdict"), cp.get("final_state"), cp.get("verified_state"))
print("AP :", ap.get("status"), ap.get("expected_state"),
      *[t[k]["sha256"][:12] for k in ("appfw", "uxc_en", "uxc_zh")])
print("WBI:", wbi.get("status"), repr(wbi.get("wbi", {}).get("before_mode")), "->",
      repr(wbi.get("wbi", {}).get("after_mode")), "fresh_drop_log=", wbi.get("wbi", {}).get("fresh_drop_log"))
assert cp.get("verdict") == "ROLLED_BACK" and cp.get("final_state") == "stock"
assert ap.get("status") == "PASS" and ap.get("expected_state") == "stock"
assert all(t[k]["equal_expected"] for k in ("appfw", "uxc_en", "uxc_zh"))
assert wbi.get("status") == "PASS" and wbi["wbi"]["after_mode"].strip() == "0"
print("START STATE: CP+AP STOCK OK")
PY
```

期望：`CP : ROLLED_BACK stock stock` / `AP : PASS stock 10eee311fd25 9609ba795f4c 35f7f7eda7f2` /
`WBI: PASS '2\n' -> '0\n' fresh_drop_log= 1` / `START STATE: CP+AP STOCK OK`。
**若 assert 失败 → 停手，回 lead**（不要自己跑 v2b rollback）。
（旧的 `v2b/.../s2-result.json` 聚合可能仍是 `FAIL`，属事故账面残留；不看它，以上方 `s2-rollback-verify.json` + `cponly-result.json` 为准。）

### 2.2 离线预检命令

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" check

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/tests/run_tests.py"

shasum -a 256 -c "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/SHA256SUMS"
shasum -a 256 -c "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/SHA256SUMS"
shasum -a 256 -c "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/SHA256SUMS"
```

> 上面 `shasum -c` 用的是**子目录**的 `SHA256SUMS`。根 `v3/SHA256SUMS` 已由 lead 重建（162 条，全 OK；排除 `out/`，含 `verify/`）也可用。

期望（全部满足）：

- `cp-driver/run_tests.py` → `unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → **`RESULT: PASS`**
- `cp_only_driver.py selftest` → **`selftest: 113/113 PASS`** / `RESULT: PASS`
- `cp_only_driver.py check` → **`check: PASS — candidate=live_cp_v3 sha256=7e6b37639f009c44… windows=10 bytes=1241 diff_runs=157 diff_bytes=792`**
- `v3/live/run_tests.py` → **`Ran 65 tests ... OK`**（anchors 11 + live_engine 22 + tables 17 + contract 15）
- `stage2_driver.py check` → **`48/48 PASS`**；`selftest` → **`96/96 PASS`**；`stage2/tests/run_tests.py` → **`10/10 步 PASS`**
- 三个子目录 `shasum -a 256 -c` → 全 `OK`（live 36 / cp-driver 20 / stage2 66 条）

可选（更全，仍非 root）：`.../v3/live/verify_candidate.py --dir .../v3/live/out/studio211 --rebuild` → **47 checks / 0 failed**（golden 同 47/47；不带 `--rebuild` 43）。
**预检任何一条 FAIL → 不要开始真机。**

---

## 3. 真机步骤（完整绝对路径命令；逐条照抄）

> 约定：以下 `out` 目录都必须是**新目录**（不存在）。若已存在（上次中断）→ **停手**，不要复用，回 lead。
> `out` 里不要手工放东西；照片另放 §4 的 `v3/out/v3-menu-test-1/photo/`。
> **绝不加 `--force` / `--no-readback`**；**任何一步 exit != 0 → 停手，不重试**（先看 §6）。

### 3.1 CP V3 write + WBI drop（sudo；一条命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" write \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin" \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1" \
    --wbi-drop
```

期望：**exit 0**；`.../out/v3-cponly-run1/cponly-write.json`：`status=PASS`、`stop_reason=OK`；
`request`: `window_count=10`、`window_bytes=1241`、`flags=0`（request 2,770 B）；
`result.before_sha256=7ae3e710…` → `result.after_sha256=7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`；
`writes=10`、`readback_windows_ok=10`、`readback_bytes=1241`、`rollback_status=0`；同会话 `readback.sha256 == 7e6b3763…`；
`cponly-wbi-drop.json` PASS；`cponly-result.json` 此时应是 `verdict=INCOMPLETE`、`stop_reason=awaiting_cold_boot_verify`（正常）。

**exit != 0 → 停手**（不重复写），保留 `out/v3-cponly-run1/`，回 lead。

### 3.2 冷启动 #1（手工）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认电脑能看到 MSC 054c:0e86（唯一一台）
```

### 3.3 CP verify（只读；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1"
```

期望：**exit 0**；`[cponly] verdict=PASS …`；`cponly-verify.json` `status=PASS`；
`readback.sha256 == 7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`、`equal_expected=true`、`equal_stock=false`；
`cponly-result.json`：`verdict=PASS`、`final_state=candidate`、`verified_state=candidate`。

→ **马上看后屏**：应**保持 stock 观感**（无整屏偏色；此时 AP 还是 stock，菜单还没出现；state=0 → display 8 固件默认 → neutral）。
**verify FAIL → 停手，不进入 AP install。**

### 3.4 AP install（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" write --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：**exit 0**；`s2-write.json` PASS；三件 after = 候选（appFw `262977cd…`、UXC EN `fdee59ba…` 158,972 B、UXC ZH `39b84476…` 139,172 B）；
`readback`：`uxc_en.readback_bytes=918`、`uxc_zh.readback_bytes=918`、`appfw.readback_bytes=255`；
`uxc_en.i_blocks_sectors=314`（+2，1 新块）、`uxc_zh.i_blocks_sectors=274`（不变）；`file_size_after` 158,972 / 139,172；
三件 `remount.<t>.status=OK`（rw_verified=1 / ro_verified=1）；`s2-wbi-drop.json` PASS；
`s2-result.json` 此时 `INCOMPLETE / awaiting_cold_boot_verify`（正常，等冷启 verify）。
**FAIL → 停手**（看 `stop_reason`）；详见 `stage2/RUNBOOK-STAGE2.md`。

### 3.5 冷启动 #2（手工；AP install 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.6 AP verify `--expect candidate`（**必做；G4-redo 曾漏**）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" verify --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：`s2-verify.json` PASS、`expected_state=candidate`；`readback.targets`：
`appfw.sha256=262977cd…`（99,960,744 B）、`uxc_en.sha256=fdee59ba…`（**158,972 B**）、`uxc_zh.sha256=39b84476…`（**139,172 B**），
三者 `equal_expected=true`；`s2-result.json` `verdict=PASS`、`final_state=candidate`。
**FAIL → 停手**（不进入菜单测试），回 lead。

> **此时屏幕可能已经偏品（= display 15 / M+6）**：那是 V2-B 菜单测试留下的 stored 值（d15）被 AP helper 重发所致（见 §1 提醒）。
> **不是 verify 失败**，也**不是 V3 表错** → 直接进入 §3.7，先设 `色彩模式=8`、`色温=标准` 即回中性。

### 3.7 菜单测试（核心；每档拍照，见 §4）

进入：`设置 > ★可访问性 > 屏幕色彩调节`。应看到三行：开关（`0x7d1`，**始终「关」是预期**——voice lock 设计，别反复试）、
`色温 (A-B)`、`色彩模式 (0-15)`。

> ⚠️ **先把 stored setting 归位到 8**：如果菜单里当前 `色彩模式` **不是 8**（历史残留，如 V2-B 测完留下的 15），
> **先把 `色彩模式` 设成 8（固件默认）、`色温` 设成 标准（0）**；**之后冷启会保持 8**。
> 原因：AP helper 在 viewfinder 序列里会把当前 stored 的 `0x7d3` 值（tag `0xB_`）发给 CP → state 被设成 stored 值；
> 菜单显示 8 ↔ 内部 raw 7 ↔ `display = 15 − 7 = 8`。V2-B 实测最后停在 d15（raw 0）→ 未归位时 V3 显示 **M+6 偏品**。
> **V3 文案核对**：菜单说明应显示 V3 新文案 —— `0原厂直通 / 8固件默认 / 1-7偏绿：G+6…G+0.5 / 9-15偏品：M+0.5…M+6`
> （EN：`0 Stock Neutral / 8 Firmware Default / 1-7 Green: G+6… / 9-15 Magenta: M+0.5…M+6`）。
> **若看到旧文案（「模式8为原厂」「G+3.5」「M+3.5」）→ 装错了 UXC（V2-B）→ 停手回滚、回 lead。**

- `色温` 放 **标准（0）**；**`色彩模式` = 8（固件默认）** → 按 MENU 回「屏幕色彩调节」**主菜单页**（整屏大灰板）→ 拍 **d8 基线**。
- 设 **`色彩模式` = 0（原厂直通）** → 回主菜单页 → 拍 **d0**（本构建应与 d8 同观感 / 同为中性）。
- 依次设 **d1 → d4 → d7 → d9 → d12 → d15**；**每档都按 MENU 回主菜单页**在大灰板前拍 1 张。
- 最后设回 **`色彩模式` 8 / `色温` 标准** → 主菜单页拍 **d8b**（回中性确认）。
- 拍照口径：与 G4-redo 相同（固定 WB/曝光；参考 EXIF `1/46 s、ISO250、f/1.6、WhiteBalance=manual`），
  手机/相机固定不动，**同构图**；每次选档后等 ≥2 s 再拍；不要改缩放/对焦。每张记下「文件名 ↔ 菜单值 ↔ 时间」。
- 照片放（新目录；非 root 即可）：`.../round7/v3/out/v3-menu-test-1/photo/`
  （HEIC 可直接留档；量化前转 JPG）。**建议按固定文件名另存 JPG**：
  `d8.jpg`（基线）、`d0.jpg`、`d1.jpg`、`d4.jpg`、`d7.jpg`、`d9.jpg`、`d12.jpg`、`d15.jpg`、`d8b.jpg`（回中性）。
  转换 HEIC → JPG：`sips -s format jpeg "IMG_xxxx.HEIC" --out "d1.jpg"`（或从「照片」导出 JPG）。

```bash
mkdir -p "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo"
```

量化（非 root；要求 photo/ 里只有这 9 张 JPG；**基线 = d8**）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/measure_plate.py" \
    --dir "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo" \
    --base "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo/d8.jpg" \
    --json "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/plate-measurements.json"
```

（脚本输出每张照片灰板的 R/G/B、Y、R/G、B/G 及相对 base 的比值。**判读以相对 d8 的 `R/G` / `B/G` 比值为准**，
不要用整屏均值——会被白字/填充格稀释。若某档灰板检测失败会自动复用 d8 的 bbox。
（`measure_plate.py` docstring 已改 V3；数值判读按 §4 / `EXPECTED-TABLE.md` 的 V3 值。）

> **实测经验（上一轮）**：上一轮照片拍的是「色彩模式」**滑块页**（未拍主菜单大灰板），`measure_plate.py` 不适用；当时改用
> 「未填充滑块灰格、位置归一化」法（见 `v2b/out/v2b-menu-test-1/README.md` 与 `publish/verify/remeasure_v2b_menu.py`）。
> 本轮**首选**仍是主菜单大灰板法；若只能拍滑块页：用同一套「未填充灰格」思路，**但旧脚本硬编码了 V2-B 的映射/路径，必须改成 V3
> （基线 d8、d0/d8 均中性；档位按 V3 数字）**，不要直接拿 V2-B 的旧数值/旧结论。

### 3.8 回中性

菜单里把 `色彩模式` 设回 **8（固件默认）**、`色温` 设回 **标准（0）** → 按 MENU 回主菜单页 → 拍 **d8b**（应为中性、与 d8 差 <±3%）。

### 3.9 回滚 AP（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" rollback --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：**exit 0**；`s2-rollback.json` PASS；三件 after 回到 stock（appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`）；
`uxc_en` writes=**2**（截断窗不 pwrite）、`uxc_zh` writes=2、`appfw` writes=14；`file_size_after` 158,100 / 138,300；
`remount.<t>` 3 个 OK；`readback.all_ok=true`；`s2-rollback-wbi-drop.json` PASS；
`s2-result.json` 此时 `INCOMPLETE / awaiting_rollback_cold_boot_verify`（正常）。
**exit != 0 → 停手**（看 `stop_reason`，先看 §6-D 的 wbi-drop 超时分支，**不要重跑 rollback**）。

### 3.10 冷启动 #3（手工；AP rollback 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.11 AP rollback-verify（只读）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：**exit 0**；`s2-rollback-verify.json` PASS；`expected_state=stock`；`readback.all_ok=true`；三件 = stock sha 与 size；
`s2-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`**（`step_status` 6 步全 PASS）。
**FAIL → 停手、只读取证**；不要再次写；回 lead。
（若真遇到 §6-D 的 WBI-drop 超时并单独补了 wbi-drop：`s2-result.json` 聚合可能仍显示 FAIL——以 `s2-rollback-verify.json` PASS + 三件 stock sha 为准；见 §6-D。）

### 3.12 回滚 CP（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1" \
    --wbi-drop
```

期望：**exit 0**；`cponly-rollback.json` PASS；`result.before_sha256=7e6b3763…` → `after_sha256=7ae3e710…`；
同会话 readback = stock；`cponly-rollback-wbi-drop.json` PASS。

> **无论菜单测试看到什么都必须回滚**（除非 §6 判「先取证停手」——那也不要让相机停在候选状态；能连 MSC 就先回滚）。

### 3.13 冷启动 #4（手工）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.14 CP rollback-verify（只读；确认回到 stock）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" \
    rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1"
```

期望：**exit 0**；`cponly-rollback-verify.json` PASS；
`readback.sha256 == 7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`，
`cponly-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`、`verified_state=stock`**。

---

## 4. 菜单测试判读表（V3 预测；neutral boot；**相对 d8 固件默认**）

口径：gain 是硬件乘性（`out = (base * cfg + 64) >> 7`），所以像素通道相对比值 ≈ `gain_channel / 128`；
下表是 **neutral boot（gain 128/128/128、gamma 0、temp 标准）** 的精确预测（`profile_rows` + `compute_active_config` 可复算；
全表见 `EXPECTED-TABLE.md`）。

| d | 菜单项（V3） | cfg | gain (R,G,B) | 预测 R/G ÷d8 | 预测 B/G ÷d8 | 预测 Y ÷d8 | 应有观察 |
|---:|---|---|---|---:|---:|---:|---|
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128) | 1.000 | 1.000 | 1.000 | **基线**（stock 中性） |
| **0** | **原厂直通 / Stock Neutral** | absolute `{}` | (128,128,128) | **1.000** | **1.000** | **1.000** | 与 d8 同中性（neutral boot 下等价） |
| 1 | 偏绿 G+6 | `tint_gm: -6.0` | (117,128,119) | **0.914** | **0.930** | 0.977 | 最绿：R、B 明显下降（R/G ↓8.6%） |
| 4 | 偏绿 G+3 | `tint_gm: -3.0` | (123,128,123) | **0.961** | **0.961** | 0.989 | 中等偏绿（R/G ↓3.9%） |
| 7 | 偏绿 G+0.5 | `tint_gm: -0.5` | (127,128,127) | 0.992 | 0.992 | 0.998 | 很轻的偏绿（R/G ↓0.8%） |
| 9 | 偏品 M+0.5 | `tint_gm: +0.5` | (128,127,128) | 1.008 | 1.008 | 0.994 | 很轻的偏品（G ↓0.8%） |
| 12 | 偏品 M+3 | `tint_gm: +3.0` | (128,123,127) | **1.041** | **1.033** | 0.972 | 明显偏品（R/G ↑4.1%） |
| 15 | 偏品 M+6 | `tint_gm: +6.0` | (128,118,127) | **1.085** | **1.076** | 0.944 | 最品（G ↓7.8%） |
| d8b | 回中性 | 同 d8 | (128,128,128) | 1.000 | 1.000 | 1.000 | 与 d8 差 <±3% |

**读法（按优先级）**：

1. **单调性**：R/G 相对 d8 应为
   **d1 (0.914) < d4 (0.961) < d7 (0.992) < d8 (1.000) < d9 (1.008) < d12 (1.041) < d15 (1.085)**
   （B/G 同向：0.930 → 1.076；d12 的 B/G 1.0325 略小于 R/G 1.0407）。**方向/顺序对**即说明 16 档 tint 阶梯生效。
2. **幅度**：d1 R/G **≤0.93**、d15 R/G **≥1.06** 为「幅度符合」；d4 ≤0.98、d12 ≥1.02 为符合。
   照片噪声/白平衡漂移 ±1–2% 属正常；若只在 ±0.5–1% 内动（且 d1/d15 也不动）→ 视为「没生效」（§6-B）。
3. **d8 基线**：应 = stock 中性观感；**d8b** 与 d8 差 <±3% → 回中性成功。
4. **d0**：本构建 boot = neutral，所以 d0（原厂直通）与 d8（固件默认）**数值相同**（都 128/128/128）→ **不算失败**；
   **不要拿 d0/d8 的差异作生效判据**；若 d0 ≠ d8 且 d8 ≠ stock → 检查是否装错候选/旧 UXC（§6-B）。
5. **亮度 Y** 预期变化较小（d1 ×0.977、d15 ×0.944）——**不要用亮度作主判据**；本表只用色度 R/G、B/G。
6. V3 的档位名：**d1=G+6、d4=G+3、d7=G+0.5、d9=M+0.5、d12=M+3、d15=M+6**；不要再按 V2-B 的旧档名读。

**每个档拍照后填**（建议放 `.../v3/out/v3-menu-test-1/menu-log.md`）：

| # | 文件 | 色温 | 色彩模式 | 灰板 R/G（measure_plate） | R/G ÷ d8 | B/G ÷ d8 | 肉眼（一句话） |
|---:|---|---:|---:|---:|---:|---:|---|
| 1 | d8 | 标准 | 8 | | 1.000 | 1.000 | |
| 2 | d0 | 标准 | 0 | | | | |
| 3 | d1 | 标准 | 1 | | | | |
| 4 | d4 | 标准 | 4 | | | | |
| 5 | d7 | 标准 | 7 | | | | |
| 6 | d9 | 标准 | 9 | | | | |
| 7 | d12 | 标准 | 12 | | | | |
| 8 | d15 | 标准 | 15 | | | | |
| 9 | d8b | 标准 | 8 | | | | |

> 提醒：`色彩模式` 菜单值就是「display d」。本轮测 **8（基线）/ 0 / 1 / 4 / 7 / 9 / 12 / 15 / 8b**（覆盖绿/品两端的强、中、弱档 + 0/8 语义）。
> 不要选 2/3/5/6/10/11/13/14（未覆盖，不影响判读）。

---

## 5. 通过 / 不通过 — 判读（先看 JSON，再看后屏/照片）

| 情况 | 判定 | 动作 |
|---|---|---|
| 1–7 + 10–15 全 exit 0；d8 中性；d0≈d8；R/G 顺序 d1<d4<d7<d9<d12<d15 且幅度接近预测（d1 ≤0.93、d15 ≥1.06）；d8b 回中性 | **V3 PASS** | 完成；把 `out/` + `photo/` + `plate-measurements.json` 交 lead |
| 方向/顺序对但幅度略小（如 d1 0.93、d15 1.06） | PASS（以方向/单调性为准；量化受拍照噪声） | 记录实测值；交 lead 决定是否加档 |
| d1/d4/d7 与 d9/d12/d15 在 d8 两侧但**方向反了** | FAIL（可能装的是旧 AP/旧 UXC 或表与菜单不一致） | 停手、回滚、交 lead |
| 全部档与 d8 差 <±0.5–1%（含 d1/d15 没动） | 阶梯未生效（AP helper 未把值送到 CP / stored 不是 8 / state 被覆盖） | 停手 → 回中性 → 回滚 AP+CP → 冷启 → rbv；交 lead（先查 AP stored 与 CP state） |
| d0 与 d8 差 >±3%，或 d8 ≠ stock 观感 | 安装/语义异常（装错候选或旧 UXC） | 停手、回滚、交 lead |
| verify FAIL（CP 或 AP） | FAIL | **停手**，不继续；回 lead |
| 黑屏 / 不认卡 / 0D68 / 0E86 不可达 | 异常 | 停手、只读取证；能回 MSC 就回滚；回 lead（G2 仅纸面 D3） |

---

## 6. 停手条件与失败处理

### 6-A 通用停手（任一触发即停，**不重试**）

- 离线预检任何 FAIL；out 目录已存在；`sudo` 不可用 / euid 非 0；SN/身份不符（driver 自动拒绝）；§2.1 状态核对 assert 失败。
- 任一步 `exit != 0`：**不要重跑同一条命令**；保留该 `out/` 目录与 `events.jsonl`；看该步 JSON 的 `stop_reason`，回 lead。
- 相机屏幕出现：**CP-only 阶段整屏偏色（不该有）、黑屏、花屏、不认卡、0D68、0E86 不可达** → 停手；先拍照/记下现象；
  能连 MSC 就照 §3.9→§3.14 回滚，否则交 lead。
- AP install 的 remount 失败（`remount_rw_failed` / `remount_ro_failed` / `remount_report_*`）→ 停手，按 `stage2/REPORT.md` 判读；
  `/usr` 可能留 rw 时**不要继续写**；回 lead。
- **写入 txn 期间**（CP write / AP install / 两个 rollback）：不要拔线、不要断电、不要关机。
- 任何失败后：**不要**用 `--force`、不要手动改文件、不要重试写入。

### 6-B 如果 V3 阶梯「没变化」（tint 未生效）

1. 先把 `色彩模式` 设回 8、`色温` 标准（回中性）→ 拍 d8b。
2. 仍按 §3.9 → §3.14 **完成 AP + CP 回滚** 与冷启 rbv（**不要让相机停在候选**）。
3. 回 lead 排查（优先级）：
   - **stored setting**：AP helper 把 stored `0x7d3` 值发给 CP → state 被覆盖成 stored 值（若 stored 不是 8 → 你选的「8」也可能不是 8）；
     先确认菜单里当前值是 8，且冷启后仍为 8；必要时手工设 8 后再测一次。注意 V2-B 测完残留 d15→V3 是 M+6。
   - **AP/CP 版本是否配套**：AP UXC 是否 V3（`fdee59ba…`/`39b84476…`）、CP 是否 `7e6b3763…`；混用 V2-B 会文案/表不一致。
   - **CP state**：`cponly-verify` 只读回读 `/cp` 文件，不读运行期 state；若怀疑 state 不是 0，用 lead 的探针确认。
   - **链路**：若 d15 之类大档也不动 → 回到 round7/g4-diag 的 0x0164 路由诊断步骤（AP helper 是否触发 / CP handler 是否收到）。
4. 不要在本轮换表重打（V3 全 tint 走 gain 路径，按 round4 已验证的 gain 生效链）。

### 6-C 回滚失败 / 部分成功

- 任一 rollback step `exit != 0` → 停手；**不要**继续下一步，不要重复发写；保留 out JSON + events；看 `stop_reason`；回 lead。
- CP rollback 若报 before sha 不符（说明 `/cp` 已不是 `7e6b3763…`）→ 停手，**不要强行写**。
- 回滚后冷启：若 rollback-verify FAIL → 停手、只读取证；**不要**再次写；回 lead。
- **特例：WBI drop 超时** → 见 §6-D（写入回滚可能已成功，**不要重跑 rollback**）。

### 6-D 已知事故：WBI drop 超时（V2-B 2026-12-24 09:22–09:26 实际发生过）

**症状**：`rollback --wbi-drop` 或 `write --wbi-drop` 的**文件部分已成功**，但随后等 `054C:0336` 服务模式 90 s 超时 → exit != 0。
参考：`v2b/stage2/out/v2b-ap-install-1/AP-ROLLBACK-INCIDENT.md`（时间线 + 恢复过程）。

**分诊（先读 JSON，不要慌）**：

- `s2-rollback.json` → `status=PASS` 且 `readback.all_ok=true` 且三件 after = stock → **文件回滚已成功**，失败只是 wbi-drop 步骤。
- **不要重跑 `rollback`**（三件已是 stock → 会 `BEFORE_SHA` 0 写入 → 把 `s2-rollback.json` 覆盖成 FAIL → `s2-result.json` 聚合假 FAIL）。
- 只补做 **单独的 WBI drop**（不写 `/usr`）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" wbi-drop \
    --after-step rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-rollback-wbi-drop.json` PASS（`wbi.before_mode "2\n"` → `after_mode "0\n"`；`fresh_drop_log=1`）。
**若又超时** → 停手，**不要重跑 rollback**；按事故记录：冷启一次（拔 USB→关机→取电池≥60 s→开机→接 USB）后再试这一条 wbi-drop；仍不行 → 回 lead。
补做成功后 → 冷启动 #3 → §3.11 AP rollback-verify → 继续 §3.12–3.14。
（若 `write --wbi-drop` 在 AP install 阶段超时：同理先看 `s2-write.json` 是否 PASS + readback 是否候选；**不要重跑 write**；按 lead 指示处理 wbi-drop，
可单独 `stage2_driver.py wbi-drop --after-step write --out ...`，之后冷启 → verify。）

> 若因重跑 rollback / 单独 wbi-drop 导致 `s2-result.json` 聚合显示 FAIL：**以 `s2-rollback-verify.json` PASS + 三件 stock sha 为准**；不要手改 JSON；在给 lead 的收尾说明里写清。
> V3 的 `s2-result.json` 若一切顺利应正常变成 `ROLLED_BACK / stock`。

---

## 7. 收尾（全部完成后交 lead）

> **实际（2026-12-24 最终状态）**：本轮执行止于 AP verify PASS（步骤 8）；**菜单测试跳过、回滚未执行** → 下面带 rollback / 照片 / `ROLLED_BACK` 的条目**未发生**，保留为机主后续回滚后的收尾清单。已产生的证据 = `cp-driver/out/v3-cponly-run1/`（9 文件：write / wbi-drop / verify / result + request/result/windows/events；`rollback=null`）与 `stage2/out/v3-ap-install-1/`（16 文件：write / wbi-drop / verify / result + plan/request/result/remount/events；`rollback=null`）。

- [ ] `v3/cp-driver/out/v3-cponly-run1/`：`cponly-write.json` / `cponly-wbi-drop.json` / `cponly-verify.json` /
      `cponly-rollback.json` / `cponly-rollback-wbi-drop.json` / `cponly-rollback-verify.json` / `cponly-result.json`（`verdict=ROLLED_BACK`）。
- [ ] `v3/stage2/out/v3-ap-install-1/`：`s2-write.json` / `s2-wbi-drop.json` / `s2-verify.json`（**有**） / `s2-rollback.json` /
      `s2-rollback-wbi-drop.json` / `s2-rollback-verify.json` / `s2-result.json`（`verdict=ROLLED_BACK`）。
- [ ] `v3/out/v3-menu-test-1/photo/` + `menu-log.md` + `plate-measurements.json`（d8 / d0 / d1 / d4 / d7 / d9 / d12 / d15 / d8b）。
- [ ] 口述观察与每档肉眼结论；**R/G、B/G 相对 d8 的实测表**。
- [ ] 如果走了 §6-B 分支：写清「d1..d15 无变化 → 已回滚 → 已核对 stored=8 / AP-CP 版本 / state」。
- [ ] 如果走了 §6-D：写清 WBI-drop 超时与恢复步骤、`s2-result.json` 是否聚合假 FAIL。

---

## 8. 关键 sha 速查

| 项 | sha256 |
|---|---|
| **V3 Studio `cpapp-menu.bin`** | `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7` |
| V3 golden `cpapp-menu.bin`（不用于本机） | `d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a` |
| CP stock `7ae3e710…` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| appFw stock / candidate | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` / `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| **V3 UXC EN** | **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（158,972 B） |
| **V3 UXC ZH** | **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（139,172 B） |
| UXC stock EN / ZH | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100）/ `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300） |
| **V3 CP driver** | `5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818` |
| **V3 stage2 driver** | `3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f` |
| stage2 manifest | `974ffdd173481f4623ca082b07bffe5f2aa80322d86f9ee21c60f2b69aa76191` |
| stage2 abi | `a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97` |
| workers（未改） | `a7apwrite.so` `8ee1254f…6b6415`；`a7remountprobe.so` `92b5a6c4…f1fd63d` |
| 全量 sha | 子目录：`v3/live/SHA256SUMS`（36）、`v3/cp-driver/SHA256SUMS`（20）、`v3/stage2/SHA256SUMS`（66）；根 `v3/SHA256SUMS`（**162 条**，已重建，排除 out/，含 verify） |
| 包内全量 sha | **`screen_color/SHA256SUMS`**（按包布局重建；覆盖除自身外本包全部文件；**子目录 SHA256SUMS 不随包**）。见 `README.md` §5 |
| 台账 / 变更 | `REPORT.md` §2；`EXPECTED-TABLE.md`；`README.md` |

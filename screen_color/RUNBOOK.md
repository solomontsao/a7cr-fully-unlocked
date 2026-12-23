# round7/v2b RUNBOOK — V2-B 真机执行（16 档 tint 阶梯；原厂直通 = 色彩模式 8）

> 2026-12-23 · task-73（R7-W）· `v2b-builder` · **全离线准备；本 runbook 未执行、未碰相机**
> 适用：**Studio 2.11** 机身（`/cp/cpapp-b.bin` stock `7ae3e710…`；`/usr` appFw stock `10eee311…`）。
> 起点：假定相机已回到 **stock**（CP + AP 均 stock；上一轮 G4-redo 声称已 `ROLLED_BACK`，但本轮未验证）。
> 若你不能确认相机是 stock → **先停**，回报 lead。
> **所有命令都从 `cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"` 开始；路径全是绝对路径，照抄即可。**
> 本轮**只写** `/cp/cpapp-b.bin`（10 窗 / 1241 B）与 `/usr` 三件（appFw + 2×UXC）；
> **不写 state**（0x4800..0x4840 保持 stock-zero）、不写 NOR / nflasha1 / setting。

---

## 当前状态：**CP + AP 全部就绪**（v2b 内自洽；本 RUNBOOK 已并入 stage2）

| 部分 | 驱动 | 状态 |
|---|---|---|
| CP V2-B write → 冷启 → verify → rollback → 冷启 → rollback-verify | `v2b/cp-driver/cp_only_driver.py`（`fec1ff20…`） | **就绪**（§3.1–3.3、§3.12–3.14） |
| AP（appFw helper + **V2-B 2×UXC**）install / verify / rollback / rbv | `v2b/stage2/stage2_driver.py`（`9b058bc1…`） | **就绪**（§3.4–3.6、§3.9–3.11） |
| 菜单测试 | §3.7 / §4 | **就绪** |

> **不要用 `round7/stage2-remount/stage2_driver.py`**：它 pin 的 UXC 是 **V2-A 的** `42e73a39…` / `62942a0f…`
> （install windows 的 after_sha），与本轮 V2-B 新 UXC `c810ec67…` / `611a4b73…` 不符 → 会装错文案/在 before-sha 处被拒。
> AP 侧独立 runbook：`stage2/RUNBOOK-STAGE2.md`（与本文件 §3.4/3.6/3.9–3.11 命令一致；out 统一为 `v2b/stage2/out/v2b-ap-install-1`）。

---

## 0. 一页流程

| # | 动作 | 输出 / 判定 |
|---:|---|---|
| 1 | 离线预检（非 root） | 全 PASS（见 §2） |
| 2 | **CP V2-B write**（`--wbi-drop`）→ `out/v2b-cponly-run1` | `cponly-write.json` PASS；after = **`5822a911…`** |
| 3 | **冷启动 #1**（手工） | 回 MSC `054c:0e86` |
| 4 | **CP verify** | `cponly-verify.json` PASS；readback = `5822a911…`；**屏幕应保持 stock 观感**（state=0 → display 8 原厂直通） |
| 5 | **AP install**（`stage2_driver.py write --plan install --wbi-drop`）→ `stage2/out/v2b-ap-install-1` | `s2-write.json` PASS；appFw `262977cd…` + **V2-B UXC** `c810ec67…` / `611a4b73…` |
| 6 | **冷启动 #2**（手工） | 回 MSC `054c:0e86` |
| 7 | **AP verify `--expect candidate`**（**不要跳过**） | `s2-verify.json` PASS；三件 = 候选（UXC 新 sha/size） |
| 8 | **菜单测试**（§4）：`色温 标准(0)` + **`色彩模式 8`（原厂直通）** 基线 → **1 → 4 → 7 → 9 → 12 → 15** → 8 | 每档主菜单灰板拍照；见 §4 判读表（V2-B 是小阶梯，量化为主） |
| 9 | **回中性**：色彩模式 **8**、色温 标准 0 | 屏幕回 stock 中性 |
| 10 | **回滚 AP**（`stage2_driver.py rollback --wbi-drop`） | `s2-rollback.json` PASS；三件 after = stock |
| 11 | **冷启动 #3**（手工） | 回 MSC `054c:0e86` |
| 12 | **AP rollback-verify** | `s2-rollback-verify.json` PASS；`s2-result.json` → `ROLLED_BACK` / stock |
| 13 | **回滚 CP**（`cp_only_driver.py rollback --wbi-drop`） | `cponly-rollback.json` PASS |
| 14 | **冷启动 #4**（手工） | 回 MSC `054c:0e86` |
| 15 | **CP rollback-verify** | `cponly-result.json` → `ROLLED_BACK`、`final_state=stock` |

**通过判据（一句话）**：步骤 1–7、10–15 全 exit 0；**菜单里 8 = 原厂直通 = stock 观感（与 d8b 回中性一致）**；
**1/4/7 偏绿（R/G、B/G 降到 0.953→0.992），9/12/15 偏品（R/G、B/G 升到 1.008→1.049），顺序单调** → **V2-B / G4 PASS**。

> **V2-B 幅度小**（16 档全部是 tint，每档 0.5；最大 d15 只有 R/G ×1.049）→ **必须用照片量化**（§4 `measure_plate.py`）判读，
> 不要只靠肉眼「有没有明显变色」。肉眼上 d1 偏绿 vs d15 偏品两端应可辨（R/G 相对差 ~10%）。

---

## 1. 本次会写什么（台账）

| 目标 | 本次写入 | before（stock） | after（候选） |
|---|---|---|---|
| `/cp/cpapp-b.bin` | V2-B `live_cp_v2b`：`/cp` 10 窗 / 1241 B（157 diff runs / 792 B，只在 7 hook 字 + 176 B cave + 1044 B live_code） | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** |
| `/usr/lib/appFw.so` | appFw 候选（与 G4-redo 相同；V2-B 不改 AP 代码） | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| `/usr/share/app/string_english_func_j.uxc` | **V2-B UXC EN**（新文案：mode 8 stock / tint 阶梯） | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100 B） | **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（**158,964 B**） |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | **V2-B UXC ZH** | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300 B） | **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（**139,180 B**） |

- V2-B 相对现役 V2-A（`319411a9…`）：**只改 COLOR_PROFILES 16 行为 tint 阶梯 + `BOOT_PROFILE_RAW` 8→7**；live_code 只差 76 B
  （2 B 机器码 + 74 B 查找表）；cave/hook/state 相同；**UXC 改 3 条文案 → 新 sha + 新 size**；appFw 候选未变（AP helper 字节不动）。
- 候选 boot cfg：`flags 0xA1`（through=1、无 MAT2）、gain 128/128/128、gamma `(0,0,0)`、identity；**state==0 → color_idx 7 →
  display 8 = 原厂直通（absolute `{}`）** → **CP-only 后冷启屏幕应保持 stock 中性**。`BOOT_TEMP_RAW=4`（标准）。
- **不写**：`live_state`（`0x4800..0x4840` 必须保持 stock-zero）、`/setting`、nflasha1、NOR。

---

## 2. 离线预检（非 root、不碰相机；先跑）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/run_tests.py"

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b"
shasum -a 256 -c SHA256SUMS
```

期望：

- `run_tests.py` → `unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → **`RESULT: PASS`**
- `selftest` → **`selftest: 113/113 PASS`** / `RESULT: PASS`
- `check` → **`[cponly] check: PASS — candidate=live_cp_v2b sha256=5822a911… windows=10 bytes=1241 diff_runs=157 diff_bytes=792`**
- `v2b/live` 测试 → **64/64 OK**（anchors 11 + live_engine 22 + tables 17 + contract 14）
- `shasum` → 全 `OK`

可选（更全，仍非 root）：`.../v2b/live/verify_candidate.py --dir .../v2b/live/out/studio211 --rebuild`（44/44）；golden 同样 44/44。
**预检任何一条 FAIL → 不要开始真机。** AP 侧预检（非 root）：

```bash
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" check
```
→ 期望 **48/48 PASS**（不要用 `stage2-remount/` 的 check）。

---

## 3. 真机步骤（完整绝对路径命令；逐条照抄）

> 约定：以下 `out` 目录都必须是**新目录**（不存在）。若已存在（上次中断）→ **停手**，不要复用，回 lead。
> `out` 里不要手工放东西；照片另放 §4 的 `v2b-menu-test-1/photo/`。
> **绝不加 `--force` / `--no-readback`**；**任何一步 exit != 0 → 停手，不重试**（先看 §6）。

### 3.1 CP V2-B write + WBI drop（sudo；一条命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" write \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin" \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1" \
    --wbi-drop
```

期望：**exit 0**；`.../v2b-cponly-run1/cponly-write.json`：`status=PASS`、`stop_reason=OK`；
`request`: `window_count=10`、`window_bytes=1241`、`flags=0`（request 2,770 B）；
`result.before_sha256=7ae3e710…` → `result.after_sha256=5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`；
`writes=10`、`readback_windows_ok=10`、`readback_bytes=1241`、`rollback_status=0`；同会话 `readback.sha256 == 5822a911…`；
`cponly-wbi-drop.json` PASS；`cponly-result.json` 此时应是 `verdict=INCOMPLETE`、`stop_reason=awaiting_cold_boot_verify`（正常）。

**exit != 0 → 停手**（不重复写），保留 `v2b-cponly-run1/`，回 lead。

### 3.2 冷启动 #1（手工）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认电脑能看到 MSC 054c:0e86（唯一一台）
```

### 3.3 CP verify（只读；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1"
```

期望：**exit 0**；`[cponly] verdict=PASS …`；`cponly-verify.json` `status=PASS`；
`readback.sha256 == 5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`、`equal_expected=true`、`equal_stock=false`；
`cponly-result.json`：`verdict=PASS`、`final_state=candidate`、`verified_state=candidate`。

→ **马上看后屏**：应**保持 stock 观感**（无整屏偏色；此时 AP 还是 stock，菜单还没出现）。
**verify FAIL → 停手，不进入 AP install。**

### 3.4 AP install（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" write --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：**exit 0**；`s2-write.json` PASS；三件 after = 候选（appFw `262977cd…`、UXC EN `c810ec67…` 158,964 B、UXC ZH `611a4b73…` 139,180 B）；三件 `remount.<t>.status=OK`；`s2-result.json` 此时 `INCOMPLETE`（正常，等冷启 verify）。
**FAIL → 停手**（看 `stop_reason`）；详见 `stage2/RUNBOOK-STAGE2.md`。

### 3.5 冷启动 #2（手工；AP install 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.6 AP verify `--expect candidate`（**必做；G4-redo 曾漏**）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" verify --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：`s2-verify.json` PASS、`expected_state=candidate`；`readback.targets`：
`appfw.sha256=262977cd…`、`uxc_en.sha256=c810ec67…`（158,964 B）、`uxc_zh.sha256=611a4b73…`（139,180 B），
三者 `equal_expected=true`；`s2-result.json` `verdict=PASS`、`final_state=candidate`。
**FAIL → 停手**（不进入菜单测试），回 lead。

### 3.7 菜单测试（核心；每档拍照，见 §4）

进入：`设置 > ★可访问性 > 屏幕色彩调节`。应看到三行：开关（`0x7d1`，**始终「关」是预期**——voice lock 设计，别反复试）、
`色温 (A-B)`、`色彩模式 (0-15)`。

> ⚠️ **先把 stored setting 归位到 8**：如果菜单里当前 `色彩模式` **不是 8**（历史测试残留，如 G4-redo 留下的 15/0/…），
> **先把 `色彩模式` 设成 8（原厂直通）、`色温` 设成 标准（0）**；**之后冷启会保持 8**。
> 原因：AP helper 在 viewfinder 序列里会把当前 stored 的 `0x7d3` 值（tag `0xB_`）发给 CP → state 被设成 stored 值；
> 只有 stored=8 才对应 `display 8 = 原厂直通`。CP-only 阶段（AP 未装）state=0 也正好是 display 8。

- `色温` 放 **标准（0）**；**`色彩模式` = 8（原厂直通）** → 按 MENU 回「屏幕色彩调节」**主菜单页**（整屏大灰板）→ 拍 **d8 基线**。
- 依次设 **d1 → d4 → d7 → d9 → d12 → d15**；**每档都按 MENU 回主菜单页**在大灰板前拍 1 张。
- 最后设回 **`色彩模式` 8 / `色温` 标准** → 主菜单页拍 **d8b**（回中性确认）。
- 拍照口径：与 G4-redo 相同（固定 WB/曝光；参考 EXIF `1/46 s、ISO250、f/1.6、WhiteBalance=manual`），
  手机/相机固定不动，**同构图**；每次选档后等 ≥2 s 再拍；不要改缩放/对焦。每张记下「文件名 ↔ 菜单值 ↔ 时间」。
- 照片放（新目录；非 root 即可）：`.../round7/v2b/out/v2b-menu-test-1/photo/`
  （HEIC 可直接留档；量化前转 JPG）。**建议按固定文件名另存 JPG**：
  `d8.jpg`（基线）、`d1.jpg`、`d4.jpg`、`d7.jpg`、`d9.jpg`、`d12.jpg`、`d15.jpg`、`d8b.jpg`（回中性）。
  转换 HEIC → JPG：`sips -s format jpeg "IMG_xxxx.HEIC" --out "d1.jpg"`（或从「照片」导出 JPG）。

```bash
mkdir -p "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-1/photo"
```

量化（非 root；要求 photo/ 里只有这 8 张 JPG；**基线 = d8**）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/measure_plate.py" \
    --dir "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-1/photo" \
    --base "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-1/photo/d8.jpg" \
    --json "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-1/plate-measurements.json"
```

（脚本输出每张照片灰板的 R/G/B、Y、R/G、B/G 及相对 base 的比值。**判读以相对 d8 的 `R/G` / `B/G` 比值为准**，
不要用整屏均值——会被白字/填充格稀释。若某档灰板检测失败会自动复用 d8 的 bbox。）

### 3.8 回中性

菜单里把 `色彩模式` 设回 **8（原厂直通）**、`色温` 设回 **标准（0）** → 按 MENU 回主菜单页 → 拍 **d8b**（应为中性、与 d8 差 <±3%）。

### 3.9 回滚 AP（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：**exit 0**；`s2-rollback.json` PASS；三件 after 回到 stock（appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`）；
`s2-rollback-wbi-drop.json` PASS。

### 3.10 冷启动 #3（手工；AP rollback 之后）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.11 AP rollback-verify（只读）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：**exit 0**；`s2-rollback-verify.json` PASS；三件 = stock sha 与 size；`s2-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`**。

### 3.12 回滚 CP（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1" \
    --wbi-drop
```

期望：**exit 0**；`cponly-rollback.json` PASS；`result.before_sha256=5822a911…` → `after_sha256=7ae3e710…`；
同会话 readback = stock；`cponly-rollback-wbi-drop.json` PASS。

> **无论菜单测试看到什么都必须回滚**（除非 §6 判「先取证停手」——那也不要让相机停在候选状态；能连 MSC 就先回滚）。

### 3.13 冷启动 #4（手工）

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 3.14 CP rollback-verify（只读；确认回到 stock）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" \
    rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1"
```

期望：**exit 0**；`cponly-rollback-verify.json` PASS；
`readback.sha256 == 7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`，
`cponly-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`、`verified_state=stock`**。

---

## 4. 菜单测试判读表（V2-B 预测；neutral boot；**相对 d8 原厂直通**）

口径：gain 是硬件乘性（`out = (base * cfg + 64) >> 7`），所以像素通道相对比值 ≈ `gain_channel / 128`；
下表是 **neutral boot（gain 128/128/128、gamma 0、temp 标准）** 的精确预测（`profile_rows` + `compute_active_config` 可复算）。
**V2-B 每档只差 0.5 tint_gm → 幅度很小（最大 R/G ×1.049）**；请以 **R/G、B/G 的相对比值**（`measure_plate`）判读。

| d | 菜单项（V2-B） | cfg | gain (R,G,B) | 预测 R/G ×d8 | 预测 B/G ×d8 | 预测 Y ×d8 | 应有观察 |
|---:|---|---|---|---:|---:|---:|---|
| **8** | **原厂直通 / Stock Neutral** | `{}` | (128,128,128) | 1.000 | 1.000 | 1.000 | **基线**（stock 观感） |
| 1 | 偏绿 G+3.5 | `tint_gm: -3.5` | (122,128,123) | **0.953** | **0.961** | 0.987 | 最绿：R、B 都降（R/G ↓4.7%） |
| 4 | 偏绿 G+2 | `tint_gm: -2.0` | (124,128,125) | **0.969** | **0.977** | 0.992 | 仍偏绿（R/G ↓3.1%） |
| 7 | 偏绿 G+0.5 | `tint_gm: -0.5` | (127,128,127) | 0.992 | 0.992 | 0.998 | 很轻的偏绿（R/G ↓0.8%） |
| **9** | 偏品 M+0.5 | `tint_gm: +0.5` | (128,127,128) | 1.008 | 1.008 | 0.994 | 很轻的偏品（G ↓0.8%） |
| 12 | 偏品 M+2 | `tint_gm: +2.0` | (128,124,128) | **1.032** | **1.032** | 0.978 | 明显偏品（G ↓3.1%） |
| 15 | 偏品 M+3.5 | `tint_gm: +3.5` | (128,122,127) | **1.049** | **1.041** | 0.966 | 最品（G ↓4.7%，B/G ↑4.1%） |
| 0 | 固件预设 / Firmware Preset | `BOOT_DEFAULT` | = boot（本构建 neutral → 同 d8） | 1.000 | 1.000 | 1.000 | 中性（**与 d8 等价**，可选测） |
| d8b | 回中性 | 同 d8 | (128,128,128) | 1.000 | 1.000 | 1.000 | 与 d8 差 <±3% |

**读法（按优先级）**：

1. **单调性**：R/G 相对 d8 应为 **d1 (0.953) < d4 (0.969) < d7 (0.992) < 8 (1.000) < d9 (1.008) < d12 (1.032) < d15 (1.049)**
   （B/G 同向；d15 的 B/G 1.041 略小于 R/G 1.049）。**方向/顺序对**即说明 16 档 tint 阶梯生效。
2. **幅度**：以实测 `R/G`（或 `B/G`）比值与上表的偏差来判：d1 ≤0.97、d15 ≥1.03；d4 ≤0.985、d12 ≥1.02 为「符合幅度」。
   照片噪声/白平衡漂移 ±1–2% 属正常；若只在 ±0.5% 内动（且 d1/d15 也不动）→ 视为「没生效」（§6-B）。
3. **d8 基线**：应 = stock 观感；**d8b** 与 d8 差 <±3% → 回中性成功。
4. **d0**：本构建 boot cfg = neutral，所以 d0（固件预设）= d8（原厂直通）视觉相同 → **不算失败**；若之前采过 G4-redo 的
   「d0=原厂直通」旧图，**不要拿旧图对比**（V2-B 的 d0 语义已改）。
5. 亮度 Y 预期变化极小（d15 仅 ×0.966）——**不要用亮度作判据**；本表只用色度 R/G、B/G。

**每个档拍照后填**（建议放 `.../v2b-menu-test-1/menu-log.md`）：

| # | 文件 | 色温 | 色彩模式 | 灰板 R/G（measure_plate） | R/G ÷ d8 | B/G ÷ d8 | 肉眼（一句话） |
|---:|---|---:|---:|---:|---:|---:|---|
| 1 | d8 | 标准 | 8 | | 1.000 | 1.000 | |
| 2 | d1 | 标准 | 1 | | | | |
| 3 | d4 | 标准 | 4 | | | | |
| 4 | d7 | 标准 | 7 | | | | |
| 5 | d9 | 标准 | 9 | | | | |
| 6 | d12 | 标准 | 12 | | | | |
| 7 | d15 | 标准 | 15 | | | | |
| 8 | d8b | 标准 | 8 | | | | |

> 提醒：`色彩模式` 菜单值就是「display d」。本轮只测 **8（基线）/ 1 / 4 / 7 / 9 / 12 / 15 / 8b**（覆盖绿/品两端的强、中、弱档）。
> 不要选 0/2/3/5/6/10/11/13/14（未覆盖，不影响判读）。

---

## 5. 通过 / 不通过 — 判读（先看 JSON，再看后屏/照片）

| 情况 | 判定 | 动作 |
|---|---|---|
| 1–7 + 10–15 全 exit 0；d8 中性；R/G 顺序 d1<d4<d7<d9<d12<d15 且幅度接近预测；d8b 回中性 | **V2-B PASS** | 完成；把 `out/` + `photo/` + `plate-measurements.json` 交 lead |
| 方向/顺序对但幅度略小（如 d1 0.97、d15 1.03） | PASS（以方向/单调性为准；量化受拍照噪声） | 记录实测值；交 lead 决定是否加档 |
| d1/d4/d7 与 d9/d12/d15 在 d8 两侧但**方向反了** | FAIL（可能存的是旧 AP/旧 UXC 或表与菜单不一致） | 停手、回滚、交 lead |
| 全部档与 d8 差 <±0.5%（含 d1/d15 没动） | 阶梯未生效（AP helper 未把值送到 CP / stored 不是 8 / state 被覆盖） | 停手 → 回中性 → 回滚 AP+CP → 冷启 → rbv；交 lead（先查 AP stored 与 CP state） |
| verify FAIL（CP 或 AP） | FAIL | **停手**，不继续；回 lead |
| 黑屏 / 不认卡 / 0D68 / 0E86 不可达 | 异常 | 停手、只读取证；能回 MSC 就回滚；回 lead（G2 仅纸面 D3） |

---

## 6. 停手条件与失败处理

### 6-A 通用停手（任一触发即停，**不重试**）

- 离线预检任何 FAIL；out 目录已存在；`sudo` 不可用 / euid 非 0；SN/身份不符（driver 自动拒绝）。
- 任一步 `exit != 0`：**不要重跑同一条命令**；保留该 `out/` 目录与 `events.jsonl`；看该步 JSON 的 `stop_reason`，回 lead。
- 相机屏幕出现：**整屏偏色（CP-only 阶段不该有）、黑屏、花屏、不认卡、0D68、0E86 不可达** → 停手；先拍照/记下现象；
  能连 MSC 就照 §3.9→§3.14 回滚，否则交 lead。
- AP install 的 remount 失败（`remount_rw_failed` / `remount_ro_failed` / `remount_report_*`）→ 停手，按 `stage2/REPORT.md` 判读；
  `/usr` 可能留 rw 时**不要继续写**；回 lead。
- **写入 txn 期间**（CP write / AP install / 两个 rollback）：不要拔线、不要断电、不要关机。
- 任何失败后：**不要**用 `--force`、不要手动改文件、不要重试写入。

### 6-B 如果 V2-B 阶梯「没变化」（tint 未生效）

1. 先把 `色彩模式` 设回 8、`色温` 标准（回中性）→ 拍 d8b。
2. 仍按 §3.9 → §3.14 **完成 AP + CP 回滚** 与冷启 rbv（**不要让相机停在候选**）。
3. 回 lead 排查（优先级）：
   - **stored setting**：AP helper 把 stored `0x7d3` 值发给 CP → state 被覆盖成 stored 值（若 stored≠8 → 你选的「8」也可能不是 8）。
     先确认菜单里当前值是 8，且冷启后仍为 8；必要时手工设 8 后再测一次。
   - **AP/CP 版本是否配套**：AP UXC 是否 V2-B（`c810ec67…`/`611a4b73…`）、CP 是否 `5822a911…`；混用 V2-A 会文案/表不一致。
   - **CP state**：`cponly-verify` 只读回读 `/cp` 文件，不读运行期 state；若怀疑 state 不是 0，用 `round7/g3` 的读回思路（或 lead 的探针）确认。
   - **链路**：若 d15 之类大档也不动 → 回到 round7/g4-diag 的 0x0164 路由诊断步骤（AP helper 是否触发 / CP handler 是否收到）。
4. 不要在本轮换表重打（V2-A 已证明 gamma 路径不生效；V2-B 全 tint 走 gain 路径，按 round4 已验证的 gain 生效链）。

### 6-C 回滚失败 / 部分成功

- 任一 rollback step `exit != 0` → 停手；**不要**继续下一步，不要重复发写；保留 out JSON + events；看 `stop_reason`；回 lead。
- CP rollback 若报 before sha 不符（说明 `/cp` 已不是 `5822a911…`）→ 停手，**不要强行写**。
- 回滚后冷启：若 rollback-verify FAIL → 停手、只读取证；**不要**再次写；回 lead。

---

## 7. 收尾（全部完成后交 lead）

- [ ] `v2b/cp-driver/out/v2b-cponly-run1/`：`cponly-write.json` / `cponly-wbi-drop.json` / `cponly-verify.json` /
      `cponly-rollback.json` / `cponly-rollback-wbi-drop.json` / `cponly-rollback-verify.json` / `cponly-result.json`（`verdict=ROLLED_BACK`）。
- [ ] `v2b/stage2/out/v2b-ap-install-1/`：`s2-write.json` / `s2-wbi-drop.json` / `s2-verify.json`（**有**） / `s2-rollback.json` /
      `s2-rollback-wbi-drop.json` / `s2-rollback-verify.json` / `s2-result.json`（`verdict=ROLLED_BACK`）。
- [ ] `v2b/out/v2b-menu-test-1/photo/` + `menu-log.md` + `plate-measurements.json`（d8 / d1 / d4 / d7 / d9 / d12 / d15 / d8b）。
- [ ] 口述观察与每档肉眼结论；**R/G、B/G 相对 d8 的实测表**。
- [ ] 如果走了 §6-B 分支：写清「d1..d15 无变化 → 已回滚 → 已核对 stored=8 / AP-CP 版本 / state」。

---

## 8. 关键 sha 速查

| 项 | sha256 |
|---|---|
| V2-B studio `cpapp-menu.bin` | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b` |
| V2-B golden `cpapp-menu.bin`（不用于本机） | `2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95` |
| CP stock `7ae3e710…` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| appFw stock / candidate | `10eee311…` / `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| UXC EN candidate (V2-B) | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`（158,964 B） |
| UXC ZH candidate (V2-B) | `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`（139,180 B） |
| cp driver | 见 `SHA256SUMS` / `../REPORT.md` 台账 |
| windows.json | 见 `evidence/dependency-shas.json` |
| candidate_index.json | 见 `evidence/dependency-shas.json` |
| 全量 sha | `../SHA256SUMS`（在 `round7/v2b` 下 `shasum -a 256 -c SHA256SUMS`） |

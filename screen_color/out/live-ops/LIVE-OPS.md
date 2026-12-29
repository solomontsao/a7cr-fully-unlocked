# V4 真机 1 发 — live-ops 操作手册（机主版）

> 本目录 `v4/out/live-ops/` 是一套**逐步骤可复制**的真机操作脚本包。
> **相机当前应为 stock**；CP V3 与 AP V4 均**尚未安装**。`sudo` 密码由机主在终端输入，
> 脚本内不含 `sudo`，因此每条脚本命令都写成 `sudo -E /bin/bash "<脚本绝对路径>"`。
> 所有脚本**失败即停、不重试、绝不 `--force`/`--no-readback`**；每步日志 tee 到 `logs/<name>.log`。

权威来源：`../RUNBOOK.md`（V4 总）、`../stage2/RUNBOOK-STAGE2.md`（AP 权威）、`../../rprime/RUNBOOK.md` §4（CP 命令/回滚）。

---

## 0. 目录与目标

| 项 | 绝对路径 |
|---|---|
| 本脚本包 | `…/round7/v4/out/live-ops/` |
| 日志目录 | `…/round7/v4/out/live-ops/logs/` |
| CP 新 out（须不存在） | `…/round7/v3/cp-driver/out/v3-cponly-v4-run1` |
| AP 新 out（须不存在） | `…/round7/v4/stage2/out/v4-ap-install-1` |

（`…` = `/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port`，下文脚本命令用完整路径。）

## 1. 关键 sha 速查

| 对象 | stock | V4 候选 |
|---|---|---|
| CP cpapp-b.bin | `7ae3e710…` | `7e6b3763…` |
| AP appFw.so | `10eee311…` | `26ca5183…` |
| `_f` EN (string_english_f.uxc) | `1474d39e…` | `81887923…` |
| `_f` ZH (string_simplifiedchinese_f.uxc) | `64530df8…` | `37e982c8…` |
| func_j EN / ZH（**不写，须保持 stock**） | `9609ba79…` / `35f7f7ed…` | — |

驱动：CP `cp_only_driver.py` `5bcaff10…`；AP `stage2_driver.py` `15eda934…` + manifest `b79b2151…`。
完整值见脚本内 `*_SHA` 变量与 `parse-logs.py` 的 `SHA` 字典。

---

## 2. 完整操作顺序（按顺序，任何一步 FAIL 即停手）

> 每条命令开头的 `sudo -E /bin/bash` 会提示机主输入密码。脚本内部**不含 sudo、不自行提权**。

### 步骤 0 — 只读预检（不写相机）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/precheck.sh"
```
- 作用：确认 USB 是 ILCE-7CR（054c:0e86）、两个新 out 目录**不存在**、旧 V3 CP/AP 的 rollback-verify 读回 stock。
- 期望：两个 out 目录打印 `fresh`；CP/AP rollback-verify 各自 exit 0（stock sha 正确）。
- 注意：若 rollback-verify 报 `preflight_refused`（相机还在服务模式 054C:0336），说明上次会话未退出——先拔插/重启相机回到 MSC（054c:0e86）再重跑本预检，无需交 lead。
- 停手：任何 `EXISTS(STOP)`（新 out 已存在）或 rollback-verify 报 sha 不符（非服务模式原因）→ 交 lead，勿继续。

### 步骤 1 — CP V3 write（stock → `7e6b3763…`）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/01-cp-write.sh"
```
- 期望 exit 0；`cponly-write.json` `status=PASS`；before `7ae3e710…` → after `7e6b3763…`；windows=10、readback=10/1241；`cponly-wbi-drop.json` PASS；`cponly-result.json` `INCOMPLETE/awaiting_cold_boot_verify`（正常）。
- 停手：exit≠0 → 不重跑 write；保留 out；若仅 WBI 超时见 §4。

### 冷启动 #1（手工）
拔 USB → 关机 → 取电池 ≥60 s → 装回 → 开机正常进入 → 接 USB（电脑只认到一台 054c:0e86）。

### 步骤 2 — CP verify（冷启后，只读；期望 `7e6b3763…`）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/02-cp-verify.sh"
```
- 期望 exit 0；`cponly-verify.json` PASS、readback `7e6b3763…`、`equal_expected=true`、`equal_stock=false`；`cponly-result.json` PASS/candidate。
- 后屏应**保持 stock 观感**（此时 AP 仍 stock）。
- 停手：FAIL → **不进入 AP install**，交 lead。

### 步骤 3 — AP V4 install（appFw + `_f` EN/ZH）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/03-ap-write.sh"
```
- 前置（脚本内已查）：CP verify PASS、AP out 不存在、driver/manifest/3 个候选 sha 正确。
- 期望 exit 0；`s2-write.json` PASS；appfw `writes=64 readback=64/697 after=26ca5183…`、uxc_en `writes=3 readback=874 after=81887923…`、uxc_zh `writes=3 readback=790 after=37e982c8…`；`readback.all_ok=true`、`expected_state=candidate`；`s2-wbi-drop.json` PASS；`s2-result.json` `INCOMPLETE/awaiting_cold_boot_verify`（正常）。
- 停手：exit≠0 → 不重跑 write；若仅 WBI 超时见 §4。

### 冷启动 #2（手工，同 #1）

### 步骤 4 — AP verify（冷启后，只读；期望 candidate）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/04-ap-verify.sh"
```
- 期望 exit 0；`s2-verify.json` PASS、`readback.all_ok=true`；读回 appFw `26ca5183…`、`_f` EN `81887923…`、`_f` ZH `37e982c8…`；func_j 仍 `9609ba79…`/`35f7f7ed…`。
- **不能跳过 verify**；FAIL → 停手，按 §5 回滚 AP。

### 菜单测试（手工；在 04 PASS 之后、05 之前）
详见 `../RUNBOOK.md` §4 与 `../menu-analysis/`。要点：
1. `设置 → 取景器/显示屏` 页末尾应出现 **3 行**：屏幕校色（关/开，默认关）、屏幕色温（7 档，默认标准）、屏幕色调（15 档，默认标准）。
2. 首次先归位（校色=关、色温=标准、色调=标准），再测真开关（S1–S6）与 7 温/15 色调方向。
3. 3 行不出现/空白/错序/崩溃/花屏，或开关异常/出现语音 → **立即停手，进入步骤 5 回滚**。
4. 测完回中性（校色=关、色温=标准、色调=标准）再回滚。

### 步骤 5 — AP rollback（无论菜单结果如何都执行）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/05-ap-rollback.sh"
```
- 期望 exit 0；`s2-rollback.json` PASS；appFw 回 `10eee311…`、`_f` EN 回 `1474d39e…`、`_f` ZH 回 `64530df8…`；`s2-result.json` `INCOMPLETE/awaiting_rollback_cold_boot_verify`（正常）。
- 停手：exit≠0 → 不重跑 rollback；WBI 超时见 §4。

### 冷启动 #3（手工）

### 步骤 6 — AP rollback-verify（冷启后，只读；期望 stock）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/06-ap-rollback-verify.sh"
```
- 期望 exit 0；`s2-rollback-verify.json` PASS、三件读回 stock sha；`s2-result.json` `ROLLED_BACK/stock`。
- 停手：FAIL → 只读取证，不再写。

### 步骤 7 — CP rollback（`7e6b3763…` → stock `7ae3e710…`）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/07-cp-rollback.sh"
```
- 期望 exit 0；`cponly-rollback.json` PASS；before `7e6b3763…` → after `7ae3e710…`；`cponly-rollback-wbi-drop.json` PASS；`cponly-result.json` `INCOMPLETE/awaiting_rollback_cold_boot_verify`（正常）。

### 冷启动 #4（手工）

### 步骤 8 — CP rollback-verify（冷启后，只读；期望 stock）
```bash
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/08-cp-rollback-verify.sh"
```
- 期望 exit 0；`cponly-rollback-verify.json` PASS、readback `7ae3e710…`；`cponly-result.json` `ROLLED_BACK/stock`。

### 收尾 — 再跑一次步骤 0（precheck.sh）确认 CP+AP STOCK OK。

---

## 3. 随时查看状态 / 下一步

```bash
/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/parse-logs.py"
```
只读；打印每步 PASS/FAIL、当前读回 sha 与「NEXT」。

---

## 4. WBI drop 超时恢复（**只补 wbi-drop，绝不重跑 write/rollback**）

症状：`write --wbi-drop` 或 `rollback --wbi-drop` 文件部分已成功、但等 054C:0336 服务模式超时 → exit≠0。
先看对应 step JSON：若文件写/回滚已 PASS（readback sha 正确），失败只在 wbi-drop，则只补下面命令，然后冷启 + 对应 verify。

**write 阶段超时：**
```bash
# AP
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/wbi-drop-write.sh" ap
# CP
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/wbi-drop-write.sh" cp
```
- AP 实际命令：`stage2_driver.py wbi-drop --after-step write --out <AP out>`；
- CP 实际命令：`cp_only_driver.py wbi-drop --out <CP out>`（**不带** `--after-rollback`）。

**rollback 阶段超时：**
```bash
# AP
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/wbi-drop-rollback.sh" ap
# CP
sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/wbi-drop-rollback.sh" cp
```
- AP 实际命令：`stage2_driver.py wbi-drop --after-step rollback --out <AP out>`；
- CP 实际命令：`cp_only_driver.py wbi-drop --out <CP out> --after-rollback`。

补做成功后 → 对应冷启动 → 对应 verify（write 阶段走 02/04；rollback 阶段走 06/08）。若 wbi-drop 仍超时 → 冷启一次后再试一条；仍不行 → 停手交 lead。

---

## 5. 停手 / 失败总则

- 任何一步 `exit != 0` → **立即停手，不重试、不跳步**；保留 out JSON + `logs/`，交 lead。
- 任何 verify / rollback-verify FAIL → 停手、只读取证；**不回滚 CP 直到 AP 已回 stock**。
- 绝不用 `--force` / `--no-readback`（脚本已硬编码排除）。
- `/usr` 为 ext2 无 journal：rw 窗口内勿断电/拔线。
- 读出 sha 与期望不符 → 停手，保留 out/照片，交 lead。

## 6. 边界

- 本包**只写脚本**，未执行任何 sudo/相机命令；V4 未上机，所有「期望」均为待真机验证预测。
- `v4/stage2/out/v4-ap-mock-1`、`v4-ap-mock-zero-1` 是 **MOCK**，不得当真实结果。
- 回滚保证：整条链先 CP 后 AP、全程可回滚；回滚顺序 AP→CP，任何一环失败都停手取证。

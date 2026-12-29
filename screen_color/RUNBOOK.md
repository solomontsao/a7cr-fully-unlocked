# V4 真机 1 发 RUNBOOK — 完整合体版功能（真开关 + 7 档色温 + 15 档色调）

> **执行状态（2026-12-29）**：步骤 0（precheck）与步骤 1–4（CP V3 write/verify、AP V4 write/verify）已执行且 **PASS**（真机证据在 `out/live-ops/logs/01–04.log`、`cp-driver/out/v3-cponly-v4-run1/`、`stage2/out/v4-ap-install-1/`）。**步骤 5–8（回滚）尚未执行**——设备当前为 V4 candidate、未回滚；菜单测试无照片/逐项记录（仅机主口头验收）。**不要写「已回滚」**；继续时从 §5 回滚开始（或用 `out/live-ops/05…08` 脚本）。
> **仅 Studio 2.11 / studio211**；写入前相机须为 **stock**（appFw `10eee311…`、`_f` `1474d39e…`/`64530df8…`、func_j `9609ba79…`/`35f7f7ed…`、CP `7ae3e710…`）。命令全用绝对路径；不要用 `--force`；不要复用旧 out 目录。AP 权威细节见 `stage2/RUNBOOK-STAGE2.md`。

## 0. 现状与前置核对（只读）

需要确认（相机 stock）：
- appFw `10eee311…`、`_f` EN `1474d39e…` / ZH `64530df8…`、**func_j EN `9609ba79…` / ZH `35f7f7ed…`**、CP `7ae3e710…`。
- **func_j 必须 stock**：V4 不写 func_j；若曾在相机上装过 V3/R′，先按 V3 的 AP rollback → 冷启 → verify 回 stock，再开始。
- 相机当前可能未连接；本文件由机主执行。`v3/RUNBOOK.md` §2.1 的只读核对脚本可复用（期望 CP+AP STOCK OK）。

```bash
# 先确认两个新 out 目录均不存在
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7"
for d in "v3/cp-driver/out/v3-cponly-v4-run1" "v4/stage2/out/v4-ap-install-1"; do
  test ! -e "$d" && echo "OK absent: $d" || echo "STOP exists: $d"
done
```

## 1. 离线预检（非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4"
/usr/local/bin/python3 appfw/run_tests.py                 # 需 PASS
/usr/local/bin/python3 uxc/build_uxc_f.py --check         # 15/15 PASS
cd stage2
/usr/local/bin/python3 tests/run_tests.py                 # 10/10 PASS（含 mock tests）
/usr/local/bin/python3 tools/verify_roundtrip.py          # 39/39 PASS
cp_only_driver 前置（可选）: cd ../v3/cp-driver && /usr/local/bin/python3 cp_only_driver.py selftest  # 113/113 PASS
```

## 2. CP V3 安装 / 冷启 / verify（CP 不变；先装 CP）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" write \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin" \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-v4-run1" \
    --wbi-drop
```

期望 exit 0；`cponly-write.json` PASS；before `7ae3e710…` → after `7e6b3763…`；windows=10；readback=10/1241；`cponly-result.json` INCOMPLETE（待冷启 verify）。

**冷启动 #1（手工）**：拔 USB → 关机 → 取电池 ≥60 s → 装回 → 开机 → 正常进入 → 接 USB。

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-v4-run1"
```

期望 exit 0；`cponly-verify.json` PASS；readback `7e6b3763…`；`cponly-result.json` PASS / candidate。此时 AP 仍 stock → 屏幕应保持 stock 观感（无偏色），Finder/Monitor 还没有新 3 行。**FAIL → 停手，不进入 AP install。**

## 3. AP V4 install / 冷启 / verify

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" write \
    --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望 exit 0；`s2-write.json` PASS；appfw `writes=64 readback=64/697 after_sha=26ca5183…`；uxc_en `writes=3 readback_bytes=874 after_sha=81887923…`；uxc_zh `writes=3 readback_bytes=790 after_sha=37e982c8…`；`s2-wbi-drop.json` PASS；`s2-result.json` `INCOMPLETE / awaiting_cold_boot_verify`。

**冷启动 #2（手工，同上）**，然后：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" verify \
    --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望 exit 0；`s2-verify.json` PASS、`readback.all_ok=true`；读回 appFw `26ca5183…`、`_f` EN `81887923…`、`_f` ZH `37e982c8…`；func_j 仍 `9609ba79…`/`35f7f7ed…`。**FAIL → 停手，按 §5 回滚 AP。**

> **不能跳过 verify**（G4-redo 曾漏）；verify 前不要做菜单测试。

## 4. V4 菜单测试（核心；与真机结果对照）

### 4.1 进菜单前的屏幕基线

- 装 CP V3 + AP V4 冷启后：正常情况下屏幕应保持 **stock 观感**（AP helper 在镜头序列里读到 屏幕校色=关 → 发 temp4/profile15 → display 0 原厂直通）。**若历史 stored 残留**（0x7d1=0 或 色温/色调非标准），首启可能仍带偏色——这是预期残留；先记下，进菜单按 §4.2 归位（关 + 标准 + 标准），归位后仍不中性才停手。
- 进入 **设置 → 取景器/显示屏（Setup → Finder/Monitor）**。页末尾应有 **3 行**（在 垂直显示/Vertical Display 之后）：
  1. **屏幕校色 / Screen Color Calibration** — 选项 **关 / Off**、**开 / On**；默认 **关**。行描述：`开启后实时调整后背LCD色温与色调。关闭时恢复原厂直通。` / `Enable real-time rear LCD color temperature and tint adjustment. Off restores stock pass-through.`
  2. **屏幕色温 / Screen Color Temp** — 7 档：`暖 +4 (A4)`、`暖 +3 (A3)`、`暖 +2 (A2)`、`暖 +1 (A1)`、`标准 (0)`、`冷 -1 (B1)`、`冷 -2 (B2)`；默认 `标准 (0)`（value 4）。
  3. **屏幕色调 / Screen Tint** — 15 档：`偏绿 G+6`、`偏绿 G+5`、`偏绿 G+4`、`偏绿 G+3`、`偏绿 G+2`、`偏绿 G+1`、`偏绿 G+0.5`、`标准 (0)`、`偏品 M+0.5`、`偏品 M+1`、`偏品 M+2`、`偏品 M+3`、`偏品 M+4`、`偏品 M+5`、`偏品 M+6`；默认 `标准 (0)`（value 7）。
- 逐行拍后屏照片，记录每行标题/描述/选项（`docs/menu-log-template.md`）。
- 行描述应为 `_f` 2B/2D/2F 的合体版原文；option 描述同样显示对应行描述。
- **如果 3 行不出现/顺序错/标题空白/无法进入**：停手（见 §6）；不要继续写设置；回滚。

### 4.2 首次归位（防历史 stored 残留）

- 若 屏幕校色 不是「关」或色彩模式显示异常/未选中：先把 **屏幕校色 → 关**、**屏幕色温 → 标准 (0)**、**屏幕色调 → 标准 (0)**。记录初始值。
- 已知历史：V2-B 测试曾要求 stored 色彩模式归位 8（raw 7 = 标准）；V3 菜单测试被跳过。若 raw 残留 15（V3 原厂直通）→ 15 档列表无匹配项；选择「标准 (0)」即可归位。helper On 发 raw 15 只会得 display 0（中性），不会花屏。

### 4.3 真开关测试（核心）

| 步 | 操作 | 期望（待真机验证） |
|---:|---|---|
| S1 | 屏幕校色=关；色温=标准；色调=标准 | 后屏中性（原厂观感） |
| S2 | 保持关；把色调设为偏品 M+6（或暖+4 色温） | **屏幕仍中性**（关时 helper 覆盖发 4/15；此项验证开关真的门控） |
| S3 | 把屏幕校色切到 **开** | 屏幕应出现明显偏品（M+6）+所选色温；记录 |
| S4 | 切回 **关** | 屏幕立即恢复中性/原厂直通 |
| S5 | 开 + 冷启（拔电≥60s） | 开关仍为开，屏幕仍按上次色温/色调显示（持久化） |
| S6 | 关 + 冷启 | 开关仍为关，屏幕中性（持久化） |

- 若 S2 关时仍偏色 → 开关未门控/helper 没发 Off → 停手。
- 若 S3 开无变化 → helper On 未生效/CP 没收到 → 停手。
- 若开/关导致焦点、音频、菜单行为异常或出现读屏语音 → 立即回关并停手回滚（S-A 非语音副作用/语音 gate 检查）。
- 开关读取：A7CR 0x7d1 内部 0=开 / 1=关；菜单显示 关(1)/开(0)；BK4 0x02CF0475 持久化。

### 4.4 色温 7 档与色调 15 档（开状态下）

- 先 屏幕校色=开、色调=标准，逐档测色温：`暖+4(A4)` → `标准(0)` → `冷−2(B2)`；每档拍主菜单灰板（或滑块页）并记录；冷暖方向与幅度应可见。色温 value 0..6 → CP tag `0xA0|value`。
- 再 色温=标准，逐档测色调（至少 0/1/7/8/14 的菜单序：偏绿 G+6、偏绿 G+5、标准、偏品 M+0.5、偏品 M+6；建议全 15 档）；每档拍照。菜单序 c=0..14 → raw=14−c → display=1..15 → CP tag `0xB0|(14−c)`。重点确认：
  - 菜单序 0「偏绿 G+6」= display 1（强偏绿）；菜单序 7「标准 (0)」= display 8（中性）；菜单序 14「偏品 M+6」= display 15（强偏品）。
  - **方向不能反**（若 G+6 显示为偏品，说明 value/label 映射错）。
- 对比测量：沿用 V3/R′ 的主菜单灰板 ROI 量化方法（`v3/measure_plate.py`；3 行新增可能影响灰板 ROI，若自动检测失败改用固定 `--box` 或滑块页法；记录方法）。至少做 色调 0/7/14 与 色温 0/4/6 的量化对比；其余各档可定性/拍照。
- 记录每档实测值于 `v4/out/v4-menu-test-1/menu-log.md`。

### 4.5 SR 页 / func_j / 其它

- 进 **设置 → 可访问性 → 屏幕朗读**：应只剩 **Long Press to Switch + Screen Reader Language** 2 项（V4 不装 func_j，组标题恢复 stock「屏幕朗读」文案）；不应再有 3 行色彩项。
- 屏幕校色=开时观察读屏语音（应无，speech gate 仍 lock）；注意非语音副作用（焦点/导航/音频）。
- 检查其它菜单（EVF 色温、白平衡预设、HDR、副厂矫正等）未被 V4 改动/label 错乱；`_f` 只加了 31 个 ID，其它不变；`func_j` 不变。
- 记录任何崩溃/黑屏/异常/长描述截断。

### 4.6 回中性

- 把 屏幕校色=关、色温=标准、色调=标准；确认后屏回 stock 观感，拍 d0b/中性照片；再开始回滚。

## 5. 回滚（无论菜单结果如何，都回到 stock）

AP rollback（同一 out）：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" rollback \
    --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

冷启动 #3 → AP rollback-verify：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望 `s2-rollback.json` PASS、readback stock（appFw `10eee311…`、`_f` EN `1474d39e…`、`_f` ZH `64530df8…`）；`s2-result.json` `ROLLED_BACK / stock`；`s2-rollback-verify.json` PASS。

CP rollback：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-v4-run1" \
    --wbi-drop
```

冷启动 #4 → CP rollback-verify：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-v4-run1"
```

期望 CP readback `7ae3e710…`、`cponly-result.json` `ROLLED_BACK / stock`。收尾再跑只读核对（CP+AP STOCK OK）。

## 6. 通过 / 不通过 + 停手条件

**通过（V4 1 发）需全部满足**：
- CP V3/AP V4 install、冷启 verify、AP rollback/rollback-verify、CP rollback/rollback-verify 全 exit 0 且读回 shas 正确；
- Finder/Monitor 末尾出现 3 行，标题/描述/选项文案与 §4.1 一致（中/英文任一界面）；
- 真开关：默认关且中性；关时改色温/色调仍中性；开→生效；关→回中性；开/关均持久化（冷启）；
- 7 档色温、15 档色调方向/幅度合理（至少 0/7/14 + 色温 0/4/6 有量化/照片）；
- SR 页只剩 2 项；无语音/无非语音读屏异常；其它菜单未被破坏；
- 无崩溃/黑屏/花屏；回滚后 stock shas 全恢复。

**停手（立即，不重试）**：
- 3 行不出现/空白/错序/崩溃 → 停手回滚；记录；ui_type/loader 首要排查；备选 `--ui-type-b81` 需离线重 build，不要真机热改。
- 开关不能切、关不中性、开不生效 → 停手回滚。
- 开/关后语音、焦点、导航、音频异常 → 立即回关并回滚。
- 打开颜色后严重花屏/黑屏 → 回中性（如可）→ 回滚。
- WBI drop 超时：不要重跑 write/rollback；只补 `wbi-drop`：AP write 后超时 `stage2_driver.py wbi-drop --out <AP out>`；AP rollback 后超时 `stage2_driver.py wbi-drop --after-step rollback --out <AP out>`（以 `RUNBOOK-STAGE2.md` §4 为准）；CP 按 `v3` RUNBOOK/`cp_only_driver.py` 的 `wbi-drop` 参数；然后冷启对应 verify。
- `/usr` ext2 无 journal：rw 窗口内勿断电/拔线。
- 任何 verify FAIL：停手回滚，不回滚 CP 直到 AP 回 stock。
- 读出值不符/无法确认 → 停手，保留 out/照片，交 lead。

## 7. 回报清单

- `v3/cp-driver/out/v3-cponly-v4-run1/`（cponly-*.json、cponly-result.json、logs）
- `v4/stage2/out/v4-ap-install-1/`（s2-*.json、s2-result.json、logs；**必须含 s2-verify.json**）
- `v4/out/v4-menu-test-1/`：3 行/描述/开关/7 温/15 色调/持久化/SR 页/中性 照片；`menu-log.md`；量化 JSON（如有）
- 一句话结论 + 异常/停手原因；最终是否 CP+AP stock 已确认。

## 8. 关键 shas

- V4：appFw `26ca5183…`、`_f` EN `81887923…`、`_f` ZH `37e982c8…`、CP `7e6b3763…`。
- stock：appFw `10eee311…`、`_f` EN `1474d39e…`、`_f` ZH `64530df8…`、func_j EN `9609ba79…`、ZH `35f7f7ed…`、CP `7ae3e710…`。
- stage2：driver `15eda934…`、abi `1c943093…`、worker `bc9a6ccb…`、probe `92b5a6c4…`。
- 详细：`stage2/RUNBOOK-STAGE2.md`、`stage2/REPORT.md`、各子目录 `SHA256SUMS`。

> 本文件原为离线交付；**2026-12-29 已执行步骤 1–4（write/verify PASS）**，步骤 5–8 回滚待执行。菜单呈现/开关生效/持久化/非语音副作用等预期仍待真机验证。

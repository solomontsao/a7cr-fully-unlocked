# V4 菜单测试判读与停手指南（VERDICT-GUIDE）

> 作者：v4-menu-analyst（task-116 V4-LIVE-B）· 2026-12-29 · 纯离线
> 依据：`v4/RUNBOOK.md` §6/§7、`v4/verify/VERIFY-REPORT.md`、`v3/RUNBOOK.md` §6、`rprime/RUNBOOK.md` §6。
> V4 从未上机；本指南的「预期」是离线预测，真机以实际观测为准。**任何不确认 → 停手 → 取证 → 回滚 → 交 lead**，不要重试、不要 `--force`。

## 0. 总原则

1. 先看 JSON（write/verify/rollback 各步 exit code 与 shas），再看后屏/照片。
2. **无论菜单测试结果如何，都回到 stock**（AP rollback → 冷启 → rbv → CP rollback → 冷启 → rbv）。
3. 停手 = 立即、不重试、保留 `out/` 与照片；能连 MSC（054c:0e86）就先回滚，否则只读取证。

## 1. 通过 / 不通过 / 停手 总表

| 情况 | 判定 | 动作 |
|---|---|---|
| install/verify/rollback/rollback-verify 全 exit 0 且读回 shas 正确；3 行文案与 `EXPECTED.md` §1–3 一致；真开关 S1–S6 全符合；7 色温 + 15 色调方向/幅度合理（至少 tint c0/7/14 + temp 0/4/6 有量化/照片）；SR 页只剩 2 项、无语音/无非语音副作用；回滚后 stock shas 全恢复 | **V4 PASS** | 交 `out/`+照片+`menu-log.md`+量化 JSON |
| 方向/顺序对但幅度略小（量化受噪声） | 以方向/单调性为准，PASS（注明幅度） | 记录实测值，交 lead |
| 3 行不出现/空白/错序/崩溃 | **停手**（ui_type/loader 首要排查） | 拍照/录屏 → 回滚 → 交 lead（不自行 `--ui-type-b81`） |
| 开关不能切 / 关不中性 / 开不生效 | **停手** | 回滚 → 交 lead |
| 开/关后语音、焦点、导航、音频异常 | **停手**（非语音/语音副作用） | 立即回关 → 回滚 → 交 lead |
| 打开颜色后严重花屏/黑屏 | **停手** | 回中性（如可）→ 回滚 |
| tint 方向反了（G+6 显示为偏品） | **FAIL**（value/label 映射错） | 停手 → 回滚 → 交 lead |
| 全程各档与基线差 <±0.5–1%（含两端不动） | **FAIL**（颜色链路未生效） | 回中性 → 回滚 → 交 lead |
| verify FAIL（CP 或 AP） | **FAIL** | 停手，不继续，交 lead |
| WBI drop 超时 | 特殊 | 不重跑 write/rollback，只补 wbi-drop（见 §2.8） |

## 2. 逐类失败/停手判读

### 2.1 ui_type 不显示（3 行不出现）

- 现象：Finder/Monitor 页末没有 3 行，或空白/错序/崩溃。
- 首要排查：**ui_type=0x3f4**（V4 保持 R′ 基线）是否被 Finder/Monitor 接受；次查 loader RELACOUNT 前缀逆序（R′ 遗留）。
- 动作：**停手回滚**；拍照/录屏取证；**不要真机热改**。备选 `apply_menu_edits.py --ui-type-b81` 需**离线重 build + 重新发**（改 Ui 类型可能要求缺失的 +0x98 回调重定位，有额外风险）。

### 2.2 关不中性

- 现象：S1「关 + 标准 + 标准」后屏不中性（有偏色）。
- 先排除历史 stored 残留：进菜单先把 屏幕校色=关、色温=标准、色调=标准（§4.2 归位）后再看。
- 归位后仍不中性 → **停手回滚**。原因候选：helper 未发 `(0xA0|4, 0xB0|15)`、CP 未收到、装错候选/旧 UXC。

### 2.3 开不生效

- 现象：S3 切到「开」后屏幕无变化（改色调 M+6 / 色温暖+4 也不变）。
- **停手回滚**。原因候选：helper On 未生效、getter 读错、CP 没收到 `0xB0`/`0xA0`、stored 不是预期值。
- 注意区分「方向反了」：G+6 显示为偏品 = 映射错（FAIL，停手），与「没变化」不同。

### 2.4 持久化失败

- 现象：S5（开+冷启）后开关/色温/色调没有保持；或 S6（关+冷启）后不是关。
- 开关存储 BK4 `0x02CF0475`；色温/色调 stored 也应冷启保持。
- 持久化不符 → **停手回滚**；记录冷启前/后的菜单显示值。

### 2.5 非语音副作用（重点）

- 现象：屏幕校色=开（0x7d1=0）后出现读屏**语音**，或焦点/导航/音频/菜单行为异常。
- **立即回关（切回「关」）→ 回滚**。speech gate 仍 lock（语音应无）；非语音路径（焦点/导航）是 V4 未验证项，任何异常都按停手处理。

### 2.6 旧 raw 15（legacy stored）

- 现象：0x7d3 曾存 raw 15（V3 原厂直通），15 档列表无匹配 value 15 的项 → 菜单可能无选中项。
- 已知相机 stored 大概率是 raw 7（标准）。若显示异常/未选中：先选「标准 (0)」归位。
- helper On 发 raw 15 → display 0（中性/原厂直通），**不会花屏**；这本身不算故障。

### 2.7 SR 页异常

- 预期只剩 2 项（Long Press to Switch + Screen Reader Language）+ stock 组标题「屏幕朗读/Screen Reader」；**不应再有 3 行色彩项**。
- 若仍见 3 行（搬走未生效/重复）、只剩 1 或 0 项、或页内花屏/乱码/崩溃（SR children[2..4] 未清零的 R′ 遗留风险）→ **停手回滚**，拍照，交 lead。

### 2.8 WBI 超时（已知事故，勿重跑写/回滚）

- AP write 后超时：只补 `stage2_driver.py wbi-drop --out <AP out>`；AP rollback 后超时：`stage2_driver.py wbi-drop --after-step rollback --out <AP out>`（以 `stage2/RUNBOOK-STAGE2.md` §4 为准）。
- CP 侧超时：用 `cp_only_driver.py` 的 wbi-drop 参数（同 `v3/RUNBOOK.md`/`cp_only_driver.py`）。
- **不要重跑 write/rollback**；补 wbi-drop 后冷启对应 verify。若 rollback JSON 已 PASS 且 readback=stock，说明文件回滚已成功，只差 WBI drop。

### 2.9 回滚目标 shas（必须逐一核对）

| 对象 | V4 候选（回滚前） | stock（回滚后目标） |
|---|---|---|
| appFw | `26ca5183…` | **`10eee311…`** |
| `_f` EN | `81887923…` | **`1474d39e…`** |
| `_f` ZH | `37e982c8…` | **`64530df8…`** |
| func_j EN / ZH | 不写，保持 stock | **`9609ba79…` / `35f7f7ed…`** |
| CP | `7e6b3763…` | **`7ae3e710…`** |

- 回滚顺序：**先 AP 回 stock，再 CP 回 stock**（RUNBOOK §5）。收尾只读核对 CP+AP **STOCK OK**。
- 任何 rollback-verify 读回不是 stock shas → **停手**，只读取证，回 lead。

## 3. 停手红线（任一触发，立即停、不重试）

- 3 行不出现/空白/错序/崩溃；开关不能切、关不中性、开不生效。
- 开/关后语音、焦点、导航、音频异常；打开颜色后严重花屏/黑屏。
- 任一步 exit != 0（**不要重跑同一条命令**，看该步 JSON 的 `stop_reason`）。
- 写入 txn 期间（CP write / AP install / 两个 rollback）勿拔线/断电/关机；`/usr` ext2 无 journal，rw 窗口勿断电/拔线。
- 任何失败后**不要 `--force`、不要手动改文件、不要重试写入**；保留 `out/` 与 `events.jsonl`。

## 4. 机主回报清单（交 lead 用）

- [ ] `v3/cp-driver/out/v3-cponly-v4-run1/`（cponly-write/verify/rollback/rollback-verify/result + logs）
- [ ] `v4/stage2/out/v4-ap-install-1/`（s2-write/wbi-drop/**s2-verify**/rollback/rollback-verify/result + logs）
- [ ] `v4/out/v4-menu-test-1/`：Finder/Monitor 3 行照片、各描述/选项照片、S1–S6 开关照片、7 档色温、15 档色调、SR 页、其它菜单抽查、回中性照片
- [ ] `menu-log.md`（按 `v4/docs/menu-log-template.md` 填；未测项标未测，不写 PASS）
- [ ] 量化 JSON（如有；注明 ROI/方法；自动 ROI 失败时写替代方法）
- [ ] 一句话结论 + 异常/停手原因
- [ ] 最终 CP+AP stock 已确认（只读核对 CP+AP STOCK OK）
- [ ] 若 3 行不出现：附菜单照片/录屏/是否崩溃；**不要自行尝试 `--ui-type-b81`**

> 其余详见 `EXPECTED.md`（期望表）、`PHOTO-PLAN.md`（拍照）、`analyze_measurements.py`（量化）。

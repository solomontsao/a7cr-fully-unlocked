# A7CR 机内屏幕校色（V2-B）· 方案与研究

> 研究预发布 · 2026-12-24 · 仅 **Studio 2.11 build pair**
> 配套：[使用与上机说明](../../docs/SCREEN-COLOR.zh-CN.md) · [验证记录](../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md) · [screen_color 包索引](../../screen_color/README.md) · [数据与读表说明](data/README.md)

这份文档讲 **为什么是现在这个样子**：两轴菜单的语义、白点/tint 数学、state 与组合式、几个硬取舍（D1 Matrix2 停用、16 档全 tint、默认 8、4 暖 2 冷、0x7d1 总开关未 build），以及一路失败史。实现与上机步骤在[使用说明](../../docs/SCREEN-COLOR.zh-CN.md)，证据与数字在[验证记录](../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md)。

---

## 0. 一页摘要

- **是什么**：A7CR 后屏 LCD（slot 0）的机内实时校色菜单。复用 `设置 > ★可访问性 > 屏幕色彩调节` 的 **色温 (A-B)**（原 Screen Reader Speed，`0x7d2`，7 档）和 **色彩模式 (0-15)**（原 Screen Reader Volume，`0x7d3`，16 档）两行；开关（`0x7d1`）仍恒关（voice lock）。
- **来自哪里**：Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）；A7CR 侧重新定位了 7 个 hook、cave/live_code、state 地址与全部 AP 锚点。
- **怎么生效**：AP helper（appFw 14 窗 / 255 B）+ 2 个 UXC（新文案，变长）→ BB IPC `0x0164`（dev=1，`0xA0|raw` 色温 / `0xB0|raw` 色彩模式）→ CP live 引擎（`0xBC5EA`/`0x4515A8`/`0x4516E2`/`0xAD975A`/`0xAD9808`/`0xAD9E60`/`0xADA6FA` 7 hook + `0xB273E0` 176 B cave + `0xB274E0` 1,044 B live_code）→ state `0x10C800` → gain。
- **V2-B**：16 档 **全 tint 阶梯**（0 固件预设 → 1–7 偏绿 G+3.5→G+0.5 → **8 原厂直通** → 9–15 偏品 M+0.5→M+3.5），`BOOT_PROFILE_RAW=7` 使 state 零 → display 8（默认原厂）。7 档色温 4 暖 2 冷（+10 … −5，每档 2.5 `temp_ab`）。
- **为什么**：A7CR 的 Matrix2 在 `through=0` 时整屏洋红（6 候选），永久停用 → 没有 saturation/hue；gamma 路径有静态/实测冲突 → 用户选择只走已验的 **gain（`white_point_gains`）**。**全表 matrix=identity、through=1、无 `FLAG_MAT2`。**
- **写什么**：`/cp/cpapp-b.bin` **10 窗 / 1,241 B**（157 diff runs / 792 B）；`/usr` 3 件（appFw 14 窗 255 B + UXC EN 46+864 @158,100 + UXC ZH 46+880 @138,300）。**不写** state 页、NOR、`nflasha1`、`/setting`。
- **真机**：写入/verify/菜单测量 PASS；**回滚待机主执行**（`final_state=candidate`，`rollback=null`）。
- **边界**：只有 Studio 2.11；0x7d1 仍恒关；display 0 = 固件预设是假设；EVF/HDMI/录制未单独验证；G2 仅纸面；照片量化、无仪器。

---

## 1. 来源与范围

| 项 | 说明 |
|---|---|
| 上游 | Jack（QAQLeonard/a7c2-tools）PR #123，head `3a9b6f9569ddaac17707aec5c056b212c0b30977` |
| 上游设计 | 菜单复用 Screen Reader Speed/Volume 两行；BB IPC `0x0164`；状态→配置→gain/matrix/gamma 的 live 引擎；白点/矩阵/Q8 数学；`A7_FIXED` 部署概念（A7C2 侧） |
| A7CR 重定位 | CP：5→7 个 hook、cave/`live_code`、state `0x10C800`、vtable/寄存器地址（硬件寄存器地址族与 A7C2 相同）；AP：notify 尾、helper、3 个 clamp + voice gate、UXC 标签组、BK4 键 |
| A7CR 差异 | **gain 三元组序 = (R,G,B)**（A7C2 PR 是 B,G,R）；**Matrix2 不可用 → 永久停用**；`BOOT_PROFILE_RAW` 7；16 档表全换；UXC 改文案（EN 158,964 / ZH 139,180） |
| 生效面 | 后屏 LCD（slot 0）；不改 EVF 目标；无签名、无 DAT、不是固件升级 |
| **不声称** | 不声称已修 Matrix2 根因；不声称 gamma 已生效（V2-B 不用）；不声称 EVF/HDMI/录制；不声称有 G2 恢复路径 |

菜单 4 行：`屏幕色彩调节` 开关（`0x7d1`，恒关）、`色温 (A-B)`（`0x7d2`，7 档）、`色彩模式 (0-15)`（`0x7d3`，16 档）、`长按切换`（`0x7d4`，无关）。两行被重用的 attribute 与 option 数来自 Sony 原菜单表；`0x7d2` 的 7 个 option row 是 A7CR appFw 里固定的（`0x59d94ec + i*0xb8`），所以我们**不能**凭空加第 8 个 Speed 档。

---

## 2. 两轴、state 与组合

### 2.1 菜单 → raw → display

| 菜单行 | 底层键 | raw 范围 | 映射 |
|---|---|---|---|
| 色温 (A-B) | `0x7d2` / BK4 `0x02cf0476` | 0..6 | `temp_idx = raw`；`temp_ab = (4 − raw) × 2.5`；默认 raw 4 = 标准 |
| 色彩模式 (0-15) | `0x7d3` / BK4 `0x02cf0477` | 0..15 | **`display = 15 − raw`**；默认 raw 7 → display 8 = 原厂直通（V2-B） |

- 默认 `BOOT_TEMP_RAW = 4`（标准）、`BOOT_PROFILE_RAW = 7`（V2-B 改成 7：V2-A/旧表是 8 → display 7）。
- 菜单显示的数字就是 **display**。`0x7d3` 的 raw 与 display 反序；CP 机器码 `ldrb [state+6]; and #0xf; eor #7; muls #28`（= raw ^ 15 = 15 − raw）选表。

### 2.2 state：64 B @ `0x10C800`（file `0x4800`）

| 偏移 | 字段 | 编码 | state 零（开机默认） |
|---:|---|---|---|
| +5 | `temp_idx` | `temp_idx ^ 4`（0..6） | 4 → 标准（temp_ab 0） |
| +6 | `color_idx` | `color_idx ^ 7`（0..15） | 7 → display `15 − 7` = **8** → 原厂直通 |
| +7 | `dirty` | 0 clean / 1 pending / 2 repeated | 0 |
| 其它 | 保留 | 0 | — |

- **零 state = 默认原厂**：`decode_live_state(0)` → temp 4 / color_idx 7 / display 8 / Stock Neutral。
- `encode_live_state(4,7,0) == bytes(64)`；候选文件里 state 页仍是 64×0（`state_file_zero: true`），运行期由 CP 启动清零 + AP stored 值决定。
- AP→CP 的 `0x0164`（`dev=1`）：`value` 高 4 位 tag — `0xA0|raw` = 色温（写 state+5），`0xB0|raw` = 色彩模式（写 state+6）。比较旧值→不同才 `dirty=1`；LCD active 时 request=1；tick tail 重发；dirty 清掉后才 apply。
- **stored setting 残留**：AP helper 冷启后把 stored 的 `0x7d3` 值（tag `0xB_`）发给 CP → 只有 stored=8 才是 display 8。上机/拍照前先把 `色彩模式` 设 8、`色温` 设 标准。
- 为什么 state 在 `0x10C800`：round2 把状态从原 `.data` 搬到一块 **AP=1 RW** 的页（MMU 重放：`0x10C800` AP=1 RW-XN），文件页 `0x4800..0x4840` 必须 stock-zero；G3 探针真机已验证该页运行期可写（写 1 → 读回 1 → 青屏）。

### 2.3 profile = 28 B，组合式

| 字节 | 类型 | 内容 |
|---:|---|---|
| 0..2 | u8×3 | `rgb_gain_q7`：**R, G, B**（128=1.0；32..240） |
| 3 | u8 | live flags：`0xB0` magic ｜`0x01` MAT2_THROUGH ｜`0x04` gamma_en ｜`0x08` gain_en → `0xB1` 中性 / `0xB5` gamma / `0xB9` gain |
| 4..9 | i16×3 LE | `gamma_poly_q10` = (c0,c1,c2)；`0,0,0` = 无 tone |
| 10..27 | u16×9 LE | `matrix2_q8`；V2-B 恒为 identity |

```python
def compute_active_config(boot_norm, temp_idx, color_idx):
    temp_idx = clamp(int(temp_idx), 0, 6)
    display = 15 - (int(color_idx) & 0x0F)                  # 菜单显示
    temp_tbl, prof_tbl = encode_lookup_tables(boot_norm)    # 7×4 B + 16×28 B
    entry = bytearray(prof_tbl[display*28 : display*28 + 28])
    for i, t in enumerate(temp_tbl[temp_idx*4 : temp_idx*4+3]):
        entry[i] = clamp((entry[i] * t + 64) >> 7, 32, 240)  # 仅前 3 字节 gain
    return bytes(entry)                                      # bytes 3..27 原样
```

→ **`active.gain = round_clamp(profile.gain × temp.q7 / 128)`；`active.poly/flags/matrix = profile`。** 两轴：色温 = 全局白点乘性倍率；色彩模式 = 该档配置（V2-B 全是 tint）。要「只调 tint」→ 色温 = 标准 (0)。7×16 = 112 格全表见 [v2b-grid-7x16.json](data/v2b-grid-7x16.json)（V2-B 无格触 32/240 clamp）。

---

## 3. 数学

### 3.1 `white_point_gains(temp_ab, tint_gm, tone=1.0)`（`a7cr_sc_common.py`）

```
mired   = D65_MIRED + 5.0 * temp_ab             # D65_MIRED = 1e6/6504 ≈ 153.75
(u,v)   = _daylight_uv(mired)                   # CIE 1960 uv 日光轨迹（4000–25000K）
n       = 轨迹在 mired 处的单位法线（±0.5 mired 差分，旋转 90°；正 = 绿）
duv     = -0.002 * tint_gm                      # 符号：正 tint_gm = 品红 M（轨迹下方）；负 = 绿 G
target  = (u + n_u*duv, v + n_v*duv)
ratio   = linear_srgb(target) / linear_srgb(D65)   # uv→xy→XYZ→线性 sRGB
gains   = (ratio / max(ratio)) ** (1 / (2.6 * tone))  # max 归一；PANEL_GAMMA=2.6
q7      = round(128 * gains), clamp 32..240
```

常量：`MIRED_PER_STEP = 5.0` · `DUV_PER_STEP = 0.002` · `PANEL_GAMMA = 2.6` · `WB_LIMIT = 10.0`（`normalize` 对 `temp_ab`/`tint_gm` 的界）· `D65_MIRED = 1e6/6504`。

- **tint_gm**：G–M 轴（`duv = −0.002·tint_gm`）；**+ = 品红 M（压 G）**，**− = 绿 G（压 R/B）**。每 1 个 `tint_gm` = 0.002 Duv；V2-B 每档 0.5 → **0.001 Duv/step**。
- **temp_ab**：A–B 轴（沿日光轨迹）；**正 = 暖（mired↑、CCT↓）**，负 = 冷。`temp_ab` 单位（1 个 `temp_ab` = 5 mired）与菜单档（1 raw 档 = 2.5 temp_ab = **12.5 mired**）不同，别混。
- **max 归一**：最强通道保 1.0（不靠推高某通道加暖，保高光 headroom），其余压下去 → 「减光型」白点；暖时 R=128、G↓、B↓↓；冷时 B=128、R↓、G↓。
- **`^(1/(2.6·tone))`**：gain 乘在 gamma 编码后的码值上（Gamma49 之前），线性光比换算成码值增益才开这个根；`PANEL_GAMMA=2.6` 是上游假设、非 A7CR 实测（只影响 Duv→码值增益的幅度换算）。
- `tone = tone_exponent(boot['gamma_poly_q10'])`；neutral boot poly=0 → **tone=1**。V2-B 的 boot 是 neutral，所以没有耦合。

### 3.2 轴表（neutral boot）

**色温 7 档**（`TEMP_STEPS`；raw 0..6；每档 2.5 `temp_ab` = 12.5 mired）：

| raw | 标签 | temp_ab | mired | CCT 标称 | gain (R,G,B) | R/G | B/G |
|---:|---|---:|---:|---:|---|---:|---:|
| 0 | 暖 +4 (A4) | +10.0 | 203.75 | 4908 K | 128, 118, 104 | 1.0847 | 0.8814 |
| 1 | 暖 +3 (A3) | +7.5 | 191.25 | 5229 K | 128, 121, 110 | 1.0579 | 0.9091 |
| 2 | 暖 +2 (A2) | +5.0 | 178.75 | 5594 K | 128, 123, 116 | 1.0407 | 0.9431 |
| 3 | 暖 +1 (A1) | +2.5 | 166.25 | 6015 K | 128, 126, 122 | 1.0159 | 0.9683 |
| **4** | **标准 (0)** | **0.0** | 153.75 | 6504 K | **128, 128, 128** | 1.0000 | 1.0000 |
| 5 | 冷 −1 (B1) | −2.5 | 141.25 | 7080 K | 122, 124, 128 | 0.9839 | 1.0323 |
| 6 | 冷 −2 (B2) | −5.0 | 128.75 | 7767 K | 116, 121, 128 | 0.9587 | 1.0579 |

**tint 阶梯**（V2-B：`tint_gm` −3.5…+3.5，每档 0.5）：

| tint_gm | Duv | unit gain (R,G,B) | q7 gain | R/G | B/G | V2-B 档 |
|---:|---:|---|---|---:|---:|---|
| −3.5 | +0.0070 | 0.9505,1,0.9575 | 122,128,123 | 0.9531 | 0.9609 | d1 偏绿 G+3.5 |
| −2.0 | +0.0040 | — | 124,128,125 | 0.9688 | 0.9766 | d4 偏绿 G+2 |
| −0.5 | +0.0010 | — | 127,128,127 | 0.9922 | 0.9922 | d7 偏绿 G+0.5 |
| 0 | 0 | 1,1,1 | 128,128,128 | 1.0000 | 1.0000 | d8 原厂直通（absolute） |
| +0.5 | −0.0010 | — | 128,127,128 | 1.0079 | 1.0079 | d9 偏品 M+0.5 |
| +2.0 | −0.0040 | — | 128,124,128 | 1.0323 | 1.0323 | d12 偏品 M+2 |
| +3.5 | −0.0070 | 1,0.9521,0.9937 | 128,122,127 | 1.0492 | 1.0410 | d15 偏品 M+3.5 |

（完整 16 档与 112 格见 [v2b-table.json](data/v2b-table.json) / [v2b-grid-7x16.json](data/v2b-grid-7x16.json)。）

### 3.3 相对档：`_preset_with(boot, cfg)`

V2-B 的 16 档大多是**相对档**：在 boot 预设上叠加，而不是绝对指定：

| cfg 键 | 作用 | 算法 |
|---|---|---|
| `tint_gm` | G–M 轴 | `white_point_gains(0, tint_gm, tone)` → 逐通道乘 boot gains → `scale = max(boot)/max(moved)`（最强通道维持 boot 最大）→ clamp；**只动 gain，gamma poly 保持 boot 原值** |
| `contrast` | 中调 S 曲线 | `k=0.06·contrast`；目标 `g + k·g·(1−g)·(2g−1)` → `_fit_poly` 最小二乘成 c0,c1,c2（Q10） |
| `gamma_ratio` | 相对 gamma | 目标 `(eval(poly,v)/1024)^ratio` → 拟合 poly；再 `ratio2 = tone/tone_exponent(new_poly)` → `gains = clamp(128·(gain/128)^ratio2)` |

- `BOOT_DEFAULT` → 直接用 boot cfg（V2-B 的 d0）；`absolute: True` → `normalize(cfg)` 从零算（V2-B 的 d8：`{}` → 128/128/128、gamma 0）；其余 → `_preset_with(boot, cfg)`（V2-B 的 1–7、9–15）。
- 本构建 boot 是 **neutral**（`DEFAULT_CONFIG = {'in_camera_menu': True}` → gain 128/128/128、poly 0、identity），所以相对档就表现为「纯 tint」。**若改 boot，相对档会叠在 boot 上，绝对档不动**；本方案没有改 boot。
- **V2-B 没有 gamma/contrast 行**；上面的 contrast/gamma 是引擎保留能力（V2-A 曾用），不参与 V2-B。

### 3.4 tone 曲线（记录；V2-B 恒 0）

`v' = v + v·t·(c0 + c1·t + c2·t²)`，`t = 1024 − v`，Q10/ARM 定点；对 Gamma49 的 3×49 = 147 个 halfword 逐点变换，同一条曲线作用于 R、G、B（只改亮度、不改色度比）。gamma 类档 `flags` 有 `gamma_en`、gain 恒 128 —— 这条路径在 G4-redo 有实测/静态冲突（见 §4.4）。V2-B 全表 `gamma_poly_q10 = 0`、无 `gamma_en`，所以不依赖它。

### 3.5 8-bit 量化的后果（读表必看）

`(a·t+64)>>7` 与 clamp 让「cfg 严格」不等于「gain 每通道严格」：

- d2 与 d3 的 R 都是 123（tint −3.0 vs −2.5）；d12 与 d13 的 G 都是 124；d12→d13 的 **B/G 1.0323→1.0242 回落 0.8%**、G 占比 +0.09pp，d14 又回 1.0325。
- `tint_gm` 参数、**R/G 主轴**、G 绝对值单调非降；**采样档 d1/d4/d7/d8/d9/d12/d15** 的 R/G 与 B/G 都单调。
- 判读：按 R/G 主轴与采样档；不要逐通道要求严格单调。全 7×16 无 clamp（gain 范围 100..128 在表内）。

---

## 4. 为什么是这样：决策与取舍

### 4.1 gain 序 = (R, G, B) — round4 真机钉死

- 早期按上游 A7C2 的 `(B,G,R)` 命名写 A7CR，Stage1 demo 屏幕「变紫」→ round4 用两个 gain-only 单通道探针定位：`probe_r0`（cfg0=64）→ 屏幕**青**（R 被压 ⇒ cfg0=R）；`probe_r1`（cfg1=64）→ **品红**（G 被压 ⇒ cfg1=G）。
- ⇒ A7CR 的 gain 三元组是 **(R,G,B)**；修序 demo = `[127,128,119]`（B 降 7% → 暖）真机固定 WB 三张验证：B/G 降 ~5.7%、亮度 +3–5%、rollback 回 stock。
- 这一条对 V2-B 的 tint 阶梯同样成立：`tint_gm<0`（绿）压 R/B；`tint_gm>0`（品）压 G。V2-B 的 B/G、R/G 预测即按 (R,G,B) 算。

### 4.2 D1：Matrix2 永久停用

- `sat_only`（saturation=+2，只装 MAT2，flags 0xA2）→ 整屏洋红（背景 (227,36,236)）；`m2_identity_lsb`（identity 矩阵）→ 仍洋红；`m2_through_only`（不覆盖系数，只把 through 清 0）→ 仍洋红；`m2_explicit_zero_offset` 也洋红。
- ⇒ **六候选证明：触发因素是 `through=0` 路径本身**，与系数、offset 无关（through=1 的 gain-only 探针正常）。根因（何时/为何 through=0 会走另一套未初始化/别的数据）未查明；`VPH_SET_MAT2_THROUGH` 无 BL caller、vtable 间接调用未追完。
- 决策 **D1=A**：**永久停用 Matrix2**，不再追根因，不提供 saturation/hue；所有档 `matrix=identity`、`through=1`、无 `FLAG_MAT2`；静态引擎 round5 起强制停用（`mat2_en=False`，saturation/hue/非恒等 matrix → `ValueError`）。
- 结果：16 档只能由 gain/gamma 组成。V2-B 更进一步全用 gain。

### 4.3 7 档色温为什么 4 暖 2 冷

- 色温行借 Sony **Screen Reader → Speed** 的 `0x7d2`，它在 A7CR 菜单表里是 **7 个 option row（raw 0..6）**，出厂默认 **raw=4**。
- 「未改设置 = 标准 = 原厂中性」是不变式：`BOOT_TEMP_RAW=4`、`state[+5]=raw^4`、零 state → 4、`steps[4].temp_ab=0`。于是 raw 0..3 = 4 个暖档、raw 5..6 = 2 个冷档 → **4 暖 2 冷**（范围 +10 / −5）。
- 每档步长是对称的 ±2.5 `temp_ab`（12.5 mired）；**不对称的只是档位数**。要 3 暖 3 冷，必须把「标准」从 raw 4 挪走（破 boot 不变式 + 改 BK4 默认 + UXC 重标）→ 不做；要范围对称可只改冷侧（S2，未做）。
- upstream A7C2 也是 7 槽、默认 4、4 暖 2 冷（步长 +8/+6/+4/+2/0/−3/−6）；round7 改成均匀 ±2.5。
- tint 轴本身对称：1–7（G+3.5…G+0.5）与 9–15（M+0.5…M+3.5）都是 0.5 步，幅度对称。

### 4.4 V2-A → V2-B 的取舍

**时间线**：G4-redo（P3a 表 `66f3cf78…`）实测：菜单出现、色温生效、15 强红生效；tint 1–4 方向一致但只有 2–5%；**gamma/contrast 8 档看上去几乎没变**。

1. `gamma-audit`（静态）：live 的 gamma 只在 Entry 3 `mat2_gam49_handler` 里，Entry 3 只能经 `display_parameter_dispatch`（`0x558D34`）到；G4-redo 菜单路径上这条 dispatch 没被调用（中高置信，排除法；gain 另有不经 dispatch 的路径）→ 推「gamma 未应用」。
2. `photo-analysis`（20 张照片，未填充灰格）：8 个 gamma/contrast 档的 Y 与 v=196 预测**同号**、**Spearman=1.000（v 300–504）**、幅度≈预测@v≈350–450（灰格等效码值≈444）→ 认为 gamma 在灰格上生效，与静态结论冲突；两者未用「主菜单大灰板 d5」的 1 发裁决。
3. `rebalance`：在 D1 约束内给强化表 **V2-A**（tint ±5/±10、gamma/contrast 加强、warm red [148,128,104] 等；预测 peak ≥7%）+ 备选 V2-G（全 gain）/ V2-MIN（只加强 tint 5 档）。→ `round7/v2` 建成 V2-A（`319411a9…` / `f269fec7…`，UXC 不变）**但从未上机**。
4. 用户随后选择 **V2-B**：16 档 **全 tint 阶梯**（0 固件预设 / 1–7 绿 / **8 原厂直通** / 9–15 品；默认 8）。**理由**：只走已验的 gain 路径（不押注 gamma 争议）、表简洁、顺序单调可量化；代价是幅度小（每档 0.5，最大 ±4.9%）且没有 gamma/对比度/饱和度的「外观」档。

**保留的工具**：`gamma_at_gain`（`6cde08f6…`，在已验必被调用的 gain handler 里做 gamma → `VPH_SET_GAMMA`）与 `ipc_force_request`（`bbffadf6…`，4 字节去掉 active 门）是当时为裁决准备的 1 发候选，**未上机**。V2-B 不需要它们。

### 4.5 0x7d1「总开关」：分析完成、**未 build**

- 现状：`0x7d1` 被 voice lock 钉死 Off。机制 = 1 个 speech gate（`0x17b07cc` `mov w0,#0; ret`，10 个语音入口检查）+ 3 个 setter clamp（`0x1c11f00` / `0x2578868` / `0x2b2c5f0`）；AP helper 224 B 占着 cave（`0x17b07fc` 起）——gate 一旦放行，语音入口会执行 helper 字节 → 崩。helper 必须保持 224 B、gate 必须保持 OFF。
- 设计 **S-A**（推荐，AP-only，CP 不改）：把 3 个 clamp 改回 stock（0x7d1 恢复 0/1 值域与持久化，菜单能显示开/关），**保留 speech gate**；hook `0x7d1` notify 尾（`0x1c11ee0` → helper，与 0x7d2/0x7d3 同型）；Entry 2 读 `0x7d1` getter `0x27795ac`：开 → 发当前 temp/profile；关 → 发 boot 值 `(4,8)` → CP state 全零 → 中性。
- 交叉验证：`71/71` 复算 + `13/13` Unicorn；结论 `CONDITIONAL_GO`，有 8 条必改（M1–M8，含 Entry2 偏移、UXC `0x0200878b..8e`「长按切换」行确实显示、active 断言、回滚前先把开关拨回关等）。**机主指示暂不 build**（`round7/g4-diag2/switch-0x7d1/{mechanism,design,verify}/`）。本发布 0x7d1 仍恒关。
- 所以：**不要期待菜单里打开开关有效**；开关显示「关」是设计，不是失败。S-A 的未证风险 = 「0x7d1=On 时 Sony 读屏非语音副作用」（R1）。

### 4.6 display 0 = 固件预设（假设）

- 用户 V2-B 表里 display 0 未指定语义 → 保留 round7 原「固件预设」= `BOOT_DEFAULT`（= boot cfg）。**这是假设，需机主签字**。
- 本构建 boot 是 neutral → **d0 与 d8 逐字节相同**（128/128/128 + gamma 0 + through 1）。所以 d0 与 d8 视觉相同，不算失败；**非 neutral boot 时 d0 == boot ≠ d8**；若期望 0 = 原厂直通，需要重签表 + rebuild。
- 另一个默认逻辑：AP helper 冷启会把 stored `0x7d3` 值发给 CP；只有 stored=8 才默认 display 8。上机/拍照前先把 `色彩模式` 设 8。

---

## 5. 失败史 / 已排除假设（摘要）

| # | 阶段 | 现象 | 结论 / 处置 |
|---:|---|---|---|
| 1 | round4 gain 序 | Stage1 demo 屏幕「变紫」/ 预测方向反 | 两个单通道探针：cfg0=64→青 ⇒ R；cfg1=64→品红 ⇒ G → **序 = (R,G,B)**；旧 (B,G,R) 假设排除 |
| 2 | round4 Matrix2 | sat_only / identity / zero-offset / through_only **全部整屏洋红**（6 候选）；through=1 正常 | 触发因素 = **through=0 路径**，与系数/offset 无关；根因未明；**D1=A 永久停用** |
| 3 | round5 静态 | Stage1 修正候选 `f2f9b0be…` 真机暖+略亮（固定 WB：B/G −5.75%、亮度 +4.43%） | 静态 gain+gamma 引擎定稿（D2=A）；这是「gamma 真机能工作」的唯一直接证据（静态路径，不是 live） |
| 4 | round7 P3a | live 引擎 v2 建成（`66f3cf78…`）；G3 探针 PASS（青屏）；CP-only PASS（state=0 中性） | `0x10C800` 运行期可写；live 引擎装上不崩、默认中性 |
| 5 | 首次 G4 | 菜单出现、值可改、**屏幕无变化** → G4 FAIL | 复盘：CP-only 之后 CP 已回滚 stock，AP install 只写 nflasha15 → **CP 是 stock**；不是 AP→CP 链路断。修正顺序：先装 CP → 再 AP |
| 6 | G4-redo | 色温/强红生效；tint 1–4 方向对但弱；gamma/contrast 不明显（20 张照片） | 色温 4 档、tint、15 全部与模型吻合；**gamma 争议未裁决**；本轮 AP verify 漏跑（流程疏漏） |
| 7 | 诊断 | photo-analysis 说 gamma 生效；gamma-audit 说 dispatch 未调用 | 未裁决；V2-A 依赖 gamma → 未上机；用户改选 V2-B（全 gain） |
| 8 | V2-B 构建 | V2-A `319411a9…` 被 V2-B `5822a911…` 取代；`BOOT_PROFILE_RAW` 8→7；UXC 改 3 条 → 新 sha/size | V2-A 及其 UXC 标废；V2-B 离线 64/64、44×2×2、113/113、42+41、48/96/10/70 全过 |
| 9 | 交叉验收 | `PASS_WITH_REQUIRED_FIXES / HOLD`：RUNBOOK 未合并、out 路径、回滚顺序、顶层 SHA 缺 stage2 | 全是文档/清单层；lead 修完（RUNBOOK 合并、out 统一、顺序统一、SHA 164 条 OK）；`doc_checks` 44/50 未重数；候选字节未动 |
| 10 | V2-B 真机 | write/verify/AP verify/菜单测量 PASS；回滚待执行 | R/G 0.945/0.957/0.992/1.000/1.017/1.035/1.043 vs 预测 0.953/0.969/0.992/1.000/1.008/1.032/1.049，单调；B/G 噪声大 |
| 11 | 测量口径 | 滑块页不是大灰板；无 d8 照片用 d0 基线；B/G 噪声；d15 用整屏去滑块 | 已如实记录在验证记录边界；`measure_plate.py` 未用于 V2-B |

**已排除 / 不要复活**：BGR gain 序（round4 已否）；Matrix2 saturation/hue（through=0 洋红，D1 永久停用）；「整屏亮度漂移 = 曝光漂移」（是填充格数量）；「整屏均值判 gamma」（被白字/填充格污染）；「V2-A 已上机」（没有）；「V2-B 已回滚」（没有，rollback=null）；「0x7d1 可开」（未 build，恒关）。

---

## 6. 复现与文件

- **关键 sha**：studio cpapp `5822a911…`（golden `2ffa7bd2…`）· UXC `c810ec67…` / `611a4b73…` · CP driver `fec1ff20…` · stage2 driver `9b058bc1…` · appFw 候选 `262977cd…` · stock `7ae3e710…` / `10eee311…` / `9609ba79…` / `35f7f7ed…`（全文见 [hashes.json](data/hashes.json)）。
- **数据**：[v2b-table.json](data/v2b-table.json)（16 档 + 7 色温）、[v2b-grid-7x16.json](data/v2b-grid-7x16.json)（112 格）、[v2b-menu-test.json](data/v2b-menu-test.json)（V2-B 7 档实测）、[g4-redo-measurements.json](data/g4-redo-measurements.json)（20 张）、[hashes.json](data/hashes.json)、[validation-summary.json](data/validation-summary.json)；读表注意见 [data/README.md](data/README.md)。
- **原件**：`screen_color/verify/VERIFY-REPORT.md` + `verdict.json` + `MF-RESOLUTION.md`；`screen_color/live/evidence/`、`cp-driver/evidence/`、`stage2/evidence/` 的测试输出；`screen_color/out/v2b-menu-test-1/` 的测量摘要；实机 run JSON 在 `screen_color/cp-driver/out/v2b-cponly-run1/`、`screen_color/stage2/out/v2b-ap-install-1/`。
- **重建（完整工作树）**：

```bash
cd "<工作树根>/work/screencolor-port/round7/v2b/live"
python3 build_candidate.py --variant both
python3 run_tests.py
python3 verify_candidate.py --dir out/studio211 --rebuild
python3 verify_candidate.py --dir out/golden201 --rebuild
```

`build_candidate.py` 会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，读 stock `work/screencolor-port/cp/cpapp-b.bin`、`work/live/out/parts/nflasha15.bin`；**clone 出来的 `screen_color/` 不能重建**（只能 `shasum -a 256 -c SHA256SUMS` 153/153）。`screen_color/` 是产物快照，与工作树 `v2b` 内容逐字节一致（打包时逐一 sha 比对）。**重新写候选会改变 sha 台账**（`candidate_index.json` / evidence 时间戳/哈希）——不要只改一半。

---

## 7. 边界与未决

- **只适用 Studio 2.11 build pair**（stock cpapp `7ae3e710…` / appFw `10eee311…` / UXC `9609ba79…` `35f7f7ed…`）；不要用于 2.70 或其他版本。
- **V2-B 回滚尚未执行**（`final_state=candidate`、`rollback=null`；待机主按使用说明回滚）。**不要写已回滚**。
- **0x7d1 仍恒关**；总开关 S-A **未 build、未上机**。
- **display 0 = 固件预设** 是假设（neutral boot 下 d0==d8）。
- **V2-A 从未上机**；V2-B 只有 7 个采样档拍了照（d1/d4/d7/d0/d9/d12/d15），其余 9 档是模型预测。
- **gamma 机制冲突未裁决**（V2-B 不用 gamma）；`gamma_at_gain` 等未上机。
- **EVF / HDMI / 录制未单独验证**；**G2 仅纸面**（D3=A）。
- **无仪器**：全部是固定 WB/曝光的 iPhone JPEG 相对比；单张/档；屏幕有反射；噪声底 ~1–2%（V2-B 的 B/G 噪声更大）；d15 用整屏去滑块。
- **离线 ≠ ISP**：窗口/哈希/数学/自测与真实 ISP 解释分别记录；不要用模型/预览替代机身实测。
- **8-bit 量化**：d12→d13 B/G 回落 0.8%；按 R/G 主轴与采样档判读。
- **研究预发布**：无签名、无 DAT、不是固件；`/usr` ext2 无 journal（EN UXC 会多分配 1 个块）；写事务期间断电/拔线有风险；没有已验证的救砖路径。

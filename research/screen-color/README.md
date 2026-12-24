# A7CR 机内屏幕校色（V3）· 方案与研究

> 研究预发布 · 2026-12-24 · 仅 **Studio 2.11 build pair**
> 配套：[使用与上机说明](../../docs/SCREEN-COLOR.zh-CN.md) · [验证记录](../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md) · [screen_color 包索引](../../screen_color/README.md) · [数据与读表说明](data/README.md)

这份文档讲 **V3 为什么是现在这个样子**：两轴菜单的语义、白点/tint 数学、state 与组合式、几个硬取舍（D1 Matrix2 停用、16 档全 tint、默认 8、4 暖 2 冷、0x7d1 总开关未 build），以及 V2-B → V3 改了什么、一路失败史。实现与上机步骤在[使用说明](../../docs/SCREEN-COLOR.zh-CN.md)，证据与数字在[验证记录](../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md)。

---

## 0. 一页摘要

- **是什么**：A7CR 后屏 LCD（slot 0）的机内实时校色菜单。复用 `设置 > ★可访问性 > 屏幕色彩调节` 的 **色温 (A-B)**（原 Screen Reader Speed，`0x7d2`，7 档）和 **色彩模式 (0-15)**（原 Screen Reader Volume，`0x7d3`，16 档）两行；开关（`0x7d1`）仍恒关（voice lock）。
- **来自哪里**：Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）；A7CR 侧重新定位了 7 个 hook、cave/live_code、state 地址与全部 AP 锚点。
- **怎么生效**：AP helper（appFw 14 窗 / 255 B）+ 2 个 UXC（V3 新文案，变长）→ BB IPC `0x0164`（dev=1，`0xA0|raw` 色温 / `0xB0|raw` 色彩模式）→ CP live 引擎（`0xBC5EA`/`0x4515A8`/`0x4516E2`/`0xAD975A`/`0xAD9808`/`0xAD9E60`/`0xADA6FA` 7 hook + `0xB273E0` 176 B cave + `0xB274E0` 1,044 B live_code）→ state `0x10C800` → gain。
- **V3 映射**：**0 原厂直通**（absolute `{}`）→ 1–7 偏绿 **G+6, G+5, G+4, G+3, G+2, G+1, G+0.5** → **8 固件默认**（`BOOT_DEFAULT`）→ 9–15 偏品 **M+0.5, M+1, M+2, M+3, M+4, M+5, M+6**。`BOOT_PROFILE_RAW=7` 使 state 零 → `color_idx 7` → **display 8 = 固件默认**；`BOOT_TEMP_RAW=4`（标准）。7 档色温不变（4 暖 2 冷，+10 … −5）。
- **为什么**：A7CR 的 Matrix2 在 `through=0` 时整屏洋红（6 候选），永久停用 → 没有 saturation/hue；gamma 路径有静态/实测冲突 → 只走已验的 **gain（`white_point_gains`）**。**全表 matrix=identity、through=1、无 `FLAG_MAT2`、gamma 0。**
- **写什么**：`/cp/cpapp-b.bin` **10 窗 / 1,241 B**（157 diff runs / 792 B）；`/usr` 3 件（appFw 14 窗 255 B + UXC EN 46+872 @158,100 + UXC ZH 46+872 @138,300）。**不写** state 页、NOR、`nflasha1`、`/setting`。
- **真机（2026-12-24）**：CP V3 write → 冷启 → verify **PASS**；AP V3 install → 冷启 → verify **PASS**；**菜单拍照测试按机主指示跳过**（无照片、无量化、无逐档肉眼）；**验收完成**（机主 2026-12-24）；**设备记录时 = V3 candidate、未回滚**。
- **边界**：只有 Studio 2.11；没有 V3 实测颜色数字；0x7d1 仍恒关；EVF/HDMI/录制未单独验证；G2 仅纸面。

---

## 1. 来源与范围

| 项 | 说明 |
|---|---|
| 上游 | Jack（QAQLeonard/a7c2-tools）PR #123，head `3a9b6f9569ddaac17707aec5c056b212c0b30977` |
| 上游设计 | 菜单复用 Screen Reader Speed/Volume 两行；BB IPC `0x0164`；状态→配置→gain/matrix/gamma 的 live 引擎；白点/矩阵/Q8 数学；`A7_FIXED` 部署概念（A7C2 侧） |
| A7CR 重定位 | CP：5→7 个 hook、cave/`live_code`、state `0x10C800`、vtable/寄存器地址（硬件寄存器地址族与 A7C2 相同）；AP：notify 尾、helper、3 个 clamp + voice gate、UXC 标签组、BK4 键 |
| 生效面 | 后屏 LCD（slot 0）；不改 EVF 目标；无签名、无 DAT、不是固件升级 |
| **不声称** | 不声称 V3 菜单测量通过（拍照测试已跳过）；不声称已修 Matrix2 根因；不声称 gamma 已生效；不声称 EVF/HDMI/录制；不声称有 G2 恢复路径 |

菜单 4 行：`屏幕色彩调节` 开关（`0x7d1`，恒关）、`色温 (A-B)`（`0x7d2`，7 档）、`色彩模式 (0-15)`（`0x7d3`，16 档）、`长按切换`（`0x7d4`，无关）。两行被重用的 attribute 与 option 数来自 Sony 原菜单表；`0x7d2` 的 7 个 option row 是 A7CR appFw 里固定的（`0x59d94ec + i*0xb8`），所以我们**不能**凭空加第 8 个 Speed 档。

---

## 2. 两轴、state 与组合

### 2.1 菜单 → raw → display

| 菜单行 | 底层键 | raw 范围 | 映射 |
|---|---|---|---|
| 色温 (A-B) | `0x7d2` / BK4 `0x02cf0476` | 0..6 | `temp_idx = raw`；`temp_ab = (4 − raw) × 2.5`；默认 raw 4 = 标准 |
| 色彩模式 (0-15) | `0x7d3` / BK4 `0x02cf0477` | 0..15 | **`display = 15 − raw`**；默认 raw 7 → display 8 = 固件默认（V3） |

- 默认 `BOOT_TEMP_RAW = 4`（标准）、`BOOT_PROFILE_RAW = 7`（**V3 未改**：V2-B 也是 7 → display 8；语义由「原厂直通」换成「固件默认」）。
- 菜单显示的数字就是 **display**。`0x7d3` 的 raw 与 display 反序；CP 机器码 `ldrb [state+6]; and #0xf; eor #7; muls #28`（= raw ^ 15 = 15 − raw）选表。
- V3 的 display 0 = **absolute `{}`**（原厂直通，不套 boot 预设）；display 8 = **`BOOT_DEFAULT`**（固件默认，套 boot 预设）。本候选 boot = neutral → **d0 与 d8 数值相同**（都 128/128/128、gamma 0）。

### 2.2 state：64 B @ `0x10C800`（file `0x4800`）

| 偏移 | 字段 | 编码 | state 零（开机默认） |
|---:|---|---|---|
| +5 | `temp_idx` | `temp_idx ^ 4`（0..6） | 4 → 标准（temp_ab 0） |
| +6 | `color_idx` | `color_idx ^ 7`（0..15） | 7 → display `15 − 7` = **8** → **固件默认** |
| +7 | `dirty` | 0 clean / 1 pending / 2 repeated | 0 |
| 其它 | 保留 | 0 | — |

- **零 state = 默认 display 8**：`decode_live_state(0)` → temp 4 / color_idx 7 / display 8 / **Firmware Default / 固件默认**；本候选 boot 为 neutral → 默认观感 = 原厂 stock 中性。
- `encode_live_state(4,7,0) == bytes(64)`；候选文件里 state 页仍是 64×0（`state_file_zero: true`），运行期由 CP 启动清零 + AP stored 值决定。
- AP→CP 的 `0x0164`（`dev=1`）：`value` 高 4 位 tag — `0xA0|raw` = 色温（写 state+5），`0xB0|raw` = 色彩模式（写 state+6）。比较旧值→不同才 `dirty=1`；LCD active 时 request=1；tick tail 重发；dirty 清掉后才 apply。
- **stored setting 残留**：AP helper 冷启后把 stored 的 `0x7d3` 值（tag `0xB_`）发给 CP → 只有 stored=8 才是 display 8。V2-B 菜单测试最后停在 display 15（raw 0）；装 V3 AP 后 AP helper 重发 stored → V3 解释为 **display 15 = 偏品 M+6**（预期、不是故障）。进菜单先把 `色彩模式` 设 **8（固件默认）**、`色温` 设 **标准**。**本次 V3 未做菜单拍照测试**，没有 stored 值复位的记录。
- 为什么 state 在 `0x10C800`：round2 把状态从原 `.data` 搬到一块 **AP=1 RW** 的页（MMU 重放：`0x10C800` AP=1 RW-XN），文件页 `0x4800..0x4840` 必须 stock-zero；G3 探针真机已验证该页运行期可写（写 1 → 读回 1 → 青屏；V2-B 时期证据，V3 未重测）。

### 2.3 profile = 28 B，组合式

| 字节 | 类型 | 内容 |
|---:|---|---|
| 0..2 | u8×3 | `rgb_gain_q7`：**R, G, B**（128=1.0；32..240） |
| 3 | u8 | live flags：`0xB0` magic ｜`0x01` MAT2_THROUGH ｜`0x04` gamma_en ｜`0x08` gain_en → `0xB1` 中性 / `0xB5` gamma / `0xB9` gain |
| 4..9 | i16×3 LE | `gamma_poly_q10` = (c0,c1,c2)；V3 全表 `0,0,0` |
| 10..27 | u16×9 LE | `matrix2_q8`；V3 恒为 identity |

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

→ **`active.gain = round_clamp(profile.gain × temp.q7 / 128)`；`active.poly/flags/matrix = profile`。** 两轴：色温 = 全局白点乘性倍率；色彩模式 = 该档配置（V3 全是 tint）。要「只调 tint」→ 色温 = 标准 (0)。7×16 = 112 格全表见 [v3-grid-7x16.json](data/v3-grid-7x16.json)（V3 无格触 32/240 clamp；gain 范围 97..128）。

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

- **tint_gm**：G–M 轴（`duv = −0.002·tint_gm`）；**+ = 品红 M（压 G）**，**− = 绿 G（压 R/B）**。每 1 个 `tint_gm` = 0.002 Duv；V3 绿侧每档 1（0.5 只在最弱档 d7），品侧每档 1（0.5 只在 d9）。
- **temp_ab**：A–B 轴（沿日光轨迹）；**正 = 暖（mired↑、CCT↓）**，负 = 冷。`temp_ab` 单位（1 个 `temp_ab` = 5 mired）与菜单档（1 raw 档 = 2.5 temp_ab = **12.5 mired**）不同，别混。
- **max 归一**：最强通道保 1.0（不靠推高某通道加暖，保高光 headroom），其余压下去 → 「减光型」白点；暖时 R=128、G↓、B↓↓；冷时 B=128、R↓、G↓。
- **`^(1/(2.6·tone))`**：gain 乘在 gamma 编码后的码值上（Gamma49 之前），线性光比换算成码值增益才开这个根；`PANEL_GAMMA=2.6` 是上游假设、非 A7CR 实测（只影响 Duv→码值增益的幅度换算）。
- `tone = tone_exponent(boot['gamma_poly_q10'])`；neutral boot poly=0 → **tone=1**。V3 的 boot 是 neutral，所以没有耦合。

### 3.2 轴表（neutral boot）

**色温 7 档**（`TEMP_STEPS`；raw 0..6；每档 2.5 `temp_ab` = 12.5 mired；V3 未改）：

| raw | 标签 | temp_ab | mired | CCT 标称 | gain (R,G,B) | R/G | B/G |
|---:|---|---:|---:|---:|---|---:|---:|
| 0 | 暖 +4 (A4) | +10.0 | 203.75 | 4908 K | 128, 118, 104 | 1.0847 | 0.8814 |
| 1 | 暖 +3 (A3) | +7.5 | 191.25 | 5229 K | 128, 121, 110 | 1.0579 | 0.9091 |
| 2 | 暖 +2 (A2) | +5.0 | 178.75 | 5594 K | 128, 123, 116 | 1.0407 | 0.9431 |
| 3 | 暖 +1 (A1) | +2.5 | 166.25 | 6015 K | 128, 126, 122 | 1.0159 | 0.9683 |
| **4** | **标准 (0)** | **0.0** | 153.75 | 6504 K | **128, 128, 128** | 1.0000 | 1.0000 |
| 5 | 冷 −1 (B1) | −2.5 | 141.25 | 7080 K | 122, 124, 128 | 0.9839 | 1.0323 |
| 6 | 冷 −2 (B2) | −5.0 | 128.75 | 7767 K | 116, 121, 128 | 0.9587 | 1.0579 |

**V3 tint 阶梯**（`display` = 菜单数字；neutral boot；`tint_gm` 负 = 偏绿、正 = 偏品）：

| display | 中文 / EN | cfg | Duv = −0.002·tint | gain (R,G,B) | R/G | B/G | Y ×d8 |
|---:|---|---|---:|---|---:|---:|---:|
| **0** | **原厂直通 / Stock Neutral** | absolute `{}` | 0 | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+6 | `tint_gm −6.0` | +0.0120 | 117,128,119 | 0.9141 | 0.9297 | 0.9767 |
| 2 | 偏绿 G+5 | `tint_gm −5.0` | +0.0100 | 119,128,120 | 0.9297 | 0.9375 | 0.9805 |
| 3 | 偏绿 G+4 | `tint_gm −4.0` | +0.0080 | 121,128,122 | 0.9453 | 0.9531 | 0.9850 |
| 4 | 偏绿 G+3 | `tint_gm −3.0` | +0.0060 | 123,128,123 | 0.9609 | 0.9609 | 0.9889 |
| 5 | 偏绿 G+2 | `tint_gm −2.0` | +0.0040 | 124,128,125 | 0.9688 | 0.9766 | 0.9917 |
| 6 | 偏绿 G+1 | `tint_gm −1.0` | +0.0020 | 126,128,126 | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 | `tint_gm −0.5` | +0.0010 | 127,128,127 | 0.9922 | 0.9922 | 0.9978 |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | 0 | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 | `tint_gm +0.5` | −0.0010 | 128,127,128 | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 | `tint_gm +1.0` | −0.0020 | 128,126,128 | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+2 | `tint_gm +2.0` | −0.0040 | 128,124,128 | 1.0323 | 1.0323 | 0.9777 |
| 12 | 偏品 M+3 | `tint_gm +3.0` | −0.0060 | 128,123,127 | 1.0407 | 1.0325 | 0.9715 |
| 13 | 偏品 M+4 | `tint_gm +4.0` | −0.0080 | 128,121,127 | 1.0579 | 1.0496 | 0.9603 |
| 14 | 偏品 M+5 | `tint_gm +5.0` | −0.0100 | 128,119,127 | 1.0756 | 1.0672 | 0.9491 |
| 15 | 偏品 M+6 | `tint_gm +6.0` | −0.0120 | 128,118,127 | 1.0847 | 1.0763 | 0.9436 |

（完整 16 档与 112 格见 [data/v3-table.json](data/v3-table.json) / [data/v3-grid-7x16.json](data/v3-grid-7x16.json)。）

### 3.3 相对档：`_preset_with(boot, cfg)`

V3 的 16 档里，0 与 8 是绝对/默认行，其余 14 档是**相对档**：在 boot 预设上叠加。

| cfg 键 | 作用 | 算法 |
|---|---|---|
| `tint_gm` | G–M 轴 | `white_point_gains(0, tint_gm, tone)` → 逐通道乘 boot gains → `scale = max(boot)/max(moved)`（最强通道维持 boot 最大）→ clamp；**只动 gain，gamma poly 保持 boot 原值** |

- `absolute: True` → `normalize(cfg)` 从零算（V3 的 d0：`{}` → 128/128/128、gamma 0）；`BOOT_DEFAULT` → 直接用 boot cfg（V3 的 d8）；其余 → `_preset_with(boot, cfg)`（V3 的 1–7、9–15）。
- 本构建 boot 是 **neutral**（`DEFAULT_CONFIG = {'in_camera_menu': True}` → gain 128/128/128、poly 0、identity），所以相对档就表现为「纯 tint」，d0 == d8。**若改 boot，相对档会叠在 boot 上，d8 跟随 boot、d0 仍 neutral**；本方案没有改 boot。
- V3 **没有 gamma/contrast/gain 行**：`contrast` / `gamma_ratio` 是引擎保留能力（round5 之前用过），V3 不参与；全表 gamma poly = 0。

### 3.4 tone 曲线（记录；V3 恒 0）

`v' = v + v·t·(c0 + c1·t + c2·t²)`，`t = 1024 − v`，Q10/ARM 定点；对 Gamma49 的 3×49 = 147 个 halfword 逐点变换，同一条曲线作用于 R、G、B（只改亮度、不改色度比）。这条路径在 G4-redo 有实测/静态冲突（见 §5）；V3 全表 `gamma_poly_q10 = 0`、无 `gamma_en`，所以不依赖它。

### 3.5 V3 的量化与单调性

- V3 的 16 行在 neutral boot 下**两两不同**（仅 d0 与 d8 因语义/默认 boot 相同而数值相同）；`tint_gm` 是严格阶梯，量化后 R/G 与 B/G 也**完全单调**：
  `d1 0.9141 < d4 0.9609 < d7 0.9922 < d8 1.0000 < d9 1.0079 < d12 1.0407 < d15 1.0847`（B/G 同向，0.9297 → 1.0763 等；见 §3.2 表）。
- 幅度约为 V2-B 的 **1.8×**（V2-B 最端 d1 R/G 0.953、d15 1.049；V3 d1 0.914、d15 1.085）→ 两端应可辨；仍建议照片量化，不能只凭肉眼或亮度 Y。
- 全 336 行（3 boot × 7 temp × 16 profile）gain ∈ [32,240]（无 clamp）；`tint_gm ±6` 在 `WB_LIMIT=10` 内。

---

## 4. 为什么是这样：决策与取舍

### 4.1 gain 序 = (R, G, B) — round4 真机钉死

- 早期按上游 A7C2 的 `(B,G,R)` 命名写 A7CR，Stage1 demo 屏幕「变紫」→ round4 用两个 gain-only 单通道探针定位：`probe_r0`（cfg0=64）→ 屏幕**青**（R 被压 ⇒ cfg0=R）；`probe_r1`（cfg1=64）→ **品红**（G 被压 ⇒ cfg1=G）。
- ⇒ A7CR 的 gain 三元组是 **(R,G,B)**；修序 demo = `[127,128,119]`（B 降 7% → 暖）真机固定 WB 三张验证：B/G 降 ~5.7%、亮度 +3–5%、rollback 回 stock。
- V3 的 tint 阶梯同样按 (R,G,B)：`tint_gm<0`（绿）压 R/B；`tint_gm>0`（品）压 G。V3 的 B/G、R/G 预测即按 (R,G,B) 算。

### 4.2 D1：Matrix2 永久停用

- `sat_only`（saturation=+2，只装 MAT2，flags 0xA2）→ 整屏洋红（背景 (227,36,236)）；`m2_identity_lsb`（identity 矩阵）→ 仍洋红；`m2_through_only`（不覆盖系数，只把 through 清 0）→ 仍洋红；`m2_explicit_zero_offset` 也洋红。
- ⇒ **六候选证明：触发因素是 `through=0` 路径本身**，与系数、offset 无关（through=1 的 gain-only 探针正常）。根因（何时/为何 through=0 会走另一套未初始化/别的数据）未查明。
- 决策 **D1=A**：**永久停用 Matrix2**，不再追根因，不提供 saturation/hue；所有档 `matrix=identity`、`through=1`、无 `FLAG_MAT2`；静态引擎 round5 起强制停用（`mat2_en=False`，saturation/hue/非恒等 matrix → `ValueError`）。
- 结果：16 档只能由 gain/gamma 组成。V3 全用 gain，gamma 0。

### 4.3 7 档色温为什么 4 暖 2 冷

- 色温行借 Sony **Screen Reader → Speed** 的 `0x7d2`，它在 A7CR 菜单表里是 **7 个 option row（raw 0..6）**，出厂默认 **raw=4**。
- 「未改设置 = 标准 = 原厂中性」是不变式：`BOOT_TEMP_RAW=4`、`state[+5]=raw^4`、零 state → 4、`steps[4].temp_ab=0`。于是 raw 0..3 = 4 个暖档、raw 5..6 = 2 个冷档 → **4 暖 2 冷**（范围 +10 / −5）。V3 未改。
- 每档步长是对称的 ±2.5 `temp_ab`（12.5 mired）；**不对称的只是档位数**。要 3 暖 3 冷，必须把「标准」从 raw 4 挪走（破 boot 不变式 + 改 BK4 默认 + UXC 重标）→ 不做。
- tint 轴对称：V3 绿侧 G+6..G+0.5（±6 到 ±0.5）、品侧 M+0.5..M+6。

### 4.4 V2-B → V3 的取舍（2026-12-24）

**V3 = 机主 2026-12-24 给的新 16 档映射**，是 V2-B 的升级替代；**V2-B 已废**（历史见 §5；旧 sha 仅 `hashes.json → superseded_history`）。

| 项 | V2-B（已被取代，历史） | **V3（本次）** |
|---|---|---|
| 0 档语义 | 固件预设 `BOOT_DEFAULT` | **原厂直通 `{}` absolute** |
| 8 档语义 | 原厂直通 `{}` | **固件默认 `BOOT_DEFAULT`** |
| 1–7 | 偏绿 G+3.5 → G+0.5 | **偏绿 G+6 → G+0.5**（`tint_gm` −6.0…−0.5） |
| 9–15 | 偏品 M+0.5 → M+3.5 | **偏品 M+0.5 → M+6**（`tint_gm` +0.5…+6.0） |
| 默认 display（state=0） | 8 | **8（`BOOT_PROFILE_RAW=7` 未改）** |
| cfg 完全相同的行 | — | d6、d7、d9、d10（4 行）；其余 12 行 cfg 变 |
| cpapp 字节差 | — | **16 B / 15 段**（全在 16 档 lookup 表 d1–d5、d11–d15；机器码/cave/hook/state 0 差） |
| UXC | — | 2 条文案变（`0x02008790` 新映射；`0x02008778` 模式 0 为原厂直通）；其余 21 条同；EN/ZH 均 +872 B |
| 幅度 | d1 R/G 0.953、d15 1.049 | **d1 0.914、d15 1.085**（约 1.8×） |

- 为什么这么改：机主指定「0 原厂直通、8 固件默认、两端更大」（与 V2-B 的 0/8 语义互换、幅度约 1.8×），让两端更可辨；默认仍 8 以保持「未改设置 = 默认 = 中性」的不变式。
- **V3 vs V2-B 的 16 B 是 cpapp 之间的差；V3 vs stock 仍是 157 runs / 792 B**（10 窗 / 1241 B），与 V2-B 的 diff 几何相同。两套 diff 不要混。
- 旧 V2-B 的 16 档表/UXC/driver/out **全部作废**；`round7/v2b` 只读历史。

### 4.5 0x7d1「总开关」：分析完成、**未 build**

- 现状：`0x7d1` 被 voice lock 钉死 Off。机制 = 1 个 speech gate（`0x17b07cc` `mov w0,#0; ret`，10 个语音入口检查）+ 3 个 setter clamp（`0x1c11f00` / `0x2578868` / `0x2b2c5f0`）；AP helper 224 B 占着 cave（`0x17b07fc` 起）——gate 一旦放行，语音入口会执行 helper 字节 → 崩。helper 必须保持 224 B、gate 必须保持 OFF。
- 设计 **S-A**（推荐，AP-only，CP 不改）：把 3 个 clamp 改回 stock（0x7d1 恢复 0/1 值域与持久化，菜单能显示开/关），**保留 speech gate**；hook `0x7d1` notify 尾；Entry 2 读 `0x7d1` getter `0x27795ac`：开 → 发当前 temp/profile；关 → 发 boot 值 → CP state 全零 → 中性。
- 交叉验证：`71/71` 复算 + `13/13` Unicorn；结论 `CONDITIONAL_GO`，有 8 条必改。**机主指示暂不 build**。本发布 0x7d1 仍恒关。
- 所以：**不要期待菜单里打开开关有效**；开关显示「关」是设计，不是失败。S-A 的未证风险 = 「0x7d1=On 时 Sony 读屏非语音副作用」（R1）。

### 4.6 display 0 / 8 的语义

- **0 = 原厂直通（absolute `{}`）**：不套 boot 预设 → 永远 neutral（128/128/128、gamma 0）。
- **8 = 固件默认（`BOOT_DEFAULT`）**：套当前安装的 boot 预设；本候选 boot = neutral → **与 d0 数值相同**。
- 所以 V3 的 d0 与 d8「看起来一样」**不是 bug**；要区分只能改 boot 预设后重算（`EXPECTED-TABLE.md` §6 有 demo/verified 示例）。若期望 0 永远原厂、8 跟随 boot，这就是设计。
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
| 7 | 诊断 | photo-analysis 说 gamma 生效；gamma-audit 说 dispatch 未调用 | 未裁决；V2-A 依赖 gamma → 未上机；机主改选全 gain 的 V2-B |
| 8 | V2-B（已废） | 16 档全 tint（0 固件预设 / 8 原厂直通 / G+3.5..M+3.5）；2026-12-23 真机 write/verify + 滑块页 7 档照片量化 PASS；2026-12-24 09:35–09:41 回滚 stock | **已被 V3 取代**；V2-B 的实测只属于 V2-B 表，不是 V3 证据（`data/v3-prediction-table.json` 无实测行） |
| 9 | V2-B 独立验收 | PASS_WITH_REQUIRED_FIXES / 4 项文档级必改；lead 处置后重建 SHA | 全是文档/清单层；历史 |
| 10 | V3 构建（2026-12-24） | 16 档新映射 → 新 cpapp `7e6b3763…`（golden `d5c6cd49…`）、UXC `fdee59ba…` / `39b84476…`；vs stock 792 B/157 runs；vs V2-B 16 B/15 runs | 全离线：live 65/65、verify_candidate 47×2×2、manifest 30/30、cp driver 113/113 + 42/42 + 41/41、stage2 96/96 + 48/48 + 10/10 步 + roundtrip 70/70 |
| 11 | V3 独立验收 | 206 checks：先 205/206（唯一 FAIL = D-15 文档同步）→ F01–F04 处理后 **206/206** | `v3/verify/VERIFY-REPORT.md` + `RESOLUTION.md`；无代码/字节/pin/测试缺陷 |
| 12 | V3 真机（2026-12-24） | 起点 AP+CP stock；CP write→冷启→verify PASS（10:33–10:36 CST）；AP install→冷启→verify PASS（10:38–10:49）；**菜单拍照测试按机主指示跳过**；**验收完成** | 设备 = V3 candidate、未回滚（回滚由机主执行）；**不得写菜单测试 PASS** |

**已排除 / 不要复活**：BGR gain 序（round4 已否）；Matrix2 saturation/hue（through=0 洋红，D1 永久停用）；「整屏亮度漂移 = 曝光漂移」（是填充格数量）；「整屏均值判 gamma」（被白字/填充格污染）；「V2-A 已上机」（没有）；「V2-B 仍然现役」（V3 已取代）；「V3 菜单测试 PASS」（没有：已跳过）；「0x7d1 可开」（未 build，恒关）。

---

## 6. 复现与文件

- **关键 sha**：V3 studio cpapp `7e6b3763…e9e7`（golden `d5c6cd49…1a5a`）· UXC `fdee59ba…626d` / `39b84476…429f` · CP driver `5bcaff10…` · stage2 driver `3251ede3…` · stage2 manifest `974ffdd1…` · stage2 abi `a85acee3…` · appFw 候选 `262977cd…` · stock `7ae3e710…` / `10eee311…` / `9609ba79…` / `35f7f7ed…`（全文见 [hashes.json](data/hashes.json)）。
- **数据**：[v3-table.json](data/v3-table.json)（16 档 + 7 色温）、[v3-grid-7x16.json](data/v3-grid-7x16.json)（112 格）、[v3-prediction-table.json](data/v3-prediction-table.json)（预测判读 + 采样计划；**无实测**）、[hashes.json](data/hashes.json)、[validation-summary.json](data/validation-summary.json)；读表注意见 [data/README.md](data/README.md)。
- **原件**：`screen_color/verify/{VERIFY-REPORT.md,verdict.json,RESOLUTION.md}`；`screen_color/live/evidence/`、`cp-driver/evidence/`、`stage2/evidence/` 的测试输出；真机 run JSON 在 `screen_color/cp-driver/out/v3-cponly-run1/`、`screen_color/stage2/out/v3-ap-install-1/`；`screen_color/out/v3-menu-test-1/README.md`（菜单测试跳过）；`screen_color/ACCEPTANCE.md`。
- **重建（完整工作树）**：

```bash
cd "<工作树根>/work/screencolor-port/round7/v3/live"
python3 build_candidate.py --variant both
python3 run_tests.py
python3 verify_candidate.py --dir out/studio211 --rebuild
python3 verify_candidate.py --dir out/golden201 --rebuild
```

`build_candidate.py` 会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，读 stock `work/screencolor-port/cp/cpapp-b.bin`、`work/live/out/parts/nflasha15.bin`；**clone 出来的 `screen_color/` 不能重建**（只能 `shasum -a 256 -c SHA256SUMS`）。重建会重写 `out/`、manifest、windows 与 evidence——**要成套重跑并重建 `SHA256SUMS`，不要只改一半**。

---

## 7. 边界与未决

- **只适用 Studio 2.11 build pair**（stock cpapp `7ae3e710…` / appFw `10eee311…` / UXC `9609ba79…` `35f7f7ed…`）；不要用于 2.70 或其他版本。
- **V3 菜单拍照测试按机主指示跳过**：没有 V3 照片、没有 `measure_plate` 量化、没有逐档肉眼结论；**不得写「菜单测试 PASS」或声称 V3 实测幅度**。V3 tint 幅度只有离线预测（d1 0.914 … d15 1.085）。
- **设备记录时 = V3 candidate、未回滚**（`rollback=null`、`final_state=candidate`）；回滚由机主随后按使用说明执行。**不要写已回滚**。
- **V3 独立验收是离线**（10:16–10:21 CST，早于 10:33–10:49 的真机 run）：它覆盖表/候选/UXC/pins/文档/测试，不覆盖真机读回；真机 PASS 来自 driver 自己的 readback JSON。
- **0x7d1 仍恒关**；总开关 S-A **未 build、未上机**。
- **d0 与 d8 在 neutral boot 下数值相同**（0 原厂直通 / 8 固件默认）；不能拿「0 与 8 一样」判「没生效」。
- **stored setting 残留**：V2-B 菜单测试最后停在 display 15（raw 0）→ 装 V3 AP 后 AP helper 重发 stored → V3 下是 display 15 = M+6（预期，不是故障）。本轮没有做 stored 值复位的记录（菜单测试跳过）。
- **EVF / HDMI / 录制未单独验证**；**G2 仅纸面**（D3=A）；G3/G4 路径证据来自 V2-B 时期，V3 未重测。
- **无仪器**：V3 没有实测颜色数字；V2-B 时期的照片相对比是历史，不是 V3 证据。
- **离线 ≠ ISP**：窗口/哈希/数学/自测与真实 ISP 解释分别记录；不要用模型/预览替代机身实测。
- **研究预发布**：无签名、无 DAT、不是固件；`/usr` ext2 无 journal（EN UXC 多分配 1 个块，i_blocks 314）；写事务期间断电/拔线有风险；没有已验证的救砖路径。

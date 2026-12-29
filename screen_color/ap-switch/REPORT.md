# V4-A — S-A 真开关 AP helper（在 R′ 上恢复 0x7d1 开关并实现 Off=原厂直通）

> task-108 (V4-A) · lead 接续（原代理因 ACCOUNT_QUOTA 中断；沿用其已落盘的 `ap_switch.py` / 测试 / build 脚本）· 2026-12-29 · **纯离线，未碰相机**

## 结果

| 项 | 值 |
|---|---|
| 输入 | R′ 候选 `f7a1f651…`（V3 helper + R′ 菜单搬家）；stock `10eee311…`；V3 `262977cd…`；V3 CP `7e6b3763…`（不动） |
| S-A 中间态 sha256 / 大小 | **`e330ec146631a6743459268251740c6c9c5d7c73f1b6366711ab03f61f3d040f`** / 99,960,744 B |
| helper | **272 B** @ `0x17b07fc`；sha256 `7908a56f47dec318b674c045a03a693fdbd7f7614d8f7a0adeb98d17360a52ee`；Entry1 72 B，**Entry2 VA `0x17b0844`**，send `0x17b08a8`；cave 尾 `0x17b090c`（368 B cave 余 96 B） |
| 相对 R′ | **23 runs / 258 B** |
| 相对 stock | **34 runs / 334 B** |
| 相对 V3 | 40 runs / 296 B |
| 校验 | `verify_switch` **35/35**；`test_ap_switch_logic.py` **26 tests OK**；`test_ap_switch_unicorn.py` **19 tests OK** |

## 改了什么（相对 R′，7 个编辑）

1. **恢复 3 个 0x7d1 setter clamp 为 stock**（`0x1c11f00`=`f303002a`、`0x2578868`=`f303012a`、`0x2b2c5f0`=`610240b9`）→ 0x7d1 值域恢复为原厂 0=开 / 1=关，菜单可写、BK4 可持久化。
2. **保留 speech gate**：`0x17b07cc` 仍为 `mov w0,#0; ret`（读屏语音块 10 个入口短路，不会朗读）。
3. **新 hook `0x1c11ee0`**（0x7d1 notify 尾）→ `b 0x17b07fc; nop`；0x7d2/0x7d3 notify hooks 与 R′ 相同。
4. **新 S-A helper**（替换 224 B V3 helper）：
   - Entry1：attr **0x7d1 / 0x7d2 / 0x7d3** → queue Sony EVF sequence（`0x24d3208`）→ tail-call 原 notify（`0x25071b4`）；其它 attr 不 queue。
   - Entry2（`0x17b0844`，由 `0x34c6628` 的 `bl` 进入）：先调原 `AP_EVF_TEMP_SEND_FN`（`0x34e9068`）；读 onoff getter `0x27795ac`（**0=开 / 1=关**）。
     - **开**：发 temp getter `0x2779600`（tag `0xA0|temp`）与 profile getter `0x277963c`（tag `0xB0|profile`）当前值。
     - **关**：发 **temp=4、profile raw=15**（tag `0xA0|4`=`0xA4`、`0xB0|15`=`0xBF`）。
     - 仍为两条 10 B `0x0164` dev=1 帧；保留 EVF 原调用；callee-saved/SP 保持（Unicorn 验证）。
5. sequence site `0x34c6628` 的 `bl` 重定向到新 Entry2 `0x17b0844`。

## 为什么 Off = (temp 4, profile raw 15)（V3 适配）

V3 CP `BOOT_TEMP_RAW=4`、`BOOT_PROFILE_RAW=7`；CP handler：`state[5]=raw_temp^4`、`state[6]=raw_profile^7`；解码 `display = 15 - color_idx`。
- **Off**：`(4,15)` → `state[5]=0`、`state[6]=8` → `temp_idx=4, color_idx=15, display=0` → `COLOR_PROFILES[0]={}` absolute、`compute_active_config` = 中性（原厂直通）；`temp=4` 为标准 128/128/128。
- **On 默认**：`(4,7)` → display 8 = 固件默认（neutral boot 下即中性）。
- 旧 S-A 设计里的 `profile=8` 是 V2-A 语义；在 V3 会解成 display 7（G+0.5），**不是中性** —— 已改为 15 并在 `evidence/cp_neutral_proof.json` 给出 CP 反汇编/纯计算证明。

## 语义 / 风险

- **真开关**：菜单 屏幕校色 关（默认，stored=1）→ 屏保持中性/原厂直通；开（stored=0）→ 应用当前色温/色调；关→立即回中性。开关/色温/色调均走原厂 BK4 持久化（0x02CF0475/0476/0477）。
- **非语音读屏副作用**（S-A 设计 R1）：0x7d1=0 后除语音 gate 外的读屏相关 UI/焦点路径未证；真机若菜单导航/音频异常 → 立即停手回滚（RUNBOOK 停手条件）。
- **旧 stored raw 15**：若 0x7d3 之前存过 15（V3 原厂直通），新 15 档菜单无匹配项；helper On 会发 15 → display 0（中性）。RUNBOOK 要求首次进菜单先设 标准（raw 7）。
- **未上机**：Unicorn/纯逻辑通过 ≠ 真机；须按 V4 RUNBOOK 验证。

## 复算

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/ap-switch"
/usr/local/bin/python3 build_switch.py              # helper.json / patches.json / edits.json / evidence/*
/usr/local/bin/python3 test_ap_switch_logic.py
/usr/local/bin/python3 test_ap_switch_unicorn.py
```

文件：`ap_switch.py`（`apply_switch(ap_rprime)` / `verify_switch` / `active` / `classify_state`）、`build_switch.py`、`_helpers.py`、`test_ap_switch_{logic,unicorn}.py`、`helper.json`、`patches.json`、`edits.json`、`evidence/`。

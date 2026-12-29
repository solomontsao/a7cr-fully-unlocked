# V4-D — V4 appFw 完整候选（R′ + S-A 真开关 + 合体版 `_f` 标签/15 档选项）

> task-111 (V4-D) · lead 接续（原代理因 ACCOUNT_QUOTA 未完成；本目录由 lead 集成并独立验证）· 2026-12-29 · **纯离线，未碰相机**

## 结果

| 项 | 值 |
|---|---|
| V4 候选 | `candidates/studio211/appFw-menu.so` sha256 **`26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2`** / 99,960,744 B（大小不变） |
| 构成 | R′ (`f7a1f651…`) + S-A 真开关（中间态 `e330ec14…`，+23 runs/258 B）+ 菜单 `_f` 标签/值（+71 runs/193 B） |
| 相对 R′ | **94 runs / 451 B** |
| 相对 stock（原始 diff） | **105 runs / 527 B** |
| 安装窗口（stage2，合并后） | **64 windows / 697 B**（before=697 / changed=697 / flags=0；request **2546 B**） |
| 回滚窗口 | 64 窗 / 697 B（before=v4 / after=stock；request 2546 B） |
| zero-change | 64 窗 / 697 B identity（flags=1；changed 0；request 2546 B） |
| 校验 | `verify_v4.py` **158/158 PASS**；S-A 逻辑 26/26 + Unicorn 19/19；menu-edits 503/503；`SHA256SUMS` 全 OK |

窗口合并：V4 对 stock 是 105 个连续 diff run；stage2 上限 64 窗，故按「反复合并最小 gap（并列取低 index）」确定性合并到 **64 窗**（总 before/after 697 B；最大单窗 272 B）。install/rollback/zero-change 使用同一组偏移。

## 语义（预期，待真机）

- 第 1 行 **屏幕校色**（`_f` 2A/2B）：选项 关(value 1，默认)/开(value 0)；`_f` 0E/0F。**关** → AP helper 覆盖发 `0xA0|4` + `0xB0|15` → CP `color_idx=15 → display 0 = absolute {}` 原厂直通 + temp 标准 = 中性。**开** → 发当前 temp/profile getter。
- 第 2 行 **屏幕色温**（2C/2D）：7 档 value 0..6 → 暖 +4 (A4) .. 标准 (0) .. 冷 −2 (B2)；option desc=2D。
- 第 3 行 **屏幕色调**（2E/2F）：count **15**，菜单顺序 偏绿 G+6 (value 14, display 1) → 偏绿 G+0.5 (value 8, display 7) → 标准 (0) (value 7, display 8) → 偏品 M+0.5 (value 6, display 9) → 偏品 M+6 (value 0, display 15)；option desc=2F。第 16 项（key 0xc16）不再被 count 引用。
- 默认 stored：0x7d1=1（关）、0x7d2=4（标准）、0x7d3=7（标准→display 8）。
- UXC：`_f` EN/ZH 由 stage2 安装；`func_j` 保持 stock（不安装）；`_f` 候选见 `v4/uxc/`。

## 关键校验

- ELF：ET_DYN / EM_AARCH64；6 PHDR、27 sections、dynamic 与 R′/stock 一致；大小 99,960,744；`.rela.dyn` 973,540 条逐字节不变；R′ 的 5 条 reloc 目标保留（0x51f3960/78/90、0x5a5a140/150）。
- S-A：gate `0x17b07cc` patched；clamps `0x1c11f00/0x2578868/0x2b2c5f0` = stock；hooks `0x1c11ee0/0x1c11fd4/0x1c120c8` → `b 0x17b07fc`；sequence `0x34c6628` → Entry2 `0x17b0844`；helper 272 B sha `7908a56f…`；`ap_switch.verify_switch` 35/35。
- 菜单：3 行 title/desc/values/labels/count 全部断言；option keys/attr/getter/setter/option list 指针不变；`ui_type` 保持 0x3f4；`_f` 标签出现次数符合预期；page 0x36 count 12/entries、SR count 2/children；所有 V4↔R′ 差异均在允许的 S-A/menu 区域内。
- 窗口：64 窗 install/rollback/zero 结构校验（R′ `stage2_abi.validate_windows_doc`）+ 三段 replay（stock→V4、V4→stock、stock→stock）通过。

## 风险 / 未决（必须真机验证）

1. **菜单呈现**：R′/V4 的 3 行在 Finder/Monitor 是否显示/可点、0x3f4 ui_type 是否被接受 — 未知；若不行，`menu-edits/apply_menu_edits.py --ui-type-b81` 是备选（默认未启用；改 Ui 类型可能要求缺失的 +0x98 回调重定位）。
2. **S-A 非语音读屏副作用**：0x7d1=0（屏幕校色=开）后非语音路径未证；异常即停手回滚。
3. **旧 stored raw 15**：0x7d3 count=15 时旧 raw 15 无匹配项；RUNBOOK 先设标准；16 档备选可用 `_f` 0x46。
4. **loader**：R′ 的 RELACOUNT 前缀逆序（含边界 1→2；严格前缀内 0→1）仍在；未真机验证。
5. **SR stale children[2..4]** 未清零（R′ 遗留）。
6. **CP 仍是 V3**（`7e6b3763…`）；本候选不含 UXC/CP；必须按 V4 RUNBOOK 先装 CP V3、再装 AP V4（appFw + `_f` EN/ZH），否则没有颜色/文案。
7. **未上机**；所有「通过」均为离线测试。

## 复算

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/appfw"
/usr/local/bin/python3 run_tests.py
```

`run_tests.py` 依次跑 build_v4、verify_v4、S-A logic/unicorn、menu-edits verify、SHA256SUMS。

文件：`candidates/studio211/appFw-menu.so`、`windows/studio211-appfw-{install,rollback,zero-change}.json`、`manifest.json`、`build_v4.py`、`verify_v4.py`、`run_tests.py`、`evidence/{build.json,verify.txt,verification.json,replay.json,windows-summary.json}`、`SHA256SUMS`。

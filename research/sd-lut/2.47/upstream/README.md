# A7CR 2.47 — 外置 SD 六槽标签修复版

**BODYDATA.DAT**
- SHA-256：`4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf`
- 大小：1,140,252,120 B
- 版本头：**2.47**
- 机型：`ILCE-7CR`（model `0x20030013`）
- 研究签名有效；容器 CRC 有效；官方 Sony 签名不适用（研究包）

## 本版修了什么

2.46 的菜单图标与简介名称仍继承旧 2.20 的六槽：

| 槽 | 旧显示 | A7CR6 实际滤镜 | 新图标 |
|---:|---|---|---|
| 1 | M9 | Hasselblad X1D II | **X1D** |
| 2 | M240 | Kodak 5207 Standard Pro-S | **5207** |
| 3 | RN | LL Teal | **TEL** |
| 4 | RP | Leica M9 Standard | **M9** |
| 5 | CN | CLASSIC Neg. (GFX100S II) | **NC** |
| 6 | CC | Ricoh Negative | **RN** |

修复内容：

1. `image_00_32_IPSX.uxc`：
   - 18 个菜单图标窗口（普通 / 选中 / 紧凑）全部替换；
   - 9,973,668 → 9,997,516 B（+23,848 B）。
2. 68 个语言 UXC 资源：
   - label ID `0x0200ab2c..ab31` 简介名称更新为上表全称；
   - 其他资源与文本保持不变。
3. `0701_part_image_sum/part_image.sum`：
   - 仅更新 `nflasha15` 校验行。
4. **AP/CP/LUT/设置/备份单元未改**；本版只修标签资源层。

## 为什么保留 A7CR6.BIN

2.46 的 A7CRIC 运行时只覆盖：

- A7IC 12 条图标：普通 `0x6c5+i` + 选中 `0x8ef+13i`；
- 68 个资源的长名/短码；
- CP 色表。

**A7IC 没有紧凑视图 `0x181a+13i`**。如果只靠 A7CR6，紧凑菜单仍会保留 2.46 的旧图（M9/M240/…），造成“图没完全对应名”。

2.47 已在静态 `image_00` 中补齐 **18 个窗口**（普通/选中/紧凑）。因此：

- 保留 A7CR6 运行时：普通/选中来自 A7IC（同为 X1D…RN），紧凑来自 2.47 静态新图；
- 运行时失败或未执行：18 个窗口全部来自 2.47 静态，仍然图名对应。

**不要把 A7CR6.BIN 删除**：它还提供 6×1215 CP 色表；删除会失去外置滤镜色表。

## A7CR6.BIN 技术路径摘要

`A7CR6.BIN` 是 83,802 B 的六槽外置滤镜包：

- `0x0000`：`A7CR6` 头（6 槽、块大小 1215、总大小、CRC32）；
- `0x0040`：6 × 1215 B CP look 色表（3 平面 × 405 系数，5×9×9；FNV-1a-32）；
- `0x1CBA`：`A7NM` 名称块（CRC 在 0x1E42；6 个全称 + 6 个代号：X1D / 5207 / TEL / M9 / NC / RN）；
- `0x1E46`：`A7IC` 图标库（12 条 70×35 图标；普通/选中各 6；无紧凑/竖屏）。

A7CR6 内部是**纯位置映射**，色表/名称/图标三份数组互不校验；本包内部顺序已逐条核对一致。现场“图不对名”优先来自 `image_00`/`string_*` 被旧资源或部分运行时覆盖，而不是 A7CR6 的槽表。

2.46 的 A7CRIC 代码会从 SD 读取 `A7CR6.BIN`、校验头和 CRC、写入临时结果和 CP/标签路径。
**本版没有改 A7CR6.BIN**；它原来的名称/图标数据已与 2.47 的标签资源对齐。

A7CR6 的 `0x40` 六块 1215 B 是 **CP 色表**，不是标签图；`0x1CBA A7NM` 是名称/短码；`0x1E46 A7IC` 是 12 条普通/选中图标。

## 验证（两个独立智能体，均 PASS）

发布包结构验收：[RELEASE-AUDIT.md](<RELEASE-AUDIT.md>) — PASS。
视觉/资源验收：[VISUAL-AUDIT.md](<VISUAL-AUDIT.md>) — PASS。

独立复解包验证结果：

- 容器 CRC：`true`
- 研究签名：`true`
- 版本：`2.47`
- 图标窗口：18 / 18
- 68 个资源名称回读：**0 失败**
- 与 base 2.46 的 tar 差异：仅
  - `0700_part_image/dev/nflasha15`
  - `0701_part_image_sum/part_image.sum`
- AP：hash 不变（`aeb71d5d…`）

详见 `verify.private.json`、`build-report.json`。

## 刷入

1. 备份/确认研究 updater 与 2.46 恢复包。
2. SD 根目录放本目录的 `BODYDATA.DAT`（保留原有 `A7CR6.BIN` 不动）。
3. 用研究/pin updater 刷入，冷启动。
4. 检查菜单六槽图标是否依次为 **X1D / 5207 / TEL / M9 / NC / RN**，简介名称是否为对应全称。

## 重要限制

- 未连接相机、未写 USB/SD；本包是离线构建，需你实机验收。
- 2.46 AP 已把槽→label ID 映射成 `0x0200ab2c+slot`；本版更新 68 资源后，tab/标题**应**随资源更新，但实际 UI 组合仍需实机确认，不把它当作已证事实。
- 2.47 后不能直接回旧版；回退需 `dat4=2.00` + 2.01 恢复包或对应恢复 DAT。
- 如果刷后仍有个别槽不对应，先只读核对 `image_00` 的 18 个窗口、68 个资源名和 `A7CR6.BIN` 的 A7NM/A7IC，不要重复刷写。

## 文件

```text
BODYDATA.DAT
SHA256SUMS.txt
README.md
TECHNICAL-PATH.md
FORMAT.md
RELEASE-AUDIT.md
VISUAL-AUDIT.md
verify.private.json
build-report.json
icons/contact_normal.png
icons/contact_selected.png
icons/contact_compact.png
```

**研究用途；刷机风险自负。**

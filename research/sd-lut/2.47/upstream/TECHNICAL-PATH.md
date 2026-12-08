# A7CR6 / BODYDATA 2.46 外置 SD 滤镜技术路径与 2.47 标签修复

日期：2026-12-08
输入：
- `A7CR6.BIN`：83,802 B，SHA-256 `731a2abb…`
- `BODYDATA.DAT`：2.46，1,140,252,120 B，SHA-256 `e0681357…`

输出：
- `BODYDATA-A7CR-2.47-Labels.DAT`：1,140,252,120 B，SHA-256 `4b529bc6…`

---

## 1. BODYDATA.DAT 容器

- 标准 Sony 4th-gen FDAT 容器：`89 55 46 55…`
- 版本：**2.46**
- model：`0x20030013`
- FDAT 明文：2 个文件系统 + 1 个 firmware tar
- tar 成员：142 个
- 关键成员：
  - `0700_part_image/dev/nflasha15`（ext2，含 `/lib/appFw.so`、`/share/app/*.uxc`）
  - `0700_part_image/dev/nflasha8`（FAT，含 `/cp/cpapp-b.bin`）
  - `0701_part_image_sum/part_image.sum`

2.46 的 AP `appFw.so` SHA-256：`aeb71d5d…`。
AP 中存在独立的 `A7C2H001A7CRIC01` 自定义代码块；它是 A7CR6 外置包的 AP 侧加载/安装器。

---

## 2. A7CR6.BIN 格式

### 2.1 Header

| Offset | 字段 | 值 |
|---:|---|---|
| 0x00 | magic | `A7CR6\0\0` |
| 0x08 | count / version | 6 |
| 0x0C | count | 6 |
| 0x10 | block size | 1215 |
| 0x14 | total size | 83802 |
| 0x18 | CRC32 | `CRC32(0x00..0x17)` = `0x28b3980a` |
| 0x1C..0x3F | zero | 0 |

### 2.2 六槽负载

`0x40` 起为 6 × 1215 B 的 **CP look 色表**（不是图标/标签图片）。
每槽 1215 B = 3 平面 × 405 系数，对应 **5×9×9 网格**；每字节是有符号 7-bit（`0x00..0x3F` / `0xC0..0xFF`），每槽算 FNV-1a-32。
A7CRIC 会校验并把 7,290 B 原样写入 `/cp/cpapp-b.bin@0x8020`，同时把 6×FNV 写 `0x8008`。按 45×27 图片渲染会得到噪声，属于误读。

### 2.3 A7NM 名称块

`0x1CBA`：`A7NM` + u32 2，CRC32 在 `0x1E42`（覆盖 `0x1CBA..0x1E42`）。
随后是 6 个 32 B 全称 + 6 个 32 B 代号：

| 槽 | 全称 | 代号 |
|---:|---|---|
| 1 | Hasselblad X1D II | X1D |
| 2 | Kodak 5207 Standard Pro-S | 5207 |
| 3 | LL Teal | TEL |
| 4 | Leica M9 Standard | M9 |
| 5 | CLASSIC Neg. (GFX100S II) | NC |
| 6 | Ricoh Negative | RN |

### 2.4 A7IC 图标库

`0x1E46`：`A7IC` v2，count=12，目录 12×28 B（`0x1E56`），载荷 12×6308 B（`0x1FA6`），CRC32 在文件最后 4 B（`0x14756`，覆盖 `0x12910` B）。
12 条图标项：6 槽 ×（普通 `0x6c5+i`、选中 `0x8ef+13i`），每条 6308 B，F0/LZ 压缩的 70×35、stride 80、u16 像素；代号顺序 X1D、5207、TEL、M9、NC、RN。
**A7IC 没有紧凑视图（0x181a+13i），也没有 image_01/02/竖屏。** 这正是运行时覆盖后“紧凑仍显示旧图”的结构性缺口。

### 2.5 A7CRIC 加载流程

AP 的 `A7C2H001A7CRIC01` 代码（VA `0x3E90310`）大致执行：

1. 枚举 `X:/A7CR6.BIN`（X=A..Z）；
2. 校验 magic、6/6、1215、总大小、CRC32、头部保留零、6 个块；
3. 写 `/tmp/jiritsu/a7cr.ic.result`、`a7cr.ic-h2.result`、`A7CRIC.LOG`；
4. 将 6×1215 B 负载写入 `/cp/cpapp-b.bin` 的 `0x8020`；
5. 写 `/usr/share/app/.a7cr-ic-name-*` 与 `.a7cr-ic-*` 标签路径；
6. 读取/更新 `image_00_32_IPSX.uxc` 相关标签。

---

## 3. 标签/名称究竟在哪一层

2.46 的 `image_00_32_IPSX.uxc` SHA-256 是：

```text
638c6360f71e38f24da0da65ba051627a2e03b3abc71721b7fe1293e04673163
```

这与旧 **2.20 Icons** 的 `image_00` 完全一致。也就是说：

- 2.46 的 **菜单图标**仍继承 2.20 的旧六槽 M9/M240/RN/RP/CN/CC；
- 68 个 `string_*.uxc` 的 label IDs `0x0200ab2c..ab31` 仍是旧简介名称；
- 2.46 的 A7CR6/A7NM 已经是新六槽 X1D/5207/TEL/M9/NC/RN。

**错位发生在 AP 静态资源层与运行时覆盖层的混层，不在 A7CR6 的 A7NM 顺序，也不在 6×1215 色表。**

A7CR6 包内部采用**纯位置映射**：色表 `0x40+(k-1)*1215`、长名 `0x1CC2+(k-1)*32`、短码 `0x1D82+(k-1)*32`、A7IC 记录 `2(k-1)/2(k-1)+1`；三份数组互不校验。当前 A7CR6 内部顺序已逐条核对一致；现场若图名不符，优先查外部 `image_00`/`string_*` 是否被旧包/部分运行时覆盖。

### 三个不同的视觉层

| 层 | 位置 | 2.46 状态 | 2.47 修复 |
|---|---|---|---|
| 菜单图标 | `image_00_32_IPSX.uxc` 18 窗口 | 旧 M9/M240/RN/RP/CN/CC | X1D/5207/TEL/M9/NC/RN |
| 简介名称 | 68 个 `string_*.uxc`，ID `0x0200ab2c..ab31` | 旧全称 | A7NM 新全称 |
| tab/标题 | AP `0x59896f0` 映射到 68 资源的 label IDs | 旧全称 | 新全称（AP 映射已升序，未改 AP） |

---

## 4. 2.47 修复实现

### 4.1 图标

使用已验证的 A7C2 `menuicons.replace(..., group=0, all_views=True)`：

- 普通：`0x6c5 + slot-1`
- 选中：`0x8ef + 13*(slot-1)`
- 紧凑：`0x181a + 13*(slot-1)`

共 **18 个窗口**，全部写入：

```text
X1D / 5207 / TEL / M9 / NC / RN
```

`image_00`：9,973,668 → 9,997,516 B（+23,848 B）。

**为什么必须补 18 个**：A7CR6 运行时只替换 A7IC 的 12 个普通/选中记录；紧凑 6 个不在 A7IC 覆盖内。2.47 静态层补齐紧凑窗口后：

- 运行时成功：普通/选中来自 A7IC（同为计划 B），紧凑来自 2.47 静态（也是计划 B）；
- 运行时失败/未跑：18 个窗口全部来自 2.47 静态，仍然图名对应。

**因此不要把 A7CR6.BIN 删除**：它还提供 6×1215 CP 色表；删除会失去外置滤镜色表。

### 4.2 简介名称

68 个 `string_*.uxc` 全部通过 `resources.rename(..., LABEL_IDS_ASC)` 更新。

**关键坑**：`resources.rename` 默认 `LABEL_IDS` 顺序是 `ab2d, ab2c, ab2e…`，会交换槽 1/2；必须显式传入 `LABEL_IDS_ASC = 0x0200ab2c..ab31`。2.20 已验证脚本就是这么做的。

### 4.3 版本与签名

- base 2.46 → 2.47；
- 只替换 nflasha15 和 part_image.sum；
- 重算 FDAT header CRC；
- 重新加密、研究 RSA 签名、外层 CRC。

`--bump 2.47` 在该脚本里按十进制解释会变成 2.2F；要得到 2.47 必须传 **2.71**（71=0x47）。

---

## 5. 独立验证结果

- 容器 CRC：PASS
- 研究签名：PASS
- 版本：2.47
- 与 base 差异：仅 `nflasha15` + `part_image.sum`
- AP hash：`aeb71d5d…` 未变
- 68 资源名称回读：0 失败
- 18 图标窗口：18/18
- `image_00` SHA：`aa8a716e…`

---

## 6. 风险

- 未连接相机；需实机冷启动验证。
- 2.46 AP 已把槽→label ID 映射成 `0x0200ab2c+slot`；2.47 更新 68 资源后，tab/标题**应**随资源更新，但实际 UI 组合仍需实机确认。
- 2.47 后不能直接回旧版；准备 2.01/2.46 恢复包。
- A7CR6 运行时仍会写 `.a7cr-ic-*` 与 CP 色表；本版**保留** A7CR6，A7NM/A7IC 与新图标/名称一致；紧凑层由 2.47 静态补齐。
- 若实机仍有个别槽错位，先只读核对 18 窗口/68 资源/A7NM，不要重复刷写。

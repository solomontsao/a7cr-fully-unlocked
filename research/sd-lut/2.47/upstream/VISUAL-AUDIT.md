# A7CR 2.47 标签资源 — 独立视觉/资源验收报告

- 验收任务板：`task-4`（独立视觉验收 2.47 图标/名称）
- 验收对象：`work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT`
- 对照输入：`<SOURCE_SD_PACKAGE>/A7CR6.BIN`（83,802 B）、同目录 2.46 `BODYDATA.DAT`（base）
- 验收时间：2026-12-08；执行者：`visual-audit`（与构建方独立）
- 只读声明：未修改 DAT、A7CR6.BIN、base 输入、`final/`、`build/` 及已有报告；未连接相机；写入仅限本文件与 `acceptance/icons/`。

## 结论：**PASS**

| 验收项 | 结果 |
|---|---|
| 18 个菜单图标窗口（普通/选中/紧凑）解码并逐槽判读 | **18/18 PASS**，依次为 **X1D / 5207 / TEL / M9 / NC / RN**（三种视图均一致） |
| 68 个 UXC 资源 label ID `0x0200ab2c..ab31` 六槽全称 | **68/68 PASS**，顺序为 Hasselblad X1D II / Kodak 5207 Standard Pro-S / LL Teal / Leica M9 Standard / CLASSIC Neg. (GFX100S II) / Ricoh Negative |
| A7CR6.BIN `A7NM`（0x1cba）names/codes 与 `A7IC`（0x1e46）代号顺序 | **一致，无顺序/名称不一致**；两个段内校验和均通过 |
| 非预期改动（幽灵改动） | **无**：nflasha15 内仅 69 个文件变化（18 窗口所在 UXC + 68 个语言资源），tar 层仅 2 个成员变化 |

未发现任何 FAIL 项。以下"异常/注意事项"均为非阻塞性说明（视觉近似口径、范围限制等）。

## 1. 独立复核方法（不采信构建方结论）

1. 用 `sony-a7cr/tools/sdroute` 从 release DAT **重新解容器、验 CRC、解密 FDAT、解 tar、读 ext2**，取得 `/share/app/image_00_32_IPSX.uxc`；同样独立解密 base 2.46 DAT 做对照。未运行 `build/verify_247.py`；构建方的 `verify.log`/`verify.private.json` 仅用于定位与上下文，未作为本验收的判定依据。
2. **自行实现**三套解码器用于主判定：UXC 图像库索引解析、F0 增量编码解码（70×35/stride80→5600 B、58×30/stride64→3840 B）、UXC-v7 字符串资源解析；并把结果与项目库解码器逐字节比对（18 窗口 + 12 个 A7IC 图标全部相等）。
3. **自行解析** A7CR6.BIN 结构（A7NM/A7IC），包括 CRC32 复算、record 字段与 target 索引映射；未使用任何现成 BIN 解析脚本。
4. 视觉判读（图像放大观察）与结构证据（A7NM 代号、A7IC target 索引、资源全称）三方交叉；同时做像素哈希/像素差比对，避免把视觉判读说成 OCR。
5. 变更范围核验：base vs release 的 tar 成员流式哈希、nflasha15 ext2 全文件哈希、68 资源字节级重建、`part_image.sum` CRC 复核、AP 哈希复核。

## 2. 容器与 nflasha15 完整性（独立复算）

| 项 | 值 |
|---|---|
| release DAT | 1,140,252,120 B，SHA-256 `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf` |
| 容器 CRC | 通过（stored=calc=`0xf7284431`）；chunk 顺序 `DATV/PROV/UDID/FDAT/DEND` |
| 版本 / 机型 / region | **2.47**（minor 字节 0x47）/ `0x20030013`（ILCE-7CR）/ 0 |
| 研究签名 | 通过（本仓库研究公钥；非 Sony 官方签名，符合"研究包"定位） |
| FDAT 头校验和 | 通过（`checksum_ok`） |
| plaintext SHA-256 | `48adea49be070ea6877c2c3587e44de96213084f6fdd857e71f97013f6e47533` |
| nflasha15 | 770,073,600 B，SHA-256 `573ae71a5e62f41b747f752013c686bc31d8f84f7734b6477511880adf5fa899` |
| base DAT（2.46） | SHA-256 `e0681357ae0c76eccb5e5282466f6241132305b5de66e533372f345fbc6b138c`，nflasha15 `ff6eb28f…` |
| tar 成员 | 142 个，名称集合一致；仅 `0700_part_image/dev/nflasha15`、`0701_part_image_sum/part_image.sum` 内容不同，其余 140 个逐字节相同 |
| `part_image.sum` | 仅 nflasha15 行变化：`0,94da8662,2de66400,…`；`94da8662`=nflasha15 实际 CRC32，`2de66400`=实际大小；其余 dev 成员行 CRC/大小均与实体吻合 |
| AP `/lib/appFw.so` | SHA-256 `aeb71d5d…ae9e934b` 与 base 完全一致（AP 未改） |

## 3. 18 个菜单图标窗口（逐槽对应表）

窗口索引固定为：普通 `0x6c5+slot-1`、选中 `0x8ef+13*(slot-1)`、紧凑 `0x181a+13*(slot-1)`。
三种视图各自 6/6 解码成功，记录字段符合预期（普通/选中 70×35、紧凑 58×30，均为 `flags=0xc0000000`、`field=12`），且自研解码器与项目库解码器输出逐字节一致。

| 槽 | 代号（目视判读） | 普通窗口 | 选中窗口 | 紧凑窗口 | 普通视图解码 SHA-256（前 16） |
|---:|---|---|---|---|---|
| 1 | **X1D** | 0x6c5 | 0x8ef | 0x181a | `ac29c67f4c0282f6` |
| 2 | **5207** | 0x6c6 | 0x8fc | 0x1827 | `d559c7a6d7198047` |
| 3 | **TEL** | 0x6c7 | 0x909 | 0x1834 | `4af69d8e0b2feb74` |
| 4 | **M9** | 0x6c8 | 0x916 | 0x1841 | `add0cdf555c43f9f` |
| 5 | **NC** | 0x6c9 | 0x923 | 0x184e | `1dc40f7b394886fe` |
| 6 | **RN** | 0x6ca | 0x930 | 0x185b | `3d777b4750bf3748` |

- 视觉判读：普通/选中视图字号清晰、无歧义；紧凑视图为 22×16 下采样，字形略柔但放大后**清晰可读**（见 `glyphs_compact.png`）。三种视图的槽编号 1–6 均与图标同屏且顺序正确。
- 2.46 对照行（仅作上下文）：普通/选中 1–6 为 M9 / M240 / RN / RP / CN / CC；紧凑视图同序。release 行的 18 个窗口**全部**与 base 不同。
- **像素级变更核验**：整个图像库 3,511 条有效记录中**恰好 18 条**内容变化，正是上述索引集合；18 个窗口相对 2.46 的像素差异**全部落在字形绘制框内**（普通/选中 (27,10)–(53,29)，紧凑 (22,8)–(44,24)），框外 0 像素变化；旧 payload 原址保留（公共前缀除 18 处 size/offset 元数据外逐字节相同）；新 payload 全部追加在文件尾部，增长 23,848 B = 18 条新 payload 4 字节对齐后大小之和（23,823 → 23,848），记录大小/偏移字段自洽。
- 交付包内 `release/.../icons/contact_{normal,selected,compact}.png` 与本报告独立渲染结果**逐像素一致**（尺寸分别为 840×70 / 840×70 / 1044×90）。

## 4. 68 个 UXC 资源（六槽全称）

- label ID `0x0200ab2c, ab2d, ab2e, ab2f, ab30, ab31` 依次对应槽 1–6。
- 68 个文件（`/share/app/string_*_{horizontal,vertical}.uxc`）全部解码成功，**每个文件的 6 个 ID 文本完全相同**，依次为：

| 槽 | 全称 |
|---:|---|
| 1 | Hasselblad X1D II |
| 2 | Kodak 5207 Standard Pro-S |
| 3 | LL Teal |
| 4 | Leica M9 Standard |
| 5 | CLASSIC Neg. (GFX100S II) |
| 6 | Ricoh Negative |

- 2.46 base 中这 68 个文件的同样 6 个 ID 已存在（count 均为 2866），旧文本依次为 `Leica M9 / Leica M240 / Ricoh Negative / Ricoh Positive / Classic Negative / Classic Chrome`；2.47 仅替换这 6 个 ID 的文本。
- **字节级重建证明**：对 68 个文件逐个执行"base + 6 个 label 指针更新 + 6 条追加字符串记录"，重建结果与 release 实际字节**完全相等（68/68）**，每个文件固定 +144 B；除这 6 个 ID 外，其余全部资源条目文本未变。
- 范围完整性：`/share/app` 共 204 个 `string_*.uxc`，其中只有这 68 个（group 5，horizontal/vertical）含这 6 个 label ID；其余 136 个属 group 3/4/39/227 及 kind 15，均不含滤镜槽标题，故本次修复范围完整。
- nflasha15 文件级差异：1,031 个常规文件中仅 **69** 个变化 = `image_00_32_IPSX.uxc` + 上述 68 个资源；无文件新增/删除，其余 962 个逐字节相同。

## 5. A7CR6.BIN 的 A7NM / A7IC 独立解析

A7CR6.BIN：83,802 B，SHA-256 `731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7`；头 24 字节 CRC32 `0x28b3980a` 与 0x18 处存储值一致，字段为 magic `A7CR6`、6、6、1215、83,802。

### 5.1 A7NM（0x1cba，name block）

- 头：`A7NM` + u16 version=2 + u16 0；随后 6 × 32 B 全称、6 × 32 B 代号；块尾 0x1e42，校验和 `0x88087d92` = CRC32(0x1cba..0x1e42)，**通过**。
- 解析顺序（与 2.47 资源、菜单窗口一致）：
  - names：Hasselblad X1D II / Kodak 5207 Standard Pro-S / LL Teal / Leica M9 Standard / CLASSIC Neg. (GFX100S II) / Ricoh Negative
  - codes：**X1D / 5207 / TEL / M9 / NC / RN**
- 未发现顺序或名称不一致。

### 5.2 A7IC（0x1e46，icon library）

- 头：`A7IC` + u32 version=2 + u32 count=12；12 条 28 B 记录；记录区后 4 B 全零字段（0x1fa2..0x1fa6，用途未识别，不影响结论），随后 12 × 6308 B 图像块（0x1fa6..0x14756），文件尾 4 B `6fcaf2dc` = u32 LE `0xdcf2ca6f` = CRC32(0x1e46..0x14756)，**整段校验通过**。
- 12 条记录的代号成对出现，顺序为：`X1D, X1D, 5207, 5207, TEL, TEL, M9, M9, NC, NC, RN, RN`（偶数条 view=0/普通，奇数条 view=3/选中）。
- 记录 target 索引（低 16 位）与第 3 节菜单窗口索引**逐条精确对应**：0x6c5↔0x8ef、0x6c6↔0x8fc、0x6c7↔0x909、0x6c8↔0x916、0x6c9↔0x923、0x6ca↔0x930；即 A7CR6 自带的 12 条图标记录 = 6 槽 ×（普通/选中），代号顺序与 A7NM 完全一致。
- 12 个 6308 B 图标块均以同一 F0 编码解码为 70×35/stride80 图像，**12/12 记录 CRC32 与块内容吻合**；解码后目视依次为 `1 X1D / 1 X1D / 2 5207 / 2 5207 / 3 TEL / 3 TEL / 4 M9 / 4 M9 / 5 NC / 5 NC / 6 RN / 6 RN`（见 `a7ic_contact.png`）。

### 5.3 三方一致性矩阵

| 槽 | A7NM code | A7IC code + target | 菜单窗口目视 | 68 资源全称 |
|---:|---|---|---|---|
| 1 | X1D | X1D → 0x6c5/0x8ef | 1 X1D | Hasselblad X1D II |
| 2 | 5207 | 5207 → 0x6c6/0x8fc | 2 5207 | Kodak 5207 Standard Pro-S |
| 3 | TEL | TEL → 0x6c7/0x909 | 3 TEL | LL Teal |
| 4 | M9 | M9 → 0x6c8/0x916 | 4 M9 | Leica M9 Standard |
| 5 | NC | NC → 0x6c9/0x923 | 5 NC | CLASSIC Neg. (GFX100S II) |
| 6 | RN | RN → 0x6ca/0x930 | 6 RN | Ricoh Negative |

## 6. 视觉近似声明（非 OCR）

- 图标文字判读由视觉完成，不声称 OCR 级精确；正常/选中视图字形清晰，紧凑视图为 22×16 下采样，存在轻微柔化，但 10 倍最近邻放大后可确认每个字母/数字。
- A7IC 原始图标与重建后的菜单图标**并非像素一致**：图标框（字形框外）像素完全相同；26×19 字形框内存在字体栅格化差异。用二值字形 IoU 做辅助比对：在 A7IC 参考集中，槽 1/2/3/5 的最佳匹配均为 A7IC 同槽图标（IoU 0.68/0.60/0.69/0.48）；槽 4/6 与旧 2.46 的 M9/RN 字形像素完全一致（IoU=1.0，符合"复用相同字形"预期）；槽 5 的 "NC" 与旧 "CC" 字形相近导致简单 IoU 排序失真，故**顺序结论不依赖 IoU**，而以上述 A7NM/A7IC 结构映射 + 目视判读为准。
- 因此本报告的结论是"符号内容与顺序正确、字形视觉可辨、与原包图标视觉近似"，不主张逐像素一致。

## 7. 异常 / 注意事项（均非阻塞）

1. **无 FAIL 项，未发现非预期改动**：容器、tar、nflasha15 文件树三层差异范围均与构建声明吻合。
2. 68 个资源采用**追加记录**方式更新：旧字符串仍存在于文件尾部但已无索引引用；已验证除 6 个 label ID 外所有条目（含全部旧数据）未被改写，对回滚有利；后续若再改名需注意文件体积持续增长。
3. `README.md` 的"旧显示"列写 M9/M240/RN/RP/CN/CC 是旧**图标缩写**；2.46 资源里的旧**全称**为 Leica M9 / Leica M240 / Ricoh Negative / Ricoh Positive / Classic Negative / Classic Chrome。两者口径不同，不构成矛盾。
4. 版本头为 2.47（minor 字节 0x47=71）；构建脚本内部 `--bump 2.71` 是十进制 71，与 0x47 为同一值，无版本不一致。
5. 本包为**研究签名**包（非 Sony 官方签名）；按研究用途接受。
6. **未实机验证**：未连接相机，菜单实际刷新/动效/多语言切换未在本验收中执行；README 中"tab 文本可能仍为 1ST…6ST"的提示不在本次资源层验收范围内。
7. A7CR6.BIN 是 SD 侧输入文件，不在 DAT 内，本包未修改它（哈希已记录，供刷机前核对）。

## 8. 证据文件

- 逐槽原图（18 张，原始尺寸）：`work/external/A7CR6-fix/acceptance/icons/slot{1..6}_{normal,selected,compact}.png`
- 必需 contact sheet：
  - `work/external/A7CR6-fix/acceptance/icons/contact_normal.png`（6 槽 × 4 倍，普通）
  - `work/external/A7CR6-fix/acceptance/icons/contact_selected.png`（选中，橙色底）
  - `work/external/A7CR6-fix/acceptance/icons/contact_compact.png`（紧凑，58×30 × 5 倍）
- 前后对照表（2.46 上排 / 2.47 下排）：`compare_246_vs_247_{normal,selected,compact}.png`
- 字形放大条（10 倍）：`glyphs_{normal,selected,compact}.png`
- A7CR6.BIN A7IC 12 图标解码总表：`a7ic_contact.png`
- 机器可读证据（哈希、索引、CRC、逐窗口解码 SHA-256、资源/文件差异、sum 校验）：`audit-evidence.json`
- 文件清单与 SHA-256：`audit-manifest.json`

复现要点：用 `sony-a7cr/.venv/bin/python` + `sony-a7cr/tools/sdroute/sdroute.py`（`read_container/decrypt_fdat/read_fdat_header/read_all_members/Ext2`）解出 nflasha15 与 `image_00_32_IPSX.uxc`；图像库采用 UXC 头 + 16-bit 指针 + 记录（u32 rid / u32 flags / u16 w / u16 h / size / offset）解析，payload 用 F0 增量编码解码（页 0xF0 + 位掩码 + 字面量/回溯长度表 3..16,32,64）；字符串资源用 uxc-v7 头（kind=8, group=5, count 2866, 16-bit 指针）解析。上述自研实现与项目库解码器在全部 18+12 个窗口上输出一致。

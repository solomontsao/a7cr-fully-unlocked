# V4-C — 菜单行/选项标签与值编辑方案（合体版 3 行：屏幕校色 / 屏幕色温 / 屏幕色调 15 档）

> task-110 (V4-C) · lead 接续（原代理因 ACCOUNT_QUOTA 未落盘）· 2026-12-29 · 纯离线 · 未碰相机

## 结果

| 项 | 值 |
|---|---|
| 输入 | R′ 候选 `f7a1f651…`（未改） |
| 输出（中间态，未含 S-A） | `intermediate/appFw-menu.so` sha **`eff318cb23b94d509a548b65c3d8723bec63725da9a4a0e03b244993cd139706`**（99,960,744 B） |
| 实际编辑 | **71 个 4-byte 字段**（计划 72 项，其中 0x7d3 opt7 value 原本已是 7 = no-op）→ **71 diff runs / 193 changed bytes** |
| 校验 | `verify_menu_edits.py` **503/503 PASS**（`evidence/verify.txt` / `.json`） |
| 不变量 | 无 reloc 目标落在编辑字段；reloc 表 973,540 条逐字节不变；option list 指针/keys/attr/getter/setter 不变；page 36 count 12/entries；SR count 2/children；`_f` 目标引用数 = 预期 |

## 编辑内容（全部 4 字节 LE）

| 对象 | 字段 | 旧 | 新 |
|---|---|---|---|
| row 0x7d1 | title / desc | func_j 0x776 / 0x778 | **`_f` 0x21C602A / 0x21C602B** |
| row 0x7d1 opt0（key 0xbfe） | title / desc / value | 开 / 0x77f / 0 | **关 `_f` 0x21C600E / 0x21C602B / value=1** |
| row 0x7d1 opt1（key 0xbff） | title / desc / value | 关 / 0x77e / 1 | **开 `_f` 0x21C600F / 0x21C602B / value=0** |
| row 0x7d2 | title / desc | 0x789 / 0x78a | **`_f` 0x21C602C / 0x21C602D** |
| row 0x7d2 opt i=0..6 | title / desc / value | value 0..6 不变；旧 func_j | **`_f` 0x21C6030+i / 0x21C602D / 0..6** |
| row 0x7d3 | title / desc / count | 0x78f / 0x790 / 16 | **`_f` 0x21C602E / 0x21C602F / 15** |
| row 0x7d3 opt i=0..14 | title / desc / value | 数字标签 / desc 0xffffffff / value=i | **`_f` 0x21C6037+i / 0x21C602F / value=14−i** |
| row 0x7d3 opt15（key 0xc16） | — | 数字 0 / value 15 | **不动，不再被 count=15 引用**（16 档备选才改） |

- 选项顺序 = option list 行顺序（V3 运行手册已证原厂 Volume 行按 raw 0..15 显示为 15..0）。故：
  - 0x7d1 显示 **关→开**（与 A7C2 一致）；A7CR 内部值仍 0=On / 1=Off（默认 stored=1 → 关）。
  - 0x7d2 显示 **暖+4 (A4) → 冷−2 (B2)**（value 0..6）。
  - 0x7d3 显示 **偏绿 G+6 → 偏绿 G+0.5 → 标准 (0) → 偏品 M+0.5 → 偏品 M+6**；value 14→0；`display = 15 − raw` = 1..15。
- option desc（+0x10）= 对应行描述 `_f` 2B/2D/2F（与 A7C2 一致：整行共用行描述）。
- 第 16 个 tint option（0xc16）不再显示；其 key 仍在注册表，无副作用。

## 映射表（0x7d3，15 档）

| 菜单序 | 标签 (`_f`) | option value | raw profile（=value） | display=15−raw | CP tag `0xB0\|raw` |
|---:|---|---:|---:|---:|---|
| 0 | 偏绿 G+6（0x37） | 14 | 14 | 1 | `0xB0\|14` |
| 1 | 偏绿 G+5 | 13 | 13 | 2 | `0xB0\|13` |
| 2 | 偏绿 G+4 | 12 | 12 | 3 | `0xB0\|12` |
| 3 | 偏绿 G+3 | 11 | 11 | 4 | `0xB0\|11` |
| 4 | 偏绿 G+2 | 10 | 10 | 5 | `0xB0\|10` |
| 5 | 偏绿 G+1 | 9 | 9 | 6 | `0xB0\|9` |
| 6 | 偏绿 G+0.5 | 8 | 8 | 7 | `0xB0\|8` |
| 7 | 标准 (0)（0x3E） | 7 | 7 | **8（固件默认/标准）** | `0xB0\|7` |
| 8 | 偏品 M+0.5 | 6 | 6 | 9 | `0xB0\|6` |
| … | … | … | … | … | … |
| 14 | 偏品 M+6（0x45） | 0 | 0 | 15 | `0xB0\|0` |

默认 stored profile=7 → 显示「标准 (0)」→ display 8。开关 **关** 时 AP helper 覆盖发 `0xB0|15` → display 0（原厂直通）。

## ui_type（+0x14）分析 / 决定

- 0x7d1/0x7d2/0x7d3（及 0x7d4）是 stock 中**仅有的 4 个** `ui_type=0x3f4` 行（都在 Screen Reader 子页）；Finder/Monitor 所有 A 型行 `ui_type=0xb81`；A7C2 combo 新行用 `0xb81`。
- 但 0x3f4 行与 0xb81 行的其它字段不同：0x3f4 行无 `row+0x98` 回调重定位（0x7de 等 0xb81 行有 `R_AARCH64_RELATIVE→0x1c30410`），却多一个 `row+0x88` refresh 重定位。若仅把 +0x14 改成 0xb81 而布局/回调不配套，可能进入需要缺失回调的渲染路径。静态无法证明 page 0x36 拒绝 0x3f4 行；R′ 基线也保持 0x3f4。
- **默认决定：不改 ui_type（保持 R′ 的 0x3f4）**。`apply_menu_edits.py --ui-type-b81` 提供可选编辑（把 3 行 +0x14 → 0xb81），`edit_plan.json` 中标记 optional；若真机出现「3 行不显示/异常」，这是第一备选排查点（需回滚后另发）。
- 风险：R′/V4 的 3 行在 Finder/Monitor 的呈现从未真机验证；0x3f4 vs 0xb81 是待验证项。

## 旧 stored raw 15 边界

- 若 0x7d3 之前存过 raw 15（V3 的 display 0「原厂直通」），主方案 count=15 没有匹配 value 15 的选项；菜单可能无选中项。已知 V2-B 运行手册要求把色彩模式归位到 8（= raw 7），V3 菜单测试被跳过，故当前相机 stored 大概率是 raw 7（标准），不是 15。
- AP helper：On 时若 getter 返回 15 会发 `0xB0|15` → display 0（中性/原厂直通），不会花屏；Off 固定发 `(4,15)`。RUNBOOK 要求 AP install 后第一次进菜单先看 色温=标准、色调=标准；若显示异常/未选中，先选「标准 (0)」再测试。
- 备选 16 档（`--variant 16`）：count 保持 16，第 16 项用备用 `_f` 0x21C6046「原厂直通 / Stock Neutral」value 15，其余同主方案；用于 legacy raw 15 安全与保留显式原厂直通。**默认不启用**（A7C2 parity 15 档）。

## 共享/副作用检查

- 3 个 option list 指针（0x5a2e258/0x59e9488/0x59f0c60）各出现 4 次（row+0x58、reloc addend、2 个引擎表），stock 与候选相同；未改任何指针。
- 编辑字段无 relocation；`.rela.dyn` 973,540 条逐字节不变；`.dynamic`/ELF 结构不变（未新增段/重定位）。
- 目标 `_f` ID 在 R′/stock 中出现 0 次；在中间态出现次数 = 预期（2A:1, 2B:3, 2C:1, 2D:8, 2E:1, 2F:16, 0E:1, 0F:1, 30..36:1 each, 37..45:1 each）。
- page 0x36 count 12 / entries[9..11] 与 SR count 2/children 保持；keys 0x402/403/404 不变；487/487 注册关系不受标签编辑影响。
- 0x7d1 option keys 0xbfe/0xbff 与 values 交换后：setter 仍写 0/1，getter/onoff 读同一值；默认 stored=1 → 关；选开写 0；S-A helper 判 `==0` 为开。

## 复算

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/menu-edits"
/usr/local/bin/python3 apply_menu_edits.py --plan > evidence/plan_default.json
/usr/local/bin/python3 apply_menu_edits.py --out intermediate/appFw-menu.so
/usr/local/bin/python3 verify_menu_edits.py
```

可选：`--variant 16`、`--ui-type-b81`（两者均默认关；组合会改变 result sha，需同步 manifest）。

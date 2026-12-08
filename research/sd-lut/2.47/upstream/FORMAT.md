# A7CR6.BIN 格式反向报告（只读分析）

对象：`<SOURCE_SD_PACKAGE>/A7CR6.BIN`（83 802 B）
固件证据：`work/external/A7CR6-DAT/extracted/appFw.so` 内嵌自定义模块
`A7C2H001A7CRIC01`（VA 0x3e902f8 起，入口 **0x3e90310**，自包含、全裸 syscall）
旁证：`work/external/A7CR6-DAT/tar/0700_part_image/dev/nflasha8`（FAT12）里的真实
`/cp/cpapp-b.bin`（18 085 024 B），以及工作区既有工具
`sony-a7cr/work/phaseB/a7c2-compare/src/a7c2-tools-3.11/src/looks/looktool/{native,six}.py`。

**全程离线**：没有连接相机、没有写相机、没有修改输入文件。只写了
`work/external/A7CR6-fix/FORMAT.md` 与 `work/external/A7CR6-fix/format/`。

---

## 0. 一句话结论（先回答最容易被搞错的点）

| 问题 | 结论 |
|---|---|
| 0x40 起 6×1215 B 是什么 | **不是图片**。是 6 个“外观槽”的 **3 平面 × 405 节点、有符号 7-bit 色彩校正表**（5×9×9 网格 × RGB），即 look 的 3D 校正 LUT。安装时原样写进 `/cp/cpapp-b.bin` 的 `A7L6` 段 0x8020。 |
| 0x1cba 之后 76 448 B 是什么 | `A7NM` 名称段 396 B（6 长名 + 6 短码 + CRC） + `A7IC` 图标段 76 052 B（12 个 70×35 菜单图标，F0/LZ 压缩，各自 CRC，+ 段 CRC）。**不是 LUT**。 |
| 图标/名称在哪 | 图标在 A7IC 的 12 个 6308 B 载荷里；长名在 A7NM；两者都在本文件内，安装时由固件写进 UXC 与 cpapp。 |
| 槽↔名映射表 | 没有独立映射表，**纯位置**：A7NM 第 k 项 = 槽 k+1；A7IC 第 2k/2k+1 项 = 槽 k+1 的未选中/选中图标。三处（长名序、短码序、A7IC 记录里的短码）互相独立，任何一处顺序写错就出现“图不对名”。 |
| 可复现性 | `format/a7cr6.py` 已做到 **解析→重编码后与原文件逐字节相同**（round-trip identical: True）。 |

---

## 1. header：0x10=1215、0x14=83802、0x18=CRC 的确切语义

文件头 64 B（0x00–0x3f）：

| off | size | 值 | 语义 | 证据（appFw.so VA / 指令） |
|---|---|---|---|---|
| 0x00 | 8 | `"A7CR6\0\0\0"` | magic，整 8 字节比较 | 0x3e904f8 `mov x9,#0x3741` + 0x3e90508/0x3e9050c `movk #0x5243 lsl16 / #0x36 lsl32` → 0x3652433741，0x3e90510 `cmp x8,x9` |
| 0x08 | 4 | 6 | 表数量（=槽数），必须 ==6 | 0x3e90518–0x3e90520 `ldr w8,[x8,#0x90]; cmp w8,#6; b.ne` |
| 0x0c | 4 | 6 | 名称组数量，必须 ==6 | 0x3e90528–0x3e90534 `ldr w8,[x8,#0x94]; cmp w8,#6` |
| 0x10 | 4 | 0x4bf (1215) | **每个槽表字节数**，必须 ==1215 | 0x3e90538–0x3e90544 `ldr w8,[x8,#0x98]; cmp w8,#0x4bf` |
| 0x14 | 4 | 0x1475a (83802) | **整个文件字节数**，必须 ==83802 | 0x3e90548–0x3e90558 `ldr w8,[x8,#0x9c]; sub w8,w8,#0x14,lsl#12; cmp w8,#0x75a`（即 0x14000+0x75a） |
| 0x18 | 4 | 0x28b3980a | **zlib.crc32(bytes[0:24])**，即标准反射 CRC32（poly 0xEDB88320、init 0xFFFFFFFF、结果再取反） | 0x3e9055c–0x3e905ac：`mov w12,#-1` 0x3e90564；`mov w8,#0x8320`+`movk #0xedb8,lsl16` 0x3e9056c/0x3e90570 = 0xEDB88320；逐字节 + 8 次移位 XOR；`cmp x9,#0x18` 0x3e9059c 限定 24 B；0x3e905a4 `eor w9,w12,w11` + 0x3e905a8 `cmn w9,#1` 表示 stored == ~raw == zlib 值 |
| 0x1c | 0x24 | 全 0 | **保留区，必须全 0**（非 0 即拒绝） | 0x3e91604–0x3e91618：`mov w9,#0x1c` … `ldrb w11,[x21,x9]; cbnz → 报错 -0x43`，`cmp x9,#0x40` |
| 0x40 | … | | 6 个槽表 | 0x3e91634 `mov w14,#0x40` 起始，`cmp x14,#0x4ff` 结束（正好 1215 B/槽） |

其它 header 语义由读文件流程坐实：

* 文件名固定 `X:/A7CR6.BIN`：0x3e903e4–0x3e90404 先用 `'A'..'Z'`（w20=0x41，上限 0x5b）填盘符，
  再用 `sturh #0x2f3a`（`":/"`）与 12 B `"A7CR6.BIN"`（0x3e94cb0）拼路径，循环 `cmp x8,#0xd`；
  打开失败就换下一个盘符。
* 大小必须是 0x1475a：w25 = 0x1475a（0x3e90448 `mov w25,#0x475a` + 0x3e90458 `movk #1,lsl16`），
  循环读满后 0x3e904ec `cmp x25,x26`。
* 整文件被一次性读进 RAM 0x8eb2088 起，于是“文件偏移 = 缓冲偏移”。

> 因此：**85802/83802 之类一旦改变就会被 header 0x14 与大小检查同时拒绝**；生成新包必须仍为 83 802 B。

---

## 2. 6 × 1215 B 槽块 = 6 份 look 色彩校正表（不是图片）

### 2.1 固件只做两件事

1）逐字节合法性：0x3e91638–0x3e9164c

```
0x3e91638  ldrb w15,[x13,x14]      ; x13 = 缓冲 + i*0x4bf, x14 = 0x40..0x4fe
0x3e9163c  sub  w15,w15,#0x40
0x3e91640  tbz  w15,#7, <错误 -0x44>
```

`byte-0x40` 的第 7 位必须为 1 ⇒ 合法值只有 **0x00–0x3F（0..63）与 0xC0–0xFF（−64..−1）**，
也就是“**符号扩展的有符号 7-bit**”。这与 ×8 位小正/小负值的直方图完全吻合
（本包 6 槽里 0x40–0xBF 出现 0 次）。

2）每槽 FNV-1a-32：0x3e91650–0x3e91684

```
0x3e91650  mov  w14,#0x9dc5 ; movk w14,#0x811c,lsl16   ; 0x811C9DC5 offset basis
0x3e91624  mov  w12,#0x193 ; movk w12,#0x100,lsl16     ; 0x01000193 FNV prime
0x3e9165c  ldrb w16,[x13,x15] / eor w14,w14,w16 / mul w14,w14,w12
0x3e91674  str  w14,[x10,x11,lsl#2]                    ; x10 = 0x8EC67E2（= 读缓冲末尾紧邻）
0x3e9167c  add  x13,x13,#0x4bf                          ; 下一槽
0x3e91680  cmp  x11,#6
```

这 6 个 u32 不在 BIN 里，而是安装时写进 `/cp/cpapp-b.bin@0x8008`（见 §3.4）。

### 2.2 槽内真实语义：3 平面 × 405 系数

1215 = **3 × 405**；405 = **5 × 9 × 9**；三个平面顺序 R、G、B，每平面 405 个有符号整数
（−64..63，除以 256 得到色差修正量）。节点索引 `y*81 + c1*9 + c2`（y 亮度轴 5 点，c1/c2 色度轴各 9 点）。

证据链（三重）：

* 数值形态：把槽内字节按 `i1` 读，恰好落在 −64..63；数据自相关在 lag=9 与 lag=81 处出现明显低谷
  （9 = 相邻 c1，81 = 相邻 y），与 5×9×9 网格一致；按 45×27 当图像渲染是纯噪声。
* 工作区既有工具 `looktool/native.py`：`NODES=405, RAW_BYTES=1215`，
  `encode(coefficients)` 接受 `(405,3)` 且要求 `-64..63`，输出 `a.astype("i1").T.tobytes()`
  ⇒ **3 个 405 B 平面、平面主序**；`decode` 为 `frombuffer(i1).reshape(3,405).T`。
* 工作区既有工具 `looktool/six.py` 直接把这 1215 B 叫 `TABLE_BYTES`，把
  `MAGIC=0x364c3741("A7L6"), VERSION=0x10006, 6×fnv` 的 32 B 前缀 + 6×1215 拼成 cpapp 段，
  与我在真实 cpapp-b.bin 里读到的东西逐字节一致（见 §3.4）。

### 2.3 1215 B 与 cpapp 的对应

`/cp/cpapp-b.bin`（CP 分区 FAT12 里的真实文件）偏移 0x8000：

```
0x8000  "A7L6"                          magic 0x364C3741
0x8004  06 00 01 00                     u32 0x00010006  (低16位=槽数 6, 高16位=版本 1)
0x8008  6 × u32                         6 个槽表的 FNV-1a-32
0x8020  6 × 1215 B                      6 个槽表本体（顺序 = 槽 1..6）
```

实测（把 nflasha8 的 FAT 链解出来后）：

```
magic=0x364c3741 version=0x00010006
slot 1 stored=0x04fffb11 fnv=0x04fffb11  match
… 6/6 全部 match
```

⇒ 0x8008 的 6 个 u32 **就是** 0x8020 起 6 个槽表的 FNV-1a-32。

---

## 3. 0x1cba 之后的 76 448 B

`0x40 + 6×1215 = 0x1cba`。剩余结构：

```
0x1cba  A7NM 段   396 B   (magic+版本+12×32B 名称+CRC)
0x1e46  A7IC 段 76 052 B  (16B 头 + 12×28B 目录 + 12×6308B 图标 + 段 CRC)
0x14756 文件末尾 4 B       = A7IC 段 CRC32
合计 396 + 76 052 = 76 448 B
```

### 3.1 A7NM（0x1cba，396 B）— 名称

| off | size | 内容 | 证据 |
|---|---|---|---|
| 0x1cba | 4 | `"A7NM"` | 0x3e91694 `ldr w11`；0x3e91690 `mov w12,#0x3741` + 0x3e91698 `movk #0x4d4e,lsl16` = 0x4D4E3741；0x3e9169c `cmp` |
| 0x1cbe | 4 | u32 版本 = **2** | 0x3e916ac `ldr w11,[x11]`(0x8eb3d46=文件0x1cbe)；0x3e916b0 `cmp w11,#2` |
| 0x1cc2 | 384 | **12 × 32 B 名称**：前 6 = 槽 1..6 长名，后 6 = 槽 1..6 短码 | 0x3e916b8 `x12=0x8eb3eca`… 长度表见 0x3e919b8 起的校验循环 |
| 0x1e42 | 4 | **zlib.crc32(bytes[0x1cba:0x1e42])**（覆盖 0x188 = 392 B） | 0x3e916c8 起：`x12 = 0x8eb3d42 = 缓冲+0x1cba`、`w14 = 0x1cba`、`cmp x11,#0x188`、0x3e91708 `cmn w11,#1`；实测 crc=0x88087d92 |
| 0x1e46 | 4 | （紧接 A7IC） | |

名称字段校验（0x3e919b8–0x3e91ae4）：

* 长名：长度 1..31（0x3e91a08 `cbz x17` → 空名报 -0x48；0x3e919fc `cmp x17,#0x20` → 32 报 -0x48），
  字节必须是 0x20..0x7E 可打印 ASCII（0x3e91a14 `sub w2,#0x7f` + 0x3e91a18 `cmn w2,#0x5f` ⇒ c>=0x20 且 <0x7f），
  NUL 之后到 32 B 末尾必须全 0（0x3e91a34 循环 → 报 -0x4a）。
* 短码：长度 **2..4**（0x3e91a70 `sub w17,w15(-5),w0(-len)`、0x3e91a74 `cmn w17,#3`，
  即 len−5 必须进位 ⇒ len∈{2,3,4}；1 报 -0x4b），字符限 `[A-Z0-9]`（0x3e91a88 `sub #0x41`/`sub #0x30` + `ccmp #0xa`），
  其后到 32 B 末尾必须全 0（0x3e91abc 循环 → 报 -0x4d）。

本包实际内容：

| 槽 | 0x1cc2+32k 长名 | 0x1d82+32k 短码 |
|---|---|---|
| 1 | Hasselblad X1D II | X1D |
| 2 | Kodak 5207 Standard Pro-S | 5207 |
| 3 | LL Teal | TEL |
| 4 | Leica M9 Standard | M9 |
| 5 | CLASSIC Neg. (GFX100S II) | NC |
| 6 | Ricoh Negative | RN |

### 3.2 A7IC（0x1e46，76 052 B）— 12 个菜单图标

| off | size | 内容 | 证据 |
|---|---|---|---|
| 0x1e46 | 4 | `"A7IC"` | 0x3e91af0 `mov w12,#0x3741` + 0x3e91af8 `movk #0x4349,lsl16` = 0x43493741 |
| 0x1e4a | 4 | u32 版本 = **2** | 0x3e91b0c `ldr w11`(文件 0x1e4a)；0x3e91b10 `cmp w11,#2` |
| 0x1e4e | 4 | u32 记录数 = **12** | 0x3e91b20 `ldr`(0x1e4e)；0x3e91b24 `cmp w11,#0xc` |
| 0x1e52 | 4 | u32 单条载荷尺寸 = **0x18a4 (6308)** | 0x3e91b34 `mov w12,#0x18a4`；0x3e91b38 `cmp` |
| 0x1e56 | 12×28 | 目录（见下） | 0x3e91d84 `mov w13,#0x1c`；0x3e91d8c `mov w14,#0x1e56` |
| 0x1fa6 | 12×6308 | 载荷（F0/LZ 图标） | 0x3e91d9c `mov w17,#0x1fa6`；0x3e91e0c `madd x6,x11,0x18a4,x9` |
| 0x14756 | 4 | **zlib.crc32(bytes[0x1e46:0x14756])**（0x12910 = 76 048 B） | 0x3e91b5c `mov w14,#0x1e46`；0x3e91b4c/0x3e91b60 `mov w15,#0x2910; movk #1,lsl16` = 0x12910；0x3e91b98 `cmn w11,#1`；实测 crc=0xdcf2ca6f |

28 B 目录项：

| + | size | 字段 | 约束（校验指令） |
|---|---|---|---|
| 0 | 4 | **UXC 图标号** `0x02000000 \| index` | 偶数项 `0x020006C5 + i/2`；奇数项 `0x020008EF + 13*(i/2)`（0x3e91dd8–0x3e91dfc） |
| 4 | 4 | 载荷字节数 | 必须 == 0x18a4（0x3e91e00 `cmp w5,w15`，报 -0x58） |
| 8 | 4 | 载荷 **zlib.crc32** | 0x3e91e0c–0x3e91e54 逐 6308 B 计算后比较（报 -0x5a） |
| 12 | 4 | 保留 0 | 0x3e91e08 `cbnz w6`（报 -0x59） |
| 16 | 4 | 状态/变体 | 偶数项 0、奇数项 3（0x3e91db8 `sbfx w3,w11,#0,#1` + `and #3` 后比较，报 -0x55） |
| 20 | 8 | 短码 `char[8]` | 固件**并未读取/校验**（只出现在文件里），但按 A7NM 短码填写才自洽 |

因为 id 公式被写死，**12 条记录的顺序和归属完全确定**：
记录 `2k` = 槽 k+1 的“未选中”图标，记录 `2k+1` = 槽 k+1 的“选中”图标（k=0..5）。
即：`0x6C5..0x6CA` = 6 个未选中图标，`0x8EF,0x8FC,0x909,0x916,0x923,0x930` = 6 个选中图标（步长 13）。
这与工作区既有工具 `desktopapp/menuicons.py` 的
`families=[(False,0x6c5+slot-1,False),(True,0x8ef+13*(slot-1),False)]` 完全一致。

### 3.3 载荷编码：F0/LZ 压缩的 70×35 图标

* 每个 6308 B 载荷是一条 **F0/LZ 码流**：`0xF0` 页头 + `[flags 字节][8 个 token]`，
  token bit=0 → 1 个字面字节；bit=1 → `(a,b)` 回溯，`dist=((a&15)<<8)|b`、`len=tuple(range(3,17))+(32,64)[a>>4]`；
  `(a,b)=(0,0)` 结束一页。页解码 4096 B，共 5600 B。
* 5600 = **35 行 × 80 像素 × 2 B**，像素为 u16 `(R<<12)|(G<<8)|(B<<4)|A`（每通道 4 bit，
  alpha 在低 4 位）。即 **70×35、行 stride 80 像素** 的菜单图标。
* 本包 12 条全是“纯字面量”编码，所以每条恰好 6308 B（4096 B 页 4612 B + 1504 B 页 1696 B = 6308），
  这正好满足 0x1e52 的定值要求。
* 解码后渲染（`format/a7ic_all_70x35.png`）：编号 1..6 + 短码，
  偶数项白（未选中）/奇数项橙（选中），顺序 `X1D,X1D,5207,5207,TEL,TEL,M9,M9,NC,NC,RN,RN`
  —— 图与 A7NM 短码逐一对应，这同时反过来证明“图像 ↔ 名称”的绑定就是记录顺序。

### 3.4 安装时这些数据去哪里

复现出的写路径（全部 `svc` 裸系统调用）：

1. `/cp/cpapp-b.bin`：`openat(O_WRONLY)`（0x3e9171c–0x3e91788）
   * `pwrite` 24 B @ **0x8008** ← 0x8EC67E2 的 6 个 FNV（0x3e9175c `w12=0x18`、0x3e91760 `w13=0x8008`、`w8=0x44`）
   * `pwrite` 0x1c7a = 7290 B @ **0x8020** ← A7CR6.BIN 缓冲 +0x40（6 个槽表原样）
     （0x3e917ac `w12=0x8020`、0x3e917b4 `w11=0x1c7a`、0x3e917d4 `add x1,x8,#0x40`）
   * 写前会先把 cpapp 现有 0x8000 段读进内存比较（0x3e90c38 起 `pread` 0x1c9a @0x8000），
     24 B 头与 7290 B 表都相同则判定“已安装”跳过（0x3e90be0 / 0x3e90c0c 两个比较环）。
2. `/usr/share/app/.a7cr-ic-name-<lang>.uxc[.stage]`：0x3e93978 用 42 条
   `string_<language>_<horizontal|vertical>.uxc` 表（0x3e94d0c 起，步长 42）拼路径，
   把 6 个长名注入到每个语言的字符串 UXC。
3. `/usr/share/app/image_00_32_IPSX.uxc` 的副本
   `/usr/share/app/.a7cr-ic-image_00_32_IPSX.uxc.{stage,original}`：0x3e93e00 拼路径
   （0x3e94c9b `"image_00_32_IPSX.uxc"`、0x3e94cf3 `"/usr/share/app/.a7cr-ic-"`、
   0x3e94c74 `".stage"`、0x3e94c18 `".original"`）→ 把 12 个 6308 B 载荷塞进该 UXC 的
   12 个记录（正好是记录号 0x6C5..0x6CA / 0x8EF+13k）。
4. 诊断：失败时把 RAM 里的两块区域 dump 成 `/tmp/jiritsu/a7cr.ic.result`（744 B = 0x2e8，
   即模块头里的 u32）与 `/tmp/jiritsu/a7cr.ic-h2.result`（7584 B = 0x1da0），
   并尝试写 SD 上的 `A7CRIC.LOG`（0x3e90610–0x3e90874）。这些只是自检日志，与格式无关。

> 结论：**A7CR6.BIN 本身不含 cpapp 的 A7L6 头**；0x8008 的 FNV 头与 0x00010006 由固件在安装时按当前 6 表重算写入。

---

## 4. 槽 1..6 与标签/名称的映射

**没有独立映射表**，只有三份“位置即槽号”的数组：

| 数据 | 偏移 | 归属规则 |
|---|---|---|
| look 表 | 0x40 + (k−1)×1215 | 第 k 块 = 槽 k |
| 长名 | 0x1cc2 + (k−1)×32 | 第 k 条 = 槽 k |
| 短码 | 0x1d82 + (k−1)×32 | 第 k 条 = 槽 k |
| 未选中图标 | A7IC 记录 2(k−1) | 图标号 0x020006C5+(k−1) |
| 选中图标 | A7IC 记录 2(k−1)+1 | 图标号 0x020008EF+13(k−1) |
| （冗余）短码副本 | A7IC 记录 +20，char[8] | 固件不读，但按短码填写 |

* 三份数组**互不校验**：固件不会检查“第 k 个长名/短码/图标/表是否属于同一个 look”，
  它只检查各自语法与 CRC。所以**“图不对名”只能来自打包时的排列错误**，
  而不是相机侧映射表错乱；同理可以用同一份 slot 结构一次性重排而不破坏格式。
* 唯一被固件强制的顺序是 A7IC 的 12 条（id 公式写死），因此想换槽位图标必须整对
  （未选中+选中）一起搬到对应槽的那一对记录里 —— `format/encode_a7cr6.py` 已封装。

---

## 5. 如何生成“图片与名称严格对应”的新 A7CR6.BIN

### 5.1 尺寸预算（固定，不可伸缩）

```
64                       header
+ 6*1215  = 7290         6 个 look 表（每字节必须是有符号 7-bit）
+ 8+12*32+4 = 396        A7NM
+ 16+12*28+12*6308+4     A7IC  = 16+336+75696+4 = 76052
= 83802 = 0x1475a
```

* 每个图标载荷必须**恰好 6308 B**，而 5600 B 解码尺寸的 F0 纯字面量流恰好 6308 B
  ⇒ 新图标只能“字面量编码”，不能做压缩（压缩流会更短而被 -0x58 拒绝）。
* 文件总长不能变（header 0x14 与读满检查都卡死 83802）。

### 5.2 字段约束速查

* 长名：1..31 字节，ASCII 0x20..0x7E，32 B 域内 NUL 之后全 0。
* 短码：**2..4** 字节，仅 `[A-Z0-9]`，32 B 域内 NUL 之后全 0。
* look 表：1215 B，每字节 ∈ 0x00–0x3F ∪ 0xC0–0xFF（= 有符号 7-bit −64..63）。
* 图标：70×35，行 stride 80，u16 `(R<<12)|(G<<8)|(B<<4)|A`，解码后 5600 B。
* 三处 CRC32（都是 **zlib.crc32**）：
  1. `u32@0x18  = crc32(bytes[0:24])`
  2. `u32@0x1e42 = crc32(bytes[0x1cba:0x1e42])`
  3. `u32@0x14756 = crc32(bytes[0x1e46:0x14756])`
* 不要动 u32@0x08/@0x0c（=6）、@0x10（=1215）、@0x14（=83802）、A7NM/A7IC 版本（=2）、
  A7IC 记录数（12）、单条尺寸（6308）、id 公式、以及 0x1c..0x3f 的全 0。

### 5.3 可运行脚本（已交付）

```
work/external/A7CR6-fix/format/
  a7cr6.py           库：parse / build / 表编解码 / F0 编解码 / FNV；自带 round-trip
  parse_a7cr6.py     CLI：打印结构；可选 --icons-out 导出 12 张 PNG；--cpapp 校验 A7L6 头
  encode_a7cr6.py    CLI：--base 原包 + --manifest 覆盖 → 新包；--selftest 逐字节自检
  sample/            导出的 12 个图标 PNG + 示例 manifest + 示例产物
```

命令：

```bash
cd work/external/A7CR6-fix/format
BIN=<SOURCE_SD_PACKAGE>/A7CR6.BIN

# 0) 解析 + 自检（会打印每槽 name/code/fnv/图标号）
python3 a7cr6.py        "$BIN"          # 末尾 "round-trip identical: True"
python3 parse_a7cr6.py  "$BIN" --icons-out icons_out

# 1) 写 manifest（字段全部可选，缺省继承原包）——顺序即槽位，天然保证图/名/表绑定
cat > fix.json <<'JSON'
{"slots":[
  {"slot":1,"name":"Hasselblad X1D II","code":"X1D"},
  {"slot":2,"name":"Kodak 5207 Standard Pro-S","code":"5207"},
  {"slot":3,"name":"LL Teal","code":"TEL","icon_unsel":"icons_out/slot3_TEL_unsel.png","icon_sel":"icons_out/slot3_TEL_sel.png"},
  {"slot":4,"name":"Leica M9 Standard","code":"M9","table":"m9_1215.bin"},
  {"slot":5,"name":"CLASSIC Neg. (GFX100S II)","code":"NC"},
  {"slot":6,"name":"Ricoh Negative","code":"RN"}
]}
JSON

# 2) 生成（自动重算 3 个 CRC、校验全部约束、生成后重新 parse 验证）
python3 encode_a7cr6.py --base "$BIN" --manifest dir/fix.json --out A7CR6.fixed.bin

# 3) 再验一遍
python3 parse_a7cr6.py A7CR6.fixed.bin
```

脚本内部伪代码（与 `a7cr6.build()` 等价）：

```python
out = b"A7CR6\0\0\0" + pack("<5I", 6, 6, 1215, 83802, 0) + bytes(0x18)   # 64 B
out[0x18:0x1c] = pack("<I", crc32(out[0:24]))
out += b"".join(slot.table for slot in slots)                            # 6*1215
a7nm = b"A7NM" + pack("<I",2) + b"".join(n.ljust(32,b"\0") for n in long6 + code6)
out += a7nm + pack("<I", crc32(a7nm))                                   # 396
a7ic = b"A7IC" + pack("<III",2,12,6308)
for k,slot in enumerate(slots):
    for sel in (0,1):
        payload = f0_encode_literal(slot.icon_raw[sel])                 # 必须 = 6308
        a7ic += pack("<5I", id_for(k,sel), 6308, crc32(payload), 0, 0 if not sel else 3)
        a7ic += slot.code.ljust(8,b"\0")
a7ic += b"".join(all payloads)
out += a7ic + pack("<I", crc32(a7ic))                                   # 76052
assert len(out) == 83802
```

### 5.4 装到相机侧会发生什么（供主智能体判断风险）

固件线程按 §3.4 依次写 `/cp/cpapp-b.bin`、42 个 `string_*.uxc` 的 `.stage/.original`、
`image_00_32_IPSX.uxc` 的 `.stage/.original`。这些都是**相机内部路径**，本子代理没有、
也不会去动相机；生成出来的 BIN 只是放到 SD 卡根目录 `X:/A7CR6.BIN`（盘符任意 A–Z）由相机读取。

---

## 6. 已证实 / 未证实（不猜）

### 已证实（有指令或字节级证据）

1. 文件必须 83 802 B；header 五个字段与 0x18 CRC32(前 24 B)、0x1c..0x3f 全 0。§1
2. 6 × 1215 B 的逐字节合法性 = “有符号 7-bit”（0x00–0x3F / 0xC0–0xFF）。§2.1
3. 每槽 FNV-1a-32，6 个 u32 安装时写入 cpapp-b.bin@0x8008。§2.1 / §3.4 / §2.3（实测 6/6 match）
4. 1215 B = 3 平面 × 405 系数（R,G,B；5×9×9），范围 −64..63。§2.2
5. A7NM/A7IC 的 magic、版本、计数、记录尺寸、id 公式、variant 0/3、+12 必须为 0。§3.1/§3.2
6. 三处 CRC32 的位置与覆盖区间（并已用 zlib.crc32 全部复算通过）。§1/§3.1/§3.2
7. 12 个载荷 = F0/LZ 压缩的 70×35、stride 80、u16 `(R<<12|G<<8|B<<4|A)` 图标；
   纯字面量流固定 6308 B。§3.3（解码后再渲染，内容为 1..6 编号 + 短码）
8. 名称/短码的字符集与长度约束。§3.1
9. 槽↔数据是纯位置映射；A7IC 的 id 公式把 12 条固定绑到 6 槽。§4
10. 解析→重编码**逐字节相同**（`a7cr6.py` 自检、`encode_a7cr6.py --selftest` 均 True）。

### 未证实 / 只能标注为“推断”

1. **5×9×9 轴的物理含义**（y 是否是亮度/黑场，c1/c2 是否对应 Cb/Cr 的 9 段）
   —— 固件只查范围；几何来自 `looktool/native.py`，其自身注释声明“像素坐标与响应是
   另行给出的、显式暂定的 ISP 模型”。所以“405 系数 / 3 平面 / 值域”是硬的，
   “轴含义与除以 256 的物理量”是软证据。
2. header 0x08 与 0x0c 的“命名”：固件只断言两者都 == 6，我据位置命名为“表数量 / 名称组数量”，
   无法从模块本身区分。
3. A7IC 记录 +16 的 0/3 语义（我称 variant）：只能证实偶数记录必须 0、奇数记录必须 3，
   与“未选中/选中”一一对应；3 是否是位域无法证实。
4. A7IC 记录 +20 的短码：固件**完全不读**，取值只能从 A7NM 推断（本包一致）。
5. 6 个槽与相机 UI **显示顺序**的关系：格式里顺序 = 槽号，但“槽 1 显示在列表第几位”
   属于相机 UI 逻辑，未证实。
6. `string_*.uxc` / `image_00_32_IPSX.uxc` 的具体插入偏移：固件是在运行时读现有 UXC 再算，
   本报告只证实了路径构造与 12 个记录号（0x6C5.. / 0x8EF+13k），未逐一复算插入点。
7. 本包 12 条载荷都是“纯字面量”，**理论上**格式允许压缩流，但定值 6308 使得只有
   字面量编码能满足；若将来放宽尺寸，压缩流是否被接受未证实。

### 关于“图与名不对应”的可操作判断

格式层面三者顺序独立、互不校验，因此**只要 A7NM 的长名顺序 / A7NM 的短码顺序 /
A7IC 的 12 条图标顺序**任何一个与作者意图错位，相机就会显示“图对不上名”。
用 `encode_a7cr6.py` 以“一个 slot 字典 = 一条完整记录”的方式重建，可以从结构上消除这类错位。
本包实测：`X1D,X1D,5207,5207,TEL,TEL,M9,M9,NC,NC,RN,RN` 与 A7NM 6 长名 / 6 短码顺序一致，
**当前这份 A7CR6.BIN 内部不存在错位**；若要复现“错位”必须来自别的层级（例如
`image_00_32_IPSX.uxc`/`string_*.uxc` 被外部替换、或 cpapp 里 6 槽与 UI 顺序不一致）。

---

## 附录 A：关键指令地址索引（appFw.so）

| 用途 | VA |
|---|---|
| 模块 tag + 头（`A7C2H001A7CRIC01`, u32 0x2e8, u32 0x1da0） | 0x3e902f8–0x3e9030f |
| 线程入口（pthread_create 的启动例程） | 0x3e90310；作为参数在 0x3e9393c–0x3e93950 |
| 拼 `X:/A7CR6.BIN`、A–Z 扫描 | 0x3e903d4–0x3e90438 |
| 读满 0x1475a | 0x3e90440–0x3e904ec |
| magic / 6 / 6 / 1215 / 83802 | 0x3e904f4–0x3e90558 |
| header CRC32 | 0x3e9055c–0x3e905ac |
| 0x1c..0x3f 必须为 0 | 0x3e91604–0x3e91618 |
| 槽字节 7-bit 检查 | 0x3e91634–0x3e9164c |
| 槽 FNV-1a-32（6 个） | 0x3e91650–0x3e91684 |
| A7NM magic / 版本 / CRC | 0x3e91688–0x3e9170c |
| 名称合法性 | 0x3e919b8–0x3e91ae4 |
| A7IC magic / 版本 / 计数 / 尺寸 / CRC | 0x3e91ae8–0x3e91b9c |
| A7IC 目录解析与载荷 CRC | 0x3e91d7c–0x3e91e6c |
| 安装 cpapp-b.bin（0x8008 / 0x8020） | 0x3e9171c–0x3e91850 |
| 读 cpapp-b.bin 现有 A7L6 段并比对 | 0x3e909fc–0x3e90c20 |
| 名称型 UXC 路径构造 | 0x3e93978–0x3e93b00 |
| `image_00_32_IPSX.uxc` 路径构造 | 0x3e93e00–0x3e93f04 |
| 诊断 dump / A7CRIC.LOG | 0x3e905bc–0x3e908a0 |

## 附录 B：固件错误码（失败原因，便于排查自制包）

| 码 | 含义 |
|---|---|
| −0x3d | magic 不是 A7CR6 |
| −0x3e / −0x3f | u32@0x08 / u32@0x0c ≠ 6 |
| −0x40 | u32@0x10 ≠ 1215 |
| −0x41 | u32@0x14 ≠ 文件大小 |
| −0x42 | header CRC32 不符 |
| −0x43 | 0x1c..0x3f 非 0 |
| −0x44 | 槽字节不是有符号 7-bit |
| −0x45 / −0x46 / −0x47 | A7NM magic / 版本 / CRC |
| −0x48 / −0x49 / −0x4a | 长名空或过长 / 非法字符 / 尾部非 0 |
| −0x4b / −0x4c / −0x4d | 短码长度不在 2..4 / 非法字符 / 尾部非 0 |
| −0x50 / −0x51 / −0x52 / −0x53 / −0x54 | A7IC magic / 版本 / 记录数 / 记录尺寸 / 段 CRC |
| −0x55 / −0x56 / −0x57 | 记录 variant / 偶数 id / 奇数 id 不符 |
| −0x58 / −0x59 / −0x5a | 载荷尺寸 ≠ 6308 / +12 ≠ 0 / 载荷 CRC 不符 |

## 附录 C：验证记录

```
$ python3 a7cr6.py A7CR6.BIN | tail -1
round-trip identical: True
$ python3 encode_a7cr6.py --base A7CR6.BIN --selftest
rebuild == input: True
$ python3 parse_a7cr6.py A7CR6.BIN --cpapp cpapp-b.bin
cpapp-b.bin@0x8000: magic=0x364c3741 version=0x00010006
  slot 1..6 stored == fnv(cpapp 0x8020+i*1215)   6/6 match
header hashes describe the slots *in that cpapp image*: True
header crc32=0x28b3980a  a7nm crc32=0x88087d92  a7ic crc32=0xdcf2ca6f
```

cpapp-b.bin 来源（只读）：`work/external/A7CR6-DAT/tar/0700_part_image/dev/nflasha8`
（FAT12，root 目录项 `CPAPP-B BIN`，首簇 138，18 085 024 B，链 1104 簇）。

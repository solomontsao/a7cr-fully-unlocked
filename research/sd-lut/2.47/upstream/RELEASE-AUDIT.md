# A7CR 2.47 发布包独立验收报告

- **任务板**：`task-3`（独立发布验收智能体 release-audit）
- **验收时间**：2026-12-08 21:04–21:10（Asia/Shanghai）
- **验收对象**：`work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT`
- **Base**：`<SOURCE_SD_PACKAGE>/BODYDATA.DAT`
- **方式**：只读离线独立复算。未修改 DAT/输入/既有报告，未连接相机，未使用 build 阶段的 `verify_247.py` 结论（该脚本仅作背景参考，所有关键项均重新独立推导）。
- **最终结论**：**PASS — 可发布（离线结构/内容验收通过）**。刷机前仍需注意：官方 Sony 签名不存在（研究包按设计如此），只能用研究/pin updater 刷入；实机冷启动与 UI 渲染不在本次离线验收范围内。

---

## 0. 验收对象与输入（实测）

| 对象 | 路径 | 大小 (B) | SHA-256 | mtime |
|---|---|---|---:|---:|
| 发布包 DAT | `work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT` | 1,140,252,120 | `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf` | 2026-12-08 21:01:24 |
| base 2.46 | `<SOURCE_SD_PACKAGE>/BODYDATA.DAT` | 1,140,252,120 | `e0681357ae0c76eccb5e5282466f6241132305b5de66e533372f345fbc6b138c` | 2026-12-08 20:35 |
| build 最终产物 | `work/external/A7CR6-fix/final/BODYDATA-A7CR-2.47-Labels.DAT` | 1,140,252,120 | `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf`（与发布包逐字节相同） | 2026-12-08 21:01:24 |

发布包目录内容：`BODYDATA.DAT`、`SHA256SUMS.txt`、`README.md`、`build-report.json`、`verify.private.json`、`icons/{contact_normal,contact_selected,contact_compact}.png`（3 个 PNG 均校验文件头有效）。

> 结论绑定于上述 SHA-256。审计期间发布包 DAT 的 mtime 未变，结束前（21:10）复算 SHA-256 仍为 `4b529b…c1bdf`。若文件被重新生成，本报告结论需重新验收。

---

## 1. 逐项验收结论

| # | 验收项 | 结论 | 摘要 |
|---:|---|---|---|
| 1 | SHA-256 = `4b529b…c1bdf`，大小 1,140,252,120 B | **PASS** | `shasum`(Perl) 与 Python `hashlib` 双实现一致；`stat` 大小一致 |
| 2 | 容器 CRC 有效；版本 2.47；model `0x20030013` | **PASS** | 自写解析器复算 CRC = 存储值 `f7284431`；两个独立读取器均报 version 2.47 / model 0x20030013 / header CRC 有效 |
| 3 | 研究 RSA 签名有效；Sony 签名应 false | **PASS** | 研究签名 3 种实现（PyCryptodome / cryptography / OpenSSL）均 **true**；Sony 签名 3 种实现均 **false**（研究包设计如此，不是缺陷） |
| 4 | 与 base 2.46 的 tar 差异仅 `nflasha15` + `part_image.sum`，其余逐字节相同 | **PASS** | 142 个 tar 成员：0 增/删，0 类型/权限/时间/大小变化，仅 2 个成员内容变化；明文全量字节 diff 违规 0 |
| 5 | 68 个语言 UXC 的 6 个 label ID `0x0200ab2c..ab31` 依次为指定 6 个名称 | **PASS** | 68/68 文件全部匹配；每文件仅这 6 个 ID 的文本改变，其余条目全部不变 |
| 6 | AP hash 仍为 `aeb71d5d…934b` | **PASS** | `/lib/appFw.so` SHA-256 精确匹配且与 base 完全相同 |
| 7 | 无未声明改动 / 缺文件 / 大小异常 | **PASS** | 见第 6 节；全部改变均可被声明内容解释，无新增/缺失/尺寸异常 |

---

## 2. 方法与独立性

- **容器/签名**：自写最小解析器（不 import 项目工具）解析 chunk、CRC、签名区；再与两个独立读取器 `sony-a7cr/tools/sdroute/sdroute.py`、`work/external/05-TOOLS/tools/sony_dat.py` 交叉核对。
- **解密**：分别用 `sdroute` 与 `sony_dat` 两套独立实现解密，比对明文 SHA-256。
- **签名**：PyCryptodome（流式 SHA-256 + PKCS#1 v1.5）与 `cryptography`（Prehashed）两套库，再用 OpenSSL `pkeyutl` 第三次独立验证。
- **内容**：解密后的 1.14 GB 明文做**全量逐字节 diff**，并把每个变化字节约束到“声明允许区域”内（容器头 CRC/版本字段 + 两个声明成员）。
- **nflasha15**：解出 base/release 两个 ext2 镜像，递归枚举 1,158 个目录项，对所有普通文件做 SHA-256 对比；再对 UXC 文本资源用**自写 UXC-v7 解析器**与 `looktool.resources` 交叉解析。
- **图标**：用 `verticaltool.imagebank` 解析 `image_00_32_IPSX.uxc` 全部 7,844 条记录，逐记录对比 payload。
- 所有原始证据 JSON 存于 `work/external/A7CR6-fix/acceptance/tmp/`（见附录 C）。

---

## 3. 第 1–3 项证据

### 3.1 SHA-256 与大小（PASS）

```bash
$ shasum -a 256 work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT
4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf  .../BODYDATA.DAT
$ stat -f %z work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT
1140252120
```

独立解析脚本（Python `hashlib`）复算得到同一 SHA-256 与大小；`work/external/A7CR6-fix/acceptance/tmp/sha256.txt` 同时记录了 base 的 `e0681357…138c`。

### 3.2 容器结构与 CRC（PASS）

| chunk | 偏移 | 大小 |
|---|---:|---:|
| magic `89 55 46 55 0d 0a 1a 0a` | 0 | 8 |
| DATV | 16 | 4 |
| PROV | 28 | 4 |
| UDID | 40 | 140 |
| FDAT | 188 | 1,140,251,920 |
| DEND | 1,140,252,116 | 4 |

- CRC32（覆盖 `[0, DEND头)`）：复算值 `f7284431` = 文件末尾存储值 `f7284431` → **有效**。
- FDAT：`size=1,140,251,920`，`body=1,140,251,648 = 1,024 B × 1,113,527`，`IV 16 B + RSA 签名 256 B` 结构正确。
- base 容器 CRC 为 `3a1f07dd`（不同属预期：前置字节已变）。
- **DATV / PROV / UDID 三个 chunk 与 base 逐字节相同**（SHA-256 分别 `67abdd72…` / `67abdd72…` / `90a1342a…`）；FDAT 大小、容器总大小与 base 完全相同；**FDAT IV 与 base 完全相同**：`a359817d4ab0e71ed6c4a21b8b40b525`。

FDAT 明文头（两个独立解密器一致）：

| 字段 | 实测值 |
|---|---|
| version | **2.47**（major=2，minor=0x47；base 为 0x46=2.46） |
| model | **0x20030013**（= 537,067,539，ILCE-7CR） |
| region | 0（与 base 相同） |
| header checksum | **有效**（`zlib.crc32(header[12:512])` 与存储值一致） |
| firmware offset / size | 1,253,888 / 1,134,543,360（与 base 相同） |
| 明文总长 | 1,135,797,248 B（= 512 + 1,253,376 fs + 1,134,543,360 firmware，无尾随垃圾） |

### 3.3 RSA 签名（PASS，研究签名有效 / Sony false）

被签名摘要 = `SHA-256(FDAT payload 去掉末尾 256 B 签名)`：
`64ba9f6e52195fb2efa814321c96ef55c597905a00b82ed24b68c99cf35faf6f`

| 验证实现 | 研究公钥 `work/keys/updater-research-pub.pem` | Sony 公钥 `work/rea_ref/sony-original-public.pem` |
|---|---|---|
| PyCryptodome（流式） | **true** | **false** |
| `cryptography`（Prehashed） | **true** | **false** |
| OpenSSL `pkeyutl` CLI | **`Signature Verified Successfully`** | **`Signature Verification Failure`** |

```bash
$ openssl pkeyutl -verify -pubin -inkey sony-a7cr/work/keys/updater-research-pub.pem \
    -sigfile .../tmp/sig.bin -in .../tmp/digest.bin \
    -pkeyopt digest:sha256 -pkeyopt rsa_padding_mode:pkcs1
Signature Verified Successfully

$ openssl pkeyutl -verify -pubin -inkey sony-a7cr/work/rea_ref/sony-original-public.pem \
    -sigfile .../tmp/sig.bin -in .../tmp/digest.bin \
    -pkeyopt digest:sha256 -pkeyopt rsa_padding_mode:pkcs1
Signature Verification Failure
```

所用公钥指纹（SPKI SHA-256）：研究钥 `d23d6969b7706fb04de4e11190367de05747293039ac86b524e12b9d1e48cd5c`，Sony 钥 `be79b3323d7d92dff52175fc6d12825d73cfc68c32e4fcbca5c7d36fc04bdf10`。

**判定**：研究签名有效；Sony 签名不通过。研究包由研究私钥重签、无 Sony 私钥，这是**预期行为而非缺陷**（与 README“官方 Sony 签名不适用（研究包）”一致），但意味着只能经研究/pin updater 刷入。

---

## 4. 第 4 项：与 base 2.46 的差异（PASS）

### 4.1 tar 成员级（全部 142 个成员逐一比对）

- 成员数：base 142 / release 142；**新增 0，缺失 0**。
- 类型/权限/mtime/size 字段变化：**0**。
- 内容变化：**仅 2 个**（与声明完全一致）：

| 成员 | base 大小 | rel 大小 | base SHA-256 | release SHA-256 |
|---|---:|---:|---|---|
| `0700_part_image/dev/nflasha15` | 770,073,600 | 770,073,600 | `ff6eb28f791150dbfc1b9fc0c5389e3b966ae1ad5705ea49a019fe8f0a32106a` | `573ae71a5e62f41b747f752013c686bc31d8f84f7734b6477511880adf5fa899` |
| `0701_part_image_sum/part_image.sum` | 454 | 454 | `1bfa231c2418da46134c5d8eda169cb64a50a72f04c0c5b34d09fd65d17b4566` | `06133593d34729cae98b28f1b1dba7470eb4953c70da79eaf6204acdaf428b54` |

其余 140 个成员（`nflasha3/5/7/8`、`0100/0101` 配置、`0110/0111` 备份、`0300/0301` 分区配置、`0630/0631` CA、`0640/0641` darwin、`0650/0651` PMBP、`0750/0751` NOR loader、`0800/0801` appli、`1030/1031` genlock、`1050/1051` I2C 等）**内容 SHA-256 全部与 base 相同**。所有 AP/CP/LUT/配置/备份类数据均落在“未变化”集合内。

### 4.2 明文级全量 diff（更强证明：不存在“声明成员之外的任何字节变化”）

对 release/base 两份 1,135,797,248 B 明文做逐字节比较（8 MB 分块 + numpy 精确定位），结果：

| 允许区域 | 变化字节数 |
|---|---:|
| `0700_part_image/dev/nflasha15` 成员内容 | 30,541 |
| `0701_part_image_sum/part_image.sum` 成员内容 | 7 |
| FDAT 明文头偏移 `{8,9,10,11,32}`（头 CRC 4 B + 版本 minor 1 B） | 5 |
| **允许区域之外的违规字节** | **0** |

- header diff 偏移实测 `[8,9,10,11,32]`，全部在允许集合内：8–11 为头 CRC，32 为 minor（0x46→0x47），major 字节 33 未变、model/region 未变。
- 该检查同时覆盖两个 ext2 文件系统区与整个 firmware tar 区，证明 1.14 GB 明文中除上述区域外**没有任何一个字节被改动**，包括 DEND CRC 之外的所有容器级数据。
- `part_image.sum` 的 7 个变化字节全部是 `nflasha15` 行 crc 字段的十六进制字符。

> 说明：FDAT 密文因为整包重新加密（首块含版本头变化 + AES-CBC 链式），原始容器字节 diff 范围会很大，这是重签/重加密的必然结果，不代表内容变化；因此以**解密后明文**的字节约束作为差异验收依据。

---

## 5. 第 5、6 项：68 个 UXC 标签与 AP

### 5.1 68 个语言 UXC 的 label ID 序列（PASS，68/68）

期望序列（`0x0200ab2c..0x0200ab31` 依次）：

| ID | 期望文本 |
|---|---|
| `0x0200ab2c` | Hasselblad X1D II |
| `0x0200ab2d` | Kodak 5207 Standard Pro-S |
| `0x0200ab2e` | LL Teal |
| `0x0200ab2f` | Leica M9 Standard |
| `0x0200ab30` | CLASSIC Neg. (GFX100S II) |
| `0x0200ab31` | Ricoh Negative |

结果：

- `work/external/A7CR6-fix/.../resources` 清单中的 **68 个语言 UXC 全部存在**，逐文件回读 **68/68 完全匹配**，0 失败。
- **每个文件只有这 6 个 label ID 的文本变化**（差异 ID 集合恰为 `{0x0200ab2c…ab31}`），其余全部文本条目与 base 逐条相同 → 0 个越界条目。
- 自写 UXC-v7 解析器与 `looktool.resources.decode` 交叉核对：68/68 一致，0 失败。
- base 2.46 中同一组 ID 的旧文本在 68 个文件中**完全一致**：
  `['Leica M9', 'Leica M240', 'Ricoh Negative', 'Ricoh Positive', 'Classic Negative', 'Classic Chrome']`
  → 证明升序 ID 顺序即槽位 1–6 顺序，本次替换与新顺序一致（旧 M9/M240/RN/RP/CN/CC → 新全称）。
- 68 个文件每个恰好增加 144 B（`2866` 索引、可达条目 2540 不变；追加 6 条新记录，旧记录保留），总增加 9,792 B；文件大小变化属于资源追加的正常结果，非异常。

### 5.2 AP hash（PASS）

`/lib/appFw.so`（位于 nflasha15 ext2 内）：

- release SHA-256 = `aeb71d5dc1e74bde4396dc086c414d752a407145369a49d9e3cdaa53ae9e934b`，**与要求完全一致**；
- base SHA-256 相同，大小同为 99,960,744 B → **AP 未改动**。

---

## 6. 第 7 项：未声明改动 / 缺文件 / 大小异常核查（PASS）

| 核查项 | 结果 |
|---|---|
| tar 成员增删 | 0 增 / 0 删（142 = 142） |
| tar 成员元数据（type/mode/mtime/size）变化 | 0 |
| 明文全量字节 diff 违规 | **0**（仅声明区域 + 头版本/CRC 共 30,553 字节变化） |
| ext2 目录项增删 | 0 增 / 0 删（base 1,158 = release 1,158） |
| ext2 内容变化文件 | **恰好 69 个** = `image_00_32_IPSX.uxc` + 68 个语言 UXC（全部为声明改动） |
| 未变化文件的 mtime/mode/size 元数据变化 | 0 |
| ext2 一致性 | `fs.audit()` 返回 `problems []`；`bitmap_used = expect_used = 692,189`；空闲块 59,866 → 59,834（Δ32 = 图标 24 块 + 8 个 UXC 跨块，与增长量吻合） |
| `image_00_32_IPSX.uxc` 改动范围 | 9,973,668 → 9,997,516 B（+23,848，与 README 声明一致）；7,844 条记录中**恰好 18 条**声明图标记录变化，无任何额外记录变化 |
| `part_image.sum` | 6 行中仅 `dev/nflasha15` 行变化：crc `529ce65b`→`94da8662`，size 字段 `2de66400` 不变；其余 5 行逐字节相同 |
| `part_image.sum` 自洽性（独立复算 crc32） | nflasha5 `fad8c29f`✓、nflasha15 `94da8662`✓、nflasha8 `8a1d198c`✓、nflasha7 `b51b6c57`✓、nflasha3 `ab023161`✓（crc 与 size 全部与 sum 行一致，含 base 的 `529ce65b` 也自洽） |
| 容器尺寸 | 总大小、FDAT chunk 大小、firmware offset/size、明文总长均与 base 相同，无截断/膨胀 |
| 发布包缺文件 | 无：6 个条目齐全（DAT、SHA256SUMS、README、build-report、verify.private、icons/3 PNG），PNG 文件头有效 |
| 发布包多余文件 | 无（目录清单与声明一致） |
| 发布 DAT 与 build 最终产物 | SHA-256 相同（逐字节一致） |

---

## 7. 发布包自述 vs 实测（一致性交叉核对）

对发布包内 `verify.private.json`、`build-report.json`、`SHA256SUMS.txt`、`README.md` 的每一项声明与实测值逐条比对：**53 项检查全部通过，0 失败**。

| 来源 | 检查数 | 结果 |
|---|---:|---|
| `verify.private.json`（bytes/sha/version/crc/signature/image/icon/68 名称/diff 成员两行的大小与前 16 位 hash） | 13 | 全部一致 |
| `build-report.json`（base_sha/输出 sha/bytes/version/crc/signature/image/n15_sha/n15_sum/ap_sha 等） | 15 | 全部一致 |
| `SHA256SUMS.txt`（格式、hash、文件名） | 2 | 一致 |
| `README.md`（版本、大小、sha、model、签名说明、镜像增长、68 文件、label ID、AP hash、差异成员） | 12 | 一致 |
| 发布包文件集与 PNG | 5 | 一致 |
| 实测自洽项（CRC、签名极性、明文违规 0、69 文件、18 图标窗口、无其他变化） | 6 | 一致 |

其中 `build-report.json` 的 `n15_sum` 行与发布包内 `part_image.sum` 实际行逐字符一致：`0,94da8662,2de66400,000001a4,00000000,000003e8,root,root,-1,-1,dev/nflasha15,`。

---

## 8. 观察、风险与限制（不夸大）

1. **Sony 签名缺失属设计而非缺陷**：本包用研究私钥重签，Sony 公钥验证必然失败；不能用官方 updater 刷入，必须使用研究/pin updater（README 亦如此声明）。
2. **未做实机验证**：本次为离线验收，未连接相机、未刷写、未冷启动；菜单图标/名称的实际 UI 渲染、tab 文本（README 已提示可能仍为 `1ST…6ST`）、多语言实际显示效果均未验证。
3. **审查数据来源**：base 2.46 本身是既有研究版 DAT（其 68 个 UXC 在相同 6 个 ID 上已有上一轮追加的旧标签记录，索引 2866、可达条目 2540）；2.47 采用“追加新记录、保留旧记录”的方式替换，符合“其他资源与文本保持不变”，但这也意味着文件内部保留历史字符串。此项为背景说明，不构成缺陷。
4. **重加密说明**：FDAT 整包重新加密导致密文层面的 diff 范围大，属预期；内容级判断以解密明文为准（已做全量字节约束，违规 0）。
5. **审查边界**：报告结论绑定 SHA-256 `4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf`；若 DAT 被重新生成/替换，需要重新验收。审计期间另一并行任务曾更新过发布目录的 `SHA256SUMS.txt`（21:04），其内容已与最终 DAT 实测 hash 核对一致；DAT 本身 mtime 未变。

---

## 9. 最终结论

**PASS — 本发布包可发布（离线结构/内容验收）。**

- 唯一合法发布物：`work/external/A7CR6-fix/release/A7CR-2.47-Labels-SD/BODYDATA.DAT`
- 发布指纹：`SHA-256 = 4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf`，`1,140,252,120 B`
- 容器 CRC 有效、版本 2.47、model 0x20030013；研究 RSA 签名有效、Sony 签名 false（预期）
- 与 base 2.46 差异严格限定为 `0700_part_image/dev/nflasha15` 与 `0701_part_image_sum/part_image.sum`；其余全部逐字节相同
- 68/68 语言 UXC 的 6 个 label ID 名称正确；AP hash 不变；无未声明改动、缺文件或大小异常

**发布前置条件**：使用研究/pin updater；刷入前保留 2.46 恢复包；刷入后按 README 做冷启动与六槽图标/名称实机确认。

---

## 附录 A：关键命令与输出摘录

```bash
# 1) 容器/CRC/签名（自写独立解析器）
$ sony-a7cr/.venv/bin/python work/external/A7CR6-fix/acceptance/tmp/audit_container.py
{
 "sha256": "4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf",
 "size": 1140252120,
 "crc_ok": true,
 "research_signature": true,
 "sony_signature": false,
 "iv_equal": true
}
chunks: [('DATV', 4), ('PROV', 4), ('UDID', 140), ('FDAT', 1140251920), ('DEND', 4)]
sigs: {"research_pycryptodome": true, "research_cryptography": true,
       "sony_pycryptodome": false, "sony_cryptography": false}

# 2) 解密 + 明文 diff（两套独立解密实现）
$ sony-a7cr/.venv/bin/python work/external/A7CR6-fix/acceptance/tmp/decrypt_and_diff.py
release plain sha256 = 48adea49be070ea6877c2c3587e44de96213084f6fdd857e71f97013f6e47533  (sdroute == sony_dat)
base    plain sha256 = d91c9eb4399b0b4f29aa5968a44d404da03ba16b018e991a3d6470295a3fefc2  (sdroute == sony_dat)
decryptors_agree = true
header: version 2.47, model 0x20030013, region 0, checksum_ok true
header_diff_offsets = [8,9,10,11,32]   (允许集合内)
plaintext_diff.violations = 0

# 3) 内容级（tar/ext2/UXC/AP/sum/发布包声明）
$ sony-a7cr/.venv/bin/python work/external/A7CR6-fix/acceptance/tmp/audit_content.py
ext2 changed: 69 added: [] removed: [] meta: []
uxc files: 68 name_fail: 0 scope_fail: 0 cross_fail: []
ap: aeb71d5dc1e74bde4396dc086c414d75 expected: True unchanged: True
sum: line_count 6, release_crc_matches_sum True, release_size_matches_sum True,
     base_crc_matches_sum True, all_other_lines_identical True
sha256sums: True   final_equals_release: True
tar changed: ['0700_part_image/dev/nflasha15', '0701_part_image_sum/part_image.sum']

# 4) 图标改动范围
$ sony-a7cr/.venv/bin/python work/external/A7CR6-fix/acceptance/tmp/audit_icons.py
image_00: 9,973,668 -> 9,997,516 (+23,848); changed_index_count = 18; unexpected_changed = []

# 5) 全部声明 vs 实测
$ sony-a7cr/.venv/bin/python work/external/A7CR6-fix/acceptance/tmp/audit_claims.py
checks: 53 pass, 0 fail
```

## 附录 B：明文 diff 约束结论

FDAT 明文头部差异仅：头 CRC（偏移 8–11）、version minor（偏移 32）。除此之外：nflasha15 内容 30,541 B、part_image.sum 内容 7 B 变化，**其余 1,135,766,695 B 明文全部相同**（1,135,797,248 − 30,541 − 7 − 5 = 1,135,766,695），违规 0。

## 附录 C：证据文件（只读产物 / 临时）

- `work/external/A7CR6-fix/acceptance/tmp/sha256.txt` — 发布包/base 的 SHA-256 与大小
- `work/external/A7CR6-fix/acceptance/tmp/container_audit.json` — chunk/CRC/签名/IV/chunk 对比
- `work/external/A7CR6-fix/acceptance/tmp/decrypt_report.json` — 明文 SHA、头字段、明文 diff
- `work/external/A7CR6-fix/acceptance/tmp/content_audit.json` — tar/ext2/UXC/AP/sum/发布包声明
- `work/external/A7CR6-fix/acceptance/tmp/icon_audit.json` — image_00 的 18 个图标记录范围
- `work/external/A7CR6-fix/acceptance/tmp/partition_sum_check.json` — 5 个分区 crc32/size 与 sum 行自洽性
- `work/external/A7CR6-fix/acceptance/tmp/claims_check.json` — 53 项声明核对明细
- 审计脚本：`audit_container.py`、`decrypt_and_diff.py`、`audit_content.py`、`audit_icons.py`、`audit_claims.py`（均在 `acceptance/tmp/`，可复跑）
- 大文件临时物：`release.fdat` / `base.fdat` / `release.sony.fdat` / `base.sony.fdat` / `{release,base}-n15.img`（约 6.6 GB，可随时删除）

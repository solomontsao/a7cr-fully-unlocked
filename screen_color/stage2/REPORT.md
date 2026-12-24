# round7/v3/stage2 — V3 AP 写入重建（appFw 不变 + V3 新 UXC；`/usr` ro→rw→ro）

> 2026-12-24 · task-88（R7-V3B）· `v3-driver-builder` · **全离线：未碰相机、未写设备、未改 delivery**
> 只写 `work/screencolor-port/round7/v3/stage2/`；`v2b/stage2/`、`stage2-remount/`、`v3/live/` 只读。
> 上游：`round7/v3/live/out/studio211/uxc/`（V3 新 UXC `fdee59ba…` / `39b84476…`）+ 既有 appFw 候选 `262977cd…`。
> 状态：**离线产物就绪、测试全过；V3 的 AP install 尚未上真机**。真机命令见 **`RUNBOOK-STAGE2.md`**。

---

## 0. 一页结论

| 项 | 值 |
|---|---|
| 做法 | 从 `round7/v2b/stage2/` 复制并 **re-pin 到 V3**：换新 UXC 候选 → 重 derive windows/manifest/ABI → 改路径/文案/测试数字；worker 与 `A7S2M001` ABI 原样沿用 |
| **UXC EN（V3）** | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`，**158,972 B**（stock 158,100 B） |
| **UXC ZH（V3）** | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`，**139,172 B**（stock 138,300 B） |
| appFw | **未变**：stock `10eee311…` → candidate **`262977cd…`**（studio211；golden `205b1297…`）|
| **新 windows（每 variant 相同）** | appFw **14 窗 / 255 B**（与 v2b **逐字节相同**）；UXC EN **3 窗：2 编辑 46 B + append 872 B @ 158,100**（`after_bytes=918`）；UXC ZH **3 窗：2 编辑 46 B + append 872 B @ 138,300**（`after_bytes=918`）|
| **`stage2_driver.py`** | sha256 **`3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f`**（125,448 B） |
| **`stage2_abi.py`** | sha256 **`a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97`**（35,346 B） |
| **`stage2_manifest.json`** | sha256 **`974ffdd173481f4623ca082b07bffe5f2aa80322d86f9ee21c60f2b69aa76191`**（`generated_utc=2026-12-24T01:52:00+00:00`）|
| worker（沿用，未改一个字节） | `a7apwrite.so` `8ee1254f…` 17,056 B；`a7remountprobe.so` `92b5a6c4…` 9,560 B |
| **driver `check`** | **48/48 PASS**；`selftest` **96/96 PASS** |
| **tests** | `tests/run_tests.py` **10/10 步 PASS**（含 `SHA256SUMS -c`）；host_test 50/50、worker host-shim 183/183、probe 34/34、driver mock 92/92、ELF 审计 57/57（write 30 + probe 27）|
| **apply/rollback 往返** | `derive_stage2.py` 内联 assert + `tools/verify_roundtrip.py` **70/70 PASS** |
| SHA | `v3/stage2/SHA256SUMS`（`shasum -a 256 -c` 全 OK）|
| 真机 | **未执行**。命令 / 判读 / 停手见 `RUNBOOK-STAGE2.md`；**AP verify `--expect candidate` 必跑** |

**一句话**：把 UXC 从 V2-B（`c810ec67…`/`611a4b73…`，158,964/139,180 B）换成 **V3**
（`fdee59ba…`/`39b84476…`，158,972/139,172 B），重算得到 3/3/3 窗形（appFw 14 窗不变；UXC 尾部 **872/872 B**），
worker/ABI 不动；`check 48/48`、`selftest 96/96`、`run_tests 10/10`、roundtrip 70/70。

---

## 1. 与 v2b/stage2 的差异（V3 到底改了什么）

### 1.1 改动的文件

| 文件 | 改动 |
|---|---|
| `stage2_abi.py` | `TARGETS["uxc_en"]`：`candidate_sha256` → `fdee59ba…`、`candidate_size` → **158,972**；`TARGETS["uxc_zh"]`：`candidate_sha256` → `39b84476…`、`candidate_size` → **139,172**；ext2 注释同步（EN 158,972 → 仍 156 块；ZH 139,172 → 仍 136 块）；docstring 标 V3。**协议常量/结构体/窗口算法/remount ABI 一字未改** |
| `derive_stage2.py` | 输入目录 → `round7/v3/live/out/studio211/uxc`、CP live 信息 → `v3/live/out/{variant}/`；V3 几何断言（14/255、3 窗、46 B、**872 B @158100 / 872 B @138300**）；`round`/`note`/`notes` 改 V3 新 sha/size；`v3_cp_live` 记录 V3 cpapp + UXC |
| `stage2_driver.py` | 头部说明/usage 改 V3；`STAGE2_TOOL` → `round7/v3/stage2/stage2_driver.py`；`facts.uxc_variable_length` **158100→158972 / 138300→139172**；selftest EN 请求期望 `total_after 918`、`file_size_after 158972`；`round` 标 `round7-v3-stage2`。**逻辑/whitelist/remount 检查全未改** |
| `stage2_manifest.json` | 重新 derive（新 sha/size/windows 计数；`round`/`note`/`notes` 改 V3；`v3_cp_live` 换 V3 `7e6b3763…`/`d5c6cd49…` 与新 UXC sha）|
| `windows/*.json` | 18 个 JSON 全部重新 derive：appFw 6 个与 v2b **逐字节相同**；UXC 12 个换 V3 after 字节 / 新 size（见 §3）|
| `candidates/uxc_en.uxc`、`uxc_zh.uxc` | 复制 V3 输出（`fdee59ba…`/`39b84476…`）|
| `stock/uxc_en.bin`、`uxc_zh.bin` | 仍 stock（`9609ba79…`/`35f7f7ed…`，内容未变）|
| `tests/host_test.c` | 结果 round-trip 的示例数字 → **918**、**158,972**（测试数据，不是逻辑）|
| `tests/test_driver_mock.py` | S2 断言：UXC 尺寸 **158,972 / 139,172**；`uxc_en` `readback_bytes` **918**；文本改 V3 |
| `tests/test_worker_host.py`、`tests/mock_camera.py` | docstring 尺寸注释改 V3（断言由 `A.TARGETS` 驱动，无硬编码）|
| `tests/run_tests.py` | 标题/汇总文字改 v3/stage2（步骤数不变）|
| `tools/verify_roundtrip.py` | 独立读 manifest+windows，对真实 stock/candidate 重放 4 种变换 → 70/70；尾部长度 872/872；输出 `evidence/roundtrip.txt` |
| `tools/make_sha256sums.py` | 只改注释 |
| `README.md` / `REPORT.md` / **`RUNBOOK-STAGE2.md`** | 重写 / 刷新为 V3 |

### 1.2 明确**没改**的

- **worker 二进制/source 逐字节未变**：`a7apwrite.so`、`a7remountprobe.so`、`a7apwrite.c`、`a7apwrite_logic.h`、
  `a7apwrite_remount.h`、`a7remountprobe.c`、`build_a7apwrite.py`、`a7ap_sha256.h`、`layout.json`、`layout_probe.json`
  → `cmp` 与 `v2b/stage2` 全 **SAME**。`A7S2R001` 256 B 结果 / `A7S2M001` 896 B remount 报告 ABI 未动。
- **appFw**：stock/candidate 未变；14 窗 / 255 B 的偏移与字节未变（`windows/*appfw*.json` 逐字节相同）。
- 白名单、`/tmp/jiritsu` 11 条 exact path、remount 流程（rw→写→ro）、verify/rollback 逻辑、`s2-*` JSON 结构。
- 未写：`/cp`、`live_state`、NOR、nflasha1、`/setting`（drivers 的白名单与 v2b 一致）。
- **未复制**（留在 `v2b/stage2/` 作 V2-B 历史证据）：其 `out/`、`build/`、旧 `SHA256SUMS`；本目录的 `out/` 由真机跑时新建
  `v3-ap-install-1/`。

### 1.3 路径深度（容易漏的坑）

本目录在 `work/screencolor-port/round7/v3/stage2`（比 round7 根深 4 层）→ `WS = HERE.parents[4]`：
`stage2_driver.py`、`derive_stage2.py`、`tests/test_driver_mock.py`、`tests/test_worker_host.py`、`tests/mock_camera.py`
（driver 里 `WS` 用于 `ORCH_DIR`/`G0_DIR`/vendor/dump worker/wbi worker 路径）。**没改这个会导致 check 阶段 import 失败 / 找不到 worker。**

---

## 2. V3 输入与 pin

| 目标 | stock sha256（size） | V3 candidate sha256（size） | 来源 |
|---|---|---|---|
| `uxc_en` `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100）| **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（**158,972**）| `round7/v3/live/out/studio211/uxc/string_english_func_j.uxc` |
| `uxc_zh` `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300）| **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（**139,172**）| `round7/v3/live/out/studio211/uxc/string_simplifiedchinese_func_j.uxc` |
| `appfw` `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a`（99,960,744）| `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`（99,960,744，**未变**）| `deliveries/A7CR-屏幕校准工具-20261221/port/live-ap/out/studio211/appFw-menu.so` |

- golden201 variant 的 appFw：stock `6848096a…` → candidate `205b1297…`；UXC 与 studio211 **同** V3 值。
- V3 CP live（供流水线对照，非本目录写入）：`round7/v3/live/out/studio211/cpapp-menu.bin` =
  `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`（golden `d5c6cd49…`）；
  `stage2_manifest.json` 的 `v3_cp_live.*.v3_uxc_sha256` 也写的是上面两个新 UXC sha。
- 与 V2-B 对比：V2-B UXC EN `c810ec67…`/158,964、ZH `611a4b73…`/139,180 → **V3 只换 UXC**（appFw/worker 无关）。

---

## 3. 新窗口表（`derive_stage2.py` 重算；`gap=0` 精确最大差异段）

### 3.1 汇总（studio211；golden201 窗口几何完全相同，只是 appFw stock 不同）

| target | direction | windows | before_bytes | after_bytes | changed_bytes | appended / truncated |
|---|---:|---:|---:|---:|---:|---|
| appfw | install | **14** | 255 | 255 | 255 | 0 / 0（size 99,960,744 不变）|
| appfw | rollback | 14 | 255 | 255 | 255 | 0 / 0 |
| appfw | zero-change | 14 | 255 | 255 | 0 | 0 / 0 |
| **uxc_en** | **install** | **3** | **46** | **918** | **46** | **+872 @ 158,100** → **158,972** |
| uxc_en | rollback | 3 | 918 | 46 | 918 | 0 / −872 |
| uxc_en | zero-change | 2 | 46 | 46 | 0 | 0 / 0 |
| **uxc_zh** | **install** | **3** | **46** | **918** | **46** | **+872 @ 138,300** → **139,172** |
| uxc_zh | rollback | 3 | 918 | 46 | 918 | 0 / −872 |
| uxc_zh | zero-change | 2 | 46 | 46 | 0 | 0 / 0 |

- **V2-B → V3 几何**：前两个编辑窗完全同址同长（`0xefc` 42 B、`0xf2e` 4 B，共 46 B）；append 偏移不变
  （EN `0x26994`=158,100，ZH `0x21c3c`=138,300），**尾长 864→872（EN）、880→872（ZH）**；
  install `after_bytes` 910→**918**（EN）/ 926→**918**（ZH）。zero-change 窗口集 **未变**（同址/同字节，2 窗 46 B）。
- **请求大小**（`stage2_driver.py check` 实算）：install / rollback 均为
  appFw **862 B** + UXC EN **1,140 B** + UXC ZH **1,140 B** = **3,142 B**；zero-change
  862 + 252 + 252 = **1,366 B**。每目标 < `MAX_REQUEST_HOST` 65,517；`window_count` 3/14 ≪ 64；`window_after_bytes` ≤ 918 ≪ 65,536。

### 3.2 UXC 窗口明细（两种 variant 相同）

| target | # | offset（hex）| before_len | after_len | 说明 |
|---|---:|---|---:|---:|---|
| uxc_en | 0 | 3836 (`0xefc`) | 42 | 42 | EN 文案编辑（V3 新文案）|
| uxc_en | 1 | 3886 (`0xf2e`) | 4 | 4 | EN 文案编辑（V3 新文案）|
| uxc_en | 2 | 158100 (`0x26994`) | 0 | **872** | append（新字符串记录）→ 158,972 |
| uxc_zh | 0 | 3836 (`0xefc`) | 42 | 42 | ZH 文案编辑（V3 新文案）|
| uxc_zh | 1 | 3886 (`0xf2e`) | 4 | 4 | ZH 文案编辑（V3 新文案）|
| uxc_zh | 2 | 138300 (`0x21c3c`) | 0 | **872** | append → 139,172 |

- rollback：同 3 窗、before/after 对调（append → before_len 872、after_len 0 的截断窗）。
- zero-change：前 2 窗（46 B，before==after）；不含 append。
- appFw 14 窗偏移（未变）：`0x17b07cc`(2), `0x17b07d0`(4), `0x17b07fc`(18), `0x17b080f`(143),
  `0x17b089f`(10), `0x17b08ac`(2), `0x17b08af`(28), `0x17b08cc`(16), `0x1c11f00`(4), `0x1c11fd4`(8),
  `0x1c120c8`(8), `0x2578868`(4), `0x2b2c5f0`(4), `0x34c6628`(4) —— 255 B。

### 3.3 ext2 块算术（dump inode；1024 B 块）—— V3 与 V2-B 结论相同

| 目标 | stock 数据块 | candidate 数据块 | 需新块？ | i_blocks（sectors）stock→candidate |
|---|---:|---:|---|---|
| appFw（inode 171602）| 97,618 | 97,618 | 否 | 196,006 → 196,006 |
| uxc_en（inode 83866）| 155（12+143）| **156**（158,972 B → ceil=156）| **是（+1）** | 312 → **314** |
| uxc_zh（inode 83647）| 136（12+124）| 136（139,172 B → ceil=136）| 否 | 274 → 274 |

- EN 第 156 块由 `ftruncate()` 在 `/usr` rw 窗口内分配（nflasha15 free 59,908 块；inode group 41 有 6,144 空块）。
  详细风险（ext2 无 journal）沿用 `v2b/stage2/REPORT.md` §7，未变。
- 若 `/usr` 仍 ro（remount 失败）→ worker 报 `status=22 REMOUNT_RW`，**未 open 目标、0 写入**；写后回 ro 失败 → `status=23 REMOUNT_RO`。

### 3.4 往返断言（`derive_stage2.py` 内联 + `tools/verify_roundtrip.py`）

- derive 对每个 variant × target：`apply_windows(stock, install, len(candidate)) == candidate`、
  `apply_windows(candidate, rollback, len(stock)) == stock`、`apply_windows(stock, zero, len(stock)) == stock`、
  `apply_windows(stock, reverse(install), len(stock)) == stock`、reverse(install) 与重新 derive 的 rollback 逐窗一致；
  另有 V3 几何 assert。
- `tools/verify_roundtrip.py` 独立读 manifest + 18 个 window JSON，对真实文件重放：**70/70 PASS**
  （`evidence/roundtrip.txt`）。例：`studio211/uxc_en apply(stock, install) == candidate (sha+size) :: 158972 B fdee59ba797f764c…`。

---

## 4. SHA 台账（关键文件；全量见 `SHA256SUMS`）

| 文件 | sha256 | 备注 |
|---|---|---|
| `stage2_driver.py` | **`3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f`** | V3 重建 |
| `stage2_abi.py` | **`a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97`** | V3 pin |
| `stage2_manifest.json` | **`974ffdd173481f4623ca082b07bffe5f2aa80322d86f9ee21c60f2b69aa76191`** | `manifest.driver.sha256=3251ed…`、`abi_sha256=a85ace…` 自洽 |
| `derive_stage2.py` | `712a0f365230a60f390cdd1038126a3c3909cd421f428d06e1b3522569747728` | 改 V3 输入/几何 |
| `tools/verify_roundtrip.py` | `066b6ea02906e7d85a9f5ecc55b1b9ebe86033806bd3c332c6400e2972efef0a` | 70/70 |
| `a7apwrite.so` | `8ee1254f59cd547d90589deb39d9ad9ccfc9df7be9bd6e1c84f8ccc1546b6415` | 17,056 B（未改）|
| `a7remountprobe.so` | `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d` | 9,560 B（未改）|
| `candidates/uxc_en.uxc` | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d` | 158,972 B |
| `candidates/uxc_zh.uxc` | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f` | 139,172 B |
| `stock/uxc_en.bin` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec` | 158,100 B |
| `stock/uxc_zh.bin` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2` | 138,300 B |
| `windows/studio211-uxc_en-install.json` | `f588c21476eaa2d864a737f32a6e515c9d594e8db7c54258c710ab701d6ef3c2` | V3 |
| `windows/studio211-uxc_zh-install.json` | `bacb2d9f9206f7e0950235cd3198f86b3a794d6675696e721c3139b132a30223` | V3 |
| `windows/studio211-appfw-install.json` | `0b50723d10a1f534cd2293ca0683f0fd5164c4bff79d99f4f2e82b80dc3c6ef9` | = v2b（未变）|

> 提示：`stage2_manifest.json` 内嵌 `driver.sha256` / `abi_sha256` / `worker.sha256` / `probe_worker.sha256`
> 都是**生成时**的实算值。若之后改 driver/abi，必须重跑 `derive_stage2.py` 再重建 `SHA256SUMS`。

---

## 5. 测试与证据（全部离线、可复跑）

| 套件 | 结果 | 证据 |
|---|---|---|
| `tests/run_tests.py` | **10/10 步 PASS**（含 SHA256SUMS -c）| `evidence/run_tests.txt` |
| 1 syntax | OK | `evidence/syntax.txt` |
| 2 `stage2_driver.py selftest` | **96/96 PASS** | `evidence/selftest.{txt,json}` |
| 3 `stage2_driver.py check` | **48/48 PASS** | `evidence/check.{txt,json}` |
| 4 clang host_test（C 逻辑）| **50/50 PASS** | `evidence/host_test.txt` |
| 5 `test_worker_host.py`（真 UXC+100 MB appFw host-shim）| **183/183 PASS** | `evidence/test_worker_host.txt` |
| 6 `test_remount_probe_host.py` | **34/34 PASS** | `evidence/test_remount_probe_host.txt` |
| 7 `test_driver_mock.py`（driver 端到端 mock；含 S2 install→verify→rollback→rbv）| **92/92 PASS** | `evidence/test_driver_mock.txt` |
| 8 `tools/verify_stage2_elf.py`（两 worker ELF/syscall/路径审计）| **57/57 PASS**（write 30 + probe 27）| `evidence/verify_stage2_elf.{txt,json}` |
| 9 `tools/verify_roundtrip.py` | **70/70 PASS** | `evidence/roundtrip.txt` |
| 10 `SHA256SUMS -c` | **全 OK**（见 `evidence/sha256sums_check.txt`）| `evidence/sha256sums_check.txt` |
| derive | 18 window docs + manifest；内联 assert 全过 | `evidence/derive_stage2.txt` |

**V3 相关断言（已在 selftest / mock / worker suite 中）**：
- `stage2_abi.TARGETS`：`uxc_en.candidate_size=158972` / `uxc_zh.candidate_size=139172`；
  candidate shas 为 `fdee59ba…` / `39b84476…`；appFw sha 未变。
- selftest：EN `build_request→parse_request` 往返 `window_count=3, total_before=46, total_after=918, file_size_after=158972`。
- manifest plan 两个 variant × install/rollback/zero-change 共 6 个 plan 均 build 成功；6 个 request 均 ≤ 65,517。
- `test_driver_mock.py` S2（真实 driver 子进程 + mock camera）：install 后 `root shas == candidates`
  （`262977cd…`/`fdee59ba…`/`39b84476…`）；UXC 尺寸 `158,972`/`139,172`；`uxc_en` writes=3、readback_bytes=**918**；
  `i_blocks` `uxc_en 314`（+2 = 1 新块）、`uxc_zh 274`；3 个 `remount` 报告 OK 且 `/usr` 回 ro；
  verify candidate PASS；rollback → stock；rollback-verify → `ROLLED_BACK / stock`；rollback `uxc_en writes=2`、
  `i_blocks` 回 312。
- `test_worker_host.py`：用真实 V3 UXC（158,972/139,172）做 install/rollback/zero-change 与故障回滚（183/183）。
- `host_test.c`：`result round-trip` 以 918/158,972 为例。

**边界**：以上**全部非真机**；未写真机、未拍照、未验证 `remount` 的实际结果（此前 G1-AP/G4 已证该 remount 栈在真机可用；
本轮 worker 未改）。独立 verifier 未做（由 lead 另行安排）。

---

## 6. 真机执行（详见 `RUNBOOK-STAGE2.md`）

衔接 `round7/v3/RUNBOOK.md`：**先完成 CP V3 的 write → 冷启 → verify PASS（§3.1–3.3）**，再进 AP。

1. 离线预检（非 root）：`.../v3/stage2/stage2_driver.py check` → 48/48；`tests/run_tests.py` → 10/10；`shasum -c` 全 OK。
2. **AP install**：`sudo -E .../stage2_driver.py write --plan install --wbi-drop --out .../v3/stage2/out/v3-ap-install-1`
3. **冷启动 #2**（拔 USB → 关机 → 取电池 ≥60 s → 开机 → 接 USB → 确认 MSC 054c:0e86）。
4. **AP verify `--expect candidate`（必跑，G4-redo 曾漏）**：`sudo -E .../stage2_driver.py verify --expect candidate --out .../out/v3-ap-install-1`
5. 菜单测试 → 按 `v3/RUNBOOK.md` §3.7/§4（`色彩模式 8` 基线 → 0 / 1 / 4 / 7 / 9 / 12 / 15 → 8；照片量化）。
6. 回中性 → **AP rollback**：`sudo -E .../stage2_driver.py rollback --wbi-drop --out .../out/v3-ap-install-1`
7. 冷启动 #3 → **AP rollback-verify**：`sudo -E .../stage2_driver.py rollback-verify --out .../out/v3-ap-install-1`
8. 按 `v3/RUNBOOK.md` §3.10–3.12 回滚 CP / 冷启 / CP rollback-verify；最终两边都 `ROLLED_BACK / stock`。

**判读速记**（详表见 RUNBOOK）：
- `write` exit 0：`s2-write.json` status=PASS、三件 after = 候选、`remount` 三个 OK（rw_verified=1 / ro_verified=1）、
  `s2-wbi-drop.json` PASS；`s2-result.json` = `INCOMPLETE / awaiting_cold_boot_verify`（正常）。
- `verify` exit 0：`s2-verify.json` PASS、`readback.targets.*.equal_expected=true`（appFw 99,960,744 B；
  uxc_en **158,972** B / uxc_zh **139,172** B）；`s2-result.json` = **PASS / candidate**。
- `rollback` exit 0：三件 after = stock；`uxc_en writes=2`（truncate 窗不 pwrite）；`remount` OK；`s2-result.json` =
  `INCOMPLETE / awaiting_rollback_cold_boot_verify`。
- `rollback-verify` exit 0：`s2-result.json` = **ROLLED_BACK / stock**，6 步全 PASS。
- **exit != 0 → 停手，不重试**（不 `--force`、不 `--no-readback`）；看 `stop_reason` → 回 lead。

---

## 7. 风险 / 未做（如实）

1. **未上真机**：V3 的 AP install/verify/rollback 结果未知；本轮只离线重建 + 测试。第一步应按 RUNBOOK 做。
2. **ext2 无 journal**（沿用）：`/usr` rw 窗口内（每 target 一次，毫秒–秒级）不要拔线/断电；EN 需分配 1 个新块。
   风险与 `v2b/stage2/REPORT.md` §7 相同（本轮未新增写入目标）。
3. **`/usr` 全分区临时 rw**：remount 会让整个 `/usr` 在窗口内 rw（其它独立挂载不受影响）；沿用既有判断。
4. **不能混用旧目录**：`v2b/stage2/`（V2-B UXC pin）、`stage2-remount/`（V2-A UXC pin）、`round7/stage2/`（更老 P3a pin）
   **都不要用于 V3**；必须用 `v3/stage2/stage2_driver.py`。
5. **`v3/SHA256SUMS`**：由 v3-docs-writer 生成，不含本目录；本目录 `SHA256SUMS` 自洽。
6. **`stage2_manifest.json` 的 `generated_utc`** 每次 derive 会变 → 若重跑 derive，必须重生成 `SHA256SUMS`；
   不要把旧 sums 只更新一半。
7. **`v3_cp_live` 键名**（V2-B 时为 `v2b_cp_live`；仅元数据，无代码消费）；下游若读旧键名需同步。

---

## 8. 复现（完整绝对路径命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2"

# 1) 重新 derive（从 v3/live 的 UXC 与 stock dump；内联 assert apply/rollback 往返）
/usr/local/bin/python3 derive_stage2.py --variant both

# 2) 独立往返重放（70/70）
/usr/local/bin/python3 tools/verify_roundtrip.py

# 3) 离线预检 + 全部测试
/usr/local/bin/python3 stage2_driver.py check
/usr/local/bin/python3 stage2_driver.py selftest
/usr/local/bin/python3 tests/run_tests.py

# 4) 生成 / 校验 SHA256SUMS
/usr/local/bin/python3 tools/make_sha256sums.py
shasum -a 256 -c SHA256SUMS
```

> 说明：`tests/run_tests.py` 在 `SHA256SUMS` 存在时会跑第 10 步 `shasum -c`；首次（无 SHA256SUMS）为 9/9，
> 生成 sums 后再跑即为 **10/10**。`run_tests.py` 会重写 `evidence/`（见 `tools/make_sha256sums.py` 的排除表：
> `build/`、`out/`、`*.log`、`sha256sums_check.txt` 等不入 sums）。

---

## 9. 文件索引

```
round7/v3/stage2/
├── REPORT.md                 ← 本文件
├── RUNBOOK-STAGE2.md         ← 真机 AP install / verify / rollback（完整绝对路径命令 + 判读 + 停手）
├── README.md                 ← 一页速览
├── SHA256SUMS                ← 覆盖本目录全部交付文件（out/ build/ 除外）
├── stage2_driver.py          ← driver（V3 重建；sha 3251ede3…）
├── stage2_abi.py             ← ABI + V3 pin（sha a85acee3…）
├── derive_stage2.py          ← derive windows/manifest（V3；内联 assert）
├── stage2_manifest.json      ← 重新 derive 的 manifest（sha 974ffdd1…）
├── windows/                  ← 18 个窗口 JSON（appFw 6 个 = v2b；UXC 12 个 = V3）
├── candidates/               ← V3 UXC 副本（uxc_en.uxc / uxc_zh.uxc）
├── stock/                    ← stock UXC 副本（未变）
├── a7apwrite.so / a7apwrite.c / a7apwrite_logic.h / a7apwrite_remount.h / build_a7apwrite.py
│                            ← worker（= v2b，未改）
├── a7remountprobe.so / a7remountprobe.c   ← remount 探针（= v2b，未改）
├── tools/{verify_roundtrip.py, make_sha256sums.py, verify_stage2_elf.py}
├── tests/{run_tests.py, test_driver_mock.py, test_worker_host.py,
│          test_remount_probe_host.py, mock_camera.py, host_test.c, host_runner.c,
│          a7ap_host_shim.c, a7ap_host_shim.h}
├── build/                    ← clang host_runner / host_test / stock_cache（可再生；不入 sums）
├── evidence/                 ← 本轮全部测试/derive/roundtrip 证据
└── out/                      ← （真机跑后才会出现：v3-ap-install-1/）
```

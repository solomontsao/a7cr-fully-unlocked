# A7CR 2.50 SD 换 BIN 同步：真机零提交现场取证

**摘要（一句英文，便于贴 issue）**  
On ILCE-7CR running the released `firmware-v2.50` build, replacing root `A7CR6.BIN` with a  
byte-valid BIN whose slot-3 name differs from the pre-synced template produces **zero** committed  
changes across many cold boots: no `.a7cr-sync2.journal` / `.prepare` / `.commit` / `.a7s2-stage` /  
`.a7s2-back` ever appears, `a7cr.sync2.result` is never written, and `/usr/share/app` resources plus  
the `/cp/cpapp-b.bin` window remain byte-identical to the pre-synced template BIN.

- 取证日期：2026-12-09
- 器材：Sony ILCE-7CR，region 0，机身自报固件 **2.50**
- 机身 AP：`/lib/appFw.so` 99,960,744 B，SHA-256 `a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e`  
  （等于 `research/sd-lut/2.50` 发布物身份；`A7CSYN02` / `a7cr.sync2.result` / `A7CRIC04` 标签均在位）
- 读取方式：官方 App 同款服务模式 USB 通道（Jiritsu code 2 挂载服务区、15 选择、17 整文件读），  
  与 `read_backup.Reader` 逐字节等价；全程只读。

## 1. 输入 BIN（多次更换，全部合法）

| 文件               | 格式 |     字节 | SHA-256              | 槽 3 名称                   |
| ---------------- | -- | -----: | -------------------- | ------------------------ |
| 随包模板 BIN         | v7 | 136026 | `56d9be3c…e65b9c3`   | LL Teal                  |
| kinder v7        | v7 | 136026 | `a2dd3262…89e05e1e`  | Leica M10R Std           |
| kinder v6（工具修正版） | v6 |  83802 | `b95efe92…2b7e56`    | Leica M10R Std           |
| **本轮卡上文件**       | v6 |  83802 | `67ac25b4…4c24a1a7d` | **LEICA M10-R STANDARD** |

`67ac25b4…` 这份用随包检查器 `scripts/inspect_sd_lut.py validate` 跑过，9 项检查全过  
（fixed_layout_and_eof / header_crc32 / signed_7_bit_coefficients / names_crc32 /  
name_and_code_constraints / icon_directory_id_bank_variant_size / icon_crc32 / icon_f0_decode /  
icon_code_matches_slot），`ok: true`。

**关键点**：这份 BIN 与出厂预同步内容只有**一处**不同——第 3 槽长名 `LL Teal` → `LEICA M10-R STANDARD`  
（短码 `TEL` → `M10R`），色表整套也不同（见下）。所以只要 worker 跑到逐文件比对，  
`changed` 必然 ≥ 1，必然产生 journal。

## 2. 机身侧取证（同一开机窗口内）

### 2.1 71 个同步目标：全部存在

`COUNT=71` 的完整清单（`runtime/languages.c` 的 68 个 `string_*_{horizontal,vertical}.uxc`

- `image_00_32_IPSX.uxc` + `image_01_32_IPSX.uxc` + `/cp/cpapp-b.bin`）逐个 select+read：
- 存在 **71 / 71**，`/cp/cpapp-b.bin` = 18,085,024 B
- → `read_file(live)` 的 `-140` 已排除

### 2.2 事务痕迹：一个都没有

- `/usr/share/app/.a7cr-sync2.journal` — missing
- `/usr/share/app/.a7cr-sync2.journal.prepare` — missing
- `/usr/share/app/.a7cr-sync2.journal.commit` — missing
- `/usr/share/app/.string_english_horizontal.uxc.a7s2-stage` / `.a7s2-back` — missing
- `/usr/share/app/.a7cr-sync2-cp.stage` / `.a7cr-sync2-cp.back` — missing

### 2.3 诊断文件：始终不存在

- `/tmp/jiritsu` 本身读作 `0x1000000a`（存在、但是目录；"找不到"的码是 `0x10000006`）
- `/tmp/jiritsu/a7cr.sync2.result` — 每次开机都是 missing
- `/tmp/jiritsu/zzz-no-such-file`（对照）— missing

### 2.4 已装内容 = 出厂预同步，零变化

- `string_english_horizontal.uxc` 108,932 B：`A7CNAME2` trailer @0x1a974，original=108700，count=6，  
  六名 = 模板六名（第 3 槽 = `LL Teal`）；**6 个 rid 指针全部正确指向尾部记录**
- `string_simplifiedchinese_horizontal.uxc` 101,140 B：同上（trailer @0x18b04，original=100908）
- `/cp/cpapp-b.bin` @0x8000：头 `41 37 4c 36 06 00 01 00 ee 57 c7 cd 4a 0d d8 12 …`，  
  其后 7290 B 色表 SHA-1 前 16 位 = `e35efa0086f7ef07`
  - 模板 BIN 的 `0x40` 起 7290 B → `e35efa0086f7ef07`（**完全一致**）
  - 本轮卡上 BIN → `c658135ab5cbb790`（不同）
  - kinder 两份 → `47dfa392ddde82d6`（不同）

即：机身资源与 `/usr`、`/cp` 都停在预同步状态，**没有任何一次提交发生过**。

### 2.5 环境旁证

- `/dev/nflasha15` — 存在（0 字节量级的设备节点）
- `/dev/nflasha13` — 存在；`/dev/nflasha14` — missing
- `/etc/fstab` — missing；`/etc/mtab` — 可打开但 0 字节（指向 procfs）
- `/proc/self/mounts`、`/proc/self/mountinfo` — 通过 Jiritsu 读取恒 0 字节  
  （code 17 是整文件读、按 `st_size` 取长度，procfs 结构上不可读）

## 3. 静态核对（离线，不需要相机）

- 两个 hook 调用点 `0x3e958b8` / `0x3e959cc` 的 `BL` 目标均为 **`0x3e90e60`**（注入区），  
  即 hook 确实装进了本机身的 AP，不是"没打补丁"。
- `a7cr_sd_open / read / close` 由机身 AP 自身提供：`0x367f67c / 0x367f6b0 / 0x367f69c`  
  （Sony VFS 按盘符访问，`get_bin` 依次试 `A:`～`Z:`）。
- `once` 标志 `0x8ec7acc` 位于 AP 可写 PT_LOAD 的零填充区。

## 4. 收敛后的故障点

`run()` 的顺序是 `mount_state → recover → get_bin → 逐文件比对`。已知：

1. `recover()`：无 journal，`PREPARE` 也不存在 → 必返 0；
2. 逐文件比对：本 BIN 必产生 ≥1 处差异，必然进入事务；
3. 但事务痕迹与任何变化都不存在。

故只可能是三者之一，且都在固件侧：

- **A. 入口 `a7cr_sync_entry` 从未被执行** —— hook 在位但那段代码没跑到；  
  旁证：`/tmp/jiritsu` 目录存在而结果文件从未出现（若该目录是开机即有的，则等于入口没跑）。  
  可疑点：`once` CAS 依赖 `0x8ec7acc` 开机为 0；若该零填充区在 hook 触发前已被其他数据覆盖，  
  `compare_exchange(0→1)` 每次都会失败并静默返回。
- **B. `mount_state` 返 `-180/-181`** —— 要求 `/proc/self/mounts` 中 `/usr` 恰有一行且  
  `fields[0]=/dev/nflasha15`、`fields[2]=ext2`、选项全在白名单内；此文件结构上无法从 USB 读，未能验证。
- **C. `get_bin` 时刻卡不可见（`-130`）** —— 只在开机时触发一次、不重试；  
  与文档"初次具体触发时机保留真机记录"一致，即时机从未在真机确认。

## 5. 已排除

- `-140`：71 目标齐全
- `-10 / -18 / -20`：BIN 通过 9 项格式校验
- 卡的文件系统：**exFAT 与 FAT32 两种都试过，结果相同**
- "BIN 名字对不上"：卡上文件名、大小写、根目录位置都正确，无尾随字节

## 6. 建议（给固件侧）

1. **把诊断写到一个重启不丢的位置**，例如 `/usr/share/app/.a7cr-sync2.result`（只读流程本来就能读 `/usr`），  
   或 `/cp/`；现在 `/tmp/jiritsu/a7cr.sync2.result` 在开机时目录不存在/不可写的概率很高，字段机型永远拿不到状态码。
2. **入口加一次可见的痕迹**：即使 `once` 已被置位、即使 `mount_state` 失败，也应留下一条状态记录。
3. **触发时机**：开机早期卡可能尚未挂进 VFS；建议在 `get_bin` 返回 `-130` 时延迟重试（例如若干秒后或首次进卡相关路径时），  
   而不是一次失败就永久放弃。
4. **`once` 地址**：`0x8ec7acc` 是否保证开机为零，需要在真机上确认；若该区被复用，需换成受保护的 `.data`。

## 7. 当前可用状态

机身六槽显示的是 2.50 固件里预置的六名  
（Hasselblad X1D II / Kodak 5207 Standard Pro-S / LL Teal / Leica M9 Standard /  
CLASSIC Neg. (GFX100S II) / Ricoh Negative），色表也是随包模板那一套；菜单本身工作正常。  
换卡上 BIN 在这台机身上不产生任何效果，且不会破坏机身资源（每次都是零变化）。

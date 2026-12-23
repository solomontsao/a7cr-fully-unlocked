# A7CR 机内屏幕校色（V2-B）· 使用与上机说明

> 状态：**研究预发布**（2026-12-24）· 仅 **Studio 2.11 build pair**（stock CP `7ae3e710…` / appFw `10eee311…`）· 无签名、无 DAT、不是固件升级
> 配套：[验证记录](SCREEN-COLOR-VALIDATION.zh-CN.md) · [方案与研究](../research/screen-color/README.md) · [screen_color 包索引](../screen_color/README.md) · [数据与读表说明](../research/screen-color/data/README.md)

> [!IMPORTANT]
> **`screen_color/` 是 GitHub 产物快照，不是 clone 后可独立运行的上机工具链。**
> 两个写驱动（`cp-driver/cp_only_driver.py`、`stage2/stage2_driver.py`）与 V2-B 工作树逐字节一致（sha 已钉死），运行期依赖**未随仓库发布**的 `work/live/orch/{protocol,backend,run_dump,g0_read}.py`、`round3/g1/{g1_driver.py,g1write.so,wbi.so}`、`work/live/worker/a7cr-partdump.so`、`repo-a7c2/src/fl23/vendor`（pmca）与工作树里的 stock cpapp（不重分发）。
> **请不要在仓库里执行 `python3 screen_color/cp-driver/... write`（会 ImportError）。**
> 本说明的真机命令全部用**完整工作树路径**（`work/screencolor-port/round7/v2b/...`，与 `v2b/RUNBOOK.md` 的实测命令一致）；仓库 `screen_color/` 只能用于阅读、核对 SHA 与读源码——**所有运行（包括 `live/run_tests.py`、`verify_candidate.py`）都要完整工作树**（它们会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，并读 stock cpapp / nflasha15）。路径对照见 §10。

---

## 0. 这是什么

A7CR **机背 LCD（slot 0）的机内实时校色菜单**：复用 `设置 > ★可访问性 > 屏幕色彩调节` 页面（原本是 Sony 的 Screen Reader 两行），把菜单值经 AP helper / UXC 与 CP live 引擎实时送到后屏的 RGB gain。来源是 Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）的 A7CR 移植，A7CR 侧重新定位了全部锚点。

页面上的可调行（V2-B）：

| 菜单行 | 复用/原名 | 底层键 | 取值 | 本方案用途 |
|---|---|---|---:|---|
| 屏幕色彩调节 开关 | Screen Reader 开关 | `0x7d1` / BK4 `0x02cf0475` | 0/1 | **voice lock：仍恒为「关」，不调色**；不要反复试 |
| **色温 (A-B)** | Screen Reader Speed | `0x7d2` / BK4 `0x02cf0476` | raw 0..6 | 7 档 A–B 白点（暖↔冷） |
| **色彩模式 (0-15)** | Screen Reader Volume | `0x7d3` / BK4 `0x02cf0477` | raw 0..15；`display = 15 − raw` | 16 档 profile（V2-B 为 tint 阶梯） |
| 长按切换 | 另一 Sony 属性 | `0x7d4` / `0x02cf13c5` | — | 与调色无关，保持默认 |

**V2-B 的 16 档是「全 tint 阶梯」**：0 = 固件预设（`BOOT_DEFAULT`，**假设**，见 §9）；1–7 偏绿 G+3.5 → G+0.5；**8 = 原厂直通**（absolute `{}`）；9–15 偏品 M+0.5 → M+3.5。`BOOT_PROFILE_RAW = 7` 使 **state 零 → `color_idx 7` → `display = 15 − 7 = 8` = 原厂直通**（默认中性）。`BOOT_TEMP_RAW = 4`（标准）。

**没有饱和度 / 色相 / gamma / 对比度档**：A7CR 的 Matrix2 不可用（`through=0` → 整屏洋红，round4 六候选证），D1=A 永久停用；V2-B 所有档只走已验的 gain 路径（同一套 `white_point_gains` 数学）。

写入面（只有这些）：

| 目标 | before（stock，必须精确匹配） | after（V2-B 候选） | 本次写入 |
|---|---|---|---|
| `/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`（18,085,024 B） | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** | **10 窗 / 1,241 B**（157 diff runs / 792 B；只含 7 hook 字 + 176 B cave + 1,044 B live_code） |
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a`（99,960,744 B） | **`262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`** | **14 窗 / 255 B** |
| `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100 B） | **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（158,964 B） | 3 窗：46 B 编辑 + 864 B append @158,100 |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300 B） | **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（139,180 B） | 3 窗：46 B 编辑 + 880 B append @138,300 |

**不写**：`live_state` 文件页（`0x4800..0x4840` 必须保持全零）、NOR、`nflasha1`、`/setting`、BK4（`0x7d2/0x7d3` 的声明值只随候选，不写 setting 记录层）。`--wbi-drop` 只让 WBI 镜像失效，使冷启载入新代码。

---

## 1. 当前状态（截至 2026-12-24 记录）

**V2-B 的真机写入 + verify + 菜单测量已按顺序完成；回滚尚未执行**（由机主随后执行）。

| 步骤 | 状态 | 证据（`screen_color/` 内） |
|---|---|---|
| CP V2-B write（`--wbi-drop`）→ 冷启 → **CP verify** | **PASS**（readback = `5822a911…`，`final_state=candidate`） | `cp-driver/out/v2b-cponly-run1/cponly-{write,verify,result}.json` |
| AP install（`--wbi-drop`）→ 冷启 → **AP verify `--expect candidate`** | **PASS**（三件 = 候选，`final_state=candidate`） | `stage2/out/v2b-ap-install-1/s2-{write,verify,result}.json` |
| 菜单测量（滑块页 7 档） | **PASS**：R/G 单调 `d1<d4<d7<d0<d9<d12<d15` | `out/v2b-menu-test-1/{README.md,slider-measurements.json}` |
| 回滚（AP rollback → 冷启 → AP rbv → CP rollback → 冷启 → CP rbv） | **尚未执行** — `cponly-result.json` / `s2-result.json` 的 `verdict=PASS`、`final_state=candidate`、`rollback` 字段为 `null`；**没有 rollback run 记录** | — |

> **如果你接手的是本轮 run**：**截至本记录（2026-12-24）**，相机停在 **candidate** 状态（CP `5822a911…` + AP `262977cd…` + V2-B UXC）；回滚由机主随后执行（先读 `cponly-result.json` / `s2-result.json` 确认：若已是 `ROLLED_BACK / stock` 则无需再回滚）。若仍是 candidate：**不要重新 write**；直接做 §5.8 回中性 → §5.9–5.14 回滚（用**同一个** out 目录 `-run1` / `-ap-install-1`，它们是本次 write/verify 的原始 out）。回滚完成判据：两个 result JSON 都是 `verdict=ROLLED_BACK`、`final_state=stock`，readback = stock 三个 sha。
> **如果你要重新做一轮完整上机**：整段把 out 换成**尚不存在**的新目录名（如 `v2b-cponly-run2`、`v2b-ap-install-2`），同一轮始终共用一个 out；已存在的 out 会被 driver 拒绝（不要 `--force`）。

---

## 2. 兼容性（硬前提）

**只适用于 Studio 2.11 的 build pair**（下述四个 stock 哈希必须精确匹配）：

| 对象 | stock SHA-256 | 大小 |
|---|---|---:|
| `/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | 99,960,744 |
| `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec` | 158,100 |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2` | 138,300 |

- **不要用于 2.70 / 2.53 / 2.01 或其他版本/其他 build pair。** 版本号更大不表示兼容；driver 在写入前逐窗核对 before 字节/整文件 SHA，不符会拒绝（exit 2，不写）。
- 设备身份由 driver 核验：`ILCE-7CR`、唯一的 MSC 接口 `054c:0e86`；写事务进入服务模式 `054c:0336` 后回到正常模式。
- 本方案不改 `nflasha1`/NOR，不碰签名、不做 DAT；它**不是**固件更新。
- **G2 恢复演练仅纸面**（D3=A 书面接受）：没有已验证的 Pico→fastboot 恢复路径；能连 MSC 时用 §5.9–5.14 回滚是唯一已演练的退路。

---

## 3. 两条菜单行

### 3.1 色温 (A-B)：7 档，4 暖 2 冷

| raw（0x7d2） | 菜单 | `temp_ab` | mired | CCT（标称） | gain (R,G,B) | R/G | B/G | 光感 |
|---:|---|---:|---:|---:|---|---:|---:|---|
| 0 | 暖 +4 (A4) | +10.0 | 203.75 | 4908 K | 128, 118, 104 | 1.0847 | 0.8814 | 最暖 |
| 1 | 暖 +3 (A3) | +7.5 | 191.25 | 5229 K | 128, 121, 110 | 1.0579 | 0.9091 | 暖 |
| 2 | 暖 +2 (A2) | +5.0 | 178.75 | 5594 K | 128, 123, 116 | 1.0407 | 0.9431 | 微暖 |
| 3 | 暖 +1 (A1) | +2.5 | 166.25 | 6015 K | 128, 126, 122 | 1.0159 | 0.9683 | 很微暖 |
| **4** | **标准 (0)** | **0.0** | 153.75 | 6504 K | **128, 128, 128** | 1.0000 | 1.0000 | **中性**（默认） |
| 5 | 冷 −1 (B1) | −2.5 | 141.25 | 7080 K | 122, 124, 128 | 0.9839 | 1.0323 | 微冷 |
| 6 | 冷 −2 (B2) | −5.0 | 128.75 | 7767 K | 116, 121, 128 | 0.9587 | 1.0579 | 最冷 |

- 每档 **2.5 `temp_ab` = 12.5 mired**（`MIRED_PER_STEP = 5.0` 是 1 个 `temp_ab` 单位）。4 暖 2 冷来自 Sony 的 7 个原始档位与出厂默认 raw=4=标准，见研究 README。
- 暖：R 保 1.0，G 降、B 降得更多（R/G↑、B/G↓）；冷：B 保 1.0，R 降最多。每档是「最强通道保 1.0、其余压下去」的减光型白点。
- 只拍过 A2/A4/B2（G4-redo 灰板）；A1/A3/B1 是同一公式的预测值。

### 3.2 色彩模式 (0-15)：V2-B 16 档 tint 阶梯

`display = 15 − raw`（菜单显示 0..15 就是 display；`0x7d3` 的 raw 是反序的）。neutral boot（gain 128/128/128、gamma 0）下实际 gain：

| display | 中文 | EN | cfg | gain (R,G,B) | R/G | B/G | Y 比 d8 |
|---:|---|---|---|---|---:|---:|---:|
| 0 | 固件预设 | Firmware Preset | `BOOT_DEFAULT`（假设） | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+3.5 | Tint Green G+3.5 | `tint_gm: −3.5` | 122,128,123 | 0.9531 | 0.9609 | 0.9872 |
| 2 | 偏绿 G+3 | Tint Green G+3 | `tint_gm: −3.0` | 123,128,123 | 0.9609 | 0.9609 | 0.9889 |
| 3 | 偏绿 G+2.5 | Tint Green G+2.5 | `tint_gm: −2.5` | 123,128,124 | 0.9609 | 0.9688 | 0.9894 |
| 4 | 偏绿 G+2 | Tint Green G+2 | `tint_gm: −2.0` | 124,128,125 | 0.9688 | 0.9766 | 0.9917 |
| 5 | 偏绿 G+1.5 | Tint Green G+1.5 | `tint_gm: −1.5` | 125,128,126 | 0.9766 | 0.9844 | 0.9939 |
| 6 | 偏绿 G+1 | Tint Green G+1 | `tint_gm: −1.0` | 126,128,126 | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 | Tint Green G+0.5 | `tint_gm: −0.5` | 127,128,127 | 0.9922 | 0.9922 | 0.9978 |
| **8** | **原厂直通** | **Stock Neutral** | **absolute `{}`** | **128,128,128** | **1.0000** | **1.0000** | **1.0000** |
| 9 | 偏品 M+0.5 | Tint Magenta M+0.5 | `tint_gm: +0.5` | 128,127,128 | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 | Tint Magenta M+1 | `tint_gm: +1.0` | 128,126,128 | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+1.5 | Tint Magenta M+1.5 | `tint_gm: +1.5` | 128,125,128 | 1.0240 | 1.0240 | 0.9832 |
| 12 | 偏品 M+2 | Tint Magenta M+2 | `tint_gm: +2.0` | 128,124,128 | 1.0323 | 1.0323 | 0.9777 |
| 13 | 偏品 M+2.5 | Tint Magenta M+2.5 | `tint_gm: +2.5` | 128,124,127 | 1.0323 | 1.0242 | 0.9771 |
| 14 | 偏品 M+3 | Tint Magenta M+3 | `tint_gm: +3.0` | 128,123,127 | 1.0407 | 1.0325 | 0.9715 |
| 15 | 偏品 M+3.5 | Tint Magenta M+3.5 | `tint_gm: +3.5` | 128,122,127 | 1.0492 | 1.0410 | 0.9659 |

- 32..240 clamp、identity matrix、through=1、无 `FLAG_MAT2`；flags（live magic `0xB0`）：8/0 为 `0xB1`，其余 `0xB9`（`+0x08 gain_en`）。
- **幅度很小**：每档只差 0.5 `tint_gm`（±0.001 Duv）；最大 d15 的 R/G 仅 ×1.049。**必须用照片量化**相对 d8/d0 的 R/G 判读，不能只靠肉眼「有没有明显变色」。两端 d1↔d15 的 R/G 差约 10%，肉眼可辨。
- 8-bit 量化使相邻档偶有同分量（d2/d3 的 R 都 123；d12/d13 的 G 都 124；B/G 在 d12→d13 有 0.8% 回落）。**采样档 d1/d4/d7/d8/d9/d12/d15 的 R/G、B/G 单调**；不要按「每通道严格单调」判读。

### 3.3 组合：profile 28 B → gain × temp

- 每档 profile = 28 B：`rgb_gain_q7[3]`（**R,G,B**；128=1.0）、`flags`（1 B）、`gamma_poly_q10`（`i16×3`；V2-B 全 0）、`matrix2_q8`（`u16×9`；恒等）。
- 最终 config 由 `compute_active_config(boot, temp_idx, color_idx)`：
  1. `display = 15 − (color_idx & 0xf)`；取 `profile[display]` 的 28 B；
  2. **只把前 3 字节 gain** 逐通道乘色温表：`active.gain[i] = clamp((profile.gain[i] * temp.q7[i] + 64) >> 7, 32, 240)`；
  3. flags / gamma / matrix 字节原样保留（V2-B 全 0 / identity / through=1）。
- 所以两条轴独立但相乘：**色温 = 全局白点倍率**，**色彩模式 = 该档 tint**。要「只调 tint」→ 色温放标准 (0)。例：d1 @ 暖+4 = `(122×128+64)>>7, (128×118+64)>>7, (123×104+64)>>7` = `122, 118, 100`；d15 @ 冷−2 = `(128×116+64)>>7, (122×121+64)>>7, (127×128+64)>>7` = `116, 115, 127`（均经 `compute_active_config` 复核）。
- 全 7×16 = 112 格 gains 见 `research/screen-color/data/v2b-grid-7x16.json`；本次表无任何格触 32/240 clamp。
- 色温表由 **boot 的 tone 指数**算出；V2-B 的 boot 是 neutral（tone=1），所以这里没有 gamma 耦合。

### 3.4 state / 默认 / stored setting

`LIVE_STATE` = `0x10C800`，64 B（全零 = boot 态）：

| 偏移 | 含义 | 编码 | 零值解码 |
|---:|---|---|---|
| +5 | temp_idx | `temp_idx ^ 4`（0..6） | 4 → 标准（temp_ab 0） |
| +6 | color_idx | `color_idx ^ 7`（0..15） | 7 → `display = 15 − 7` = **8** → 原厂直通 |
| +7 | dirty | 0 clean / 1 pending / 2 repeated | 0 |
| 其余 | 保留 | 0 | — |

- **默认 state=0 → temp 4 + display 8 = 中性（原厂）**。候选文件里的 state 页仍是 64×0（不烘焙 state）；运行期 state 由 CP 启动清零 + AP stored 值决定。
- AP helper 冷启后会发 **stored `0x7d3`**（和 `0x7d2`）的值覆盖 state → **只有 stored=8 才对应 display 8**。**上机前/拍照前先把 `色彩模式` 设成 8、`色温` 设成 标准 (0)**，之后冷启会保持。
- IPC：AP→CP 走 `0x0164`（`dev=1`）；`value` 高 4 位是 tag：`0xA0|raw` = 色温 → state+5，`0xB0|raw` = 色彩模式 → state+6；比较旧值→不同才置 dirty，LCD active 时 request=1，tick tail 重发；dirty 清掉后才 apply。
- display 0 = 固件预设（`BOOT_DEFAULT`）。**这是假设**（机主未指定 0 的语义，按原「固件预设」保留）；本构建的 boot 是 neutral，所以 **d0 与 d8 逐字节相同**（都是 128/128/128 + gamma 0）。非 neutral boot 时 d0 == boot ≠ d8。

---

## 4. 上机前准备

**需要的环境**（本次实测）：macOS（Apple Silicon）、完整工作树（不是 GitHub clone）、Python 3.9+ 与 `unicorn`/`capstone`（仅离线测试用）、`sudo -E`（进服务模式 / 读 `/dev/cnflasha*` 需要 euid 0）。工作树根本次为：

```text
/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev
```

下面的命令用这个路径（实测原样）；**若你的工作树在别处，把前缀整段替换成你的工作树根**。`--out` 里的 `-run1` / `-ap-install-1` 是本次实际用过的目录（里面已有 write/verify 证据）；**新一轮请改新名**。

### 4.1 离线预检（非 root；先跑，任何 FAIL → 不要开始真机）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" check

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b"
shasum -a 256 -c SHA256SUMS
```

期望（实测数）：

| 检查 | 期望 |
|---|---|
| `cp-driver/run_tests.py` | `unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → `RESULT: PASS` |
| `cp_only_driver.py selftest` | `selftest: 113/113 PASS` |
| `cp_only_driver.py check --candidate …` | `PASS — candidate=live_cp_v2b sha256=5822a911… windows=10 bytes=1241 diff_runs=157 diff_bytes=792` |
| `live/run_tests.py` | `64/64 OK`（anchors 11 + live_engine 22 + tables 17 + contract 14） |
| `stage2_driver.py check` | `[s2] check: 48/48 PASS`（requests 862/1132/1148；whitelist 11） |
| `shasum -a 256 -c SHA256SUMS` | 164 条全 `OK` |
| （可选）`verify_candidate.py --dir …/out/studio211 --rebuild` | 44 checks / 0 failed；golden 同样 44/44 |
| （可选）`stage2_driver.py selftest` / `stage2/tests/run_tests.py` | 96/96 PASS；10/10 步 PASS |

**仓库侧（clone 之后）能做什么**：**只有只读校验**——`shasum -a 256 -c SHA256SUMS`（153 条全 OK）与读源码。`live/` 的 `run_tests.py` / `verify_candidate.py` **同样需要完整工作树**：它们会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，并读 stock cpapp / `nflasha15`；脱离工作树会报 `A7CR workspace root not found above …`。**不要在 clone 里跑它们。**

```bash
cd <repo>/screen_color
shasum -a 256 -c SHA256SUMS          # 153 条全 OK（clone 里唯一可直接跑的检查）
```

参考数（**完整工作树内**）：`live/run_tests.py` 原树 **64/64**（含 golden201）；在完整工作树内从本快照的 `live/` 目录跑时，因本包未收 golden201 候选为 **57 pass + 7 error**（7 个 error 都是 golden201 分支）；`verify_candidate.py --dir out/studio211` 为 **40/40**、`--rebuild` 为 **44/44**。要 64/64 请回 `work/screencolor-port/round7/v2b/live/` 原树。`cp-driver` / `stage2` 的 driver 与 tests、以及 `build_*` 同样不能从 clone 跑（缺工作树依赖）；完整预检请用上面的工作树命令。

---

## 5. 真机操作（完整顺序；逐条照抄）

> 约定：**write / install** 的 `--out` 必须是**尚不存在的新目录**（若已存在 → 停手，不要复用，不要 `--force`）；同一轮的 **verify / rollback / rollback-verify** 必须使用与 write **同一个** out（driver 要从里面读前一步的证据）。
> **绝不加 `--force` / `--no-readback`**。**任何一步 exit != 0 → 停手，不重试**（先看 §7）。
> 写入事务期间（CP write / AP install / 两个 rollback）：**不要拔线、不要断电、不要关机**。
> 下面用本次记录的 out：`...cp-driver/out/v2b-cponly-run1`、`...stage2/out/v2b-ap-install-1`。**重做一轮请改成新名**（如 `v2b-cponly-run2`、`v2b-ap-install-2`）。

### 5.0 一页流程

| # | 动作 | 输出 / 判定 |
|---:|---|---|
| 1 | 离线预检（§4） | 全 PASS |
| 2 | **CP write**（`--wbi-drop`） | after = `5822a911…`；`cponly-result.json` = INCOMPLETE（正常） |
| 3 | **冷启动 #1** | 回 MSC `054c:0e86` |
| 4 | **CP verify** | readback = `5822a911…`；**后屏仍应是 stock 观感**（state=0 → display 8） |
| 5 | **AP install**（`--wbi-drop`） | 三件 = 候选；`s2-result.json` = INCOMPLETE |
| 6 | **冷启动 #2** | 回 MSC `054c:0e86` |
| 7 | **AP verify `--expect candidate`**（必跑，不能省） | `s2-result.json` = PASS / candidate；三件 sha/size 对 |
| 8 | **菜单测量** | `色彩模式 8` + `色温 标准` 基线 → 1 → 4 → 7 → 9 → 12 → 15 → 8；R/G 单调、方向对 |
| 9 | **回中性** | `色彩模式 8`、`色温 标准` → 屏幕回 stock 中性 |
| 10 | **AP rollback**（`--wbi-drop`） | 三件回 stock |
| 11 | **冷启动 #3** | 回 MSC `054c:0e86` |
| 12 | **AP rollback-verify** | `s2-result.json` = **ROLLED_BACK / stock** |
| 13 | **CP rollback**（`--wbi-drop`） | before `5822a911…` → after `7ae3e710…` |
| 14 | **冷启动 #4** | 回 MSC `054c:0e86` |
| 15 | **CP rollback-verify** | `cponly-result.json` = **ROLLED_BACK / stock**；readback = `7ae3e710…` |

### 5.1 CP V2-B write + WBI drop（sudo）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" write \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin" \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1" \
    --wbi-drop
```

期望：exit 0；`cponly-write.json`：`status=PASS`、`stop_reason=OK`、`window_count=10`、`window_bytes=1241`、`flags=0`、`request` 2,770 B；`result.before_sha256=7ae3e710…` → `after_sha256=5822a911…`；`writes=10`、`readback_windows_ok=10`；同会话 readback = `5822a911…`；`cponly-wbi-drop.json` PASS；`cponly-result.json` 应为 `verdict=INCOMPLETE` / `stop_reason=awaiting_cold_boot_verify`（正常）。

**exit != 0 → 停手**（不重复写）；保留 out，回 lead。

### 5.2 冷启动 #1

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认电脑能看到 MSC 054c:0e86（唯一一台）
```

### 5.3 CP verify（只读；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1"
```

期望：exit 0；`cponly-verify.json` `status=PASS`；`readback.sha256 == 5822a911…`、`equal_expected=true`、`equal_stock=false`；`cponly-result.json` `verdict=PASS`、`final_state=candidate`。
**马上看后屏**：此时 AP 还是 stock（菜单未变），state=0 → display 8 → **应保持 stock 观感**（无整屏偏色）。**verify FAIL / 整屏偏色 → 停手，不进入 AP install。**

### 5.4 AP install（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" write --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：exit 0；`s2-write.json` PASS；三件 after = 候选（appFw `262977cd…`、UXC EN `c810ec67…` 158,964 B、UXC ZH `611a4b73…` 139,180 B）；`remount.<t>` 三个 `status=0`（`rw_verified=1`、`ro_verified=1`）；`s2-result.json` = INCOMPLETE（等冷启 verify）。详见 `screen_color/stage2/RUNBOOK-STAGE2.md`。
**FAIL → 停手**（看 `stop_reason`；`/usr` 可能留 rw 时不要继续写）。

### 5.5 冷启动 #2

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.6 AP verify `--expect candidate`（必做；不能跳过）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" verify --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：exit 0；`s2-verify.json` PASS、`expected_state=candidate`；readback：`appfw` `262977cd…` / 99,960,744、`uxc_en` `c810ec67…` / 158,964、`uxc_zh` `611a4b73…` / 139,180，三者 `equal_expected=true`；`s2-result.json` `verdict=PASS`、`final_state=candidate`。
**FAIL → 停手**，不进入菜单测试。

### 5.7 菜单测试

进入：`设置 > ★可访问性 > 屏幕色彩调节`。此时应看到：`屏幕色彩调节`（**始终「关」是预期** —— voice lock，别反复试）、`色温 (A-B)`、`色彩模式 (0-15)`、`长按切换`（与调色无关）。

> ⚠️ **先把 stored setting 归位到 8**：若当前 `色彩模式` 不是 8（历史残留），**先设成 8、`色温` 设成 标准 (0)**；之后冷启会保持。AP helper 冷启后会把 stored 的 `0x7d3` 值发给 CP 覆盖 state → 只有 stored=8 才是 display 8。

1. `色温` = **标准 (0)**；`色彩模式` = **8（原厂直通）** → 按 MENU 回「屏幕色彩调节」**主菜单页**（整屏大灰板）→ 拍 **d8 基线**。
2. 依次设 **d1 → d4 → d7 → d9 → d12 → d15**；**每档按 MENU 回主菜单页**在大灰板前拍 1 张。
3. 最后设回 **`色彩模式` 8 / `色温` 标准** → 拍 **d8b**（回中性确认）。
4. 照片口径：固定 WB/曝光、手机固定不动、同构图、选档后等 ≥2 s；别改缩放/对焦。每张记下「文件名 ↔ 菜单值 ↔ 时间」。
   （**本次实测**的 7 张拍的是**滑块页**，用未填充灰格法——见 §5.7 的实测表与验证记录；不是下面的灰板法。）

**若要按原 RUNBOOK 的主菜单灰板法复测**（本次**未用**；`measure_plate.py` 随 `screen_color/` 提供）：用**新目录**（例 `.../out/v2b-menu-test-2/photo`），**不要**把本次的滑块页照片混进去：

```bash
mkdir -p "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-2/photo"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/measure_plate.py" \
    --dir "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-2/photo" \
    --base "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-2/photo/d8.jpg" \
    --json "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/out/v2b-menu-test-2/plate-measurements.json"
```

**判读（相对 d8 = 原厂直通；neutral boot；见 §6 表）**：看**相对 d8 的 R/G（主）与 B/G（辅）** 比值，不要用整屏均值（被白字/填充格稀释）。

**本次实机实测**（2026-12-23 23:42–23:43 CST，**滑块页**照片，d0 为基线；完整方法/局限见验证记录与 `research/screen-color/data/v2b-menu-test.json`）：

| d | 设定 | 实测 R/G ×d0 | 预测 R/G | 实测 B/G ×d0 | 预测 B/G |
|---:|---|---:|---:|---:|---:|
| 1 | 偏绿 G+3.5 | **0.9451** | 0.953 | 0.9802 | 0.961 |
| 4 | 偏绿 G+2 | **0.9574** | 0.969 | 0.9971 | 0.977 |
| 7 | 偏绿 G+0.5 | **0.9924** | 0.992 | 1.0224 | 0.992 |
| 0 | 固件预设（=d8） | 1.0000 | 1.000 | 1.0000 | 1.000 |
| 9 | 偏品 M+0.5 | **1.0173** | 1.008 | 1.0121 | 1.008 |
| 12 | 偏品 M+2 | **1.0354** | 1.032 | 1.0512 | 1.032 |
| 15 | 偏品 M+3.5 | **1.0431**（整屏去滑块） | 1.049 | 1.0170 | 1.041 |

→ R/G 顺序完全单调（d1<d4<d7<d0<d9<d12<d15）；幅度与预测差 ≤1.2pp；B/G 噪声大（偏差 0.4–3.0pp，d7/d15 与预测方向不符），**不作主判据**。

### 5.8 回中性

菜单里把 `色彩模式` 设回 **8（原厂直通）**、`色温` 设回 **标准 (0)** → 按 MENU 回主菜单页 → 屏幕应回 stock 中性（可拍 **d8b**，与 d8 差 <±3%）。

### 5.9 AP rollback（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：exit 0；`s2-rollback.json` PASS；三件 after 回 stock（appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`，size 99,960,744 / 158,100 / 138,300）；`s2-result.json` = INCOMPLETE / `awaiting_rollback_cold_boot_verify`（正常）。

### 5.10 冷启动 #3

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.11 AP rollback-verify（只读）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2/out/v2b-ap-install-1"
```

期望：exit 0；`s2-rollback-verify.json` PASS；三件 = stock sha/size；`s2-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`**。

### 5.12 CP rollback（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1" \
    --wbi-drop
```

期望：exit 0；`cponly-rollback.json` PASS；`result.before_sha256=5822a911…` → `after_sha256=7ae3e710…`；同会话 readback = stock；`cponly-rollback-wbi-drop.json` PASS。

### 5.13 冷启动 #4

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.14 CP rollback-verify（只读；确认回到 stock）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/cp_only_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver/out/v2b-cponly-run1"
```

期望：exit 0；`cponly-rollback-verify.json` PASS；`readback.sha256 == 7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`；`cponly-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`、`verified_state=stock`**。

> **无论菜单测试结果如何都要回滚**（除非 §7 判「先取证停手」——那也不要让相机停在候选状态；能连 MSC 就先回滚）。

---

## 6. 判读表（V2-B；相对 d8 原厂直通；neutral boot）

| d | 设定 | cfg | gain (R,G,B) | 预测 R/G ×d8 | 预测 B/G ×d8 | 预测 Y ×d8 | 应有观察 |
|---:|---|---|---|---:|---:|---:|---|
| **8** | **原厂直通** | `{}` | 128,128,128 | 1.000 | 1.000 | 1.000 | **基线**（stock 观感） |
| 1 | 偏绿 G+3.5 | `tint_gm: −3.5` | 122,128,123 | **0.953** | **0.961** | 0.987 | 最绿：R、B 都降（R/G ↓4.7%） |
| 4 | 偏绿 G+2 | `tint_gm: −2.0` | 124,128,125 | **0.969** | **0.977** | 0.992 | 仍偏绿（R/G ↓3.1%） |
| 7 | 偏绿 G+0.5 | `tint_gm: −0.5` | 127,128,127 | 0.992 | 0.992 | 0.998 | 很轻的偏绿（R/G ↓0.8%） |
| **9** | 偏品 M+0.5 | `tint_gm: +0.5` | 128,127,128 | 1.008 | 1.008 | 0.994 | 很轻的偏品（G ↓0.8%） |
| 12 | 偏品 M+2 | `tint_gm: +2.0` | 128,124,128 | **1.032** | **1.032** | 0.978 | 明显偏品（G ↓3.1%） |
| 15 | 偏品 M+3.5 | `tint_gm: +3.5` | 128,122,127 | **1.049** | **1.041** | 0.966 | 最品（G ↓4.7%，B/G ↑4.1%） |
| 0 | 固件预设 | `BOOT_DEFAULT` | = boot（neutral → 同 d8） | 1.000 | 1.000 | 1.000 | 中性（与 d8 等价，可选测） |
| d8b | 回中性 | 同 d8 | 128,128,128 | 1.000 | 1.000 | 1.000 | 与 d8 差 <±3% |

**读法（按优先级）**：

1. **单调性**：R/G 相对 d8 应为 `d1 (0.953) < d4 (0.969) < d7 (0.992) < 8 (1.000) < d9 (1.008) < d12 (1.032) < d15 (1.049)`（B/G 同向；d15 的 B/G 1.041 略小于 R/G 1.049）。**方向/顺序对**即说明 16 档 tint 阶梯生效。
2. **幅度**：d1 ≤0.97、d15 ≥1.03 为「符合幅度」；d4 ≤0.985、d12 ≥1.02 亦可参考。照片噪声/白平衡漂移 ±1–2% 属正常；若只在 ±0.5% 内动（含 d1/d15 也不动）→ 视为未生效（§7-B）。
3. **d8 基线**：应 = stock 观感；**d8b** 与 d8 差 <±3% → 回中性成功。
4. **d0**：本构建 boot = neutral，d0 与 d8 视觉相同 → **不算失败**；不要拿 G4-redo 的旧「d0=原厂直通」图对比。
5. **亮度 Y** 预期变化极小（d15 仅 ×0.966）→ **不要用亮度作判据**；只用色度 R/G、B/G。

**总判定**：步骤 1–7、10–15 全 exit 0；`cponly-verify` / `s2-verify` PASS；菜单 8 = 原厂观感；R/G 顺序单调、幅度接近预测、d8b 回中性 → **V2-B PASS**。最后两个 result 必须 **ROLLED_BACK / stock**（V2-B 的 rollback 尚待机主完成，见 §1）。

---

## 7. 停手条件与失败处理

### 7-A 通用停手（任一触发即停，**不重试**）

- 离线预检任何 FAIL；out 目录已存在；`sudo` 不可用 / euid 非 0（driver 拒绝，未碰相机）；SN/身份不符（driver 自动拒绝）。
- 任一步 `exit != 0`：**不要重跑同一条命令**；保留该 `out/` 与 `events.jsonl`；看该步 JSON 的 `stop_reason`；回 lead。
- 后屏出现：**整屏偏色（CP-only 阶段不该有）、黑屏、花屏、不认卡、0D68、0E86 不可达** → 停手；先拍照/记录；能连 MSC 就照 §5.9–5.14 回滚，否则回 lead（G2 仅纸面）。
- AP install 的 remount 失败（`remount_rw_failed` / `remount_ro_failed` / `remount_report_*`）→ 停手；`/usr` 可能留 rw 时**不要继续写**。
- 写入事务期间：不要拔线、不要断电、不要关机。
- **绝不**：`--force`、`--no-readback`、手动改文件、重复发写、自行换 UXC/worker。

### 7-B 如果 V2-B 阶梯「没变化」

1. 先把 `色彩模式` 设回 8、`色温` 标准 → 拍 d8b；2. 仍按 §5.9–5.14 完成 AP + CP 回滚与冷启 rbv（**不要让相机停在候选**）；3. 回 lead 排查（优先级）：stored setting 是否 8；AP/CP 版本是否配套（UXC 是否 `c810ec67…`/`611a4b73…`、CP 是否 `5822a911…`）；CP state 是否 0；0x0164 路由。
4. 不要在本轮换表重打。

### 7-C stop_reason 速查（详见 `screen_color/stage2/RUNBOOK-STAGE2.md` §10 与 `screen_color/cp-driver/README.md`）

退出码：`0` OK · `2` preflight 拒绝（未写）· `3` 协议/传输/主机 IO 中断（结局未知）· `4` 校验不匹配/步骤 FAIL · `130` 中断。

| `stop_reason` | 含义 | 动作 |
|---|---|---|
| `euid_not_root` | 忘了 `sudo -E`（未碰相机） | 停手；用**新** out 前回 lead |
| `out_dir_not_empty` | out 已有旧证据 | 停手；不要 `--force`；回 lead 用新 out |
| `leftover_tmp_jiritsu` | 相机 `/tmp/jiritsu` 有残留（未写） | 停手；不要自行 clean；回 lead |
| `remount_rw_failed` | `/usr` remount rw 失败（EPERM…）；**未 open 目标、0 写入** | 停手；回 lead |
| `remount_ro_failed` | 写完成但回 ro 失败（`/usr` 可能留 rw） | **停手，不继续写**；冷启后再查；回 lead |
| `worker_result_not_ok` | worker 失败（多数已自动回滚） | 停手；看 result/`rollback_status`；回 lead |
| `readback_mismatch` | 同会话/冷启后读回与期望不符 | **停手**；不重写；回 lead |
| `request_staged_mismatch` / `result_missing` / `result_malformed` | 传输/结果问题（未确认写入） | 停手；保留 events；回 lead |
| `prior_write_evidence_missing` | 回滚缺前置证据 | 停手；回 lead |

AP install 部分成功（exit 4，某 target 已 `status=0`）→ 停手，**不要重跑 write**；保留 out 与 events；回 lead。若 lead 决定回滚，用 §5.9 的 `rollback --wbi-drop --out <同一 out>`（driver 会按 `s2-write.json.results` 里 `status=0` 的 target 做 partial rollback）。

---

## 8. 关键哈希速查

| 项 | SHA-256 |
|---|---|
| V2-B studio `cpapp-menu.bin` | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`（18,085,024 B） |
| V2-B golden `cpapp-menu.bin`（不用于本机） | `2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95` |
| CP stock | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| appFw stock / V2-B 候选 | `10eee311…` / `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| UXC EN stock / V2-B | `9609ba79…` / `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`（158,964 B） |
| UXC ZH stock / V2-B | `35f7f7ed…` / `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`（139,180 B） |
| CP 写驱动 `cp_only_driver.py` | `fec1ff2078f5d0f801aec61d4049d6cee8b45528180bbe76349fef97b39fbaa1` |
| stage2 写驱动 `stage2_driver.py` | `9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b` |
| stage2 ABI / manifest | `90aefad3…` / `f70da1a9…` |
| a7apwrite.so / a7remountprobe.so | `8ee1254f…` / `92b5a6c4…` |
| live_code neutral / demo | `2ee6ef3c…400bf` / `788f833d…de600`（1,044 B） |

完整表（含 stock 全文、manifest、源码、已废候选、worker）见 `research/screen-color/data/hashes.json`。

---

## 9. 边界（没验证什么、别声称什么）

- **只适用于 Studio 2.11 build pair**；不要用于 2.70 或任何其他版本/构建。
- **回滚尚未执行**（截至 2026-12-24 记录）：本轮 run 止于 verify + 菜单测量，`final_state=candidate`；回滚步骤见 §5.8–5.14，由机主随后执行。**不要写「已回滚 / ROLLED_BACK」**，除非你亲自确认 result JSON 已变为 `ROLLED_BACK / stock`。
- **G2（Pico→fastboot 恢复演练）仅纸面**（D3=A 书面接受）：没有已验证的恢复路径；除 MSC 回滚外不要假设有救砖手段。
- **EVF 未单独验证**；**录制 / HDMI / 其他输出未验证**。只声称后屏 LCD（slot 0）在菜单里的实时变化。
- **`0x7d1` 开关仍恒关**（voice lock：speech gate + 3 clamp + helper 占位）；「总开关」方案分析已完成（S-A：3 clamp 回 stock + 保 gate + 0x7d1 notify 尾 hook），**未 build、未上机**。
- **display 0 = 固件预设（`BOOT_DEFAULT`）是假设**（机主未指定 0 的语义）；本构建 boot 为 neutral → d0 == d8；若改 boot，只有绝对档（0/8）不变。
- **d8 只在色温 = 标准 (0) 时中性**；选其他色温时 d8 也叠温偏（设计如此）。
- **tint 每档 0.5 的幅度很小**（d7/d9 约 ±0.8%，近照片噪声底）；判读必须靠照片量化相对 d8/d0 的 R/G，不能只看肉眼。
- **无仪器测量**：照片是单张 iPhone JPEG、固定 WB/曝光、屏幕有环境反射；不是分光/色度计。DUT 的色度数值是相对比，不是绝对色度。
- 本次菜单照片是**滑块页**（不是主菜单大灰板），**同 run 没有 d8 照片**、用 d0 当基线；B/G 噪声大；d15 用整屏去滑块法。详见验证记录。
- **离线验证证明的是文件/窗口/哈希/引擎数学正确**，不等于 ISP 对每个字段的解释都被证明；真机菜单测量是验收信号。不要用电脑模型/预览替代机身实测。
- 研究预发布，无签名、无 DAT、不是固件；`/usr` 为 ext2 无 journal、长 UXC 会重分配 1 个块（EN）——写事务期间断电/拔线有风险；G2 仅纸面。
- 若将来启用总开关，`0x7d1=On` 的 Sony 读屏非语音副作用未证；不要宣传「已打开屏幕阅读器」。

---

## 10. repo 路径 ↔ 工作树路径对照

`screen_color/`（GitHub 快照）与本次实测工作树 `work/screencolor-port/round7/v2b/` 的内容对应（两者 sha 一致）：

| repo（`screen_color/`） | 工作树（`work/screencolor-port/round7/v2b/`） | 说明 |
|---|---|---|
| `screen_color/live/out/studio211/cpapp-menu.bin` | `live/out/studio211/cpapp-menu.bin` | V2-B studio 候选（`5822a911…`） |
| `screen_color/live/out/studio211/uxc/*.uxc` | `live/out/studio211/uxc/*.uxc` | V2-B UXC EN/ZH |
| `screen_color/live/{a7cr_live_cp.py,a7cr_sc_common.py,…}` | `live/{…}` | 引擎源码（只读；`run_tests.py` 需完整工作树 + unicorn/capstone；本快照未收 golden201） |
| `screen_color/cp-driver/cp_only_driver.py` | `cp-driver/cp_only_driver.py` | **上机用工作树路径**（有依赖） |
| `screen_color/cp-driver/candidates/live_cp_v2b/windows.json` | `cp-driver/candidates/live_cp_v2b/windows.json` | 10 窗 / 1241 B |
| `screen_color/cp-driver/out/v2b-cponly-run1/` | `cp-driver/out/v2b-cponly-run1/` | 实机 run 证据（write/verify） |
| `screen_color/stage2/stage2_driver.py` | `stage2/stage2_driver.py` | **上机用工作树路径**（有依赖） |
| `screen_color/stage2/out/v2b-ap-install-1/` | `stage2/out/v2b-ap-install-1/` | 实机 run 证据（write/verify） |
| `screen_color/out/v2b-menu-test-1/` | `out/v2b-menu-test-1/` | 菜单测量摘要（无照片） |
| `screen_color/verify/{VERIFY-REPORT.md,verdict.json,MF-RESOLUTION.md}` | `verify/{…}` | 独立交叉验收原件 + lead 的 MF 处理记录 |
| `screen_color/RUNBOOK.md` / `REPORT.md` | `RUNBOOK.md` / `REPORT.md` | 原样构建/上机原件（含绝对路径） |
| `screen_color/measure_plate.py` | `measure_plate.py` | 主菜单灰板测量工具 |
| `research/screen-color/data/*.json` | 工作树无原件 | 本仓库新增的精简数据（`publish/tools/build_data.py` 从 v2b 引擎生成） |

**工作树里还需要的依赖**（不在 repo 快照）：`work/live/orch/{protocol,backend,run_dump,g0_read}.py`、`work/live/worker/a7cr-partdump.so`、`work/screencolor-port/round3/g1/{g1_driver.py,g1write.so,wbi.so}`、`repo-a7c2/src/fl23/vendor`（pmca）、`work/screencolor-port/round2/g0`、stock `work/screencolor-port/cp/cpapp-b.bin`、以及 `stage2/build/stock_cache/appfw.bin`（stage2 测试/重建用，99.9 MB，未随包）。

---

## 11. 相关文件

- [验证记录](SCREEN-COLOR-VALIDATION.zh-CN.md) — 离线数、真机结果、量化表、诚实边界。
- [方案与研究](../research/screen-color/README.md) — 数学、state、D1、7 档 4 暖 2 冷、V2-A→V2-B 取舍、失败史。
- [数据目录](../research/screen-color/data/README.md) — `v2b-table.json`、`v2b-menu-test.json`、`g4-redo-measurements.json`、`hashes.json`、`validation-summary.json` 等。
- [screen_color 包索引](../screen_color/README.md) · [原 RUNBOOK](../screen_color/RUNBOOK.md) · [V2-B 独立验收报告](../screen_color/verify/VERIFY-REPORT.md)

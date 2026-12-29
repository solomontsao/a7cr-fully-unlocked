# V4 交付独立交叉验证报告（V4-G / task-114）

> 独立验收代理 v4-acceptor · 2026-12-29 · 纯离线 · 未碰相机
> 只写 `work/screencolor-port/round7/v4/verify/`；其它目录只读。

## 结论

| 项 | 值 |
|---|---|
| **verdict** | **PASS** |
| 独立检查 | **81/81 PASS**（0 FAIL / 0 WARN） |
| 必改 | 无阻塞项；1 处文档小错（见 §7） |
| 可上机性 | **可上机**（离线全绿 + 前置条件满足后，按 RUNBOOK 1 发；V4 从未上机，所有「通过」为离线测试） |

我独立复算了 V4 的关键事实（不信任各 builder 自测）：S-A 真开关、菜单 `_f` 标签/值、EN/ZH `_f` 候选、appFw 候选/ELF/reloc/窗口、stage2 re-pin/pins、V3 CP 语义、RUNBOOK/README 一致性。全部与交付事实一致。

复算脚本：`verify/recompute.py`（纯 stdlib + capstone/unicorn/pyelftools；只读输入、只写 `verify/evidence/recompute.json`）。证据 JSON：`verify/evidence/recompute.json`。

---

## 1. S-A 真开关（ap-switch）

- 输入 R′ `f7a1f651…`、stock `10eee311…`；`ap_switch.apply_switch(R′)` → **S-A 中间态 sha `e330ec14…`**（与交付冻结一致）。✅
- 直接字节断言（不依赖 `verify_switch`）：speech gate `0x17b07cc` patched（`00008052c0035fd6`）；3 个 0x7d1 setter clamp 复原 stock（`0x1c11f00=f303002a`、`0x2578868=f303012a`、`0x2b2c5f0=610240b9`）；`0x1c11ee0` hook `b 0x17b07fc; nop`；sequence site `0x34c6628` retarget 到 Entry2 `0x17b0844`。✅
- helper 精确 272 B @ `0x17b07fc`，sha `7908a56f…`，≤368 B cave（cave_end `0x17b090c`）。✅
- **独立反汇编 helper**（capstone，从候选字节）：Entry1 对 attr `0x7d1/0x7d2/0x7d3` 走 `bl 0x24d3208`（queue Sony EVF sequence）→ 其它 attr tail-call `b 0x25071b4`（notify）；Entry2 依次 `bl 0x34e9068`（EVF send）、`bl 0x27795ac`（onoff getter）、`bl 0x2779600`（temp getter）、`bl 0x277963c`（profile getter）、两条 `bl 0x34e5a14`（BB send）→ 目标齐全。✅
- V4 候选包含与 S-A 中间态逐字节相同的 gate/clamps/hooks/sequence/helper。✅

## 2. 菜单 `_f` 标签 / 值（从最终候选独立解码）

- V4 候选 `26ca5183…` / 99,960,744 B。✅
- 3 行 title/desc：0x7d1=`_f` 2A/2B、0x7d2=2C/2D、0x7d3=2E/2F；`ui_type` 保持 `0x3f4`（3 行）。✅
- 0x7d1：opt0 关(`0E`, value 1) / opt1 开(`0F`, value 0)，desc=2B，keys 0xbfe/0xbff 不变。✅
- 0x7d2：7 选项 title `_f` 0x30..36、desc 2D、value 0..6 不变。✅
- 0x7d3：**count=15**（16→15）；15 选项 title `_f` 0x37..45、desc 2F、value=14−i（i=0..14）；第 16 项（key 0xc16）value 15 未变、不再被 count 引用。✅
- 所有 option key、row attr(+0x64)、option-list 指针(+0x58) 相对 stock **逐字节不变**。✅
- `_f` 标签引用计数与预期一致（2A:1、2B:3、2C:1、2D:8、2E:1、2F:16、0E:1、0F:1、30..36:1、37..45:1），备用 `0x46` 引用 0。✅
- 值→display→CP tag：c=0→value14→display1(G+6) … c=7→value7→display8(标准) … c=14→value0→display15(M+6)。✅

## 3. UXC `_f` EN/ZH 候选（独立 UXC-v7 解码器）

- stock EN `1474d39e…`(145,660) / ZH `64530df8…`(125,912)；候选 EN **`81887923…`(146,472)** / ZH **`37e982c8…`(126,640)**。✅
- 候选非空条目 2701→**2732**（+31 = 30 必需 + 1 备用 `0x46`）。✅
- **EN 31/31 = lead 给定文案**；**ZH 31/31 = 规范原文**。✅
- **ZH 30 必需 record 字节 == A7C2 combo `_f` 原文**（逐 record 比对）。✅
- 2701 条 stock 条目在 EN/ZH 候选 **文本/指针/offset 均不变**（byte-identical）。✅
- combo 其它 24 条中，仅必需 0E/0F 复用，**其余 22 条保持空槽**（未抄）。✅
- diff 几何 = 3 窗（edit@44 len4 + edit@100 len58 + append@EOF +812/+728）。✅

## 4. appFw ELF / reloc / 窗口 replay

- V4 候选 ELF：ET_DYN / EM_AARCH64；6 PHDR、27 sections；`.rela.dyn` 973,540 条；`.dynamic` 大小与 stock/R′ **逐字节不变**（无新增段/重定位）。✅
- appFw 窗口 replay：install（stock→V4）、rollback（V4→stock）、zero-change（stock→stock）三段均回放得到正确 sha；64 窗 / 697 B。✅
- UXC `_f` 窗口 replay：EN/ZH install（stock→候选）、rollback（候选→stock，含尾部 truncate）均正确；3 窗/3 窗。✅

## 5. V3 CP 语义（`compute_active_config`）

- CP V3 候选 `7e6b3763…`。✅
- **Off=(temp 4, profile 15)** → `compute_active_config(None,4,15) == encode_boot_config(None)` = **display 0 原厂直通（中性）**。✅
- **On 默认=(4,7)** → `compute_active_config(None,4,7) == encode_boot_config(None)` = **display 8（固件默认/中性）**。✅
- **旧 raw 8=(4,8)** → display 7（G+0.5），`!= boot`（**非中性**，证实旧 S-A 设计 profile=8 在 V3 下不是中性）。✅
- `decode_live_state(encode_live_state(4,15))` → display 0；`(4,7)` → display 8。✅

## 6. stage2 re-pin / pins

- worker `a7apwrite.so` sha `bc9a6ccb…`、probe `a7remountprobe.so` `92b5a6c4…`、driver `15eda934…`、abi `1c943093…` 均与 SHA256SUMS/manifest 一致。✅
- 目标仅 `{appfw, uxc_en, uxc_zh}`；**无 func_j target**（abi/driver 中 func_j 仅作 do-not-write/stock 参考）；仅 `studio211`，golden201 不存在。✅
- inode pins 83666/83657、appfw inode 171602；`stage2_abi.py` i_blocks `288→290`（EN）/`248→250`（ZH）/appfw 196006 不变。✅
- 真机 out `stage2/out/v4-ap-install-1` **不存在**；mock out `v4-ap-mock-1`/`v4-ap-mock-zero-1` 存在且含 `MOCK-OFFLINE.md`。✅
- stage2 evidence：`check 67/67`、`selftest 91/91`、`roundtrip 39/39`、`run_tests 10/10` 均与 REPORT 一致。✅

## 7. 文档小错（非阻塞；不改 verdict）

| 位置 | 现状 | 应为 |
|---|---|---|
| `stage2/REPORT.md:22` | `…→bc9a6ccb…，17,056 B 不变` | `…→bc9a6ccb…，17,048 B；较 R′/V3 17,056 B 减 8 B（_f 路径比 func_j 短）` |

实测 `v4/stage2/a7apwrite.so` = **17,048 B**（manifest.json `size:17048`、layout.json、evidence 均一致）；R′/V3 worker 为 17,056 B。REPORT 此句既写错大小又误称「不变」。纯文档瑕疵，不影响部署；RUNBOOK/README 未引用该数字。

## 8. RUNBOOK / README 一致性

- 关键 sha、64 窗/697 B、7 档色温、15 档色调、`_f` 146,472/126,640、真开关/持久化/关时中性/SR 页/回滚、**V4 未上机** 均与实际一致。✅
- RUNBOOK 两条新 out 路径（`v3/cp-driver/out/v3-cponly-v4-run1`、`v4/stage2/out/v4-ap-install-1`）当前均不存在。✅
- CP driver `v3/cp-driver/cp_only_driver.py` 与 CP 候选 `v3/live/out/studio211/cpapp-menu.bin`（7e6b3763…）存在。✅

## 9. 可上机性判断与残留风险

**可上机（有条件）**：离线交付自洽、独立复算全绿；可在满足前置条件（stock 现状核对、仅 Studio 2.11、先 CP V3 再 AP V4、不可跳冷启 verify、rw 窗口勿断电）后，按 `RUNBOOK.md` 真机 1 发，全程回滚到 stock。

**残留风险（如实，均为真机未验证项）**：
1. 菜单 3 行呈现/可点：`ui_type=0x3f4`（R′ 行为）是否被 Finder/Monitor 接受未证；0xb81 备选未启用。
2. S-A 非语音读屏副作用（0x7d1=0 后焦点/音频/导航）。
3. 旧 stored raw 15（RUNBOOK 要求先设标准；helper On 发 15 → display 0 中性）。
4. loader RELACOUNT 逆序、SR stale children[2..4]（R′ 遗留）。
5. `_f` 长描述换行/截断。
6. **V4 从未上机**；所有「通过」均为离线测试。

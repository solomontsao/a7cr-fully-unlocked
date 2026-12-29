# V4 Stage2 — AP 写入 RUNBOOK（appFw `26ca5183…` + `_f` EN/ZH）

> 适用：**Studio 2.11 / studio211 only**；当前相机必须为 **stock**（V3 已于 2026-12-29 回滚）。
> 本文件是 AP 部分权威；总流程/菜单测试/回滚 CP 见 `../RUNBOOK.md`。**未上机**；命令由机主执行。

## 0. 本计划写什么

| 目标 | 路径 | stock → V4 | 窗口 / 请求 |
|---|---|---|---|
| appFw | `/usr/lib/appFw.so` | `10eee311…` → **`26ca5183…`**（99,960,744 B） | 64 窗 / 697 B / 2,546 B |
| UXC EN (`_f`) | `/usr/share/app/string_english_f.uxc` | `1474d39e…` → **`81887923…`**（146,472 B） | 3 窗（62+812 B）/ 1,112 B |
| UXC ZH (`_f`) | `/usr/share/app/string_simplifiedchinese_f.uxc` | `64530df8…` → **`37e982c8…`**（126,640 B） | 3 窗（62+728 B）/ 1,028 B |

- **不写 func_j**：保持 stock（EN `9609ba79…` / ZH `35f7f7ed…`）。若相机上 func_j 不是这两个值 → **停手**，先回滚到 stock（V3/R′ 的 AP rollback）+ 冷启 + verify。
- **不写 CP**：CP 仍 V3 `7e6b3763…`；先按 `../RUNBOOK.md` §2 安装/verify CP V3，再执行本文件。
- worker：`a7apwrite.so` `bc9a6ccb…`（路径 `_f`，已重建）；remount 报告 `/tmp/jiritsu/a7cr.s2.remount` `A7S2M001` 896 B；`A7S2R001` 256 B 结果不变。
- 只支持 Studio 2.11；golden201 不支持。

## 1. 离线预检（非 root；先跑）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2"
/usr/local/bin/python3 stage2_driver.py check        # 67/67 PASS
/usr/local/bin/python3 stage2_driver.py selftest     # 91/91 PASS
/usr/local/bin/python3 tests/run_tests.py            # 10/10 steps PASS
/usr/local/bin/python3 tools/verify_roundtrip.py     # 39/39 PASS
shasum -a 256 -c SHA256SUMS                          # 全 OK
```

确认真机 out 尚未存在：

```bash
test ! -e "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1" && echo "real out dir clear"
```

## 2. 真机 AP install（sudo；`--wbi-drop`）

前置：CP V3 已安装且冷启后 `cponly verify` PASS（`../RUNBOOK.md` §2）。

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" write \
    --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望 exit 0；`s2-write.json` `status=PASS`；`results`：appfw `writes=64 readback_windows_ok=64 readback_bytes=697 after_sha=26ca5183…`；uxc_en `writes=3 readback_bytes=874 after_sha=81887923…`；uxc_zh `writes=3 readback_bytes=790 after_sha=37e982c8…`；`readback.all_ok=true`、`expected_state=candidate`；`s2-wbi-drop.json` PASS；`s2-result.json` 此时 `INCOMPLETE / awaiting_cold_boot_verify`（正常）。

**exit != 0 → 停手**：不重跑 write；保留 out；按 §4 处理（WBI drop 超时只补 `wbi-drop --after-step write`）。

## 3. 冷启动 #2 与 AP verify

手工：拔 USB → 关机 → 取电池 ≥60 s → 装回 → 开机进入正常界面 → 接 USB。

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" verify \
    --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望 exit 0；`s2-verify.json` `status=PASS`、`readback.all_ok=true`；读回 appFw `26ca5183…`（99,960,744）、`_f` EN `81887923…`（146,472）、`_f` ZH `37e982c8…`（126,640）；func_j 未变（`9609ba79…`/`35f7f7ed…`）。→ 进入 `../RUNBOOK.md` §4 菜单测试。

**verify FAIL → 停手，不进入菜单测试**；保留 out；按 §4 回滚。

## 4. 失败处理 / 停手

- **WBI drop 超时**（V2-B 2026-12-24 事故，历史）：若 write/rollback 的 `--wbi-drop` 超时（exit != 0，文件已写但等 `054C:0336` 超时）→ **不要重跑 write/rollback**；只补：
  ```bash
  sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" wbi-drop \
      --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
  ```
  （rollback 后超时则 `--after-step rollback`；以 driver `--help` 为准）；然后冷启 + verify 对应期望。
- **菜单不出现 / 3 行异常 / 崩溃 / 花屏**：立即停手 → 回中性（若可）→ 按 §5 rollback AP → CP rollback；交 lead（先查 ui_type 0x3f4 vs 0xb81、loader RELACOUNT、S-A helper）。
- **屏幕校色「开」后焦点/音频异常**（S-A 非语音读屏副作用）：立即关回并回滚 AP；记录现象。
- **AP verify 失败 / 读回不符**：停手，回滚 AP（同一 out），冷启，rollback-verify；不回滚 CP 直到 AP 回 stock。
- **AP verify 后无法接受继续**：仍须完成 rollback AP → 冷启 → rollback-verify → CP rollback → 冷启 → CP rollback-verify。
- 详细判读/停手表与 CP 回滚见 `../RUNBOOK.md` §5/§6。

## 5. AP rollback / rollback-verify

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" rollback \
    --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

冷启 #3 后：

```bash
sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"
```

期望：rollback `status=PASS`、`readback.all_ok=true`、`expected_state=stock`；appFw 写回 `10eee311…`、`_f` EN 回 `1474d39e…`、`_f` ZH 回 `64530df8…`；`s2-result.json` `ROLLED_BACK / stock`。然后按 `../RUNBOOK.md` §5 回滚 CP V3。

## 6. 关键 sha 速查

| 对象 | sha256 |
|---|---|
| appFw stock / V4 | `10eee311…` / **`26ca5183…`** |
| `_f` EN stock / V4 | `1474d39e…` / **`81887923…`** |
| `_f` ZH stock / V4 | `64530df8…` / **`37e982c8…`** |
| func_j EN / ZH（不动） | `9609ba79…` / `35f7f7ed…` |
| CP V3（配套，非本文件写） | `7e6b3763…` |
| driver / abi / worker / probe | `15eda934…` / `1c943093…` / `bc9a6ccb…` / `92b5a6c4…` |

## 7. 明确未做 / 边界

- 本文件为离线交付；**未触相机、未写真机**。`out/v4-ap-mock-1`、`out/v4-ap-mock-zero-1` 是 **MOCK**（`MOCK-OFFLINE.md`），不能当 V4 真机结果。
- V4 菜单呈现、S-A 真开关/持久化/非语音副作用、旧 stored raw 15、ui_type、loader 等均待真机验证；见 `../appfw/REPORT.md`、`../ap-switch/REPORT.md`、`../menu-edits/REPORT.md`。

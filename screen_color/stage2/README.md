# round7/v4/stage2 — V4 AP 写入（appFw + `_f` EN/ZH；仅 studio211）

> 2026-12-29 · task-112 (V4-E) · lead 接续（原代理因 ACCOUNT_QUOTA 中断）· **离线交付；未碰相机**
> 从 `round7/rprime/stage2` 克隆并 re-pin 到 **V4**：appFw `26ca5183…`（64 窗/697 B）+ **`_f` EN/ZH**（替换 V3 func_j targets）；CP 仍 V3 不动；func_j 保持 stock（不写）。

## 关键产物

| 文件 | 说明 |
|---|---|
| `stage2_driver.py` | V4 AP 驱动（sha `15eda934…`）；`write/verify/rollback/rollback-verify/wbi-drop/...` |
| `stage2_abi.py` | ABI + V4 pin（sha `1c943093…`）；appfw 64 窗/697 B；`_f` EN/ZH inode 83666/83657，i_blocks 288→290 / 248→250 |
| `stage2_manifest.json` | derive 生成（sha 见 `SHA256SUMS`；仅 studio211；含 V3 CP ref） |
| `derive_stage2.py` | 从 stock + V4 候选重新 derive windows/manifest（含最小 gap 合并 105→64 窗）；断言/回放 |
| `candidates/` | `appFw-menu.so`（`26ca5183…`）、`uxc_en.uxc`（`81887923…`，`_f`）、`uxc_zh.uxc`（`37e982c8…`，`_f`） |
| `windows/` | 9 个 JSON：appFw 64 windows/697 B（install/rollback/zero-change identity）；`_f` EN 3 窗（62+812）、ZH 3 窗（62+728）；zero-change 2 窗/62 B |
| `a7apwrite.so` | 重建（路径改为 `_f`；sha `bc9a6ccb…`）；`a7remountprobe.so` 不变（`92b5a6c4…`） |
| `out/v4-ap-mock-1/`、`out/v4-ap-mock-zero-1/` | **离线 MOCK** out（`MOCK-OFFLINE.md`；非真机） |
| `RUNBOOK-STAGE2.md` / `REPORT.md` | AP 真机命令/判读/停手 + 构建报告 |
| `SHA256SUMS` | 覆盖交付文件（`out/`、`build/` 除外） |

## 快速验证（离线，非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/stage2"
/usr/local/bin/python3 stage2_driver.py check        # 67/67 PASS
/usr/local/bin/python3 stage2_driver.py selftest     # 91/91 PASS
/usr/local/bin/python3 tests/run_tests.py            # 10/10 steps PASS
/usr/local/bin/python3 tools/verify_roundtrip.py     # 39/39 PASS
/usr/local/bin/python3 tools/run_mock_offline.py --clean   # OFFLINE/MOCK PASS
shasum -a 256 -c SHA256SUMS                          # 全 OK
```

## 真机（先读 `RUNBOOK-STAGE2.md`；前置 CP V3）

- 仅 **Studio 2.11 / studio211**；golden201 不支持。
- 当前相机应为 **stock**：appFw `10eee311…`、`_f` `1474d39e…`/`64530df8…`、func_j `9609ba79…`/`35f7f7ed…`、CP `7ae3e710…`。先按根 `v4/RUNBOOK.md` 安装/验证 CP V3（`7e6b3763…`）。
- AP install：`.../v4/stage2/stage2_driver.py write --plan install --wbi-drop --out .../v4/stage2/out/v4-ap-install-1`
- 冷启 → `verify --expect candidate` → V4 菜单测试 → `rollback --wbi-drop` → 冷启 → `rollback-verify` → CP rollback。
- **func_j 不写**（保持 stock）；**`_f` 才是 V4 的 UXC**；不要用 V3/R′ 的 driver/out。
- `out/v4-ap-mock-*` 是 MOCK；真机 out `out/v4-ap-install-1` 当前不存在，install 前检查它不存在。

## 边界

- 全离线；未触相机。V4 未上机；菜单呈现、S-A 真开关/非语音副作用、旧 stored raw 15、ui_type、loader 风险见 `../appfw/REPORT.md`、`../ap-switch/REPORT.md`、`../menu-edits/REPORT.md`、根 `../RUNBOOK.md`。

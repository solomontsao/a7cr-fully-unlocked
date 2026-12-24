# round7/v3/stage2 — V3 AP 写入（appFw 不变 + 2 个 V3 UXC）

> 2026-12-24 · task-88（R7-V3B）· `v3-driver-builder` · **离线交付；未碰相机**
> 本目录从 `round7/v2b/stage2/` 复制并 **re-pin 到 V3 UXC**：沿用 remount worker（`/usr` ro→rw→ro），
> 只换两个 UXC 候选并重新 derive windows / manifest / ABI。只写本目录；`v2b/stage2/`、`stage2-remount/`、`v3/live/` 等只读。

## 关键产物

| 文件 | 说明 |
|---|---|
| `stage2_driver.py` | V3 AP driver，sha256 `3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f` |
| `stage2_abi.py` | ABI + V3 pin，sha256 `a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97` |
| `stage2_manifest.json` | 重新 derive（sha `974ffdd1…`）；含 `v3_cp_live`（CP `7e6b3763…`）|
| `derive_stage2.py` | 重新 derive windows/manifest + 内联 apply/rollback assert（V3）|
| `windows/` | 18 个窗口 JSON（appFw 14 窗/255 B；UXC EN 3 窗 46→918；UXC ZH 3 窗 46→918）|
| `candidates/` | V3 UXC 副本：EN `fdee59ba…`（158,972 B）、ZH `39b84476…`（139,172 B）|
| `a7apwrite.so` / `a7remountprobe.so` | 与 v2b 同 worker（未改）：`8ee1254f…` / `92b5a6c4…` |
| `RUNBOOK-STAGE2.md` | **真机 AP install / verify / rollback 完整绝对路径命令 + 判读 + 停手** |
| `REPORT.md` | 主报告：差异、windows 表、sha、tests、风险 |
| `SHA256SUMS` | 覆盖本目录全部交付文件（`out/`、`build/` 除外）|

## 新数字（V3；相对 V2-B）

- UXC EN：`9609ba79…`（158,100）→ **`fdee59ba…`（158,972）**；3 窗 = 2 编辑 46 B + append **872 B @158,100**（V2-B 是 158,964 / 864）。
- UXC ZH：`35f7f7ed…`（138,300）→ **`39b84476…`（139,172）**；3 窗 = 2 编辑 46 B + append **872 B @138,300**（V2-B 是 139,180 / 880）。
- appFw：`10eee311…` → `262977cd…`，**未变**（14 窗 / 255 B；与 v2b 逐字节相同）。
- ext2：EN 155→156 块（i_blocks 312→314，分配 1 新块）；ZH 136 块（i_blocks 274 不变）；appFw 不变。

## 快速开始（离线，非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2"

/usr/local/bin/python3 stage2_driver.py check       # 48/48 PASS
/usr/local/bin/python3 stage2_driver.py selftest    # 96/96 PASS
/usr/local/bin/python3 tests/run_tests.py           # 10/10 步 PASS（含 SHA256SUMS -c）
/usr/local/bin/python3 tools/verify_roundtrip.py    # 70/70 PASS（apply/rollback 往返）
shasum -a 256 -c SHA256SUMS                         # 全 OK
```

## 真机（先读 `RUNBOOK-STAGE2.md`）

- 前置：按 `round7/v3/RUNBOOK.md` §3.1–3.3 先完成 **CP V3** write → 冷启 → verify PASS。
- **AP install**：`sudo -E .../v3/stage2/stage2_driver.py write --plan install --wbi-drop --out .../v3/stage2/out/v3-ap-install-1`
- **冷启** → **AP verify `--expect candidate`（必跑！）** → 菜单测试（`v3/RUNBOOK.md` §3.7/§4）→ 回中性 →
  **AP rollback**（同一 out）→ 冷启 → **AP rollback-verify** → 接 CP rollback。
- **不要用 `round7/stage2-remount/` 或 `v2b/stage2/` 的 driver**（分别 pin V2-A / V2-B UXC）。

## 边界

- 全离线：未写真机、未拍照；真机结果待机主执行。
- `stage2-remount` 的 `/usr` ext2 无 journal 风险不变（rw 窗口内不要断电/拔线）。
- 顶层 `round7/v3/SHA256SUMS` 由 v3-docs-writer 生成、不含本目录；本目录 `SHA256SUMS` 自洽。

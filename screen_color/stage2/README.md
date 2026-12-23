# round7/v2b/stage2 — V2-B AP 写入（appFw 不变 + 2 个 V2-B UXC）

> 2026-12-23 · task-74（R7-X）· `v2b-stage2-builder` · **离线交付；未碰相机**
> 本目录是 `round7/stage2-remount/` 的 **V2-B UXC 重 pin 重建**：沿用 remount worker（`/usr` ro→rw→ro），
> 只换两个 UXC 候选并重新 derive windows / manifest / ABI。只写本目录；`stage2-remount/`、`v2b/live/` 等只读。

## 关键产物

| 文件 | 说明 |
|---|---|
| `stage2_driver.py` | V2-B AP driver，sha256 `9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b` |
| `stage2_abi.py` | ABI + V2-B pin，sha256 `90aefad32fbe85cda17b02731b2ecc6e0a503717f96a25d8b707191bafd30b99` |
| `stage2_manifest.json` | 重新 derive（sha `f70da1a9…`）；含 `v2b_cp_live`（CP `5822a911…`）|
| `derive_stage2.py` | 重新 derive windows/manifest + 内联 apply/rollback assert（V2-B）|
| `windows/` | 18 个窗口 JSON（appFw 14 窗/255 B；UXC EN 3 窗 46→910；UXC ZH 3 窗 46→926）|
| `candidates/` | V2-B UXC 副本：EN `c810ec67…`（158,964 B）、ZH `611a4b73…`（139,180 B）|
| `a7apwrite.so` / `a7remountprobe.so` | 与 stage2-remount 同 worker（未改）：`8ee1254f…` / `92b5a6c4…` |
| `RUNBOOK-STAGE2.md` | **真机 AP install / verify / rollback 完整绝对路径命令 + 判读 + 停手** |
| `REPORT.md` | 主报告：差异、windows 表、sha、tests、风险 |
| `SHA256SUMS` | 覆盖本目录全部交付文件（`out/`、`build/` 除外）|

## 新数字（V2-B）

- UXC EN：`9609ba79…`（158,100）→ **`c810ec67…`（158,964）**；3 窗 = 2 编辑 46 B + append **864 B @158,100**。
- UXC ZH：`35f7f7ed…`（138,300）→ **`611a4b73…`（139,180）**；3 窗 = 2 编辑 46 B + append **880 B @138,300**。
- appFw：`10eee311…` → `262977cd…`，**未变**（14 窗 / 255 B；与 stage2-remount 逐字节相同）。
- ext2：EN 155→156 块（i_blocks 312→314，分配 1 新块）；ZH 136 块（i_blocks 274 不变）；appFw 不变。

## 快速开始（离线，非 root）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/stage2"

/usr/local/bin/python3 stage2_driver.py check       # 48/48 PASS
/usr/local/bin/python3 stage2_driver.py selftest    # 96/96 PASS
/usr/local/bin/python3 tests/run_tests.py           # 10/10 步 PASS（含 SHA256SUMS -c）
/usr/local/bin/python3 tools/verify_roundtrip.py    # 70/70 PASS（apply/rollback 往返）
shasum -a 256 -c SHA256SUMS                         # 全 OK
```

## 真机（先读 `RUNBOOK-STAGE2.md`）

- 前置：按 `round7/v2b/RUNBOOK.md` §3.1–3.3 先完成 **CP V2-B** write → 冷启 → verify PASS。
- **AP install**：`sudo -E .../v2b/stage2/stage2_driver.py write --plan install --wbi-drop --out .../v2b/stage2/out/v2b-ap-install-1`
- **冷启** → **AP verify `--expect candidate`（必跑！）** → 菜单测试（`v2b/RUNBOOK.md` §3.7/§4）→ 回中性 →
  **AP rollback**（同一 out）→ 冷启 → **AP rollback-verify** → 接 CP rollback。
- **不要用 `round7/stage2-remount/stage2_driver.py`**（pin 的是 V2-A UXC）。

## 边界

- 全离线：未写真机、未拍照；真机结果待机主执行。
- `stage2-remount` 的 `/usr` ext2 无 journal 风险不变（rw 窗口内不要断电/拔线）。
- 顶层 `round7/v2b/SHA256SUMS`（v2b-builder 于本目录建立前生成）不含本目录；本目录 `SHA256SUMS` 自洽。

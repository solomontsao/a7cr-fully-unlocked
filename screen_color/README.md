# screen_color — V4 产物快照（round7 V4 GitHub 发布包）

> 这是 A7CR 后屏机内屏幕校色 **V4**（合体版：真开/关 + 7 档色温 + 15 档色调）的产物快照，随仓库发布。
> **状态（2026-12-29）**：真机 CP V3 + AP V4 **write/verify 全 PASS**（01–04）；**机主口头表示人工验收完毕，但无照片/无逐项记录**（owner-reported）；**回滚/恢复 stock 未经本轮证据确认**（只有 01–04 日志，无 05–08，`rollback=null`）。
> **仅 Studio 2.11 build pair**。V4 的 appFw 候选 ~95 MB **不重分发**（只入窗口/manifest/pin 证据）；CP 候选（V3 复用）与 `_f` EN/ZH 候选随包。

## 0. 一句话

V4 = **R′ 菜单搬家 + S-A 真开关 + 合体版 `_f` 文案/15 档命名**：`设置 → 取景器/显示屏`（Finder/Monitor）末尾 3 行变成
**屏幕校色（真开/关）/ 屏幕色温（7 档）/ 屏幕色调（15 档）**，中文文案 = A7C2 合体版原文，英文文案 = V4 补全；CP 仍 V3、不动；`_f` 安装、func_j 保持 stock。

## 1. 关键 sha 速查

| 对象 | stock | V4 候选 |
|---|---|---|
| CP `cpapp-b.bin` | `7ae3e710…` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B，V3 复用） |
| AP `appFw.so` | `10eee311…` | **`26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2`**（99,960,744 B，**不重分发**） |
| `_f` EN (`string_english_f.uxc`) | `1474d39e…`（145,660） | **`818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7`**（146,472） |
| `_f` ZH (`string_simplifiedchinese_f.uxc`) | `64530df8…`（125,912） | **`37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4`**（126,640） |
| func_j EN / ZH（**不写，保持 stock**） | `9609ba79…` / `35f7f7ed…` | — |

- 写驱动：CP `cp_only_driver.py`（V3，`5bcaff10…`）；AP `stage2_driver.py` `15eda934…` + ABI `1c943093…` + worker `bc9a6ccb…`（17,048 B）+ probe `92b5a6c4…`。
- 完整 sha 台账见本目录 `SHA256SUMS`（覆盖本目录全部文件）；数据见 [research/screen-color/data/](../research/screen-color/data/README.md)。

## 2. 目录结构

```text
screen_color/
├── README.md / REPORT.md / RUNBOOK.md / ACCEPTANCE.md / EXPECTED-TABLE.md / SHA256SUMS
├── ap-switch/     V4-A：S-A 真开关（helper 272 B、0x7d1 解锁/hook、Off→(4,15)；Unicorn 26+19）
├── uxc/           V4-B：`_f` EN/ZH 候选（+31 条；EN 81887923… / ZH 37e982c8…；15/15 校验）
├── menu-edits/    V4-C：3 行/选项/值编辑（71 字段/193 B；15 档；ui_type 分析）
├── appfw/         V4-D：完整候选 26ca5183… 的窗口/manifest/pin（**无 95 MB 整文件**；64 窗/697 B）
├── stage2/        V4-E：AP 写驱动（appFw 64 窗 + `_f` EN/ZH）+ 真机 out/v4-ap-install-1
├── cp-driver/     V3 CP 写驱动（复用）+ 真机 out/v3-cponly-v4-run1
├── live/          V3 CP live 引擎（复用）+ out/studio211/cpapp-menu.bin（CP 候选）
├── verify/        V4 独立验收（VERIFY-REPORT.md / verdict.json：81/81 PASS）
├── out/           V4 真机 01–04 日志 + live-ops 脚本 + menu-analysis 工具
└── docs/          菜单测试记录模板 / 机主回报清单
```

## 3. 未随包（大小控制，按 V3 先例）

- **appFw 候选 `26ca5183…`（99,960,744 B）整文件不重分发**：stage2 在机内 stock appFw 上按 **64 窗 / 697 B** 打补丁；候选 sha 钉在 `appfw/manifest.json`、`appfw/windows/studio211-appfw-*.json`、`stage2/stage2_manifest.json`、`stage2/stage2_abi.py`、`stage2/stage2_driver.py` 及真机 `s2-verify.json`。
- `stage2/build/`（含 stock_cache/appfw.bin 99.96 MB、mock ext2 镜像 770 MB×2）、`stage2/candidates/appFw-menu.so`、`menu-edits/intermediate/`、`appfw/candidates/`、`v4-ap-mock-*`、`out/golden201/`、所有 `__pycache__`/`.pyc`/`.DS_Store`、嵌套 `SHA256SUMS` 一律未收。
- `live/out/studio211/uxc/` 下的两个 `func_j` 文件是 **V3 CP live 引擎的 func_j 候选（V3 产物）**，不是 V4 目标；V4 的 `_f` 候选在 `uxc/candidates/` 与 `stage2/candidates/`，func_j 保持 stock 不写。

## 4. clone 后能做什么

```bash
cd <repo>/screen_color
shasum -a 256 -c SHA256SUMS      # 全 OK；clone 里唯一可直接跑的检查
```

**本目录是 GitHub 产物快照，不是 clone 后可独立运行的上机工具链**：两个写驱动与 V4/V3 工作树逐字节一致（sha 已钉死），运行期依赖未随仓库发布的工作树（`work/live/orch/*`、`round3/g1/*`、`work/live/worker/a7cr-partdump.so`、`repo-a7c2/.../vendor`(pmca)、stock `cpapp`/`appFw` 缓存）。真机命令按完整工作树路径执行（见 [docs/SCREEN-COLOR.zh-CN.md](../docs/SCREEN-COLOR.zh-CN.md)）。

## 5. 边界（如实）

- 真机自动证据仅 **01–04**（CP V3 write/verify、AP V4 write/verify 全 PASS）；**05–08 回滚未执行** → 设备记录时 = **V4 candidate、`rollback=null`**；回滚/恢复 stock **未经本轮证据确认**。
- **机主口头表示「已人工验收完毕」，但无照片/逐项记录/量化** → 只能写 **owner-reported acceptance**，**不得写「菜单测试 PASS」或逐项已验证**。
- 3 行菜单是否呈现/可点、真开关生效、持久化、非语音读屏副作用、`_f` 长描述换行 → **全部待真机验证**（V4 的离线 81/81 通过不含这些）。
- 仅 Studio 2.11；EVF/录制/HDMI 未单独验证；G2 恢复仅纸面。

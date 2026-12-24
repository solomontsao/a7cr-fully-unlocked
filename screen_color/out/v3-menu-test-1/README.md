# V3 菜单测试（v3-menu-test-1）— 按机主指示跳过

> 2026-12-24 · 发布快照 task-92 · **最终状态**

- **状态：跳过**。机主 2026-12-24 指示：「先跳过菜单测试（拍照），帮我把 V3 标记为验收完成」。
- 本目录**没有照片**（无 `photo/` 文件、无 `menu-log.md`、无 `plate-measurements.json`）→ **无照片量化、无逐档肉眼记录**。
- **不声称「菜单测试 PASS」**；V3 的 tint 阶梯幅度（d1 R/G ×0.914 … d15 R/G ×1.085）只有离线预测（`../EXPECTED-TABLE.md`），**未经真机量化确认**。
- 已完成的真机步骤：CP V3 write → 冷启 → verify **PASS**；AP V3 install → 冷启 → verify **PASS**；设备记录时 = **V3 candidate、未回滚**。
- 证据：`../cp-driver/out/v3-cponly-run1/`、`../stage2/out/v3-ap-install-1/`、`../ACCEPTANCE.md`。
- 原计划的档位顺序（**未执行**）：d8（基线）→ d0 → d1 → d4 → d7 → d9 → d12 → d15 → d8b；拍照与判读模板见 `../RUNBOOK.md` §4。

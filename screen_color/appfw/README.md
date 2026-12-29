# v4/appfw — V4 完整 appFw 候选（R′ + S-A 真开关 + 合体版 15 档 `_f` 标签）

- 候选：`candidates/studio211/appFw-menu.so` sha **`26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2`**（99,960,744 B）。
- 构成：R′ `f7a1f651…` + S-A（helper 272 B，Off→(4,15)）+ 菜单编辑（71 字段）。
- 相对 stock：105 runs/527 B → 合并为 **64 窗/697 B**（request 2546 B）；windows 在 `windows/`，manifest 在 `manifest.json`。
- 复算/校验：`python3 run_tests.py`（build+verify+S-A 逻辑/Unicorn+menu verify+SHA）。
- 详见 `REPORT.md`；风险：未上机、ui_type/非语音读屏/旧 raw 15/loader。

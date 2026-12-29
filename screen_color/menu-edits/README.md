# v4/menu-edits — V4-C 菜单行/选项编辑方案

- `apply_menu_edits.py`：R′ → 菜单标签/值中间态（可按 `--variant 15|16`、`--ui-type-b81`）；默认主方案 15 档、不改 ui_type。
- `verify_menu_edits.py`：独立校验（503/503 PASS；含 ui_type/raw15/引用/映射）；输出 `evidence/verify.{txt,json}`。
- `edit_plan.json`：机器可读编辑计划（默认方案）；`intermediate/appFw-menu.so`（中间态，未含 S-A）。
- 详见 `REPORT.md`。

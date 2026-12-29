# v4/uxc — V4 合体版 `_f` UXC 标签候选（EN 补全 + ZH 合体版原文）

> task-109 (V4-B) · 2026-12-29 · 纯离线、未碰相机 · 只写本目录
> **30 条必需标签 + 1 条备用**（`0x021C600E/0F`、`0x021C602A..45`、备用 `0x021C6046`）；ZH 30/30 逐字 = A7C2 combo 原文；EN 31/31 = lead 指定文案；只填空槽/尾部追加，不改其它条目。

## 候选

| 语言 | 文件 | 大小 | sha256 | 相对 stock | 窗口 |
|---|---|---:|---|---|---|
| EN | `candidates/uxc_f_en.uxc` | **146,472 B** | `818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7` | +812 B（stock 145,660 B） | 3：edit@44(4) + edit@100(58) + append@145,660(812) |
| ZH | `candidates/uxc_f_zh.uxc` | **126,640 B** | `37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4` | +728 B（stock 125,912 B） | 3：edit@44(4) + edit@100(58) + append@125,912(728) |

- stock：`_f` EN `1474d39e…` / ZH `64530df8…`（与 A7C2 stock `_f` 逐字节相同）；group 227，count 3799，data_base `0x1DC0`。
- 新增 31 条：`0x021C600E` 关/Off、`0x021C600F` 开/On；`0x021C602A/B` 行1标题/描述、`2C/2D` 行2、`2E/2F` 行3；`0x021C6030..36` 色温 7 档；`0x021C6037..45` 色调 15 档；备用 `0x021C6046` 原厂直通 / Stock Neutral（未被引用）。
- **不抄** A7C2 combo 其它 24 条：其中仅 `0x021C600E/0F`（关/开）被本任务列为必需并复用，其余 22 条（`0x021C6001..0D`、`0x021C6010..18`）保持空槽。
- 只改：31 个 index 槽位（62 B）+ 文件尾追加 31 条记录（EN 812 B / ZH 728 B）；其余 2701 条解码后逐字节/逐文本不变，1067 槽仍为 `0xFFFF`。

## 快速复算（绝对路径）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/uxc"

/usr/local/bin/python3 build_uxc_f.py --check       # fresh rebuild == on-disk (CHECK OK)
/usr/local/bin/python3 audit_uxc_f.py --no-write    # independent UXC audit: 67 PASS / 0 FAIL
/usr/local/bin/python3 ext2_hints.py --check        # fresh ext2 hints == on-disk (CHECK OK)
/usr/local/bin/python3 audit_stage2_hints.py --no-write  # independent ext2 audit: 30 PASS / 0 FAIL
/usr/local/bin/python3 run_tests.py                 # 4/4 steps PASS (writes evidence/run_tests.txt)
shasum -a 256 -c SHA256SUMS                         # 全 OK
```

## 读什么

| 文件 | 内容 |
|---|---|
| [`REPORT.md`](REPORT.md) | 完整报告：标签全表、ZH 逐字节核对、EN 文案核对、diff 几何、ext2 hints、stage2 集成注意、风险。 |
| [`labels.json`](labels.json) | 31 条：id/index/role/required/EN/ZH/来源/`a7c2` 映射/`usage`/pointer/offset/record sha；候选与 combo 汇总。 |
| [`stage2_hints.json`](stage2_hints.json) | ext2 inode/data blocks/i_blocks 现状与候选后预估（V3 `stage2_abi.py` 同名键 + 明细）；窗口/请求大小；`do_not_write.func_j_*`。 |
| `build_uxc_f.py` | 可复算构建器（断言空槽、只改目标 index、尾部追加、解码验证）。 |
| `audit_uxc_f.py` | 独立审计（不 import builder）：重建、diff、ZH 记录字节、EN 逐字、labels.json、负例。 |
| `ext2_hints.py` / `audit_stage2_hints.py` | 独立 ext2 解析与独立复核（自写 reader，不用 tools/ext2.py）。 |
| `evidence/` | 构建/审计/ext2 的 JSON 与输出（`zh_combo_compare.json`、`en_spec_compare.json`、`ext2_inodes.json`、`audit.json`、`ext2_audit.json` 等）。 |
| `SHA256SUMS` | 覆盖本目录除自身及 `evidence/sha256sums_check.txt` 外的全部文件。 |

## 三句话结论

1. **候选可用**：EN `81887923…`（146,472 B）、ZH `37e982c8…`（126,640 B），各 3 窗（2 编辑 62 B + 1 追加 812/728 B）；build 15/15、audit 67/67、ext2 audit 30/30、run_tests 4/4 全 PASS。
2. **ZH 完全照抄**：30/30 记录字节 = combo；其中 28 条屏幕校色记录组成 692 B 连续块，与 combo 尾部 SC 块逐字节相同（`248ac86b…`）；备用 0x46 不在 combo，ZH/EN 用 lead 文案。
3. **stage2 要点**：`_f` EN inode **83666**（143→144 data blocks，i_blocks **288→290**）；ZH inode **83657**（123→124，i_blocks **248→250**）；各 +1 data block；**func_j 不写**（保持 stock：EN 83866 `9609ba79…`、ZH 83647 `35f7f7ed…`）。

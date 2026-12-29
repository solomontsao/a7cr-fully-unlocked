# Screen Color V4 验证记录

> 2026-12-29 · A7CR 指定 Studio 2.11 组合 · **真机 write/verify PASS（01–04）** · 机主口头验收（无照片/逐项记录）· **回滚未确认**

## 验证范围（如实）

| 核对项 | 结果 | 如何理解 |
|---|---|---|
| 离线独立交叉验收 | **81/81 PASS（0 FAIL / 0 WARN）** | 覆盖 S-A helper/Unicorn、V3 CP 中性证明、`_f` 映射、EN/ZH 逐条比对、appFw ELF/窗口 replay、stage2 pins、RUNBOOK/README 一致性（`verify/VERIFY-REPORT.md`） |
| 子目录离线 | appFw 158/158 · S-A 逻辑 26/26 + Unicorn 19/19 · menu-edits 503/503 · UXC 15/15 + audit 67/67 + hints 30/30 · stage2 check 67/67 + selftest 91/91 + tests 10/10 + roundtrip 39/39 + mock 离线 PASS | 均为离线；不含菜单呈现/开关生效 |
| 真机 CP write/verify | **PASS**（`cponly-result.json` = `verdict=PASS / final_state=candidate / rollback=null`；readback `7e6b3763…`） | 写 + WBI drop + 冷启 verify 字节级读回 |
| 真机 AP write/verify | **PASS**（`s2-result.json` = `verdict=PASS / final_state=candidate / rollback=null`；三件 `equal_expected=true`：appFw `26ca5183…`、`_f` EN `81887923…`、`_f` ZH `37e982c8…`；func_j 仍 stock） | 写 + remount + WBI drop + 冷启 verify |
| 菜单拍照/逐项观察 | **未提供**（机主仅口头表示验收完毕） | **不得写「菜单测试 PASS」或逐项已验证** |
| 屏幕测色 | **未进行** | 无实测色差/亮度/白点数据 |
| 回滚 | **未执行**（无 05–08 日志；`rollback=null`） | **回滚/恢复 stock 未经本轮证据确认** |
| 取景器、录制、HDMI | 未单独验证 | 不能用后屏预测推断 |

## 真机时间线（2026-12-29 CST/UTC+8）

| 步 | 脚本 | 结果 |
|---|---|---|
| 01 | `out/live-ops/01-cp-write.sh` | CP V3 write PASS：`7ae3e710…` → `7e6b3763…`（10 窗/1,241 B）+ WBI drop |
| 02 | `out/live-ops/02-cp-verify.sh` | CP verify PASS：readback `7e6b3763…` |
| 03 | `out/live-ops/03-ap-write.sh` | AP V4 install PASS：appFw `26ca5183…`（64/697）+ `_f` EN（3/874）+ `_f` ZH（3/790）+ WBI drop |
| 04 | `out/live-ops/04-ap-verify.sh` | AP verify PASS：三件 = candidate、func_j 仍 stock |
| 05–08 | `out/live-ops/{05..08}-*.sh` | **未执行**（无日志） |

## 设备状态（记录时）= V4 candidate、rollback=null

| 对象 | 状态 |
|---|---|
| CP | `7e6b3763…`（V3 候选） |
| appFw | `26ca5183…`（V4 候选） |
| `_f` EN / ZH | `81887923…` / `37e982c8…`（V4 候选） |
| func_j EN / ZH | stock（未写） |
| rollback | null（未执行） |

## 回滚确认待办

1. 机主重连相机（MSC `054c:0e86`）。
2. 执行 `05-ap-rollback.sh` → 冷启 → `06-ap-rollback-verify.sh`。
3. 执行 `07-cp-rollback.sh` → 冷启 → `08-cp-rollback-verify.sh`。
4. 重跑 `precheck.sh` 确认 CP+AP 全 stock；届时才可写「已回滚 / ROLLED_BACK」。

## 边界

- **仅 Studio 2.11 build pair**；golden201 不支持；不要用于其它版本。
- 相对预测表使用中性初始条件，以显示色调「标准 (0)」（display 8）为参照；表格中的色彩/亮度变化都来自计算，**不是照片量化**。
- 离线验证证明的是文件/窗口/哈希/引擎数学正确，**不等于 ISP 对每个字段的解释都被证明**；不要用电脑模型替代机身实测。

[菜单含义](SCREEN-COLOR.zh-CN.md) · [研究摘要](../research/screen-color/README.md) · [数据索引](../research/screen-color/data/README.md)

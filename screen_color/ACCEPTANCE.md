# V4 验收记录（2026-12-29）

> 本文件是 V4 的验收状态记录，**照实**，不夸大。

## 结论

- **真机自动证据（仅 01–04）**：CP V3 write + verify **PASS**；AP V4 write + verify **PASS**（appFw `26ca5183…`、`_f` EN `81887923…`、`_f` ZH `37e982c8…`；func_j 未写、保持 stock）。
  - `v3/cp-driver/out/v3-cponly-v4-run1/cponly-result.json` = `verdict=PASS / final_state=candidate / rollback=null`。
  - `v4/stage2/out/v4-ap-install-1/s2-result.json` = `verdict=PASS / final_state=candidate / rollback=null`；`s2-verify.json` 三件 `equal_expected=true`。
- **机主人工验收**：机主口头表示「已人工验收完毕」，但**没有提供照片 / 逐项记录 / 量化** → 只能记为 **owner-reported acceptance complete**；**不得写「菜单测试 PASS」或声称逐项已验证**。
- **回滚未确认**：日志只有 01–04，**没有 05–08**；设备记录时 = **V4 candidate、`rollback=null`**。**如实写明**：回滚/恢复 stock 尚未由本轮证据确认，需机主重连相机执行 05→08（AP rollback → rbv → CP rollback → rbv）或确认已手动回滚。

## 设备状态（记录时）

| 项 | 状态 |
|---|---|
| CP `/cp/cpapp-b.bin` | **V4 候选** `7e6b3763…`（= V3） |
| AP `/usr/lib/appFw.so` | **V4 候选** `26ca5183…` |
| `_f` EN / ZH | **V4 候选** `81887923…` / `37e982c8…` |
| func_j EN / ZH | **stock**（未写） |
| rollback | **null（未执行）** |

## 版本口径

- **仅 Studio 2.11 build pair**；golden201 不支持；不要用于 2.70 或其它版本。
- V4 = R′ 菜单搬家 + S-A 真开关 + 合体版 `_f` 文案/15 档命名；CP 仍 V3 不动。

## 待办（回滚确认）

1. 机主重连相机（MSC `054c:0e86`）。
2. 执行 `out/live-ops/05-ap-rollback.sh` → 冷启 → `06-ap-rollback-verify.sh`（三件回 stock）。
3. 执行 `07-cp-rollback.sh` → 冷启 → `08-cp-rollback-verify.sh`（CP 回 `7ae3e710…`）。
4. 收尾重跑 `precheck.sh` 确认 CP+AP 全 stock；届时才可写「已回滚 / ROLLED_BACK」。

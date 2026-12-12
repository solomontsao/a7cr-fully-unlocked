# A7CR 2.53 Gamma / colour 指令证据

本目录公开 48 项字段/收集检查和新增 14 项 Gamma apply 标志检查，共 62 项已经完成的离线指令检查及其记录结果。它们验证原固件的字段传递、输出收集、任务入队失败分支和 Gamma 标志合并行为，不证明真实 AP 请求可达性、同一帧联合提交、相机渲染或色彩验收。完整结论及地址见 [REPORT.md](REPORT.md)。

| 脚本 | 数量 | 原始指令范围 | 构造输入与替代函数 |
|---|---:|---|---|
| `probe_gamma_color_field_bridge.py` | 42 | Gamma `AD67EE`；colour `24DA6A..24DB2C` | 构造 packet、snapshot、原生模式字段；没有函数替代 |
| `probe_owner_collection.py` | 4 | `4DD076..4DD11E` | 构造 busy flags；`8C9A5A` / `74C408` getter 返回预设新缓冲区 |
| `probe_owner_queue_rejection.py` | 2 | `8C6F1A` / `74C42E`，`63728C`，`4DE3AC` | `51013C` 返回入队失败；`61E824` 由等长内存拷贝替代 |
| `probe_gamma_apply_flag.py` | 12 + 2 | `B2EA2C`、`8B4A38`、`AD4FF2..AD5048`；`89D9CC` 合并入口、`8A6FA2` 及真实 `61E824` | 构造工作副本、busy 和 bank；`B269D8`、`8A392E` 次状态及 `457A18` 硬件 helper 返回 0；只执行 apply 前缀 |

CP 文件不包含在本目录中。脚本仅接受 SHA-256 为下列值的本地 2.53 `cpapp-b.bin`，并按 `VA = file offset + 0x108000` 装入 Unicorn：

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

已验证环境：Python 3.12.15、Unicorn 2.1.4。可在仓库根目录运行：

```sh
python3 -m venv /tmp/a7cr-cp-probes
/tmp/a7cr-cp-probes/bin/python -m pip install unicorn==2.1.4
export A7CR_CPAPP_253=/absolute/path/to/cpapp-b.bin
/tmp/a7cr-cp-probes/bin/python research/native-bin/studio/probe_gamma_color_field_bridge.py --output /tmp/a7cr-probe-results/field-bridge.json
/tmp/a7cr-cp-probes/bin/python research/native-bin/studio/probe_owner_collection.py --output /tmp/a7cr-probe-results/collection.json
/tmp/a7cr-cp-probes/bin/python research/native-bin/studio/probe_owner_queue_rejection.py --output /tmp/a7cr-probe-results/queue-rejection.json
/tmp/a7cr-cp-probes/bin/python research/native-bin/studio/probe_gamma_apply_flag.py --output /tmp/a7cr-probe-results/gamma-apply-flag.json
```

也可逐次传入 `--cp /absolute/path/to/cpapp-b.bin`，优先于环境变量。缺少输入或摘要不符会在模拟前退出。`--output` 必须是新文件；省略该选项会向标准输出打印完整 JSON。脚本不支持 `python -O`，以保留所有指令结果断言。

记录结果分别为 [字段传递](gamma-color-field-bridge-probe-v1.json)、[输出收集](common-owner-collection-probe-v1.json)、[入队失败](common-owner-queue-rejection-probe-v1.json) 和 [Gamma apply 标志](gamma-apply-flag-probe-v2.json)。四份 JSON 无时间戳或本机路径；在固定输入和上述环境下，可将复跑输出与记录结果逐字节比较。脚本只读取 CP、在模拟器内操作内存，并按需创建结果文件。

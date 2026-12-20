# 2.60 残差色表的独立记录核对

**用途是找出“CPU 已完成”和“取帧时用到的色表”之间的矛盾。** 这是一项离线比对。代码中没有已验证的 A7CR 外设完成或复位通知接口。下方演示和回归只使用合成记录及软件模型。工具不会连接机身，不会把 CPU 复制日志转成硬件回执，也不接受 BIN、DAT 或卡上同步日志。

[六槽制表与版本选择](FIRMWARE-2.60.zh-CN.md) · [联测报告](FIRMWARE-2.60-RUNTIME.zh-CN.md) · [检查程序](../tools/native_recipe/isp_observation.py) · [模型与反例](../tests/test_sd260_isp_observation.py)

## 从哪里运行

普通制作滤镜不需要本工具。研究人员有独立采集并归一化的文件时，在解压后的准备包目录内，用 Python 3.12 运行以下命令。脚本只用标准库。

macOS 终端使用

```sh
python3 -I -B -S isp_observation.py capture.json
```

Windows PowerShell 使用

```powershell
py -3.12 -I -B -S .\isp_observation.py .\capture.json
```

从仓库根目录也可以运行 `python -I -B -S tools/native_recipe/isp_observation.py capture.json`。输入文件上限为 32 MiB。不要将包含机身身份的原始记录放进仓库。

| 结果 | 含义 |
| --- | --- |
| 退出码 0，`consistent=true` | 给定的配对、时间顺序和整张色表在记录内一致。输出给出配对数、通道和实际比对字节数 |
| 退出码 1，`consistent=false` | 文件打不开、格式有误、缺失观测或发现矛盾。检查 `error`，有序号时从第 1 条开始计数 |
| 退出码 2 | 命令参数错误。用 `--help` 核对用法 |

即使核对成功，`provenance_verified`、`hardware_latch_confirmed`、`camera_io`、`installable` 始终为 false。只有 CPU 日志、软件缓冲区、目标寄存器镜像或一次复制完成回调时，**没有足够的独立输入**。请保留缺失状态。

## 文件约定

一个 UTF-8 JSON 对象仅描述一次启动中的一段记录。顶层只允许以下四项。禁止同名重复字段和额外字段。以下字段是工具定义的记录格式，未声称相机可以直接输出这些字段。

| 字段 | 取值 |
| --- | --- |
| `format` | 固定为 `sd260-r2-observation-1` |
| `source` | `peripheral_model` 表示软件模型，`external_unverified` 表示来源尚未核实的外部记录 |
| `requests` | CPU 预期数组，按传输结束顺序排列 |
| `samples` | 逐条与上面对应的下游活动区样本，数量必须相等且非零 |

两侧每条记录都有下列六个身份字段。每对必须逐项相等。编号、时间和计数均为没有小数部分的 JSON 整数，非负且小于 2⁶⁴。布尔值无效。计时使用归一化的同一条单调时轴。

| 字段 | 具体约束 |
| --- | --- |
| `boot` | 匿名启动标识。1 至 64 个英文字母、数字、下划线或连字符，整个文件相同 |
| `generation` | 独立复位代计数。不能倒退，前一代取帧不能跨入新一代的传输。无法确定复位边界时不能声称覆盖了静默复位 |
| `channel` | 逻辑通道 0 至 3。采集端须能独立确定通道对应关系 |
| `ticket` | CPU 传输票号 1 至 4294967294，整份文件严格递增。样本侧需要可追溯的配对依据 |
| `epoch` | 本次配方发布代 1 至 4294967294。全局不倒退，同一代的预期残差必须逐字节相同 |
| `frame` | 对应消费帧，单通道内不倒退。同一帧可以有多次调用 |

CPU 侧另含 `closed`、`consume`、`expected_hex`。样本侧另含 `sequence`、`latched`、`sampled`、`active_hex`。两个十六进制字符串必须各为 3,240 个小写十六进制字符，按展开色表的传输顺序表示 1,620 字节，逐个 32 位字以小端字节序排列。不能比较压缩前的源滤镜或只提供摘要。

- 全局传输结束时刻 `closed` 严格递增。同一通道下一次传输的结束必须晚于上次采样。时间范围含混或重叠时工具拒绝推定归属。
- 外设序号 `sequence` 在各自通道内严格递增。首个序号可为 0。复位导致底层计数归零时，采集端须有足够证据还原单调顺序。
- 要求 `closed < latched <= sampled == consume`。检查的是本次传输后锁存且正在消费的活动区。早到的暂存区数据、迟到的读回或旧锁存记录均不足以满足此条件。
- 工具无法发现双方同时删去完整的一对记录、双方同时标错通道、样本之间未被记录的丢失或虚构的来源。请另行核实采集完整性、时钟关联和通道映射。无法建立关联时不要自行填补缺失值。

## 仅在电脑上试用

下面的脚本仅产生一条合成数据，便于检查本地 Python 环境。将它保存为 `make_demo.py`，在空目录运行 `python make_demo.py`。回到工具目录时，请将检查命令中的 `capture.json` 换成生成文件的完整路径。若已有同名文件，它会停止，不覆盖原件。

```python
import json
from pathlib import Path

ident = dict(boot="demo", generation=0, channel=2, ticket=1, epoch=4, frame=11)
request = dict(ident, closed=10, consume=12, expected_hex="ab" * 1620)
sample = dict(ident, sequence=1, latched=11, sampled=12, active_hex="ab" * 1620)
trace = dict(format="sd260-r2-observation-1", source="peripheral_model",
             requests=[request], samples=[sample])
with Path("capture.json").open("x", encoding="utf-8") as out:
    json.dump(trace, out)
```

成功时应显示 1 对、通道 2、1,620 字节。将生成文件中 `sampled` 的值从 12 改为 11，保留 `consume` 为 12，再检查时必须拒绝。不要把演示数字用于真实记录。

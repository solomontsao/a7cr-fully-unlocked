# 2.60 v8 revision 2 离线复验

[当前说明与结果](../../FIRMWARE-2.60-STREAM.zh-CN.md) · [2.70 风险](incident.zh-CN.md) · [清单](manifest.json) · [结果](summary.json)

测试限于电脑端文件、宿主调度的颜色任务和软件接收端。没有连接相机、读写实体卡、制作 DAT 或执行机身验收。故障重现按预期检出也计为一项测试通过。受影响的 2.70 机身继续按[停用公告](../../../README.md)保持现状。

## 不依赖相机映像的复验

在仓库根目录运行。以下命令使用 Python 3.12。第一条验证归档一致性，第二条列出 26 个受测模块。第三条使用 Node 22 或以上核对网页、六槽项目和前一包。新版 ZIP 中沿用的五个文件另由第一条核对。

```sh
python -I -B -S docs/validation/sd260-stream/check.py
python -I -B -S docs/validation/sd260-stream/check.py --list
python -I -B -S docs/validation/sd260-runtime/check_desktop_r2.py
```

[regression.xml](regression.xml) 为本次重跑的 296 项，逐条对照[前期固定记录](../sd260-runtime/tests.xml)的名称与业务属性。[tests.xml](tests.xml) 为新增 90 项。两组共 386 项。测试报告已移除机器名、工作路径、源文件行号和启动时间。用例耗时保留供排查运行环境，不能换算相机时延。检查器拒绝缺项、重复、跳过、错误、失败和测量结果变化。

| 新增模块 | 用例数 | 主要对照 |
| --- | ---: | --- |
| [isp_capture](../../../tests/test_sd260_isp_capture.py) | 26 | 独立计划、CPU 完成、活动区、缺项和复位边界 |
| [stream](../../../tests/test_sd260_stream.py) | 28 | 四目标逐字对照、同步失败、八段首尾中止、重试与静默丢失 |
| [stream_pipeline](../../../tests/test_sd260_stream_pipeline.py) | 8 | 同一 AP 输入的六槽压力与两组独立 POST 对照 |
| [native_queue](../../../tests/test_sd260_native_queue.py) | 6 | 原任务出队、整批归还、满池、撤销、运行中追加和重投 |
| [restart](../../../tests/test_sd260_restart.py) | 18 | 文件恢复、首帧、挂载、停滞和一次选择 |
| [stream_recovery](../../../tests/test_sd260_stream_recovery.py) | 1 | 恢复、六个启动入口、POST、模拟复位与消费时采样 |
| [stream_kit](../../../tests/test_sd260_stream_kit.py) | 3 | ZIP、项目、示例文件、命令行退出状态与换行格式 |

## 重跑组件

本次使用 macOS ARM64、Python 3.12 和[仓库固定依赖](../../../requirements-sd-lut.txt)。在独立环境里执行。需要本地已有且获准使用的原始 2.53 测试资料，四个输入放在同一文件夹。示例目录为 `fixtures-253`。没有这些资料时只运行上面的归档核对。无需为本次验证连接设备。原始输入、完整运行日志和本机 JUnit 请保留在私人工作目录。

以下命令适用于 macOS 终端，包含的测试会使用模拟器和本机临时目录。请在仓库根目录运行，为结果选择一个未使用的文件名。

```sh
python -m pip install -r requirements-sd-lut.txt
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export A7CR_THUMB_ASSEMBLER=zig
export A7CR_NATIVE_CP_SOURCE="$PWD/fixtures-253/cpapp-b.bin"
export A7CR_NATIVE_AP_SOURCE="$PWD/fixtures-253/appFw.so"
export A7CR_NATIVE_N8_SOURCE="$PWD/fixtures-253/n8.img"
export A7CR_NATIVE_N15_SOURCE="$PWD/fixtures-253/n15.img"
python -B - <<'PY'
import subprocess
import sys
p = sys.executable
files = subprocess.check_output(
    [p, "-I", "-B", "-S", "docs/validation/sd260-stream/check.py", "--list"],
    text=True
).splitlines()
subprocess.run([p, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "-o", "junit_family=legacy", "--junitxml=local-r2.xml", *files], check=True)
PY
python -I -B -S docs/validation/sd260-stream/check.py --junit local-r2.xml
```

本次归档使用分组执行并合并结果。全量复验时应保留所有测试模块。新报告按用例名与证据内容比对，不比较分组和耗时。若输入缺失导致跳过，整组不通过。

## 如何读结果

- `cost.pressure` 仅用于六槽固定测试。每个样本的两个指令数顺序是基础版、固定长度复制版。另列的 `separate_post_control` 是两次 NC 对照，不能叠加推算单帧带宽。假设外设可独立证明保留的字节预算只供评估，不是运行时策略。
- `post` 中的出队指已选 POST 任务和原生节点操作。原任务参数来自 12 个节点的混合对照及其他独立场景。生产片段、调度时间、事件及模拟通道由测试指定。
- `recovery` 中的标记前后试验各用两次独立 CP 装载。只保留模拟持久文件。新进程的挂载条件由测试指定。单次选择依赖预先准备的 71 项完整参考。
- `recovery_post` 把一个提交标记前的中断场景贯通到软件接收端。检查 CPU 票号需要完整写入、成功状态、已关门和私有完成记录。软件接收端观察写事件，时钟、帧号、复位与消费点由测试给定。没有读到硬件完成信号。
- `kit` 记录新版 ZIP 摘要及三份合成记录的核对结果。使用方法见[电脑准备包指南](../../examples/sd260/R2-guide.zh-CN.md)。重建可执行 `python -I -B -S scripts/package_sd_260_stream.py --output comparison.zip`，只接受新文件。不同压缩库版本可能生成不同的 ZIP 字节，请同时核对解压后的清单。

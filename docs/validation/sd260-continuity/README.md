# A7CR 2.60 · R2 验证记录与复核方法

[完整使用说明](../../FIRMWARE-2.60-CONTINUITY.zh-CN.md) · [制作并核对六槽 BIN](../../examples/sd260/R2-continuity.zh-CN.md) · [测试汇总](summary.json) · [第二轮配对结果](replay/summary.json) · [本次文件索引](manifest.json)

**本目录发布电脑端源码、工具和验证记录。没有通过安装验收的 2.60 DAT。** 仅使用 v8 revision 2 的两份样本。2.70 继续停用，参见[主分支公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。复核全程无需连接相机，无需插入实体 SD 卡。

## 先看证据的边界

| 问题 | 可核对的结果 | 还缺什么 |
| --- | --- | --- |
| AP 如何把文件交给 CP | [本机收发与超时](ipc.zh-CN.md)使用 12 份分片。核对整个 2,688 B 包、其中 2,676 B 清单及装载读回。尾部确认丢失时双方可能处在不同阶段 | 机内传输服务、身份来源、复位通知及引导前对端 |
| 冷启动和恢复能走多远 | [连续启动对照](boot.zh-CN.md)记录到预设终点或原停止位置。[输入比较](reset-pairs.json)将未完成记录单列。AP 的 71 项文件恢复与主机调度的颜色任务可单独复核 | 自然进入首次发布、真实线程调度、持久化和异常关机后整机恢复 |
| 四类颜色数据能否成套切换 | [24 组业务和 4 组撤销](boot.zh-CN.md)比较两条路由、六槽、运行参数 0 和 21。单独核对 56 个位置耗尽和后续 12 次重试 | 调度返回后的两项选择结果不能证明机内同一拍生效。运行参数 21 也不等于允许导出 revision 3 |
| 全传开销如何计算 | [六槽计量](isp.zh-CN.md)逐场景列出 102 次使用的上传、回读和服务载荷。[接收器复核](sink.zh-CN.md)另测许可后取消、复位和超时 | ISP 独立完成、复位和消费凭证，机上总线实测。当前仍需全传 |
| 视频通知和延迟读取 | [读取路径](video.zh-CN.md)、[任务与通道](video-channels.zh-CN.md)、[队列 34](video-queue34.zh-CN.md)区分入队、等待、返回与释放。[独立快照实验](snapshot.zh-CN.md)复核一种生产者与消费者交错 | 其余出队、最后消费者与实际帧边界。任务 99 属于对焦驱动，尚无证据将其与滤镜、视频横线或 2.70 现场故障相连 |
| SDK 阻塞能否退出 | [阻塞与释放](sdk.zh-CN.md)覆盖打开、读头、读正文、检查结尾、关闭及旧事务优先。宿主支持协作唤醒 | 相机 SDK 的中断能力、退出证明和不可中断调用的恢复上限 |

本次非 LTO 的 AP 工作者为 31,912 B，32,768 B 区域余 856 B。其调用状态从 32 B 增至 36 B。通信和 ISP 实验代码合计 5,204 B，另需 7,240 B 状态。它们在解释器独立区域联测。不同处理器的空间不能相加，旧位置的剩余容量也不能用来证明新程序已放入设备。原 CPU 回执组件的 1,056 B 已用尽。详见[独立布局核对](ipc-review-layout.json)。

## 在 Mac 或 Windows 复核公开包

使用本研究分支的一份完整源码快照，在仓库根目录打开终端。保留 Git 文件原始换行。只用 Python 3.12 标准库即可完成下列核验，无需安装编译器、驱动或机身资料。不要使用 `-O`。入口只读取仓库，另在系统临时目录解压和执行电脑工具。

### macOS

```sh
python3 -I -B -S docs/validation/sd260-continuity/check.py
python3 -I -B -S docs/validation/sd260-continuity/replay.py
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S docs/validation/sd260-continuity/check.py
py -3.12 -I -B -S docs/validation/sd260-continuity/replay.py
```

[总检查](check.py)核对本次文件、父版本的五份历史索引、两轮记录、启动对照、示例 BIN 与打包内容。另跑 26 项标准库测试，包含主动篡改的反例。电脑 ZIP 中的 7 个内容文件和 1 份摘要清单均经独立重建和校验，命令测试覆盖 30 次调用和 9 种无效输入。可单独运行 `scripts/verify_sd_260_continuity.py`。归档内的包和实测工具说明见[制作指南](../../examples/sd260/R2-continuity.zh-CN.md)。

成功时应看到 `junit_records` 与 `paired` 均为 270，`controls` 为 26，`camera_io` 与 `installable` 均为 `false`，`hardware_acceptance` 为 `pending`。验证失败时先根据异常指出的文件、摘要或用例查找差异。不要通过修改预期值或重写历史记录让检查通过。文件索引本身由对应的 Git 提交绑定。仓库内自检不能证明外部下载来源可信。

### 可选的本机复测

两份 HTML 可以在本机 Chrome 中自动验证。测试创建一次性浏览器用户目录，使用随包样本和内存中构造的无效输入。请按实际安装位置更新浏览器路径。另可在 macOS 用系统 C 编译器重跑两个软件组件的独立对照。

```sh
python3 -I -B -S scripts/verify_sd_260_pages.py --chrome "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
python3 -I -B -S docs/validation/sd260-continuity/sink-review.py --check
python3 -I -B -S docs/validation/sd260-continuity/snapshot-review.py --host-cc cc
```

```powershell
py -3.12 -I -B -S scripts/verify_sd_260_pages.py --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

重新生成电脑 ZIP 可执行 `python3 -I -B -S scripts/package_sd_260_continuity.py --output ../A7CR-R2-review-local.zip`。Windows 将 `python3` 改为 `py -3.12`。输出位置必须是新文件。不同压缩库的容器字节可能不同，原始下载请以发布说明中的 ZIP 摘要和包内清单核对。

[跨平台工作流](../../../.github/workflows/sd260-continuity.yml)在 macOS arm64、Windows x64 检查归档、包和页面，并在 macOS 重跑上述 C 对照。它不含私有应用输入和板级模拟器，运行成功也不代表在两个平台各执行了 270 次处理器测试。

## 两轮是怎样配对的

首轮有 20 份 JUnit。第二轮在独立源码快照中重跑相同的 270 个用例，按下表合为六份。[复核程序](replay.py)匹配测试名、状态、162 个属性记录和 10 个去重的环境与输入绑定。四个并发用例允许调度顺序改变，重新检查快照计数与接收器竞态规则后比较。不会将两轮相加，也不把启动观察、有限时域内无故障和额外的独立复核计入用例数。

| 第二轮分组 | 用例数 | 范围 |
| --- | ---: | --- |
| [route](replay/replay-route.xml.gz) | 14 | 第一批组合及撤销 |
| [composed](replay/replay-composed.xml.gz) | 15 | 互补组合及快照池压力 |
| [transport](replay/replay-transport.xml.gz) | 54 | 收发、异常、SDK 联动共 45 项，复位和恢复 9 项 |
| [color](replay/replay-color.xml.gz) | 136 | ISP 策略、传输核算和路由对照 |
| [drain](replay/replay-drain.xml.gz) | 46 | SDK 36 项，软件快照 3 项、接收器 3 项和视频 4 项 |
| [queue](replay/replay-queue.xml.gz) | 5 | 延迟读取、对焦驱动、定时重入与多版本调用路径 |

## 已有获准本地测试资料时重跑应用组件

本段为可选的开发复现，使用支持 Unix 数据报、C11 编译及 ARM 模拟的 macOS 主机。记录环境使用 Python 3.12、pytest 9.2.0、ziglang 0.13.0、Unicorn 2.1.4、Capstone 5.0.6、pyelftools 0.32 和系统 `cc`。版本、编译器或输入不同可能改变二进制摘要。使用已有的独立 Python 环境。缺少测试资料时只运行前面的公开包核验即可。

将 `FIXTURES` 设为已有的 2.53 本地离线应用与普通参数资料目录，将 `CONTROL270` 设为已有的 2.70 离线 CP 对照文件路径。两份 CP 的输入摘要见[启动检查程序](../../../tools/native_recipe/continuity_boot.py)。2.70 仅用作已有数据对照。不要为此操作设备。原始 JUnit 可能包含本机路径和主机名，应留在本地。下列命令使用新的临时目录，不改仓库内的记录。

```sh
export A7CR_NATIVE_CP_SOURCE="$FIXTURES/cpapp-b.bin"
export A7CR_NATIVE_AP_SOURCE="$FIXTURES/appFw.so"
export A7CR_NATIVE_N15_SOURCE="$FIXTURES/n15.img"
export A7CR_NATIVE_N8_SOURCE="$FIXTURES/n8.img"
export A7CR_ROUTE1_PARAMETER_ARCHIVE="$FIXTURES/release.fdat"
export A7CR_CONTROL_270_CP="$CONTROL270"
export A7CR_THUMB_ASSEMBLER=zig
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export PYTHONDONTWRITEBYTECODE=1
python -B - <<'PY'
import runpy, subprocess, sys, tempfile
from pathlib import Path

entry = Path("docs/validation/sd260-continuity/replay.py")
groups = runpy.run_path(str(entry))["GROUPS"]
out = Path(tempfile.mkdtemp(prefix="sd260-local-"))
print(out, flush=True)
reports = []
for name, cases in groups.items():
    report = out / ("replay-" + name + ".xml")
    sources = ["tests/test_sd260_continuity_" + item + ".py" for item in cases]
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q",
                    "-p", "no:cacheprovider", "-o", "junit_family=legacy",
                    "--junitxml=" + str(report), *sources], check=True)
    reports.append(str(report))
subprocess.run([sys.executable, "-B", str(entry), *reports], check=True)
PY
```

该操作重跑组件，不能重建未公开的完整板级输入。[记录提取](../../../tools/native_recipe/continuity_boot.py)和[输入配对](../../../tools/native_recipe/continuity_pair.py)的原始计算还需要对应的原始观察和状态文件。公开包允许复核投影、样本和记录之间的关系，不能从摘要还原原始轨迹。完整的设备验收安排与停止条件见[主说明](../../FIRMWARE-2.60-CONTINUITY.zh-CN.md)。

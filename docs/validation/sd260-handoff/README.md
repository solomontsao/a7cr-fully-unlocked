# A7CR 2.60 R2 交接与传输复验

[本轮报告](../../FIRMWARE-2.60-HANDOFF.zh-CN.md) · [电脑工具](../../examples/sd260/R2-handoff.zh-CN.md) · [共性风险](incident.zh-CN.md) · [汇总](summary.json) · [清单](manifest.json)

复验仅限电脑。无需连接相机、操作 SD 卡或运行任何升级工具。既有 2.70 机身请遵守[停用公告](../../../README.md)。

## 核对已发布的记录

在仓库根目录用 Python 3.12 运行。macOS 可将 `python` 替换为 `python3`，Windows 可用 `py -3.12`。前两条仅使用标准库。第三条另需 Node 22 或以上，验证桌面工程与网页检查器的模拟运行。

```sh
python -I -B -S docs/validation/sd260-handoff/check_handoff.py
python -I -B -S docs/validation/sd260-handoff/check_handoff.py --list
python -I -B -S docs/validation/sd260-runtime/check_desktop_r2.py
```

首条应显示 `offline_consistency=true` 和 `cases=565`，同时保持 `dat_built=false`、`hardware_acceptance=false`、`skip_authorized=false`。第二条列出 37 个模块。第三条核对 69 个有效输入和 10 个拒绝输入。网页由 Node 模拟 DOM 和画布，未运行 Windows 桌面应用。

[regression.xml](regression.xml) 是本轮重跑的 386 项，逐条与[上一阶段](../sd260-stream/README.md)核对。[tests.xml](tests.xml) 保存新增 179 项。用例各计一次。没有从试跑或中途失败的报告中摘取成功项。分组、耗时和电脑路径不参与业务结果比较。归档移除了机器名、启动时间、文件位置等环境信息。断言发现预设故障并正确拒绝也算测试通过。

| 模块 | 数量 | 核对重点 |
| --- | ---: | --- |
| [handoff](../../../tests/test_sd260_handoff.py) | 34 | AArch64 与 Thumb 独立编译、记录新鲜度、71 项身份、重入与交接失败 |
| [linked](../../../tests/test_sd260_linked.py) | 16 | 工厂实际排队的合并线程回调、两种编译预算、提交前后中断、挂载拒绝 |
| [preload](../../../tests/test_sd260_preload.py) | 12 | Thumb 预载入口、加载器调用次数、首入口与 POST、参数 21 和 NC 原生对照 |
| [async_video](../../../tests/test_sd260_async_video.py) | 4 | 原消息环、满队列、通知拒收与取消后旧请求 |
| [isolation](../../../tests/test_sd260_isolation.py) | 10 | 单次选择、SDK 暂停、提前拒收与迟到提交 |
| [isp_isolation](../../../tests/test_sd260_isp_isolation.py) | 4 | 相同 CPU 写入、不同软件接收端的状态差异 |
| [reservation](../../../tests/test_sd260_reservation.py) | 50 | 回包、丢字、错字、复位、连续拒锁、保留对象的身份与生命周期 |
| [reservation_pipeline](../../../tests/test_sd260_reservation_pipeline.py) | 6 | 每槽同一组调用重复四轮，在每轮重置接收端并保留 CPU 上下文 |
| [reservation_rings](../../../tests/test_sd260_reservation_rings.py) | 4 | NC 槽 POST 实际调用顺序、逐队列 FIFO 和丢失后的补发 |
| [budget](../../../tests/test_sd260_budget.py) | 36 | 阈值、精确相等、交错通道、复位和三文件拒绝 |
| [handoff_kit](../../../tests/test_sd260_handoff_kit.py) | 3 | 压缩包、中文路径、不同换行、命令退出状态与旧回执 |

上一版清单绑定了仓库首页。本轮只更新该清单中 `README.md` 的摘要，原报告与数据未动。新检查器会把旧摘要代回，验证清单仍逐字节对应 [9b471db](https://github.com/solomontsao/a7cr-fully-unlocked/commit/9b471db4dfea337266f77dcbb2d8386ac129b15a)。两代检查器均须通过。清单用于复现和发现文件差异，不对硬件或外部日志来源作认证。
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
    [p, "-I", "-B", "-S", "docs/validation/sd260-handoff/check_handoff.py", "--list"],
    text=True
).splitlines()
subprocess.run([p, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "-o", "junit_family=legacy", "--junitxml=local-handoff.xml", *files], check=True)
PY
python -I -B -S docs/validation/sd260-handoff/check_handoff.py --junit local-handoff.xml
```

本次归档使用分组执行并合并结果。全量复验时应保留所有测试模块。新报告按用例名与证据内容比对，不比较分组和耗时。若输入缺失导致跳过，整组不通过。

## 重建电脑包

```sh
python -I -B -S scripts/package_sd_260_handoff.py --output local-comparison.zip
```

使用未占用的文件名。程序会核验上一版压缩包，复用其中六个文件，写入新指南、预算工具和校验清单。不同压缩库产生的压缩流可能不同，可解压比较文件清单与内容。

## 数字的范围

- `startup` 以模拟器中的应用代码为准。工作程序返回、文件提交、挂载恢复和交付成功单独检查。缺少设备启动服务，无法推断整机可用性。
- `dispatch` 记录同一 AP 结果的四种独立回放。首任务在原序言后停住，四个冷入口与注册由测试调度。CPU 外部服务、时钟、中断和平台 IPC 均未实测。
- `transfer.pressure` 的 102 次使用与 `dispatch.post_payload_by_mode` 的 10 次使用互为对照，不能累加。只统计模型载荷，未测硬件流量或视频帧时间。
- `isolation` 中的 40 次读取来自十个场景各四个宿主读者。两个软件接收端看到同一 CPU 数据流，没有独立硬件信号。

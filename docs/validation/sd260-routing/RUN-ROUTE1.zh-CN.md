# 在本机重跑 2.60 R2 路由测试

本页给有固定测试输入的研发人员。只想检查文件、验证 BIN 或重放 47 项归档负控，请先看[电脑使用说明](../../SD260-ROUTE1-STATUS.zh-CN.md)和[公开归档复核](review-archive.zh-CN.md)。这些工作都不连接设备。

## 选择核验范围

| 可用资料 | 可以完成的工作 |
| --- | --- |
| 本分支完整源码和 Python 3.12 | 核对工具、源码摘要、归档、24 个组件的证据绑定和 47 项负控 |
| 另有对应 CP 和固定依赖 | 运行布局、MMU 映射回放与原等待指令检查 |
| 另有对应普通参数明文归档 | 运行主路由回归及五个独立动态审阅脚本 |
| 另有成套 AP、N8 与 N15 本地输入 | 运行 AP 输出联测，并按[验证目录](README.md)另行重跑 AP 组 |

本次目标 CPU 指令回放在 macOS ARM64 运行。下面也给出 Windows x64 PowerShell 环境配置，Windows CI 的范围限于公开文件和标准库检查。本地原始输入、模拟器 JIT 和完整的目标 CPU 回放未在 Windows CI 验收。

## 环境与本地输入

从仓库根目录开始。在其同级目录 `fixtures-253` 放置已有且获准用于研究的同版 2.53 夹具，或将路径改为实际位置。公共仓库没有原始镜像，也不需要为此操作相机。测试读取固定的普通颜色参数成员，原始 CP 的 SHA-256 应为 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。参数块摘要为 `160a1ec64af7b83e5258049561535f94fa84fc9cb608167d89706c888e9c59c8`，对应 BK4 成员，不能拿整个归档的摘要比较。

建议选用新建的虚拟环境和空输出目录。以下示例使用 Python 3.12 和[固定依赖](../../../requirements-sd-lut.txt)，包括 Zig 0.13.0、Unicorn 2.1.4、Capstone 5.0.6 和 pytest 9.2.0。安装依赖需要可用的软件包来源。已有相同环境可略过安装。使用默认断言模式，不加 `-O`。需要第三方库的命令请保留 `-B`，不要加 `-S`。

### macOS 终端

```sh
python3.12 -m venv ../a7cr-route1-venv
source ../a7cr-route1-venv/bin/activate
python -m pip install -r requirements-sd-lut.txt
mkdir ../route1-results
export ROUTE1_PYTHON="$(command -v python)"
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export A7CR_THUMB_ASSEMBLER=zig
export ZIG_GLOBAL_CACHE_DIR="$PWD/../route1-results/zig-global"
export ZIG_LOCAL_CACHE_DIR="$PWD/../route1-results/zig-local"
export A7CR_NATIVE_CP_SOURCE="$PWD/../fixtures-253/cpapp-b.bin"
export A7CR_NATIVE_AP_SOURCE="$PWD/../fixtures-253/appFw.so"
export A7CR_NATIVE_N8_SOURCE="$PWD/../fixtures-253/n8.img"
export A7CR_NATIVE_N15_SOURCE="$PWD/../fixtures-253/n15.img"
export A7CR_ROUTE1_PARAMETER_ARCHIVE="$PWD/../fixtures-253/release.fdat"
```

### Windows PowerShell

在新开的 PowerShell 窗口中将虚拟环境的可执行目录放到当前会话搜索路径的开头。关闭该窗口即可结束这次环境配置。

```powershell
py -3.12 -m venv ../a7cr-route1-venv
$venv = (Resolve-Path ../a7cr-route1-venv/Scripts).Path
$env:Path = "$venv;" + $env:Path
$env:ROUTE1_PYTHON = Join-Path $venv "python.exe"
python -m pip install -r requirements-sd-lut.txt
New-Item -ItemType Directory -Path ../route1-results -ErrorAction Stop
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
$env:A7CR_THUMB_ASSEMBLER = "zig"
$env:ZIG_GLOBAL_CACHE_DIR = "$PWD/../route1-results/zig-global"
$env:ZIG_LOCAL_CACHE_DIR = "$PWD/../route1-results/zig-local"
$env:A7CR_NATIVE_CP_SOURCE = "$PWD/../fixtures-253/cpapp-b.bin"
$env:A7CR_NATIVE_AP_SOURCE = "$PWD/../fixtures-253/appFw.so"
$env:A7CR_NATIVE_N8_SOURCE = "$PWD/../fixtures-253/n8.img"
$env:A7CR_NATIVE_N15_SOURCE = "$PWD/../fixtures-253/n15.img"
$env:A7CR_ROUTE1_PARAMETER_ARCHIVE = "$PWD/../fixtures-253/release.fdat"
```

## 主回归与 AP 输出联测

后续命令在同一个终端、同一个仓库根目录运行。先用 `python -c "import sys; print(sys.executable)"` 确认当前解释器。输出目录已存在时，请改用另一个空目录或先保留旧结果。每条命令都应以退出码 0 结束。

```sh
python -B -m pytest -q -p no:cacheprovider -o junit_family=legacy --junitxml=../route1-results/main.xml tests/test_sd260_route1.py
python -B -m pytest -q -p no:cacheprovider -o junit_family=legacy --junitxml=../route1-results/link.xml tests/test_sd260_route1_link.py
python -I -B -S docs/validation/sd260-routing/check_route1.py --junit ../route1-results/main.xml ../route1-results/link.xml
```

预期第一组 20 项、第二组 2 项，均零错误、零失败、零跳过。第三条将两份新 JUnit 的用例身份、组件和业务属性与归档对照，预期 `offline_consistency=true` 且 `current_route_cases=22`。同机运行耗时也会变化，不要求 JUnit 整个文件摘要相同。输入缺失、跳过、遗漏或重复均不能作为验收通过。

联测从全零 R2 配方开始，由冻结的完整 AP worker 生成实际 CP 文件，在同一模拟 AP CPU 上发布和分片。接收端选择通过后，宿主将 CP 字节原样交给原生父任务回放。协议接收器、选择器与原生 CP 回放分别运行在独立模拟 CPU 上，guard 也有独立控制 CPU。机内启动与实际平台入口仍未验证。

## 独立审阅与输出核对

**为每个脚本指定独立输出路径。** 布局脚本一次生成两份记录，必须同时传入 `--output` 与 `--mmu-output`。部分脚本默认会向仓库内写入同名文件，请勿用新结果覆盖已发布证据。

```sh
python -B docs/validation/sd260-routing/review_route1_layout.py --output ../route1-results/layout.json --mmu-output ../route1-results/mmu.json
python -B docs/validation/sd260-routing/review_route1_wait_source.py --output ../route1-results/wait-source.json
python -B docs/validation/sd260-routing/review_route1_pending.py --output ../route1-results/pending.json
python -B docs/validation/sd260-routing/review_route1_active.py --output ../route1-results/active.json
python -B docs/validation/sd260-routing/review_route1_terminal.py --output ../route1-results/terminal.json
python -B docs/validation/sd260-routing/review_route1_recovery_readers.py --output ../route1-results/recovery-readers.json
python -B docs/validation/sd260-routing/review_route1_terminal_ownership.py --output ../route1-results/terminal-ownership.json
```

| 新输出 | 对照依据 |
| --- | --- |
| layout / mmu | [布局](review-route1-layout.json)的 24 个组件地址、长度与 SHA-256，143 片段无重叠。新布局内的 `mapping_replay_sha256` 应对应本次新生成的 mmu.json。[原映射回放](review-route1-mmu.json)为 414,400 条指令。 |
| wait-source | [57 项静态指令检查](review-route1-wait-source.json)，不能由此推断超时时间的实际单位。 |
| pending / active | [等待主任务](review-route1-pending.json)与[执行中取消](review-route1-active.json)的请求、栈归属和实际返回。 |
| terminal | [超时终态](review-route1-terminal.json)的五次 tick、两次原生等待返回 -50 和 0，以及软件事件出现时仍为零的 apply 位。 |
| recovery-readers / terminal-ownership | [恢复期读取](review-route1-recovery-readers.json)的 168 次拒绝与 6 项负控，以及[终态归属](review-route1-terminal-ownership.json)中的原生恢复、后继自定义帧和仍待消费的诊断缓冲。 |

五份动态输出应检查 `passed`、执行前后源码摘要、组件身份与场景断言。不要通过替换归档或修改校验清单来匹配新结果。

**换目录后完整 ELF 摘要不同怎么办？** 本次在两个目录重建同一组源码，[对照结果](review-route1-elf-paths.json)显示只有 `.debug_info` 与 `.debug_str` 两段内容发生变化，六个运行时段、24 个组件记录和 MMU 报告一致。保留原编译选项，另做两次 `-fdebug-prefix-map` 对照，将两个目录的调试路径分别映射到对方，两个完整 ELF 的摘要均可复现。此结论只适用于该次对照。若代码段、组件地址、长度或映射不同，仍须先查明差异。

下列两条命令固定读取**仓库内的发布归档**。第二条的 `--output` 只指定绑定检查的输出路径，不会自动把刚才生成的独立 JSON 当作校验输入。

```sh
python -I -B -S docs/validation/sd260-routing/check_route1.py
python -I -B -S docs/validation/sd260-routing/review_route1_binding.py --output ../route1-results/archived-binding.json
```

## 核对终态诊断缓冲

对照[首次记录](review-route1-terminal-ownership.json)和[复跑记录](replay-route1-terminal-ownership.json)时，两块排队中的 62 字节诊断缓冲在每次运行内保持原内容。两次运行的摘要不同。仓库保留两个版本的原摘要，逐一核对每次入队和恢复后的内容，再比较每一项剩余字段，包括私有帧、队列、归属和恢复状态。可用标准库运行以下检查。

```sh
python -I -B -S docs/validation/sd260-routing/review_route1_replay.py
```

若要独立观察计数器，需要前述 CP、普通参数夹具和安装过依赖的环境。下列脚本在两次额外的完整终态回放中只读取计数器和诊断缓冲，输出到一个新文件。它会比较计数器读数、实际存储值、入队值和恢复后留存值。它不会重写原始报告，也不会把计数器解释成 ISP 生效回执。

```sh
python -B docs/validation/sd260-routing/review_route1_diagnostic_clock.py --output ../route1-results/diagnostic-clock.json
```

## 结果边界

路由输入和定时调度来自明示的模拟器条件。外发通知的宿主队列保留原分配，消费者没有执行。CPU 函数返回、原生超时及帧载荷对照不能证明 ISP 硬件完成或复位。[平台接口证据](interfaces.zh-CN.md)和[技术报告](../../FIRMWARE-2.60-ROUTING.zh-CN.md)列出实际 AP／CP 端点、剩余异步服务、SDK 阻塞取消和完整设备恢复等尚待验证的项目。本流程不构建 DAT。

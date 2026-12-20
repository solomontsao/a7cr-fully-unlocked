# A7CR 2.60 R2 本轮离线验收

[完整报告](../../FIRMWARE-2.60-PLATFORM.zh-CN.md) · [电脑工具说明](../../examples/sd260/R2-platform.zh-CN.md) · [汇总](summary.json) · [文件清单](manifest.json) · [交叉审阅](review.zh-CN.md)

本目录仅记录电脑端验证。**没有安装用 DAT；机身 IPC、ISP 回执、完整启动和异常恢复尚未完成。** 2.70 共性风险仍存在。既有机身遵守[停用公告](../../../README.md)，本轮复验不需要连接设备。

## 验收组别

本轮最终 JUnit 共 184 项，零失败、零跳过。上一阶段 565 项保留为历史基线，校验原始记录和文件，未计入本轮重跑数。每个用例只计一次；试跑及修复中的失败记录保留在本地，没有从中拼接成功项。

| 模块 | 用例数 | 证据边界 |
| --- | ---: | --- |
| transport | 58 | 两个宿主进程及目标 CPU 分包交换；没有机身 IPC |
| guard | 45 | 原 worker 的截止准入、撤销、旧事务恢复；SDK 不保证返回 |
| consumers | 4 | 原生任务包装器、等待栈唤醒、重投、取消；亲和服务仅到调用前 |
| provider | 34 | C 接收策略、陈旧票据和错误完成、静默丢失、回调重入；软件提供者 |
| provider_post | 5 | AP 生成内容 → 原队列 → NC / 参数 21 → 10 次颜色消费 |
| receiver_budget | 13 | 模型费用、范围和电脑命令行为 |
| shared_busy | 2 | 复现路由 1 忙状态传播；证明风险存在，未修复 |
| compact | 23 | 213 路径、71 项事务、整套恢复、撤销发布、同 ELF 通信与代码预算 |

另以标准库脚本检查电脑准备包的 10 个文件、9 条摘要、可重建内容以及 28 项命令。macOS ARM64 / Windows x64 的原生 CI 只重跑这些电脑工具和本目录的归档核对，**不在 CI 重跑含本地原始夹具的 184 项组件模拟测试**。对应工作流为 [sd260-platform-tools.yml](../../../.github/workflows/sd260-platform-tools.yml)。[本轮原生 CI](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/50639974689)已在 macOS ARM64 和 Windows x64 全部通过；两端均使用 Python 3.12.10，各完成 28 项命令及完整归档核对，包 SHA-256 相同。测试对应源码提交 [7819e2e](https://github.com/solomontsao/a7cr-fully-unlocked/commit/7819e2ec36fb27315831062a50a3eda26c6ffcf0)，[CI 摘录](ci.json)保存任务标识、范围和结果。本次后续提交只补充这些记录。

## 核对记录

在仓库根目录运行 Python 3.12。macOS 可使用 `python3`，Windows 可使用 `py -3.12`：

```sh
python -I -B -S docs/validation/sd260-platform/check_platform.py
python -I -B -S docs/validation/sd260-platform/check_platform.py --list
python -I -B -S scripts/verify_sd_260_platform_tools.py
```

首条应显示 `offline_consistency=true`、`current_cases=184`，所有机身验证及发布许可字段仍为 false。第二条列出本轮八个测试模块。第三条应显示 `command_checks=28`、`files=10` 和 `ok=true`。全部命令不访问相机或网络。

清单绑定本轮新增源码、数据、说明和完整历史基线。归档移除机器名、启动时间和本机路径，保留全部用例名和业务属性。接收策略预算同时核对实际编译 C 的计数与 Python 模型，并检查 POST 的全传、查询、完成、完整读回四部分费用。

上一阶段清单绑定了根 README，本轮只更新该绑定及上一级清单的对应摘要。检查器将旧值代回，验证历史清单与 [e0e53ed](https://github.com/solomontsao/a7cr-fully-unlocked/commit/e0e53edd83849b76bbe2dbb9897afde17728d0a6) 相同，旧版检查器也须通过。摘要用于复现，不认证设备或日志来源。

## 重跑组件

需要已获准使用、已存在电脑上的原始 2.53 测试夹具和仓库固定依赖。没有夹具时先执行上面的归档核对；本次不从相机获取资料。组件测试环境为 macOS ARM64、Python 3.12、Zig 0.13.0、Unicorn，通信组要求 Unix 数据报套接字对。夹具准备见[上一阶段](../sd260-handoff/README.md)。

在仓库根目录使用已有独立虚拟环境。以下示例中 `fixtures-253` 是自己的本地夹具目录，输出文件请使用新名字：

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export A7CR_THUMB_ASSEMBLER=zig
export A7CR_NATIVE_CP_SOURCE="$PWD/fixtures-253/cpapp-b.bin"
export A7CR_NATIVE_AP_SOURCE="$PWD/fixtures-253/appFw.so"
export A7CR_NATIVE_N8_SOURCE="$PWD/fixtures-253/n8.img"
export A7CR_NATIVE_N15_SOURCE="$PWD/fixtures-253/n15.img"
python -B - <<'PY'
import subprocess
import sys
files=subprocess.check_output([sys.executable,"-I","-B","-S",
    "docs/validation/sd260-platform/check_platform.py","--list"],text=True).splitlines()
subprocess.run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",
    "-o","junit_family=legacy","--junitxml=local-platform.xml",*files],check=True)
PY
python -I -B -S docs/validation/sd260-platform/check_platform.py --junit local-platform.xml
```

按测试名比较结果和业务属性；数据报联测的宿主实耗毫秒不参与相等判断，超时和双方结果仍须一致。任何缺失、失败或跳过都不通过。当前组别用独立进程重跑并合并最终成功报告。原始二进制和本机完整日志不随仓库发布。

## 重建准备包

```sh
python -I -B -S scripts/package_sd_260_platform.py --output local-platform-kit.zip
```

只接受未存在的输出路径。脚本核对上版准备包，保留其中七个文件，添加新版指南和接收费用工具，重建摘要清单。不同压缩库的 ZIP 流可能不同，应按文件清单与解压内容比较。本次制作器版本保持 BIN Studio 1.1.0-rc3。

## 分项说明

[快照分包](transport.zh-CN.md)、[SDK 截止与恢复](guard.zh-CN.md)、[异步消费者](consumers.zh-CN.md)、[2.70 共性风险](incident.zh-CN.md)分别解释输入、调用边界和未验证项。guard 单独构建的 30 B 余量、compact 合编的 752 B 余量，以及包含完整 AP 传输时超出 668 B，是不同的构建结果。


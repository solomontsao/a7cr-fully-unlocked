# A7CR 2.60 路由 1 源码与离线使用说明

2026-12-27 · 研究分支 `research/sd260-r2-runtime` · 仅支持 **SD BIN v8 revision 2**

**本次发布的是 CP 路由组件源码、电脑工具和离线验收证据。没有可安装的 2.60 DAT。** 以下操作在电脑上完成，无需开机、连接 USB、装相机驱动或写入 SD 卡。已安装 2.70 的机身请继续遵守[停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。

| 你的目标 | 从这里开始 |
| --- | --- |
| 制作六槽滤镜并检查版本 | [下载电脑准备包](https://github.com/solomontsao/a7cr-fully-unlocked/raw/research/sd260-r2-runtime/docs/examples/sd260/A7CR-2.60-R2-routing.zip) · [两平台制表与预算工具说明](examples/sd260/R2-routing.zh-CN.md) |
| 验证本次发布是否完整 | 下载本分支完整源码，按下文运行 Python 标准库命令 |
| 复查 CP 实现、地址和页表 | [C 实现](../tools/native_recipe/cp_route1.c) · [Python 构建器](../tools/native_recipe/cp_route1.py) · [可执行区布局](validation/sd260-routing/review-route1-layout.json) · [MMU 映射记录](validation/sd260-routing/review-route1-mmu.json) |
| 用已有测试输入重跑目标 CPU 指令 | [本地回放与独立审阅命令](validation/sd260-routing/RUN-ROUTE1.zh-CN.md) · [交叉验收目录](validation/sd260-routing/README.md) |
| 了解仍未验证的项目 | [技术报告](FIRMWARE-2.60-ROUTING.zh-CN.md) · [平台接口与待验证项](validation/sd260-routing/interfaces.zh-CN.md) |

## 在电脑上准备 v8 revision 2 文件

1. 下载上表的准备包和 [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)。Mac 选择 Apple Silicon DMG，Windows x64 选择便携 ZIP 或安装程序。准备包为 127,422 字节，校验值见下表。解压后进入包含 `SHA256SUMS.txt` 的文件夹，按[指南](examples/sd260/R2-routing.zh-CN.md)核对包内九个文件。
2. 打开 `six-slot-r2.a7crproject` 并另存副本。先不改动工程，选择“v8 · 原生配方 + 24 图（离线）”，导出到新目录。用随包的 `A7CR-2.60-check.html` 在本地打开导出文件，检查 **revision 2**、六槽顺序 X1D / 5207 / TEL / M9 / NC / RN 和 24 张标签。原样导出时应与下表默认 BIN 相同。
3. 编辑副本，再次导出并重新核对格式和标签。自定义内容会改变摘要。普通 DCP / CUBE 导入会移除对应槽的原生配方，导入裸原生配方会清除残差。请核对每个槽的最终内容，保留工程、BIN 和校验值。
4. **将来升级 2.60 前，先用 R2 工程重新制作并验证 BIN。** 旧 v6、v7、v8 revision 1 和 3 均不兼容，修改文件名不会转换格式。不要勾选“启用参数 21”，这会把文件迁移到 revision 3。验证中的运行时参数 21 来自模拟机身环境，文件仍为 R2。历史 2.53 使用 v6 / v7，不能加载这里的 R2。

| 原始文件 | SHA-256 |
| --- | --- |
| `A7CR-2.60-R2-routing.zip` | `db20132da095c447723168c2b25e394e525f5a30091f29098b250c1d6cb43f90` |
| `A7CR6.BIN` 默认六槽 | `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3` |
| `six-reset-r2.BIN` 全零强度对照 | `30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e` |

在对应文件夹中，macOS 可运行 `shasum -a 256 A7CR6.BIN`，Windows PowerShell 可运行 `Get-FileHash -Algorithm SHA256 -LiteralPath .\A7CR6.BIN`。检查压缩包时将文件名改为表内的 ZIP 名称。全零对照仅供电脑核验，不能恢复机身。

## 不用原始固件也能复核的步骤

下载[研究分支源码 ZIP](https://github.com/solomontsao/a7cr-fully-unlocked/archive/refs/heads/research/sd260-r2-runtime.zip)并完整解压，或在空目录中使用 Git 获取本分支。单独下载准备包无法运行源码检查。

```sh
git clone --single-branch --branch research/sd260-r2-runtime https://github.com/solomontsao/a7cr-fully-unlocked.git a7cr-sd260-r2
cd a7cr-sd260-r2
git rev-parse HEAD
```

在含 `README.md`、`tools` 和 `tests` 的仓库根目录运行下列命令。使用 Python 3.12，无需安装第三方依赖。输出文件名可自选，请与原始归档分开保存。

### macOS 终端

```sh
python3.12 -I -B -S scripts/verify_sd_260_routing_tools.py
python3.12 -I -B -S docs/validation/sd260-routing/check_route1.py
python3.12 -I -B -S docs/validation/sd260-routing/review_route1_binding.py --output local-route1-binding.json
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S scripts/verify_sd_260_routing_tools.py
py -3.12 -I -B -S docs/validation/sd260-routing/check_route1.py
py -3.12 -I -B -S docs/validation/sd260-routing/review_route1_binding.py --output local-route1-binding.json
```

从上到下分别确认 `ok=true` 与 `command_checks=28`，`offline_consistency=true` 与 `current_route_cases=22`，最后一条应返回 `passed=true` 与 `component_count=24`。第二条也会检查先前的 90 项 AP 归档和五份独立 CPU 审阅。无需夹具即可[重跑 47 项篡改负控](validation/sd260-routing/review-archive.zh-CN.md)。[本分支的 CI](https://github.com/solomontsao/a7cr-fully-unlocked/actions?query=branch%3Aresearch%2Fsd260-r2-runtime)只检查电脑工具、归档与绑定，不在云端执行原始固件指令。

| 常见现象 | 处理方式 |
| --- | --- |
| 导出显示 v7 或 revision 3 | 重新打开随包 R2 工程，另存后选择 v8 导出，再核对修订号。保留原工程。 |
| 找不到文件、哈希不同或出现断言错误 | 核对当前目录和提交，使用完整的干净快照。避免混用 main、旧压缩包、不同提交或编辑器转换过的换行。不要重写清单来消除报错。 |
| 缺少测试输入或 pytest 显示跳过 | 使用上面的标准库核验。跳过的 CPU 用例不计为已通过。 |
| `installable`、`independent_isp_ack` 或 `hardware_acceptance` 为 false | 这是本次预期状态。只完成电脑端工作，没有机身刷写或恢复步骤。 |

## 已完成的离线工作

- 将真实 worker 忙状态与本次读取／发布资格分开，避免拒绝发布被持久化为下一轮忙状态。
- 以备用阶段和主阶段协调同一代颜色数据，保留实际返回、写权和来源检查；重复或外来调用不能借用当前任务的归属。
- 核对 Gamma、Colour 内的 CC1／矩阵、残差展开、封存内容和实际私有帧；正常两代与失败恢复均有独立数值参考。
- Gamma 连续不可用时有限重试，经原内核真实等待和超时完成退出；之后验证整套原生恢复，以及下一代 5207 自定义槽重新启用和旧帧留存。
- 完整 AP 应用包含全部 15 个保留入口，代码区为 32,344 字节，32 KiB 窗口剩余 424 字节。原同条件完整组合为 33,504 字节。

本轮补齐了离线调度夹具的原生初始化和定时驱动，未把模拟时间当成机身墙钟保证。原生软件事件和 CPU 返回均不能单独证明 ISP 已采纳本代配方。

## 验收范围

| 记录 | 结果 | 范围 |
| --- | ---: | --- |
| 完整路由主回归 | 20 项通过，零失败／跳过 | 本次在 macOS ARM64 上重新构建、执行目标 CPU 指令 |
| 实际 AP 输出联测 | 2 项通过 | 本次执行真实 worker，输出字节原样交给后续 CP 回放 |
| 完整 AP 应用回归 | 90 项通过 | 保留相同冻结代码的既有完整结果，本阶段未重跑该整组 |
| 多智能体独立 CPU 审阅 | 分别记录通过 | 调用归属、取消、配置／路由变化、终态和恢复读者；不加入 22 项计数 |
| 归档与证据负控 | 47 项拒绝成功 | XML、原生等待／调用语义、独立报告绑定的故意篡改 |

独立读者审阅在三种故障各七个检查点实际调用八个已覆盖消费入口，共 168 次拒绝，未读取当前尚未完成的数据区；六个临时开放门控的负控全部被检出。恢复后的原生帧、自定义帧及保留的旧帧均有数据对照。

[路由结果](validation/sd260-routing/route1-summary.json)和[完整文件清单](validation/sd260-routing/route1-manifest.json)对应本分支发布的源码与归档。页表和地址来自固定输入的离线映射回放，尚无设备实测。测试涵盖路由 1 和 3，未验收 0 和 2。原始测试镜像、完整参数归档与本机身份信息不随源码分发。

## 继续保留的发布条件

真实 AP／CP 端点及消息生命周期、ISP 独立完成／复位和代次约束、剩余异步视频服务、阻塞 SDK 的取消与缓冲停止访问，以及完整设备启动／恢复仍需实际接口和证据。没有排除 2.70 真机故障的全部共性风险；已有机身继续遵守[主分支停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。真机验收仍等连接相机后另行进行。

# A7CR 2.60 R2：路由与代码预算验证

[本轮报告](../../FIRMWARE-2.60-ROUTING.zh-CN.md) · [Mac / Windows 指南](../../examples/sd260/R2-routing.zh-CN.md) · [汇总](summary.json) · [清单](manifest.json) · [平台接口边界](interfaces.zh-CN.md) · [电脑工具审阅](review-tools.zh-CN.md)

**这是电脑端验证记录，没有可安装 DAT。** 只接收 v8 revision 2；真实 AP / CP 平台通信、独立 ISP 硬件回执、全部视频服务、完整冷启动和阻塞 SDK 退出仍未验证。2.70 共性风险尚未排除，遵守[主分支公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。

## 已冻结的完整 AP 应用验收

本轮完整组件的最终整组运行 **90 项通过，0 失败、0 跳过**。不是从中间试跑拼接成功项。候选将 worker、撤销与恢复、快照发布和全部六个 AP 通信入口放入同一 ELF：无 LTO 32,344 B，32 KiB 窗口剩余 424 B；LTO 对照为 32,636 B。所有 15 个保留入口都在同一应用代码段，没有额外应用 BSS 或可分配数据段。

测试包括 213 条路径、71 项事务、提交标记前后恢复、取消与缺失上下文；正常往返和协议故障均从已经执行 worker 的同一 AP CPU、同一 ELF 调用通信函数。正常传输直接绑定实际 publisher 缓冲。迟到回执、期限、回绕、坏帧、分片校验正确但完整 Offer 已损坏、消费者超期、旧状态不得跨启动复用均有负控。

[独立审阅](review-size.zh-CN.md)另外核对 4 个构建、16 种字节偏移和跨页条件，共 **128 次摆放、1,536 帧、1,536 回执**。这些不加进 90 项 pytest 数量。[源码冻结](size-freeze.json)记录四个新增源文件和 16 个原编译输入；原输入保持不变。[构建资源](size-plain.json)记录实际代码、配置和内存边界。动态事务工作区为 33,812,912 B，完整 SDK 服务栈上界仍未知。

[上一阶段 184 项](../sd260-platform/README.md)与[此前 565 项](../sd260-handoff/README.md)本轮只核对历史文件和完整记录，**没有重新运行，不计入本轮测试数量**。

## 电脑端复核

在仓库根目录运行 Python 3.12。macOS 可用 python3，Windows 可用 py -3.12。命令不访问相机、SD 卡、USB 或网络：

~~~sh
python -I -B -S docs/validation/sd260-routing/check_routing.py
python -I -B -S docs/validation/sd260-routing/check_routing.py --list
python -I -B -S scripts/verify_sd_260_routing_tools.py
~~~

检查器逐项验证文件摘要、历史归档、用例身份和业务属性、候选体积、保留入口、共享 ELF 及工具包内容。全部硬件验收字段仍为 false。工具脚本检查 10 个文件、9 条摘要和 28 项命令，含错误输入与 Unicode 目录。

[Mac / Windows 工作流](../../../.github/workflows/sd260-routing-tools.yml)在研究分支每次 push 和手动运行时检查 macOS ARM64 / Windows x64，固定 Python 3.12.10。它重跑电脑工具与归档核对，**不重跑需要本地原始夹具的 CPU 组件模拟**。结果应按源码提交查看 [Actions](https://github.com/solomontsao/a7cr-fully-unlocked/actions/workflows/sd260-routing-tools.yml)，不同提交的状态不能替代当前源码验证。

## 归档与重跑

[tests-size.xml.gz](tests-size.xml.gz)是完整 JUnit 的 gzip 归档，保留全部用例名、业务属性和耗时，只移除宿主名、绝对文件位置及启动时间。解压只需 Python 标准库。原始固件、机身参数镜像、编译中间产物及本机完整日志不发布。

重跑需要已经获准使用且已在本机的原 2.53 夹具；不从相机提取。环境和固定依赖见[上一阶段](../sd260-platform/README.md)。完整应用新增的测试模块为 tests/test_sd260_size.py。在设置该文档所列环境变量后执行：

~~~sh
python -B -m pytest -q -p no:cacheprovider -o junit_family=legacy --junitxml=local-size.xml tests/test_sd260_size.py
python -I -B -S docs/validation/sd260-routing/check_routing.py --junit local-size.xml
~~~

检查器按用例身份、全部业务属性比较，不以宿主耗时或机器名要求逐字节相同。失败、跳过、重复用例或改变的组件证据均拒绝。源码 pin、归档摘要与独立 CPU 回放用于复现，不能认证机身状态或硬件实际完成。

新版清单继续绑定历史证据。根 README 更新时，仅顺序更新旧清单中的入口文件摘要；检查器代回原值并核对旧清单整体摘要，保证历史记录没有被改写为本轮结果。

## 准备包

~~~sh
python -I -B -S scripts/package_sd_260_routing.py --output local-routing-kit.zip
~~~

输出路径必须不存在。脚本核对原准备包，保留其中八个文件，更新指南与摘要清单。BIN Studio 仍为 1.1.0-rc3，从随包 R2 工程另存导出。不要启用会将文件迁移到 revision 3 的参数 21 选项。本轮没有重新打包桌面安装器。

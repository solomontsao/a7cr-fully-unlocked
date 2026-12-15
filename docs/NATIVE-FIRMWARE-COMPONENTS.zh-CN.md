# 原生配方固件组件历史记录 · 535e6e3

> 本页保留 207 项测试时的接口、阻塞项和复跑方式。后续实现及当前交付范围见[六槽运行、恢复与验收](NATIVE-RUNTIME.zh-CN.md)。

本次把 v8 的 CP 固件侧推进到可共同链接、可执行原指令验证的组件实现：绝对矩阵／CC1、Gamma 默认表保护、代次队列、残差绑定、提交前检查及只读映射。**四阶段统一提交与完整原生恢复仍未完成，尚无新的可安装 v8 DAT。** 本页是固件开发交付说明，不是刷机指南；现有 2.53 继续使用 v6/v7。BIN Studio 1.1.0-rc1 的原发布附件与构建身份保持不变。

## 这次具体改了什么

| 部分 | 实现 | 验证的实际边界 |
| --- | --- | --- |
| 矩阵／CC1 | 原消费者执行一次后，用配方内固定记录重建绝对系数；保留动态行和、实际 CC1 调整和原优先级分支；修补 12 个实际 BL 调用点 | 原消费者与调整 helper 执行真实指令；执行中改变全局基底的负控不能改变已接纳的配方系数 |
| Gamma 兼容 | 独立保留原 52 行与 12 行自定义索引表；旧 BIN 清除 native pack 时不再清除默认回退依赖的表 | 六槽、两域的清除／重新装入回归；原 52 行 selector 边界保留 |
| 包分类 | 明确 INVALID、LEGACY、RESET、RESIDUAL_ONLY、NATIVE 五种状态 | 只有整个 native pack 全零且旧载荷合法才进入 LEGACY；损坏的新包不能悄悄借用旧色表 |
| 生命周期 | 队列记录按值携带 epoch，实际任务返回与入队拒绝分别记账；过期回调不能完成新代；外层 bank 发布可延后 | 原生 28 字节队列记录、入队失败 completion、过期回调及 bank 尾部；完整 worker 尚未验收 |
| 残差与提交 | 绑定实际 context／代次，检查实际 1215 字节和 FNV，原 descriptor 三次写入完成后记阶段；在 getter 与 prepared 归并前检查资格 | 真实残差校验、descriptor、Gamma builder 与构造状态的拒绝用例；不是完整生产者验收 |
| 只读与布局 | 原生 mapper 将 18 页数据设为只读不可执行、4 页代码设为只读可执行；状态区保留可写；共同链接所有组件 | 完整页表比较、原寄存器／标志保留、源字节与区间不重叠；未模拟物理 MMU／缓存 |

当前源码入口为 [`tools/native_recipe`](../tools/native_recipe/)，具体报告和交叉审阅见 [固件侧证据目录](../research/native-bin/firmware/README.md)。统一检查入口为 [`scripts/verify_native_firmware.py`](../scripts/verify_native_firmware.py)，它不会探测或连接相机、写物理 SD、签名 DAT 或发放能力描述符。

## Gamma 回退修复的原因

上一组件原型把 Gamma 引用改向 native pack 内的扩展表，但 AP 在切回旧 v6/v7 时会清零整个 native pack。这样默认 Gamma 回退也可能读取零指针。新实现将静态表放在 CP 文件偏移 `0x1b400..0x1bb00`，超出 AP 可变窗口 `0x8000..0x1b280`，并保留原 selector 的 52 行范围。只有已接纳的 callback 才在 selector 返回后选择自定义行 52..63。

完整 Gamma 比较使用原生 ST 行的数据替换作为参考。参考输出携带原索引 0/10，自定义输出携带 52..63；先逐值验证 `output+0x10/+0x14`、`aux+0x18/+0x20` 四个索引字，再仅重定位这四个字，对其余及完整输出作逐字节比较。没有把差异区间整体掩掉。失败回退与切换回归不需要这种重定位，输出直接逐字节相等。

六槽 × 两域共 12 组在同一模拟内存中连续运行“native pack → 全零 pack → native pack”，没有在代际之间清空输出／aux 缓冲区。此测试验证组件不会依赖已经被清空的表，不代表在真实机身上热换 BIN；实际 AP 文件安装后仍按冷启动路径加载。

## 绝对系数与恢复范围

旧原型用运行中的基底加 delta，并在组件前后比较基底；这不能消除执行中基底变化的窗口。新绝对消费者从已校验的配方记录恢复作者指定系数。矩阵保留本次原生调用取得的动态行和；CC1 捕获该次真实调整函数的结果，避免再调用一次、读取失效栈或重新读取全局系数。记录及绑定的生命周期仍由上层代次机制负责。

原矩阵、CC1 的临时输出会立即被调用方继续加工，因此备份 54／48／32 字节不能撤回完整颜色工作。备份只作为组件证据，不是整套恢复实现。目标恢复路径是丢弃失败代，通过真实调度再生成一整套原生参数；只有真实 worker、必要阶段及后续收集都完成，才允许清除恢复待办。

现有 v8 数据 ABI 的 activation 描述仍包含运行时基底相等条件；本次绝对消费者是对该运行时策略的实验性改进，没有修改既有 v8 文件或已发布制作工具的 ABI。今后发放能力描述符之前，还必须明确数据格式与运行时契约的版本关系及迁移规则，不能用旧 ABI 摘要冒称新策略已获得完整兼容验收。

## Mac / Windows 离线复跑

使用本次源码的完整 Git checkout。需要 Python 3.12、可用网络与依赖安装空间；不用相机 USB 驱动。自动准备输入会下载已公开的固定 2.52 DAT（约 1.14 GB），完整校验后提取并重建精确 2.53 CP，临时解密／提取还需额外磁盘空间。不是从任意本机相机或 SD 寻找素材。

macOS，在仓库根目录运行：

```sh
python3 -m venv .venv-firmware
.venv-firmware/bin/python -m pip install -r requirements-sd-lut.txt
.venv-firmware/bin/python scripts/verify_native_firmware.py --output build/native-firmware-mac
```

Windows x64 PowerShell，在仓库根目录运行：

```powershell
py -3.12 -m venv .venv-firmware
.\.venv-firmware\Scripts\python.exe -m pip install -r requirements-sd-lut.txt
.\.venv-firmware\Scripts\python.exe scripts/verify_native_firmware.py --output build/native-firmware-windows
```

输出目录必须是新目录。若已有精确 2.53 `cpapp-b.bin`，可追加 `--cp "文件路径"`，避免下载；必须命中 SHA256：

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

脚本检查固定的 pytest、Unicorn、Capstone、pyelftools、Zig 版本，执行全部指定 CP 测试；任一失败、错误或跳过都会终止。`verification.json` 记录实际平台、源码文件摘要、Git HEAD、工作区是否修改以及计数；`tests.xml` 与 stdout／stderr 保留明细。组件用例、完整函数执行次数与 pytest 项数是不同单位，不能相加当覆盖率。

如只需复核共同布局，macOS 使用同一虚拟环境运行：

```text
.venv-firmware/bin/python -m tools.native_recipe.cp_bundle --cp <精确2.53-CP路径> --json <新的layout.json路径>
```

Windows 将命令开头替换为 `.\.venv-firmware\Scripts\python.exe`。

此命令只输出 JSON。组合布局里所有 callback 都链接到实际组件，区间碰撞、未放入代码片段、覆盖旧载荷／native pack／能力描述符都会拒绝。`installable=false`、`joint_runtime_accepted=false` 是实际验收状态，不能自行改为 true 来启用安装。

双平台工作流为 [native-firmware-components.yml](../.github/workflows/native-firmware-components.yml)。它在 macOS arm64 和 Windows x64 宿主运行相同的 ARM 指令模拟；宿主原生运行不等于相机硬件运行。该工作流没有发布 DAT 的步骤。

固定提交 `535e6e3` 已在 [run 48942274846](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48942274846) 的两平台各通过全部 207 项测试，零失败、错误、跳过；43 份受测源码与七个组件机器码摘要一致。Windows 原始 stderr 出现模拟器宿主异常诊断，随后以未变更的源码及依赖完成独立开关对照和同套测试复跑。原始日志、对照结果、解释范围及多智能体复核均保存在 [CI 证据与复跑说明](../research/native-bin/firmware/ci/README.md)，没有把诊断控制当作整机验收。

## 尚未闭合的三个边界

1. **真实调度与完整重生成。** `nc_begin` 必须在真实接纳之后、两个 worker 之前挂接。完整 `351780`／`23CF10` 的实际执行、合法缓存复用和失败后的强制原生重排还未完成验证。不能向状态表填入 RETURNED 或阶段成功来代替执行。
2. **不同队列之间的收集排他。** 参数生产者使用 `0x1a69478`，结果收集器使用 `0x1a694f8`。短状态锁保护计数不串代，并不等于整个收集／合并／应用过程已经排他。
3. **所有视频读取入口与发布顺序。** 已跟踪事件 `2B` 的 bit `0x40` 及一条等待路径，但读取端还有 `4C30EC`、`B2B3C0`、`B2B892` 三个入口，尚未证明全部被同一提交规则约束。不得把相邻的颜色／Gamma apply 调用视为帧边界原子切换。

这些是固件实现和证据上的具体缺口，区别于“代码已经完成、只等真机验收”。当前不发行新 DAT、不启用 v8 能力描述符，也不将组件片段拼接进可刷机包。后续先关闭上述缺口，并明确绝对消费者的 ABI／运行时契约迁移，再重建 DAT、核对 AP 持久化与 CP 能力绑定；用户连接相机后，补充调度轨迹、实际恢复及图像验收。NC、4K/60、S35 关闭的既有现场场景仍须单列复验。

原生 DCP/CUBE 联合拟合仍另需经验证的 A7CR 像素模型与标定样本，本次固件组件更新不能替代该颜色证据。

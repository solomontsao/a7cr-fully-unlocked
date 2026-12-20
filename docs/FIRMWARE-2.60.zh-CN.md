# A7CR 2.60 与 BIN Studio 配套使用说明

**先在电脑上制作并检查新 BIN，再考虑升级 2.60。** 新构建只接收 **v8 revision 2**。目前交付的是制作示例、检查工具和通过离线测试的组件。**尚无 2.60 的可刷 DAT。请保留现有机身版本、原卡和可用的旧 BIN。**

[下载离线准备包](examples/sd260/A7CR-2.60-offline-kit.zip) · [下载 Mac 和 Windows 版 BIN Studio](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) · [本轮联测与限制](FIRMWARE-2.60-RUNTIME.zh-CN.md) · [启动与恢复故障表](FIRMWARE-2.60-BOOT-RISKS.zh-CN.md) · [独立记录核对工具](FIRMWARE-2.60-OBSERVATION.zh-CN.md) · [以前的 2.60 对照记录](https://github.com/solomontsao/a7cr-fully-unlocked/blob/a9695ecbe8db5c18ee32e558375bf2076a0c92dd/docs/validation/sd260/README.md)

**已安装 2.70 的机身请遵循[停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)，保持机身和卡的现状。** 下面的桌面操作只处理电脑上已有的文件副本。不要用这个包试刷、换卡或降级。

## 先认清版本

| 使用场景 | 固件身份 | 可用的 BIN | 现在可以做什么 |
| --- | --- | --- | --- |
| 正在使用已发布的 2.53 | [原发布页 firmware-v2.53](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53) | v7 随包示例，或原有 v6 | 沿用[原版操作说明](FIRMWARE-2.53-SD.zh-CN.md)，保留当前卡 |
| 准备新版 2.60 | 2.60 是本次候选构建标识，尚无安装包 | **仅 v8 revision 2**，经 BIN Studio 1.1.0-rc3 制作和回读 | 备份旧项目，在电脑上制作、检查并另存新文件 |
| 做格式对照 | 桌面编辑器支持多种修订 | v6、v7、v8 revision 1 或 3 均不能用作 R2 新输入 | 单独存档，重新从 revision 2 项目制作 |

固件目标版本 **2.60** 即 2.6。早期验证分支使用过「2.53-R2」这个临时名称。**R2 指 BIN 的 revision 2**。如果已经使用该分支的示例工程，请直接另存，用下方的 2.60 检查页复核最终 BIN。工程、示例和复位文件的字节均未变化。请勿只凭文件名、图标数量或文件长度判断。三种 v8 都是 191,452 字节。文件中没有可认证的编辑器版本字段，加载器核对的是完整格式和契约。BIN Studio 负责制作滤镜，Firmware Studio 1.1.0-rc4 是另一款应用。

原版 2.53 的 `BODYDATA.DAT` 长 1,140,252,120 字节，SHA-256 是 `27b037f52d113d32f23a397dbaf7f063a4fbde7f79c781f73b4582021e22dadd`。它不能加载 v8。请勿给原 DAT 改名、搭配下面的示例刷机或尝试同版本覆盖。新版发布时还需明确可升级的起始版本和新 DAT 的校验值。

## Mac 和 Windows 如何准备

1. 在电脑上保留正在使用的 `A7CR6.BIN` 和 `.a7crproject`。为 2.60 单独建目录，整个准备过程无需连接相机、插卡或安装 USB 驱动。
2. 从 [BIN Studio 1.1.0-rc3 发布页](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) 下载对应包。macOS 14 及以上的 Apple Silicon 选 DMG，Windows x64 选便携 ZIP 或安装 EXE。核对同页 `SHA256SUMS.txt`。平台限制、安装步骤见[双平台说明](BIN-STUDIO.zh-CN.md)。
3. 解压离线准备包。该 ZIP 的 SHA-256 为 `c6e111326f0e96f6cdb890b10deaf9495eede86cda28fcde45d696678e60f280`。在 BIN Studio 中点 **文件 → 打开项目**，选择 [six-slot-r2.a7crproject](examples/sd260/six-slot-r2.a7crproject)，随即选择 **文件 → 项目另存为**。不要覆盖原示例。
4. 用示例原样导出时不必重新导入配方。更换滤镜时，点 **导入原生配方**，选择同为 revision 2 的原生槽位 JSON。**导出原生槽位** 保存配方、基础残差和强度，不包含名称、短码及原图。导入时会按当前槽号和短码重绘标签，请再次核对四种视图。只导入[裸配方 JSON](examples/recipe-v8-r2.json) 会把该槽残差置零。要保留原图请备份整个工程。
5. 调整 **整套参数强度**。保存项目以保留强度基底。选择 **v8 · 原生配方 + 24 图（离线）**，点击 **导出六槽 BIN**，保存到电脑的新目录，文件名为 `A7CR6.BIN`。
6. 打开准备包中的 [A7CR-2.60-check.html](tools/A7CR-2.60-check.html)，把刚导出的 **BIN 文件** 拖进去。也可下载该页的原始 HTML 再用本地浏览器打开。检查结果必须显示 **v8 revision 2**。逐槽核对原生记录、残差、名称、短码和四种标签图。用默认工程原样导出时应显示 6 / 6 槽含原生配方，24 / 24 张标签图。只有实际导出字节变化，文件摘要才会变化。
7. 将项目、成品 BIN 和 SHA-256 一起保存。**做到这里先停在电脑上。** 这次没有可配套安装的 DAT，也没有执行真机操作。待发布页提供匹配的新构建后，再按同一构建的制卡、升级和回读步骤操作。

**看到 RC3 提醒「现有 2.53 固件请使用 v6/v7」是正常的。** 这句话指向已发布的旧固件。准备 2.60 时仍选择 v8，并在导出后复核 revision 2。Mac 上的界面回放已验证，六槽强度调到 0% 后另存工程，重新打开这份工程再调回 100%，可得到与原示例完全相同的 BIN。

## 会改变结果的选项

| 操作 | 结果 | 准备 2.60 时怎么做 |
| --- | --- | --- |
| 新建普通工程，只在导出时选 v8 | 实测会得到 revision 1 | 优先从 R2 示例开始。要迁移旧版，先点「导入 BIN」重新打开导出的 v8 revision 1 文件，再选「文件 → 迁移旧 v8 原生配方契约」，另存并导出。只选格式不会改变原 v7 工程。原先只有色表的槽迁移后仍只有残差，迁移不会凭空生成原生配方 |
| 启用参数 21 | 工程进入 revision 3 | 请勿点选。机身侧的实验策略用 R2 中已写入的参数 0 目标。已转换就打开原 revision 2 副本重新导出 |
| 普通 DCP / CUBE「仅色表转换」 | 清除该槽原生配方，替换残差。包仍可能显示 revision 2 | 普通转换只拟合色表。重新导入槽位 JSON 会覆盖刚转换的残差，不能靠顺序导入实现联合拟合 |
| 清除原生配方 | 移除原生记录及其强度基底，保留当前残差 | 检查页可能显示「仅残差」 |
| 整套参数强度调为 0% | 该槽有效原生记录和残差都清零 | 检查页应显示「复位」。要恢复原强度，在保存的项目中调回原百分比后重新导出，示例原值为 100% |

清除全部配方基底后，首次导入的新配方可改变工程修订号，请再次检查导出结果。

**完整复位**需要六个槽均无原生记录且残差全部为零。要保留标签请调到 0%。「重置本槽」会用空白槽替换内容并重绘标签。示例工程的 [六槽复位对照文件](examples/sd260/six-reset-r2.BIN) 仍有合法的 R2 文件头和全部标签。它用于核对滤镜参数，不会恢复原厂固件或抹掉自定义名称。拔卡、提供旧 BIN 或清空文件均不等同于复位。只保留 0% 导出的 BIN 无法找回配方基底。重新导入这个 BIN 即使显示 100%，也只是空表的 100%。仅残差槽的滑块叫「色表强度」。请勿将复位文件覆盖到工作目录里的原件上。

## 示例的实际内容

[六槽示例 BIN](examples/sd260/A7CR6.BIN) 使用同一份参数 0 演示配方，六套不同残差和 24 张图直接来自原 2.53 随包资产。该组合用于验证传输和恢复，未对六个风格逐一做联合拟合或实拍标定。

| 槽位 | 短码 | 非零残差系数 / 1,215 |
| --- | --- | ---: |
| 1 | X1D | 980 |
| 2 | 5207 | 750 |
| 3 | TEL | 1,200 |
| 4 | M9 | 1,181 |
| 5 | NC | 1,197 |
| 6 | RN | 1,195 |

- 原样导出示例的 SHA-256 为 `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3`。
- 六槽强度 0% 的 SHA-256 为 `30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e`。

## 可选的命令行复核

在仓库根目录使用 Python 3.12。Mac 可将 `python` 换为 `python3.12`，Windows 可换为 `py -3.12`。以下制作和文件检查只用标准库。输出目录应当是新目录。

```sh
python -I -B -S scripts/make_sd_260_example.py --output R2-example
python -m bin_studio --cli inspect R2-example/A7CR6.BIN
python -I -B -S scripts/check_sd_260.py R2-example/A7CR6.BIN --require-all-native
python -I -B -S scripts/check_sd_260.py docs/examples/sd260/six-reset-r2.BIN --require-full-reset
```

检查自己的成品时将路径换成导出的文件。普通检查省略最后的选项，适用于混合槽位。`bin_studio --cli inspect` 可查看 `native_slots` 和 `native_active`。用 `scripts/check_sd_260.py` 核对 `format_version=8`、`native_contract=2`、`native_recipe_slots` 及每槽 `mode`。六槽全有原生记录时 `active_mask=63`。该数字不能证明残差非零。`.a7crproject` 可能包含为恢复强度而保存的基底，最终状态以导出 BIN 为准。

`parameter21_custom=false` 只说明文件没有单独写入参数 21 的配方，`parameter21_scope` 为 `authored_file`。`runtime_profile21_verified=null` 表示仅凭文件无法判断机身采用的运行策略。

校验器可附加 `--dat 文件路径` 识别原版 2.53。当前没有可配套的 2.60 DAT，因此原版和未知摘要都返回非零退出码。仅检查 BIN 返回 0 表示文件符合所选条件，不能据此判断可以安装。

## 诊断版本与实际生效范围

离线回放中，2.60 的启动记录和 SD 记录均写入版本码 `0x00000260`。启动记录使用 schema 1，SD 同步记录使用 schema 3。正常、拒绝旧 BIN 以及无卡恢复均核对过版本。找不到 BIN 所在盘时只保留内部快照，不会再为日志额外探卡或写入默认盘。卡上的旧记录可能保留。已打开 BIN 的盘即使文件无效，也可能收到诊断记录。挂载恢复校验失败时最终状态为 `-184`，会停止卡日志导出，已经提交的内容可能仍在。中途断电可能没有最终记录。日志中的版本是写入日志的组件版本，不能证明已安装固件或滤镜生效。

原先的回放中，参数 21 会触发错误 14 并恢复原生。本分支的 2.60 实验策略保留 R2 原始数据，在运行时核对 Gamma 域、矩阵和 CC1，提交前再次确认。参数 0 和匹配的参数 21 各六槽均通过离线回放。输入不匹配时拒绝本代，仍执行整套恢复。实机参数号与视频规格的对应关系尚未确认。

五个备用显影入口处理过的帧不再沿用主路径的颜色代次。受测接收器不再因旧 CPU 回执跳过发送。核间同步和传输成功时会重写全部八段残差色表。CPU 侧回执只记录软件复制。准备包中新增的 `isp_observation.py` 供研究人员核对独立活动区记录，普通制表只需 BIN Studio 和本地检查页。原版组件缺少新版能力声明，完整启动、备用显影到屏幕及编码器的对应关系、真实 ISP 锁存和实拍均未验收。详见[本轮验收记录](FIRMWARE-2.60-RUNTIME.zh-CN.md)。真机验收另行安排。

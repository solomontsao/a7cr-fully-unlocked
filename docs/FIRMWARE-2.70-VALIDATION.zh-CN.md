# A7CR 2.70 固件软件验收

[固件发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.70) · [使用说明](FIRMWARE-2.70.zh-CN.md) · [连接相机后的计划](FIRMWARE-2.70-ACCEPTANCE.zh-CN.md) · [双平台制作工具验收](validation/recipe-studio/2.0.0-rc1/README.md)

2.70 的固定成品使用 v9 / native contract 4，与 Recipe Studio 2.0.0-rc1 配套。固件的 8 项附件与制作工具的 9 项附件均已发布并核对。[正式发布 run 49540580534](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49540580534)成功，标签指向 `421f49b93e6e9eee8bc893fa22a0829c9d3b4d38`；[发布回执](validation/sd270/publication/PUBLICATION.json)和[公开资产复核](validation/sd270/publication/release-api-verification.json)记录精确身份。**真机安装、ISP 生效、照片/视频和硬件恢复均待连接后验证。** 此页区分软件原生执行、指令回放、真实临时文件系统与机身行为，不相互替代。

## 精确输入与成品

原始输入为已发布 2.53；成品的制作及检查记录见 [build-report.json](../research/sd-lut/2.70/build-report.json) 和 [firmware-validation.json](../research/sd-lut/2.70/firmware-validation.json)。组件候选由 b14be2a 源码生成，最终软件验证与公开复核入口固定为 `791230c66b49ce367d17fa63d20a3cf08250e249`；最终运行会重新生成并比较整个 CP、AP、worker 与默认 BIN，不能用提交接近或测试同名代替字节身份。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| BODYDATA.DAT | 1140252120 | `08856b3be93531817a5717fba92518b5d56c7c339c9b6e762a6b608580aa9d0f` |
| 解密明文 | 1135797248 | `d182adb77a04beb534555fe650e9c70ce6b5e6f4a63f271b8f8b5064f7be4e34` |
| CP 完整镜像 | 18085024 | `1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943` |
| AP 完整镜像 | 99960744 | `005f129913e7aa4aa31bc93faf9ef9c8ad41c1a933fc74b3c2d5f5f5651786a8` |
| 默认 A7CR6.BIN | 190684 | `abc967bfd716a2f408c35e925a35efd22ebe61b3427b74ecb07ac143587f10c9` |

完整 DAT 校验包含 ILCE-7CR、2.70、研究签名、1113527 个加密块、明文摘要与读取前后文件稳定性。固定重建保留现有容器及签名，并要求结果逐字节命中上述摘要；没有生成任意固件或修改 updater 的接口。

## 原生测试与独立审阅

**三组远端完整验证均已通过 1422 项唯一测试，零失败、错误和跳过。** [run 49519706318](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49519706318)对应 Mac arm64、Windows x64 常规和 Windows x64 独立对照。三组均执行同一组 57 个模块，绑定 1005 份源码；测试身份摘要为 `8b1c214c77ae86144971566f3df0ba39ef1e46b9b8a6327ce025b97423b2c8d7`。16 个组件机器码、完整 CP/AP、worker 代码、默认与 RESET 工程/BIN 的输出一致。

| 原生运行 | 唯一测试 | 失败 / 错误 / 跳过 | 标准错误流 |
| --- | ---: | --- | --- |
| macOS arm64 | 1422 | 0 / 0 / 0 | 0 字节 |
| Windows x64 常规 | 1422 | 0 / 0 / 0 | 8531985 字节，1990 条访问异常诊断 |
| Windows x64 独立对照 | 1422 | 0 / 0 / 0 | 0 字节 |

Windows 常规运行的原始诊断完整保留。独立 on/off 探针分别出现 1/0 条诊断，寄存器与内存结果相同，非法读取仍均抛出 `UcError`（errno 6）；没有关闭模拟器的非法访问检查。CPython 与 Unicorn 的 Windows 异常处理顺序可以解释受控探针的现象，**不能据此逐一归因常规运行的全部 1990 条诊断**。详见[官方源码分析](validation/sd270/windows-faulthandler-official-source-review-791.md)。这部分是宿主仿真证据，不是相机运行日志。

worker 中间 ELF 含调试及构建环境信息，整文件摘要并不跨主机一致；安装到实际 AP 的 `.code`、完整 AP 及相应布局语义一致。单组件报告的 `component_only` 等字段描述该报告范围，完整映像验证另行记录，不将其解释为真机安装或硬件激活通过。

[本机最终 791 源码验证](validation/sd270/local-macos-verification.json)已通过 57 模块、1422 项唯一测试，零失败、错误和跳过；16 组件及完整 CP/AP/worker/BIN 与固定成品相符，stderr 为空。此运行使用 macOS arm64 / Python 3.12.15，不能冒充 GitHub 上的 Python 3.12.10 原生工件。取消的 b14 构建及本机历史 937 项测试不计入本次最终验收。安装包的 100 项测试与固件指令测试属于不同闭包，不将它们相加伪装为独立固件覆盖率。

## 发布证据保真

交叉审阅发现旧发布检查器会重写 Windows JUnit 的 CRLF，造成原始摘要与归档文件不一致。修正后的发布器在临时副本上解析 XML，检查前后和打包前核对原文件集合与摘要，原始 ZIP 也再次校验。Mac、Windows 常规及对照归档的 15、15、24 个文件经重新检查与打包后逐字节保留。

此修正不改变已测原生固件或制作工具。冻结源码仍为 `791230c`；仅发布器、发布专项测试、发布工作流三份文件单独审阅，通过 `publication_source_sha256` 同时绑定发布请求、三份独立审阅及发布回执，其余关键源码和文件集合严格匹配原生工件。发布专项的 34 项回归覆盖证据保真、缺失/错误 JUnit、摘要及集合变动、额外脚本和原生源码变化等情况。

[独立 Linux 发布预检](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49538179977)已通过 34 项专项测试和三份原始工件保真检查。检查的发布修正源码为 `a12d43ec0af2219e599947e7e12f10d1d90cbc63`，维护工作流提交另列于[工件元数据](validation/sd270/publication-preflight/artifact-metadata.json)；[验收回执](validation/sd270/publication-preflight/acceptance.json)、[逐文件摘要](validation/sd270/publication-preflight/preflight.json)及原始 JUnit/输出均已归档。正式发布在其实际标签提交上再次通过 34 项专项测试、临时 Ext2 六项检查与固定 DAT 完整审计，见[正式运行身份](validation/sd270/publication/artifact-metadata.json)、[原始 JUnit](validation/sd270/publication/tests.xml)和[同次 Ext2](validation/sd270/publication/ext2.json)。发布回执中的 `source_commit` 指原生构建源码，`release_commit` 指带文档和发布编排的标签提交，两者通过精确摘要绑定。

## 固定文件的完整性检查

公开复核工具从两个固定明文提取分区，独立重编 CP/AP、物化 70 项 UI，并分别检查完整分区和元数据。允许变化仅为 CP、AP、70 项资源、两个分区校验字段及 FDAT 版本/CRC；FAT 与 Ext2 分配、其他文件、尾部空隙、142 项 tar 成员顺序与元数据保持一致。

本次固定明文共有 193565 个变化字节，其中 n8 为 61856、n15 为 131689；实际变更和允许范围均保存于 research/sd-lut/2.70 的范围报告。完整文件比较与允许范围检查同时执行，不以“未发现多余修改”的人工概括代替逐字节检查。

AP worker 为 30672 字节，容量上限 32768；16 个 CP 组件按受审查布局编译并核对所有实际片段和入口。新包严格要求完整配方或 RESET，拒绝旧格式；旧事务日志的恢复仍先于新输入。测试覆盖完整持久化/回读、三处掉电模型、统一代次提交、取消/缺阶段/后期错误、整套原生重生成与帧数据寿命。

[Linux 预检 run 49523634675](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49523634675)已通过，实际审查源码为 791，维护工作流提交另行记录在[工件身份](validation/sd270/linux-preflight/artifact-metadata.json)。[六项 Ext2 检查](validation/sd270/linux-preflight/ext2.json)在新建临时 loop 镜像中验证硬链接保真、同 inode 重命名、持有旧 inode 时的重命名/删除、关闭后空间释放和目录增长复用；隔离及全部清理标志通过。[固定 DAT 重建](validation/sd270/linux-preflight/preflight.json)与[完整审计](validation/sd270/linux-preflight/audit.json)也通过。正式发布已在其自身源码提交上再次执行并绑定报告摘要。此处没有执行真实 AP journal 恢复、相机控制器、SD 驱动或实际掉电验收。

## 色彩与硬件边界

新默认六槽均为参数 0 的参考配方与零残差，不包含旧 NC 等六种风格。0% 恢复当前模式原生结果；正强度使用参数 0 配方基准，参数 21 下 0% 到正强度可能不连续。参数选择号与录制规格之间的真实关系留待相机验证。

Gamma 硬件初始化的完整异步链没有模拟到返回。已检查的是修改入口与原指令等价、保留原 BODY、实际 Gamma worker、四阶段统一处理和恢复；这些结果不证明完整 OS 启动、多核调度、ISP 锁存或实际录像正确。

DCP/CUBE 联合拟合使用明确的实验模型入口。当前没有经 A7CR 实拍标定的完整像素模型，模型留出误差不等于机内色差。制作工具保留 `actual_camera_accuracy_verified=false` 与 `native_fit_export_eligible=false`。此前 NC、4K/60、S35 关闭的横线场景仍需合法新配方与原始视频复验。

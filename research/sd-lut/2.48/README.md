# 2.48：从 BIN 同步名称、全部已定位图标与 CP 表

[使用与升级说明](../../../docs/FIRMWARE-2.48-SD.zh-CN.md) · [2.48 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.48) · [原 2.47 研究和差异](../2.47/README.md)

## 核对结论

原 2.47 的 68×6 长名和槽位与 BIN 对应；12 个普通 / 选中图标全部存在像素差异，原因是 DAT 另用字体绘制。原加载器不负责紧凑与纵向图标，所以只调整静态 DAT 不能满足以后换任意合规 BIN 的需求。

2.48 默认资源与随包 BIN 统一，运行时以新 BIN 为来源同步 71 个文件目标：68 个横向 / 纵向语言文件、两个图像文件、一个 CP 窗口。长名 408 条；普通 / 选中各六条复制原载荷；紧凑六条从选中图派生；纵向六条从普通图派生。缩放为完整 70×35 → 58×30 最近邻，stride 64 的右侧填充清零。无需预设名称或字体。

| 文件 | 目标记录 / 内容 |
|---|---|
| string_*_horizontal / vertical.uxc，68 个 | 0x0200ab2c..0x0200ab31 长名，其他活动字符串不改 |
| image_00_32_IPSX.uxc | 0x6c5+k、0x8ef+13k、0x181a+13k，k=0..5 |
| image_01_32_IPSX.uxc | 0x13a3+k，k=0..5 |
| /cp/cpapp-b.bin | 保留 0x8000 的 A7L6 / version 8 B；更新 0x8008 的 24 B FNV 和 0x8020 的 7290 B 表 |

image_02 未发现上述六槽记录。此处“全部视图”只指已定位的四类 24 个窗口。格式约束不能识别图像中的文字或判断色表风格；BIN 制作者仍须让各槽名称、画面和表的语义对应。

![从 BIN 得到的四类图标](icons/contact-all.png)

## 新 worker 与现有固件的关系

- 源码：[sync_core.c](../../../tools/sd_lut/runtime/sync_core.c)、[sync_worker.c](../../../tools/sd_lut/runtime/sync_worker.c)、[链接脚本](../../../tools/sd_lut/runtime/link.ld)。工具路径均以仓库根为准。
- AP 基底 SHA：`aeb71d5dc1e74bde4396dc086c414d752a407145369a49d9e3cdaa53ae9e934b`。仅描述符 `0x3e902f8..0x3e90308` 改为 `A7C2H001A7CRIC02`，worker 替换 `0x3e90310..0x3e9385c`。线程创建器、原两个透明钩子、原标签映射和 68×42 B 路径表保留。
- 固定 Zig 0.13.0，AArch64 Linux、无 libc、无动态重定位；代码 12,886 B，SHA `1d2d69c3a80b1d139834b807c67fdda79fb31a141fda2b4f2ab490a3b9ef3e90`，位于 13,644 B 原区域内。宿主 Mac / Windows 编译结果须等于此摘要。
- 继续使用 Sony SD VFS 的 open/read/close，相机 Linux 文件访问使用固定 syscall。无挂载 / 重挂载、自动重启、USB 或 updater 写入指令。原进程单次启动保护保留；是否需要进入特定菜单触发及首次刷新时机必须现场核验。
- 资源读取限制 32 MiB，验证 UXC 表、尺寸、偏移、全活动记录、固定目标、无链接和文件身份；BIN 校验三处 CRC、名称、冗余短码、系数范围及 12 图解码。实际资源布局未知则拒绝。
- 名称和图像新增有界专用尾部并重用：`A7CNAME2` / `A7CBANK2`。更新后文件大小稳定，重复更换不无限增长。

## 事务、恢复与边界

先读取并规划全部目标，再创建 `/usr/share/app/.a7cr-sync2.journal`，保存各文件旧 / 新长度、CRC 与 BIN CRC。对每个变化资源创建备份与 stage，保留 mode / uid / gid、fsync 并逐字节回读；所有 stage 完成才开始 rename 提交。CP 所在 FAT 分区剩余空间不足以同时容纳两个完整 18 MB 副本，因此在 /usr 保存其 7322 B 窗口备份和 stage，只对 CP 的后 7314 B pwrite，并在最后提交。

提交后回读所有目标，再以原子 rename 标记事务 committed，最后清理备份。下次启动先处理日志：prepared 回滚至旧内容，committed 验证新内容并继续清理。恢复成功后才读取新 BIN。没有新 BIN 也先完成旧事务恢复。未知资源、未知 sidecar、损坏日志、恢复失败都停止，不猜测修复。

CRC 用作事务内长度 / 内容状态识别，不是抗恶意碰撞承诺。正式输入与输出发布使用 SHA-256；同 CRC 但逐字节不同不会作为“无需更新”跳过。多个文件的 rename 与 CP 写入不能组成一个硬件级原子动作，运行中的 UI 也可能已缓存旧资源。用户应确认同步完成后再冷启动验收；不得宣传热插即时刷新或真实断电万无一失。

返回诊断为 `/tmp/jiritsu/a7cr.sync2.result`，用 [本地解析器](../../../scripts/inspect_sd_sync_result.py) 读取已保存副本。状态 0 表示文件同步完成，changed 0 表示输入与已有资源一致；负数保留失败位置。诊断不是机身显示或实拍通过证明。

## 可复核证据

- [runtime-validation.json](runtime-validation.json)：对 2.47 原始固件中实际提取且逐文件 SHA 绑定的 71 个资源执行编译后的 ARM64 worker；覆盖默认导入、重复启动、全新 BIN、ASLR、图像提交中断、CP 部分写入和提交清理中断。**关闭 CRC 加速**，并用独立 Python 资源读取器 / 像素规则及宿主 C 输出比对。
- [content-audit.json](content-audit.json)：另用现有 fwtool 的 ext2/FAT 读取器检查实际新固件，142 个 tar 成员仅 n8、n15、part_image.sum 三项变化；n15 1031 普通文件中 71 改变、960 不变；n8 只有 CP 文件改变；全部非目标活动字符串与图像载荷不变。新固件配随包 BIN 首次模拟为 status 0 / changed 0。
- [build-report.json](build-report.json)：AP 受限补丁范围、输入 / 输出摘要、ext2 分配统计、worker 源文件摘要与编译摘要。
- [firmware-validation.json](firmware-validation.json)：2.48 完整研究签名、容器、头、1,113,527 加密块和最终完整文件回读通过。
- 原生 macOS arm64 / Windows x64 测试记录随 Release `VALIDATION.zip`，包括 36 个新增运行时测试，合并格式 / 固件回归共 83 个测试与 26 个 subtest。具体系统、提交、跳过 / 失败计数以真实 CI 记录为准。

ARM64 emulator 使用内存文件系统和明确的 Linux / Sony VFS 模型。断电测试只模拟已完成 syscall 的效果，未模拟物理闪存扇区撕裂、坏块或相机 UI。**没有连接相机、没有写 USB / SD，没有完成真机升级、刷新、实拍或完整恢复验收。** 本次未新增多智能体复核，不把原材料里的历史 agent PASS 当作本版结论。

## Mac / Windows 离线复现

在 Python 3.12 环境安装 `requirements-sd-lut.txt`，从仓库根运行：

```sh
python -m pytest tests/test_sd_runtime.py tests/test_sd_lut.py tests/test_firmware.py -q
python -m tools.sd_lut.runtime.build --output outputs/runtime-build
python scripts/reconstruct_firmware_248.py --base /verified-2.30/BODYDATA.DAT --output /new-directory/BODYDATA.DAT
```

新 DAT SHA 固定为 `d2e1d455b2cebe46effb789c096b0ccbb73ce275cc857d9a7583badf76ab58f1`。差分从公开的固定 2.30 输入恢复本次签名后的精确 2.48 字节；无需私钥，不包含私钥。原 2.47 同样有独立重建器。若需要真实资源执行复现，可先用 `scripts/extract_sd_firmware.py` 解密固定发布物，再用 `audit_sd_firmware_248.py` 审核两份明文；详细参数见各脚本 `--help`。

这不是任意固件签名 SDK。新版本的首次签名使用用户原研究工程已有的本地签名流程；公开部分包含该次结果、源码、固定输入 / 输出证据和无私钥精确重建。不能将原 2.47 的签名套在任意改变后的数据上。

# A7CR 2.50：降低换 BIN 事务的空间需求

2.50 修复 2.49 完整换 BIN 时旧资源复制备份和新资源暂存叠加的空间限制。70 个 `/usr` 资源使用经身份与内容核验的同文件系统硬链接保存旧 inode；CP 窗口仍独立复制，保留全部预检、暂存回读、CP 最后提交、恢复日志与挂载状态恢复。

在默认资源完整 71 目标变化的同一案例中，预检门槛从 58072 个 1KiB 块降至 29579 块，继续计算目录项、新 inode、间接块和保留空间。不把所有第二次冷启动都描述成失败；相同 BIN 的 no-op、真实剩余容量和其他进程持有旧 inode 必须分别判断。旧 2.49 保留并标注已知限制。

相对 2.49，固件仅修改 n15 的 AP 和分区校验；71 个默认资源文件、n8 整分区、默认六表和配套 BIN 逐字节不变。继续兼容 v6 的大图/派生小图，以及 v7 的 24 张独立四视图图像。

预先未知旁车会被拒绝；固定旁车目录仍依赖每次启动的单 worker 独占。外部进程在预检后并发创建/改写旁车的所有权隔离尚未实现，这一继承边界不属于本次容量根因。

[完整 Mac / Windows 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.50/docs/FIRMWARE-2.50-SD.zh-CN.md) · [源码及证据](https://github.com/solomontsao/a7cr-fully-unlocked/tree/firmware-v2.50/research/sd-lut/2.50) · [既有 App 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)

`BODYDATA.DAT`：1140252120 B，SHA256 `0a797c10374813e54d4cf08cc91bc24565d40b291a7c0e448a5cb0ef2b22b676`。

`A7CR6.BIN`：136026 B，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。默认六槽仍为 X1D / 5207 / TEL / M9 / NC / RN。

DAT 与 BIN 放 SD 根目录，rc4 制卡只复制 DAT，BIN 要手工复制并回读。SD companion ZIP 不含 DAT。换 BIN 要完整关机换卡、核验本次同步日志，再冷启动检查各槽四视图和拍摄。已有指定 pin 且实时版本低于 2.50（包括 2.49）按读取核验后制卡升级；未知 updater、同版/高版仍停止。完整原厂 2.01 恢复沿用既有严格分阶段流程。

发布门禁包括同一提交的 Mac arm64、Windows x64 原生离线测试，Linux 全新临时 Ext2 镜像的硬链接/同 inode rename/open FD/目录增长核对，从固定 2.30 精确重建、完整 DAT 验签、独立单 AP 内容边界及真实资源 ARM64 执行。实际结果、测试数及计数口径见 `PUBLICATION.json` / `VALIDATION.zip`。测试数取 JUnit testsuite 聚合属性（含 subtests），并保留 pytest 原摘要，不以 XML testcase 节点数代替。

**研究预发布，真机验收待完成。** Linux 临时 Ext2、宿主原生工具、ARM64 模型和相机是四类证据；本次没有相机写入、菜单/缓存、实拍、真实掉电或完整原厂恢复验收，也不改既有 rc4 DMG / EXE。

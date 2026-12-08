# A7CR 2.49：六槽资源事务同步与 v6 / v7 双格式

2.49 针对独立审计发现的默认 `/usr` 只读、空间预算和初始日志中断边界，完善名称、图像与色表的统一事务，并加入 v7 的 24 张显式四视图图像。继续支持旧 v6 BIN 的 12 张原图和确定性小图派生。

- 全部 71 个目标先预检/暂存/回读，CP 最后提交；无卡启动也先处理已有事务。
- 受控挂载写入窗口与状态恢复，按实际变化计算块/inode需求；备份随事务清理。
- 初始日志原子安装，有界资源尾部，重复换 BIN 不无限追加。
- 默认 DAT 与随包 v7 BIN 的 408 个名称、24 张图和六张 CP 表一致。
- 相对 2.48 只改变 AP、两个图像资源及 n15 校验；n8 整分区不变。没有增加槽位或新色彩算法。

[完整 Mac / Windows 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.49/docs/FIRMWARE-2.49-SD.zh-CN.md) · [源码及证据](https://github.com/solomontsao/a7cr-fully-unlocked/tree/firmware-v2.49/research/sd-lut/2.49) · [既有 App 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)

`BODYDATA.DAT`：1140252120 B，SHA256 `1b691a51a09775358ae423b25f3626a92a5ecdf472c83c311315225aca5e0320`。

`A7CR6.BIN`：136026 B，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。默认六槽仍为 X1D / 5207 / TEL / M9 / NC / RN。

DAT 与 BIN 放 SD 根目录，**rc4 制卡只复制 DAT，BIN 要手工复制并回读**。SD companion ZIP 不含 DAT。换 BIN 要完整关机换卡、确认本次同步日志，再冷启动核对所有视图；不承诺热换即时生效。已有指定 pin 且实时版本低于 2.49（包括 2.48）按读取核验后制卡路径升级；未知 updater、同版/高版仍按严格检查停止。完整原厂 2.01 恢复沿用既有分阶段流程。

发布流水线要求 Mac arm64、Windows x64 原生离线测试通过，Linux 从固定 2.30 精确重建并验完整 DAT、独立分区/资源审计与实际 ARM64 worker 的真实资源模拟通过，再核对 draft 全部资产 digest 后公开。实际提交、环境、计数和摘要见 `PUBLICATION.json`、`VALIDATION.zip`、`SHA256SUMS.txt`。旧 2.47/2.48 及 rc4 附件保留。

**研究预发布，真机验收待完成。** 未连接相机、未写 USB/SD；未声称完成相机安装、缓存刷新、实拍、物理断电或完整恢复。模拟恢复不等于硬件原子提交。Mac/Windows 原生工具验证也不等于真实 UAC/sudo 或设备操作已验收。

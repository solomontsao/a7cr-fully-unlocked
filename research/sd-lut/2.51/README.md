# 2.51：保留 2.50 事务的 SD 诊断

[下载研究预发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.51) · [完整 Mac / Windows 使用说明](../../../docs/FIRMWARE-2.51-SD.zh-CN.md) · [日志格式与解析工具](../../../docs/SD-DIAGNOSTICS.zh-CN.md) · [发布验收记录](../../../docs/FIRMWARE-2.51-VALIDATION.zh-CN.md)

2.51 从固定 2.50 DAT 构建，借鉴 d3 将诊断保存到外置 SD 的方式。新增 256B `A7CSDG01` 快照，记录 18 阶段、首个失败及目标、原始/回滚/挂载恢复状态、BIN 版本/长度/整文件 CRC、块与 inode 预算。未引入 d3 的提前 CP 写入、长期 `.original` 备份、较低空间门槛或追加资源布局。

## 内容边界

事务逻辑与 2.50 相同：全部 71 目标预检；同一 Ext2 内 70 个资源采用经过校验的硬链接备份；CP 窗口独立复制；全部新内容暂存、fsync、回读后才提交，CP 最后；原子 journal 和提交标记；无卡也先恢复旧事务；结束时恢复入口挂载状态。容量公式、间接块、目录/inode 检查和 1MiB 余量均保留。

AP 的四个允许修改区间为 marker `[0x3e902f8,0x3e90308)`、两个 BL `[0x3e958b8,0x3e958bc)` / `[0x3e959cc,0x3e959d0)`、新 worker `[0x3e96000,0x3e9e000)`。新区域在固定基底为 32KiB 全零 RX 映射；原 2.50 worker 字节与两个寄存器保护跳板均保留。静态引用扫描没有发现对新区域的原有引用；此结论不证明任意外部模块或运行时计算地址都不存在，见 validation 的独立报告。

新 worker 为 23644B，SHA-256 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902`。只有 n15 的 AP 与分区校验改变。68 语言、2 图像、CP 共 71 个默认资源以及整份 n8 不变；公开审计还独立检查 n15 的 AP 物理块允许范围以外逐字节相同。默认空闲块 59690、空闲 inode 186512 保持不变。

`BODYDATA.DAT` 为 1140252120B，SHA-256 `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`。`sd/A7CR6.BIN` 与 2.50 完全相同：136026B，SHA-256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。仍兼容 v6 的 12 图派生与 v7 四视图 24 图。`reconstruction/` 从固定公开 2.30 重建已签名的精确 2.51 字节，不包含私钥，也不是任意签名器。

## 证据与复现

- `build-report.json`、`firmware-validation.json` 绑定 DAT、明文、分区、AP、worker、完整签名与全部加密块。
- `content-audit.json` 绑定 142 个 tar 成员、n15 的 1031 个普通文件、71 个资源、完整 n8 以及 AP 到 Ext2 物理块的修改边界。
- `runtime-validation.json` 保留 33 项实际资源/实际 ARM64 测试，包括固定 2.49 worker 与本版的 5 个双向 journal 恢复案例。
- `diagnostics-validation.json` 执行真实 CRC 指令，覆盖 35 种诊断场景，验证日志故障不改变事务目标、预算和挂载结果，且首个失败不被回滚/挂载恢复覆盖。
- `fixtures/legacy-250-worker.elf` 归档已发布 2.50 worker，直接绑定其 AP 字节；额外 5 项实际 2.50↔2.51 兼容测试，不重新编译历史版本来冒称已发布实现。
- `validation/` 保存多智能体独立 SD ABI、代码空间及诊断复核；Release `VALIDATION.zip` / `PUBLICATION.json` 保存同一源提交的 Mac arm64、Windows x64、Linux、真实 Ext2 和精确重建门禁。

完整命令见使用说明。历史 2.50 及更早的源码复现要 checkout 对应不可变 tag；当前 runtime 编译的是 2.51。

## 诊断与硬件边界

日志阶段只在内存记录，事务结束并尝试还原挂载后才写 SD；Sony Create|Truncate 模式单次写 256B 后 close，未额外调用 Fsys_Flush，不声称已经物理落盘。SDK 返回错误不影响事务状态，不等于 SDK 在真机绝不会阻塞。旧 32B 结果保持兼容。缺少 BIN 时仅尝试固定 A 盘后备路径，不枚举任意可写盘。SD 副本自身写入/关闭状态尚未发生，实际状态只在 tmp 副本中。

快照不含启动身份或时间，断电可留下旧文件/截断文件；它不替代持久 journal。离线接口模型与 Linux 临时 Ext2 不能证明相机掉电安全、UI 缓存刷新、拍摄和完整原厂恢复。外部进程并发改写固定旁车的既有边界不变。**本次不访问相机，全部真机验收等待用户连接设备。**

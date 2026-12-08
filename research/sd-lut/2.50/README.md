# 2.50：空间受限条件下的 SD 资源事务

[完整 Mac / Windows 使用说明](../../../docs/FIRMWARE-2.50-SD.zh-CN.md) · [2.50 预发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50) · [2.49 历史记录](../2.49/README.md) · [三平台最终验收](../../../docs/FIRMWARE-2.50-VALIDATION.zh-CN.md)

2.50 将 70 个同一 `/usr` Ext2 文件系统上的资源备份由复制改为经校验的硬链接；新数据仍完整暂存、fsync 和回读，CP 的 7322B 窗口保留独立复制。默认资源完整 71 目标变化时，预检由 58072 降至 29579 个 1KiB 块；目录项和 inode 独立计数，保留 1MiB 余量。相同 BIN 的 no-op 不受这一完整事务门槛约束，不能将限制描述成所有第二次启动失败。

## 固定资产与修改边界

随包 `sd/A7CR6.BIN` 与 2.49 逐字节相同：136026B，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。v6/v7 格式、六张 LUT、名称及四视图解释不变。

authoring 基底为固定 2.49。独立审计要求 tar 142 成员中只有 n15 与 part_image.sum 变化，n15 的 1031 个普通文件只有 `/lib/appFw.so` 改变；68 语言 + 2 图像 + CP 共 71 个默认资源完全相同，n8 整分区不变。AP 所有差异限定于报告的固定自定义范围，当前源码构建结果须逐字节嵌入 DAT，并从基底精确复现整个 AP。

还独立解析 AP 的 Ext2 块映射：四段逻辑允许范围以外，n15 的所有物理字节均与 2.49 相同，覆盖目录、位图、superblock 和未用区。镜像空闲量维持 59690 个 1KiB 块、186512 个 inode；这是发布镜像的静态值，不代替机身运行时的 `statfs`。

`reconstruction/` 从固定公开 2.30 精确恢复 2.50 签名后的原始字节，不包含私钥，不是任意签名工具。历史 2.49 仅重建固定字节作比较；如需旧源码编译请使用旧 tag，不用新 runtime 冒称旧 worker。

## 验证证据

- [容量与硬链接交叉审查](CAPACITY-REVIEW.zh-CN.md) 和 [运行时及入口独立验收](RUNTIME-REVIEW.zh-CN.md)：三个独立子代理分别负责容量/真实文件系统原语、执行模型/故障注入、固件/发布管线，再交叉审阅主代理的 worker 和 AP 修改。本机全集为 380 tests + 26 subtests，最终同提交平台结果以 Release 证据为准。
- `second-boot-pressure.json` 保存 2.49 首轮成功、额外占用 2 MiB 后次轮拒绝且目标未变的反例；`capacity-analysis.json` 保存逐 inode 核算；`exact-capacity-boundary.json` 验证 2.50 的 29579 块/74 inode 边界；`final-ap-entry-review.json` 绑定实际旧 hook 与新 AP 字节。
- `build-report.json`、`firmware-validation.json` 绑定 DAT/明文/AP/worker/分区和完整签名、全部块。
- `content-audit.json` 绑定单 AP 修改边界、71 资源完全不变、五分区 CRC 与四视图资源对应。
- `runtime-validation.json` 使用 DAT 提取的真实资源及实际 ARM64 worker，门禁要求 33 个案例，覆盖更换 v6/v7、连续变化、空间边界、失败与恢复，其中 5 项执行发布 2.49 worker 与 2.50 的双向日志恢复。`fixtures/legacy-249-worker.elf` 只移除历史 ELF 的调试节，保留符号与原代码，并逐字节绑定固定 2.49 DAT；不重新编译历史 worker。
- Linux `ext2-transactions.json` 只在新临时镜像验证真实 Ext2 的硬链接、same-inode rename、仍打开旧 inode 的空间保留与目录增长；不计入 pytest 数量。
- Release `VALIDATION.zip` / `PUBLICATION.json` 记录实际同提交 Mac arm64 / Windows x64、Linux 原生文件系统、重建及内容审计。JUnit testsuite 聚合含 subtests；pytest 摘要另列，不能由 testcase 节点数反推。

仍持有旧 inode 的 FD/mmap 会延后实际释放空间；新预检不能提前把旧块算成可用。文件系统模型需要显式记录这些引用，真实冷启动与 AP 缓存行为等待相机验收。硬链接不是独立内容副本，跨文件系统 CP 不能以硬链接备份。

预检拒绝已存在的未知旁车；事务建立后的固定旁车名由每次启动的单 worker 独占。对外部 writer 在预检后抢建或改写旁车的所有权隔离尚未实现，不能把这个继承边界称为所有并发污染都 fail closed，也不能将其当成本次容量根因。

App 保持 1.1.0-rc4，SD 根目录 BIN 仍手工复制、回读；关机换卡并核验当次同步日志。同步与移除 BIN 均不等于原厂恢复。**所有相机安装、菜单缓存、拍摄、物理掉电和完整 2.01 恢复仍待真机验收。**

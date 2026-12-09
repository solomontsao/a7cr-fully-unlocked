# A7CR 2.52 SD 启动加载与 CP 暂存修复

基于精确已发布 2.51，合并修复 CP 暂存阶段多余的 `/cp` 目录同步、线程启动失败后永久置位、SD 仅扫描一次，以及 `/tmp/jiritsu` 缺失导致日志不可见的问题。新增有限等待与分阶段观察；事务、容量、CP 普通文件同步和回读、恢复机制和 v6/v7 格式契约保留。

- [完整使用说明](../../../docs/FIRMWARE-2.52-SD.zh-CN.md)
- [用户原始现场报告](field-report-original.zh-CN.md) 与 [逐项核对/反例](FIELD-ANALYSIS.zh-CN.md)
- [2.51 CP 暂存原始报告](field-report-251-cp-original.zh-CN.md) 与 [复现、修复及证据边界](CP-STAGING-ANALYSIS.zh-CN.md)
- [启动和 SD 日志格式](../../../docs/SD-DIAGNOSTICS.zh-CN.md)
- [验收记录与证据边界](../../../docs/FIRMWARE-2.52-VALIDATION.zh-CN.md)
- [发布附件](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.52)

## 输入与变化范围

精确基础 2.51 DAT SHA `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`，AP SHA `69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b`。本版 DAT SHA `a132534e7f2e3060225db25ec24930d331f0a5de9b1ed8b2c0c0bed74f3600e3`。默认 v7 BIN 136026 B / SHA `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`，六槽内容不变。

相对 2.51，tar 只改变 n15 与分区 CRC；n15 仅 `/lib/appFw.so` 一个普通文件改变，AP 长度 99960744 B 不变。68 语言文件、两个图像银行、CP 和 n8 分区不变。独立审计的 AP 可变范围精确为 ELF header `[0xa0,0xa8)`、IC06 标记、原两 hook 的 BL 和 `[0x3e96000,0x3e9e000)` worker 区。

原 RW PT_LOAD 内存末端 `0x98a1ed0`，新状态 `0x98a1f00..0x98a2000`，`p_memsz` 增加 304 B；状态位于原声明范围之外，加载器零初始化，仍在原末映射页内。没有改变 p_filesz、分区分配或借用原 Sony BSS word。静态审计证明所有权布局，不证明 Sony loader 的实机执行已验收。

## 证据文件

`build-report.json` 和 `firmware-validation.json` 锁定最终 DAT、plaintext、AP、worker、编译源与签名/块校验；`reconstruction/` 从固定公开 2.30 精确重建同一 DAT，不包含私钥。`fixtures/legacy-251-worker.elf` 是实际 2.51 发布 worker，SHA `9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb`，不能用当前源重编后冒充旧版。

本次 Release 的 `PUBLICATION.json`、`VALIDATION.zip` 绑定实际源提交、Mac arm64 / Windows x64 原生报告、Linux 临时 Ext2、独立完整内容审计和真实 ARM64 执行。逐项解读通过/失败/未执行，不复制历史测试结论。

## 明确未验收

未连接或写入相机，未在物理 SD 卡操作。实际 hook 时序、Sony SDK 阻塞或线程约束、菜单缓存、全部视图、实拍、真实掉电和完整原厂恢复均待真机验收。2.50 现场最后 BIN 仅有缩写 SHA，2.51 报告的 BIN 只有 CRC、未附原文件；合成 BIN 回归不是对这些输入的逐字节复现。详情见两份现场核对文档。

# A7CR 2.52 验收记录与证据边界

本版针对 2026-12-09 的 2.50 现场报告。已确认并修复启动失败永久锁定、一次性 SD 扫描和临时目录依赖；没有把现场报告的所有排除结论当成事实。原文、逐项反例与输入身份见 [现场核对](../research/sd-lut/2.52/FIELD-ANALYSIS.zh-CN.md)。

## 最终固件身份

| 对象 | SHA-256 |
|---|---|
| 2.52 BODYDATA.DAT，1140252120 B | `31c0a730ed50c7f9d0ec5a8fba7b1af2b37c60ca050b7e254f74bf1e2951ec93` |
| 完整 plaintext | `a1fbd9914801a982191bb84da365fda5b7721de3b06e1a7403083a86f5595d6e` |
| AP，99960744 B | `60939dab8d2d8d8b691e303517df31a7e9a95396de478ff968de77f6098a3a98` |
| ARM64 worker，25185 B | `40b1be49dadbc1e659a43fc9ec0544dd40a230295ea6d45ab2f51eae1566d9c8` |
| 默认 v7 BIN，136026 B | `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3` |

DAT 通过容器 CRC、RSA PKCS#1 v1.5 SHA-256、1113527 个加密块、FDAT header CRC、区域边界和最终全文件 SHA 回读。公开重建器从固定 2.30 精确生成相同 DAT，再验签；不含签名私钥。

## 多智能体交叉验收

入口智能体实现 factory、独占状态、AP patch 和真实 hook 模型，独立审阅 worker 生命周期与日志解析；生命周期智能体实现等待和模拟器校正，独立审阅 factory、加载布局与回调；交付智能体实现独立内容审计和发布门禁，复核最终 AP、工具包、文档及解析约束。root 整合、签名、完整资源验证和发布复核。

审阅发现并关闭：中途快照变化计数未同步、finished 配合未结束哨兵、零次尝试却声明成功、旧文档仍指向 2.50 比较基底。每份 review 保存实际所审文件 SHA、工件身份、测试摘要及未覆盖范围，见 [reviews](../research/sd-lut/2.52/reviews/)。

## 离线验证

| 验证层 | 已执行范围 |
|---|---|
| 原始发布 worker 反例 | 2.50/2.51 首轮后卡就绪仍 `-130`；缺父目录时日志缺失；文件存在但运行时读错、容量或 journal 查询失败 |
| 原有完整资源事务 | 33 个实际 ARM64 案例，68 语言/408 名称、24 个图像窗口和 6 色表；低空间、持有旧 inode、无卡恢复；其中含 5 个 2.49 双向恢复案例 |
| 新工厂启动 | 34 个实际 ARM64 案例，绑定最终 AP；两原生 branch/hook、两种 ASLR、pthread 失败重试、CAS 交错、旧 once 污染；含 6 次实际 worker 交接 |
| 新生命周期 | 32 个真实 71 项资源案例，实际 ARM64 CRC；第 2/31 轮出现、超限无卡、恢复后再等、恢复失败不等、EINTR 上限、阶段中断和缺父目录 |
| 原有 SD 诊断 | 35 个实际 ARM64 资源案例，SDK/本地日志故障不改变资源事务 |
| 2.50 / 2.51 兼容 | 各 5 个归档旧 worker 与当前 worker 的双向恢复案例，均用实际发布指令、不重编历史 worker |
| 内容审计 | 精确 2.51→2.52，仅 AP 和 n15 CRC 变化；71 默认文件、n8、tar/文件系统元数据不变；RW `p_memsz` 只增 304 B |

表内专用验证执行真实 ARM64 指令及真实固件资源字节，Linux/Sony API 和等待通过内存模型提供；标为不加速的报告确实运行 CRC 指令。确定性交错测试不是相机上的并发调度证明。旧候选 smoke、CRC 加速 smoke 与最终绑定报告分开，最终报告均指向上述 worker。

完整源码首轮本地回归为 **600 passed / 26 subtests passed**；随后解析器补充收紧，格式与生命周期组合回归 **120 passed**。最终两平台和 Linux 的完整数量以发布附件 JUnit 聚合及 pytest 摘要为准，不将局部回归数相加。

## 发布门禁与原生平台

只有同一干净源提交的 macOS arm64、Windows AMD64 原生验证，以及 Linux 的独立精确重建、内容审计、实际资源 ARM64、旧 worker 兼容和 6 个隔离临时 Ext2 案例全部通过，才创建新研究预发布。流水线验证同一 worker SHA、所需测试集合、案例身份和无跳过结果；草稿按 GitHub 返回的 release ID 上传与读取，并核对每件附件的长度、SHA256 digest 和状态后公开。

[2.52 workflow](../.github/workflows/firmware-252.yml) 的最终实际提交、宿主系统、架构、测试数、案例原始报告在同版 **PUBLICATION.json / VALIDATION.zip**。研究目录的本地报告记录固件候选内容；Release 附件增加干净提交和 CI 环境绑定。JUnit 总数从 testsuite 属性汇总，含 subtests；pytest 常规项与子测试另列，不能仅数 testcase 节点。

发布前后核对既有 2.50、2.51、Firmware Studio rc4、BIN Studio rc1 的 tag 和附件身份，不改旧发布物。本次不重打包旧 DMG / EXE；配套 Python CLI 经 Mac / Windows 原生环境测试。

## 尚未完成的真机验收

本次没有连接相机或操作实体 SD。实际 loader 对扩展段的处理、开机 hook 调用、Sony SDK 线程/延迟、SD 就绪时机、菜单缓存、全部视图、六表读回、拍摄和完整原厂恢复需连接后逐项验证。有限等待是主动请求预算，不是 SDK 时限；快照没有 UUID/时间戳，不能用旧日志或 CRC 推断本次成功。

报告最后 BIN 只有缩写 SHA，合成变化 BIN 与默认输入的成功不等于那份现场文件已通过逐字节验收。离线 PowerCut 只保留完成的模拟 syscall，不代表闪存扇区撕裂、真实掉电或坏块测试。上述范围均不计为通过。

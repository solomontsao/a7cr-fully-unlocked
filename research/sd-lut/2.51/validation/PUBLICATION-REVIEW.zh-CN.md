# 2.51 发布管线独立验收

审阅者：Codex 子智能体 `disk2_design_review`。本智能体负责新增发布管线和门禁测试，并独立检查由主智能体构建的最终固件；没有编写本版 worker 的诊断实现。本报告记录本地 macOS arm64 验证，不代替尚须执行的同提交 Mac / Windows / Linux CI，也不代表相机验收。

**结论：本地管线与附件使用路径没有发现阻断项，可以发起正式 CI。公开发布仍必须通过工作流中的全部门禁。** 本次没有操作相机、USB、已有存储设备或远程发布接口。

| 固定对象 | 核验结果 |
| --- | --- |
| 最终 2.51 DAT | 1140252120 字节；SHA-256 `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c` |
| 新 worker | 23644 字节；SHA-256 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902` |
| 最终 AP | SHA-256 `69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b` |
| 固定默认 BIN | 136026 字节、v7；SHA-256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3` |

本地独立执行了以下检查：

- 用用户保存的固定 2.30 DAT 运行新版重建器，完整重建 2.51，核对最终 SHA、容器、研究签名和全部加密块。输出与已签名产物完全一致，未使用签名私钥。结果见 [精确重建记录](../reconstruction-validation.json)。
- 运行新版内容审计，重新计算 2.49、2.50、2.51 明文的完整 SHA。2.50 → 2.51 只改变 tar 内的 n15 与分区校验表；n15 只改变 `/lib/appFw.so`，整份 n8 和全部 71 个默认资源逐字节不变。68 个语言文件的 408 个名称、24 张图片和 6 个 CP 表仍与配套 BIN 对应。
- AP 改动仅允许 `[0x3e902f8,0x3e90308)`、`[0x3e958b8,0x3e958bc)`、`[0x3e959cc,0x3e959d0)`、`[0x3e96000,0x3e9e000)`。旧 2.50 worker 字节完全保留；重新编译的代码、语言表、once 地址、两条 BL、填充与完整 AP 重建均一致。对应 ext2 物理范围以外的 n15 字节也完全相同；空闲块仍为 59690，空闲 inode 仍为 186512。结果见 [内容审计](../content-audit.json)。
- 已归档的 2.49 与 2.50 ELF 均检查完整文件 SHA、代码 SHA，并逐字节绑定到对应版本已验证 DAT 中的 AP。没有使用新源码重编历史 worker 后冒称历史版本。
- 独立运行 `tests/test_sd_publication_251.py`：**10 passed，0 failures / errors / skipped**。除发布证据拒绝测试外，实际执行新 ARM64 worker：核对日志的 BIN 版本、大小、整文件 CRC、变化目标数及阶段；以记录的容量需求运行“刚好足够 / 少一个块 / 少一个 inode”三侧检查；注入 image01 提交失败，确认日志准确记录目标 69，并恢复全部 71 个资源。
- 实际打包、解压 SD companion，在不相关目录用 `python -I` 执行解压包内的日志工具与 `--bin`。完整导入树、标准库依赖、本地 BIN 比对和递归 SHA 清单均通过，不能依赖原研究 checkout 才能运行。
- 核对独立固定的 35 个诊断案例与 5 个 2.50 ↔ 2.51 恢复案例集合，并用公开门禁验证实际报告。门禁曾正确拒绝尚未补齐的旧 28 例诊断报告；最终 [35 例报告](../diagnostics-validation.json) 已通过。兼容证据见 [5 例双向恢复](independent-250-251-compatibility.json)。这些集合是发布脚本内的固定字面量，不会跟随验证脚本自动缩减。

新增管线为 `reconstruct_firmware_251.py`、`audit_sd_firmware_251.py`、`verify_sd_publication_251.py`、`publish_firmware_251.py`、`firmware-251.yml` 和 `test_sd_publication_251.py`。旧 2.50 的六个对应文件保持不变。新脚本语法及工作流 YAML 检查通过。

工作流要求同一干净提交的 Mac arm64 / Windows x64 测试、最终 worker 身份、Linux 隔离 Ext2 证据、精确 DAT 重建与内容边界、33 个真实资源事务案例、35 个诊断案例以及额外 5 个 2.50 ↔ 2.51 恢复案例。缺失、重复、失败、跳过、跨版本、跨源码或错误 worker 身份都不能通过。先上传 draft 并核对服务端附件大小及摘要，再公开新的 `firmware-v2.51`；没有覆盖或删除旧 tag / 附件的自动路径。

最终复核了 README、2.51 使用说明、Release 说明和通用 AI agent 提示词：本地相对链接存在，原厂恢复锚点正确，日志解析与 `--bin` 命令可用。说明区分 DAT、companion ZIP、research ZIP 与 rc4 App，明确 rc4 只复制 DAT、自定义 BIN 检查不加 `--release`、完整原生验证需要 Git checkout。新增日志指令已放入可复制的提示词代码块；`changed_targets=0` 只有结合成功状态才能解释为资源已经一致。

SD 日志是退出后的观察快照，不能证明启动新鲜度、真实 SD 延迟、闪存掉电持久性、菜单缓存、拍摄效果或完整原厂恢复。ARM64 模型和宿主 Ext2 检查的局限仍保留。最终公开提交、三平台结果和附件摘要以同次 Release 的 `PUBLICATION.json` / `VALIDATION.zip` 为准，硬件验收保持 **pending**。

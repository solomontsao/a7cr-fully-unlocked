# A7CR 2.52：换 BIN 的 CP 暂存与 SD 加载修复

本版以 2.51 为基础，合并 2.51 `stage_files / target 70 / -147` 与 2.50 换 BIN 后资源未变化两份现场报告的修复。实际归档 worker 可以复现对应缺陷；具体机身行为仍需新版真机日志确认。

- CP stage/back 实际位于 `/usr/share/app`，只同步这个父目录，移除没有目录项变更的 `/cp` 目录同步；CP 普通文件 fsync、完整回读、最后提交与恢复保留。37 项专项门禁覆盖旧版负控、新版 v6/v7 三种变化范围、必须失败的文件同步及中断恢复。
- 线程启动失败后保存具体 pthread 阶段，再允许后续 hook 重试；成功创建后保持单 worker。
- 启动状态位于 ELF 新声明的独占零初始化尾部，原 RW p_memsz 精确增加 304 B，AP 文件长度不变。
- 仅 `-130` 找不到 BIN 时最多额外等待 30 次，每次请求 1 秒；等待之前恢复原挂载，下一轮恢复优先。其他事务/空间/挂载错误仍停止。
- 独立 64B `/tmp/a7cr.sync2.start` 与阶段 256B `/tmp/a7cr.sd-diagnostic`，保留 SD `A7CRSYN.LOG` 和旧 32B 结果。解析工具兼容 2.51 schema 1。
- 默认 71 项资源、六槽 BIN、容量公式、硬链接备份、CP 最后提交与 journal 恢复机制不变，继续支持 v6 12 图和 v7 24 图。

**研究预发布，真机验收待连接相机后完成。** 主动等待预算不是相机完成时限；SD SDK、UI 缓存、拍摄和物理掉电结果没有通过离线测试得到证明。

BODYDATA.DAT：1,140,252,120 B，SHA256 `a132534e7f2e3060225db25ec24930d331f0a5de9b1ed8b2c0c0bed74f3600e3`。

A7CR6.BIN：136,026 B，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。

[完整 Mac / Windows 使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.52/docs/FIRMWARE-2.52-SD.zh-CN.md) · [日志解读](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.52/docs/SD-DIAGNOSTICS.zh-CN.md) · [启动现场报告核对](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.52/research/sd-lut/2.52/FIELD-ANALYSIS.zh-CN.md) · [2.51 CP 暂存故障分析](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.52/research/sd-lut/2.52/CP-STAGING-ANALYSIS.zh-CN.md)。

Firmware Studio 保持 1.1.0-rc4，BIN Studio 保持 1.0.0-rc1，本次不重打包旧 DMG / EXE。已有指定 updater pin 且实时版本低于 2.52，先新读取备份核验再制卡；rc4 只复制 DAT，BIN 另复制到卡根目录并回读。原 2.50、2.51、原厂 2.01 和全部旧附件保留。

`SD-companion.zip` 含 BIN、完整说明与标准库本机解析工具，不含 DAT；`research.zip` 含源码和离线重建材料。实际跨平台环境、测试计数、源提交与摘要记录在本次 `PUBLICATION.json` / `VALIDATION.zip`，请按同版清单核对。

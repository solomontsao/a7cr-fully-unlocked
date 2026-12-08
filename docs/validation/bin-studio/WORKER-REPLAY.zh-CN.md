# BIN Studio 导出与 2.51 worker 对接检查

2026-12-09，主智能体独立执行。本次检查输入为原生 macOS 源码 GUI 自测导出的 `A7CR6.BIN`，SHA-256 `b0514bffa5c7ee73741c08b60795d1dba10e2261f93218db5835bd9784f8ca2c`，包含实际 CUBE 与 DCP 转换结果及自定义标签。

运行的是已发布固件 2.51 的 ARM64 worker 代码，23644 字节，SHA-256 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902`。使用先前从固件抽取的 71 个资源，每个输入按 `files.json` 的长度和 SHA-256 核验。Linux 与 Sony SD 调用由内存模型提供，未调用相机或实体 SD 卡。

按顺序执行并通过：

1. 加载 GUI 导出的 v7 / 24 图 BIN。
2. 同 BIN 的下一次模型冷启动，`changed=0`。
3. 同一项目转换为 v6 / 12 图并加载。
4. 切回原 v7 BIN。

每次均核对成功状态、只读挂载恢复和无事务残件。独立资源解析器核对 68 个语言文件的 408 个槽名称、6 个 CP 色表及 FNV 值、24 个图像位置；v7 为 24 张精确图像，v6 为 12 张原图加 12 张按既有方式派生的小图。其余名称、图像内容及 CP 非目标区保留。执行未使用 CRC 加速。

可复现脚本：[worker_replay.py](worker_replay.py)。完整结果：[source-worker-replay.json](source-worker-replay.json)。脚本需要全仓库的 runtime 测试依赖、固定 worker ELF 与按摘要核验的抽取资源，不依赖 BIN Studio 安装包中的环境。后续对发布包输出的复核另记在发布验收中。

这证明该导出可被实际 worker 指令处理，以及内存模型中的目标资源符合预期。实际相机安装、SD SDK 时序、菜单缓存、拍摄色彩、实体断电恢复均不在本次检查范围内；真机验收等待连接相机。

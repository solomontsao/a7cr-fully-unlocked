# A7CR 2.70 原生配方与残差 SD BIN

本研究预发布将六槽完整 Gamma、CC1、矩阵及残差 LUT 装入同一条 2.70 消费链，包含配套 v9 BIN、工程、整套 RESET 文件、源码、完整说明和离线验收记录。

新格式为 **v9 / native contract 4**，仅适用于本版固件；不接收旧 v6/v7/v8 BIN。历史未完成事务仍先恢复。默认六槽是参数 0 的参考配方与零残差，并非旧 NC 等六种风格，也不代表所有模式下的原厂中性效果。制作自己的新包请使用独立的 Recipe Studio 2.0。

发布前分别核对真实 Mac/Windows 原生测试、完整 CP/AP 映像、原生工作任务统一生效及恢复、70 项界面资源、固定 DAT 签名与逐块校验、完整 FAT/Ext2/tar 差异，并在 Linux 临时文件系统中验证事务相关语义。精确源码、用例数量、工件摘要和三方审查见 PUBLICATION.json 与 VALIDATION.zip。

Mac、Windows 常规与 Windows 独立对照各通过同一组 **1422 项测试、57 个模块，零失败/错误/跳过**。三组机器码、完整 CP/AP、worker、默认和 RESET 文件一致。Windows 常规仿真保留 1990 条诊断，对照运行 stderr 为零；受控探针仍保留非法访问错误，但没有逐一归因常规运行的全部诊断。发布器另经 34 项回归及 Linux 原始证据保真预检，Windows JUnit 的换行和摘要保持原样。

[Recipe Studio 2.0.0-rc1：Mac / Windows 下载](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/recipe-studio-v2.0.0-rc1) · [完整软件验收](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.70/docs/FIRMWARE-2.70-VALIDATION.zh-CN.md) · [连接相机后的验收计划](https://github.com/solomontsao/a7cr-fully-unlocked/blob/firmware-v2.70/docs/FIRMWARE-2.70-ACCEPTANCE.zh-CN.md)

**真机验收尚未完成。** 完整硬件 Gamma 初始化异步链、首次冷启动、ISP 锁存、多核时序、照片及持续视频均需连接机身后验收。离线寄存器回执不能替代实际画面。DCP/CUBE 联合拟合目前使用显式实验模型，未具备经实拍认可的 A7CR 全阶段像素模型。

下载后先逐项核对 SHA256SUMS.txt，阅读 FIRMWARE-USAGE.zh-CN.md。配套 BIN 文件名为卡根目录的 A7CR6.BIN；0%/six-reset 是整套滤镜参数复位，不是恢复原厂固件。既有研究升级环境及可恢复备份将在连接相机时按实际状态核实。本次没有执行相机或物理 SD 操作。

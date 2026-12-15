# 2.70 原生配方＋残差 SD BIN：交付状态与验收边界

当前路线是 **A7CR 2.70 + Recipe Studio 2.0.0-rc1 + v9 / native contract 4**。旧 v6/v7/v8 不进入新事务；[2.60 及更早记录](NATIVE-SD-BIN-STATUS-2.60-ARCHIVE.zh-CN.md)保留为历史证据，不能用其中的“当前”描述新版。

[固件发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.70) · [Mac / Windows 软件发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/recipe-studio-v2.0.0-rc1) · [固件使用说明](FIRMWARE-2.70.zh-CN.md) · [编辑器说明](RECIPE-STUDIO.zh-CN.md) · [构建指南](RECIPE-STUDIO-BUILD.zh-CN.md) · [完整复现提示词](AI-AGENT-PROMPT.zh-CN.md)

## 格式与软件行为

每槽完整保存 14×129 Gamma、三组矩阵平面、三组 CC1 与 1215 字节残差；六槽配套 24 张四视图图标。文件长度 190684 字节，数据位置、ABI 与数值范围由新契约校验。AP 完整文件事务与 CP 实际消费者均使用这份契约，Gamma、CC1、矩阵和残差通过同一代次提交；错误与取消触发整套原生重生成，仍被引用的帧数据不能复用。历史未完成文件事务的恢复先于新 BIN 准入。

Recipe Studio 的 `.a7crrecipe` 工程保留完整基准；0% 导出整槽原生复位与零残差，恢复强度后可以重新导出原配方。独立清零 BIN 不保存被清除的自定义基准。默认六槽都是参考原生配方与零残差，不是旧六种风格；正强度的配方基于参数 0，0% 返回当前模式原生结果，参数 21 下的 0%→正强度可能有不连续变化。

## 验收证据分层

软件原生构建源码固定为 `791230c66b49ce367d17fa63d20a3cf08250e249`。文档与发布收据可在后续提交；实际工件、run、源码与三份独立审阅的绑定以两份 Release 的 `PUBLICATION.json` 为准。

两份研究预发布均已完成：固件 8 项附件、制作工具 9 项附件。[正式固件发布](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49540580534)通过同次发布回归、Ext2 与完整 DAT 审计；[发布后复核](validation/sd270/publication/release-api-verification.json)确认新标签和附件身份，之前的 18 个 Release 保持不变。

- 桌面：[双平台构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49519706230)。两平台各 100 项源码测试；Mac、Windows 便携程序与安装后程序各 13 项真实冻结 GUI 检查，独立回读完整/复位/恢复/实验工程、BIN 与 CP pack。Windows 安装与卸载证据来自原生 Windows CI，Mac 文件与程序另作本机复核。
- 固件：[三组原生测试](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49519706318)均通过同一组 57 模块、1422 项唯一测试，零失败、错误和跳过。三组的 16 组件机器码、完整 CP/AP、worker、默认与 RESET 工程/BIN 一致。Windows 常规仿真保留 1990 条诊断，独立对照标准错误流为零；未逐一归因常规运行的全部诊断，详见[固件软件验收](FIRMWARE-2.70-VALIDATION.zh-CN.md)。发布器的三份专用源码单独绑定审阅摘要，原生固件闭包不变。
- 固定文件：完整 DAT 容器、研究签名、全部块校验、版本、明文、CP/AP 重编译、70 项 UI、FAT/Ext2 元数据与允许变更之外的字节保真分别审计。固定重建必须得到与独立检查相同的 DAT，不能只验证组件。
- 文件系统：发布工作流在新建临时 Linux Ext2 镜像内检查文件事务原语和清理状态，避免把普通文件模拟直接等同于相机文件系统行为。
- 真机：按用户安排尚未执行。本次没有相机连接、物理 SD 制卡、updater 操作或硬件画质验收。

Mac DMG 使用临时签名且未公证；Windows 包未签名。下载后按同版 API 大小/摘要、`SHA256SUMS.txt` 和发布收据核对，不套用旧版本哈希。

## 联合拟合与仍缺少的证据

DCP/CUBE 联合拟合已接入明确的实验入口，支持纯 JSON 响应模型、有界原生参数优化、残差、量化后评价及训练/选择/独立留出样本。**当前仍没有经 A7CR 实拍标定的完整像素模型**；合成模型只验证流程，输出的 `actual_camera_accuracy_verified` 和 `native_fit_export_eligible` 均为 false。实验入口可生成研究配方，但不能称为已经验证的机内色彩复现，详见[模型说明](RECIPE-STUDIO-MODEL.zh-CN.md)。

Gamma 原硬件初始化的完整异步链尚未模拟到返回；改动入口等价、保留原 BODY、实际 worker 与统一恢复已纳入离线检查。这些证据不能替代完整 OS 冷启动、ISP 锁存、多核真实时序或相机掉电恢复。

连接机身后的验收分别记录版本与备份身份、安装、同 BIN 两次冷启动、换表、六槽标签、统一生效、0%/100%、无卡、照片、持续视频和恢复。复验旧 NC、4K/60、S35 关闭现场时需有对应合法新配方，同时核对屏幕与原始视频。文件事务恢复、当前模式整套原生重生成与完整原厂固件恢复是三个不同层面的结果。

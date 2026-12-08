# 2.49：受控挂载、事务恢复及四视图 BIN

**历史版本的已知空间限制：** 全部 71 目标变化时旧复制备份与暂存需 58072 个 1KiB 块。实际剩余空间不足会停止；相同 BIN 的 no-op 不代表这个事务已被验证。后续 [2.50](../2.50/README.md) 改用经核验的同文件系统硬链接备份。原发布物和原离线证据保留。

[完整 Mac / Windows 使用说明](../../../docs/FIRMWARE-2.49-SD.zh-CN.md) · [2.49 预发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.49) · [2.48 历史研究](../2.48/README.md)

本版保持六槽 AP→CP/UXC 同步路线，将 2.48 的 71 目标事务、有界资源更新，与 v7 四视图资产格式合并。它解决默认 `/usr` 只读条件、事务暂存空间与初始 journal 安装中断边界；没有新增色彩算法或槽位。

随包 `sd/A7CR6.BIN` 是 136026B 的 v7 / A7IC v3 文件，SHA256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`，保持原研究 BIN 的完整字节。六张表、名称、普通/选中图与 2.48 配套 v6 相同；新增各槽紧凑与纵向图像。2.49 两种格式都验证，v7 的 24 张直接用各自载荷，v6 的小图维持确定性派生。

## 与归档版本的边界

新 DAT 基于已发布 2.48，n15 仅三文件变化：AP、image00、image01。n8 逐字节不变；68 个语言资源和默认六表相同。tar 142 成员仅 n15 与 part_image.sum 变化。默认 v7 的全部 408 个名称、24 张图和六张 CP 表通过独立解析对应。

旧 2.48 的原生回归和 default/noop 模拟不能证明默认只读 `/usr` 下切换 BIN 成功。新发布链不重新编译当前源码冒称旧 worker：旧 2.48 只作为固定字节重建和比较基底；历史源码编译请 checkout `firmware-v2.48`。

## 运行与恢复设计

C 源码见 [runtime](../../../tools/sd_lut/runtime)。worker、线程入口、68 项语言路径和链接范围均由固定 Zig 0.13.0 构建，入口与代码边界由 `build-report.json` 记录，并要求 Mac/Windows 与 DAT 内的代码逐字节相同。新布局经过固定链接边界检查，真实 AP 差异须落在声明的自定义范围。

挂载检查与必要的可写窗口覆盖正常同步、回滚及无卡恢复，结束时恢复入口挂载状态。任何资源提交前按本轮变化预检块、inode和暂存需求；备份随事务清理。初始日志采用原子安装；已损坏的旧主日志仍停止供定位，不凭猜测删除。

完整计划包含 68 个语言文件、两个图像文件与 CP 的 7322B 窗口；stage/backup、fsync、回读后依次提交，CP 中实际 7314B FNV+表部分最后写入。prepared 恢复旧内容，committed 完成回读与清理。有界尾部重复使用，避免逐次追加。跨文件事务与缓存读取不构成硬件原子操作。

结果兼容 `/tmp/jiritsu/a7cr.sync2.result` 的本地解析工具。状态 0 是文件同步完成，不是 UI 或实拍通过。无卡先恢复历史事务；无新有效 BIN 不自动恢复原厂。

## 严格发布与复核

- `build-report.json`：固定 DAT、明文、AP、worker、源文件及分区摘要、允许差异范围。
- `firmware-validation.json`：完整容器/签名/全部加密块、文件稳定性和最终 SHA。
- `content-audit.json`：独立 Ext2/FAT 读取、3 文件边界、五分区 CRC、默认 v7 全视图对应。
- `runtime-validation.json`：从实际 DAT 提取并逐文件 SHA 绑定的资源、实际 ARM64 代码、换 v6/v7、重复/切回、只读/挂载拒绝/低空间与中断恢复。关闭 CRC 加速。
- [多智能体交叉复核](CROSS-REVIEW.zh-CN.md)：分工、实际检查结果、审查中发现并修复的盲点，以及旧新 worker 的行为对照。
- Release `VALIDATION.zip`：实际 Mac arm64 / Windows x64 原生测试、Linux 精确重建与执行证据；测试数和 source_commit 以本次结果为准。

`reconstruction/` 从固定公开 2.30 DAT 精确恢复本次签名后的 2.49，不需要私钥。它与 authoring 基底为 2.48 并不矛盾：前者是无损资产传输，后者是修改范围的比较基底。

以下原生验收和 preflight 命令要求固定 2.49 tag 的 Git checkout，保留 `.git` 以记录实际提交；研究 ZIP 可独立执行 BIN 工具、编译与重建。

```sh
python -m pip install -r requirements-sd-lut.txt
python scripts/verify_sd_lut_native.py --firmware-version 2.49 --output outputs/native-249
python scripts/verify_sd_publication_249.py --base-230 /verified-2.30/BODYDATA.DAT --output outputs/preflight-249
```

发布使用独立 `firmware-249.yml`，保留旧 tag/附件，不覆写已有 release。只有两平台和深度 preflight 同一提交通过后，才上传新 draft、逐项验证服务器 SHA-256，再公开为 `firmware-v2.49` prerelease。

**未完成真机验收。** 当前证据不涵盖真实 `/proc/mounts`、卡/菜单触发时机、冷/热启动缓存、拍摄、真实闪存掉电或完整原厂 2.01 恢复。相机稍后连接再逐阶段验收。

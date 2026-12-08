# 1.1.0-rc3：Mac / Windows 三项问题修复与复验

> 历史记录：以下材料范围对应 rc3 发布时。后续已收到含准确四字节偏移、完整 SHA 和用户真机结果的报告；更新核对见 [rc4 真机报告分析](RC4-FIELD-REPORT.zh-CN.md)。旧版发布产物和当时验收记录不改写为新版真机结果。

本版从同一份共享源码构建 **macOS Apple Silicon** 与 **Windows 原生 x64** 应用，更新入口为 [v1.1.0-rc3 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc3)。软件版本与独立自定义固件 2.30 分别编号，内置 Sony 原始 2.01 DAT 不变。

## boot_id 返回 0 字节

旧版把相机普通文件服务读取 `/proc/sys/kernel/random/boot_id` 的成功空响应当成致命格式错误，在 updater 备份前停止。Windows rc2 已包含修复，本次新 Mac 和 Windows 包均包含它。

有效 UUID 记录为 `source_boot_id_status=available`；明确缺失、空内容、非 ASCII 或无效 UUID 记录 `source_boot_id=null`、`status=unavailable` 与 `reason`，继续必要检查，不生成假 UUID。USB 超时、非零状态、短响应和其他服务错误仍失败停止。该字段不证明冷启动通过，也不替代机型、序列号、dat4 或 updater 检查。

## Windows：UAC 后旧 jobs 的 ACL 锁死

旧实现仅为 SYSTEM、Administrators 和目录 owner 保留访问。当目录 owner 本身是 Administrators 时，没有普通用户的显式授权；同账号退出提升环境后可能无法读取日志或创建下一任务。新版在创建任务与请求时明确使用实际 TokenUser，并在提升后保留该用户身份。

修复已有旧目录的步骤：

1. 确认旧设备任务与 Task Runner 已结束，保留原目录、日志、备份和一次性标记。
2. **使用原用户普通方式启动完整 rc3**。不要为此把整个 App 以另一个管理员账号启动。
3. 打开“说明与记录”，点击 **“修复旧任务目录权限”**，核对确认窗口中的目标，随后完成该动作的一次可见 UAC。若 UAC 要求另一管理员凭据，只在系统对话框中输入。
4. helper 从请求文件实际 owner、仍在运行的发起进程（PID 与创建时间）和该进程 token 核对发起用户，使用 Windows Known Folder 获取唯一的 jobs 路径。请求不能指定任意路径或 SID。
5. 修复只改变本机 ACL。它拒绝重解析点和多硬链接，核验原文件字节保持一致，不删除备份，不修改执行标记，不启动或重放设备任务。成功后查看旧记录，再创建新任务。

独立修复请求记录在 `%LOCALAPPDATA%\A7CR Firmware Studio\acl-repair`，旧记录仍在同级 `jobs`。取消或失败时保留两者，不重放同一请求。权限恢复成功不表示原设备任务成功；设备维护前仍须重新识别相机。

macOS 使用 GUI/Terminal 普通用户目录和 sudo/POSIX 所有权恢复路径，没有 Windows DACL 分支。本次检查其任务协议、旧证据保留与后续任务创建，并把共享修复打入新 Mac 包；没有为 Mac 增加 Windows ACL 按钮。

## DAT2 / DAT3 的 FAT 时间字不同

用户报告原厂 2.01 与参考镜像仅差四字节，但尚未提供该次差异的具体偏移和新旧值。以下是本版实现并测试的明确兼容范围，不能写成已核对该机身原始 dump。

| FAT12 根目录项 | 创建时间（2 字节） | 最后写入时间（2 字节） |
|---|---|---|
| DAT2，项起点 `0x82a0` | `0x82ae–0x82af` | `0x82b6–0x82b7` |
| DAT3，项起点 `0x82e0` | `0x82ee–0x82ef` | `0x82f6–0x82f7` |

仅这四个 16 位时间字、共 **8 个固定字节位置**允许不同；“某次实际有 4 个差异字节”与“允许变化的字段范围”是两个概念。小时必须为 0–23、分钟为 0–59、两秒计数为 0–29。FAT 几何和唯一目录项先核验，再把这四个时间字还原为参考值计算完整分区 SHA-256；结果仍须命中原有三种已审核镜像。

其余 **25,100,280 字节**均不豁免，包括日期、访问日期、创建小数秒、属性、文件大小、簇分配、FAT 表、DAT2/DAT3 的实际数据和 updater 程序。其他差异仍是未知镜像，备份后拒绝相关写入。

事务记录中的 `updater_before_identity`、`target_identity`、`updater_after_identity` 区分：

- `match=exact_sha256`：原始完整镜像 SHA 精确匹配。
- `match=dat2_dat3_fat_times`：只有上述有效时间字变化，规范化整镜像 SHA 匹配。
- `match=unknown`：不属于已审核内容。

其中 `raw_sha256` 是原始分区摘要，`canonical_sha256` 是用于身份识别的规范化摘要，`timestamp_changes` 逐字节记录实际偏移、参考值与观测值。不能用 canonical 摘要覆盖或冒充 raw 摘要。

两份备份保留原始字节。生成 factory/pin 目标时保留当前时间字，**不新增时间字段写入窗口**。写入前仍比较原始完整分区，worker 使用实际目标摘要，最终整分区回读必须与具体目标逐字节相等；写前或写后再次发生时间变化也会失败停止。安装/修正 pin 的实时 2.01 条件及研究 DAT 版本条件不变。

## 更新和首次复验

- Mac：关闭旧 App、保留日志/备份，核验 rc3 DMG 后安装完整新 App。历史 Mac 1.0.0-rc1 包不会自动获得修复。
- Windows 便携版：完整解压 rc3 到新目录，不只替换主 EXE。安装版先保留数据、卸载旧版，再装入空目标目录。先处理确实存在的旧 jobs 权限问题，不因 boot_id 或时间字问题反复重装驱动。
- 两个平台先运行“软件自检”，确认 GUI 和引擎均为 `1.1.0-rc3`，并校验内置 Sony 原始 2.01 DAT。
- 相机条件就绪后，创建一次新的“读取并备份”任务，核对实际 `READBACK_COMPLETE`、`backup_verified=true`、每份 25,100,288 字节、两份相同的 **raw** SHA 和真实机身状态。有时间字兼容时另看 `canonical_sha256` 与差异清单，不修改原始备份来匹配参考值。
- 备份另存其他介质后，再按当次授权和状态决定 updater、卡升级或恢复步骤。目录可读、备份完成、原厂 updater 被识别都不等于完整原厂恢复验收。

## 证据范围

本版为两平台分别保留原生构建和打包程序的验证附件。Windows 使用真实受限 token 验证 ACL 锁死、恢复和新任务创建，并运行源码及冻结 Task Runner 修复分支；这不等于人工完成了真实 UAC 对话框或跨账号 UAC。Mac Terminal 检查执行从 Swift 源码生成的脚本，但 sudo 与相机引擎由明确的测试替身代替；新 App/引擎、DAT、签名、Mach-O、GUI 和 DMG 则另行实际运行核验。

[时间字离线对照](validation/rc3/updater-comparison.json) 的输入是基于已审核图像构造的字段差异，不是用户机身抓取。原始测试、环境、跳过、警告、来源提交和逐文件清单以本 Release 的 validation ZIP 为准。实际真机 USB、驱动绑定、写入、卡升级、冷启动与完整恢复仍待验收。

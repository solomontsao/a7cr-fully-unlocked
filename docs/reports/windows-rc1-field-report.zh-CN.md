# A7CR Firmware Studio Windows 版（v1.1.0-rc1）真机实测问题与修复建议

> **测试基线**：`v1.1.0-rc1`（提交 `6dd6fcd424c1e0827f7aca4dd9e6a42c9cb98f92`）+ 自定义固件 `firmware-v2.30`  
> **测试环境**：Windows 11 家庭版 x64（Build 26100），Python 3.13.5（本地最小补丁验证），Zadig 2.9  
> **测试机身**：全新 Sony **ILCE-7CR**（region 0，初始官方固件 `2.01`）  
> **脱敏说明**：本文已去除本机用户名、主机名与机身序列号等专属信息，仅保留工程定位与复现所需技术证据。

---

## 一、真机实测总体结论

在 Windows 11 x64 真机上实测 `v1.1.0-rc1` 时，**USB 驱动准备、双身份 WinUSB 接管、`dat4` 读取、25.1 MB updater 分区读写、`P1CHKSUM` 末块落盘、整分区回读、冷启动核验、独立读卡器制卡及机身菜单升级至 2.30** 整条链路均已验证可行；但在未修改的 `v1.1.0-rc1` 发布包上遇到了 **3 个导致流程阻断的真机问题**：

1. **【阻断】`engine/device.py` 读取 `/proc/sys/kernel/random/boot_id` 在真机返回 0 字节**，导致所有设备任务在读取 `dat4` 之后立即报错 `相机启动标识格式不符`。
2. **【阻断 / Windows 专属】`engine/platform_ops.py` 的 `seal_directory_acl()` 在 UAC 提权后可能剥离普通用户 SID**，导致非提权 GUI 再次启动扫描 `jobs` 目录时直接抛出 `PermissionError: [WinError 5] 拒绝访问` 崩溃。
3. **【真机兼容】零售原厂 2.01 机身的 `nflasha1` 分区与内置 `nflasha1.factory.bin` 仅差 `DAT2`/`DAT3` 4 字节 FAT12 时间戳**，导致 `classify()` 判为 `unknown` 并拒绝安装研究 updater。

在本地源码对上述 3 点做最小修复后，已顺利完成 **只读备份 → 写入研究 pin（146 个窗口 / 9,355,264 字节 / 整分区回读精确匹配 `266479f9...9fdb3`）→ 冷启动再次回读核验为 `pin` → 独立读卡器制卡 → A7CR 机身菜单成功升级至 `2.30`**。  
*(注：本次未执行从 2.30 恢复原厂 2.01 及 `verify-factory` 1,050 文件核验。)*

---

## 二、问题详情与修复建议

### 问题 1：`boot_id` 读取 `/proc` 虚拟文件在真机返回 0 字节（阻断所有设备任务）

* **涉及文件**：`engine/device.py` 第 46 行、第 489–492 行；`tests/test_device.py` 第 47–48 行
* **复现现象**：
  * 双身份 WinUSB 绑定完成后（普通 MSC `054C:0E86` + 服务身份 `054C:0336`），执行「读取并备份」。
  * 机身身份绑定、服务认证、读取 `/tmp/jiritsu/../../setting/updater/dat4`（`0102` → `2.01`）均已成功，但随后立刻中止并报错：
    > `未通过：相机启动标识格式不符。`
* **真机实测根因**：
  * 原始代码通过索尼 USB 服务协议的 `command 17`（`GET_FILE2`）读取 `/proc/sys/kernel/random/boot_id`：
    ```python
    boot_raw = camera.read(BOOT)
    boot_id = boot_raw.decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot_id):
        raise ValueError("相机启动标识格式不符。")
    ```
  * Linux `procfs` 虚拟文件的 `stat().st_size` 为 `0`，相机侧按文件长度读回来的原始数据为空字节 `b""`（实机诊断记录确认：`len == 0`、`raw_hex == ""`）。
  * 离线单元测试 `tests/test_device.py:47` 直接硬编码返回了假 UUID（`b"12345678-abcd-4321-abcd-123456789abc\n"`），因此离线测试未能发现该问题。
* **修复建议**：
  * **短期最小修复（已真机验证可行）**：`source_boot_id` 当前仅写入事务日志、不参与核心安全拦截。建议改为 `camera.read(BOOT, optional=True)`，若返回空或非 UUID 则记录 `source_boot_id = "unavailable"` 及诊断状态（如 `procfs_unavailable_len_0`）而不阻断任务：
    ```python
    boot_raw = camera.read(BOOT, optional=True)
    boot_text = boot_raw.decode("ascii", errors="replace").strip("\x00\r\n ") if boot_raw else ""
    if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot_text):
        boot_id = boot_text
        boot_id_status = "verified"
    else:
        boot_id = "unavailable"
        boot_id_status = f"procfs_unavailable_len_{len(boot_raw) if boot_raw is not None else 'missing'}"
    ```
  * **长期改进（如需真正采集 `boot_id`）**：不要通过依赖 `st_size` 的 `GET_FILE2` 读取 `/proc`，改为在受控只读 worker 中用标准 POSIX `open`/`read` 循环读出。
  * **测试补充**：在 `tests/test_device.py` 中增加 `D.BOOT` 返回 `b""` 的回归用例。

---

### 问题 2：Windows `seal_directory_acl()` 在 UAC 提权后导致 `jobs` 目录拒绝普通用户访问

* **涉及文件**：`engine/platform_ops.py` 第 112–151 行；`ui/windows_app.py` 第 506–515 行
* **复现现象**：
  * 运行过 UAC 提权设备任务后，重新以普通用户身份启动应用（或直接访问 `%LOCALAPPDATA%\A7CR Firmware Studio\jobs`）时，在 `Studio.__init__ -> recover_notice()` 中抛出异常并直接退出：
    ```text
    File "...\ui\windows_app.py", line 509, in recover_notice
      candidates = sorted((p for p in self.jobs.iterdir() ...))
    PermissionError: [WinError 5] 拒绝访问。: '...\\A7CR Firmware Studio\\jobs'
    ```
  * 同时，在普通用户下也无法直接从任务目录浏览/拷贝备份与日志文件。
* **根因分析**：
  * `engine/platform_ops.py:135-143` 读取目录当前 Owner SID 并应用禁止继承的保护 DACL：
    ```python
    sddl = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;" + owner_text.value + ")"
    ```
  * 在 Windows 开启 UAC 的环境下，当管理员令牌进程（或受管理员组默认所有权影响创建的目录）成为 Owner 时，`GetNamedSecurityInfoW` 返回的 `owner_text.value` 往往是 `BUILTIN\Administrators`（`S-1-5-32-544`，即 `BA`），导致 SDDL 中只有 `SY` 和 `BA`，**当前登录用户的个人 SID（`S-1-5-21-...`）被移除**。
  * 由于 UAC 降权后的普通用户令牌里 `BA` 处于 `DENY-ONLY` 状态，非提权 GUI 进程随后访问自己的 `jobs` 目录就会直接 `WinError 5`。
* **修复建议**：
  1. **显式保留当前登录用户 SID**：在 `seal_directory_acl()` 中，除 `SY`、`BA` 和原 Owner 外，主动获取当前进程令牌的 `TokenUser` SID（`GetTokenInformation(TokenUser)`）并写入 SDDL；在从普通权限前端创建 `jobs` 与任务子目录时，确保目录 Owner 和 ACE 均包含用户的个人 `S-1-5-21-...` SID，提权子进程调用 `seal_directory_acl()` 时不要覆盖掉已存在的非 `BA` 用户 ACE（若 `owner_text.value == "S-1-5-32-544"`，更不能只留 `BA`）。
  2. **GUI 启动容错**：`ui/windows_app.py` 的 `recover_notice()` 在遍历 `self.jobs` 时捕获 `PermissionError`，在状态栏/日志给出明确提示，而不是直接导致整个 GUI 启动崩溃。

---

### 问题 3：真机原厂 2.01 updater 与参考镜像仅差 `DAT2`/`DAT3` 4 字节 FAT12 时间戳

* **涉及文件**：`engine/device.py` 第 64–67 行（`classify()`）
* **复现现象**：
  * 全新出厂 2.01 的 ILCE-7CR 执行只读备份后，读回的完整 `nflasha1` 分区（`25,100,288` 字节）SHA-256 为：
    ```text
    8b5ae0acce40b9fa33535f707db95fb8d7ce8bd342b0b6182d308aa2b1c86c63
    ```
  * 因不等于内置 `FACTORY_SHA`（`273817df8362f94add8606b1cbc84afa8dcd46ad4ad7eb5b82ca027b54548b01`），被 `classify()` 判定为 `unknown`，后续「安装研究 updater」会被安全拦截。
* **逐字节比对证据**：
  * 将实机备份的 `updater-before.bin`（25,100,288 字节）与包内 `assets/nflasha1.factory.bin`（25,100,288 字节）做全量逐字节 diff：
    * **25,100,284 字节 100% 逐位一致**（含全部启动代码、updater 程序、签名、`DAT2`/`DAT3` 文件正文及 `P1CHKSUM` 校验文件本身）。
    * **仅 4 个字节不同**，全部位于 FAT12 根目录项中 `DAT2` 和 `DAT3` 两个 4 字节文件的 `ctime` / `mtime` 字段：

| FAT 目录项 | 偏移范围 | 字段 | `nflasha1.factory.bin`（参考机） | 本次实测全新 A7CR 2.01 |
|---|---|---|---|---|
| `DAT2` | `0x0082ae` / `0x0082b6` | `ctime` / `mtime` | `0x0045`（`00:02:10`） | `0x0052`（`00:02:36`） |
| `DAT3` | `0x0082ee` / `0x0082f6` | `ctime` / `mtime` | `0x0045`（`00:02:10`） | `0x0052`（`00:02:36`） |

  * 两台机器出厂烧录写 `dat2`/`dat3` 的时间戳相差 26 秒；且检查确认 `nflasha1.pin.bin` 在 `0x000000..0x014200` 与 `nflasha1.factory.bin` 完全一致。
  * README 中此前注明*“没有为未经实测的 FAT 时间戳变化放宽校验”*，本次真机数据正好补齐了这项实测依据。
* **修复建议**：
  * 保持严格安全边界，**不建议做宽泛模糊匹配**，建议在 `classify()` 中增加**精确受限的 FAT 目录项时间戳归一化检查**：
    1. 首先验证长度等于 `25,100,288` 且 FAT12 头部/根目录布局、`P1CHKSUM` 位置与参考原厂镜像完全一致；
    2. 仅将 FAT 根目录中指定目录项（如 `DAT2`、`DAT3`，或者明确白名单内的根目录项）的时间戳字段（偏移 `+13..+19`、`+22..+25`，共 11 字节/项）置零归一化后计算 SHA-256，要求**其余全部 ~25.1 MB 字节的哈希与归一化后的 `nflasha1.factory.bin` 100% 一致**，才归类为 `factory`（同时建议在 `transaction.json` 中额外记录 `updater_match_mode: "factory_fat_timestamp_normalized"` 及具体差异偏移，便于审计）。
  * 写入路径中，`write_plan(current, target)` 与 `updater_write.so` 均以实时读取的 `current`（及其原始 `sha(current)`）作为写入前校验基准，因此无需修改写入 worker，实测 146 个窗口写入与整分区 25.1 MB 回读均一次通过。

---

## 三、附：Windows 11 真机补充参考信息（实测已确认）

* **A7CR 普通大容量存储 USB 身份**：`VID 054C` / `PID 0E86`（单接口 `USBSTOR`，非多接口复合设备，未见 `MI_xx` 拆分）。
* **A7CR 临时服务模式 USB 身份**：`VID 054C` / `PID 0336`（显示名称 `Sony USB Device`），通过软件「准备服务模式驱动」成功触发，Zadig 2.9 绑定 WinUSB 后冷启动可稳定恢复为 `054C:0E86`。
* **写入实测数据**（`factory` → `pin`）：
  * 变化窗口数：`146`（总写入 `9,355,264` 字节，`P1CHKSUM` 所在 `0x00f80000` 4096 字节排在最后 `[145]` 写入）
  * 写入后整分区回读 SHA-256：`266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3`（精确匹配 `PIN_SHA`）
  * 冷启动后执行 `verify-device` 回读：`ok: true`、`updater_kind: "pin"`、`version: "2.01"`
* **制卡与升级实测**：
  * 独立读卡器：`Lexar RW310X`（Windows 识别为 `Removable Media`），32 GB SD 卡（相机内格式化 `FAT32`），软件制卡与回读通过。
  * 机身菜单成功刷入 `firmware-v2.30`（`BODYDATA.DAT` SHA-256 `248f4032...e311d7`）。

# A7CR 2.60 六槽滤镜使用与验证指南

用 [Mac 与 Windows 共用的六槽工具包](examples/sd260/A7CR-2.60-R2-firstframe.zip)，可以在电脑上制作六槽滤镜、换槽、调节强度、清零和复核成品。**工具只处理 v8 revision 2（R2）文件。当前没有可安装的 2.60 DAT。**

[图形界面用法](FIRMWARE-2.60.zh-CN.md) · [六槽制作与复核](validation/sd260-firstframe/prepare.zh-CN.md) · [逐槽检查条件](FIRMWARE-2.60-CONTINUITY.zh-CN.md#怎样读结果)

## 1. 确认版本和材料

需要 Python 3.12，只用标准库。下载 `A7CR-2.60-R2-firstframe.zip` 后，在下载目录核对 SHA-256。

| 平台 | 校验 ZIP 的命令 |
| --- | --- |
| macOS | `shasum -a 256 A7CR-2.60-R2-firstframe.zip` |
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 -LiteralPath .\A7CR-2.60-R2-firstframe.zip` |

预期摘要为 `2c77cc429c176f7a42ec8b6e76b8c39c82ba010dc22860801b0c34a7d2771e5a`，大小写不影响比较。将整包解压，进入同时含 `Start-R2.html`、`prepare-r2.pyz`、`R2-review.pyz` 和 `input` 的目录。打开 `Start-R2.html` 可按系统和编辑意图生成命令，实际操作在此目录的终端中完成。

## 2. 从零制作与复核

先用随包的 `input/six-slot-r2.a7crproject` 复现默认六槽。输出目录 `set-01` 必须尚未存在。按系统选一组命令，依次生成文件、核对整套输出、比较每个槽。

### macOS

```sh
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project input/six-slot-r2.a7crproject --output set-01
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-01
python3.12 -I -B -S -X utf8 R2-review.pyz check set-01/A7CR6.BIN --compare input/A7CR6.BIN --expect pair
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\input\six-slot-r2.a7crproject --output set-01
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-01
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\set-01\A7CR6.BIN --compare .\input\A7CR6.BIN --expect pair
```

前两条应报告 `checks_passed=true`、`format_version=8`、`native_contract=2`、`views=24`、`camera_io=false` 和 `install_authorized=false`。第三条应显示六槽全部相同。`--compare` 只列差异，返回成功不保证相同。

默认输出 `set-01/A7CR6.BIN` 为 191,452 字节，SHA-256 为 `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3`。可以用包内的 `A7CR-2.60-check.html` 逐槽检查名称、短码和 24 张标签图。

## 3. 修改、恢复和排错

保留 `Project.a7crproject` 和 `Slots` 文件夹。使用上面的第一条命令时，把 `--project` 及其后面的部分换成表中的参数。随后用第二条命令复核对应的新目录。

| 目标 | 替换后的参数 |
| --- | --- |
| 第 3 槽的配方换入第 5 槽，强度 75% | `--project set-01/Project.a7crproject --slot "5=set-01/Slots/slot-03.json" --strength 5=75 --output set-02` |
| 从默认工程清零全部六槽 | `--project set-01/Project.a7crproject --reset-all --output set-reset` |
| 从清零工程恢复到满强度 | `--project set-reset/Project.a7crproject --full-strength --output set-restored` |

- 换槽保留目标槽的名称和图像。检查标签是否仍与配方相符。低强度可能因舍入而无可见变化。
- 清零结果应为 `active_mask=0`、`full_reset=true`。核对空配方时选 `--expect empty`。恢复到 100% 后，默认示例应与原始 BIN 相同。要恢复自定义百分比或撤销换槽，请用编辑前保存的工程。
- 只有 BIN 时可以检查成品，无法恢复全部量化前的值。若中途报错，保留原始工程和中断目录，重新选择未使用的输出目录。

## 4. 从开机到视频回调，进展到哪一步

离线验证覆盖 168 项处理器用例，包括 74 项消息与进度、50 项两端联测、44 项流式读取。按预期拒绝异常输入也计作通过。

| 观察窗口 | 实际记录 |
| --- | --- |
| 10 份连续启动 | 4 份出现首代软件进度，0 份取得最终消费结果 |
| 50 项另行调度的联测 | 40 项完成软件返回，不能与连续启动合并计算成功率 |
| 延长视频观察 | 自定义与清零均发布到第 4 代，首批主辅节点归还，未见色表写出。后续 3 批共 6 个节点未归还 |

### 新增的主机队列和跨进程交接

电脑上的两进程实验对 6 组自定义、6 组清零逐字节复核，12 组均完成并退出。每个自定义槽的四段数据共 9,524 字节，包含 Gamma、矩阵、CC1 和残差。缺少数据、槽位不符、节点未归还或退出超时时，程序拒绝确认。该实验未解决连续启动中的第 5 代 Gamma 和视频节点归还问题。

## 5. 怎样看待 4.25 倍传输

包内 `evidence.html` 可切换模拟接收条件。六槽固定负载中，逐次刷新需写 102 张表，只有首次写入时为 24 张，每张 1,620 字节。4.25 是两种写入次数之比。

| 统计范围 | 逐次刷新 | 稳定保留 | 减少 |
| --- | ---: | ---: | ---: |
| 单次计价模型，含额外核验 | 165,240 B | 59,760 B | 63.83% |
| 接收端桌面消息，含帧头和事件号 | 169,188 B | 73,884 B | 56.33% |
| 三进程的两条桌面信道，含选槽交接 | 186,252 B | 90,948 B | 51.17% |

### 实际桌面消息开销

接收端稳态实验每槽往返从 19 次增至 67 次。每槽复位一次时合计 94,944 B，已知丢失一次时为 94,320 B。消息变小仍可能增加等待。连续启动中未发生的写入也不能计作节省。

### 把选槽交接和接收放进同一次实验

60 组三进程测试里，24 组自定义完成，6 组清零只核实了 CPU 副本，30 组故障均拒绝发出最终软件消息。表中两条信道的总量不含本地加载、监督和进程管理成本。

## 6. 发布条件

当前缺少同一次实际启动中两端的消息交接、全部视频读取者归还、图像处理器独立完成与复位信号，以及阻塞调用退出的证据。桌面传输量不能换算成实际带宽、帧率或画质。完整启动、异常恢复和图像输出均未通过验收。

[六槽联合验证](FIRMWARE-2.60-CONTINUITY.zh-CN.md) · [启动与恢复](FIRMWARE-2.60-BOOT-RISKS.zh-CN.md)

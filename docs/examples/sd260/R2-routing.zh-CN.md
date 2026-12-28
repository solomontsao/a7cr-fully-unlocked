# A7CR 2.60 R2：路由与通信修订的电脑准备包

本包更新路由与通信修订的配套说明，保留已验收的 R2 工程、BIN、检查页和电脑工具。**没有可安装的 2.60 DAT，真机验收尚未完成。** 出现异常的机身请遵守[项目安全提示](https://github.com/solomontsao/a7cr-fully-unlocked#readme)，不为本次研究开机或操作卡。

## 版本对应

| 项目 | 本次要求 |
| --- | --- |
| 目标固件 | 2.60（研究候选，未发布 DAT） |
| 唯一 BIN 契约 | v8 revision 2，24 张标签 |
| 制作器 | BIN Studio 1.1.0-rc3：从随包 R2 工程另存 |
| 固件 2.53 历史发布版 | v6 / v7；不能使用本包 R2 |
| 参数 21 | 不在制作器里启用；该选项会把文件迁移到 revision 3 |

候选只接收 R2；v6、v7、v8 revision 1 或 3 均不能改名使用。将来升级 2.60 前，先在电脑上重新制作、检查新版 BIN。现阶段不复制到相机卡。

## 制作与核验六槽

1. 下载 [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)。Mac 使用 Apple Silicon DMG；Windows x64 使用便携 ZIP 或安装 EXE。制作 BIN 无需相机驱动。本包沿用该制作器，没有重新发布桌面安装程序。
2. 打开本包 `six-slot-r2.a7crproject`，先另存个人副本。核对 X1D、5207、TEL、M9、NC、RN 六槽名称、短码、强度、原生配方和残差。
3. 选择“v8 · 原生配方 + 24 图（离线）”导出到新文件夹。用浏览器打开本包 `A7CR-2.60-check.html`，拖入导出的 BIN，确认识别为 **v8 revision 2**，逐一核对六槽与 24 张标签。
4. 默认工程原样导出应与 `A7CR6.BIN` 相同；六槽强度为 0% 的结果应与 `six-reset-r2.BIN` 相同。后者仅为电脑上的空配方对照，不是机身恢复工具。
5. 保存工程、导出文件和 SHA-256。普通 DCP / CUBE 导入会移除该槽原生配方；导入裸原生配方会清除该槽残差。RC3 新建工程、编辑不同修订或普通滤镜导入后，必须重新检查导出契约。

当前 DCP / CUBE 转换与原生联合拟合的限制见[制作器说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/BIN-STUDIO-LIMITATIONS.zh-CN.md)。本轮没有扩大这些能力。

## 比较新接收策略的开销

解压到电脑上的新文件夹。进入含 `receiver_budget.py` 的目录，使用 Python 3.12。该工具只读命令行参数、输出 JSON，不需要依赖、网络、驱动或设备。

macOS：

```sh
python3 -I -B -S receiver_budget.py --policy adaptive --scenario stable
python3 -I -B -S receiver_budget.py --policy adaptive --scenario every-loss
python3 -I -B -S receiver_budget.py --policy reserve --scenario stable
python3 -I -B -S receiver_budget.py --policy off
```

Windows PowerShell：

```powershell
py -3.12 -I -B -S receiver_budget.py --policy adaptive --scenario stable
py -3.12 -I -B -S receiver_budget.py --policy adaptive --scenario every-loss
py -3.12 -I -B -S receiver_budget.py --policy reserve --scenario stable
py -3.12 -I -B -S receiver_budget.py --policy off
```

默认负载为六个相互独立的会话；每个会话先使用四个通道，再使用末通道 13 次，共 102 次使用。每次全传写 1,620 字节；监测一次全传另需 1,620 字节完整回读和 32 字节完成记录；每次查询与应答合计 60 字节。

| 策略与假设 | 全传次数 | 查询次数 | 完整回读次数 | 合计字节 |
| --- | ---: | ---: | ---: | ---: |
| off：每次全传 | 102 | 0 | 0 | 165,240 |
| reserve：接收状态稳定保留 | 24 | 102 | 24 | 84,648 |
| adaptive：接收状态稳定保留 | 30 | 78 | 6 | 63,192 |
| adaptive：每次失效 | 102 | 12 | 12 | 185,784 |

adaptive 首次使用通道时不增加读回；同一代次连续两次无法获得保留时停止额外监测，继续全传。稳定示例少 61.76% 字节；持续失效示例多 12.43%。这些值只按载荷字节等权计算，不能换算为机身帧率、真实总线流量或功耗。四个模式是软件模型参数，不会切换相机策略。

`--sessions` 为 1–1000，`--repeats` 为 0–10000；`once`、`alternating`、`cpu-stale` 可用于其他失效假设。结果中的 `hardware_ack_verified`、`skip_authorized`、`device_enabled` 永远为 false。错误参数返回非零退出码。

`isp_budget.py` 保留上一阶段的 52 字节协议模型，`receiver_budget.py` 使用本轮 60 字节查询和单独完成记录；两者不能混用费用。旧工具及 `isp_capture.py` 三文件核对的具体命令见[上一阶段指南](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/examples/sd260/R2-handoff.zh-CN.md)。这些工具都不能采集或认证硬件回执。

## 核验完整文件

macOS，在解压目录运行：

```sh
shasum -a 256 -c SHA256SUMS.txt
```

Windows PowerShell：

```powershell
Get-Content .\SHA256SUMS.txt | ForEach-Object {
    $digest, $file = $_ -split '  ', 2
    $item = Get-FileHash -Algorithm SHA256 -LiteralPath $file -ErrorAction Stop
    if ($item.Hash -ne $digest) { throw "Hash mismatch $file" }
    Write-Output $file
}
```

应校验九个文件。清单用于发现内容差异。不要用预算工具输出或校验成功代替机身验收。

[本轮实现与验收](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-ROUTING.zh-CN.md) · [源码与证据](https://github.com/solomontsao/a7cr-fully-unlocked/tree/research/sd260-r2-runtime/docs/validation/sd260-routing)


## 本轮配套关系

路由与代码空间修订属于候选固件的应用组件，没有改变 BIN 契约、六槽资源或接收费用模型。制作器继续使用 BIN Studio 1.1.0-rc3，本包不包含新桌面安装程序。原工程可继续编辑并重新导出 R2；在正式升级前仍须检查新导出文件。机内 AP / CP 服务、ISP 回执和 SDK 阻塞恢复的验收状态以本轮完整报告为准。

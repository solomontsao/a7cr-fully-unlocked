# A7CR 2.60 · 六槽 R2 联合验证与使用说明

**已有六槽 BIN 时，可用核验包查看每槽配方、残差和标签差异。** 工具只读电脑文件，目标是 v8 revision 2（R2）。当前没有可安装的 2.60 DAT。

[下载 Mac 与 Windows 核验包](examples/sd260/A7CR-2.60-R2-continuity.zip) · [图形界面制作](FIRMWARE-2.60.zh-CN.md) · [换槽与整套强度调整](FIRMWARE-2.60-FIRSTFRAME.zh-CN.md)

## 在电脑上使用

1. 核验包的 SHA-256 为 `f3339c1cfb705b4cddc56f505e81eba43d0846db97bc0aef6f2ec17d56858476`。解压到新目录，保留其中的示例 BIN 和工程。
2. 在本地浏览器打开 `A7CR-2.60-check.html`，拖入自己的 `A7CR6.BIN`。确认 **v8 revision 2**，逐槽查看普通、选中、紧凑和竖向标签。短码变更后需人工核对字形。
3. 要看固定实验中的六种传输条件，打开 `A7CR-2.60-traffic.html`。该页使用内嵌记录，个人 BIN 的内容不会改变图表。
4. 要逐槽比对，在含 `R2-review.pyz` 的目录用 Python 3.12 运行下面一组命令。先把 `我的滤镜.BIN` 换成实际文件路径。首次试用可直接填 `A7CR6.BIN`。

### macOS

```sh
shasum -a 256 -c SHA256SUMS.txt
python3.12 -I -B -S -X utf8 R2-review.pyz check "我的滤镜.BIN" --compare A7CR6.BIN --expect pair
python3.12 -I -B -S -X utf8 R2-review.pyz check six-reset-r2.BIN --expect empty
python3.12 -I -B -S -X utf8 R2-review.pyz traffic
```

### Windows PowerShell

```powershell
Get-Content -LiteralPath .\SHA256SUMS.txt | ForEach-Object {
    $expected, $name = $_ -split '  ', 2
    if ((Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) { throw $name }
    Write-Output "OK  $name"
}
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check ".\我的滤镜.BIN" --compare .\A7CR6.BIN --expect pair
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\six-reset-r2.BIN --expect empty
py -3.12 -I -B -S -X utf8 .\R2-review.pyz traffic
```

### 怎样读结果

| 检查条件 | 通过的含义 |
| --- | --- |
| `--expect valid` | R2 格式完整，允许混合槽位 |
| `--expect native` | 六槽都有原生配方 |
| `--expect pair` | 六槽都有原生配方和非零残差 |
| `--expect empty` | 六槽都没有原生记录，残差全部为零 |

`--compare` 会列出差异。即使内容不同，检查条件满足时也会返回 0。返回 1 表示检查失败，2 表示命令参数错误。加上 `--json` 可查看 `changes.slots[]`。工具区分原始图像字节与可见像素，透明区域或行尾填充不同可能不改变外观。

## 当前证据能回答什么

### 通信与冷启动

电脑端将 2,688 字节的快照交付记录拆成 12 片。最后一份回执丢失时，发送端仅看到 11 份确认，接收端仍可能拿到完整记录。即使收齐 12 份回执，接收端也可能在使用前关闭。

普通启动延长至 550 个模拟脉冲时，记录到 547 次来源交接、546 次归还，结束时还有一笔在途。此窗口内未观察到新配方进入受管理的发布流程。另行安排调度的颜色联测不能与这段记录拼接成连续启动成功的证据。

### 配方、并发和整套恢复

两条路由、六个槽位、两种运行参数共核对 24 组软件结果。压力实验连续发布 68 代，刻意占满 56 个快照位置。后 12 次均先保留上一代，最后一个引用释放后仍需下一次调度。

文件服务恢复实验覆盖 36 个用例。发出取消请求后，程序保留仍在使用的缓冲。若关闭调用一直不返回，就不能承诺有限时间内完成退出。

### 4.25 倍开销到底减少了多少

每槽 17 次使用涉及 4 个目标，写入次数之比为 4.25。下表按六槽共 102 次使用计算，每次完整写入 1,620 B。合计另计查询与回复、完成记录以及活动表读回。

| 模拟条件 | 每槽全传 | 六槽合计 | 相对逐次刷新 |
| --- | ---: | ---: | ---: |
| 无接收服务 | 17 | 165,240 B | 基准 |
| 稳定保留 | 4 | 55,680 B | 减少 66.30% |
| 每槽第 9 次使用前丢失 | 5 | 75,504 B | 减少 54.31% |
| 每槽第 9 次使用前复位 | 5 | 75,504 B | 减少 54.31% |
| 每次重复前均丢失 | 17 | 168,552 B | 增加 2.00% |
| 第 9 次获准保留后、最终复核前复位 | 13 | 140,280 B | 减少 15.11% |

该模型在首次复用前完整读回活动表，后续每次仍要求接收端确认保留。表内不含实际总线、缓存或等待成本。[后续桌面消息实验](FIRMWARE-2.60-FIRSTFRAME.zh-CN.md#实际桌面消息开销)使用不同的统计范围。

### 异步视频入口与跨核一致性

在指定调度下，读取一份 48 字节参数时，若另一任务恰好在两次 24 字节读取之间更新内容，读者可能取得两版混合的数据。5 份未刻意延迟的采集中没有观察到这种重叠。该实验涉及对焦相关任务，不能据此推断色表消费或视频画面异常。

## 如何复核与决定是否可以发布 DAT

在仓库根目录用 `python -I -B -S scripts/verify_public_docs.py` 核验公开文档。历史整树检查只适用于对应存档。实际机内通信、图像处理器独立完成与复位、异步视频的最终消费和阻塞调用退出仍未确认。离线传输量不能作为放行依据。

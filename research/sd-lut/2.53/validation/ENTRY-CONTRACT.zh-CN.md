# 视频上传独立验收的复跑方式与证据范围

`verify_a7cr_candidate_contract.py` 不导入生产补丁清单、生产汇编器或生产模拟器来取得期待值。它独立固定 A7CR 地址、12 个允许改动范围、原版/目标 CP SHA 与行为要求；依赖同目录 `verify_a7cr_consumer_contract.py` 的通用 Unicorn 内存/指令回放类。

输入是从公开 2.52、2.53 固件按项目解包工具提取的 `cpapp-b.bin`：

| 输入 | SHA-256 |
| --- | --- |
| 2.52 默认 CP | `09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0` |
| 2.53 默认 CP | `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c` |

安装项目的研究验证依赖（Python、Unicorn、Capstone）后，在仓库根目录执行下面的一条命令。将示例输入路径换成实际解包路径；输出文件必须尚不存在。命令使用单行形式，适用于 macOS shell 与 Windows PowerShell，不依赖任何作者机器路径。

```text
python research/sd-lut/2.53/validation/verify_a7cr_candidate_contract.py --source build/firmware-252/cpapp-b.bin --candidate build/firmware-253/cpapp-b.bin --output build/entry-candidate-contract.json
```

归档报告 `entry-candidate-contract.json` 有 74 项通过，包括：

- 两个真实 native 配置复制窗口的 32 次顺序/结果等价回放。
- 两个 owner × 四个目的端的真实 consumer → 八段上传 → ACK → 原 unlock；普通 host buffer 复制不产生硬件 ACK，重复消费不重复上传。
- 上传途中切换 bank、缺设备、旧参数副本、非自定义参数、保留目的端、非 consumer 调用 uploader、非法 owner 值 2/3/127/255 的负控。
- 12 个真实 controller/FNV 负控：保留有效 A7L6 header，仅破坏所选槽的一个 payload 字节，覆盖旧 descriptor 为 0 或 0x0201。无效表使 descriptor 回到 0，保持原生 updating flag，原生 counter 从 2 正常推进到 3；没有误清理或构建自定义表。
- 480 组直接执行成功接管 guard 与两条状态清理指令的组合，合并记录为一项。模式 0 必须存在 cache；模式 1 依照已验证路径允许无 cache。

`native-consumer-contract.json` 是更早的 52 项独立基线归档，验证 owner 发布/双帧复制、native consumer 的 256 个 dirty 值、四个原生 uploader 以及复制循环等价。它额外使用了 SHA `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` 的旧研究固件回读与固定版本上游源文件做逐字节对照。该参考并非整份原厂镜像，未随本仓库发布，**CI 不声称重新执行这份 52 项归档**。当前 74 项验收只需要上表两份可解包 CP，不依赖那份私人参考或上游源文件目录。

所有结果都是离线指令和文件验证。合成 RAM/MMIO、明确建模的 memcpy/lock/config-writer 等调用边界不模拟实际 ISP/DMA/cache 时序；上传函数内同步复制完成也不等于某一显示帧完成。`camera_io` 为 false，`hardware_acceptance` 为 pending。没有原 CP 二进制、用户拍摄文件或作者绝对目录随本证据目录发布。

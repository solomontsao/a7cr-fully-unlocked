# 共同 apply 的事件、软件发布与硬件边界

截至 2026-12-12，本次只读追踪未能证明 Gamma、colour 与 residual 在同一捕获代际、同一帧共同提交。已确认的事件锁只覆盖事件对象操作；相邻的两个 apply 调用包含软件参数复制和 bank selector 更新；后续另一条参数写入路径到达由 handle 指定的寄存器窗口形态接口。窗口的实际地址、可见时刻和共同锁存条件尚未闭合。

输入为 A7CR 2.53 的 `cpapp-b.bin`，固定 SHA-256：

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

本文地址均为虚拟地址，文件偏移为 `VA - 0x108000`。`5EA744`、`5E9A4C` 为 ARM 指令，其余所列入口为 Thumb。结论来自原始二进制的静态指令与控制流检查；本次没有新增模拟成功的 producer、硬件 helper、运行时 hook 或 DAT，也没有相机读写。此前 [REPORT.md](REPORT.md) 的 48 + 14 项构造输入检查及其 JSON 保持原样，本次追踪不增加其通过数量。

## 1. collector 的调用顺序已确定

`4DCE08` 的后段使用 owner `0x173DD98`，顺序如下：

| 调用地址 | 目标与参数 | 已确认的作用或边界 |
|---|---|---|
| `4DD37A` | `5EA744(0x3A, 0x100, 2, sp+0x18, 4)` | 等待事件位；第 5 个参数是等待参数，尚未确定时间单位 |
| `4DD38C` | `B443D8`，仅在等待返回非零时调用 | 日志路径存在正常返回出口 |
| `4DD396` | `5E9A4C(0x3A, 0x100)`，同一非零路径 | 补置事件位后，控制流继续到 apply |
| `4DD3AC` | `74C830(owner, master+0x3964)` | colour 软件发布入口 |
| `4DD3B2` | `ADB18C(owner)` | Gamma 软件发布入口 |
| `4DD3B8` | `8DE250(owner)` | 另外的后续处理；本文不将其归为 residual 共同提交 |
| `4DD3C2` | `5E9A4C(0x3A, 0x800)` | 发布另一事件位 |
| `4DD3C8` | `4E1B2C(owner)` | 继续执行 collector 的后续路径 |

`4DD37E` 在等待返回零时直接跳到 `4DD39A`；非零路径在日志与置位之后也进入这里。`B443D8` 的正常返回出口为 `B4443E..B44446`，包含栈恢复和 `BX LR`。因此这段代码不能解释成“等待失败必然取消两路 apply”。这只是已确认的控制流；没有假定所有日志调用在任意设备状态下都能返回。

调用邻接只确定当前任务中的执行顺序，未证明所取结果属于同一代，也未证明这两次调用之间具有跨任务、跨核或中断排他。

## 2. 事件操作的排他范围止于函数内部

`5EA744` 与 `5E9A4C` 均从 `0x1B2FDA4 + 4*(event_id-1)` 取得事件对象，使用对象 `+0xC` 的事件位和 `+8` 指向的属性。两者均通过 `0x1B845DC` 的 `LDREX/STREX` 实现内部锁，并使用 `DMB`、`DSB`、`SEV`；争用路径可执行 `WFE`。

`5EA744` 在 `5EA838` 提取 mode 的 bit 0。collector 传入的 mode 为 2，该位为零；`5EA91C..5EA928` 比较 `(event_bits & mask) == mask`。未就绪且等待参数非零时，它将 mask/mode 写入任务 `+0x48/+0x4C`，在 `5EA970` 调用 `5F4CD0`，释放内部锁后经 `5F5928` 进入调度路径。返回值与观察到的事件位分别取自任务 `+0x24/+0x50`。

| 路径 | 释放内部锁的指令 | 后续 |
|---|---|---|
| 等待需要阻塞 | `5EA97C: STR r0,[r8]`，写零 | `DSB/SEV` 后调用调度函数 |
| 事件已满足 | `5EA9F0: STR r0,[r8]`，写零 | `DSB/SEV` 后走返回路径 |
| 未满足且不等待 | `5EAA08: STR r0,[r8]`，写零 | 返回非零状态 |
| 事件置位与唤醒完成 | `5E9C68: STR r4,[sl]`，写零 | `DSB/SEV`，必要时调度，再返回 |

等待函数的共同返回路径在 `5EAA34..5EAA44` 清除 CPSR 的 IRQ mask 并返回；置位函数在 `5E9C7C..5E9C90` 做相同处理。参数无效等提前返回路径也没有把已取得的内部锁留给 caller。因此这把锁不覆盖后面的 `74C830`、`ADB18C`，也不能用这些内部 barrier 推导两个组件的原子锁存。是否存在其他外围排他，仍需另证。

`5E9B80..5E9B88` 对对象 `+0xC` 执行读、OR mask、写回，随后遍历等待任务并唤醒满足条件者。事件清除行为同时受 mode 的 `0x10/0x20` 位及事件属性控制。尚未找到事件 `0x3A` 的创建描述符，故本文不假定该事件的自动清除属性，也不把数值 4、8、1 解读成毫秒。

事件的已确认对端如下：

- `4DC2D0` 的处理路径先等待 `event 0x3A / mask 0x40 / mode 2 / 等待参数 8`，在 `4DC4BA` 调 `B3A270`、`4DC4BE` 调 `AC6E78` 后，于 `4DC4C8` 置 `0x100`。所以 collector 等待的 `0x100` 对应另一阶段的通知，未携带 Gamma/colour 的共同 epoch 或 bank 身份。
- `4DA0D8` 校验请求信息后，仅在参数低字节等于 3 的分支，于 `4DA174` 等待 `event 0x3A / mask 0x800 / mode 2 / 等待参数 1`。返回非零的日志路径仍可继续；其他模式绕过该次等待。这不能证明所有更新路径都被 `0x800` 排他保护。

单个 parent queue 的顺序也不足以替代两个组件 worker 的生命周期证明：Gamma 和 colour 的子队列分别为 `0x186DAE8`、`0x179C69C`。此前的共同源、独立 busy 收集及入队失败证据见 [REPORT.md](REPORT.md)。

## 3. 两个 apply 入口可见的软件更新

`74C830` 在 `74C83C` 读取 `owner+0xA4` 的 colour 结果指针。`ADB51E` 等 getter 经 `ADB760` 访问全局指针表 `0x1A21AF4`，随后调用 `75DBF6`、`75DC3E` 等参数复制 helper。这里没有从函数名推定硬件已经生效。

两个容易被误读为硬件提交的辅助入口，其实际指令很短：

- `74C8BE -> 745500` 调用 `75971C` 后，将输出对象 `+0x70` 写零；`75971C` 本身是 `BX LR`。
- `74C8C4 -> 7454FE` 的目标本身也是 `BX LR`。

`74C8DC..74C8FE` 还读取 `owner[0xC]+0xB94` 的 colour busy bit 3，更新输出 `+0x74/+0x75`。这些操作支持“软件参数与状态发布”的结论。本文未穷尽所有 colour helper 的后续消费者，不能据此断言 colour 路径完全没有硬件访问；共同硬件 latch 尚未识别。

Gamma 入口 `ADB18C` 读取 `owner[0x90]+0x4D2` 等 flag，再调用 `AD4FF2`。此前已确认该 flag 对应 `master+0x391A`，且不是代际编号。第一个 flag 非零时，`AD500E..AD5014` 翻转软件 bank selector `0x206E198+0x3F88`。随后 `AD501A` 调用 `457A18(0x206E198+0x278)`。

本次继续解析了这些间接回调，未替代其执行结果：

| 间接入口 | 原生注册路径 | 已确认的回调内容 |
|---|---|---|
| `457A18` 取 `0x20756B4+0x2C` | `ADF660 -> ADE096`；`ADE290..ADE298` 写入 Thumb 指针 `ADEA47` | 非空分支 `ADEA46..ADEA54` 只将参数 `+0x2D0` 的字节 XOR 1 |
| `ADF6AA` 取 `0x20756B4+0` | 同一初始化路径；`ADE218..ADE220` 写入 `ADE337` | `ADE336..ADE34A` 经真实 `61E824` 复制 `0xD0` 字节 |

`457A18` 在调用回调前将参数加 4，因此这条调用链中的第二个软件 selector 位于 `0x206E198+0x54C`。该入口还受空指针及 `0x1AC2E9C` bit 7 的条件影响。`AD5102..AD5124` 继续更新 `0x206E198+0x3F89..0x3F8C` 状态。

注册指令证明此初始化路径会填入哪些函数指针，不等于已经读取到相机运行中的 callback table。上述 RAM selector 更新与参数复制均未给出 Gamma、colour、residual 共同锁存的确认信号；也没有证明它们被同一外围临界区覆盖。

## 4. 后续参数写入到达 handle 指定的窗口

原始调用链中另有 `B308C2 -> ADB316`。`ADB316` 先调用 `AD512E`，再于 `ADB346` 调用 `AD56B8`。后者读取 `0x206E198+0x3F88`，选择 `0x206E198 + 0x2660 + bank*0xA94`，并尾调用 `457A74`。

`457A74` 使用回调表 `0x20756B4+0x30`；初始化的 `ADE29C..ADE2A4` 将这里设为 `ADEA6F`。`ADEA6E` 的条件路径可进入 `ADDA94`；其 `ADDA62` helper 及其他条件分支到达下列窗口写入：

| 原指令范围 | 基址取得方式 | 写入形态 |
|---|---|---|
| `78B56C..78B5AE` | `78B574` 读取 `handle+4` | 写 `base+0xAA00`；对 `base+0xAA04` 读改写；写 `base+0xAA08` |
| `78B790..78B7D0` | `78B798`、`78B7B8` 读取 `handle+4` | 批量 `STM` 到 `base+0xAA54` 和 `base+0xAA78` |
| `79AFD2..79B020`，另一条件路径 | 读取 `handle+4` | 对 `base+0x1A10` 读改写，并写 `+0x1A20/+0x1A24/+0x1A34/+0x1A38` |

这些是具体的寄存器窗口形态访问，不是对软件 bank 翻转的另一种命名。不过，本次未闭合该 handle 的实际物理基址、地址映射属性以及目标是直接 MMIO、影子 RAM 还是后续上传缓冲区；也未找到足以将这些写入与 colour、residual 一起绑定到同一帧的 latch、完成中断或硬件回读。多个 `STR/STM` 的指令顺序本身不能证明设备只会看到完整的一组新参数。

到这里按研究范围停止。把这些目标地址简单映射为模拟器 RAM，或让外部写入/等待 helper 固定返回成功，都不能补足设备可见性与共同提交证明。

## 5. 最小剩余缺口

要把现有共同源和相邻 apply 提升为生产共同提交，至少还需补足以下三组关系：

1. **同代结果与稳定输入。** 实际 worker start/finish、成功状态、recipe/residual bank 必须关联到同一捕获 epoch，并保持源快照和 native basis 在期间稳定。busy 清零、事件位和可重复合并的 `+0x5D` flag 均不能单独提供这一身份。
2. **完整的软件排他边界。** 确定事件 `0x3A` 的实际属性及所有相关更新者，证明 prepared 合并、colour 结果选择、Gamma selector 更新与后续上传受同一所有权约束。当前已确认的事件内部锁在 apply 前释放；尚未证明外部锁、队列串行性或中断约束覆盖整个区间，也未证明任一组件入队/生产失败时两路共同保留旧结果。
3. **设备共同可见的提交点。** 解析实际 handle 与存储属性，闭合 colour、Gamma、residual 的上传路径，识别共同 latch/ack 或等效机制，以及上传失败和超时时的行为。需要能证明硬件不会消费跨代或部分更新，而非只证明两个函数先后返回。

部分地址与所有权关系仍可继续做静态追踪；本次证据没有跨过最后的设备可见性边界。它不构成实机验收，不解除生产运行时、A7CR forward model 或色彩标定的 pending 状态。

## 6. 原指令复查方法

使用本地合法持有的固定摘要 CP 文件与 Python `capstone` 即可复查地址。以下脚本只读输入并输出反汇编，不运行任何指令、不模拟硬件、不修改固件。`--span` 为十六进制的 `起点:终点:arm|thumb`，终点不包含在内；只有已确认的代码范围才应作为指令解释。

```python
import argparse
import hashlib
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB

p = argparse.ArgumentParser()
p.add_argument("--cp", required=True, type=Path)
p.add_argument("--span", required=True, action="append")
a = p.parse_args()
blob = a.cp.read_bytes()
expected = "1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c"
if hashlib.sha256(blob).hexdigest() != expected:
    raise SystemExit("CP SHA-256 mismatch")
base = 0x108000
for spec in a.span:
    start_text, end_text, mode_text = spec.split(":")
    start, end = int(start_text, 16), int(end_text, 16)
    if not base <= start < end <= base + len(blob):
        raise SystemExit("span outside CP image")
    modes = {"arm": CS_MODE_ARM, "thumb": CS_MODE_THUMB}
    if mode_text not in modes:
        raise SystemExit("mode must be arm or thumb")
    decoder = Cs(CS_ARCH_ARM, modes[mode_text])
    print(f"SPAN {start:08X}:{end:08X}:{mode_text}")
    cursor = start
    for ins in decoder.disasm(blob[start-base:end-base], start):
        print(f"{ins.address:08X} {ins.bytes.hex():10} {ins.mnemonic:8} {ins.op_str}")
        cursor = ins.address + ins.size
    if cursor != end:
        raise SystemExit(f"incomplete decode at {cursor:08X}; check code boundary")
```

例如将代码保存为临时的 `inspect_boundary.py`，运行：

```sh
python inspect_boundary.py --cp /absolute/path/cpapp-b.bin \
  --span 4DD36C:4DD3CC:thumb \
  --span 5EA744:5EAA48:arm \
  --span 5EAA84:5EAA90:arm \
  --span 5E9A4C:5E9C94:arm \
  --span 7454FE:745510:thumb \
  --span ADEA46:ADEA56:thumb \
  --span ADE336:ADE34C:thumb \
  --span AD56B8:AD56E0:thumb \
  --span 78B56C:78B5B0:thumb \
  --span 78B790:78B7D2:thumb
```

这个复查命令只重现主要指令锚点。完整控制流还需按正文所列调用入口、条件分支和注册路径继续检查；它不是运行时测试，也不把线性反汇编当作实际路径可达性证明。

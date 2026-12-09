# 2.52 AP 内存布局与 Sony SD 接口独立复核

本次直接比较精确的 2.51 AP 与最终 2.52 AP，并执行最终 AP 中的四个 Sony SD 包装函数。验证脚本不导入生产 AP 补丁器；所有操作限于本地普通文件和 Unicorn 内存，未访问相机、实体 SD、签名私钥或网络。**SDK 时序、真实媒体就绪、Sony 动态加载器、菜单缓存与拍摄结果仍待真机验收。**

| 对象 | SHA-256 |
|---|---|
| 2.51 AP，99,960,744B | `69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b` |
| 2.52 AP，99,960,744B | `60939dab8d2d8d8b691e303517df31a7e9a95396de478ff968de77f6098a3a98` |
| 最终 worker `.code`，25,185B | `40b1be49dadbc1e659a43fc9ec0544dd40a230295ea6d45ab2f51eae1566d9c8` |
| 被替换的 2.51 worker `.code`，23,644B | `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902` |

## AP 差异及入口

两个 AP 长度相同，实际改变 23,775 字节，全部位于下面五个允许区间。**2.52 复用已经放置 2.51 worker 的区域，不能使用“原区域全零”的旧前提。** 验证脚本先绑定 2.51 worker 摘要，再将最终 ELF 的 `.code` 与最终 AP 逐字节比对，并核对尾部对齐及 NOP 填充。

| 文件区间，右端不含 | 用途 |
|---|---|
| `[0xa0,0xa8)` | 唯一 RW `PT_LOAD` 的 `p_memsz` |
| `[0x3e902f8,0x3e90308)` | `A7C2H001A7CRIC05` 更新为 `A7C2H001A7CRIC06` |
| `[0x3e958b8,0x3e958bc)` | 第一条工厂 BL |
| `[0x3e959cc,0x3e959d0)` | 第二条工厂 BL |
| `[0x3e96000,0x3e9e000)` | 新 worker 与受约束填充，32KiB RX 映射 |

原生入口 `0x337b04c`、`0x34a93f0` 仍分别跳往原寄存器保护 stub `0x3e95834`、`0x3e95948`。stub 中仅两条 BL 改变：工厂由 `0x3e96fc0` 改为 `0x3e971a8`。对整个 RX `PT_LOAD` 的直接 B/BL 扫描显示，区间外进入当前 worker 的引用恰为这两条工厂调用。旧 2.50 worker `[0x3e90310,0x3e95834)` 保持不变。

该扫描不会排除任意计算指针、未知索引运算或另一个动态模块产生的访问，不能作为形式化的全系统无引用证明。寄存器、并发、重试及完整 hook → worker 交接另由本版 `startup-validation.json` 与多智能体 review 覆盖。

## 独占启动状态的 ELF 声明

原 RW 段 VA 为 `0x51b7718`，原 `p_memsz=0x46ea7b8`，末端 `0x98a1ed0`。2.52 将该字段精确增加 304B 至 `0x46ea8e8`，末端为 `0x98a2000`；其中 48B 是对齐空隙，`[0x98a1f00,0x98a2000)` 是 64B 对齐的独占 256B 启动状态。

新增状态位于所有原有 allocatable section 声明范围之外，也不与其他 PT_LOAD 相交。原 `p_filesz`、文件长度、其余程序头全部不变，扩展后仍在原先最后一个 4KiB 映射页内。零初始化的依据是 ELF `p_memsz` 超出 `p_filesz` 的零填充规则；**真实 Sony 动态加载器对该最终工件的加载仍待验收**。这比继续借用原 Sony `.bss` 中 `0x8ec7acc` 更能明确内存归属，但不构成旧地址现场冲突已经得到证明。

## 四个 SD 包装函数及真实指令执行

以下四段在 2.51 与 2.52 中逐字节相同。各自 PLT 指令也相同，并通过 ELF 重定位确认 Fsys 导入名称；包含共用错误映射器的整页 `[0x367f000,0x3680000)` 同样未改变。

| 包装函数地址/区间 | 调用约定 | 实际观察语义 |
|---|---|---|
| open `[0x367f67c,0x367f69c)` | `open(path, flags, handle_out)` | 转发至 `Fsys_Open(path, handle_out, flags)`；返回值经过 Sony 错误映射 |
| close `[0x367f69c,0x367f6b0)` | `close(handle)` | 转发 `Fsys_Close`，再映射错误码 |
| read `[0x367f6b0,0x367f6ec)` | `read(handle, buffer, length, got_out)` | Fsys 非负字节数写入 64 位数值的 `got_out`，wrapper 返回 0；短读/EOF 的数量分别保留；错误时不覆盖 `got_out` |
| write `[0x367f6ec,0x367f724)` | `write(handle, buffer, length)` | 恰好写满返回 0；短写或零写返回 1；错误进入相同映射器 |

独立执行 **28 个用例**：无偏移和 `0x40000000` 偏移各 14 个，覆盖 open 的 flags 1/14/22 与错误、read 的完整/短读/EOF/错误、write 的完整/短写/零写/错误、close 的成功/错误。执行的是最终 AP 的包装函数和错误映射器，只有 PLT 导入的 Fsys 调用被替换；核对参数、返回码、read 数量指针，以及 X19–X29 和栈指针保持。该测试不使用主 worker 的 SD 模型来代替被测包装函数。

flags 14 的 `Create|Truncate`、flags 22 的 `Create|Append` 提供者语义来自[既有 2.51 Fsys 库审阅](../../2.51/validation/AP-SPACE-SD-ABI.zh-CN.md)；本轮新增验证的是最终 AP 确切转发这些值。没有重新执行 `libInfraFsys.so`、驱动或实际介质。短写后不应假定可重试整个载荷；close 错误也不证明内部句柄的真实释放状态。write/close 的模型成功不等于断电后日志必然存在。

## 复跑

安装仓库 `requirements-sd-lut.txt` 所列研究依赖，提供精确 2.51/2.52 AP 与当前 2.52 编译 ELF。脚本会固定摘要并拒绝既有输出目录；不会生成或修改固件。

```sh
python research/sd-lut/2.52/validation/verify_ap_space_sd_abi.py \
  --base-ap /path/to/extracted-251/appFw.so \
  --ap /path/to/extracted-252/appFw.so \
  --worker-elf /path/to/compiled-252/sync-worker.elf \
  --output /path/to/new-ap-sdk-audit
```

Windows 可使用 `py -3.12`，并将路径换成本机路径。输出为[AP 布局与接口报告](ap-space-sd-abi.json)及[28 项包装函数执行记录](sony-sd-wrapper-execution.json)。`ok=true` 仅表示这些固定字节和离线指令检查通过，不表示真机通过。

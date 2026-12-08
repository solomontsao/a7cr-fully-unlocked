# 2.51 新代码区域与 Sony SD 日志接口独立复核

本记录审查固定的已发布 2.50 固件本体，为 2.51 的代码布局和诊断接口提供前提证据。它不代替新 DAT 的完整校验、事务测试或真机验收。所有执行均使用本地文件和内存接口替身，没有操作相机或 SD 卡。

基底 AP 的 SHA256 为 `a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e`。新 worker 区间 `[0x3e96000, 0x3e9e000)` 共 32,768 字节，在该 AP 中全部为零，区间 SHA256 为 `c35020473aed1b4642cd726cad727b63fff2824ad68cedd7ffb73c7cbd890479`，完整位于可读、可执行的 `PT_LOAD` 内。原 2.50 worker 和两个 hook stub 保留原位。

检查覆盖原生 `.text/.plt/.init/.fini`、既有自定义入口、旧 worker 的实际指令及 stub：没有直接分支、条件分支、ADR/ADRP 或 literal load 指向新区域；没有 ELF 重定位或符号指向该区域，也没有对齐的 4/8 字节地址表项。旧 worker 的外部直接引用恰为 `0x3e958b8`、`0x3e959cc` 两个 BL，原目标均为 `0x3e90e60`。worker 指令与数据边界使用归档 ELF 的 `$x/$d` 符号判定，并把 `.code` 逐字节绑定到 AP；没有把路径字符串中的偶然指令编码当作分支。

因此新补丁只允许改变以下四段，其他 AP 字节和文件长度必须保持一致：

| 区间（右端不含） | 用途 |
| --- | --- |
| `0x3e902f8..0x3e90308` | 既有版本标记更新为 `A7C2H001A7CRIC05` |
| `0x3e958b8..0x3e958bc` | 第一个 stub 的工厂 BL |
| `0x3e959cc..0x3e959d0` | 第二个 stub 的工厂 BL |
| `0x3e96000..0x3e9e000` | 新 worker 及受约束填充 |

静态扫描不能形式化排除任意计算指针、未知索引运算或另一个动态模块产生的访问；结论限定为固定本体的静态引用检查通过。最终发布仍需绑定新 AP 中实际 worker 字节，并执行入口、事务和恢复测试。

Sony SD 包装函数来自同一固定 AP，接口为：

| AP 地址 | 调用约定 | 关键返回语义 |
| --- | --- | --- |
| `0x367f67c` | `open(path, uint32 flags, void **handle)` | 内部调用 `Fsys_Open(path, handle_out, flags)`，随后映射 Sony 错误码 |
| `0x367f6ec` | `write(handle, buffer, uint64 length)` | 完整写入返回 0；短写或零写返回 1；底层负错误映射为非零 Sony 状态 |
| `0x367f69c` | `close(handle)` | 调用 `Fsys_Close`，随后映射错误码 |

独立执行了真实包装函数指令，在无地址偏移和 `0x40000000` 偏移下共 20 个用例，覆盖 open 参数换位、flags 1/14/22、完整写入、短写、零写和错误映射；X19–X29 与栈指针保持。只有导入的 Fsys 调用是替身，没有使用主 worker 的 SD 模型代替被测包装函数。

从 2.50 n15 提取的 `libInfraFsys.so` 大小为 687,960 字节，SHA256 为 `33451a884b65f946ac8aca44b620cd3cec677d05752c52f2ff0e212a01824bfa`。内部按 `flags & 0x1c` 分派，`0x0c` 分支的原始诊断字符串为 `Create|Truncate`，`0x14` 为 `Create|Append`，模式表对应 `w+`、`a+`。因此 flags `0x0e` 表示写入并创建/截断，`0x16` 表示写入并创建/追加；2.51 当前有界最终快照使用前者。

该库另导出 `Fsys_Flush(handle)`，FAT 路径调用 `PrFILE_fsync` 和 `PrFILE_buffering(2)`。当前最终快照方案使用 write 后 close，没有另调用 `Fsys_Flush`。日志写入只能称为尽力导出，不能承诺介质断电持久性。包装函数短写只返回状态 1，不给出已写长度，因此不应盲目重试完整载荷。close 错误后的真实内部句柄状态也没有由接口模型验证。

可复核证据为 [ap-space-sd-abi.json](ap-space-sd-abi.json)。[独立复核脚本](verify_ap_space_sd_abi.py) 使用仓库的研究依赖，只接收本地普通文件，不读签名私钥、不操作设备或网络。所需历史 ELF 可来自已发布 2.50 验证附件；本仓库的 `../fixtures/legacy-250-worker.elf` 也保留相同代码与符号，仅去除调试节。

```sh
python research/sd-lut/2.51/validation/verify_ap_space_sd_abi.py \
  --ap /path/to/extracted-250/appFw.so \
  --worker-elf research/sd-lut/2.51/fixtures/legacy-250-worker.elf \
  --fsys-lib /path/to/extracted-250/libInfraFsys.so \
  --output /path/to/new-audit.json
```

脚本固定 AP、Fsys 库及历史 worker 的代码摘要。历史 ELF 的调试内容可能因归档而不同，但其 `.code` 必须与固定 AP 完全相同。输出中的 `ok` 仅表示上述离线检查成功。

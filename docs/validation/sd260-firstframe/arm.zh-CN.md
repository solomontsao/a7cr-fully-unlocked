# 在两种 ARM 指令集上复核 R2 队列和应用输出

**公开代码可在电脑上独立重做。** 本页仅编译项目自有的 C11 组件与公开测试程序。AP 角色使用 AArch64，CP 角色使用 Thumb。二者运行在不同桌面进程中，第三个接收者使用宿主 C 编译器。实验不读取相机程序或镜像，也没有真实平台服务。2.60 仍无获准安装的 DAT。

[两端记录](arm.json) · [三进程记录](chain-arm.json) · [标准库检查](../../../tests/test_sd260_firstframe_arm.py) · [应用与输出完整说明](chain.zh-CN.md)

## 先选所需验证深度

| 需要验证的内容 | 依赖 | 会实际运行的内容 |
|---|---|---|
| 只制作或核对 BIN | 解压后的[工具包](../../examples/sd260/A7CR-2.60-R2-firstframe.zip)与 Python 3.12 | 六槽制作、换槽、清零和文件复核，见[说明](prepare.zh-CN.md) |
| 核对双 ARM 归档 | 完整仓库与 Python 3.12 | 重新展开公开输入，检查关键文件、构建摘要、输出和指定拒绝位置 |
| 三进程桌面实跑 | 完整仓库与本机 C11 编译器 | 编译桌面版本，重跑 60 组，另核对 ARM 结果、故障与审计反例 |
| ARM 重新编译和回放 | 完整仓库、C11 编译器及下列三个包 | 交叉编译 C 源码，在独立 CPU 解释器中执行并比对归档 |

在仓库根目录运行。macOS 使用本机 C 编译器。Windows 需要在命令行可找到 Clang 和 Windows SDK。以下两条命令不导入模拟器，适合先做检查。Windows PowerShell 把 `python3.12` 改为 `py -3.12`。

```sh
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_arm
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_trio tests.test_sd260_firstframe_output tests.test_sd260_firstframe_chain
```

[双平台工作流](../../../.github/workflows/sd260-firstframe.yml)在 macOS 和 Windows 运行上述检查。它在两个系统上重新编译桌面组件，核对已归档的 ARM 结果。两种 ARM 构建的解释执行另行在本机完成。

## 重新生成处理器结果

以下为可选开发步骤。测试时使用了 macOS、Python 3.12、`ziglang==0.13.0`、`pyelftools==0.32` 和 `unicorn==2.1.4`。用一个新的虚拟环境。准备依赖时可从受信任的软件源安装，也可提前准备相同版本的本地包。运行两套测试本身不要求网络。不要以 `-O` 关闭断言。临时目录需有正常的本机编译和模拟权限。

macOS 终端

```sh
python3.12 -m venv ../r2-cpu-env
pybin=../r2-cpu-env/bin/python
"$pybin" -m pip install ziglang==0.13.0 pyelftools==0.32 unicorn==2.1.4
"$pybin" -B -X utf8 -m tests.sd260_firstframe_arm > ../r2-arm-local.json
"$pybin" -B -X utf8 -m tests.sd260_firstframe_chain_arm > ../r2-chain-local.json
```

Windows PowerShell 的等价调用如下。Windows 的 ARM 重建尚未作为本轮 CI 项目实跑。此处由 Python 写 UTF-8 文件，以免旧版 PowerShell 的重定向改变编码。

```powershell
py -3.12 -m venv ..\r2-cpu-env
$pybin = "..\r2-cpu-env\Scripts\python.exe"
& $pybin -m pip install ziglang==0.13.0 pyelftools==0.32 unicorn==2.1.4
& $pybin -B -X utf8 -c "from tests.sd260_firstframe_arm import run; import json,pathlib; pathlib.Path('../r2-arm-local.json').write_bytes((json.dumps(run(),indent=2,sort_keys=True)+chr(10)).encode())"
& $pybin -B -X utf8 -c "from tests.sd260_firstframe_chain_arm import measure; import json,pathlib; pathlib.Path('../r2-chain-local.json').write_bytes((json.dumps(measure(),indent=2,sort_keys=True)+chr(10)).encode())"
```

每条命令必须正常结束。输出放在仓库上一级，避免覆盖参考文件。两平台均可用下面的标准库命令按 JSON 内容核对，Windows 仍使用 `py -3.12`。预期输出 `matched`。编译器输出不同会导致比对失败，需核对工具版本、目标、选项与源文件。不要覆盖参考摘要以让测试通过。

```sh
python3.12 -B -S -X utf8 -c "from pathlib import Path; from tests.sd260_firstframe_arm_record import canonical,read,DOC; eq=lambda a,b:canonical(read(Path(a).read_bytes()))==canonical(read(Path(b).read_bytes())); assert eq('../r2-arm-local.json',DOC) and eq('../r2-chain-local.json',DOC.with_name('chain-arm.json')); print('matched')"
```

## 两种测试分别证明什么

[构建](../../../tests/sd260_firstframe_arm_build.py) · [双角色解释执行](../../../tests/sd260_firstframe_arm.py) · [独立记录校验](../../../tests/sd260_firstframe_arm_record.py) · [接收端参与的处理器回放](../../../tests/sd260_firstframe_chain_arm.py)

- **两端回放共 70 组**。普通和链接时优化两种构建，六槽自定义、六槽清零各做一遍，共 24 组正常。每组主、辅各读一次。自定义两份共 22,288 B，已含两份额外的 1,620 B CPU 色表。清零为 19,048 B。24 组读回共 496,032 B。不计重复的通道端点，每次 2,780 B 正文连同 4 个 16 B 帧头共 2,844 B。
- **其余 46 组在指定位置拒绝**。38 组为准确的 C 返回值 −1，8 组为 Python 在原包绑定或选色检查时拒绝。准备失败、已超时、缺少第二次读取均需拒绝生成最终软件消息。缺 Gamma 时不能发布，等待材料与内容不符走不同内部路径。换票号重放上次真实软件结果也会被拒绝。没有把错误长度、解释器异常和子进程非正常退出算入预期拒绝。
- **三进程另跑 120 组**。两种构建各重做桌面版的 60 组。输出控制器从两个读者都已归还的副本取表。每种构建含 24 组正常传输、6 组本地清零和 30 组按预期撤销。每条记录逐字段对照[独立桌面结果](chain.json)。这些数目包含重做的同一场景，不能相加推断独立样本数或机身成功率。
- **防止归档误判**。检查程序拒绝相同字段重复、布尔量混作数字、构建被缩为 1 字节或摘要全零、漏读和错误拒绝位置。两端档案绑定 24 个关键输入，其他传递依赖可由[仓库文件清单](manifest.json)核对。只检查记录不会重新运行 ARM。

## 代码与内存量

启用 `-Oz`，另做 `-flto` 对照。测试用字节复制、清零与比较单独编译，确保链接时优化也能使用它们。AArch64 使用 Cortex-A53 通用寄存器。Thumb 使用 Cortex-A9、软浮点且禁用浮点和 NEON。Zig 选项 `-mcpu=cortex_a9-neon` 中后缀表示减去该特性。地址只属于临时测试程序。下表为保留指定入口后各自独立链接的代码和只读常量，不含栈、链接段间隙及平台服务。

| 测量对象 | 普通 B | 链接时优化 B |
|---|---:|---:|
| AArch64 独立队列，保留 10 个接口 | 7,152 | 7,084 |
| Thumb 独立队列，保留 10 个接口 | 4,520 | 4,476 |
| Thumb 队列和输出控制器，保留 15 个接口 | 11,232 | 11,364 |
| Thumb 三进程实验的 CP 测试程序 | 17,896 | 17,408 |

独立队列与输出控制器的静态段为零，调用方需要单独提供实例。Thumb 的 `FfOutput` 占 5,744 B，队列占 10,416 B，两份读者缓冲共 19,048 B，合计 35,208 B。另需预期内容、栈和平台工作区。三进程测试程序实际静态段为 60,384 B，包含额外的测试对象。不能把两组数字相加当成常驻需求。

[旧 AP 组合](resources.zh-CN.md)在 32,768 B 预算下只剩 184 B 或 20 B。它与本页的 CP 程序是不同目标，不能互借容量。两端角色的测试程序均带有实验专用逻辑，不能用这些独立数字声称整机已可放置。仍需真实目标的联合链接、栈峰值、异步所有权和硬件服务证据。

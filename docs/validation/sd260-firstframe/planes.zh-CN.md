# v8 revision 2 六槽配方输入核对

这项电脑端检查用两种方式读取同一份 BIN 的同一槽位，逐字节核对 Gamma、矩阵、CC1 和残差 LUT 输入。

检查范围止于 BIN 里已经编写的数值。机内的动态矩阵行和、CC1 调整、Gamma 选库、视频消费和 ISP 完成回执均需另行验证。这里的 9,524 字节只用于逐字节比对，不能用作传输量或硬件完成的证据。

## 复核

在仓库根目录运行，使用 Python 3.12 标准库即可。测试读取仓库样例，在内存中制作变体，无需相机或 SD 卡。

macOS

```sh
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_planes
```

Windows PowerShell

```powershell
py -3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_planes
```

在 Python 中单独核对样例第 5 槽 NC。

```python
from hashlib import sha256
from pathlib import Path
from tools.native_recipe.firstframe_planes import project, independent

raw = Path("docs/examples/sd260/A7CR6.BIN").read_bytes()
result = project(raw, 5)
if result != independent(raw, 5):
    raise ValueError("两种读法不一致")
mode, data = result
print(mode, len(data), sha256(data).hexdigest())
```

样例应输出 `1 9524 c7e95ac929d50480c790dd0ba6d7a3ea25e8666452f4825c0140765b40b003b4`。修改配方或残差后摘要可以变化，两种读法仍须返回相同的完整结果。

## 如何解释结果

两个函数都要求不可变的 `bytes` 和槽号 1 至 6，只接受 v8 revision 2。读取单槽前会验证全包的结构、摘要、内嵌资源、六条原生记录和启用掩码。其他槽的记录损坏也会导致拒绝。

| 所选槽的原生记录 | 所选槽的残差 | 结果 |
| --- | --- | --- |
| 有完整配方 | 任意合法值，包括全零 | `(1, data)`，保留全部原生输入 |
| 全零 | 全零 | `(2, b"")`，表达恢复意图，实际恢复仍待验证 |
| 全零 | 至少一项非零 | 抛出包含 `residual-only` 的 `ValueError` |

最后一种输入可以是合法 R2 文件，但该槽只有残差，无法参加四段配方联测。这个限制只作用于本检查选中的槽，原 R2 制作、读取工具的兼容范围不变。

完整配方比较值按下表拼接。所有多字节整数均为小端，偏移从 0 起算。

| 开始偏移 | 字节数 | 内容 |
| ---: | ---: | --- |
| 0 | 56 | 14 个无符号 32 位 Gamma 模板号 |
| 56 | 7,224 | 14 条 Gamma 曲线，每条 129 个无符号 32 位纵坐标，包含末点 |
| 7,280 | 576 | 3 × 16 × 6 个有符号 16 位矩阵值 |
| 7,856 | 48 | 3 × 8 个有符号 16 位 CC1 值 |
| 7,904 | 1,620 | 405 个无符号 32 位残差字，使用 BIN 已保存的强度，不再次缩放 |

## 两条路线如何交叉核对

[`project`](../../../tools/native_recipe/firstframe_planes.py) 用 `NativeBIN.parse` 的解码结果重新打包原生数值，并用 `firstframe_colour.expand` 展开残差。同一文件中的 `independent` 独立检查固定包头与摘要，从六条原始记录重算掩码，直接取出模板号和系数。它按三个坐标的奇偶分组顺序遍历网格，将三平面各自低 7 位分别左移 22、12、2 位组合。两条路线共用 v7 资源和单条原生配方的合法性校验，不能视作两套完全独立的格式验证器。

[回归测试](../../../tests/test_sd260_firstframe_planes.py) 固定六槽样例的完整摘要，并核对 [六槽清零样例](../../examples/sd260/six-reset-r2.BIN)。为避免六槽共用相同原生数值掩盖串槽，测试另给每条曲线末点、矩阵和 CC1 首尾写入可区分的测试值，再将六槽连同残差换序。其余用例覆盖残差符号与奇偶分组边界、仅残差槽、非法槽号、旧格式、其他修订号，以及重算摘要后的掩码、填充和未选槽错误。

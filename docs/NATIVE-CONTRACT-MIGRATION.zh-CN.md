# v8 原生配方契约迁移

先前的 **v8 native revision 2**，让文件明确表达绝对参数消费者的生效条件。旧 v8 revision 1 保持原格式、原 ABI 和原数值语义；读取、校验、编辑和无损重编码都不会自动迁移。现有 v6/v7 BIN 继续走旧色表流程。

这份格式实现不代表完整原生运行链已验收。当前不会发行 CP 能力描述符、生成新可刷 DAT，或宣称相机效果已经验证。能力描述符只能由完成真实 worker、统一发布和失败恢复验收的固件安装流程写入。

## RC3 扩展与兼容范围

**revision 3** 使用独立的 `a7cr-native-recipe/3`、`A7NRCP03` 和运行时标识 `A7NRRUN3`。ABI SHA-256 为 `30079557e492d4b03f2b9798c79b21ba159edd3f3daf8831053c1e7745538bdb`。原整数、强度基准、残差和所有槽图保留。授权条件改变。文件仍为 191,452 字节，记录仍为每槽 9,216 字节。新增的项目封装为 `a7cr-bin-studio-project/4`，资产清单为 `a7cr-sd-lut-assets/4`，支持全部六槽复位时保留契约。

参数 0 继续作为创作基底。只有新契约可以在原算法选中参数 21 时，核对域 1、矩阵和 CC1 的第 1 组基底并应用绝对配方。任一条件不满足时按整套原生恢复处理。不同拍摄条件仍可能产生不同颜色。参数 21 没有与具体帧率建立一一对应关系。

强度为 0% 会复位整套参数。1% 起按文件内的创作基底插值。若机身选中参数 21、文件基底为参数 0，0% 与 1% 之间可能存在可见差异。保留任一基础配方时，包括强度已降至 0% 的槽位，不能用另一修订的配方覆盖。先显式迁移，或在新工程里导入。清空全部基础配方后，导入首份配方可以选定新修订，图形界面会清除原工程保存路径，请另存。

| 待处理文件 | revision 2 消费者 | revision 3 消费者 |
| --- | --- | --- |
| v6 / v7 | 使用旧路径 | 使用旧路径 |
| v8 revision 1 | 必须先显式迁移到 2 | 必须先显式迁移到 2 |
| v8 revision 2 | 保持仅参数 0 | 保持仅参数 0 |
| v8 revision 3 | 拒绝 | 允许额外核对参数 21 |

以上为离线组件契约。目前没有已发布的 v8 DAT。请按[双平台操作说明](BIN-STUDIO.zh-CN.md#显式启用颜色参数-21)使用副本完成 2→3 迁移。使用 `enable-profile21` 命令时，旧工程请先运行 `migrate-native`。原工程和原 BIN 都应保留，不能只改版本号。下文记录 revision 1 和 2 之间的差异。

## 为什么必须区分两种契约

旧 ABI 要求相机当前选中的 576 字节矩阵基底和 64 字节 CC1 基底与文件中的基底逐字节相等，才能启用整套原生配方和残差。检查之后再读取变化的全局 bank，仍存在检查与使用之间的竞态。

revision 2 的消费者从不可变配方记录重建作者指定的绝对参数，不再要求 live bank 等于作者基底。矩阵保留这一次原生调用产生的动态行和；CC1 使用这一次原生调用实际产生的用户调节，避免重复运行调节过程。原生 parameter、domain、selector、priority/override、原返回值和寄存器约定继续保留。历史基底仅作为作者数值来源、整数插值起点和存储编码的一部分，不能证明当前机身基底，也不保证所谓中性值在任意当前 bank 上视觉中性。

因此迁移虽然逐项保留 Gamma、矩阵、CC1 整数和残差，却会改变配方在哪些条件下生效。工具必须通过明确的迁移命令或界面操作完成这一步，不能只把旧 ABI 标签自动改成新标签。

## 精确身份与布局

| 项目 | revision 1，保留 | revision 2，绝对契约 |
| --- | --- | --- |
| JSON schema | `a7cr-native-recipe/1` | `a7cr-native-recipe/2` |
| 9216 字节配方 magic / version | `A7NRCP01` / 1 | `A7NRCP02` / 2 |
| v8 envelope 偏移 48 的 native contract | 1 | 2 |
| CP pack magic / version | `A7NRRUN1` / 1 | `A7NRRUN2` / 2 |
| CP 能力 magic / version | `A7NRAP01` / 1 | `A7NRAP02` / 2 |
| ABI SHA256 | `d38d78532b5eb5a0a27695422b3001a4e62791c3c801001140f40d18e4b030de` | `14a07bcd09b582859145db5219b701ee01c43c3dc83fae6224e1db9a87e65b44` |

两种 v8 的 outer version 都是 8，长度都是 191452 字节；native contract 字段受整包 SHA256 覆盖。旧解析器要求该字段为 1，会明确拒绝 revision 2。每个非零记录必须与包声明的 contract 一致，混合版本、只改 envelope、只改 magic、错误 ABI、未知 revision 均拒绝。全零六槽也保留 envelope 中的 contract，不从空记录猜测版本。

配方数值字段、域、模板和界限沿用 [revision-1 字段规范](../tools/native_recipe/FORMAT.md)。CP pack 仍为 70272 字节，每槽编译记录为 9728 字节。为复用已作原指令对照的绝对消费者，记录保留经过校验的 int16 delta 加不可变作者基底编码；这个编码能还原绝对目标，**不意味着运行时继续读取 live bank 系数**。现有 delta 可表示范围仍然有效，不因新 revision 放宽数值验证。

`None` 清除该槽的原生配方。若同槽残差非零，明确进入 residual-only 模式；配方为空且残差为零才是完整 reset。Studio 的强度 0% 同时清空有效配方与残差，100% 恢复导入的完整整数和残差。作者原配方仍保存在项目中，强度 0% 不能作为悄悄降级到 v6/v7 的理由。

## AP 与 CP 的兼容边界

| 输入 | 旧能力 1 | 新能力 2 | 无原生能力 |
| --- | --- | --- | --- |
| v6/v7 | 保持旧写入/恢复路径 | 原色表继续可用，同时清空整个 native pack | 仅在原 legacy CP 条件满足时继续 |
| v8 contract 1 | 仅按旧契约持久化 | 在目标写入前拒绝，状态 `-90` | 拒绝 |
| v8 contract 2 | 在目标写入前拒绝，状态 `-90` | 仅按新契约持久化 | 拒绝 |

这里的能力 1/2 是测试和后续安装协议的输入，不表示已有这两种可用原生固件。已发布 2.53 固件仍使用 v6/v7，不接受 v8。

能力描述符固定在 CP file `0x1B300`，长度 64 字节：`<8s6I32s>` 为 magic、version、snapshot offset `0x8000`、snapshot bytes `0x13280`、pack offset `0xA000`、pack bytes `0x11280`、完整消费者 flag `1`、精确 ABI 摘要。任一字段不匹配都拒绝。描述符不在 AP 快照内；格式代码只有解码器，没有生产描述符发行器。

AP 保存及恢复仍以整个 `0x8000..0x1B280` 窗口作一次事务，保留 journal v3。选择、读入和最终写入时必须保持能力契约一致。v6/v7 在新能力下将 `0xA000..0x1B280` 全清零，A7L6 保存其原有六张色表；静态 Gamma shadow table 和描述符在快照之外，不会被清除。缺失描述符且 pack 任意字节非零不能被当成 legacy 成功。

CP 的 `nr_validate_pack` 可严格校验两个历史版本；它不是激活授权。绝对运行链的 `nr_classify` 仅接纳 revision 2，revision 1 即使结构有效也返回 INVALID，不退回旧 A7L6 残差。历史 `nr_prepare` 仅接纳 revision 1，并保留其基底相等条件；不能用它替代新绝对运行链的完整代际事务。

## 工具中的显式迁移

BIN 迁移输出新文件，并在 stdout 返回源/目标 SHA256、源/目标 ABI 和语义变化报告：

```text
python scripts/inspect_sd_lut.py migrate-native old-A7CR6.BIN absolute-A7CR6.BIN
```

已有工程迁移保留作者原配方、有效配方、当前强度、残差和四种图标：

```text
python -m bin_studio migrate-native old.a7crproject --output absolute.a7crproject
```

命令行默认拒绝已有输出。图形界面请先用“文件 → 项目另存为…”复制工程并确认路径，再选择“文件 → 迁移旧 v8 原生配方契约…”。确认后会修改内存中的工程。普通“保存项目”会写回当前工程路径。打开旧文件和普通保存均不会自行触发契约迁移。请将新 BIN 也导出到新的文件名。

revision 2 工程使用 `a7cr-bin-studio-project/3`，asset manifest 使用 `a7cr-sd-lut-assets/3`，两者显式保存 `native_contract=2`，确保全复位状态也不丢版本。旧工程 schema 1/2、旧 asset manifest 1/2 和旧 v8 输出保持可读取。新版 Mac/Windows 使用相同实现；旧已发布桌面包会拒绝新契约，不会丢弃原生部分。

冻结应用验证同时检查旧 v8 输出和实际迁移后的 `absolute-A7CR6.BIN`、项目、迁移报告及 0%/100% 输出，独立重建并逐字节比对。它仍是桌面工具验收，不能替代完整固件或硬件验收。

## 实现所有者与验收条件

- `tools/native_recipe/schema.py`：三版严格解析、数值约束、显式配方迁移。
- `tools/sd_lut/native_bin.py`：包版本、混合契约拒绝、显式整包迁移。
- `tools/native_recipe/cp_pack.py`、`cp_runtime.c`、`cp_policy.c`：编译数据身份、严格校验、绝对运行链版本准入。
- `tools/native_recipe/capability.py`、`tools/sd_lut/runtime/sync_native*.c`、`sync_worker.c`：能力解码、C/Python 一致性和 AP 整体持久化/恢复。
- `bin_studio/project.py`、`cli.py`、`gui.py` 和 `tools/sd_lut/cli.py`：工程/manifest 保真、明确迁移、旧 BIN 兼容。

revision 2 要求 Gamma、矩阵、实际执行的 CC1 路径和残差绑定同一 owner/epoch、不可变配方和完整生成结果。任一组件失败，队列拒绝、缓存未生成、来源变化或恢复未完成时，都不得发布部分定制结果。只有真实 worker 生命周期、全部派生输出、共同发布/reader 排他与完整 native 恢复被证明后，才能发行新能力并装配可刷 DAT。格式测试、synthetic descriptor、构造的 RUNNING 状态或单组件成功均不能满足这个条件。

# BIN Studio 源码复现、原生构建与发布

本页介绍如何在本地复现已发布的 **A7CR BIN Studio 1.1.0-rc3**。工具独立于 Firmware Studio、updater 与 DAT 固件构建，不需要 Sony 驱动、官方 DAT、相机服务模式或 USB 访问。新版本遵循[本地构建、验收与人工发布流程（中英双语）](LOCAL-RELEASE.zh-CN.md)。

## 源码与依赖

复现已发布的工具时，请先保留本页和本地发布流程，在独立目录检出固定标签 `bin-studio-v1.1.0-rc3`。`git rev-parse HEAD` 应输出 `c5f7a6005c05de6b303a0288039f427de999debb`。源码 ZIP 内的旧构建说明保留了开发分支示例，克隆仓库时请使用下面的标签。

```sh
git clone --branch bin-studio-v1.1.0-rc3 --single-branch https://github.com/solomontsao/a7cr-fully-unlocked.git a7cr-bin-studio
cd a7cr-bin-studio
git rev-parse HEAD
```

发布页的 `*-source.zip` 包含 BIN Studio 对应源码、内置默认 BIN、转换模型、原生配方格式及基底资产、生成器、测试、示例、许可证和本文档，是本工具的源代码快照。旧固件的大型研究资源需另行准备。CP/AP 指令回放和固件构建需完整仓库、额外研究依赖与指定固件输入，不属于仅靠 App 源码 ZIP 就能复现的桌面软件测试。运行 GUI 可使用源码快照。正式构建要求完整 Git checkout，并把输出目录放在 checkout 之外。

运行依赖由 `requirements-bin-studio.txt` 固定，包括 PySide6-Essentials/shiboken6 6.12.1、NumPy 2.5.5、SciPy 1.18.1、Pillow 13.0.0。构建清单另外固定 PyInstaller 6.22.3、hooks 2026.11、pytest 9.2.0 与平台相关依赖。复现本版请在本机使用 CPython 3.12.10。构建脚本拒绝非 3.12 Python 或不匹配的依赖版本。

Mac Apple Silicon（macOS 14+）在独立虚拟环境运行：

```sh
python3.12 -m venv ../bin-studio-venv
../bin-studio-venv/bin/python -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
../bin-studio-venv/bin/python -m bin_studio
```

Windows x64 PowerShell：

```powershell
py -3.12 -m venv ..\bin-studio-venv
..\bin-studio-venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
..\bin-studio-venv\Scripts\python.exe -m bin_studio
```

直接使用虚拟环境的 Python 路径即可，不需要改变 PowerShell 执行策略。程序只导入 Qt Core/Gui/Widgets；PySide6-Essentials 足够，不安装额外的 Addons/WebEngine。

## 示例和自动检查

`bin_studio/examples` 内的样例由项目测试生成，是合成的 CUBE/DCP 输入，带来源说明，不含用户的商业滤镜或照片。把它们导入不同槽位，保存 `.a7crproject`，导出 BIN；它们用于复现输入和文件流程，不是经过机身验证的推荐调色。

macOS：

```sh
../bin-studio-venv/bin/python -m pytest -q tests/test_bin*.py
../bin-studio-venv/bin/python -m bin_studio --self-test --output ../bin-studio-gui-test
```

Windows PowerShell：

```powershell
..\bin-studio-venv\Scripts\python.exe -m pytest -q (Get-ChildItem tests/test_bin*.py).FullName
..\bin-studio-venv\Scripts\python.exe -m bin_studio --self-test --output ..\bin-studio-gui-test
```

也可直接运行下文构建脚本。GUI 自测的输出目录必须不存在；已有目录即使为空也会拒绝，不删除旧证据。输出含 `result.json`、`gui.png`、旧格式 `project.a7crproject`/`A7CR6.BIN`，以及 `native-project.a7crproject`/`native-A7CR6.BIN`。后两者保留 revision 1 的字节回读；新增 `absolute-project.a7crproject`、`absolute-A7CR6.BIN`、`native-migration.json`、`absolute-reset-A7CR6.BIN` 与 `absolute-full-A7CR6.BIN` 核对显式迁移、revision 2 项目和强度复位/恢复。全部输出用于独立核对 v8 字节、活动配方、项目重开及降级拒绝，不应作为已验收机身滤镜分发。原生软件自测必须运行真实 `cocoa` 或 `windows` Qt 平台；源单元测试可显式使用 `QT_QPA_PLATFORM=offscreen`。

## macOS 原生构建

在 Apple Silicon Mac 的干净 Git checkout 执行：

```sh
../bin-studio-venv/bin/python scripts/build_bin_studio.py --output ../bin-studio-macos-build
```

输出目录必须不存在。脚本先验证依赖与全部新工具测试，再用 PyInstaller 构建 App、ad-hoc 签名，检查所有 Mach-O 的 arm64 架构和库引用，运行冻结 App 的真实 GUI 自测；随后校验并只读挂载 DMG，逐文件比较其 App 与测试对象。此版本不含 Developer ID 签名与 Apple 公证。分发文件位于输出下 `distribution/`。

## Windows 原生构建与安装验收

在 Windows x64 干净 Git checkout 执行：

```powershell
..\bin-studio-venv\Scripts\python.exe scripts/fetch_bin_studio_inputs.py --output ..\bin-studio-nsis
..\bin-studio-venv\Scripts\python.exe scripts/build_bin_studio.py --output ..\bin-studio-windows-build --makensis ..\bin-studio-nsis\nsis-3.13\makensis.exe
```

下载器只取 NSIS 3.13 并核对固定的 SHA-256，不下载驱动或固件。建议在本机使用独立测试账户。如果该账户已安装同名 BIN Studio，或存在旧注册表项或快捷方式，先停止测试，保留用户安装。

脚本检查实际 EXE/DLL/PYD 为 AMD64，读取真实 EXE/Setup 版本资源和 Authenticode 状态，运行冻结程序，制作便携 ZIP，编译当前用户 NSIS 安装包，再执行真实安装、安装后 GUI 自测、重复安装拒绝和实际卸载。安装目录采用中文路径；卸载测试放入用户自建文件，要求该文件保留、程序文件/注册表/快捷方式移除。Setup 引导器可为 NSIS 原生 x86 stub，安装的 GUI 与 Python/Qt/科学计算库必须是 x64。程序没有自动提权逻辑。

## 本地交叉验收与人工发布

1. **核对源码与测试范围。** 在本地 Mac 和 Windows 上从同一干净提交构建。保留两平台各自的 `validation/` 和 `distribution/`。构建脚本会隔离外部 pytest 筛选、插件和 Python 优化配置，并在源码测试和打包验证后复查源码清单。核对 JUnit 覆盖全部必测模块，无失败、错误或跳过。记录各平台的实际计数。`source_dirty=true` 的开发包不得发布。
2. **独立复核成品。** 从实际 DMG、安装包和便携 ZIP 核对对应平台的源码提交、原始日志、安装结果和 GUI 证据。复现 rc3 时，核对冻结 GUI 的 25 项交互，包括导入原生配方、整套强度复位与恢复、项目重开、v8 字节回读和拒绝静默降级。另查原生 Qt 插件、旧 v7 回归、中文目录、空工作目录启动与隔离后的 Python/Qt 环境。
3. **明确验收范围。** 逐项记录文件名、字节数和 SHA-256，核对每个平台本地生成的 `SHA256SUMS.txt`。两平台同名文件应逐一核对，避免合并时覆盖。将最终文件清单、独立复核结果和未测项目用于约定的本地验收。桌面工具可按约定的软件功能单独验收，机身兼容性与固件验收另行记录。
4. **只发布验收通过的文件。** 按约定完成验收前，候选不上传远端仓库、Actions 或 Release 草稿。通过后按约定范围人工上传原件，再下载核对摘要。重新打包、签名或更换文件导致字节变化时，重新测试、复核和验收。保留历史标签和附件。

## rc3 历史记录

rc3 的 Windows 文件和安装器资源版本为 `1.1.0.3`，Mac marketing version 为 `1.1.0`，bundle build 为 `1.1.3`。应用和收据均显示 `1.1.0-rc3`。这些值只标识桌面版本。历史发布的三份独立审阅、`PUBLICATION.json`、`SHA256SUMS.txt` 和[原始附件清单](validation/bin-studio/1.1.0-rc3/published-assets.json)用于追溯当时的附件。本地复现应记录本次实际结果。

## 许可与重新链接

本次新增程序代码按 `bin_studio/LICENSE.txt`（MIT）中的范围授权；转换适配保留上游 MIT notice，既有默认 BIN 和历史固件研究材料不因本声明改变许可。Qt/PySide6 使用 LGPLv3/GPL 或商业双许可发行中的开放源许可；本包使用动态库，保留库及其依赖原始许可和来源。`licenses/bin-studio`、转换 NOTICE 和构建时生成的 `licenses/DEPENDENCIES.json` 包含对应信息。用户可获取修改的 Qt/PySide 源码或换用兼容动态库；替换后 macOS ad-hoc 签名会失效，可从提供的本工具源码重新构建。许可授予的修改、调试和重新链接权利不受应用限制。没有捆绑用户 DCP/CUBE 或商业照片。

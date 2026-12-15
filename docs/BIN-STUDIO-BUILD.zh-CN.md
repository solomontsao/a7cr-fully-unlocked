# BIN Studio 源码复现、原生构建与发布

本页针对 **A7CR BIN Studio 1.1.0-rc3**，目标发布 tag `bin-studio-v1.1.0-rc3`。独立于 Firmware Studio、updater 与 DAT 固件构建。本工具不需要 Sony 驱动、官方 DAT、相机服务模式或 USB 访问。

## 源码与依赖

若要复现已发布的工具，请检出固定标签 `bin-studio-v1.1.0-rc3`。`git rev-parse HEAD` 应输出 `c5f7a6005c05de6b303a0288039f427de999debb`。源码 ZIP 内的旧构建说明保留了开发分支示例，克隆仓库时请使用下面的标签。

```sh
git clone --branch bin-studio-v1.1.0-rc3 --single-branch https://github.com/solomontsao/a7cr-fully-unlocked.git a7cr-bin-studio
cd a7cr-bin-studio
git rev-parse HEAD
```

发布页的 `*-source.zip` 包含 BIN Studio 对应源码、内置默认 BIN、转换模型、原生配方格式及基底资产、生成器、测试、示例、许可证和本文档，是本工具的源代码快照；它不是旧固件所有大型研究资源的完整备份。CP/AP 指令回放和固件构建需完整仓库、额外研究依赖与指定固件输入，不属于仅靠 App 源码 ZIP 就能复现的桌面软件测试。运行 GUI 可使用源码快照；正式构建要求完整 Git checkout，并把输出目录放在 checkout 之外。

运行依赖由 `requirements-bin-studio.txt` 固定：PySide6-Essentials/shiboken6 6.12.1、NumPy 2.5.5、SciPy 1.18.1、Pillow 13.0.0。构建清单另外固定 PyInstaller 6.22.3、hooks 2026.11、pytest 9.2.0 与平台相关依赖。CI 使用 CPython 3.12.10；构建脚本拒绝非 3.12 Python 或不匹配的依赖版本。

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

下载器只取 NSIS 3.13 并校验固定 SHA256，不下载驱动或固件。安装测试要求当前账户尚未安装同名 BIN Studio；存在旧注册表或快捷方式时停止，保留用户安装。建议使用新的测试用户或 CI runner。

脚本检查实际 EXE/DLL/PYD 为 AMD64，读取真实 EXE/Setup 版本资源和 Authenticode 状态，运行冻结程序，制作便携 ZIP，编译当前用户 NSIS 安装包，再执行真实安装、安装后 GUI 自测、重复安装拒绝和实际卸载。安装目录采用中文路径；卸载测试放入用户自建文件，要求该文件保留、程序文件/注册表/快捷方式移除。Setup 引导器可为 NSIS 原生 x86 stub，安装的 GUI 与 Python/Qt/科学计算库必须是 x64。程序没有自动提权逻辑。

## 两阶段 CI 与发布门禁

1. `.github/workflows/bin-studio.yml` 由维护者在包含全部构建源的验证分支触发，job 名为 `macos` 与 `windows`，分别使用原生 macOS arm64 与 Windows x64。所有分发候选均绑定同一个完整 source commit；失败诊断单独保留，失败候选不发布。
2. 实际产物为 `bin-studio-macos-<40hex commit>` 和 `bin-studio-windows-<commit>`。验收检查冻结 GUI 的 25 项交互，包括原生配方导入、整套强度复位/恢复、原生项目和 v8 字节回读、禁止静默降级；还包括真实 native Qt 插件、旧 v7 回归、中文目录、清理 Python/Qt 环境与空 cwd 启动，以及上述 DMG/Installer 流程。`source_dirty=true` 的本地开发包不得发布。构建时移除外部 pytest 筛选、插件和 Python 优化配置，要求 JUnit 包含每个受测模块且零跳过；测试后和冻结包验收后再次核对完整 source manifest。
3. 至少三个独立审查记录完成后，在对应发布分支创建 `.github/bin-studio-publication.json`。发布工具重新获取同一次成功 native run 的实际 artifacts，核对 ID、名称、GitHub digest、下载 ZIP 摘要、内层文件清单、JUnit、source commit、GUI 和安装证据及源码 Git blob；不重新构建。
4. 发布工具只创建新 tag `bin-studio-v1.1.0-rc3` 与独立 prerelease，先建立 draft、对比 GitHub 服务端每个资产的 size/digest，再公开。旧 `firmware-v2.51`、`v1.1.0-rc4` 和 `bin-studio-v1.1.0-rc1` 的 tag、release ID 和全部资产身份前后比较，不覆盖旧内容。软件硬件验收字段保持 `pending`。该软件发布不等于兼容 v8 的新固件发布，也不开放未经验证的原生联合拟合。

发布请求基本结构如下，数值和摘要必须来自实际已审查运行：

```json
{
  "schema": "a7cr-bin-studio-publication-request-v1",
  "version": "1.1.0-rc3",
  "tag": "bin-studio-v1.1.0-rc3",
  "source_commit": "完整40位源码提交",
  "build_run_id": 123,
  "reviewers": ["conversion-review", "desktop-review", "release-review"],
  "review_records": {
    "conversion-review": {"path": "docs/validation/bin-studio/conversion-native-review.json", "sha256": "实际摘要"},
    "desktop-review": {"path": "docs/validation/bin-studio/desktop-native-review.json", "sha256": "实际摘要"},
    "release-review": {"path": "docs/validation/bin-studio/release-native-review.json", "sha256": "实际摘要"}
  },
  "artifacts": {
    "macos": {"id": 1, "name": "bin-studio-macos-完整提交", "digest": "sha256:实际摘要"},
    "windows": {"id": 2, "name": "bin-studio-windows-完整提交", "digest": "sha256:实际摘要"}
  }
}
```

每份 JSON 审查记录必须绑定相同 `reviewer`、`source_commit`、`build_run_id`、完整 `artifacts`，并记录 `ok: true`、`camera_io: false`、`hardware_acceptance: "pending"` 以及实际审查的证据和结论。发布脚本核对文件 SHA256，将完整记录附入 publication；三个名字本身不能替代验收。发布 helper 和全部既有源文件必须与被测试源码一致，审查记录可在后续发布请求提交中新增。

rc3 Windows 文件/安装器资源版本为 `1.1.0.3`，Mac marketing version 为 `1.1.0`、bundle build 为 `1.1.3`；应用和收据均显示 `1.1.0-rc3`。这些值只标识桌面候选，不是机身固件版本。旧 rc1 的 tag、附件和 `docs/validation/bin-studio/1.1.0-rc1/` 历史记录不改写。

发布脚本保存 `PUBLICATION.json`、全资产 `SHA256SUMS.txt` 和服务端 `published-assets.json`。测试数量来自各平台实际 JUnit；不能用手填的预期数字替代。GitHub [runner 架构表](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) 是平台选择依据，脚本仍在运行时强制校验架构。

## 许可与重新链接

本次新增程序代码按 `bin_studio/LICENSE.txt`（MIT）中的范围授权；转换适配保留上游 MIT notice，既有默认 BIN 和历史固件研究材料不因本声明改变许可。Qt/PySide6 使用 LGPLv3/GPL 或商业双许可发行中的开放源许可；本包使用动态库，保留库及其依赖原始许可和来源。`licenses/bin-studio`、转换 NOTICE 和构建时生成的 `licenses/DEPENDENCIES.json` 包含对应信息。用户可获取修改的 Qt/PySide 源码或换用兼容动态库；替换后 macOS ad-hoc 签名会失效，可从提供的本工具源码重新构建。许可授予的修改、调试和重新链接权利不受应用限制。没有捆绑用户 DCP/CUBE 或商业照片。

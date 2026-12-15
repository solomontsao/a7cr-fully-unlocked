# A7CR Display Studio 源码复现与双平台打包

产品版本为 `1.0.0-rc1`，应用名 `A7CR Display Studio`，macOS bundle ID 为 `local.a7cr.displaystudio`。它与 Firmware Studio、BIN Studio、Recipe Studio 分开安装，采用独立项目格式 `.a7crdisplay`。

## 运行源码

使用 Python 3.12，在仓库根目录创建独立环境。本工具使用独立锁定的 Qt/PySide6/shiboken6 6.10.2、NumPy、SciPy、Pillow 和 PyInstaller 版本，不要求安装相机驱动。不要混装其他 Studio 的 Qt 依赖。

macOS：

```sh
python3.12 -m venv .venv-display
.venv-display/bin/python -m pip install --only-binary=:all: -r requirements-display-studio-build.txt
.venv-display/bin/python -m display_studio
```

Windows PowerShell：

```powershell
py -3.12 -m venv .venv-display
.\.venv-display\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-display-studio-build.txt
.\.venv-display\Scripts\python.exe -m display_studio
```

CLI 用法以 `python -m display_studio --help` 为准。`--self-test --output 新目录` 打开真实 Qt 界面、操作控件、保存工程、生成色卡、导入合成测量并输出截图和 JSON 结果。输出目录必须不存在；复用已有目录会报错并保留原文件。源码自检不是冻结程序验收，也不是机身校准。

普通 GUI 自检不替代真正的候选生成验收。`--self-test-native --cp 原始CP --ap 原始AP --output 新目录` 通过真实 Qt 控件核验固定输入、导出候选、读取还原记录并恢复完整 CP，生成独立的 `result.native.json` 与截图。原始 CP/AP 保持原样；缺少精确输入时不能把模拟结果记作通过。

## 原生构建

从明确的干净 Git 提交构建。macOS 使用 Apple Silicon、macOS 15 或更新版本；Windows 使用原生 x64 Python。两个平台分别构建，不将交叉编译称为原生执行。

构建与发布验证还需要固定固件输入和研究依赖；它们不会要求最终用户安装 Python 或模拟器。先安装只读提取和原指令回放依赖，再从既有公开 2.70 DAT 准备输入：

```sh
python -m pip install --only-binary=:all: -r requirements-display-fixtures.txt
python -m pip install --only-binary=:all: -r requirements-display-research.txt
python scripts/fetch_display_studio_fixtures.py --output /absolute/new/display-inputs
python scripts/build_display_studio.py --output /absolute/new/display-build --firmware-fixtures /absolute/new/display-inputs
```

输入准备首次下载约 1.14 GB 的已发布 `BODYDATA.DAT`，校验完整 SHA、签名、容器和提取结果，临时空间需数 GB。已有该精确文件时可给提取命令加 `--dat /path/to/BODYDATA.DAT`。脚本只读提取 CP/AP，不签名、不重打 DAT、不操作相机；成功后保留两个输入文件和来源记录。不要把任意相似或同版本号文件替换进验收。

Windows 先用仓库现有的哈希固定 NSIS 下载器准备编译器，然后在上面的命令加 `--makensis`：

```powershell
python scripts/fetch_bin_studio_inputs.py --output C:\new-display-nsis
python -m pip install --only-binary=:all: -r requirements-display-fixtures.txt
python -m pip install --only-binary=:all: -r requirements-display-research.txt
python scripts/fetch_display_studio_fixtures.py --output C:\new-display-inputs
python scripts/build_display_studio.py --output C:\new-display-build --makensis C:\new-display-nsis\nsis-3.13\makensis.exe --firmware-fixtures C:\new-display-inputs
```

开发时可显式 `--allow-dirty`，此类证据不能用于发布。GitHub Actions 的 `.github/workflows/display-studio.yml` 对同一提交分别使用 `macos-15` arm64 与 `windows-2022` x64。源码测试、Python/依赖版本、文件 SHA、Git blob、冻结 GUI 结果及错误日志进入验证附件。

macOS 包验证包括实际冻结 App、原生 cocoa 插件、Mach-O 架构、动态库依赖、临时签名、DMG 校验和只读挂载后逐项对照。Windows 验证包括实际冻结 EXE、原生 windows 插件、PE 架构、版本资源、便携 ZIP、真实 NSIS 安装/卸载、非空目录保护和用户文件保留。应用与安装包不带商业签名；macOS 未做 Apple 公证。

macOS 最低版本为 15.0。验包逐个读取实际 Mach-O 的最低系统版本，要求所有库不高于 App 声明；不能只依据 wheel 文件名的系统标签。当前 Qt Python 绑定要求 15.0，Qt framework 的较低要求不能替代整个应用的要求。云端原生运行使用 macOS 15。

两平台均使用精确 2.70 输入运行独立消费者审计和打包后原生候选自检；Windows 安装后的 EXE 另跑一次候选导出与恢复。验证器在应用进程外重新构建候选、重读报告，并把还原结果与固定原始 CP 全文件比较。已有输出重复执行必须拒绝且字节不变。普通 GUI 检查、真实 CP 文件操作、原始指令回放与未完成的真机验收分开记载。

消费者 C/汇编的固定编译资源与源摘要随源码提供；最终用户导出候选不需要 Zig。资源重建方法与两版 2.53/2.70 的完整研究回放见[固件适配记录](DISPLAY-STUDIO-RUNTIME.zh-CN.md)。CI 固件侧验收限定 2.70，其他本地研究结果不能冒充两平台 CI 已执行。

开发者需要重新编译普通显示消费者时，使用已验证版本并写入新目录：

```sh
python -m pip install ziglang==0.13.0 pyelftools==0.32
python -m tools.display_calibration.build_consumer --output /absolute/new/display-consumer
```

重编译后应将二进制及 JSON 清单分别与 `tools/display_calibration/resources/consumer-thumb-v1.bin`、`consumer-thumb-v1.json` 完整比较。改过消费者时必须重新做源码绑定、原始调用链回放和两平台冻结验收；不能沿用旧资源摘要或旧报告。

## 发布约束

发布使用已交叉审查的原生构建附件，不重新生成应用二进制。请求固定源码提交、成功的构建运行、两个平台附件 ID/摘要以及三份审查记录。发布脚本重读项目、测量、色卡、输入 ZIP、候选与还原记录，独立重建/恢复并要求两平台候选字节一致，检查源码闭包与冻结程序身份，最后上传源码、DMG、安装 EXE、便携 ZIP、输入 ZIP、说明、验证记录与 SHA256 清单。

旧固件和旧应用的 tag、release 及附件保持原样。新桌面软件发布不自动意味着 A7CR 显示路由、相机刷写或实测色准通过；证据范围由 [研究说明](DISPLAY-STUDIO-RESEARCH.zh-CN.md) 与 [固件适配记录](DISPLAY-STUDIO-RUNTIME.zh-CN.md) 单独限定。

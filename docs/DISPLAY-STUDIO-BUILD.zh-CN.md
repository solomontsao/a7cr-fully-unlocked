# A7CR Display Studio 源码复现与双平台打包

产品版本为 `1.0.0-rc1`，应用名 `A7CR Display Studio`，macOS bundle ID 为 `local.a7cr.displaystudio`。它与 Firmware Studio、BIN Studio、Recipe Studio 分开安装，采用独立项目格式 `.a7crdisplay`。

## 运行源码

使用 Python 3.12，在仓库根目录创建独立环境。项目复用已锁定的 Qt、NumPy、SciPy、Pillow 和 PyInstaller 版本，不要求安装相机驱动。

macOS：

```sh
python3.12 -m venv .venv-display
.venv-display/bin/python -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
.venv-display/bin/python -m display_studio
```

Windows PowerShell：

```powershell
py -3.12 -m venv .venv-display
.\.venv-display\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
.\.venv-display\Scripts\python.exe -m display_studio
```

CLI 用法以 `python -m display_studio --help` 为准。`--self-test --output 新目录` 打开真实 Qt 界面、操作控件、保存工程、生成色卡、导入合成测量并输出截图和 JSON 结果。输出目录必须不存在；复用已有目录会报错并保留原文件。源码自检不是冻结程序验收，也不是机身校准。

## 原生构建

从明确的干净 Git 提交构建。macOS 使用 Apple Silicon、macOS 14 或更新版本；Windows 使用原生 x64 Python。两个平台分别构建，不将交叉编译称为原生执行。

```sh
python scripts/build_display_studio.py --output /absolute/new/display-build
```

Windows 先用仓库现有的哈希固定 NSIS 下载器准备编译器，然后在上面的命令加 `--makensis`：

```powershell
python scripts/fetch_bin_studio_inputs.py --output C:\new-display-nsis
python scripts/build_display_studio.py --output C:\new-display-build --makensis C:\new-display-nsis\nsis-3.13\makensis.exe
```

开发时可显式 `--allow-dirty`，此类证据不能用于发布。GitHub Actions 的 `.github/workflows/display-studio.yml` 对同一提交分别使用 `macos-15` arm64 与 `windows-2022` x64。源码测试、Python/依赖版本、文件 SHA、Git blob、冻结 GUI 结果及错误日志进入验证附件。

macOS 包验证包括实际冻结 App、原生 cocoa 插件、Mach-O 架构、动态库依赖、临时签名、DMG 校验和只读挂载后逐项对照。Windows 验证包括实际冻结 EXE、原生 windows 插件、PE 架构、版本资源、便携 ZIP、真实 NSIS 安装/卸载、非空目录保护和用户文件保留。应用与安装包不带商业签名；macOS 未做 Apple 公证。

## 发布约束

发布使用已交叉审查的原生构建附件，不重新生成二进制。请求固定源码提交、成功的构建运行、两个平台附件 ID/摘要以及三份审查记录。发布脚本重读项目、测量和色卡，检查源码闭包与冻结程序身份，最后上传源码、DMG、安装 EXE、便携 ZIP、说明、验证记录与 SHA256 清单。

旧固件和旧应用的 tag、release 及附件保持原样。新桌面软件发布不自动意味着 A7CR 显示路由、相机刷写或实测色准通过；证据范围由 [研究说明](DISPLAY-STUDIO-RESEARCH.zh-CN.md) 与 [固件适配记录](DISPLAY-STUDIO-RUNTIME.zh-CN.md) 单独限定。

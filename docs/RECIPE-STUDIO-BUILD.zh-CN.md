# Recipe Studio 2.0 源码运行与双平台构建

应用入口为 `recipe_studio`，目标固件固定 2.70，导出格式固定 v9 / native contract 4。历史 `bin_studio` 包继续保留原发布身份；新应用复用其中受审查的数值、图标和文件读取基础，不提供旧 BIN 操作入口。

需要完整 Git checkout、Python 3.12 和网络。桌面依赖固定在 `requirements-bin-studio-build.txt`。固件模拟环境使用另一份 `requirements-sd-lut.txt`，两者的 Pillow 锁定版本不同，应各自建立虚拟环境。

## 本机运行

macOS Apple Silicon：

```sh
python3.12 -m venv .venv-recipe
.venv-recipe/bin/python -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
.venv-recipe/bin/python -m recipe_studio
```

Windows x64 PowerShell：

```powershell
py -3.12 -m venv .venv-recipe
.\.venv-recipe\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-bin-studio-build.txt
.\.venv-recipe\Scripts\python.exe -m recipe_studio
```

命令行工具使用 `--cli`；运行 `python -m recipe_studio --cli --help` 查看同版支持的子命令。这里及以下的 `python` 都应替换为上述虚拟环境的明确解释器路径。

## 构建应用

从干净、已提交的源码构建，输出目录必须不存在。macOS 构建只允许原生 arm64；Windows 构建只允许原生 x64。

```sh
python scripts/build_recipe_studio.py --output build/recipe-macos
```

Windows 先获取摘要固定的 NSIS，再构建：

```powershell
python scripts/fetch_bin_studio_inputs.py --output build/recipe-nsis
python scripts/build_recipe_studio.py --output build/recipe-windows --makensis build/recipe-nsis/nsis-3.13/makensis.exe
```

构建会运行新编辑器测试，冻结程序，然后在实际本机窗口系统中执行六槽工作流；独立回读项目、v9 BIN、整套复位及恢复结果，并编译新契约 CP 数据包作跨平台对照。Mac 检查 DMG 内应用与原应用一致；Windows 检查便携文件、安装、安装后实际执行及卸载。安装验收要求独立的测试账号，已有新应用安装记录时停止，不能删除用户现有数据以通过测试。

`--allow-dirty` 仅供本地开发诊断，此类报告不能作为发布来源。Windows ARM64 的 x64 模拟、Intel Mac 和 Linux 不得冒称本次原生构建。

产物中的源码标识、清单、真实执行日志、测试 XML、界面截图与验证结果必须与实际构建对应。将其与 `SHA256SUMS.txt` 一起保存。没有 Developer ID、公证或 Windows 签名的包必须保持明确的签名状态，不能省略验证后宣称已签名。

# A7CR 2.53 视频 LUT 运行时修复工具

这里处理从 2.52 精确 CP 基底到 2.53 的离线代码转换。它不会连接相机、写入实体 SD 卡或替代固件安装工具。2.52 的 SD 事务、空间预算、恢复逻辑和六槽色表均不在补丁范围内。

运行时改动包含原生 LUT 重复上传条件、按四个原生硬件目标确认完成的 pending 状态，以及自定义槽成功接管时结束原生更新状态。确认只发生在原生上传函数的八次同步复制完成后；主机缓冲区复制不算硬件确认。确认状态与当前发布的原生参数帧和 LUT 指针匹配，并同时检查两份原生帧。

相比参考 A7C2 实现，本工具使用 A7CR 实际地址；保留 A7CR producer 的 `LSLS r1,#6`；在清更新状态前额外要求 FNV 校验成功的 `0x0201` 描述符；非法 owner 值回退到原生上传路径，不写入自定义确认状态。全部改动限制在 12 个现有代码窗口内，窗口合计 440 字节，实际 394 字节变化，无新增 RAM 或加载区。

`a7cr_253.json` 保存精确的源/目标 SHA-256、窗口 before/after 字节及原生上下文检查。输入必须是随 2.52 默认 BIN 对应的精确 CP，SHA-256 为 `09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0`，长度 18,085,024 字节。其他输入、部分补丁、额外改动均拒绝。运行时经 SD 更换合法 BIN 后，CP 表数据可能不同；这不是允许离线 patcher 放宽基底验证的理由。

在仓库根目录运行字节补丁，仅需 Python 标准库：

```bash
python -m tools.video_lut.patch_cp source-2.52/cpapp-b.bin \
  --output candidate-2.53/cpapp-b.bin --report candidate-2.53/cp-patch-report.json
```

先创建输出目录，输出文件必须尚不存在。完整固件应使用仓库 2.53 的构建/发布流程封装；不要把 CP 单文件当作可直接刷入相机的 DAT。

验证实际固件指令，需要 `requirements-sd-lut.txt` 中的开发依赖。macOS 可使用系统 Clang；跨平台复现及 CI 设置 `A7CR_THUMB_ASSEMBLER=zig`，使用已固定版本的 Zig 0.13.0 内置 Clang。也可通过 `A7CR_THUMB_CLANG` 指定外部 Clang 可执行文件。固定补丁字节的应用不需要 Clang 或 Keystone。

```bash
python -m pip install -r requirements-sd-lut.txt
python scripts/verify_video_lut_253.py \
  --source source-2.52/cpapp-b.bin \
  --candidate candidate-2.53/cpapp-b.bin \
  --output validation-video
```

验证器输出 `cp-video-validation.json`：完整 controller、FNV checker、原生 1215→1620 字节表构造、consumer、uploader、owner getter 和原生帧复制均执行固件中的实际 Thumb 指令。另有独立打包模型逐槽检查模拟 MMIO 得到的全部 1620 字节。Clang 重汇编必须逐窗口匹配已审查 opcode，未解决的对象文件重定位会拒绝，不允许把未链接的 BLX 当成正确指令。

运行 pytest 时设置实际文件位置：

```bash
A7CR_VIDEO_CP_SOURCE=source-2.52/cpapp-b.bin \
A7CR_VIDEO_CP_TARGET=candidate-2.53/cpapp-b.bin \
python -m pytest -q tests/test_video_lut_runtime.py
```

PowerShell 使用 `$env:A7CR_VIDEO_CP_SOURCE="..."` 和 `$env:A7CR_VIDEO_CP_TARGET="..."` 设置同名变量。未提供实际 CP 时，pytest 会明确跳过依赖实际固件的测试；不能把这种运行当作完整发布验收。发布前的 `verify_video_lut_253.py` 必须使用从实际 2.52/2.53 固件提取的 CP，且全部用例通过。

这些测试使用合成 RAM/MMIO，memcpy、锁/解锁、日志调用以及指定发布边界被明确建模。它们证明代码路径、数据、确认时机与回退行为，不能证明物理 DMA 时序、缓存一致性、显示帧完成或视频横线已经消失。最终需对相机屏幕与相机录制的原始视频单独验收，优先复测用户报告的 4K/60p、未开启 S35、NC 槽。

# 1.1.0-rc1 实际 Mac 工件独立验收

验收通过，范围是离线 BIN Studio 桌面工具。[正式审阅 JSON](native-macos-review.json)
以 `native-macos-review` 身份绑定完整 Mac/Windows 工件集合；该审阅没有发布、
相机或物理 SD 操作，不接受 v8 固件、CP producer、原生像素模型或真机画面效果。

| 来源 | 固定身份 |
| --- | --- |
| GitHub 提交 | `c9b0e8baebdc907a60d23b97a59d4b7501f0ce97` |
| Git tree | `79b5665b82d609b7c2fb8c02ee85c405c144eb34` |
| 原生构建 | [run 48932767329](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48932767329)，Mac job `150498814257` |
| Mac artifact | `16599500096`，SHA256 `b00a1521e0b3138654cdcee5a99c9d8b651805324ad1873b50290b65693e056b` |
| Mac diagnostics artifact | `16598139967`，SHA256 `5d1cb028a42464bbabc47d3e21dd56722b407ef123811c076e68a80c05806e0c` |
| DMG | SHA256 `19e2f93400a048f60971d563644041ad823cec03d21a7f998e339ae5809f7000` |
| source.zip | SHA256 `a81de4d750fad868969a2cafab11d08a98829b4fb5a580dca27e1182757b1a6f` |

两个 Mac artifact 经 GitHub connector 取得、使用正常 TLS 下载后，实际大小与
摘要均匹配 API。单独的 diagnostics ZIP 与发行包内 validation ZIP 逐成员内容
相等。这里执行的是实际 GitHub CI DMG 中的 App；本地同树提交 `f233056` 只用于
查询固定 Git blob，没有作为构建来源或替代 CI 二进制。

已执行的核对：

- `source.zip` 的全部 **99 个文件**、大小、SHA256 和 Git blob 均匹配固定树。
  从 ZIP 独立解出源码运行 **273 项测试，零失败、错误或跳过**；CI 自身也记录
  273 项通过。本机源码测试使用 offscreen Qt，冻结 App 使用真实 cocoa。
- 重新 `hdiutil verify`，只读挂载 DMG，比对 App 的 **530 个 manifest 条目**，
  文件、权限及符号链接全部一致；`Applications` 链接准确。检查结束后已卸载。
- 重新检查 **213 个 arm64 Mach-O**、动态库路径及 `codesign --deep --strict`。
  签名为 ad-hoc，没有 Developer ID 或 Apple notarization。
- 直接执行挂载 App，**16 项 cocoa GUI 检查全部通过**。已有 self-test 输出目录
  仍被拒绝且内容不变；默认 BIN、原生 parameter0 JSON 与 residual 模型等资产
  均与源码 ZIP 字节相同。
- 严格重新解析真实 v8 文件：**191452 B，mask 1**。原生项目重新导出逐字节相等，
  v7 降级拒绝；BIN SHA256 为
  `1bbc578bf9a423b9f243cd8c00556495f196dd06c0426b1e8b40989a13fbd7b0`。
  发布 helper 的新解析也在 `python3 -S`、不加载第三方包的环境中通过。
- 冻结 CLI 在故意无效 Qt platform 环境中仍能执行模型检查。原生转换请求
  返回 `A7CR_NATIVE_RENDERER_NOT_VALIDATED`，不改原项目、不创建输出。

实际 CI 截图和本地执行同一 CI App 的截图都已目视核对。v8 格式选项带“离线”，
清除按钮写“清除原生配方”，导出成功条明确写明“v8 当前仅用于离线编辑与校验；
现有 2.53 固件请使用 v6/v7”，不再建议将 v8 复制到卡。

![实际 GitHub CI 的原生 Mac 界面](native-macos-ci-gui.png)

详细记录见 [工件复验](native-macos-evidence.json)、[标准库重解析](native-macos-stdlib-reparse.json)、
[源码测试 JUnit](native-macos-source-tests.xml) 和 [GitHub 工件状态](native-macos-github-status.json)。
Windows 工件身份与成功 job 在正式记录中绑定；此 Mac 审阅者没有执行 Windows
二进制，其安装与卸载由另一个平台审阅处理。

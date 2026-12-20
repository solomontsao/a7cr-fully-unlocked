# A7CR 后屏校色机身写入：官方公开接口核查

核查日期：2026-12-16。核查人：runtime_270_audit。范围仅限 Sony 官方公开文档；未执行 SDK 或维修程序，未连接相机、写入设备或修改当前仓库。

**结论：ILCE-7CR 在 Sony Camera Remote SDK 和 Camera Remote Command 的支持名单中，但目前未找到可公开核验的、允许向其全局后屏写入任意 RGB 增益、色彩矩阵及 Gamma 曲线的受支持接口契约。** 因此，现有证据不足以把这项功能接入 App 并承诺“适用于 2.01 及以上所有固件”。这不是在断言 Sony 内部维修接口不存在，也不是否定维护人员可能持有的合法内部工具。

| 官方证据 | 可确认的范围 | 对本需求的限制 |
| --- | --- | --- |
| [Camera Remote SDK 官方说明](https://support.d-imaging.sony.co.jp/app/sdk/en/index.html)列出 ILCE-7CR，介绍相机设置、快门、实时取景和图像获取 | A7CR 可以参与受支持的遥控工作流；具体功能仍须查型号对应的 API 支持表 | 官方要求使用机身最新系统软件。列入支持名单不等于提供任意后屏校准表写入 |
| [Camera Remote Command 官方说明](https://support.d-imaging.sony.co.jp/app/cameraremotecommand/en/index.html)同样列出 ILCE-7CR，并明确仅支持最新固件 | 官方扩展 PTP 命令可以作为正常遥控接口的依据 | 无法据此承诺历史、未来或研究固件全部兼容；也没有公开确认所需校色写入契约 |
| [A7CR 完整菜单目录](https://helpguide.sony.net/ilc/2370/v1/en/contents/231h_list_of_menu_items_ilc2370.html)区分监视器亮度、取景器色温、Gamma 显示辅助和 Display LUT | 可确认这些普通显示功能的官方名称和范围 | 菜单目录未列任意后屏 RGB／矩阵／Gamma 校准表编辑；菜单中没有该项不能单独证明内部维修 API 不存在 |
| [A7CR 官方下载页](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7cr/downloads)及[2.01 更新说明](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7cr/software/00301101) | 本次核查时，官方机身固件列为 2.01，发布日期为 2025-11-11 | 仓库研究固件 2.53／2.70 的数字更大，不能继承官方版本兼容保证 |

## 普通显示功能不能替代全局后屏校色

- [Monitor Brightness](https://helpguide.sony.net/ilc/2370/v1/en/contents/0601B_monitor_brightness.html)调整监视器亮度，提供手动 −2 至 +2 及阳光模式；不是三通道校色或任意曲线写入。
- [Finder Color Temp.](https://helpguide.sony.net/ilc/2370/v1/en/contents/0601_finder_color_temp.html)调整**电子取景器**的色温，范围 −2 至 +2；不能当作后屏独立校色接口。
- [Gamma Display Assist](https://helpguide.sony.net/ilc/2370/v1/en/contents/0601I_gamma_disp_assist.html)服务于 S-Log3／HLG 等画面的监看转换，不是公开的面板响应校准表接口。
- [Display LUT](https://helpguide.sony.net/ilc/2370/v1/en/contents/211h_display_lut.html)明确用于视频拍摄和播放时预览调色效果。它不能替代覆盖照片、菜单等场景的全局后屏补偿，也不能据此保证只影响后屏而不影响其他输出。

## 为什么不能承诺所有版本 ≥ 2.01

“SDK 版本”“官方机身固件版本”和“研究固件显示版本”是不同的版本空间。官方 SDK 当前页面列出的 2.02.00 是主机 SDK 版本，不是 A7CR 机身固件版本；A7CR 从 SDK 1.10.00 开始进入支持名单，也不能据此推导机身版本下限。

Sony 的 [SDK 已知问题与版本记录](https://support.d-imaging.sony.co.jp/app/sdk/en/index.html)明确记录：A7CR 升级至机身 2.00 或以后版本后，FocusPositionSetting 数值出现不兼容变化；SDK 1.10 还可能在机身升级后停止正常工作。这提供了实际反例：固件版本数字增长不保证接口语义不变。

因此，即使后续取得受支持校色 API，也应按已验证的“型号、准确机身版本／映像身份、SDK 版本、能力响应”建立兼容表。未知或未来版本应先只读识别，不能仅凭 `version >= 2.01` 开放校色写入。

## 当前可以推进与仍缺少的契约

可以继续做桌面测量、参数项目、预览和校准报告；可以依据实际 API 参考和型号支持表集成官方遥控及只读能力识别。现有离线 CP 研究候选的生成与精确还原也仍是独立的软件研究成果，但并不自动提供官方 SDK 机身安装通路。

要完成本次全局后屏写入，至少需要 Sony 提供或维护人员合法持有的接口资料，明确：

1. ILCE-7CR 后屏的目标标识，以及与 EVF、录制图像、HDMI 等输出的隔离范围。
2. RGB、矩阵及 Gamma 参数的格式、范围、量化方式、当前基线读取方法。
3. 写入、提交、生效、读回及整套恢复行为，包括持久化与失败处理。
4. 可支持的机身／SDK 版本组合，以及调用权限和正常接入方式。

通用遥控页面提到菜单操作、设置传输或固件更新，不足以证明存在上述能力；不能将它们解释为允许写任意内存、替换 CP 文件或安装任意研究映像。

## 公开文档局限

本轮未取得完整 SDK 包内 API Reference，也没有内部维修接口文档。官方 [SDK 下载许可页](https://support.d-imaging.sony.co.jp/app/sdk/licenseagreement_d/en.html)将文档包含在 SDK 软件包中；本轮只阅读公开网页，未下载或接受条款。官方 [A7CR 手册页](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7cr/manuals)公开的是用户手册等资料，不能替代维修 API 参考。

所以，本报告确认的是**公开可核验的接口证据仍然不足**，不声称已穷尽 Sony 内部接口。若取得官方内部 SDK 的准确名称、版本及可共享 API 文档，应先核对其正常校色读写能力，再决定 App 的实际写入适配与支持版本。当前没有据此批准机身写入或任何绕过实现。

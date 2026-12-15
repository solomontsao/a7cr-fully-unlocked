# A7CR Display Studio 1.0.0-rc1 — 后屏调色研究

独立的 macOS 15+ Apple Silicon / Windows x64 研究应用，提供相对显示参数预览、可重开的工程、标准 sRGB 色卡、仪器/合成测量导入、色差评估，以及 A7CR 普通后屏显示消费者的 CP 候选生成和完整文件恢复。

参考源为用户提供的 Android 项目和其引用的 a7c2-tools 后屏校色 PR。本应用独立实现色彩数学和界面；A7CR 原生显示消费者单独核对，不沿用 A7C II 地址与机身结论。

**本版为研究预发布，真机验收待完成。** 已核对 A7CR 自身的逻辑后屏路径，候选保留原生动态通道映射和基线恢复；物理后屏/EVF 隔离、全模式显示与测色仍须真机验证。App 导出的是普通显示 CP 研究文件，不是可直接升级的 DAT；没有相机刷写、签名或更新器修改功能。sRGB 预览不是 A7CR 面板模型。

附件包含 Mac DMG、Windows 安装 EXE、便携 ZIP、源码、从既有 2.70 只读提取的固定输入 ZIP、两平台验证证据、使用说明和摘要。Mac 为临时签名、未做 Apple 公证；Windows 未签名。实际应用与安装器在对应原生系统执行，使用固定 2.70 输入验证候选导出及精确还原。发布检查独立重建和还原附件中的候选，核对两平台一致性后发布已审查包，不重新构建应用。

[完整使用说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/DISPLAY-STUDIO.zh-CN.md) · [技术研究](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/DISPLAY-STUDIO-RESEARCH.zh-CN.md) · [固件适配证据](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/DISPLAY-STUDIO-RUNTIME.zh-CN.md)

# A7CR 显示研究原始证据

`native-replay.json` 记录固定 A7CR 2.53/2.70 CP/AP 与真实原指令回放。报告绑定执行源码 SHA-256、解释器和模拟器版本，并保存非对称合成输入、实际模拟寄存器读回以及整套恢复摘要。

基线参数是合成验收向量，不是原厂校准读回；执行的上传函数来自固定原始 CP 文件。该报告不包含固件二进制、设备序列号或本机文件路径，没有修改相机或更新器。

这份证据证明上传格式与模拟寄存器恢复；它明确保留 `firmware_adapter_installed:false` 和 `lcd_identity_established:false`。当前不是已安装的全局后屏校色固件。复现命令和未完成范围见[固件适配记录](../../docs/DISPLAY-STUDIO-RUNTIME.zh-CN.md)。

# 电脑工具与证据检查器独立复核

审阅范围为 `check_platform.py`、`scripts/package_sd_260_platform.py` 和
`scripts/verify_sd_260_platform_tools.py`。本复核不修改这些文件。先完成工具
与静态审阅，184 项报告汇总后再独立完成下述最终归档验收。

## 已独立核对

- 本轮计数为 184：transport 58、guard 45、consumers 4、provider 34、
  provider_post 5、receiver_budget 13、shared_busy 2、compact 23。
  历史 565 项单列且声明未重跑，没有合计为本轮通过项。
- 恢复允许变化的 landing-page 绑定后，handoff 和 stream 历史 manifest
  的摘要分别匹配 `9256f69ec1ea0e571a58f6ef3a1c146b457178499cbdb3bc5f57801d7fd48cdd`
  和 `397481cd74a6e311234f660bdc5dfbb23c213b1dc4e5bfd18215461b8aec5bb6`。
- 字节预算独立按“全传次数 × 1,620 ＋完整回读次数 × 1,620
  ＋查询次数 × 60 ＋完成记录数 × 32”核算。六会话稳定示例中，
  off 为 165,240、observe 为 339,864、reserve 为 84,648、adaptive
  为 63,192 字节；adaptive 持续失效为 185,784 字节。均与工具一致。
- 在 macOS arm64、Python 3.12.15 上独立运行电脑工具检查：28 项命令
  检查通过，覆盖隔离运行、中文与空格目录、CRLF 输入、无效参数及旧工具。
  这不是 Windows 运行结果，也不是机身验收。
- 准备包有 10 个成员，校验清单包含另 9 个成员。7 个沿用文件来自摘要固定
  的历史准备包。独立重建两次字节相同，且与当前 ZIP 完全一致，大小
  127,201 字节，SHA-256 为
  `a363fe12f45f03988094154c099de5e70a815dc82e0690865c765c8ee91ecd0c`。

## 审阅反馈已修复并复核

1. `check_platform.summarize()` 已按策略分别检查送达与有效确认，
   修复此前对三个完整传输案例统一要求 `receipt_bytes == 384` 的问题。
   normal 为生成／送达／确认 12／12／12、384 字节；lost 为
   12／11／11、352 字节；late 为 12／12／11、384 字节。修正后与本轮
   实测报告一致；汇总字段明确命名为 `normal_host_protocol_bytes`。
2. 两个检查器已改为精确有序成员列表，避免 `set` 折叠重复成员。
   独立在临时 ZIP 中加入重复 README 后，电脑工具检查器按预期拒绝。
3. 电脑工具检查器已在入口拒绝 Python `-O`。独立以 `-O` 启动，
   非零退出且未输出成功结果，错误明确指出必须启用断言。

最终源码的 28 项电脑工具检查已独立重跑通过，包摘要与上述重建结果一致。
本审阅范围内没有遗留阻断。

## 最终归档已独立验收

- 完整 `check_platform.py` 和
  `check_platform.py --junit docs/validation/sd260-platform/tests.xml`
  均独立通过，确认为本轮 184 项、历史冻结 565 项未重跑。此步骤重读并
  校验归档，不另计一次 184 项测试执行。
- 新解析器校验三项共享输入与两项历史 handoff 组件，共五项 suite 元数据；
  不再要求新 worker 等于历史 worker。新组件身份继续由逐用例记录、
  源码和证据文件的 manifest 绑定。已确认 compact、guard、transport
  关键源码及本轮 XML、summary 均包含在该绑定中。
- 使用 11 份临时 XML 做负向控制：重复用例、缺失用例、failure、error、
  skipped、未知模块、未知用例名、重复用例属性、缺失共享元数据、修改
  共享元数据、额外未知元数据，均被完整检查拒绝。
- 校验职责分层保持明确：`results()` 根据模块计数及结构检查报告；
  在已知模块内仅改用例名时，它可以解析该行，但 `--junit` 随后的精确
  `(classname, name)` 与证据对照拒绝该变更。其余上述十种控制直接被
  解析器拒绝。

审阅记录完成后需要重新计算 manifest 中本文件的摘要，再运行最终封版检查。

上述预算与回执均为软件模型或宿主传输结果；不能解释为平台 IPC、独立
ISP 硬件完成证明、真实流量测量或新 DAT 发布许可。

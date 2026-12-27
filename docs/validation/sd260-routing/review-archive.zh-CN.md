# 使用公开归档复核 47 项负控

在完整仓库根目录使用 Python 3.12。只需公开的两份压缩 JUnit 和仓库文件。脚本使用临时副本测试拒绝行为，输出另存到本机。可先阅读[版本、下载与环境说明](../../SD260-ROUTE1-STATUS.zh-CN.md)。

**macOS 终端**

```sh
python3.12 -I -B -S docs/validation/sd260-routing/review_route1_archive_controls.py --snapshot . --main-junit docs/validation/sd260-routing/tests-route1.xml.gz --link-junit docs/validation/sd260-routing/tests-route1-link.xml.gz --output local-route1-controls.json
```

**Windows PowerShell**

```powershell
py -3.12 -I -B -S docs/validation/sd260-routing/review_route1_archive_controls.py --snapshot . --main-junit docs/validation/sd260-routing/tests-route1.xml.gz --link-junit docs/validation/sd260-routing/tests-route1-link.xml.gz --output local-route1-controls.json
```

预期末行 `passed=true`，计数 `xml_negative_controls=15`、`semantic_negative_controls=12`、`independent_binding_controls=20`。检查器的 `fresh_junit` 字段只表示传入了待比较的 JUnit。这些命令复核现有归档，不重新执行目标 CPU。重新生成 JUnit 请用[本地回放说明](RUN-ROUTE1.zh-CN.md)。

[脚本](review_route1_archive_controls.py)会在本地结果中写入实际电脑路径，分享前请检查路径。[公开记录](review-archive.json)将原始报告中的仓库路径改为 `.`，两份原始 JUnit 的路径改为相对路径。保留了用例、报错内容、行号、摘要、每项判断及执行前后清单。报告内的文件清单对应当时验收快照，新增文档和本报告自身由[发布清单](route1-manifest.json)另行覆盖。

## Windows 的中文路径与报告

[首次双平台运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/52061364278)中，Windows 在保存报告时使用了 CP1252，无法写入清单中的中文文件名。隔离模式不会沿用环境变量指定的文本编码。当前脚本显式使用 UTF-8 读取子进程输出、写入报告并回读验证。XML 负控还要求检查器以退出码 1 给出断言失败。编码异常、文件缺失或进程崩溃均不计为成功拒绝。

CI 使用中文输出路径，并让主脚本在关闭 Python 默认 UTF-8 模式时运行。[独立编码对照](review-route1-windows-encoding.json)还在 macOS 上模拟了 CP1252 默认编码，复现旧版异常并验证了新版中文输入、输出和错误消息。该对照与实际 Windows CI 分开记录。

公开的原始报告仍绑定[首次验收脚本](https://github.com/solomontsao/a7cr-fully-unlocked/blob/58439dc1d7cc7c22b76f707588384dc2bc92418f/docs/validation/sd260-routing/review_route1_archive_controls.py)。当前脚本摘要为 `b84294ff36dd452b0aa0c624d48a0f0be873bb879a7903c9ce1bcc255d831a63`。这次修正不改动 CP 源码、原始检查器或格式契约。

额外诊断中，将所有默认编码警告提升为异常时，既有 `schema.py` 读取纯 ASCII 的 `parameter0.json` 会触发 `EncodingWarning`。该文件未含非 ASCII 字符，常规隔离模式和关闭 UTF-8 默认模式的负控均可运行。为保留已验收的原生配方输入，本次没有改动该模块。

## 原始验收记录

本次对最终 `publish-route1` 快照的归档校验器进行了独立标准库验收，结果通过。完整归档检查、原始主套件 20 项与联测 2 项 JUnit 对照、XML 重新序列化正控、47 项篡改负控及最后的原始 JUnit 正控均取得实际结果。审阅没有修改该快照、checker、实现或主测试，也没有再次运行 CPU、Unicorn、Zig、AP／CP 联测或设备操作。

| 本次独立验收对象 | SHA-256 |
| --- | --- |
| 最终 `check_route1.py` | `ed92f962fcd67c20af6277ef140b77f36451ed9ae9cdb065cafd5c9071aa90e5` |
| 原始 `route1-final.xml`，20 项 | `637c2ebbe7d1372c1043aeecedd4f626efba3ebc0dd3107fa26076916e208ab1` |
| 原始 `route1-link-final.xml`，2 项 | `e266a060eaab6d75d61ab2a94f8e6ce2be98ded7e09fc6b7a812314b98af8a71` |
| [公开版 review-archive.json](review-archive.json) | `e81692cd06ffe6dadf284735e3c5dd5fc7adb003a2e24cbbc204742256915904` |
| 原始本机记录（替换路径前） | `a1ab1f3f2956e2490837c9ad7cd293a95a3c91acaa05647755519e3cda639013` |
| 首次验收时的独立标准库执行脚本 | `7532f7ea2c8ecf490d40a00842dca8c04095e00971270a1d9bc566754d6ceb84` |

原始验收使用 Python 3.12 的 `-I -B -S` 隔离配置。完整归档检查和两份原始 XML 对照的退出码均为 0，`offline_consistency=true`、`current_route_cases=22`、`independent_cpu_reports=5`。结果正确保留 `latest_fresh_cpu_cases=22`、`current_application_cases=90`、`application_suite_rerun=false`、`historical_suites_rerun=false`；`total_recorded_component_cases=112` 是保留组件记录总数。本次归档验收及其负控不增加 CPU／pytest 用例数，也没有把保留的 90 项解释为本轮重跑。

静态审查与实际检查共同确认：suite metadata 把原 CP、普通 BK4 参数、候选组件和四份 route 1 测试／支持源码关联到当前磁盘摘要；source freeze 与 manifest 另行检查维护的源码及归档文件。五份独立报告均要求正确 schema、同一严格 R2 BIN、必需的 `cp_route1.c/.py`、support、profile、自身审阅脚本摘要，以及执行前后源码一致。其 24 个组件和 route bundle 必须与主套件 metadata 全等。active／terminal 的自身脚本通过独立 `review_script_sha256` 校验，其他报告通过自身 source map 校验。passed、设备／硬件／安装／全通知归还等边界标志也被检查。

JUnit 对照以 `(classname,name)` 标识每个用例，核对 suite metadata 和逐案属性证据；测试顺序和 XML 序列化形式可以改变。独立脚本先把原始两份 XML 解析、重新序列化后再进行一次完整正控，结果通过，以确认后续负控的拒绝来自实际篡改。重复用例、缺失用例、重复属性、计数不一致，以及失败／错误／跳过节点都会被拒；XML 全树元素白名单也覆盖 root 或 properties 内隐藏的失败节点。

15 项 XML 负控各自在临时目录改写副本，并通过完整 checker CLI 提交。全部非零退出；快照内的 XML、metadata、manifest 与源码没有被改动。

| XML 负控 | 实际结果 |
| --- | --- |
| 复制用例，同时调整 suite tests | 拒绝 |
| 删除用例，同时调整 suite tests | 拒绝 |
| 用例追加 `failure` | 拒绝 |
| 用例追加 `error` | 拒绝 |
| 用例追加 `skipped` | 拒绝 |
| suite failures 改为 1 | 拒绝 |
| suite tests 与实际数量不符 | 拒绝 |
| 重复用例 property | 拒绝 |
| 重复 suite property | 拒绝 |
| 修改 suite CP 摘要 | 拒绝 |
| 修改用例硬件完成证据 | 拒绝 |
| 更改用例名而保持数量 | 拒绝 |
| 在 properties 内藏入 failure | 拒绝 |
| root 添加 error | 拒绝 |
| root failures 改为 1 | 拒绝 |

另有 12 项内存副本语义负控直接调用最终 checker 的 `summarize()`，保留其他真实归档证据，仅改动一个终态字段。它们分别修改第一次 Wait 的 mask／mode／timeout、第二次 Wait 的 mask／mode／timeout、原 tick 调用数、到期回调数、ready 入队数、删除原 SetFlag、修改 `0x800` setter caller，以及宣称 Wait 返回由宿主提供；全部被拒。此层调用不运行任何目标 CPU 指令。

最终 checker 明确要求两次实际 Wait ABI 为 `(0x3A,0x1000200,ALL,4)` 和 `(0x3A,0x100,ALL,4)`，真实返回分别为 `-50`、`0`；初始 clock 为 1，五个 tick 的原 clock 记录依次为 2 至 6。原调用计数分别要求 `0x5F0950=5`、`0x5F1858=1`、`0x5F462C=1`、`0x5E8F10=1`，并保留阻塞和恢复同一 switch 入口的两次观察。

原事件采用完整 OR 语义：保留输入前 `0x1004100`，外部 `0x1000100` 不清除已有 `0x4000`；tick 期间保持完整原 flags。随后原 body 的 `0x800`／`0x1000` setter 及各自 caller 被分别验证，最终为 `0x1005900`，同时 actual apply bits 和 publication epoch 仍为 0。`0x200` 不能由夹具补入，`0x800` 也不能升级为 ISP 或发布完成。五份独立报告的设备／硬件／服务边界保持 false。

20 项独立报告绑定负控直接调用最终 `verify_reviews()`。对 pending、active、terminal、recovery-readers、terminal-ownership 五份报告各自提供四种内存篡改：错误 schema、错误 BIN 摘要、从 before／after 同时移除必需 support 源码、错误自身脚本摘要。全部被拒。报告文件本身没有被修改；此项证明各报告的关联检查不会仅凭 passed 标志接受缺项或错配。

执行前后，1143 个 manifest 绑定输入的逐文件摘要完全相同，两份原始 JUnit 也保持上述摘要。完成所有负控后，再次使用原始 20＋2 项 XML 运行完整 `--junit` 正控，仍 0 退出。完整结果记录正控输出、每个负控名称／拒绝情况、CLI 失败定位、临时 XML 摘要与快照前后摘要清单。

验收期间未发现剩余归档阻断。结论限于已保存证据、当前源码和 metadata／manifest 的一致性。它保留 `conditional_outbound_host_queue=true`，以及 `platform_ipc=false`、`complete_cold_boot=false`、`independent_isp_ack=false`、`hardware_acceptance=false`、`installable=false` 等边界。源租约归零不等于日志／通知消费者完成，五份独立 CPU 报告也不作为新的 pytest 项重复计数。

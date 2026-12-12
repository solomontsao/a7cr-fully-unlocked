# Native BIN 格式、AP 事务与 CP 交叉审阅

本目录保存已执行的离线研究证据和可复跑入口。AP 持久化事务已通过这里记录的
回放；CP 控制器、颜色消费者包装和页表变更有独立组件证据，但共同 producer、
四阶段统一提交及实际安装仍未闭合。`capability_descriptor_release_allowed`
保持 false。没有签名或发布 v8 DAT，也没有相机或物理 SD 验收。

| 文件 | 用途与证据边界 |
| --- | --- |
| [transaction-acceptance.md](transaction-acceptance.md) | 71 目标 journal/stage/preflight、v8→v6/v7 清原生及恢复契约 |
| [transaction-evidence.json](transaction-evidence.json) / [transaction-tests.xml](transaction-tests.xml) | 31648 B AP worker 及 590 项测试记录；存储接口被建模 |
| [transaction-real-fixtures.py](transaction-real-fixtures.py) / [transaction-real-fixtures.json](transaction-real-fixtures.json) | 固定真实素材上的六个 AArch64 回放；能力描述符仅为内存中的 synthetic 前提 |
| [fixture-source-manifest.json](fixture-source-manifest.json) | 71 个离线资源的文件名、大小与 SHA256，不含资源载荷 |
| [cp-cross-review.md](cp-cross-review.md) / [cp-cross-review.json](cp-cross-review.json) | 原指令交叉审阅、已修问题、五项尚未闭合的生产者/消费边界 |
| [cp-cross-probes.py](cp-cross-probes.py) / [cp-cross-probes.json](cp-cross-probes.json) | 11 项边界观察，包括后续 fallback 无法撤回前一阶段输出的负控 |
| [cp-cross-consumers.json](cp-cross-consumers.json) / [cp-cross-tests.xml](cp-cross-tests.xml) | 252 个真实消费者回放、68 项控制器/内存测试；不是 producer 完整验收 |
| [cp-gamma-cross-review.md](cp-gamma-cross-review.md) / [cp-gamma-cross-probe.json](cp-gamma-cross-probe.json) | 后续 Gamma 组件审阅：94 次完整 builder、41 次 wrapper ABI/写范围观测；单独保留生产者阻塞 |
| [public-evidence-manifest.json](public-evidence-manifest.json) | 公开副本 SHA256、原始证据 SHA256 及路径/主机名删改记录 |

`*-before-fixes.*` 保留早期缺陷和修复前结果。历史 Python 脚本断言的是旧行为，
不得当作当前代码必须通过的测试。各 JSON 内的源码和文档哈希绑定审阅时的
内容；后续文档改动不会被旧报告自动验收。

## 固定的离线输入

CP 输入是完整的 2.53 `cpapp-b.bin`，18085024 B，SHA256：

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

AP 真实素材入口还需要一个既有离线解包目录，其中包含 `files.json`、它列出的
71 份资源以及 `appFw.so`。目录内容必须匹配本目录的 manifest，以下两个哈希
由入口脚本固定校验，不能靠自填 sidecar 冒充同一来源：

```text
files.json  2096bb1193efcdbeaf81758fc0ba21173f1a20f007acbf17fdc7bb087df9b4fe
appFw.so    6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a
```

文件内容逐项再按 manifest 核对。CP 的 native pack 窗口和 capability 窗口在
原始文件中都必须全零。脚本不修改这些输入文件、不生成已安装消费者的 CP
文件，也不把 synthetic descriptor 写入实际固件。没有这些指定输入时，
不得把 synthetic fixture 结果标成真实资源回放。

## 重现

使用本仓库要求的 Python 环境和 `requirements-sd-lut.txt` 中固定的 Zig 0.13、
Unicorn 与 pyelftools。以下命令从仓库根运行；输出路径均选择新的本机研究目录。
`--cp` 也可由 `A7CR_NATIVE_CP_SOURCE` 指定，`--fixture-source` 也可由
`A7CR_NATIVE_FIXTURE_SOURCE` 指定。脚本默认以自身位置找到仓库，也接受 `--repo`。

```sh
python -m tools.sd_lut.runtime.build --output /tmp/native-ap-review-build
python research/native-bin/format/transaction-real-fixtures.py \
  --build /tmp/native-ap-review-build \
  --fixture-source /path/to/offline-target-fixtures \
  --cp /path/to/pinned-cpapp-b.bin \
  --output /tmp/native-ap-review.json
python research/native-bin/format/cp-cross-probes.py \
  --cp /path/to/pinned-cpapp-b.bin \
  --output /tmp/native-cp-review.json
A7CR_NATIVE_CP_SOURCE=/path/to/pinned-cpapp-b.bin python -m pytest -q \
  tests/test_native_cp_runtime.py tests/test_native_cp_memory.py \
  --junitxml=/tmp/native-cp-tests.xml
python research/native-bin/format/cp-gamma-cross-probe.py \
  --cp /path/to/pinned-cpapp-b.bin --output /tmp/native-gamma-cross-review.json
A7CR_NATIVE_CP_SOURCE=/path/to/pinned-cpapp-b.bin python -m pytest -q \
  tests/test_native_cp_gamma.py --junitxml=/tmp/native-gamma-tests.xml
```

CP 脚本还会在指定输出旁生成 `cp-cross-consumers.json`，两者必须尚不存在。
它比较完整 16 KiB L1 和全部七个可达 L2 页表，只允许 VA `0x124000..0x127FFF`
四个代码页清除 XN；数据页不变。这是软件页表与指令回放，硬件 TLB/cache 和
初始化后对象生命周期仍需单独证据。

590 项 AP/格式回归的原始测试集合可以这样重跑：

```sh
python -m pytest -q \
  tests/test_sd_native_format.py tests/test_sd_native_pack.py \
  tests/test_sd_native_transaction.py tests/test_sd_core_v7.py \
  tests/test_sd_runtime.py tests/test_sd_factory.py \
  tests/test_sd_diagnostics.py tests/test_sd_diagnostics_format.py \
  tests/test_sd_diagnostics_252.py tests/test_sd_diagnostics_253.py \
  tests/test_sd_startup.py tests/test_sd_factory_integration.py \
  tests/test_sd_historical_253.py tests/test_sd_250_251_compatibility.py \
  tests/test_sd_251_252_compatibility.py --junitxml=/tmp/native-ap-tests.xml
```

原始报告的系统时间、测试名称、计数与结果保留；本机 hostname 和私有绝对
fixture 路径已去除，脚本新增了便携输入入口及固定素材校验。这些公开副本
不包含 CP/AP 二进制、worker ELF、动态库、DAT 或签名材料。

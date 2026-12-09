# 2.51 CP 暂存问题：报告一致性与独立负控档案

**本目录没有另行取得的相机原始日志。** `reconstructed-report-log.bin` 是根据[用户提供的 Markdown](../../field-report-251-cp-original.zh-CN.md)字段、完整阶段表和已发布 schema 1 常量重建的 256 字节。其 SHA-256 为 `5470a089d9cdbe97f0f043de6ce2184ef0298076276deda51f8d48b258c98e3e`，精确匹配报告声明的摘要；这证明报告字段与摘要内部一致，不能独立证明真机来源或原始文件交付。

另六个 `cp-*-251-diagnostic.bin` / `usr-*-251-diagnostic.bin` 是运行已发布 2.51 ARM64 worker、注入目录调用故障后产生的**模拟日志**。输入为合成的 71 个资源和新生成的合法 v7 BIN，不是报告中的实际卡上 BIN；Linux/Sony 接口均为内存模型，CRC 使用真实 ARM64 指令执行。

## 已验证的范围

| 注入位置 | 注入操作 | 结果 |
|---|---|---|
| 暂存 target70 时 `/cp` | open、fsync、close，各一例 | stage10 / target70 / `-147` |
| 暂存 target70 时 `/usr/share/app` | open、fsync、close，各一例 | 同样 stage10 / target70 / `-147` |

六例均在提交 CP 前停止，回滚和挂载恢复成功，71 个原始资源保持不变。尤其 `/usr` 同步首先失败时，因为短路求值，根本不会调用 `/cp` 同步。因此报告里的 target70 表示当时处理的资源编号，不足以确定实际失败的目录路径、系统调用或 errno。

正控还核对了 CP 的固定窗口写入顺序：`pwrite → 文件 fsync → close → readback → committed journal`。这只验证既有控制流，不证明真实存储的掉电持久性。Linux 的文件 `fsync` 覆盖文件数据和元数据，而发生变化的目录项需要另行同步其父目录；本问题的 CP stage/back 均位于 `/usr/share/app`，该父目录屏障仍必须保留。[Linux fsync 文档](https://man7.org/linux/man-pages/man2/fsync.2.html)

## 复跑

从仓库根目录或完整 research ZIP 的根目录运行，使用仓库 `requirements-sd-lut.txt` 中的研究依赖。脚本根据自身相对位置找到仓库，不需要作者电脑路径；输出目录必须是新目录。

```sh
python research/sd-lut/2.52/validation/cp-field-evidence/reconstruct_report_log.py --output build/audit-cp-report-reconstruction

python research/sd-lut/2.52/validation/cp-field-evidence/probe_251.py --output build/audit-cp-251-negative-controls
```

Windows 可将 `python` 换成 `py -3.12`。两条命令均不操作相机、实体 SD、挂载或网络；第二条不重新编译旧固件，而是使用仓库归档的 `fixtures/legacy-251-worker.elf`，并检查 ELF 与 `.code` 摘要。目录必须包含完整仓库的 `tools/`、`tests/` 和 `research/` 依赖。

`reported-log-reconstruction.json` 记录字段来源、schema 常量和来源限制；`legacy251-negative-controls.json` 记录六个精确故障、结果与正控顺序。`MANIFEST.json` 绑定本目录 12 个其他文件的大小和 SHA，明确 `original_device_log_received=false`。这里的 `ok` 只表示所述离线检查成功，不表示新固件已经完成真机验收。

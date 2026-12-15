# 2.70 实验联合拟合的数据模型

此入口用于离线研究。它同时搜索 Gamma、矩阵、CC1 和残差的实际整数编码，但**没有经过验证的 A7CR 全阶段像素模型，也没有机身色彩准确性结论**。用户提供的测量声明不会自动成为已验收模型。原生配方导入、编辑和整套强度恢复不依赖这个入口。

输入为单一纯数据 JSON，schema 为 `a7cr-experimental-response-model/1`，最大 32 MiB。不执行模型脚本、不导入插件，也不读取模型中指定的网络资源。所有未知字段、重复字段、非有限数值和越界数据均拒绝。

模型包含以下字段：

| 字段 | 内容 |
| --- | --- |
| `abi_sha256` | 与完整 `reference_recipe` 相同的 2.70 / native contract 4 ABI |
| `context` | `id`、`firmware_target: "2.70"`、`parameter`、`domain`；当前允许参数 0 的域 0/1，或参数 21 的域 1。不能根据视频帧率猜测上下文 |
| `reference_recipe` | 完整的 contract 4 原生配方，包含 14×129 Gamma、3×16×6 矩阵、3×8 CC1 和固定基底身份 |
| `lattice_size` | RGB 格点边长，2–17 |
| `lattice_order` | 固定 `r-major-g-middle-b-fastest`，即 R 最慢、B 最快 |
| `baseline_rgb` | `lattice_size³` 个归一化 RGB 三元组 |
| `native_controls` | 1–64 个有限搜索变量，各含 `name/path/lower/upper/step/units/delta_rgb` |
| `residual_controls` | 1–1215 个残差变量，各含 `index/lower/upper/units/delta_rgb`；索引 0–1214，整数范围在 −64…63 内且包含 0 |
| `provenance` | `kind` 为 `synthetic-fixture` 或 `user-declared-measurements`，以及文字 `description`；两者都不代表已验证 |

所有响应格点与基准格点大小相同，总格点数最多一百万。`delta_rgb` 是某个控制量改变 `units` 个整数单位时的 RGB 差异，分量限于 −4…4。`units` 必须为正整数。原生路径仅能选择 `gamma/i/y/j`、`matrix/plane/selector/coefficient` 或 `cc1/plane/coefficient`；模型不能修改 ABI、基底、域或 Gamma 的零起点。

预测先对每份 RGB 格点做三线性采样，然后计算：

```text
预测 = baseline + Σ[(原生整数 − 参考整数) / units × 原生响应]
                + Σ[残差整数 / units × 残差响应]
输出 = clip(预测, 0, 1)
```

这是有界的一阶响应近似，**不包含未声明的参数交互、真实 ISP 定点精度、动态白平衡或其他拍摄条件变化**。一份模型只适用于其声明的参考配方和变量域。初始配方修改未建模字段、初始残差在未建模位置非零，或拟合期间上下文／范围变化，都会停止，不会悄悄清除这些内容。

搜索以真实序列化后的整数候选评分，Gamma 单调性等格式约束继续生效。训练样本用于优化，选型样本用于选择返回状态，独立目标留出样本只在搜索结束后评分。报告同时保存三个集合的指标、输入摘要、候选预算、触边情况和目标裁切情况；留出误差仍然**不包含模型对真实机身的预测误差**，也不证明全局最优。

原生生产模型入口保持不可用。此入口的报告固定包含 `export_class: "experimental-recipe"`、`native_fit_export_eligible: false` 和 `actual_camera_accuracy_verified: false`。新版工具允许将明确的实验结果保存为研究工程与 v9 BIN，并保留模型来源；这不改变模型或机身验收状态。旧版制作工具继续拒绝将此结果作为其生产转换导入。

CLI 示例：

```text
python -m recipe_studio --cli model-info model.json
python -m recipe_studio --cli fit-experimental six.a7crrecipe --slot 1 --source look.cube --model model.json --output research.a7crrecipe
python -m recipe_studio --cli export research.a7crrecipe --output A7CR6.BIN
```

DCP 仅提供 LookTable／ProfileToneCurve 外观目标，不能把相机 ColorMatrix、HueSat 校准或完整 Adobe RAW 流程直接当成 A7CR 原生参数。CUBE 需要明确其输入、输出空间；支持 `--input-space` 和 `--output-space`。拟合失败、取消、非法模型或输出覆盖拒绝时，原工程文件保持不变。

`recipe_studio.examples.synthetic_response_document()` 提供专用于测试的数学模型；没有相机或摄影测量，不是推荐滤镜。冻结 App 的自检使用该模型验证数据导入、异步拟合、完整配方输出和状态标识，不能据此宣布真实颜色已验收。

打包应用也可通过 `--cli example-model --output synthetic-model.json` 导出该数学示例；这不会注册生产模型或改变其未验证状态。

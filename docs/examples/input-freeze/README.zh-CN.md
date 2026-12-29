# 普通文件清单示例

本例仅包含两个普通文本文件，没有固件、BIN 或可执行内容。命令在仓库或交付包根目录执行，需 Python 3.12。Mac 可把 `python` 换成 `python3.12`，Windows 可换成 `py -3.12`。

```sh
python scripts/build_input_manifest.py capture --root docs/examples/input-freeze --spec docs/examples/input-freeze/spec.json --output example-inputs.json
python scripts/build_input_manifest.py verify --root docs/examples/input-freeze --manifest example-inputs.json --spec docs/examples/input-freeze/spec.json
```

捕获范围是 `docs/examples/input-freeze/project/`。输出放在根目录，不包含自己。修改任一示例文件后再次执行 verify，应报告漂移并返回非零；恢复原文件后可以重新捕获一份新的快照。

该示例只演示文件身份核对；不会编译项目，也不会证明任何历史构建或机内验收通过。

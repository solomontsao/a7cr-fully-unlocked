# round7/v2b — live 候选 sha 台账（V2-B：16 档 tint 阶梯，原厂直通 → 8）

> 本目录 `work/screencolor-port/round7/v2b/live/` 的产物。只离线；未上真机。
> 起点：`round7/live/`（P3a）+ `round7/v2/`（V2-A 的构建/测试/证据流程）。
> **V2-B** = task-73 / R7-W：`COLOR_PROFILES` 全部换成 tint-only 阶梯；`BOOT_PROFILE_RAW` 8→7；
> UXC `0x02008777/0x02008778/0x02008790` 改文案；其余（hook/cave/state/结构）不变。

## 当前（V2-B）

| 产物 | Studio 2.11 | 2.01 golden | 说明 |
|---|---|---|---|
| `cpapp-menu.bin` | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`** | 792 B / 157 段改动；默认 boot `{in_camera_menu:true}`；state=0 → display 8 |
| UXC EN `string_english_func_j.uxc` | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd` | 同左（两镜像 stock UXC 字节相同） | **158,964 B**（stock 158,100；V2-A 158,980） |
| UXC ZH `string_simplifiedchinese_func_j.uxc` | `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925` | 同左 | **139,180 B**（stock 138,300；V2-A 139,188） |
| `appFw-menu.so` | `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` | `205b129735a3c983482a83fbfa78a60ea2661e3593fa614f772fc0e745cd2288` | **未变**（AP helper/voice-lock 字节不动） |
| `live_code` neutral / demo | `2ee6ef3c5fd5f284090cc13a41dba5d2e32b347c59825a31a59dca10074400bf` / `788f833dce6c89b838c1b2c6c4a1eed96cba3d8e5ad04f388ad8a9966f7de600` | 同左（引擎共享） | 1044 B |

`out/{studio211,golden201}/` 下：`cpapp-menu.bin`、`uxc/*.uxc`、`candidate-manifest.json`
（schema `a7cr-screencolor-port/cp-live-candidate/2`、`round: 7`）。

**V2-B 的 state=0 语义**：`BOOT_PROFILE_RAW = 7` → `color_idx 7` → `display = 15 − 7 = 8` = 原厂直通（absolute `{}`）。
`BOOT_TEMP_RAW` 仍 4 = 标准。`BK4_DEFAULTS` 的 profile 默认值随之为 7（见 `a7cr_live_cp.BOOT_PROFILE_RAW`）。
**0 档假设**：用户未指定 display 0 的语义 → 沿用原「固件预设 / BOOT_DEFAULT」；display 8 才是原厂直通。

## 已废（不要再使用）

| 产物 | Studio 2.11 | 2.01 golden | 为何废 |
|---|---|---|---|
| **V2-A**（`round7/v2`，16 档 contrast/gamma 表）`cpapp-menu.bin` | `319411a9cc5b87db79490d563db747ed26dc432716bc5cb6600579b1a80bf9fe` | `f269fec76c20045571e453724c53798190bff99fae68f14c1372d43b845821cf` | 表结构换成 V2-B tint 阶梯；`BOOT_PROFILE_RAW` 8→7 |
| **V2-A UXC** EN / ZH | `42e73a39ed3fb1e2ea3d4f05fb1f3be285fe55c713ba63c0067ffc817184c50c` / `62942a0f4e6b1424015faaff7e3bd07b9fc8bfa407baab60b4121c642a4dd406` | 同左 | V2-B 新文案（mode 8 stock / tint 阶梯） |
| round7 P3a v2（`round7/live` 修订表）`cpapp-menu.bin` | `66f3cf78769c85f114aaaac2475a84796afb621856b3fd0c293ee20ff1c4d117` | `dd11eb30ec847bded1cf0909aa297bfabd6adf04983c8f4e20ac57b628f5d97d` | 旧 16 档（含 sat/hue 5/6/8/9/12、gamma/contrast） |
| round7 P3a 初版（旧表 10=+5 / 11=−5） | `ecc968bf839ef8160fc1ccfc9224a7dd1aee87841640727d26ea5e119a9263f7` | `657062c4d00eba1161aea0d4a164a2ee18ae781f9cc127525069b89982f6a813` | 已废 |
| round2 state-reloc `cpapp-menu.bin` | `468a0b571040150c27a59f7131deacc4baa533a3fa71399e449a16c97de38b5e` | `222c78c9414eea842741af44b7809aa55c68e0ef6c4794f9d6be54fb322e462f` | 旧 gain 序 + 旧 16 档 + 旧 UXC |
| round2 live-ap UXC EN / ZH | `b028134ecd726ff5605ba33bfdb8c766b356c12f81bd2d4fdbff12b00106f8ed` / `ed8213401e4d2f40a60458cebdbd24f946a02a50bd60d3e79d340c4397e2771b` | 同左 | 旧饱和度文案 |
| round1 head `cpapp-menu.bin` | `03ca086cbf5b59a8be20faaa8a3fcd6da4c5dc7a4d212b6dc504537f810c67d5` | `0821a6439918246cca7c8244549099344d3e3cf5d655155da386cc2de0d44e94` | state 旧位 0xC2FFC0（RO-X 页） |
| 旧 base（legacy 布局）`cpapp-menu.bin` | `7646342490a9a33b119452196cbc1fd33eef61d7da6a8b1119d79b693143f174` | `7b8394beabb776b28f31784012499d26a6db18648087fc64cfba1ffdd18c11a1` | 上游判 legacy（0x0164 到不了） |

旧 `live_code` sha（已被 V2-B 取代）：V2-A neutral `58ce3e60…` / demo `80aba8bf…`；round7 P3a neutral `3c2e54c5…`；
round2 neutral `6ba592ba…`、demo `78fc2d8b…`。

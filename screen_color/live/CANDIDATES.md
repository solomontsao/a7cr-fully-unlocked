# round7/v3 — live 候选 sha 台账（V3：0 原厂直通 / 1–7 偏绿 G+6..G+0.5 / 8 固件默认 / 9–15 偏品 M+0.5..M+6）

> 本目录 `work/screencolor-port/round7/v3/live/` 的产物。只离线；未上真机。
> 起点：`round7/v2b/live/` 的源码副本（V2-B 已发布版未动）。
> **V3** = task-87 / R7-V3A（机主 2026-12-24）：`COLOR_PROFILES` 换 V3 16 档；`BOOT_PROFILE_RAW` **保持 7**；
> UXC `0x02008778`（模式0为原厂直通）/ `0x02008790`（V3 阶梯）改文案；hook/cave/state/机器码不变。

## 当前（V3 — 只有这一组可用）

| 产物 | Studio 2.11 | 2.01 golden | 说明 |
|---|---|---|---|
| `cpapp-menu.bin` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`** | 18,085,024 B；792 B / 157 段改动；10 窗口 / 1241 B；默认 boot `{in_camera_menu:true}`；state=0 → display 8 |
| UXC EN `string_english_func_j.uxc` | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d` | 同左（两镜像 stock UXC 相同） | **158,972 B**（stock 158,100；V2-B 158,964） |
| UXC ZH `string_simplifiedchinese_func_j.uxc` | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f` | 同左 | **139,172 B**（stock 138,300；V2-B 139,180） |
| `candidate-manifest.json` | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229` | `63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565` | schema `a7cr-screencolor-port/cp-live-candidate/2`、`round: 7`；`round7_policy.variant = V3` |
| `appFw-menu.so` | `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` | `205b129735a3c983482a83fbfa78a60ea2661e3593fa614f772fc0e745cd2288` | **未变**（AP helper/voice-lock 字节不动） |
| `live_code` neutral / demo | `f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef` / `49dcf691bc0f82ff14afa31a12287daf3d6a6e7831aacc2ce8d230d96106d864` | 同左（引擎共享） | 1044 B |

`out/{studio211,golden201}/` 下：`cpapp-menu.bin`、`uxc/*.uxc`、`candidate-manifest.json`。

**V3 的 state=0 语义**：`BOOT_PROFILE_RAW = 7`（不变）→ `color_idx 7` → `display = 15 − 7 = 8` = **固件默认（BOOT_DEFAULT）**。
默认 boot cfg = `{'in_camera_menu': True}`（neutral）→ display 8 = 128/128/128、gamma 0、through=1 → 原厂观感。
`BOOT_TEMP_RAW` 仍 4 = 标准；`BK4_DEFAULTS` = (TEMP=4, PROFILE=7) 未变。
**display 0 = 原厂直通** `{}`（absolute）：与 display 8 在默认 neutral boot 下数值相同（均为 128/128/128）；语义差别只在非 neutral boot 时体现
（display 8 跟随 boot 预设，display 0 永远 neutral stock）。

## 已废（不要再使用）

| 产物 | Studio 2.11 | 2.01 golden | 为何废 |
|---|---|---|---|
| **V2-B**（`round7/v2b`，16 档 0.5 tint 阶梯，8=原厂直通）`cpapp-menu.bin` | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b` | `2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95` | V3 新映射（0=原厂直通 / 8=固件默认 / ±6 阶梯）；V3 与其仅 16 B 表值 + UXC 2 条文案不同 |
| **V2-B UXC** EN / ZH | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd` / `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925` | 同左 | V3 文案（0 原厂直通、8 固件默认、G+6.. / M+0.5..M+6） |
| **V2-A**（`round7/v2`，16 档 contrast/gamma 表）`cpapp-menu.bin` | `319411a9cc5b87db79490d563db747ed26dc432716bc5cb6600579b1a80bf9fe` | `f269fec76c20045571e453724c53798190bff99fae68f14c1372d43b845821cf` | 已被 V2-B / V3 取代 |
| **V2-A UXC** EN / ZH | `42e73a39ed3fb1e2ea3d4f05fb1f3be285fe55c713ba63c0067ffc817184c50c` / `62942a0f4e6b1424015faaff7e3bd07b9fc8bfa407baab60b4121c642a4dd406` | 同左 | 已被 V2-B / V3 文案取代 |
| round7 P3a v2（`round7/live` 修订表）`cpapp-menu.bin` | `66f3cf78769c85f114aaaac2475a84796afb621856b3fd0c293ee20ff1c4d117` | `dd11eb30ec847bded1cf0909aa297bfabd6adf04983c8f4e20ac57b628f5d97d` | 旧 16 档（含 sat/hue 5/6/8/9/12、gamma/contrast） |
| round7 P3a 初版（旧表 10=+5 / 11=−5） | `ecc968bf839ef8160fc1ccfc9224a7dd1aee87841640727d26ea5e119a9263f7` | `657062c4d00eba1161aea0d4a164a2ee18ae781f9cc127525069b89982f6a813` | 已废 |
| round2 state-reloc `cpapp-menu.bin` | `468a0b571040150c27a59f7131deacc4baa533a3fa71399e449a16c97de38b5e` | `222c78c9414eea842741af44b7809aa55c68e0ef6c4794f9d6be54fb322e462f` | 旧 gain 序 + 旧 16 档 + 旧 UXC |
| round2 live-ap UXC EN / ZH | `b028134ecd726ff5605ba33bfdb8c766b356c12f81bd2d4fdbff12b00106f8ed` / `ed8213401e4d2f40a60458cebdbd24f946a02a50bd60d3e79d340c4397e2771b` | 同左 | 旧饱和度文案 |
| round1 head `cpapp-menu.bin` | `03ca086cbf5b59a8be20faaa8a3fcd6da4c5dc7a4d212b6dc504537f810c67d5` | `0821a6439918246cca7c8244549099344d3e3cf5d655155da386cc2de0d44e94` | state 旧位 0xC2FFC0（RO-X 页） |
| 旧 base（legacy 布局）`cpapp-menu.bin` | `7646342490a9a33b119452196cbc1fd33eef61d7da6a8b1119d79b693143f174` | `7b8394beabb776b28f31784012499d26a6db18648087fc64cfba1ffdd18c11a1` | 上游判 legacy（0x0164 到不了） |

旧 `live_code` sha（已废）：V2-B `2ee6ef3c…` / `788f833d…`；V2-A neutral `58ce3e60…` / demo `80aba8bf…`；
round7 P3a neutral `3c2e54c5…`；round2 neutral `6ba592ba…`、demo `78fc2d8b…`。

**注**：本轮 V3 的 cp-driver/stage2 已分别由 v3-driver-builder 重钉到上面的新 candidate/UXC sha（见 `../cp-driver/`、`../stage2/`）；
本目录只负责 live 引擎源码 + 候选 + 证据。**V2-B 的 `v2b/` 目录保持原样（已发布版），不要再把 v2b 的 candidate/UXC 当作 current。**

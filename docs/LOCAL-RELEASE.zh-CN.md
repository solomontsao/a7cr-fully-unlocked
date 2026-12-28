# 固件与 BIN 制作工具的本地发布流程

**按约定完成验收前，候选文件只保留在本地。** 这条规则适用于 A7CR 固件、配套 BIN、BIN 制作工具及其安装包、便携包和源码包。历史发布记录仅供追溯。仓库继续保留旧工作流。新候选不使用这些工作流，也不推送到会触发旧版构建或发布的分支。

## 验收与发布

1. **固定源码。** 记录版本、完整 Git 提交号、输入文件摘要、目标平台和约定的验收项目。在本地检出干净的源码，另建输出目录。若从已有版本复现，给本次输出单独编号，保留原标签和附件。
2. **在本地构建、测试和打包。** 桌面工具在对应的 Apple Silicon Mac 和 Windows x64 电脑上分别构建，使用同一提交。保留每个平台的系统与工具版本、测试报告、原始日志和安装包检查结果。未测平台如实标为未测。固件离线测试、机身观察和恢复验收分别记录。
3. **固定候选文件。** 完成打包及适用的签名步骤后，在本地列出拟发布的每个文件及其平台、文件名、字节数和 SHA-256。签名状态按实际情况记录。把清单自身的摘要另记在验收记录中，避免清单包含自己的摘要。
4. **独立交叉复核。** 复核者从待发布的实际文件重新计算摘要，核对源码、测试报告、压缩包内容、适用版本和平台。检查共享输入是否一致，分别核验不同平台的安装包。记录复核范围、结果和未解决的问题。缺少独立复核或必测项未通过时，保留本地候选并说明原因。
5. **按约定范围完成验收。** 在本地核对候选清单、复核结果和未验证范围。记录验收结论、版本和文件清单。若约定的真机验收仍待完成，不公开新固件。可独立使用的桌面工具按约定的软件测试项验收，另行记录机身验证状态。验收完成前不把候选推送到远端仓库，不上传为 Actions 工件、缓存、Release 草稿或预发布附件。
6. **人工发布原件。** 验收通过后，维护者按约定的发布范围逐项复算摘要，只上传验收结论覆盖的原文件。任何文件发生变化时，停止发布，重新进行相应测试、复核和验收。核对发布标签指向的提交，并从发布页重新下载附件比对文件名、字节数和 SHA-256。记录实际结果，发现不符立即暂停分发。

## Local release process

**Keep firmware, BIN files and BIN authoring tools local until the agreed checks for those exact files have passed.** This includes installers, portable packages and source archives. Existing workflows remain in the repository for earlier versions. Keep new candidates off branches that trigger a historical build or publication.

1. **Pin the source.** Record the version, full Git commit, input checksums, target platforms and agreed acceptance criteria. Start with a clean local checkout and a fresh output directory. Give a local rebuild its own identifier and preserve existing tags and assets.
2. **Build, test and package locally.** Build desktop packages from the same commit on the corresponding Apple Silicon Mac and Windows x64 computers. For each platform, save the OS and tool versions, test reports, logs and results of package checks. Mark untested platforms as such. Record offline firmware tests, camera observations and recovery results separately.
3. **List the final files.** After packaging and any signing, record each asset’s platform, filename, size in bytes and SHA-256. Document the actual signing status. Store the checksum of the manifest separately in the acceptance record.
4. **Get an independent review.** A reviewer recomputes the checksums from the actual files and checks the source, test reports, archive contents, compatibility and platform. Compare shared inputs across platforms and verify each installer separately. Record the scope, findings and open issues. Keep the candidate local if independent review is missing or required tests have not passed.
5. **Complete acceptance for the agreed scope.** Give the user the local manifest, review results and any gaps. Record the decision, version and file list. Hold firmware while any agreed camera tests are pending. A standalone desktop tool can be accepted on its agreed software checks alone. Record camera validation separately. Until acceptance, keep candidates out of remote Git repositories, Actions artifacts and caches, draft releases and prereleases.
6. **Publish manually.** After acceptance, recheck the hashes and upload only the accepted files within the agreed release scope. If any bytes change, stop and repeat the relevant tests, independent review and acceptance. Check the tag’s commit and download the published assets to verify their names, sizes and SHA-256 values. Record the results and suspend distribution if any check fails.

## 逐文件核验 / Check each file

将示例路径换成实际文件路径。对本地候选和发布后下载的同名附件分别运行。第一项是字节数，第二项是 SHA-256。十六进制字母大小写不影响比对。

Use the actual path for each local candidate and its downloaded copy. Compare the byte count first, then the SHA-256 digest. Hexadecimal letter case does not matter.

### macOS

```sh
file='/absolute/path/to/package.zip'
stat -f '%z' "$file"
shasum -a 256 "$file"
```

### Windows PowerShell

```powershell
$file = 'C:\path\to\package.zip'
(Get-Item -LiteralPath $file -ErrorAction Stop).Length
(Get-FileHash -LiteralPath $file -Algorithm SHA256 -ErrorAction Stop).Hash
```

[BIN Studio 构建说明](BIN-STUDIO-BUILD.zh-CN.md) · [Firmware Studio build instructions](BUILD.md)

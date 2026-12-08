param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$repo='solomontsao/a7cr-fully-unlocked'
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
$Destination=(Resolve-Path $Destination).Path
$source='A7CR-Firmware-Studio-1.0.0-rc1-source.zip'
$dmg='A7CR-Firmware-Studio-1.0.0-rc1-macOS-arm64.dmg'
& gh release download v1.0.0-rc1 --repo $repo --pattern $source --pattern $dmg --dir $Destination
if ($LASTEXITCODE) { throw 'Unable to download the pinned private release inputs' }
function RequireHash([string]$Path,[string]$Expected) {
  $actual=(Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $Expected) { throw "SHA-256 mismatch: $Path; expected=$Expected actual=$actual bytes=$((Get-Item -LiteralPath $Path).Length)" }
}
RequireHash (Join-Path $Destination $source) '8f658cd0e9a445bf928c52b91eaf20936eea6862ccb494bbdbbaeaa1b20ef1c9'
RequireHash (Join-Path $Destination $dmg) '9277ffa7872abdcb047e85b99169b86eb613dd6de104e04083d239314f2e338c'
& python "$PSScriptRoot\restore_release_assets.py" --source-archive (Join-Path $Destination $source)
if ($LASTEXITCODE) { throw 'Restoring pinned source assets failed' }
$seven=(Get-Command 7z -ErrorAction SilentlyContinue).Source
if (-not $seven) { $seven='C:\Program Files\7-Zip\7z.exe' }
if (-not (Test-Path $seven)) { throw '7-Zip with DMG/APFS support is required' }
$partitions=Join-Path $Destination 'dmg-partitions'
& $seven x (Join-Path $Destination $dmg) "-o$partitions" -y
if ($LASTEXITCODE) { throw 'DMG extraction failed' }
$dat=@(Get-ChildItem -LiteralPath $partitions -Recurse -File -Filter 'BODYDATA-2.01.DAT')
# Newer 7-Zip versions transparently traverse DMG -> APFS in one extraction.
if ($dat.Count -eq 0) {
  $apfs=@(Get-ChildItem -LiteralPath $partitions -Recurse -File | Where-Object { $_.Name -match 'APFS|\.apfs$' })
  if ($apfs.Count -ne 1) { throw 'Expected one APFS partition or an already extracted official DAT' }
  $files=Join-Path $Destination 'dmg-files'
  & $seven x $apfs[0].FullName "-o$files" -r '*BODYDATA-2.01.DAT' -y
  if ($LASTEXITCODE) { throw 'APFS extraction failed' }
  $dat=@(Get-ChildItem -LiteralPath $files -Recurse -File -Filter 'BODYDATA-2.01.DAT')
}
if ($dat.Count -ne 1) { throw 'Expected exactly one official DAT in the verified Mac package' }
RequireHash $dat[0].FullName '6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128'
Copy-Item -LiteralPath $dat[0].FullName -Destination (Join-Path $Destination 'BODYDATA-2.01.DAT')
$nsis=Join-Path $Destination 'nsis-3.13.zip'
$nsisReady=$false
# SourceForge's geographic redirect can return an HTML landing page to CI.
# Retry through its official mirror, accepting only the same pinned archive.
$nsisUrls=@(
  'https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip',
  'https://twds.dl.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip'
)
foreach ($url in $nsisUrls) {
  try {
    & curl.exe --fail --location --silent --show-error --retry 2 --connect-timeout 20 --max-time 120 --output $nsis $url
    if ($LASTEXITCODE) { throw "NSIS download failed ($LASTEXITCODE): $url" }
    RequireHash $nsis 'ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8'
    $nsisReady=$true
    break
  } catch { Write-Warning $_.Exception.Message }
}
if (-not $nsisReady) { throw 'No official NSIS mirror supplied the pinned archive; nothing was executed or extracted.' }
Expand-Archive -LiteralPath $nsis -DestinationPath $Destination
Write-Output 'Verified original firmware, updater assets and NSIS compiler are ready.'

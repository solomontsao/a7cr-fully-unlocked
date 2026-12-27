#requires -Version 5.1
# Run the distributed desktop commands from a fresh local temporary directory.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string] $Kit
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$PSNativeCommandUseErrorActionPreference = $false
$script:PythonPath = $null
$script:Launcher = @()
$script:Invocations = 0
$script:Rejected = 0
$original = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
$changed = '2e61d877841510a21856e12ad9cb864beee3f2bfeda1133e52fdc3e128d2600c'
$reset = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'

function Get-R2Digest {
    param([string] $File)
    return (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Initialize-R2Python {
    # Use the launcher from the Windows guide. A setup-python CI environment
    # can have python.exe on PATH but no Python registered with py.exe.
    foreach ($program in @('py.exe', 'python.exe')) {
        $command = Get-Command -Name $program -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($null -eq $command) { continue }
        $options = @()
        if ($program -eq 'py.exe') { $options = @('-3.12') }
        $ErrorActionPreference = 'Continue'
        $answer = @(& $command.Source @options -I -B -S -X utf8 -c 'import sys; print(sys.version_info[:2] == (3, 12))' 2>&1)
        $status = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($status -eq 0 -and $answer.Count -eq 1 -and $answer[0] -ceq 'True') {
            $script:PythonPath = $command.Source
            $script:Launcher = $options
            return
        }
    }
    throw 'Expected py -3.12 or a Python 3.12 python.exe on PATH.'
}

function Expand-R2Examples {
    param([string] $ArchivePath, [string] $Work)
    $prefix = 'A7CR-2.60-R2-firstframe/'
    $pins = @{
        'prepare-r2.pyz' = '81eee12a4cfe0a8be5171babd087117a756ca6dc74bd2721165369797bb1ef6d'
        'R2-review.pyz' = 'e6b44f61145b72a4cb6d51d9a1fca27f1de7a8a6321290e5a3adcf7b96a422bd'
        'input/six-slot-r2.a7crproject' = '78867557a8b62797f0bb206bef1c254072d4e722bcf29c4e2f177cc413a3ec8a'
        'input/A7CR6.BIN' = $original
        'input/six-reset-r2.BIN' = $reset
    }
    $files = @($pins.Keys) + @('SHA256SUMS.txt', 'Start-R2.html', 'A7CR-2.60-check.html',
                               'prepare.zh-CN.md', 'evidence.html', 'README.md')
    New-Item -ItemType Directory -Path (Join-Path $Work 'input') | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ArchivePath)
    try {
        if ($archive.Entries.Count -ne $files.Count) { throw 'Unexpected ZIP member count.' }
        foreach ($file in $files) {
            $entry = $archive.GetEntry($prefix + $file)
            if ($null -eq $entry -or $entry.Length -gt 1048576) { throw "Missing or oversized ZIP member $file" }
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $Work $file))
        }
    } finally {
        $archive.Dispose()
    }
    $lines = @(Get-Content -LiteralPath (Join-Path $Work 'SHA256SUMS.txt') -Encoding Ascii)
    if ($lines.Count -ne ($files.Count - 1)) { throw 'Unexpected digest count.' }
    foreach ($file in $files) {
        if ($file -eq 'SHA256SUMS.txt') { continue }
        $hash = Get-R2Digest (Join-Path $Work $file)
        if ($lines -cnotcontains ($hash + '  ' + $file)) { throw "Invalid manifest entry for $file" }
        if ($pins.ContainsKey($file) -and $hash -cne $pins[$file]) { throw "Unexpected bytes for $file" }
    }
}

function Invoke-R2Command {
    param([string[]] $Tokens, [int] $Expected = 0)
    $options = $script:Launcher
    # Windows PowerShell 5.1 can surface expected native stderr as ErrorRecord.
    # Check the real exit code immediately, without evaluating command strings.
    $ErrorActionPreference = 'Continue'
    $lines = @(& $script:PythonPath @options -I -B -S -X utf8 .\prepare-r2.pyz @Tokens 2>&1)
    $status = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    $text = $lines -join [Environment]::NewLine
    $script:Invocations++
    if ($status -ne $Expected -or $text -match 'Traceback') {
        throw "Command $Tokens returned $status, expected $Expected. $text"
    }
    if ($Expected -ne 0) {
        if (-not $text) { throw "Missing explanation for rejected operation $Tokens" }
        $script:Rejected++
        return
    }
    $summary = ConvertFrom-Json -InputObject $text
    if ($summary.checks_passed -ne $true -or $summary.target -cne '2.60' -or
        $summary.format_version -ne 8 -or $summary.native_contract -ne 2 -or
        $summary.views -ne 24 -or $summary.camera_io -ne $false -or
        $summary.install_authorized -ne $false) {
        throw "Unexpected R2 scope for $Tokens"
    }
    return $summary
}

$exitCode = 1
$entered = $false
$created = $false
$encodingBefore = [Console]::OutputEncoding
try {
    if ($env:OS -ne 'Windows_NT') { throw 'Run this check in Windows PowerShell or PowerShell on Windows.' }
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $archiveFile = Get-Item -LiteralPath $Kit
    if ($archiveFile.PSIsContainer -or $archiveFile.Extension -ine '.zip') { throw 'Specify the local R2 ZIP.' }
    Initialize-R2Python
    $leaf = 'R2 ' + [char]0x516D + [char]0x69FD + ' = ' + [Guid]::NewGuid().ToString('N')
    $scratch = Join-Path ([IO.Path]::GetTempPath()) $leaf
    New-Item -ItemType Directory -Path $scratch | Out-Null
    $created = $true
    Expand-R2Examples -ArchivePath $archiveFile.FullName -Work $scratch
    Push-Location -LiteralPath $scratch
    $entered = $true
    $results = [ordered]@{}
    $cases = @(
        @{ Name = 'set-01'; Hash = $original; Mask = 63
           Tokens = @('--project', '.\input\six-slot-r2.a7crproject', '--output', 'set-01') }
        @{ Name = 'set-02'; Hash = $changed; Mask = 63
           Tokens = @('--project', '.\set-01\Project.a7crproject', '--slot', '5=.\set-01\Slots\slot-03.json',
                      '--strength', '5=75', '--output', 'set-02') }
        @{ Name = 'set-reset'; Hash = $reset; Mask = 0
           Tokens = @('--project', '.\set-01\Project.a7crproject', '--reset-all', '--output', 'set-reset') }
        @{ Name = 'set-restored'; Hash = $original; Mask = 63
           Tokens = @('--project', '.\set-reset\Project.a7crproject', '--full-strength', '--output', 'set-restored') }
    )
    foreach ($case in $cases) {
        $made = Invoke-R2Command -Tokens $case.Tokens
        $verified = Invoke-R2Command -Tokens @('--verify', $case.Name)
        $file = Join-Path $case.Name 'A7CR6.BIN'
        $actual = Get-R2Digest $file
        if ($actual -cne $case.Hash -or (Get-Item -LiteralPath $file).Length -ne 191452) {
            throw "Wrong output for $file"
        }
        foreach ($response in @($made, $verified)) {
            if ($response.sha256 -cne $actual -or $response.active_mask -ne $case.Mask -or
                $response.full_reset -ne ($case.Mask -eq 0)) { throw "Mismatched report for $file" }
        }
        $results[$case.Name] = $actual
    }
    # Compare the 75% fifth residual against slot three without the Python decoder.
    $base = [IO.File]::ReadAllBytes((Join-Path $scratch 'input\A7CR6.BIN'))
    $out = [IO.File]::ReadAllBytes((Join-Path $scratch 'set-02\A7CR6.BIN'))
    for ($i = 0; $i -lt 1215; $i++) {
        $v = [int]$base[192 + 1215 * 2 + $i]
        if ($v -gt 127) { $v -= 256 }
        $wanted = [int][Math]::Round(($v * 0.75), [MidpointRounding]::ToEven)
        if ($out[192 + 1215 * 4 + $i] -ne ($wanted -band 255)) { throw "Residual mismatch at $i" }
    }
    Invoke-R2Command -Expected 1 -Tokens @('--project', '.\input\six-slot-r2.a7crproject', '--output', 'set-01')
    Invoke-R2Command -Expected 1 -Tokens @('--project', '.\input\six-slot-r2.a7crproject', '--strength', '5=100.1', '--output', 'bad')
    Invoke-R2Command -Expected 2 -Tokens @('--verify', 'set-01', '--output', 'bad')
    if ((Test-Path -LiteralPath '.\bad') -or (Get-R2Digest '.\set-01\A7CR6.BIN') -cne $original) {
        throw 'Rejected operation changed output.'
    }
    # Only alter a disposable test result, never an input in the supplied ZIP.
    Copy-Item -LiteralPath '.\set-01\Slots\slot-05.json' -Destination '.\set-02\Slots\slot-05.json' -Force
    Invoke-R2Command -Expected 1 -Tokens @('--verify', 'set-02')
    $report = [ordered]@{
        passed = $true
        tool = if ($script:Launcher.Count) { 'py -3.12' } else { 'python.exe 3.12' }
        commands = $script:Invocations
        rejected = $script:Rejected
        kit_sha256 = Get-R2Digest $archiveFile.FullName
        results = $results
        camera_io = $false
        installable = $false
    }
    $exitCode = 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
} finally {
    if ($entered) { Pop-Location }
    if ($created) { Remove-Item -LiteralPath $scratch -Recurse -Force }
    [Console]::OutputEncoding = $encodingBefore
}
if ($exitCode -eq 0) { $report | ConvertTo-Json -Depth 4 }
exit $exitCode

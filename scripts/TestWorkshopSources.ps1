# Isolated black-box preflight. No Python, Studio, external services or plotter commands.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$KitDirectory,
    [Parameter(Mandatory)][string]$ReportDirectory,
    [switch]$CircleOnly
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Assert-SourceTest([bool]$Condition, [string]$Reason) {
    if (!$Condition) { throw $Reason }
}

function Invoke-SourceInstall([string]$Case, [string]$ExpectedFile) {
    $folder = Join-Path $run $Case
    $proc = [Diagnostics.ProcessStartInfo]::new()
    $proc.FileName = (Get-Process -Id $PID).Path
    $proc.WorkingDirectory = $run
    $proc.Arguments = '-NoLogo -NoProfile -NonInteractive -File "' + $installer +
        '" -KitDirectory "' + $kit + '" -InstallRoot "' + $folder + '"'
    $proc.CreateNoWindow = $true
    $proc.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $proc.UseShellExecute = $false
    $proc.RedirectStandardOutput = $true
    $proc.RedirectStandardError = $true
    foreach ($key in 'USERPROFILE','HOME','APPDATA','LOCALAPPDATA','TEMP','TMP') {
        $proc.EnvironmentVariables[$key] = [IO.Directory]::CreateDirectory((Join-Path $run $key)).FullName
    }
    $proc.EnvironmentVariables['POWERSHELL_TELEMETRY_OPTOUT'] = '1'
    $child = [Diagnostics.Process]::Start($proc)
    try {
        $output = $child.StandardOutput.ReadToEndAsync()
        $errors = $child.StandardError.ReadToEndAsync()
        if (!$child.WaitForExit(180000)) { $child.Kill(); throw "Timed out in $Case" }
        $exit = $child.ExitCode
        $log = $output.Result + [Environment]::NewLine + $errors.Result
        [IO.File]::WriteAllText((Join-Path $run "$Case.log"), $log)
    } finally { $child.Dispose() }
    $versions = Join-Path $folder 'surumler'
    if ($ExpectedFile) {
        Assert-SourceTest ($exit -ne 0 -and $log.Contains($ExpectedFile)) "Expected refusal for $ExpectedFile in $Case. See $Case.log"
        Assert-SourceTest (![IO.Directory]::Exists($versions) -or
            @(Get-ChildItem -LiteralPath $versions -Force).Count -eq 0) "Partial install left by $Case"
    } else {
        $executable = Join-Path $versions ($record.commit + '\KalipAtolyesi\TekstilCAD.Studio.exe')
        Assert-SourceTest ($exit -eq 0 -and [IO.File]::Exists($executable)) "Valid fixture refused. See $Case.log"
    }
    $cases[$Case] = $exit
}

$installer = (Get-Item -LiteralPath (Join-Path $PSScriptRoot 'InstallWorkshop.ps1')).FullName
$work = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $PSScriptRoot) 'work'))
$run = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ReportDirectory))
Assert-SourceTest ($run.StartsWith($work + '\', [StringComparison]::OrdinalIgnoreCase)) 'Use a new directory below work.'
for ($p = [IO.DirectoryInfo]::new($run); $null -ne $p; $p = $p.Parent) {
    if ($p.Exists -and ($p.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Linked test root.' }
}
$run = [IO.Directory]::CreateDirectory($run).FullName
Assert-SourceTest (@(Get-ChildItem -LiteralPath $run -Force).Count -eq 0) 'Use an empty test directory.'
$kit = [IO.Directory]::CreateDirectory((Join-Path $run 'kit')).FullName
$ws = [IO.Directory]::CreateDirectory((Join-Path $run 'private-workspace')).FullName
$inputArchive = (Get-Item -LiteralPath (Join-Path $KitDirectory 'KalipAtolyesi-YEREL.zip')).FullName
$record = Get-Content -LiteralPath (Join-Path $KitDirectory 'kit.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$original = (Get-FileHash -LiteralPath $inputArchive -Algorithm SHA256).Hash
Assert-SourceTest ($original -eq $record.sha256 -and $record.scope -ceq 'local-only' -and
    $record.commit -cmatch '^[0-9a-f]{40}\z') 'Unverified fixture kit.'
$archive = Join-Path $kit 'KalipAtolyesi-YEREL.zip'
[IO.File]::Copy($inputArchive, $archive)
$zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Update)
try {
    $entry = @($zip.Entries | Where-Object { $_.FullName.Replace('\','/') -ceq 'KalipAtolyesi/Sartoria/runtime/workspace.txt' })
    Assert-SourceTest ($entry.Count -eq 1) 'Missing workspace pointer.'
    $reader = [IO.StreamReader]::new($entry[0].Open())
    try { $source = $reader.ReadToEnd().Trim() } finally { $reader.Dispose() }
    $writer = $entry[0].Open()
    try {
        $writer.SetLength(0)
        $bytes = [Text.Encoding]::UTF8.GetBytes($ws)
        $writer.Write($bytes,0,$bytes.Length)
    } finally { $writer.Dispose() }
} finally { $zip.Dispose() }
$record.sha256 = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
$record | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $kit 'kit.json') -Encoding UTF8

# Never edit a genuine workshop dependency. Only the relative data and code are
# copied. The fixed registry's absolute evidence / book paths remain read-only.
$local = @('AGENTS.md','NEW_MODEL_BODY_STANDARD.json','FABRIC_PATTERN_POLICY.json','BOOK_PATTERN_POLICY.json',
    'PATTERN_METHOD_RECORD_TEMPLATE.json','work/book-methods-20261114/source-registry.json',
    'tools/kalip_atolye/altyay/katalog.json','tools/kalip_atolye/altyay/TekCizimAlt.cs',
    'tools/kalip_atolye/birlesik/katalog.json','tools/kalip_atolye/duzfoto/FotoKalip.cs')
foreach ($branch in 'duzfoto-kaynak/kanit.json','alt-yay-kaynak/kanit.json','yay-kaynak/kanit.json',
    'ag-kaynak/kaynak.json','duzfoto-denetim/altgeri.py','alt-yay-denetim/altoku.py','birlesik-denetim/birlesikoku.py',
    'manset-denetim/denetle.py','yay-denetim/yayoku.py','foto/vision/labels.json','foto/vision/vision_model_quantized.onnx',
    'foto-kaynak/baglar.json') {
    $local += 'work/kalip-ustalik/' + $branch
}
foreach ($branch in '','duzfoto/','altyay/','birlesik/','yaymotor/') {
    $base = 'tools/kalip_atolye/' + $branch
    foreach ($script in Get-ChildItem -LiteralPath (Join-Path $source $base) -File -Filter '*.py') {
        $local += $base + $script.Name
    }
}
foreach ($relative in $local) {
    $dest = Join-Path $ws $relative
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
    [IO.File]::Copy((Join-Path $source $relative),$dest)
}

$cases = [ordered]@{}
$tests = [ordered]@{
    'absent-registry'='work/kalip-ustalik/duzfoto-kaynak/kanit.json'
    'changed-registry'='work/kalip-ustalik/duzfoto-kaynak/kanit.json'
    'changed-methods'='work/kalip-ustalik/alt-yay-kaynak/kanit.json'
    'changed-policy'='NEW_MODEL_BODY_STANDARD.json'
    'changed-reader'='work/kalip-ustalik/duzfoto-denetim/altgeri.py'
    'changed-trouser'='tools/kalip_atolye/altyay/pantolon_yay.py'
    'absent-skirt'='tools/kalip_atolye/duzetek.py'
    'changed-labels'='work/kalip-ustalik/foto/vision/labels.json'
}
$circle = [ordered]@{
    'absent-circle-engine'='tools/kalip_atolye/etek.py'
    'changed-circle-page'='tools/kalip_atolye/duzfoto/klospafta.py'
}
if ($CircleOnly) { $tests = $circle } else { $tests += $circle }
$failures = [Collections.Generic.List[string]]::new()
foreach ($case in $tests.Keys) {
    $path = Join-Path $ws $tests[$case]
    $saved = [IO.File]::ReadAllBytes($path)
    try {
        if ($case.StartsWith('absent-')) { [IO.File]::Delete($path) }
        elseif ($case -eq 'changed-circle-page') {
            # Keep length and valid Python. Change just one space in the module docstring.
            $index = [Array]::IndexOf($saved, [byte]0x20)
            Assert-SourceTest ($index -ge 0 -and $index -lt [Array]::IndexOf($saved,[byte]0x0A)) 'Expected source docstring.'
            $changed = [byte[]]$saved.Clone()
            $changed[$index] = [byte]0x09
            [IO.File]::WriteAllBytes($path, $changed)
        }
        else { [IO.File]::AppendAllText($path, ' ') } # Preserves JSON meaning, changes hash.
        Invoke-SourceInstall $case ([IO.Path]::GetFileName($path))
    } catch {
        $failures.Add($_.Exception.Message)
        Write-Warning "$case - $($_.Exception.Message)"
    } finally { [IO.File]::WriteAllBytes($path,$saved) }
}
Invoke-SourceInstall 'restored' ''
Assert-SourceTest ((Get-FileHash -LiteralPath $inputArchive -Algorithm SHA256).Hash -eq $original) 'Archive changed.'
if ($failures.Count) { throw "Restored fixture installed. $($failures -join ' | ')" }
$report = [ordered]@{
    status='PASS'; commit=$record.commit; sourceArchiveSha256=$original; privateArchiveSha256=$record.sha256
    cases=$cases; scope='local-only'; appLaunched=$false; productionApproved=$false
}
$report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $run 'result.json') -Encoding UTF8
$report | ConvertTo-Json -Depth 4 -Compress

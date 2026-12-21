# Isolated install acceptance. The retained studio folder can be passed to TestPhotoStudio.ps1.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$KitDirectory,
    [Parameter(Mandatory)][string]$PreviousKitDirectory,
    [string]$ReportDirectory
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Assert-InstallEvidence([bool]$Condition, [string]$Problem) {
    if (-not $Condition) { throw $Problem }
}

function Get-WorkshopKit([string]$Directory) {
    $folder = (Get-Item -LiteralPath $Directory).FullName
    $manifest = Join-Path $folder 'kit.json'
    $record = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
    $archive = Join-Path $folder 'KalipAtolyesi-YEREL.zip'
    Assert-InstallEvidence ($record.scope -ceq 'local-only' -and $record.commit -cmatch '^[a-f0-9]{40}$' -and
        $record.sha256 -match '^[a-f0-9]{64}$' -and
        (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -eq $record.sha256) 'Wrong local kit or archive digest.'
    $entries = @{}
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        foreach ($item in $zip.Entries) {
            if (-not $item.Name) { continue }
            $name = $item.FullName.Replace('/', '\')
            Assert-InstallEvidence ($name.StartsWith('KalipAtolyesi\', [StringComparison]::Ordinal) -and
                $name -notmatch '(^|\\)\.{1,2}(\\|$)|:' -and -not $entries.ContainsKey($name)) "Unexpected ZIP path $name"
            $stream = $item.Open()
            try { $entries[$name] = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
            finally { $stream.Dispose() }
        }
    } finally {
        $zip.Dispose()
        $sha.Dispose()
    }
    foreach ($file in 'COMMIT.txt','TekstilCAD.Studio.exe','TekstilCAD.Studio.dll','PresentationFramework.dll',
            'coreclr.dll','hostfxr.dll','Sartoria\runtime\dotnet-app\SartoriaBridge.dll',
            'Sartoria\agent-harness\cli_anything\sartoria\marker.py','Sartoria\runtime\python-site\click\__init__.py',
            'Sartoria\runtime\pdf-site\pymupdf\__init__.py','Sartoria\runtime\workspace.txt',
            'Sartoria\runtime\python.txt','Sartoria\runtime\dotnet.txt') {
        Assert-InstallEvidence ($entries.ContainsKey("KalipAtolyesi\$file")) "Incomplete package, missing $file"
    }
    return [pscustomobject]@{ directory=$folder; commit=$record.commit; archive=$archive; hash=$record.sha256
        manifestHash=(Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash; entries=$entries }
}

function Confirm-WorkshopFiles($Kit, [string]$Root) {
    $version = Join-Path $Root ('surumler\' + $Kit.commit)
    $app = Join-Path $version 'KalipAtolyesi'
    $tree = @(Get-ChildItem -LiteralPath $app -Recurse -Force)
    Assert-InstallEvidence (@($tree | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count -eq 0) 'Linked install member.'
    $files = @($tree | Where-Object { -not $_.PSIsContainer })
    Assert-InstallEvidence ($files.Count -eq $Kit.entries.Count) 'Installed file count differs from ZIP.'
    foreach ($file in $files) {
        $key = $file.FullName.Substring($version.Length + 1)
        Assert-InstallEvidence ($Kit.entries.ContainsKey($key) -and
            (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -eq $Kit.entries[$key]) "Installed bytes differ for $key"
    }
    Assert-InstallEvidence ([IO.File]::ReadAllText((Join-Path $app 'COMMIT.txt')).Trim() -ceq $Kit.commit) 'Installed revision mismatch.'
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead((Join-Path $app 'TekstilCAD.Studio.exe')))
    try {
        Assert-InstallEvidence ($reader.ReadUInt16() -eq 0x5A4D) 'Missing Windows executable header.'
        $reader.BaseStream.Position = 60
        $offset = $reader.ReadUInt32()
        $reader.BaseStream.Position = $offset
        Assert-InstallEvidence ($reader.ReadUInt32() -eq 0x4550 -and $reader.ReadUInt16() -eq 0x8664) 'Expected a Windows x64 Studio image.'
    } finally { $reader.Dispose() }
    return $app
}

function Invoke-IsolatedInstall([string]$Kit, [string]$Root, [string]$Programs, [string]$Case, [string]$Expected) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $shellPath
    $start.WorkingDirectory = $run
    $start.Arguments = '-NoLogo -NoProfile -NonInteractive -File "' + $installer + '" -KitDirectory "' +
        $Kit + '" -InstallRoot "' + $Root + '" -ProgramsDirectory "' + $Programs + '"'
    $start.CreateNoWindow = $true
    $start.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($key in 'USERPROFILE','HOME','APPDATA','LOCALAPPDATA','TEMP','TMP') {
        $start.EnvironmentVariables[$key] = [IO.Directory]::CreateDirectory((Join-Path $profileRoot $key)).FullName
    }
    $start.EnvironmentVariables['POWERSHELL_TELEMETRY_OPTOUT'] = '1'
    $proc = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $proc.StandardOutput.ReadToEndAsync()
        $stderr = $proc.StandardError.ReadToEndAsync()
        if (-not $proc.WaitForExit(300000)) {
            $proc.Kill()
            throw "Timed out in $Case"
        }
        $code = $proc.ExitCode
        [IO.File]::WriteAllText((Join-Path $run "$Case.log"), $stdout.Result + [Environment]::NewLine + $stderr.Result)
    } finally { $proc.Dispose() }
    if ($Expected -eq 'ok') { Assert-InstallEvidence ($code -eq 0) "Install failed. See $run\$Case.log" }
    elseif ($Expected -eq 'reject') { Assert-InstallEvidence ($code -ne 0) "Install should have failed. See $run\$Case.log" }
    $cases[$Case] = $code
}

function Get-WorkshopLink([string]$Programs, $Kit) {
    # ASCII script also works under Windows PowerShell without a UTF-8 BOM.
    $name = 'Kal' + [char]0x0131 + 'p At' + [char]0x00f6 + 'lyesi ' + $Kit.commit.Substring(0,12) + '.lnk'
    return Join-Path $Programs $name
}

function Confirm-WorkshopLink([string]$Path, [string]$Studio) {
    Assert-InstallEvidence ([IO.File]::Exists($Path)) "Missing isolated shortcut $Path"
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    try {
        Assert-InstallEvidence ($link.TargetPath -eq (Join-Path $Studio 'TekstilCAD.Studio.exe') -and
            [string]::IsNullOrEmpty($link.Arguments)) 'Shortcut must open the corresponding Studio revision directly.'
    } finally {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($link)
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
    }
}

$installer = (Get-Item -LiteralPath (Join-Path $PSScriptRoot 'InstallWorkshop.ps1')).FullName
$shellPath = (Get-Process -Id $PID).Path
Assert-InstallEvidence ([IO.Path]::GetFileName($shellPath) -in @('powershell.exe','pwsh.exe')) 'Run in a Windows PowerShell console host.'
$work = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $PSScriptRoot) 'work'))
if (-not $ReportDirectory) { $ReportDirectory = Join-Path $work ('inst-' + [guid]::NewGuid().ToString('N').Substring(0,8)) }
$run = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ReportDirectory))
Assert-InstallEvidence ($run.StartsWith($work + '\', [StringComparison]::OrdinalIgnoreCase)) 'Use a new verification folder below work.'
for ($p = [IO.DirectoryInfo]::new($run); $null -ne $p; $p = $p.Parent) {
    if ($p.Exists -and ($p.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Linked test root $($p.FullName)" }
}
$run = [IO.Directory]::CreateDirectory($run).FullName
Assert-InstallEvidence (@(Get-ChildItem -LiteralPath $run -Force).Count -eq 0) 'The report folder must be empty.'
$cases = [ordered]@{}
$profileRoot = Join-Path $run 'isolated'
$root = Join-Path $run 'Local Studio'
$programs = [IO.Directory]::CreateDirectory((Join-Path $run 'Programs')).FullName
$old = Get-WorkshopKit $PreviousKitDirectory
$new = Get-WorkshopKit $KitDirectory
Assert-InstallEvidence ($old.commit.Substring(0,12) -cne $new.commit.Substring(0,12)) 'Provide two distinct real workshop revisions.'

Invoke-IsolatedInstall $old.directory $root $programs 'previous' 'ok'
$previousStudio = Confirm-WorkshopFiles $old $root
$oldLink = Get-WorkshopLink $programs $old
Confirm-WorkshopLink $oldLink $previousStudio
$oldLinkHash = (Get-FileHash -LiteralPath $oldLink -Algorithm SHA256).Hash
Invoke-IsolatedInstall $new.directory $root $programs 'current' 'ok'
$studio = Confirm-WorkshopFiles $new $root
$linkPath = Get-WorkshopLink $programs $new
Confirm-WorkshopLink $linkPath $studio
$exe = Join-Path $studio 'TekstilCAD.Studio.exe'
$created = [IO.File]::GetCreationTimeUtc($exe)
Invoke-IsolatedInstall $new.directory $root $programs 'repeat' 'ok'
Assert-InstallEvidence ([IO.File]::GetCreationTimeUtc($exe) -eq $created -and
    @(Get-ChildItem -LiteralPath (Join-Path $root 'surumler') -Directory -Force).Count -eq 2 -and
    @(Get-ChildItem -LiteralPath $programs -Force).Count -eq 2) 'Repeated install duplicated or replaced a healthy version.'

# Preserve a valid ZIP structure but change its bytes while retaining the real manifest.
$bad = [IO.Directory]::CreateDirectory((Join-Path $run 'changed-kit')).FullName
$altered = Join-Path $bad 'KalipAtolyesi-YEREL.zip'
[IO.File]::Copy($new.archive, $altered)
[IO.File]::Copy((Join-Path $new.directory 'kit.json'), (Join-Path $bad 'kit.json'))
if ([IO.File]::Exists($new.archive + '.sha256')) { [IO.File]::Copy(($new.archive + '.sha256'), ($altered + '.sha256')) }
$stream = [IO.File]::Open($altered, [IO.FileMode]::Append, [IO.FileAccess]::Write)
try { $stream.WriteByte(10) } finally { $stream.Dispose() }
Assert-InstallEvidence ((Get-FileHash -LiteralPath $altered -Algorithm SHA256).Hash -ne $new.hash) 'Negative ZIP fixture was not changed.'
$rejectRoot = Join-Path $run 'rejected'
$rejectLinks = [IO.Directory]::CreateDirectory((Join-Path $run 'unused-links')).FullName
Invoke-IsolatedInstall $bad $rejectRoot $rejectLinks 'changed-archive' 'reject'
$occupied = Join-Path $rejectRoot ('surumler\' + $new.commit)
Assert-InstallEvidence (-not (Test-Path -LiteralPath $occupied)) 'A changed ZIP was installed.'
$sentinel = Join-Path ([IO.Directory]::CreateDirectory($occupied).FullName) 'owned.txt'
[IO.File]::WriteAllText($sentinel, 'unrelated')
Invoke-IsolatedInstall $new.directory $rejectRoot $rejectLinks 'occupied' 'reject'
Assert-InstallEvidence ([IO.File]::ReadAllText($sentinel) -ceq 'unrelated' -and
    @(Get-ChildItem -LiteralPath $occupied -Force).Count -eq 1 -and
    @(Get-ChildItem -LiteralPath $rejectLinks -Force).Count -eq 0) 'Occupied version or shortcut folder changed.'

# A valid shortcut to a different version must not be repointed, even if its name matches.
$collision = Get-WorkshopLink $rejectLinks $new
[IO.File]::Copy($oldLink, $collision)
Invoke-IsolatedInstall $new.directory $root $rejectLinks 'occupied-link' 'preserve'
Assert-InstallEvidence ((Get-FileHash -LiteralPath $collision -Algorithm SHA256).Hash -eq $oldLinkHash) 'Unrelated shortcut replaced.'

# Alter only a private installation, keeping the real pair of tested versions usable.
$damaged = Join-Path $run 'damaged'
$otherLinks = [IO.Directory]::CreateDirectory((Join-Path $run 'other-links')).FullName
Invoke-IsolatedInstall $new.directory $damaged $otherLinks 'fresh-copy' 'ok'
$privateApp = Confirm-WorkshopFiles $new $damaged
$member = Join-Path $privateApp 'Sartoria\agent-harness\cli_anything\sartoria\marker.py'
$content = [IO.File]::ReadAllBytes($member)
$content[0] = $content[0] -bxor 1
[IO.File]::WriteAllBytes($member, $content)
$changedHash = (Get-FileHash -LiteralPath $member -Algorithm SHA256).Hash
Invoke-IsolatedInstall $new.directory $damaged $otherLinks 'changed-install' 'reject'
Assert-InstallEvidence ((Get-FileHash -LiteralPath $member -Algorithm SHA256).Hash -eq $changedHash) 'Modified install silently overwritten.'

$null = Confirm-WorkshopFiles $old $root
$null = Confirm-WorkshopFiles $new $root
Confirm-WorkshopLink $oldLink $previousStudio
Confirm-WorkshopLink $linkPath $studio
Assert-InstallEvidence ((Get-FileHash -LiteralPath $oldLink -Algorithm SHA256).Hash -eq $oldLinkHash) 'Previous shortcut changed.'
foreach ($kit in @($old, $new)) {
    Assert-InstallEvidence ((Get-FileHash -LiteralPath $kit.archive -Algorithm SHA256).Hash -eq $kit.hash -and
        (Get-FileHash -LiteralPath (Join-Path $kit.directory 'kit.json') -Algorithm SHA256).Hash -eq $kit.manifestHash) 'Source kit changed.'
}
$summary = [ordered]@{
    status='PASS'; scope='local-only'; commit=$new.commit; sha256=$new.hash; files=$new.entries.Count
    studio=$studio; previousCommit=$old.commit; previousStudio=$previousStudio; shortcut=$linkPath; cases=$cases
    appLaunched=$false; signatureVerified=$false; productionApproved=$false; physicalOutput=$false
}
$summary | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $run 'result.json') -Encoding UTF8
Write-Output ($summary | ConvertTo-Json -Depth 3 -Compress)

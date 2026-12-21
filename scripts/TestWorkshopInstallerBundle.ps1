# Read-only packaging test. Installation and shortcut behavior have a separate acceptance test.
[CmdletBinding()]
param(
    [string]$KitDirectory = (Join-Path $PSScriptRoot '..\work\windows-41dfeda12ca3-a5fccb'),
    [string]$BundlePath
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Assert-Bundle([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function Read-EntryText($Entry) {
    $reader = [IO.StreamReader]::new($Entry.Open(), [Text.UTF8Encoding]::new($false, $true))
    try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
}

function Get-EntryHash($Entry) {
    $stream = $Entry.Open()
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose(); $stream.Dispose() }
}

function Get-ProfileBlobText([string]$Commit) {
    $git = [Diagnostics.ProcessStartInfo]::new()
    $git.FileName = 'git'
    $git.WorkingDirectory = $PSScriptRoot
    $git.Arguments = "cat-file blob ${Commit}:docs/audit-2026-10-31/DEVICE_PROFILE_TEMPLATE.json"
    $git.UseShellExecute = $false
    $git.RedirectStandardOutput = $true
    $git.StandardOutputEncoding = [Text.UTF8Encoding]::new($false, $true)
    $git.CreateNoWindow = $true
    $process = [Diagnostics.Process]::Start($git)
    try {
        $source = $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        Assert-Bundle ($process.ExitCode -eq 0) "Missing device profile template at kit commit $Commit."
        return $source
    } finally { $process.Dispose() }
}

$kitRoot = (Get-Item -LiteralPath $KitDirectory).FullName
if (-not $BundlePath) { $BundlePath = Join-Path $kitRoot 'KalipAtolyesi-Kurulum.zip' }
$zip = [IO.Compression.ZipFile]::OpenRead((Get-Item -LiteralPath $BundlePath).FullName)
try {
    $archiveName = 'KalipAtolyesi-YEREL.zip'
    $expected = @('Kur.cmd', 'InstallWorkshop.ps1', 'kit.json', $archiveName)
    $actual = @($zip.Entries | ForEach-Object { $_.FullName })
    Assert-Bundle ($actual.Count -eq $expected.Count) 'Unexpected number of installer ZIP entries.'
    foreach ($name in $expected) {
        Assert-Bundle ($actual -ccontains $name) "Missing root-level installer member $name"
    }

    $kit = Get-Content -LiteralPath (Join-Path $kitRoot 'kit.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $meta = Read-EntryText $zip.GetEntry('kit.json') | ConvertFrom-Json
    $fields = @($meta.psobject.Properties.Name)
    Assert-Bundle ($fields.Count -eq 3 -and $fields -ccontains 'scope' -and $fields -ccontains 'commit' -and
        $fields -ccontains 'sha256') 'Packaged kit.json must contain exactly scope, commit and sha256.'
    Assert-Bundle ($meta.scope -ceq 'local-only' -and $meta.scope -ceq $kit.scope -and
        $meta.commit -cmatch '^[0-9a-f]{40}$' -and $meta.commit -ceq $kit.commit) 'Local kit identity differs.'
    $realHash = (Get-FileHash -LiteralPath (Join-Path $kitRoot $archiveName) -Algorithm SHA256).Hash
    Assert-Bundle ($realHash -eq $kit.sha256 -and $meta.sha256 -eq $realHash -and
        (Get-EntryHash $zip.GetEntry($archiveName)) -eq $realHash) 'Packaged archive digest differs from the local source.'
    $portable = [IO.Compression.ZipFile]::OpenRead((Join-Path $kitRoot $archiveName))
    try {
        $profileName = 'Plotter-profili.json'
        foreach ($member in @("KalipAtolyesi/$profileName", 'KalipAtolyesi/OKU.txt')) {
            $entries = @($portable.Entries | Where-Object { $_.FullName -ieq $member })
            Assert-Bundle ($entries.Count -eq 1 -and $entries[0].FullName -ceq $member) "Expected one portable ZIP member $member."
        }
        $profile = $portable.GetEntry("KalipAtolyesi/$profileName")
        $profileText = Read-EntryText $profile
        $expectedText = Get-ProfileBlobText $kit.commit
        Assert-Bundle ([string]::Equals(($profileText -replace '\r\n', "`n"), ($expectedText -replace '\r\n', "`n"),
            [StringComparison]::Ordinal)) 'Portable plotter profile differs from the template at the kit commit.'
        $profileData = $profileText | ConvertFrom-Json
        Assert-Bundle ($profileData.physicalSendEnabled -is [bool] -and -not $profileData.physicalSendEnabled) 'The template must keep physical sending disabled.'
        $guide = Read-EntryText $portable.GetEntry('KalipAtolyesi/OKU.txt')
        Assert-Bundle ($guide.Contains($profileName)) "OKU.txt must name the included $profileName."
    } finally { $portable.Dispose() }
    $scriptHash = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'InstallWorkshop.ps1') -Algorithm SHA256).Hash
    Assert-Bundle ((Get-EntryHash $zip.GetEntry('InstallWorkshop.ps1')) -eq $scriptHash) 'Bundled installer differs from source.'

    $cmd = Read-EntryText $zip.GetEntry('Kur.cmd')
    Assert-Bundle ($cmd -notmatch '(?i)executionpolicy|bypass|runas|elevat|start-process|encodedcommand') 'Unexpected policy override or elevation in launcher.'
    $lines = @($cmd -split '\r?\n' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    # Keep the allowlist exact. A bare pwsh.exe would search the extracted folder before PATH.
    $sequence = @(
        '@echo off'
        'setlocal EnableExtensions DisableDelayedExpansion'
        'set "errorlevel="'
        'set "workshopShell="'
        'if defined ProgramW6432 if "%ProgramW6432:~1,2%"==":\" if exist "%ProgramW6432%\PowerShell\7\pwsh.exe" set workshopShell="%ProgramW6432%\PowerShell\7\pwsh.exe"'
        'if not defined workshopShell if defined ProgramFiles if "%ProgramFiles:~1,2%"==":\" if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" set workshopShell="%ProgramFiles%\PowerShell\7\pwsh.exe"'
    )
    if ($lines.Count -gt $sequence.Count -and $lines[$sequence.Count] -cmatch '^if not defined workshopShell if exist "(?<shell>[a-zA-Z]:\\[^"%!&|<>^*?]+\\pwsh\.exe)" set workshopShell="\k<shell>"$') {
        $shell = $Matches.shell
        $trusted = [Environment]::GetFolderPath('ProgramFiles') + '\'
        Assert-Bundle ($shell.StartsWith($trusted,[StringComparison]::OrdinalIgnoreCase) -and
            [IO.Path]::GetFullPath($shell) -ceq $shell -and [IO.File]::Exists($shell) -and
            [Diagnostics.FileVersionInfo]::GetVersionInfo($shell).ProductMajorPart -eq 7) 'Expected an installed PowerShell 7 fallback under Program Files.'
        $sequence += $lines[$sequence.Count]
    }
    $sequence += @(
        'if defined workshopShell goto install'
        'echo PowerShell 7 eksik. PowerShell 7 paketini standart konuma kurun ve Kur.cmd ile tekrar deneyin.'
        'pause'
        'exit /b 2'
        ':install'
        '%workshopShell% -NoLogo -NoProfile -File "%~dp0InstallWorkshop.ps1" -KitDirectory "%~dp0." -OpenStudio'
        'set "rc=%errorlevel%"'
        'if not "%rc%"=="0" pause'
        'exit /b %rc%'
    )
    Assert-Bundle (($lines -join "`n") -ceq ($sequence -join "`n")) 'Unexpected launcher search order, command or exit handling.'
    Write-Output "PASS installer bundle ($($meta.commit), SHA256 $realHash)"
} finally { $zip.Dispose() }

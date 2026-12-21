# Run with Windows PowerShell 7 against a locally built workshop installer ZIP.
# Only Kur.cmd runs. Its installer invocation is observed by a harmless probe.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$BundlePath)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (!$IsWindows -or $PSVersionTable.PSVersion.Major -ne 7) { throw 'Run this acceptance with PowerShell 7 on Windows.' }

function Read-BundleMember($Archive, [string]$Name) {
    $members = @($Archive.Entries | Where-Object FullName -CEQ $Name)
    if ($members.Count -ne 1) { throw "Expected exactly one $Name" }
    $reader = [IO.StreamReader]::new($members[0].Open(), [Text.UTF8Encoding]::new($false, $true))
    try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
}

function Invoke-Launcher([string]$ProgramRoot) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = Join-Path ([Environment]::SystemDirectory) 'cmd.exe'
    $start.Arguments = '/d /c Kur.cmd'
    $start.WorkingDirectory = $run
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.RedirectStandardInput = $true
    foreach ($key in 'ProgramFiles','ProgramFiles(x86)','ProgramW6432') { $start.Environment[$key] = $ProgramRoot }
    $start.Environment['PATH'] = [Environment]::SystemDirectory
    $start.Environment['POWERSHELL_TELEMETRY_OPTOUT'] = '1'
    $proc = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $proc.StandardOutput.ReadToEndAsync()
        $stderr = $proc.StandardError.ReadToEndAsync()
        $proc.StandardInput.Close()
        if (!$proc.WaitForExit(15000)) { $proc.Kill($true); throw 'Kur.cmd did not return within 15 seconds.' }
        return [pscustomobject]@{ code=$proc.ExitCode; message=$stdout.Result + $stderr.Result }
    } finally { $proc.Dispose() }
}

function Test-Case([string]$Name, [scriptblock]$Body) {
    try { & $Body; Write-Output "PASS $Name" }
    catch { $failures.Add($Name); Write-Output "FAIL $Name - $($_.Exception.Message)" }
}

function Get-Rejection([scriptblock]$Action) {
    try { $null = & $Action } catch { return $_.Exception.Message }
    throw 'The absent dependency was accepted.'
}

$zip = [IO.Compression.ZipFile]::OpenRead((Get-Item -LiteralPath $BundlePath).FullName)
try {
    $cmd = Read-BundleMember $zip 'Kur.cmd'
    $installer = Read-BundleMember $zip 'InstallWorkshop.ps1'
    $kit = (Read-BundleMember $zip 'kit.json') | ConvertFrom-Json
    if ($kit.scope -cne 'local-only') { throw 'Expected a local-only workshop kit.' }
} finally { $zip.Dispose() }

$parent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$run = [IO.Directory]::CreateTempSubdirectory('workshop-check-').FullName
$junction = Join-Path $run 'Program Files\PowerShell\7'
$failures = [Collections.Generic.List[string]]::new()
try {
    # Simulate moving the ZIP off the build host, without renaming its real PowerShell.
    $absentBuildHost = Join-Path $run 'absent build host\pwsh.exe'
    $cmd = $cmd -replace '(?i)(?<=")[a-z]:\\[^"\r\n]*\\(?:pwsh|powershell)\.exe(?=")', $absentBuildHost
    [IO.File]::WriteAllText((Join-Path $run 'Kur.cmd'), $cmd, [Text.UTF8Encoding]::new($false))
    $probe = @'
param([Parameter(Mandatory)][string]$KitDirectory, [switch]$OpenStudio)
if ($PSVersionTable.PSVersion.Major -ne 7 -or !$OpenStudio -or
    (Get-Item -LiteralPath $KitDirectory).FullName -ne $PSScriptRoot) { exit 29 }
[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'invoked.txt'), 'local installer arguments verified')
'@
    [IO.File]::WriteAllText((Join-Path $run 'InstallWorkshop.ps1'), $probe)
    $marker = Join-Path $run 'invoked.txt'
    $pf = Join-Path $run 'Program Files'
    $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $junction))
    $null = New-Item -ItemType Junction -Path $junction -Target $PSHOME
    Test-Case 'alternate-local-ps7' {
        $call = Invoke-Launcher $pf
        if ($call.code -ne 0 -or ![IO.File]::Exists($marker)) {
            throw "Alternate installed PowerShell 7 did not invoke this kit (exit $($call.code))."
        }
    }
    [IO.File]::Delete($marker)
    [IO.Directory]::Delete($junction)
    Test-Case 'missing-ps7-guidance' {
        $call = Invoke-Launcher $pf
        $msg = $call.message
        if ($call.code -eq 0 -or [IO.File]::Exists($marker) -or $msg -notmatch 'PowerShell\s*7' -or
            $msg -notmatch 'bulunamad|eksik|gerekli|yok' -or $msg -notmatch 'açın|acin|kullan|kurun|yükleyin|yukleyin|başvur|basvur|çalıştır|calistir') {
            throw "Missing actionable Turkish PowerShell 7 diagnosis (exit $($call.code)): $($msg.Trim())"
        }
    }
    Test-Case 'offline-launcher' {
        $commands = @($cmd -split '\r?\n' | Where-Object { $_ -notmatch '^\s*@?(?:echo|rem)\b' })
        if (($commands -join "`n") -match '\b(?:curl|wget|winget|choco|bitsadmin|Invoke-WebRequest|Invoke-RestMethod|Start-BitsTransfer)\b|https?://') {
            throw 'The local launcher includes a download command.'
        }
    }

    # Call the packaged preflight functions without entering its installation/publishing body.
    $tokens = $null
    $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseInput($installer,[ref]$tokens,[ref]$errors)
    if ($errors.Count) { throw 'Bundled installer could not be parsed.' }
    foreach ($statement in $ast.EndBlock.Statements) {
        if ($statement -is [Management.Automation.Language.FunctionDefinitionAst]) {
            . ([scriptblock]::Create($statement.Extent.Text))
        }
    }
    $workspace = Join-Path $run 'Moved Workshop\Original Workspace'
    $app = Join-Path $run 'staged'
    $runtime = [IO.Directory]::CreateDirectory((Join-Path $app 'Sartoria\runtime')).FullName
    [IO.File]::WriteAllText((Join-Path $app 'COMMIT.txt'), $kit.commit)
    [IO.File]::WriteAllText((Join-Path $runtime 'workspace.txt'), $workspace)
    foreach ($name in 'python','dotnet') { [IO.File]::WriteAllText((Join-Path $runtime "$name.txt"), (Join-Path $PSHOME 'pwsh.exe')) }
    Test-Case 'missing-workspace-guidance' {
        $msg = Get-Rejection { Confirm-WorkshopRuntime $app $kit.commit }
        if (!$msg.Contains($workspace,[StringComparison]::OrdinalIgnoreCase) -or
            $msg -notmatch 'çalışma (?:alan|klasör|dizin)|atölye (?:klasör|dizin)|workspace' -or
            $msg -notmatch 'geri|yeniden|taşı|getir|kontrol edin|kullanın|doğrulayın') {
            throw "Missing workspace location or recovery instruction: $msg"
        }
    }
    Test-Case 'missing-book-guidance' {
        $book = Join-Path $run 'Reference Archive\Volume B\Pattern Reading.pdf'
        $msg = Get-Rejection { Confirm-WorkshopInput $book ('0' * 64) @{} -Book }
        if (!$msg.Contains($book,[StringComparison]::OrdinalIgnoreCase) -or $msg -notmatch 'kitap|PDF' -or
            $msg -notmatch 'geri|yeniden|çevrimdışı|eşitle|getir|kontrol edin|doğrulayın') {
            throw "Missing registered book location or recovery instruction: $msg"
        }
    }
} finally {
    if ([IO.Path]::GetDirectoryName($run) -ne $parent.TrimEnd('\') -or
        [IO.Path]::GetFileName($run) -notlike 'workshop-check-*') { throw 'Unexpected temporary directory.' }
    if ([IO.Directory]::Exists($junction)) { [IO.Directory]::Delete($junction) }
    Remove-Item -LiteralPath $run -Recurse -Force
}
if ($failures.Count) { throw "$($failures.Count) acceptance failure(s): $($failures -join ', ')" }

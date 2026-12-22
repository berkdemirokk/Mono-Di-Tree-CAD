# Run only the saved CAD → new output journey in an isolated STA process.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$StudioFolder,
    [Parameter(Mandatory)][string]$Photo,
    [Parameter(Mandatory)][string]$ReportDirectory
)
$ErrorActionPreference = 'Stop'
$exe = Join-Path (Resolve-Path -LiteralPath $StudioFolder) 'TekstilCAD.Studio.exe'
$source = (Get-Item -LiteralPath $Photo).FullName
$sha = (Get-FileHash -LiteralPath $source).Hash
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../work'))
$dir = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ReportDirectory))
if (!$dir.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase) -or (Test-Path -LiteralPath $dir)) {
    throw 'Seçilen rapor klasörü bu checkout içindeki work altında yeni bir klasör olmalı.'
}
for ($parent = [IO.DirectoryInfo]::new($dir); $null -ne $parent; $parent = $parent.Parent) {
    if ($parent.Exists -and ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Yönlendirilmiş rapor yolu.' }
}
[void][IO.Directory]::CreateDirectory($dir)
$fixture = Join-Path $dir ('fixture' + [IO.Path]::GetExtension($source))
[IO.File]::Copy($source, $fixture)
$report = Join-Path $dir 'accept.json'
$start = [Diagnostics.ProcessStartInfo]::new()
$start.FileName = $exe
$start.WorkingDirectory = Split-Path $exe
$start.Arguments = '--verify-photo-marker "' + $report + '"'
$start.UseShellExecute = $false
$start.CreateNoWindow = $true
$start.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
foreach ($key in @($start.EnvironmentVariables.Keys)) {
    if ($key -match '^(SARTORIA_|PYTHON|VIRTUAL_ENV$)') { $start.EnvironmentVariables.Remove($key) }
}
$start.EnvironmentVariables['SARTORIA_TEST_EDITED_OUTPUT_ONLY'] = '1'
$start.EnvironmentVariables['SARTORIA_TEST_PHOTO'] = $fixture
$start.EnvironmentVariables['SARTORIA_TEST_OUTPUT'] = Join-Path $dir 'jobs'
$process = [Diagnostics.Process]::Start($start)
try {
    if (!$process.WaitForExit(300000)) {
        $process.Kill($true)
        throw 'Düzeltilmiş çıktı kabulü zaman aşımına uğradı.'
    }
    $exitCode = $process.ExitCode
} finally { $process.Dispose() }
$result = Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json
if ($exitCode -ne 0 -or $result.ok -ne $true -or $result.productionApproved -ne $false -or
    ($result.checks -join ',') -cne 'project-directory-local-fallback,edited-cad-generates-separate-output,edited-reject-rebound-manifest,edited-recheck-selected-plt' -or
    (Get-FileHash -LiteralPath $source).Hash -ne $sha) {
    throw "Düzeltilmiş çıktı kabulü geçmedi. $report"
}
Write-Output "PASS $report"

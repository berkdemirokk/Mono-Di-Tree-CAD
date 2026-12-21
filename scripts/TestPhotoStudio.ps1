# Exercise a locally built Windows package with the registered 1080 mm trouser fixture.
# The verification process uses its own output and settings. It never starts the interactive desktop.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$StudioFolder,
    [Parameter(Mandatory)][string]$Photo,
    [Parameter(Mandatory)][string]$ReportDirectory,
    [string]$ReferencePhoto
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Assert-StudioEvidence([bool]$Condition, [string]$Problem) {
    if (-not $Condition) { throw $Problem }
}

function Read-StudioJson([string]$Path) {
    Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

$root = Split-Path -Path $PSScriptRoot -Parent
$work = [IO.Path]::GetFullPath((Join-Path $root 'work'))
$install = (Get-Item -LiteralPath $StudioFolder).FullName
$source = (Get-Item -LiteralPath $Photo).FullName
$exe = Join-Path $install 'TekstilCAD.Studio.exe'
foreach ($file in @($exe, $source, (Join-Path $install 'Sartoria\runtime\workspace.txt'),
                   (Join-Path $install 'Sartoria\runtime\python.txt'))) {
    Assert-StudioEvidence ([IO.File]::Exists($file) -and (Get-Item -LiteralPath $file).Length -gt 0) "Missing packaged input $file"
}
$target = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ReportDirectory))
Assert-StudioEvidence ($target.StartsWith($work + '\', [StringComparison]::OrdinalIgnoreCase)) 'Choose a fresh report folder below this checkout work directory.'
for ($parent = [IO.DirectoryInfo]::new($target); $null -ne $parent; $parent = $parent.Parent) {
    if ($parent.Exists -and ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Linked verification directory $($parent.FullName)"
    }
}
$target = [IO.Directory]::CreateDirectory($target).FullName
Assert-StudioEvidence (@(Get-ChildItem -LiteralPath $target -Force).Count -eq 0) 'The report directory must be empty.'
$report = Join-Path $target 'accept.json'
$jobs = [IO.Directory]::CreateDirectory((Join-Path $target 'jobs')).FullName
$fixture = Join-Path $target ('fixture' + [IO.Path]::GetExtension($source))
[IO.File]::Copy($source, $fixture, $false)
$photoHash = (Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash

# Do not mutate the caller's environment or point the child at a development harness.
$start = [Diagnostics.ProcessStartInfo]::new()
$start.FileName = $exe
$start.WorkingDirectory = $install
$start.Arguments = '--verify-photo-marker "' + $report + '"'
$start.UseShellExecute = $false
$start.CreateNoWindow = $true
$start.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
foreach ($key in @($start.EnvironmentVariables.Keys)) {
    if ($key -match '^(SARTORIA_|PYTHON|VIRTUAL_ENV$)') { $start.EnvironmentVariables.Remove($key) }
}
$start.EnvironmentVariables['SARTORIA_TEST_PHOTO'] = $fixture
$start.EnvironmentVariables['SARTORIA_TEST_OUTPUT'] = $jobs
if ($ReferencePhoto) {
    $start.EnvironmentVariables['SARTORIA_TEST_REFERENCE'] = (Resolve-Path -LiteralPath $ReferencePhoto).Path
}
$process = [Diagnostics.Process]::Start($start)
try {
    if (-not $process.WaitForExit(900000)) {
        if ($PSVersionTable.PSVersion.Major -ge 7) { $process.Kill($true) } else { $process.Kill() }
        throw "Packaged photo verification timed out. See $target"
    }
    $exitCode = $process.ExitCode
} finally { $process.Dispose() }

Assert-StudioEvidence ([IO.File]::Exists($report)) "Missing verification report (exit $exitCode) in $target"
$result = Read-StudioJson $report
if ($exitCode -ne 0 -or $result.ok -ne $true -or $result.productionApproved -ne $false) {
    throw "Packaged verification failed. Inspect $report"
}
foreach ($check in @(
    'project-directory-local-fallback', 'replaced-series-review-blocked-originals-restored',
    'reenter-marker-after-cad-36', 'reenter-series-after-cad-38', 'reenter-series-after-cad-36',
    'packaged-photo-default-startup', 'studio-photo-marker-entry', 'photo-size-length-width-sets',
    'mobile-proof-and-full-scale-labels-in-both-themes', 'new-job-preview-export-actions',
    'cancel-tcad-preserves-document-and-marker-36', 'ctrl-s-protects-review-36',
    'open-generated-tcad-in-studio', 'changed-input-clears-result', 'empty-length-not-reused',
    'cancel-tcad-preserves-document-and-marker-38', 'ctrl-s-protects-review-38',
    'series-select-preview-and-open-each-size', 'series-invalid-extra-no-output',
    'missing-photo-no-stale-actions', 'failed-job-no-stale-actions'
)) {
    Assert-StudioEvidence ($result.checks -ccontains $check) "Missing verification step $check"
}
if ($ReferencePhoto) {
    Assert-StudioEvidence ($result.checks -ccontains 'registered-blouse-opens-editable-cut-and-net') 'Missing registered blouse verification.'
}
$fields = $result.resultFields
Assert-StudioEvidence ($fields.photo -eq $fixture -and $fields.size -eq '36' -and $fields.lengthMm -eq '1080' -and
    $fields.widthMm -eq '1500' -and $fields.sets -eq '1') 'Unexpected fixture or desktop measurements.'
foreach ($name in 'emptyScreenshot','screenshot','darkScreenshot','compactScreenshot','seriesScreenshot','errorScreenshot') {
    $image = Get-Item -LiteralPath $result.$name
    Assert-StudioEvidence ($image.DirectoryName -eq $target -and $image.Extension -eq '.png' -and $image.Length -gt 0) "Invalid $name"
}
foreach ($folder in $result.folder, $result.seriesFolder) {
    Assert-StudioEvidence ((Get-Item -LiteralPath $folder).Parent.FullName -eq $jobs) 'Job not in isolated output directory.'
}
$series = Read-StudioJson (Join-Path $result.seriesFolder 'series.json')
Assert-StudioEvidence (($series.sizes -join ',') -eq '36,38' -and $series.productionApproved -eq $false -and
    $series.deviceSent -eq $false) 'Wrong size list or unsafe series result.'
foreach ($job in @(
    @{ path=$result.folder; size=36; ids=$result.loadedPieceIds; mobile=$result.mobileSha256 }
    @{ path=(Join-Path $result.seriesFolder 'EUR-36'); size=36; ids=$result.series36PieceIds; mobile=$result.series36MobileSha256 }
    @{ path=(Join-Path $result.seriesFolder 'EUR-38'); size=38; ids=$result.series38PieceIds; mobile=$result.series38MobileSha256 }
)) {
    $marker = Read-StudioJson (Join-Path $job.path 'marker.json')
    Assert-StudioEvidence ($marker.photoSha256 -eq $photoHash -and $marker.status -ceq 'paper_review' -and
        $marker.size -eq $job.size -and $marker.templates -eq 3 -and $marker.quantity -eq 5 -and
        $marker.productionApproved -eq $false -and $marker.deviceSent -eq $false -and $marker.physicalFit -eq $false -and
        $job.ids.Count -eq 17) "Unexpected marker or CAD inventory in $($job.path)"
    $mobileHash = (Get-FileHash -LiteralPath (Join-Path $job.path 'telefon.pdf') -Algorithm SHA256).Hash
    Assert-StudioEvidence ($mobileHash -eq $marker.mobileSha256 -and $mobileHash -eq $job.mobile) "Mobile proof mismatch in $($job.path)"
}
Assert-StudioEvidence ((Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash -eq $photoHash) 'The input photograph changed.'
$summary = [ordered]@{
    status='PASS'; executable=$exe; sha256=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
    report=$report; checks=$result.checks.Count; sizes=$series.sizes; jobs=3
    interactiveLaunch=$false; physicalOutput=$false; productionApproved=$false
}
$summary | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'result.json') -Encoding UTF8
Write-Output ($summary | ConvertTo-Json -Compress)

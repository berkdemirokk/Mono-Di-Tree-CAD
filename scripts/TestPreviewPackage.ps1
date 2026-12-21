# Run only on local packages that were just built in this checkout, never on downloaded archives.
[CmdletBinding()]
param([string]$PackageDirectory = 'work/packages')
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$base = [IO.Path]::GetFullPath((Join-Path $root $PackageDirectory))
if (!$base.StartsWith((Join-Path $root 'work\'), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use the package directory inside this checkout work folder.'
}
$head = git -C $root rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0 -or $head -notmatch '^[0-9a-f]{40}$') { throw 'Cannot resolve release commit.' }
$short = $head.Substring(0,12)
$version = ([xml](Get-Content -Raw -LiteralPath (Join-Path $root 'src/TekstilCAD.Desktop/TekstilCAD.Desktop.csproj'))).Project.PropertyGroup.Version | Where-Object { $_ } | Select-Object -First 1
if ($version -notmatch '^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$') { throw 'Unknown application version.' }
$manifest = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $base "TekstilCAD-$version-manifest-$short.json") | ConvertFrom-Json
if ($manifest.commit -cne $head -or $manifest.version -cne $version -or $manifest.target -cne 'win-x64' -or
    $manifest.selfContained -ne $true -or $manifest.archives.Count -ne 2) { throw 'Unexpected release metadata.' }
$files = @{}
foreach ($kind in @('source','Windows-x64')) {
    $name = "TekstilCAD-$version-$kind-$short.zip"
    $record = @($manifest.archives | Where-Object { $_.name -ceq $name })
    $files[$kind] = Join-Path $base $name
    if ($record.Count -ne 1 -or (Get-FileHash -LiteralPath $files[$kind] -Algorithm SHA256).Hash -ne $record[0].sha256) {
        throw "Archive does not match the release record: $name"
    }
}
$verified = & (Join-Path $PSScriptRoot 'VerifyArchive.ps1') -SourceArchive $files.source -RuntimeArchive $files['Windows-x64'] -ExpectedVersion $version
# git archive records its complete commit in the ZIP comment.
$sourceZip = [IO.Compression.ZipFile]::OpenRead($files.source)
try {
    if ($sourceZip.Comment -cne $head) { throw 'Source archive does not belong to this commit.' }
} finally { $sourceZip.Dispose() }
$run = Join-Path $root ('work\zip-' + [Guid]::NewGuid().ToString('N').Substring(0,10))
$null = New-Item -ItemType Directory -Path $run
$install = Join-Path $run 'app'
[IO.Compression.ZipFile]::ExtractToDirectory($files['Windows-x64'], $install)
foreach ($name in $verified.runtime.members.Keys) {
    $path = Join-Path $install $name
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $verified.runtime.members[$name]) {
        throw "Extracted content mismatch: $name"
    }
}
$commitLines = @(Get-Content -LiteralPath (Join-Path $install 'OKUBENI.txt') -Encoding UTF8 | Where-Object { $_ -clike 'Kaynak commit:*' })
if ($commitLines.Count -ne 1 -or $commitLines[0] -cne "Kaynak commit: $short") {
    throw 'The Windows application identifies a different source commit.'
}
# Short fresh paths matter for the Windows hard-link tests. Use the application's own runtime.
$report = Join-Path $run 'report.json'
$exe = Join-Path $install 'TekstilCAD.Studio.exe'
$process = Start-Process -FilePath $exe -ArgumentList '--verify', ('"' + $report + '"') -WorkingDirectory $install -WindowStyle Hidden -PassThru
$null = $process.Handle
if (!$process.WaitForExit(15 * 60 * 1000)) { $process.Kill(); throw 'Packaged application verification timed out.' }
$result = Get-Content -LiteralPath $report -Encoding UTF8 -Raw | ConvertFrom-Json
if ($process.ExitCode -ne 0 -or $result.status -cne 'PASS' -or $result.checks.Count -eq 0) {
    throw "Packaged checks failed: $report $($result.failure)"
}
$summary = [ordered]@{commit=$head;version=$version;archive=$files['Windows-x64'];status=$result.status;
    checkedFiles=$verified.runtime.members.Count;checks=$result.checks.Count;culture=$result.culture;
    report=$report;manualAcceptance=$false;physicalOutput=$false}
$summary | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'result.json') -Encoding UTF8
Write-Output ($summary | ConvertTo-Json -Compress)

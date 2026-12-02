[CmdletBinding()]
param(
    # Defaults to work\packages inside this checkout; work\ is ignored by Git.
    [string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
# Windows uses '\'; the platform separator keeps the containment checks meaningful elsewhere.
$separator = [string][IO.Path]::DirectorySeparatorChar
if (!$OutputDirectory) { $OutputDirectory = Join-Path $root 'work\packages' }
# Resolve a relative path against the PowerShell location, not the process directory.
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$destination = [IO.Path]::GetFullPath($destination)
$allowedOutputs = 'C:\Users\pc\Documents\Codex\2026-10-31\a-2\outputs'
if ($destination -ne $allowedOutputs -and !$destination.StartsWith($root + $separator, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Package destination must be the designated outputs folder or a project subfolder.'
}
# Writes the given entries (archive name -> source file path or byte array) in name order with a fixed time.
function Write-PackageZip([string]$Path, [Collections.IDictionary]$Entries, [DateTimeOffset]$Time) {
    $stream = [IO.File]::Open($Path,[IO.FileMode]::CreateNew)
    try {
        $zip = [IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Create,$true)
        try {
            # Ordinal order keeps the member order independent of the runner's culture.
            [string[]]$names = @($Entries.Keys)
            [Array]::Sort($names,[StringComparer]::Ordinal)
            foreach ($name in $names) {
                $entry = $zip.CreateEntry($name,[IO.Compression.CompressionLevel]::Optimal)
                $entry.LastWriteTime = $Time
                $content = $Entries[$name]
                $outputStream = $entry.Open()
                try {
                    if ($content -is [byte[]]) { $outputStream.Write($content,0,$content.Length) }
                    else {
                        $inputStream = [IO.File]::OpenRead($content)
                        try { $inputStream.CopyTo($outputStream) } finally { $inputStream.Dispose() }
                    }
                } finally { $outputStream.Dispose() }
            }
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }
}
Push-Location $root
try {
    $changes = @(& git status --porcelain)
    if ($LASTEXITCODE -ne 0) { throw 'Git status failed.' }
    if ($changes.Count -gt 0) { throw 'Commit all source changes before packaging; archives must match HEAD.' }
    $commit = (& git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'A committed source checkpoint is required.' }
    $stamp = (& git show -s --format=%cI HEAD).Trim()
    $shortCommit = $commit.Substring(0,12)
    # The product version shown in file names and OKUBENI.txt is the one the release tag is checked against.
    [xml]$project = Get-Content -LiteralPath (Join-Path $root 'src\TekstilCAD.Desktop\TekstilCAD.Desktop.csproj') -Raw -Encoding UTF8
    $versionNode = $project.SelectSingleNode('/Project/PropertyGroup/Version')
    $productVersion = if ($versionNode) { $versionNode.InnerText.Trim() } else { '' }
    if ($productVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$') { throw "Project version is missing or not a plain version: '$productVersion'" }
    $tracked = @(& git ls-tree -r --name-only HEAD)
    $forbidden = '(^|/)(\.tools|bin|obj|work|artifacts|\.git|node_modules|\.cache)(/|$)|(^|/)\.env($|\.)|\.(pfx|p12|pem|key|user|suo)$'
    if ($tracked | Where-Object { $_ -match $forbidden }) { throw 'Tracked source contains excluded build, cache or credential files.' }
    [IO.Directory]::CreateDirectory($destination) | Out-Null
    $prefix = "TekstilCAD-$productVersion"
    $sourceZip = Join-Path $destination "$prefix-source-$shortCommit.zip"
    $runtimeZip = Join-Path $destination "$prefix-Windows-x64-$shortCommit.zip"
    $symbolsZip = Join-Path $destination "$prefix-symbols-$shortCommit.zip"
    $manifestPath = Join-Path $destination "$prefix-manifest-$shortCommit.json"
    foreach ($target in @($sourceZip,$runtimeZip,$symbolsZip,$manifestPath)) { if (Test-Path -LiteralPath $target) { throw "Output already exists: $target" } }
    & git archive --format=zip --output=$sourceZip HEAD
    if ($LASTEXITCODE -ne 0) { throw 'git archive failed.' }
    $sdk = Join-Path $root '.tools\dotnet\dotnet.exe'
    if (!(Test-Path -LiteralPath $sdk)) { $sdk = 'dotnet' }
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    # Always publish from this checkout. Reusing an arbitrary directory could
    # otherwise label binaries from a different revision as this Git commit.
    $PublishedDirectory = Join-Path $root ('work\package-' + [Guid]::NewGuid().ToString('N'))
    & $sdk publish (Join-Path $root 'src\TekstilCAD.Desktop\TekstilCAD.Desktop.csproj') -c Release -r win-x64 --self-contained true -p:PublishSingleFile=false -o $PublishedDirectory --nologo
    if ($LASTEXITCODE -ne 0) { throw 'Self-contained publish failed. Source archive retained for inspection.' }
    $changesAfterPublish = @(& git status --porcelain)
    if ($LASTEXITCODE -ne 0 -or $changesAfterPublish.Count -gt 0 -or (& git rev-parse HEAD).Trim() -ne $commit) {
        throw 'Source changed during publish; package provenance cannot be established. Source archive retained for inspection.'
    }
    $PublishedDirectory = [IO.Path]::GetFullPath($PublishedDirectory)
    if (!$PublishedDirectory.StartsWith($root + $separator,[StringComparison]::OrdinalIgnoreCase)) { throw 'Published files must be inside project workspace.' }
    foreach ($required in @('TekstilCAD.Studio.exe','coreclr.dll','hostfxr.dll','PresentationFramework.dll')) {
        if (!(Test-Path -LiteralPath (Join-Path $PublishedDirectory $required))) { throw "Self-contained output is missing $required" }
    }
    # Debug symbols go to their own archive; the runtime archive carries only what runs plus OKUBENI.txt.
    $runtimeEntries = [ordered]@{}
    $symbolEntries = [ordered]@{}
    foreach ($file in (Get-ChildItem -LiteralPath $PublishedDirectory -File -Recurse | Sort-Object FullName)) {
        if (($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Publish contains linked files.' }
        # Path.GetRelativePath is unavailable in Windows PowerShell 5.1.
        if (!$file.FullName.StartsWith($PublishedDirectory + $separator,[StringComparison]::OrdinalIgnoreCase)) { throw 'Publish file is outside the publish directory.' }
        $name = $file.FullName.Substring($PublishedDirectory.Length + 1).Replace('\','/')
        if ($name.EndsWith('.pdb',[StringComparison]::OrdinalIgnoreCase)) { $symbolEntries[$name] = $file.FullName }
        else { $runtimeEntries[$name] = $file.FullName }
    }
    if ($symbolEntries.Count -eq 0) { throw 'Publish produced no debug symbols (.pdb).' }
    if ($runtimeEntries.Contains('OKUBENI.txt')) { throw 'Publish output already contains OKUBENI.txt.' }
    # The template is UTF-8 text; the copy in the ZIP gets Windows line endings and a byte order mark for Notepad.
    $readmeTemplate = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'runtime-README.tr.txt'), (New-Object Text.UTF8Encoding($false)))
    $readme = $readmeTemplate.Replace('{{VERSION}}',$productVersion).Replace('{{COMMIT}}',$shortCommit)
    if ($readme.Contains('{{')) { throw 'OKUBENI.txt template has an unfilled placeholder.' }
    $readme = (($readme.TrimEnd() -split "`r?`n") -join "`r`n") + "`r`n"
    $runtimeEntries['OKUBENI.txt'] = [byte[]]((New-Object Text.UTF8Encoding($true)).GetPreamble() + (New-Object Text.UTF8Encoding($false)).GetBytes($readme))
    Add-Type -AssemblyName System.IO.Compression
    $fixedTime = [DateTimeOffset]::Parse($stamp)
    if ($fixedTime.Year -lt 1980 -or $fixedTime.Year -gt 2107) { $fixedTime = [DateTimeOffset]::new(2000,1,1,0,0,0,[TimeSpan]::Zero) }
    Write-PackageZip $runtimeZip $runtimeEntries $fixedTime
    Write-PackageZip $symbolsZip $symbolEntries $fixedTime
    $verification = & (Join-Path $PSScriptRoot 'VerifyArchive.ps1') -SourceArchive $sourceZip -RuntimeArchive $runtimeZip -SymbolsArchive $symbolsZip -ExpectedVersion $productVersion
    $archives = @()
    foreach ($archive in @($sourceZip,$runtimeZip,$symbolsZip)) {
        $archives += [ordered]@{ name=[IO.Path]::GetFileName($archive); sha256=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash }
    }
    $manifest = [ordered]@{
        version = $productVersion; commit = $commit; commitTime = $stamp; target = 'win-x64'; selfContained = $true
        dataLocation = '%LOCALAPPDATA%\TekstilCAD\Studio'; note = 'Application data is separate from source and installation. Physical machine compatibility is unverified.'
        archives = $archives
        verification = $verification
    }
    # Set-Content -Encoding utf8 adds a byte order mark under Windows PowerShell 5.1; write without one.
    [IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
    Write-Output $sourceZip
    Write-Output $runtimeZip
    Write-Output $symbolsZip
    Write-Output $manifestPath
} finally { Pop-Location }

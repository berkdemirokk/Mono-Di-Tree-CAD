[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SourceArchive,
    [string]$RuntimeArchive,
    # Required with RuntimeArchive: the debug symbols (.pdb) kept out of the runtime archive.
    [string]$SymbolsArchive,
    # When given, OKUBENI.txt must name this product version.
    [string]$ExpectedVersion,
    [switch]$BuildExtractedSource
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$root = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$requiredSource = @('TekstilCAD.slnx','global.json','AGENTS.md','src/TekstilCAD.Core/TekstilCAD.Core.csproj','src/TekstilCAD.Desktop/TekstilCAD.Desktop.csproj','src/TekstilCAD.FileFormats/TekstilCAD.FileFormats.csproj','src/TekstilCAD.Grading/TekstilCAD.Grading.csproj','src/TekstilCAD.Nesting/TekstilCAD.Nesting.csproj','src/TekstilCAD.Patterns/TekstilCAD.Patterns.csproj','src/TekstilCAD.Patterns/CLIPPER2-LICENSE.txt','src/TekstilCAD.Patterns/THIRD_PARTY_NOTICES.txt','src/TekstilCAD.MachineGateway/TekstilCAD.MachineGateway.csproj','src/TekstilCAD.Licensing/TekstilCAD.Licensing.csproj','tests/TekstilCAD.Tests/TekstilCAD.Tests.csproj')
function Test-Zip([string]$Path, [string[]]$Required, [bool]$IsSource) {
    $zip = [IO.Compression.ZipFile]::OpenRead([IO.Path]::GetFullPath($Path))
    try {
        $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        $hashes = [ordered]@{}
        foreach ($entry in $zip.Entries) {
            $name = $entry.FullName.Replace('\','/')
            if ($name.StartsWith('/') -or $name.Contains(':') -or ($name.Split('/') -contains '..') -or !$names.Add($name)) { throw "Unsafe or duplicated ZIP entry: $name" }
            if ($IsSource -and $name -match '(^|/)(\.tools|bin|obj|work|artifacts|\.git|node_modules|\.cache)(/|$)|(^|/)\.env($|\.)|\.(pfx|p12|pem|key|user|suo)$') { throw "Excluded source entry: $name" }
            if ($name.EndsWith('/')) { continue }
            # SHA256.HashData and Convert.ToHexString are unavailable in Windows PowerShell 5.1.
            $data = $entry.Open(); $sha = [Security.Cryptography.SHA256]::Create()
            try { $hashes[$name] = [BitConverter]::ToString($sha.ComputeHash($data)).Replace('-','') }
            finally { $sha.Dispose(); $data.Dispose() }
        }
        foreach ($item in $Required) { if (!$names.Contains($item)) { throw "Required archive member missing: $item" } }
        return [ordered]@{ archive=[IO.Path]::GetFileName($Path); files=$hashes.Count; members=$hashes }
    } finally { $zip.Dispose() }
}
$result = [ordered]@{ source=(Test-Zip $SourceArchive $requiredSource $true); cleanBuild='not requested' }
function Read-ZipText([string]$Path, [string]$Member) {
    $zip = [IO.Compression.ZipFile]::OpenRead([IO.Path]::GetFullPath($Path))
    try {
        $entry = $zip.GetEntry($Member)
        if (!$entry) { throw "Required archive member missing: $Member" }
        $reader = New-Object IO.StreamReader($entry.Open(), (New-Object Text.UTF8Encoding($false)), $true)
        try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
    } finally { $zip.Dispose() }
}
if ($SymbolsArchive -and !$RuntimeArchive) { throw 'SymbolsArchive is checked together with RuntimeArchive.' }
if ($RuntimeArchive) {
    if (!$SymbolsArchive) { throw 'RuntimeArchive requires SymbolsArchive: debug symbols ship in their own archive.' }
    $result.runtime = Test-Zip $RuntimeArchive @('TekstilCAD.Studio.exe','coreclr.dll','hostfxr.dll','PresentationFramework.dll','Clipper2Lib.dll','CLIPPER2-LICENSE.txt','THIRD_PARTY_NOTICES.txt','OKUBENI.txt') $false
    $result.symbols = Test-Zip $SymbolsArchive @('TekstilCAD.Studio.pdb') $false
    foreach ($name in @($result.runtime.members.Keys)) {
        if ($name.EndsWith('.pdb',[StringComparison]::OrdinalIgnoreCase)) { throw "Runtime archive must not contain debug symbols: $name" }
    }
    foreach ($name in @($result.symbols.members.Keys)) {
        if (!$name.EndsWith('.pdb',[StringComparison]::OrdinalIgnoreCase)) { throw "Symbols archive may contain only .pdb files: $name" }
        # Every symbol file belongs to a binary that ships in the runtime archive.
        $stem = $name.Substring(0, $name.Length - 4)
        if (!$result.runtime.members.Contains("$stem.dll") -and !$result.runtime.members.Contains("$stem.exe")) { throw "Symbols without a matching runtime binary: $name" }
    }
    # The Turkish notice must be filled in, link-free and state the essentials. Turkish letters are
    # written as code points: Windows PowerShell 5.1 reads a script without a byte order mark as ANSI.
    $dotless = [string][char]0x0131; $uUmlaut = [string][char]0x00FC
    $readme = Read-ZipText $RuntimeArchive 'OKUBENI.txt'
    if ($readme.Contains('{{')) { throw 'OKUBENI.txt has an unfilled placeholder.' }
    if ($readme -match '(?i)https?:|www\.') { throw 'OKUBENI.txt must not contain links.' }
    foreach ($phrase in @('TekstilCAD.Studio.exe',"imzas${dotless}z",'SmartScreen',"Kal${dotless}plar${dotless}m",'%LOCALAPPDATA%\TekstilCAD\Studio')) {
        if (!$readme.Contains($phrase)) { throw "OKUBENI.txt does not mention: $phrase" }
    }
    if ($ExpectedVersion -and !$readme.Contains("S${uUmlaut}r${uUmlaut}m $ExpectedVersion ")) { throw "OKUBENI.txt does not name version $ExpectedVersion." }
    # Published notices must be the same files reviewed in the source archive.
    foreach ($notice in @('CLIPPER2-LICENSE.txt','THIRD_PARTY_NOTICES.txt')) {
        if ($result.runtime.members[$notice] -ne $result.source.members["src/TekstilCAD.Patterns/$notice"]) {
            throw "Runtime license notice differs from source archive: $notice"
        }
    }
}
if ($BuildExtractedSource) {
    $extraction = Join-Path $root ('work\archive-check-' + [Guid]::NewGuid().ToString('N'))
    [IO.Compression.ZipFile]::ExtractToDirectory([IO.Path]::GetFullPath($SourceArchive),$extraction)
    $sdk = Join-Path $root '.tools\dotnet\dotnet.exe'
    if (!(Test-Path -LiteralPath $sdk)) { $sdk = 'dotnet' }
    & $sdk build (Join-Path $extraction 'TekstilCAD.slnx') -c Release --nologo | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Extracted source build failed.' }
    & $sdk test (Join-Path $extraction 'tests\TekstilCAD.Tests\TekstilCAD.Tests.csproj') -c Release --no-build --nologo | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Extracted source tests failed.' }
    $result.cleanBuild = 'build and tests passed'
    $result.extractedTo = $extraction
}
return $result

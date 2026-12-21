# Local-only kit. This does not package study photos, source books or machine data.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Push-Location -LiteralPath $root
try {
    $tool = 'tools/cli-anything-sartoria'
    $head = (& git rev-parse HEAD).Trim()
    function Assert-PhotoBuildSource {
        $pending = @(& git status --porcelain --untracked-files=normal)
        if ($LASTEXITCODE -ne 0 -or $pending.Count -ne 0 -or (& git rev-parse HEAD).Trim() -ne $head) {
            throw 'Commit changes before creating a local kit. The build needs an unchanged source revision.'
        }
    }
    Assert-PhotoBuildSource
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    $configuration = @{}
    foreach ($key in 'workspace','python','dotnet') {
        $configFile = Join-Path $root "$tool/runtime/$key.txt"
        $value = [IO.File]::ReadAllText($configFile).Trim()
        if (![IO.Path]::IsPathFullyQualified($value) -or !(Test-Path -LiteralPath $value)) {
            throw "Missing local dependency in $key.txt"
        }
        $configuration[$key] = $value
    }
    $sdk = $configuration.dotnet
    if (!(Test-Path -LiteralPath (Join-Path $configuration.workspace 'tools/kalip_atolye/duzfoto/fotokalip.py'))) {
        throw 'Local pattern engine missing.'
    }
    $kit = Join-Path $root ('work/windows-' + $head.Substring(0,12) + '-' + [guid]::NewGuid().ToString('N').Substring(0,6))
    $app = Join-Path $kit 'KalipAtolyesi'
    $cli = Join-Path $app 'Sartoria'
    $runtime = Join-Path $cli 'runtime'
    $null = New-Item -ItemType Directory -Path $runtime
    & $sdk publish src/TekstilCAD.Desktop/TekstilCAD.Desktop.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=false -p:TekstilCADIsolatedPreview=true -o $app --nologo
    if ($LASTEXITCODE) { throw 'Studio publish failed.' }
    & $sdk publish "$tool/backend/SartoriaBridge.csproj" -c Release -o "$runtime/dotnet-app" --nologo
    if ($LASTEXITCODE) { throw 'Bridge publish failed.' }
    $entries = @(& git ls-files -- "$tool/agent-harness" "$tool/cli-anything-sartoria.cmd")
    if ($LASTEXITCODE -ne 0 -or $entries.Count -lt 2) { throw 'CLI sources unavailable.' }
    foreach ($entry in $entries) {
        $target = Join-Path $cli $entry.Substring($tool.Length + 1)
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $target))
        Copy-Item -LiteralPath $entry -Destination $target
    }
    foreach ($key in $configuration.Keys) {
        [IO.File]::WriteAllText((Join-Path $runtime "$key.txt"),$configuration[$key],[Text.UTF8Encoding]::new($false))
    }
    # Only import pinned libraries from the prebuilt runtime. No general workspace copy.
    foreach ($name in 'python-site','pdf-site') {
        $base = (Resolve-Path -LiteralPath "$tool/runtime/$name").Path
        foreach ($file in Get-ChildItem -LiteralPath $base -Recurse -File) {
            $rel = [IO.Path]::GetRelativePath($base,$file.FullName)
            if ($rel -match '(^|[\\/])(__pycache__|bin)([\\/]|$)|\.(pyc|pyo|pdb)$') { continue }
            if ($rel -match '(^|[\\/])\.\.([\\/]|$)|\.(key|pem|cer|pfx|p12|env|user|docx|xlsx|jpg|jpeg|pdf|zip)$' -or
                $file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Unexpected runtime data in $rel" }
            $target = Join-Path $runtime "$name/$rel"
            [void][IO.Directory]::CreateDirectory((Split-Path -Parent $target))
            Copy-Item -LiteralPath $file.FullName -Destination $target
        }
    }
    foreach ($file in 'TekstilCAD.Studio.exe','PresentationFramework.dll','hostfxr.dll','coreclr.dll',
        'Sartoria/runtime/dotnet-app/SartoriaBridge.dll','Sartoria/agent-harness/cli_anything/sartoria/marker.py',
        'Sartoria/agent-harness/cli_anything/sartoria/skirt_fold.py',
        'Sartoria/agent-harness/cli_anything/sartoria/trouser_fold.py',
        'Sartoria/agent-harness/cli_anything/sartoria/trouser_assembly.py',
        'Sartoria/agent-harness/cli_anything/sartoria/final_cut.py',
        'Sartoria/agent-harness/cli_anything/sartoria/registered_blouse.py',
        'Sartoria/agent-harness/cli_anything/sartoria/registered_quality.py',
        'Sartoria/agent-harness/cli_anything/sartoria/marker_page.py',
        'Sartoria/agent-harness/cli_anything/sartoria/registered_marker.py',
        'Sartoria/agent-harness/cli_anything/sartoria/registered_dress_quality.py',
        'Sartoria/agent-harness/cli_anything/sartoria/registered_suit_quality.py',
        'Sartoria/runtime/python-site/click/__init__.py','Sartoria/runtime/pdf-site/pymupdf/__init__.py') {
        if (!(Test-Path -LiteralPath (Join-Path $app $file) -PathType Leaf)) { throw "Missing $file" }
    }
    Copy-Item -LiteralPath 'docs/ATOLYE-YEREL-KULLANIM.md' -Destination "$app/OKU.txt"
    Copy-Item -LiteralPath 'docs/audit-2026-10-31/DEVICE_PROFILE_TEMPLATE.json' -Destination "$app/Plotter-profili.json"
    [IO.File]::WriteAllText("$app/COMMIT.txt",$head)
    Assert-PhotoBuildSource
    $archive = Join-Path $kit 'KalipAtolyesi-YEREL.zip'
    [IO.Compression.ZipFile]::CreateFromDirectory($app,$archive,[IO.Compression.CompressionLevel]::Fastest,$true)
    $zipHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
    [IO.File]::WriteAllText("$archive.sha256","$zipHash  KalipAtolyesi-YEREL.zip")
    [pscustomobject]@{studio=$app; commit=$head; archive=$archive; sha256=$zipHash; scope='local-only'} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $kit 'kit.json') -Encoding utf8
    & (Join-Path $PSScriptRoot 'NewWorkshopInstaller.ps1') -KitDirectory $kit | Out-Null
    Write-Output "KIT $kit"
} finally {
    Pop-Location
}

# Build the offline installer for an existing local workshop kit.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$KitDirectory)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$kit = (Get-Item -LiteralPath $KitDirectory).FullName
$source = Join-Path $kit 'KalipAtolyesi-YEREL.zip'
$installer = Join-Path $PSScriptRoot 'InstallWorkshop.ps1'
$bundle = Join-Path $kit 'KalipAtolyesi-Kurulum.zip'
$manifest = Get-Content -LiteralPath (Join-Path $kit 'kit.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.scope -cne 'local-only' -or $manifest.commit -cnotmatch '^[a-f0-9]{40}$' -or
    (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne $manifest.sha256) {
    throw 'The local kit and its recorded revision or digest do not match.'
}

function Write-ZipText($Archive, [string]$Name, [string]$Value) {
    $entry = $Archive.CreateEntry($Name)
    $writer = [IO.StreamWriter]::new($entry.Open(), [Text.UTF8Encoding]::new($false))
    try { $writer.Write($Value) } finally { $writer.Dispose() }
}
# Use the same installed PowerShell that supports the local workshop. Do not change its execution policy.
$hostExe = (Get-Process -Id $PID).Path
if ([IO.Path]::GetFileName($hostExe) -notin 'pwsh.exe','powershell.exe' -or
    $hostExe -notmatch '^[A-Za-z]:\\[\x20-\x7E]+$' -or $hostExe -match '[%!"]') {
    throw 'Build with a local Windows PowerShell console executable with an ASCII path.'
}
$launcher = @('@echo off','setlocal', ('"' + $hostExe + '" -NoLogo -NoProfile -File "%~dp0InstallWorkshop.ps1" -KitDirectory "%~dp0." -OpenStudio'),
    'set "rc=%errorlevel%"','if not "%rc%"=="0" pause','exit /b %rc%','') -join ([string][char]13 + [char]10)
$verify = Join-Path $PSScriptRoot 'TestWorkshopInstallerBundle.ps1'
if (-not [IO.File]::Exists($bundle)) {
    $temp = Join-Path $kit ('installer-' + [guid]::NewGuid().ToString('N') + '.zip')
    $stream = [IO.File]::Open($temp, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        $zip = [IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Create,$true)
        try {
            Write-ZipText $zip 'Kur.cmd' $launcher
            Write-ZipText $zip 'kit.json' ([ordered]@{scope='local-only'; commit=$manifest.commit; sha256=$manifest.sha256} | ConvertTo-Json -Compress)
            foreach ($file in $source,$installer) {
                $null = [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip,$file,[IO.Path]::GetFileName($file),
                    [IO.Compression.CompressionLevel]::NoCompression)
            }
        } finally { $zip.Dispose() }
        $stream.Dispose()
        & $verify -KitDirectory $kit -BundlePath $temp | Out-Null
        [IO.File]::Move($temp,$bundle)
    } finally {
        $stream.Dispose()
        if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}
& $verify -KitDirectory $kit -BundlePath $bundle | Out-Null
$bundleHash = (Get-FileHash -LiteralPath $bundle -Algorithm SHA256).Hash
$receipt = [ordered]@{scope='local-only'; commit=$manifest.commit; payloadSha256=$manifest.sha256; bundleSha256=$bundleHash} | ConvertTo-Json -Compress
$receiptFile = Join-Path $kit 'kurulum.json'
if ([IO.File]::Exists($receiptFile)) {
    if ([IO.File]::ReadAllText($receiptFile) -cne $receipt) { throw 'The existing installer receipt differs.' }
} else {
    $tempReceipt = Join-Path $kit ('receipt-' + [guid]::NewGuid().ToString('N') + '.json')
    try {
        [IO.File]::WriteAllText($tempReceipt,$receipt)
        [IO.File]::Move($tempReceipt,$receiptFile)
    } finally {
        if ([IO.File]::Exists($tempReceipt)) { [IO.File]::Delete($tempReceipt) }
    }
}
[pscustomobject]@{bundle=$bundle; commit=$manifest.commit; sha256=$bundleHash}

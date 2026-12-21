# Yerel ve imzasız atölye paketi. ZIP özeti, yayıncı imzasının yerini tutmaz.
# Yalnız güvendiğiniz bir kaynaktan aldığınız arşiv ve kit.json ile çalıştırın.
# Açıkça InstallRoot verildiğinde ProgramsDirectory belirtilmezse kısayol oluşturulmaz.
[CmdletBinding()]
param(
    [string]$KitDirectory = $PSScriptRoot,
    [string]$InstallRoot,
    [string]$ProgramsDirectory,
    [switch]$OpenStudio
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Assert-WorkshopPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path) -or $Path -match '^[\\/]{2}|^[^\\/]+::|^[A-Za-z]:[^\\/]') {
        throw "Yerel disk yolu gerekli. $Path"
    }
    $full = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path))
    if ($full -notmatch '^[A-Za-z]:\\' -or $full.Substring(3).Contains(':') -or
        [IO.DriveInfo]::new($full.Substring(0,3)).DriveType -notin @('Fixed','Removable')) {
        throw "Yalnız yerel disk kullanılabilir. $full"
    }
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
    # Reject link and junction ancestors, including a dangling final link.
    for ($part = $full; $part; $part = [IO.Path]::GetDirectoryName($part)) {
        try { $attributes = [IO.File]::GetAttributes($part) }
        catch [IO.DirectoryNotFoundException], [IO.FileNotFoundException] { continue }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Bağlantılı yol kullanılamaz. $part" }
    }
    return $full
}

function Get-WorkshopDigest([IO.Stream]$Stream) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($Stream)).Replace('-', '') }
    finally { $sha.Dispose() }
}

function Get-WorkshopIndex([IO.Compression.ZipArchive]$Zip) {
    $index = @{}
    foreach ($entry in $Zip.Entries) {
        $key = $entry.FullName.Replace('/','\')
        $mode = ($entry.ExternalAttributes -shr 16) -band 0xF000
        if (-not $key.StartsWith('KalipAtolyesi\', [StringComparison]::Ordinal) -or
            ($entry.ExternalAttributes -band [int][IO.FileAttributes]::ReparsePoint) -or
            $mode -notin @(0,0x4000,0x8000)) { throw "Geçersiz ZIP üyesi. $key" }
        $directory = $key.EndsWith('\')
        if ($directory) { $key = $key.Substring(0, $key.Length-1) }
        foreach ($name in $key.Split('\')) {
            if (!$name -or $name -match '[<>:"|?*\x00-\x1f]|[. ]$|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
                throw "Güvensiz ZIP yolu. $key"
            }
        }
        if ($directory) { continue }
        if ($index.ContainsKey($key)) { throw "Yinelenen ZIP üyesi. $key" }
        $index[$key] = $entry
    }
    foreach ($required in 'COMMIT.txt','TekstilCAD.Studio.exe','TekstilCAD.Studio.dll','TekstilCAD.Studio.runtimeconfig.json',
        'PresentationFramework.dll','hostfxr.dll','coreclr.dll','Sartoria\runtime\dotnet-app\SartoriaBridge.dll',
        'Sartoria\agent-harness\cli_anything\sartoria\cli.py','Sartoria\agent-harness\cli_anything\sartoria\marker.py',
        'Sartoria\runtime\python-site\click\__init__.py','Sartoria\runtime\pdf-site\pymupdf\__init__.py',
        'Sartoria\runtime\workspace.txt','Sartoria\runtime\python.txt','Sartoria\runtime\dotnet.txt') {
        $key = "KalipAtolyesi\$required"
        if (!$index.ContainsKey($key) -or !$index[$key].Length) { throw "Paket dosyası eksik. $required" }
    }
    return $index
}

function Confirm-WorkshopRuntime([string]$App, [string]$Commit) {
    if ([IO.File]::ReadAllText((Join-Path $App 'COMMIT.txt')).Trim() -cne $Commit) {
        throw 'Paketin sürümü kit.json ile uyuşmuyor.'
    }
    foreach ($name in 'workspace','python','dotnet') {
        $path = [IO.File]::ReadAllText((Join-Path $App "Sartoria\runtime\$name.txt")).Trim()
        if ($path -notmatch '^[A-Za-z]:[\\/]') { throw "Yerel çalışma yolu hatalı. $name" }
        $path = Assert-WorkshopPath $path
        if ($name -eq 'workspace') {
            foreach ($file in 'tools\kalip_atolye\duzfoto\fotokalip.py','NEW_MODEL_BODY_STANDARD.json',
                'work\kalip-ustalik\foto-kaynak\baglar.json') {
                $source = Assert-WorkshopPath (Join-Path $path $file)
                if (![IO.File]::Exists($source)) { throw "Yerel atölye kaynağı bulunamadı. $file" }
            }
        } elseif (![IO.File]::Exists($path) -or [IO.FileInfo]::new($path).Length -eq 0) {
            throw "Bu bilgisayarda gerekli çalışma ortamı bulunamadı. $name"
        }
    }
}

function Confirm-WorkshopTree([string]$Directory, [hashtable]$Index, [string]$Commit) {
    $base = Assert-WorkshopPath $Directory
    $stack = [Collections.Generic.Stack[string]]::new()
    $stack.Push($base)
    $count = 0
    while ($stack.Count) {
        foreach ($path in [IO.Directory]::EnumerateFileSystemEntries($stack.Pop())) {
            $attributes = [IO.File]::GetAttributes($path)
            if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Kurulumda bağlantılı dosya var. $path" }
            $key = $path.Substring($base.Length+1)
            if ($attributes -band [IO.FileAttributes]::Directory) {
                if ($key -ne 'KalipAtolyesi' -and !$key.StartsWith('KalipAtolyesi\')) {
                    throw "Sürüm klasörü başka bir çalışma içeriyor. $key"
                }
                $stack.Push($path)
                continue
            }
            if (!$Index.ContainsKey($key)) { throw "Sürüm klasöründe beklenmeyen dosya. $key" }
            $member = $Index[$key]
            $file = [IO.File]::OpenRead($path)
            try {
                if ($file.Length -ne $member.Length) { throw "Kurulu dosya uzunluğu değişmiş. $key" }
                $packed = $member.Open()
                try {
                    if ((Get-WorkshopDigest $file) -ne (Get-WorkshopDigest $packed)) {
                        throw "Kurulu dosya içeriği değişmiş. $key"
                    }
                } finally { $packed.Dispose() }
            } finally { $file.Dispose() }
            $count++
        }
    }
    if ($count -ne $Index.Count) { throw 'Sürüm klasörü eksik. Mevcut dosyalara dokunulmadı.' }
    Confirm-WorkshopRuntime (Join-Path $base 'KalipAtolyesi') $Commit
}

function Confirm-WorkshopLink($Shell, [string]$Destination, [string]$Exe) {
    $null = Assert-WorkshopPath $Destination
    $item = $Shell.CreateShortcut($Destination)
    try {
        if ($item.TargetPath -ne $Exe -or ![string]::IsNullOrEmpty($item.Arguments)) {
            throw "Başka bir kısayol aynı adı kullanıyor. Mevcut kısayol korundu. $Destination"
        }
    } finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($item) }
}

function Publish-WorkshopLink([string]$Destination, [string]$Exe) {
    $linkDirectory = [IO.Path]::GetDirectoryName($Destination)
    [void][IO.Directory]::CreateDirectory($linkDirectory)
    $null = Assert-WorkshopPath $Destination
    $linkPath = Join-Path $linkDirectory ([guid]::NewGuid().ToString('N') + '.lnk')
    $shell = New-Object -ComObject WScript.Shell
    try {
        if ([IO.File]::Exists($Destination)) {
            Confirm-WorkshopLink $shell $Destination $Exe
            return
        }
        $item = $shell.CreateShortcut($linkPath)
        try {
            $item.TargetPath = $Exe
            $item.WorkingDirectory = [IO.Path]::GetDirectoryName($Exe)
            $item.IconLocation = "$Exe,0"
            $item.Description = 'Kalıp Atölyesi · Yerel numune çalışması'
            $item.Save()
        } finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($item) }
        # File.Move never replaces a link created concurrently.
        try { [IO.File]::Move($linkPath, $Destination) }
        catch [IO.IOException] {
            if (![IO.File]::Exists($Destination)) { throw }
            Confirm-WorkshopLink $shell $Destination $Exe
        }
    } finally {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
        if ([IO.File]::Exists($linkPath)) { [IO.File]::Delete($linkPath) }
    }
}

if (!$PSBoundParameters.ContainsKey('InstallRoot')) {
    $local = [Environment]::GetFolderPath('LocalApplicationData')
    if (!$local) { throw 'Kullanıcının yerel uygulama dizini bulunamadı.' }
    $InstallRoot = Join-Path $local 'MonoDiTree\KalipAtolyesi'
    if (!$PSBoundParameters.ContainsKey('ProgramsDirectory')) {
        $ProgramsDirectory = [Environment]::GetFolderPath('Programs')
        if (!$ProgramsDirectory) { throw 'Başlat menüsü dizini bulunamadı.' }
    }
}
$kit = Assert-WorkshopPath $KitDirectory
$root = Assert-WorkshopPath $InstallRoot
$manifest = Assert-WorkshopPath (Join-Path $kit 'kit.json')
$archive = Assert-WorkshopPath (Join-Path $kit 'KalipAtolyesi-YEREL.zip')
$record = [IO.File]::ReadAllText($manifest) | ConvertFrom-Json
if ($record.scope -cne 'local-only' -or $record.commit -isnot [string] -or
    $record.commit -cnotmatch '^[0-9a-f]{40}\z' -or $record.sha256 -isnot [string] -or
    $record.sha256 -notmatch '^[a-f0-9]{64}\z') { throw 'Geçersiz yerel paket kaydı.' }
$commit = $record.commit
$versions = Assert-WorkshopPath (Join-Path $root 'surumler')
$version = Assert-WorkshopPath (Join-Path $versions $commit)
$studio = Join-Path $version 'KalipAtolyesi'
$exe = Join-Path $studio 'TekstilCAD.Studio.exe'
$link = $null
if ($ProgramsDirectory) {
    $programs = Assert-WorkshopPath $ProgramsDirectory
    if ($programs -eq $versions -or $programs.StartsWith($versions + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Kısayol klasörü sürüm dizini dışında olmalı.'
    }
    $link = Assert-WorkshopPath (Join-Path $programs ('Kalıp Atölyesi ' + $commit.Substring(0,12) + '.lnk'))
}

# Keep the exact, digest-checked ZIP open through verification and publication.
$stream = [IO.File]::OpenRead($archive)
$installed = $false
try {
    $hash = Get-WorkshopDigest $stream
    if ($hash -ne $record.sha256) { throw 'Arşivin SHA-256 özeti kit.json ile uyuşmuyor.' }
    $stream.Position = 0
    $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read, $true)
    try {
        $index = Get-WorkshopIndex $zip
        if ([IO.Directory]::Exists($version)) {
            Confirm-WorkshopTree $version $index $commit
        } else {
            if ([IO.File]::Exists($version)) { throw 'Sürüm yolunda başka bir dosya var.' }
            [void][IO.Directory]::CreateDirectory($versions)
            $null = Assert-WorkshopPath $versions
            $stage = Join-Path $versions ('.new-' + [guid]::NewGuid().ToString('N'))
            [void][IO.Directory]::CreateDirectory($stage)
            try {
                foreach ($key in $index.Keys) {
                    $dest = [IO.Path]::GetFullPath([IO.Path]::Combine($stage, $key))
                    if (!$dest.StartsWith($stage + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Arşiv yolu geçersiz.' }
                    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
                    [IO.Compression.ZipFileExtensions]::ExtractToFile($index[$key], $dest, $false)
                }
                Confirm-WorkshopTree $stage $index $commit
                # Publish on the same volume only when every file and dependency is intact.
                $null = Assert-WorkshopPath $version
                try {
                    [IO.Directory]::Move($stage, $version)
                    $installed = $true
                } catch [IO.IOException] {
                    # A concurrent install may have published first. Verify its complete tree.
                    if (![IO.Directory]::Exists($version)) { throw }
                    Confirm-WorkshopTree $version $index $commit
                }
            } finally {
                if (!$installed -and [IO.Directory]::Exists($stage)) {
                    $safe = Assert-WorkshopPath $stage
                    if ([IO.Path]::GetDirectoryName($safe) -eq $versions -and
                        [IO.Path]::GetFileName($safe) -cmatch '^\.new-[a-f0-9]{32}\z') {
                        [IO.Directory]::Delete($safe, $true)
                    }
                }
            }
        }
    } finally { $zip.Dispose() }
} finally { $stream.Dispose() }
if ($link) { Publish-WorkshopLink $link $exe }
if ($OpenStudio) {
    $null = Assert-WorkshopPath $exe
    Start-Process -FilePath $exe -WorkingDirectory $studio -WindowStyle Normal
}
[pscustomobject]@{
    status='PASS'; scope='local-only'; commit=$commit; sha256=$hash; files=$index.Count
    installed=$installed; studio=$studio; executable=$exe; shortcut=$link
    signatureVerified=$false; productionApproved=$false
} | ConvertTo-Json -Compress

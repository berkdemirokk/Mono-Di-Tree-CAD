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

function Assert-WorkshopPath([string]$Path, [switch]$HydratedBook) {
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
        if ($HydratedBook -and ([int]$attributes -band 0x441000)) {
            throw "Kayıtlı kitap bu bilgisayarda hazır değil. PDF'yi çevrimdışı kullanılabilir duruma getirin. $full"
        }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) {
            if ($HydratedBook -and !(Get-Item -LiteralPath $part -Force).LinkType) { continue }
            throw "Bağlantılı yol kullanılamaz. $part"
        }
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

# Read only, no execution of Python or configuration from the selected workspace.
# External PDFs may be hydrated cloud files. Only immutable, digest-bound book
# entries are eligible. Never allow an offline fetch, symlink or junction.
function Confirm-WorkshopInput {
    param([string]$Path, [string]$Expected, [hashtable]$Seen, [switch]$Registry, [switch]$Book)
    $component = if ($Book) { 'Kayıtlı kitap (PDF)' } elseif ($Registry) { 'Atölye kaynak dizini (JSON)' } else { 'Yerel atölye kaynağı' }
    if ($Expected -notmatch '^[0-9a-f]{64}\z' -or $Path -notmatch '^[A-Za-z]:[\\/]') {
        throw "$component için kaynak kaydı geçersiz. Kayıtlı yolu ve dosya özetini kontrol edin. $Path"
    }
    $full = [IO.Path]::GetFullPath($Path)
    if (!$Registry -and $Seen.ContainsKey($full)) {
        if ($Seen[$full] -ne $Expected) { throw "$component için kaynak özetleri uyuşmuyor. Kayıtları kontrol edin. $full" }
        return
    }
    $full = Assert-WorkshopPath $full -HydratedBook:$Book
    if (![IO.File]::Exists($full)) { throw "$component eksik. Özgün dosyayı şu konuma geri getirin. $full" }
    $stream = [IO.File]::OpenRead($full)
    try {
        if ((Get-WorkshopDigest $stream) -ne $Expected) { throw "$component değişmiş. Bu sürüme ait özgün dosyayı geri getirin. $full" }
        $Seen[$full] = $Expected
        if ($Registry) {
            # Parse the exact bytes just checked before using any registered path.
            $stream.Position = 0
            $reader = [IO.StreamReader]::new($stream)
            try { return ($reader.ReadToEnd() | ConvertFrom-Json) }
            finally { $reader.Dispose() }
        }
    } finally { $stream.Dispose() }
}

function Confirm-WorkshopPhotoSources([string]$Workspace) {
    # fotokalip.sources('duzetek' / 'olcupantolon') -> altgirdi.bind -> ciz.bind
    # with band=False and motion=False, plus the two G.VISION model assets.
    $seen = @{}
    $work = Join-Path $Workspace 'work\kalip-ustalik'
    $photo = Confirm-WorkshopInput (Join-Path $work 'duzfoto-kaynak\kanit.json') 'f3042cf3485920b739d7dc214a602a483c90259e3214d4dfb9d4a2095df4a2b0' $seen -Registry
    $lower = Confirm-WorkshopInput (Join-Path $work 'alt-yay-kaynak\kanit.json') '3ca2a7d0768bd349f38c885944f96324bf73022e919a3a60f7c4125f347f33a0' $seen -Registry
    $pins = @{
        'work\kalip-ustalik\duzfoto-denetim\altgeri.py'='1f027378597a67c1189e13843dc95ce166efcbe68e03c0632902efbc31ac04fb'
        'work\kalip-ustalik\alt-yay-denetim\altoku.py'='f7c24a9c0acaa1300b613c66655858affb551e0d608ce530346161ad8673b2d6'
        'work\kalip-ustalik\birlesik-denetim\birlesikoku.py'='3e5de32b2b953358c437bcc624238185ebb55d1be9891fd7a98759e36d3b7e50'
        'tools\kalip_atolye\altyay\pantolon_yay.py'='ac16221cf958d522962bd0631f94f76b2693c32c2f59ba10e5c7f98b74bfa7d1'
        # For 'etek', altgirdi.emit delegates to ciz.emit and atolye.draw.
        # The EUR 36 and 38 study receipts bind these drawing and A4 sources.
        'tools\kalip_atolye\etek.py'='33e0b73bbaaebb9eff9c73e0bf3e91a75dd995ebf77a2da4575ff696f9111c94'
        'tools\kalip_atolye\pay.py'='0d7d46455b9a04d5b3720876bb1806d3e151419358322097006625b322c755a7'
        'tools\kalip_atolye\atolye.py'='98b27753441bf0d9995a313b098fabce208fc88334d3fcf57dd03a999114d93a'
        'tools\kalip_atolye\cizim.py'='10fc54c3a3ded70f0a3f7214ef8e4ee992f7c32a71c9d0e164df8ddcbb583bc3'
        'tools\kalip_atolye\pafta.py'='2d4e7f1c50ae42dc8dbb8fa99cb1c7c58dccc73fa4788dcc1496c50bc7a793b7'
        'tools\kalip_atolye\duzfoto\klospafta.py'='866a1ad4b397ba97e98afbd49446735b57df51ffc2967d44fbd820f563b7fd22'
        'tools\kalip_atolye\kollua4.py'='3cd54a37aca5e9340e00fe041355d1d1acf0fa741ae2da0565255b95ef146249'
        'tools\kalip_atolye\mansetpafta.py'='b1009fea8bea5c6289177ea2e8907ac9cbf9f246c8ae127597b52213e16ae5d7'
        'tools\kalip_atolye\dengekart.py'='7656dc0e6da8e3cf6eedbb549f2a5a443778dbc27fd42bbd498435bfcab063d5'
        'tools\kalip_atolye\dengeprova.py'='b95c4b361f49ed7b7e7604c922f048a20b14a726af618e514e2a67d8bbb6d586'
        'work\kalip-ustalik\foto\vision\labels.json'='d661f0ddf759709aa2cfd601d31b74223528678de027abc6c58cba70c721feda'
        'work\kalip-ustalik\foto\vision\vision_model_quantized.onnx'='f1009cfce0eedd409f601e8351eedab72e8529641105eee6517821a9a634a2f4'
    }
    foreach ($item in $pins.GetEnumerator()) {
        Confirm-WorkshopInput (Join-Path $Workspace $item.Key) $item.Value $seen
    }
    foreach ($row in ($lower.policies + $lower.local)) {
        Confirm-WorkshopInput (Join-Path $Workspace $row.path) $row.sha256 $seen
    }
    foreach ($row in $lower.evidence) {
        Confirm-WorkshopInput (Join-Path $lower.evidenceBase $row.path) $row.sha256 $seen
    }
    foreach ($row in $lower.books) {
        Confirm-WorkshopInput $row.pdf $row.sha256 $seen -Book
    }
    foreach ($property in $photo.records.PSObject.Properties) {
        Confirm-WorkshopInput $property.Value.path $property.Value.sha256 $seen
    }
    foreach ($property in $photo.books.PSObject.Properties) {
        Confirm-WorkshopInput $property.Value.sourcePdf $property.Value.pdfSha256 $seen -Book
    }
    foreach ($required in 'duzetek.py','olcupantolon.py','pantolon.py','atolye.py','gorsel.py',
        'duzfoto\fotokalip.py','duzfoto\FotoKalip.cs','duzfoto\siluel.py','duzfoto\paca.py','duzfoto\fotokart.py',
        'altyay\altgirdi.py','altyay\etek_yay.py','altyay\TekCizimAlt.cs','altyay\katalog.json',
        'birlesik\ciz.py','birlesik\katalog.json','yaymotor\yayplan.py') {
        $path = Assert-WorkshopPath (Join-Path $Workspace "tools\kalip_atolye\$required")
        if (![IO.File]::Exists($path) -or [IO.FileInfo]::new($path).Length -eq 0) {
            throw "Yerel atölye bileşeni eksik veya boş. Özgün dosyayı geri getirin. $path"
        }
    }
    foreach ($required in 'manset-denetim\denetle.py','yay-denetim\yayoku.py','foto-kaynak\baglar.json') {
        $path = Assert-WorkshopPath (Join-Path $work $required)
        if (![IO.File]::Exists($path) -or [IO.FileInfo]::new($path).Length -eq 0) {
            throw "Yerel atölye kaynağı eksik veya boş. Özgün dosyayı geri getirin. $path"
        }
    }
}

function Confirm-WorkshopRuntime([string]$App, [string]$Commit) {
    if ([IO.File]::ReadAllText((Join-Path $App 'COMMIT.txt')).Trim() -cne $Commit) {
        throw 'Paketin sürümü kit.json ile uyuşmuyor.'
    }
    foreach ($name in 'workspace','python','dotnet') {
        $recordPath = Join-Path $App "Sartoria\runtime\$name.txt"
        $path = [IO.File]::ReadAllText($recordPath).Trim()
        if ($path -notmatch '^[A-Za-z]:[\\/]') { throw "Yerel çalışma yolu hatalı. Atölye paketini kontrol edin. $recordPath" }
        $path = Assert-WorkshopPath $path
        if ($name -eq 'workspace') {
            if (![IO.Directory]::Exists($path)) {
                throw "Atölye çalışma alanı bulunamadı. Özgün klasörü bu konuma geri getirin veya kurulu atölye bilgisayarını kullanın. $path"
            }
            Confirm-WorkshopPhotoSources $path
        } elseif (![IO.File]::Exists($path) -or [IO.FileInfo]::new($path).Length -eq 0) {
            throw "Atölye için gerekli $name çalışma ortamı bulunamadı. Kurulumu ve beklenen yolu kontrol edin. $path"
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

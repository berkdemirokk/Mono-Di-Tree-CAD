# Exercise a locally built Windows package with the registered 1080 mm trouser fixture.
# The verification process uses its own output and settings. It never starts the interactive desktop.
[CmdletBinding(DefaultParameterSetName='Workshop')]
param(
    [Parameter(Mandatory)][string]$StudioFolder,
    [Parameter(Mandatory,ParameterSetName='Workshop')][string]$Photo,
    [Parameter(ParameterSetName='Workshop')][switch]$EditedCadOnly,
    [Parameter(Mandatory,ParameterSetName='Circle')][string]$CirclePhoto,
    [Parameter(Mandatory)][string]$ReportDirectory,
    [Parameter(ParameterSetName='Workshop')][string]$ReferencePhoto,
    [Parameter(ParameterSetName='Workshop')][string]$DressPhoto,
    [Parameter(ParameterSetName='Workshop')][string]$SuitPhoto
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Assert-StudioEvidence([bool]$Condition, [string]$Problem) {
    if (-not $Condition) { throw $Problem }
}

function Read-StudioJson([string]$Path) {
    Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Assert-StudioFinalCut($Marker, [string]$Folder) {
    $path = Join-Path $Folder 'kalip.json'
    $sha = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    $source = Read-StudioJson $path
    $row = $Marker.quality.checks | Where-Object { $_.id -ceq 'allowance' }
    $e = $row.evidence
    Assert-StudioEvidence ($null -ne $e.PSObject.Properties['finalCut']) "No final CUT evidence in $Folder"
    $final = $e.finalCut
    $eps = $final.arithmeticEpsilonMm
    $ids = switch -CaseSensitive ($Marker.model) {
        'duzetek' { 'D01','D02','D03' }
        'olcupantolon' { 'M01','M02','M03' }
        'etek' { 'E01','E02','E03' }
        default { throw "No final CUT acceptance for $($Marker.model)" }
    }
    Assert-StudioEvidence ($row.status -ceq 'pass' -and $source.kind -ceq $Marker.model -and
        $source.size -eq $Marker.size -and $source.units -ceq 'mm' -and
        $Marker.sources.'kalip.json' -eq $sha -and $final.sourceSha256 -eq $sha -and
        $final.productionApproved -is [bool] -and -not $final.productionApproved -and
        $final.physicalFitVerified -is [bool] -and -not $final.physicalFitVerified -and
        $eps -is [double] -and $eps -gt 0 -and $eps -le 1e-5 -and
        $final.model -ceq $Marker.model -and $final.size -eq $Marker.size -and
        $final.pieces.Count -eq $ids.Count -and $source.pieces.Count -eq $ids.Count) "Missing or unbound digital CUT proof in $Folder"
    if ($Marker.model -cne 'etek') {
        Assert-StudioEvidence ($e.waistbandFold.piece -ceq $ids[-1] -and $e.waistbandFold.physicalFitVerified -is [bool] -and
            -not $e.waistbandFold.physicalFitVerified) "Missing waistband fold proof in $Folder"
    }
    $total = 0
    foreach ($id in $ids) {
        $pieces = @($source.pieces | Where-Object { $_.id -ceq $id })
        $proofs = @($final.pieces | Where-Object { $_.piece -ceq $id })
        Assert-StudioEvidence ($pieces.Count -eq 1 -and $proofs.Count -eq 1) "Missing or duplicate $id CUT in $Folder"
        $p = $pieces[0]
        $proof = $proofs[0]
        $counts = @{ netSegments=$p.net.Count-1; cutSegments=$p.cut.Count-1; corners=$p.corners.Count; notches=$p.notches.Count }
        if ($Marker.model -ceq 'etek') {
            $wantedNotches = @{ E01=2; E02=3; E03=7 }
            $copies = @($Marker.layouts.pieces | Where-Object { $_.code -ceq $id })
            Assert-StudioEvidence ($p.notches.Count -eq $wantedNotches[$id] -and
                $copies.Count -eq $p.quantity -and $copies.Count -eq (1 + [int]($id -ceq 'E02'))) "Incorrect circle CUT copies or V count on $id"
            foreach ($copy in $copies) {
                Assert-StudioEvidence ($copy.notches -eq $p.notches.Count -and $copy.cut.Count -eq $p.cut.Count) "Incomplete placed $id CUT in $Folder"
            }
        }
        foreach ($key in $counts.Keys) {
            $n = $proof.$key
            Assert-StudioEvidence (($n -is [int] -or $n -is [long]) -and $n -gt 0 -and $n -eq $counts[$key]) "Wrong $id $key in $Folder"
        }
        $errorMm = $proof.maxResidualMm
        Assert-StudioEvidence (($errorMm -is [double] -or $errorMm -is [int] -or $errorMm -is [long]) -and
            $errorMm -ge 0 -and $errorMm -le $eps) "Final CUT mismatch for $id in $Folder"
        $total += $counts.netSegments
    }
    Assert-StudioEvidence ($e.rigidCopies -eq $Marker.quantity -and $e.normalChords -eq $total -and
        $e.measuredChords -eq $total -and $e.unresolvedChords -eq 0) "Incomplete CUT coverage in $Folder"
}

function Assert-StudioQuality($Quality, [bool]$IsSeries, [string]$Folder, [bool]$Registered = $false) {
    # These are the independent results expected for the packaged trouser fixture.
    # A review with missing records, a failed check, or invented physical approval must not pass.
    $sizeStatus = if ($IsSeries) { 'blocked' } else { 'not_run' }
    $expected = [ordered]@{
        design='blocked'; body='pass'; 'fabric-ease'='pass'; closure='blocked'
        'seams-notches'='blocked'; fold='pass'; allowance='pass'; 'all-sizes'=$sizeStatus
        inventory='pass'; labels='pass'; export='pass'; plotter='blocked'; fit='not_run'
    }
    Assert-StudioEvidence ($Quality.schema -eq 1 -and $Quality.productionApproved -is [bool] -and
        -not $Quality.productionApproved -and $Quality.checks -is [array] -and $Quality.checks.Count -eq 13) "Invalid quality report in $Folder"
    foreach ($id in $expected.Keys) {
        $rows = @($Quality.checks | Where-Object { $_.id -ceq $id })
        Assert-StudioEvidence ($rows.Count -eq 1) "Missing or duplicate quality check $id in $Folder"
        $row = $rows[0]
        $validStatus = $row.status -ceq $expected[$id]
        if ($Registered) {
            $validStatus = $row.status -cin @('pass','blocked','not_run')
            if ($id -cin @('body','inventory','export')) { $validStatus = $row.status -ceq 'pass' }
            if ($id -ceq 'allowance') { $validStatus = $row.status -ceq 'blocked' }
            if ($id -cin @('design','all-sizes','plotter','fit')) { $validStatus = $row.status -cin @('blocked','not_run') }
        }
        Assert-StudioEvidence ($row.status -is [string] -and $validStatus -and $row.evidence -is [pscustomobject] -and
            -not [string]::IsNullOrWhiteSpace($row.name) -and -not [string]::IsNullOrWhiteSpace($row.message)) "Invalid quality result $id in $Folder"
        if ($IsSeries -and $id -ceq 'all-sizes') {
            Assert-StudioEvidence (($row.evidence.seriesSizes -join ',') -ceq '36,38' -and
                $row.evidence.independentRows -eq 2 -and $row.evidence.uniqueGeometry -eq 2) "Missing independent size evidence in $Folder"
            Assert-StudioEvidence ($null -ne $row.evidence.PSObject.Properties['trouserDartGrade']) "Missing trouserDartGrade in $Folder"
            $grade = $row.evidence.trouserDartGrade
            $digest = (Get-FileHash -LiteralPath (Join-Path $Folder 'kalip.json') -Algorithm SHA256).Hash
            Assert-StudioEvidence ($grade.sourceSha256 -eq $digest -and
                (Split-Path -Leaf $Folder) -ceq "EUR-$($grade.size)" -and $grade.dartCount -eq 4 -and
                $grade.stepCount -eq 1 -and $grade.darts.Count -eq 2 -and
                ($grade.darts.piece -join ',') -ceq 'M01,M02' -and $null -eq $grade.gradeToleranceMm -and
                $grade.physicalFitVerified -eq $false -and $grade.productionApproved -eq $false) "Wrong trouser grade in $Folder"
        }
    }
    foreach ($state in 'pass','blocked','failed','not_run') {
        $actual = @($Quality.checks | Where-Object { $_.status -ceq $state }).Count
        $reported = $Quality.counts.$state
        Assert-StudioEvidence (($reported -is [int] -or $reported -is [long]) -and $reported -eq $actual) "Incorrect $state count in $Folder"
    }
}

function Get-StudioPreviewHash([string]$Path, [string]$Expected) {
    $image = Get-Item -LiteralPath $Path
    Assert-StudioEvidence ($image -is [IO.FileInfo] -and $image.Length -gt 0 -and
        -not ($image.Attributes -band [IO.FileAttributes]::ReparsePoint)) "Invalid preview file $Path"
    $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    Assert-StudioEvidence ($Expected -match '^[0-9a-f]{64}$' -and $hash -eq $Expected) "Preview digest mismatch for $Path"
    return $hash
}

$root = Split-Path -Path $PSScriptRoot -Parent
$work = [IO.Path]::GetFullPath((Join-Path $root 'work'))
$install = (Get-Item -LiteralPath $StudioFolder).FullName
$circleOnly = $PSCmdlet.ParameterSetName -ceq 'Circle'
$source = if ($circleOnly) { (Get-Item -LiteralPath $CirclePhoto).FullName } else { (Get-Item -LiteralPath $Photo).FullName }
if ($circleOnly) {
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -eq '31cbc7bac108ade9c4d9c7bbb2823db93bdda4afba50c2d32bf592daaeafe1d2') 'Expected the reference 2005 circle-skirt photograph.'
}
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
[IO.File]::Copy((Join-Path $root 'docs/audit-2026-10-31/DEVICE_PROFILE_TEMPLATE.json'),
    (Join-Path $target 'unknown-plotter.json'), $false)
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
if ($circleOnly) { $start.EnvironmentVariables['SARTORIA_TEST_CIRCLE_ONLY'] = '1' }
if ($EditedCadOnly) { $start.EnvironmentVariables['SARTORIA_TEST_EDITED_CAD_ONLY'] = '1' }
if ($ReferencePhoto) {
    $start.EnvironmentVariables['SARTORIA_TEST_REFERENCE'] = (Resolve-Path -LiteralPath $ReferencePhoto).Path
    $referenceHash = (Get-FileHash -LiteralPath $ReferencePhoto -Algorithm SHA256).Hash
}
if ($DressPhoto) {
    $start.EnvironmentVariables['SARTORIA_TEST_DRESS_PHOTO'] = (Resolve-Path -LiteralPath $DressPhoto).Path
    $dressHash = (Get-FileHash -LiteralPath $DressPhoto -Algorithm SHA256).Hash
    Assert-StudioEvidence ($dressHash -eq '08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5') 'Expected the registered one-shoulder photograph.'
}
if ($SuitPhoto) {
    $start.EnvironmentVariables['SARTORIA_TEST_SUIT_PHOTO'] = (Resolve-Path -LiteralPath $SuitPhoto).Path
    $suitHash = (Get-FileHash -LiteralPath $SuitPhoto -Algorithm SHA256).Hash
    Assert-StudioEvidence ($suitHash -eq 'fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a') 'Expected the registered lace jacket and trousers photograph.'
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
if ($EditedCadOnly) {
    Assert-StudioEvidence (($result.checks -join ',') -ceq 'project-directory-local-fallback,edited-saved-cad-blocks-original-marker') 'Missing edited CAD acceptance.'
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -eq $photoHash) 'Edited CAD acceptance changed the photo.'
    Write-Output "PASS edited CAD return: $report"
    return
}
if ($circleOnly) {
    $wanted = @('project-directory-local-fallback','circle-photo-generate-series','circle-quality-and-cad-36','circle-quality-and-cad-38')
    Assert-StudioEvidence (($result.checks -join ',') -ceq ($wanted -join ',')) 'Missing circle-skirt WPF acceptance steps.'
    foreach ($size in 36,38) {
        $folder = Join-Path $result.seriesFolder "EUR-$size"
        $job = Read-StudioJson (Join-Path $folder 'marker.json')
        Assert-StudioEvidence ($job.size -eq $size -and $job.model -ceq 'etek' -and $job.lengthMm -eq 680 -and
            $job.photoSha256 -eq $photoHash -and $job.quality.checks.Count -eq 13 -and $job.quantity -eq 4 -and
            $job.physicalFit -eq $false -and $job.deviceSent -eq $false -and $job.productionApproved -eq $false) "Invalid circle-skirt job EUR $size."
        Assert-StudioFinalCut $job $folder
    }
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -eq $photoHash) 'Original circle-skirt photo changed.'
    Write-Output "PASS circle-skirt WPF series (EUR 36, 38): $report"
    return
}
$required = @(
    'project-directory-local-fallback', 'replaced-series-review-blocked-originals-restored', 'edited-saved-cad-blocks-original-marker',
    'reenter-marker-after-cad-36', 'reenter-series-after-cad-38', 'reenter-series-after-cad-36',
    'packaged-photo-default-startup', 'studio-photo-marker-entry', 'photo-size-length-width-sets',
    'photo-preview-exif-orientation-and-original-digest',
    'photo-preview-png-exif-orientation-and-original-digest',
    'pending-photo-replaced-no-stale-preview-or-digest',
    'photo-zoom-control-wheel-escape', 'photo-ctrl-enter-reopens-selected-page', 'photo-layout-pages-and-overview',
    'mobile-proof-and-full-scale-labels-in-both-themes', 'new-job-preview-export-actions',
    'cancel-tcad-preserves-document-and-marker-36', 'ctrl-s-protects-review-36',
    'open-generated-tcad-in-studio', 'changed-input-clears-result', 'empty-length-not-reused',
    'page-cad-cancel-and-open-mirrored-trousers', 'changed-input-disables-page-cad-preserves-document',
    'page-cad-second-sheet-selected-size-38', 'selected-size-read-only-plotter-profile-and-stale-photo',
    'phone-request-reject-sha256', 'phone-request-reject-sets', 'phone-request-reject-numeric-string',
    'phone-request-reject-command', 'phone-request-reject-path', 'phone-request-reject-marker',
    'phone-request-retries-locked-copy-cleanup', 'phone-request-replaced-jpeg-no-output',
    'phone-request-fills-fields-without-generating',
    'cancel-tcad-preserves-document-and-marker-38', 'ctrl-s-protects-review-38',
    'ctrl-s-protects-review-36', # EUR 36 must also protect the second review opened from the series.
    'series-select-preview-and-open-each-size', 'series-invalid-extra-no-output',
    'selected-size-trouser-darts-in-13-checks',
    'missing-photo-no-stale-actions', 'failed-job-no-stale-actions'
)
if ($ReferencePhoto) {
    $required += @(
        'registered-blouse-opens-editable-cut-and-net', 'registered-blouse-generate-two-materials-and-13-checks',
        'blouse-photo-zoom-control-wheel-escape', 'blouse-photo-ctrl-enter-reopens-selected-page',
        'blouse-photo-layout-pages-and-overview', 'ctrl-s-protects-review-36', 'reenter-marker-after-cad-36',
        'registered-blouse-marker-opens-in-cad', 'registered-blouse-reject-length', 'registered-blouse-reject-size'
    )
}
if ($DressPhoto) {
    $required += @(
        'registered-dress-generate-two-materials-and-13-checks', 'dress-photo-zoom-control-wheel-escape',
        'dress-photo-ctrl-enter-reopens-selected-page', 'dress-photo-layout-pages-and-overview',
        'ctrl-s-protects-review-36', 'reenter-marker-after-cad-36', 'registered-dress-marker-opens-in-cad',
        'registered-dress-cached-page-rejects-changed-control-source'
    )
}
if ($SuitPhoto) {
    $required += @(
        'suit-reject-missing-component', 'suit-reject-ceket-length', 'suit-reject-pantolon-length',
        'ceket-photo-zoom-control-wheel-escape', 'ceket-photo-ctrl-enter-reopens-selected-page',
        'ceket-photo-layout-pages-and-overview', 'ctrl-s-protects-review-36', 'reenter-marker-after-cad-36',
        'page-cad-selected-jacket-fold',
        'suit-ceket-generate-13-checks-open-save-cad', 'ctrl-s-protects-review-36', 'reenter-marker-after-cad-36',
        'suit-pantolon-generate-13-checks-open-save-cad', 'suit-switch-clears-results-preserves-cad',
        'registered-phone-request-import-reject-and-generate'
    )
}
if ($SuitPhoto -and $ReferencePhoto -and $DressPhoto) {
    $required += 'registered-photo-defaults-preserve-width-and-sets'
    $required += 'registered-photo-changed-source-blocks-reference-and-marker'
    $required += 'registered-photo-suit-copy-change-clears-both-actions'
}
Assert-StudioEvidence ($result.checks -is [array] -and $result.checks.Count -eq $required.Count) "Expected $($required.Count) packaged verification steps"
foreach ($check in $required) {
    $expected = @($required | Where-Object { $_ -ceq $check }).Count
    $found = @($result.checks | Where-Object { $_ -ceq $check }).Count
    Assert-StudioEvidence ($found -eq $expected) "Expected $expected occurrence(s) of verification step $check, found $found"
}
$corners = @('RGBY', 'RGBY', 'GRYB', 'YBGR', 'BYRG', 'RBGY', 'BRYG', 'YGBR', 'GYRB')
$pngTags = @(0,1,2,3,4,5,6,7,8, 1,2,3,4,5,6,7,8, 6,6,2)
Assert-StudioEvidence ($result.pngExifPreview.Count -eq $pngTags.Count) 'Missing PNG orientation evidence.'
for ($i = 0; $i -lt $pngTags.Count; $i++) {
    $row = $result.pngExifPreview[$i]
    $tag = $pngTags[$i]
    $size = if ($tag -ge 5) { '96x160' } else { '160x96' }
    $file = Join-Path $target "exif/test-$i.png"
    if ($i -eq 17) {
        $data = [IO.File]::ReadAllBytes($file)
        Assert-StudioEvidence ($data.Length -lt 36MB -and [Text.Encoding]::ASCII.GetString($data, 37, 4) -ceq 'eXIf' -and
            [Net.IPAddress]::NetworkToHostOrder([BitConverter]::ToInt32($data, 33)) -eq (1MB + 38)) 'Missing large PNG eXIf chunk.'
    }
    if ($i -ge 18) {
        $data = [IO.File]::ReadAllBytes($file)
        $xmpSize = [Net.IPAddress]::NetworkToHostOrder([BitConverter]::ToInt32($data, 33))
        $xml = [Text.Encoding]::UTF8.GetString($data, 37, 4 + $xmpSize)
        $nextChunk = [Text.Encoding]::ASCII.GetString($data, 49 + $xmpSize, 4)
        Assert-StudioEvidence ($xml.StartsWith('iTXtXML:com.adobe.xmp') -and $xml.Contains('tiff:Orientation="6"') -and
            ($nextChunk -ceq 'eXIf') -eq ($i -eq 19)) "Missing PNG XMP precedence fixture $i"
    }
    Assert-StudioEvidence ($row.file -ceq "test-$i.png" -and $row.exif -eq $tag -and
        $row.observedCorners -ceq $corners[$tag] -and $row.observedSize -ceq $size -and
        $row.originalUnchanged -eq $true -and $row.sourceDigestMatches -eq $true -and
        $row.sha256 -eq (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash) "PNG EXIF $tag mismatch in $file"
}
$replacement = $result.previewReplacement
Assert-StudioEvidence ($replacement.file -ceq 'test-19.png' -and
    $replacement.sha256 -eq $result.pngExifPreview[19].sha256 -and $replacement.previousTaskCompleted -eq $true -and
    $replacement.oldPreviewCleared -eq $true -and $replacement.noJobStarted -eq $true) 'A superseded photo selection changed the active request.'
$fields = $result.resultFields
Assert-StudioEvidence ($fields.photo -eq $fixture -and $fields.size -eq '36' -and $fields.lengthMm -eq '1080' -and
    $fields.widthMm -eq '1500' -and $fields.sets -eq '1') 'Unexpected fixture or desktop measurements.'
foreach ($name in 'emptyScreenshot','screenshot','darkScreenshot','compactScreenshot','seriesScreenshot','errorScreenshot') {
    $image = Get-Item -LiteralPath $result.$name
    Assert-StudioEvidence ($image.DirectoryName -eq $target -and $image.Extension -eq '.png' -and $image.Length -gt 0) "Invalid $name"
}
foreach ($name in 'page-01.png','page-02.png','page-zoom.png') {
    $image = Get-Item -LiteralPath (Join-Path $target $name)
    Assert-StudioEvidence ($image -is [IO.FileInfo] -and $image.Length -gt 0) "Missing page verification screenshot $name"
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
        $marker.model -ceq 'olcupantolon' -and $marker.lengthMm -eq 1080 -and $marker.widthMm -eq 1500 -and $marker.sets -eq 1 -and
        $marker.size -eq $job.size -and $marker.templates -eq 3 -and $marker.quantity -eq 5 -and
        $marker.productionApproved -eq $false -and $marker.deviceSent -eq $false -and $marker.physicalFit -eq $false -and
        $job.ids.Count -eq 17) "Unexpected marker or CAD inventory in $($job.path)"
    Assert-StudioQuality $marker.quality ($job.path -ne $result.folder) $job.path
    Assert-StudioFinalCut $marker $job.path
    if ($job.path -ne $result.folder) {
        $seen = $result.PSObject.Properties["series$($job.size)DartGrade"].Value
        $seriesCheck = $marker.quality.checks | Where-Object { $_.id -ceq 'all-sizes' }
        $allowance = $marker.quality.checks | Where-Object { $_.id -ceq 'allowance' }
        Assert-StudioEvidence ($seen.size -eq $job.size -and $seen.sourceSha256 -eq $marker.sources.'kalip.json' -and
            $seen.message -ceq $seriesCheck.message -and $seen.message.Contains($seen.front) -and
            $seen.message.Contains($seen.back) -and (Test-Path -LiteralPath $seen.screenshot -PathType Leaf)) "Wrong rendered trouser grade in $($job.path)"
        Assert-StudioEvidence ($seen.contrast.Count -eq 2 -and -not $seen.contrast[0].localDark -and
            $seen.contrast[1].localDark) "Missing local quality themes for EUR $($job.size)"
        foreach ($view in $seen.contrast) {
            Assert-StudioEvidence ($view.allowanceMessage -ceq $allowance.message -and
                (Test-Path -LiteralPath $view.allowanceScreenshot -PathType Leaf)) "Missing rendered allowance proof in $($job.path)"
            Assert-StudioEvidence ($view.mainDark -eq ($job.size -eq 36) -and $view.headings.Count -eq 14 -and
                (Test-Path -LiteralPath $view.screenshot -PathType Leaf)) "Incomplete quality contrast evidence for EUR $($job.size)"
            foreach ($heading in $view.headings) {
                Assert-StudioEvidence ($heading.ratio -ge 4.5) "Low contrast in $($heading.name)"
            }
        }
    }
    Assert-StudioEvidence ($marker.layouts -is [array] -and $marker.layouts.Count -eq 2 -and
        $marker.layouts[0].material -ne $marker.layouts[1].material) "Expected two material layouts in $($job.path)"
    $previews = @(Get-StudioPreviewHash (Join-Path $job.path 'pastal.png') $marker.previewSha256)
    for ($i = 0; $i -lt $marker.layouts.Count; $i++) {
        $path = Join-Path $job.path ('pafta-{0:00}.png' -f ($i + 1))
        $digest = Get-StudioPreviewHash $path ($marker.layouts[$i].previewSha256)
        Assert-StudioEvidence ($previews -notcontains $digest) "Reused page image $path"
        $previews += $digest
    }
    $mobileHash = (Get-FileHash -LiteralPath (Join-Path $job.path 'telefon.pdf') -Algorithm SHA256).Hash
    Assert-StudioEvidence ($mobileHash -eq $marker.mobileSha256 -and $mobileHash -eq $job.mobile) "Mobile proof mismatch in $($job.path)"
}
function Assert-RegisteredPaper([string]$Name, [string]$Folder, $Marker, [int]$Templates, [int]$TotalIds) {
    Assert-StudioQuality $Marker.quality $false $Folder $true
    $shotKey = $Name + 'Screenshot'
    $screen = Get-Item -LiteralPath $result.$shotKey
    Assert-StudioEvidence ($screen.DirectoryName -eq $target -and $screen.Length -gt 0 -and
        $screen.Name -eq "$Name.png") "Missing $Name screenshot."
    $previews = @(Get-StudioPreviewHash (Join-Path $Folder 'pastal.png') $Marker.previewSha256)
    for ($i = 0; $i -lt $Marker.layouts.Count; $i++) {
        $page = 'pafta-{0:00}.png' -f ($i + 1)
        $hash = Get-StudioPreviewHash (Join-Path $Folder $page) $Marker.layouts[$i].previewSha256
        Assert-StudioEvidence ($previews -notcontains $hash) "Repeated $Name preview $page"
        $previews += $hash
        $screen = Join-Path $target ("$Name-pages\page-{0:00}.png" -f ($i + 1))
        Assert-StudioEvidence ((Get-Item -LiteralPath $screen).Length -gt 0) "Missing $Name page screenshot $screen"
    }
    $null = Get-StudioPreviewHash (Join-Path $Folder 'pastal.pdf') $Marker.pdfSha256
    $mobile = Get-StudioPreviewHash (Join-Path $Folder 'telefon.pdf') $Marker.mobileSha256
    $mobileKey = $Name + 'MobileSha256'
    Assert-StudioEvidence ($mobile -eq $result.$mobileKey) "$Name mobile PDF mismatch."
    $review = Read-StudioJson (Join-Path $Folder 'review.json')
    $cadIds = @($review.pieces | ForEach-Object { $_.tcadId; $_.helperIds } | Sort-Object)
    $idKey = $Name + 'PieceIds'
    $loadedIds = @($result.$idKey | Sort-Object)
    $copies = @($Marker.layouts | ForEach-Object { $_.pieces })
    Assert-StudioEvidence ($review.pieces.Count -eq $Templates -and $cadIds.Count -eq $TotalIds -and
        ($cadIds -join ',') -eq ($loadedIds -join ',') -and
        (($review.pieces.tcadId | Sort-Object) -join ',') -eq (($copies.sourceId | Sort-Object -Unique) -join ',')
    ) "Loaded $Name CAD differs from the review and marker."
}

$markerJobs = 3
if ($ReferencePhoto) {
    $folder = (Get-Item -LiteralPath $result.blouseFolder).FullName
    Assert-StudioEvidence ((Get-Item -LiteralPath $folder).Parent.FullName -eq $jobs -and
        $folder -notin @($result.folder,$result.seriesFolder,$result.referenceFolder)) 'Blouse job was not isolated.'
    $blouse = Read-StudioJson (Join-Path $folder 'marker.json')
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $ReferencePhoto -Algorithm SHA256).Hash -eq $referenceHash -and
        $blouse.photoSha256 -eq $referenceHash -and $blouse.model -ceq 'bluz' -and $blouse.size -eq 36 -and
        $blouse.lengthMm -eq 700 -and $blouse.widthMm -eq 1500 -and $blouse.sets -eq 1 -and
        $blouse.templates -eq 7 -and $blouse.quantity -eq 14 -and $blouse.status -ceq 'paper_review' -and
        $blouse.productionApproved -eq $false -and $blouse.physicalFit -eq $false -and $blouse.deviceSent -eq $false
    ) 'Wrong registered blouse, measurements or approval flags.'
    Assert-RegisteredPaper 'blouse' $folder $blouse 7 17
    $pages = @($blouse.layouts)
    $copies = @($pages | ForEach-Object { $_.pieces })
    Assert-StudioEvidence ($pages.Count -ge 2 -and @($pages.material | Sort-Object -Unique).Count -eq 2 -and
        $copies.Count -eq 14 -and @($copies.copyId | Sort-Object -Unique).Count -eq 14 -and
        @($copies | Where-Object { $_.material -ceq 'Dokuma' }).Count -eq 11 -and
        @($copies | Where-Object { $_.material -ceq 'Dantel' }).Count -eq 3) 'Blouse material copies do not match.'
    $markerJobs++
}
if ($DressPhoto) {
    $folder = (Get-Item -LiteralPath $result.dressFolder).FullName
    Assert-StudioEvidence ((Get-Item -LiteralPath $folder).Parent.FullName -eq $jobs -and
        $folder -notin @($result.folder,$result.seriesFolder) -and
        (-not $ReferencePhoto -or $folder -notin @($result.blouseFolder,$result.referenceFolder))) 'Dress job was not isolated.'
    $dress = Read-StudioJson (Join-Path $folder 'marker.json')
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $DressPhoto -Algorithm SHA256).Hash -eq $dressHash -and
        $dress.photoSha256 -eq $dressHash -and $dress.model -ceq 'elbise' -and $dress.size -eq 36 -and
        $dress.lengthMm -eq 1100 -and $dress.widthMm -eq 1500 -and $dress.sets -eq 1 -and
        $dress.templates -eq 14 -and $dress.quantity -eq 16 -and $dress.status -ceq 'paper_review' -and
        $dress.productionApproved -eq $false -and $dress.physicalFit -eq $false -and $dress.deviceSent -eq $false -and
        $dress.physicalFaceVerified -eq $false) 'Wrong dress, measurements or approval flags.'
    Assert-RegisteredPaper 'dress' $folder $dress 14 92
    $copies = @($dress.layouts | ForEach-Object { $_.pieces })
    Assert-StudioEvidence (@($dress.layouts.material | Sort-Object -Unique).Count -eq 2 -and
        $copies.Count -eq 16 -and @($copies.copyId | Sort-Object -Unique).Count -eq 16 -and
        @($copies | Where-Object { $_.material -ceq 'Ana kumaş' -and $_.face -ceq 'up' }).Count -eq 8 -and
        @($copies | Where-Object { $_.material -ceq 'Astar' -and $_.face -ceq 'down' }).Count -eq 8 -and
        ($copies | Measure-Object -Property notches -Sum).Sum -eq 96) 'Wrong dress copies, face plan or notch count.'
    foreach ($code in 'P06','L06') {
        $pair = @($copies | Where-Object { $_.code -ceq $code } | Sort-Object copy)
        Assert-StudioEvidence ($pair.Count -eq 2 -and $pair[0].cutLabel -ceq "$code-R" -and
            $pair[0].wearerSide -ceq 'right' -and $pair[0].mirror -eq $false -and
            $pair[1].cutLabel -ceq "$code-L" -and $pair[1].wearerSide -ceq 'left' -and
            $pair[1].mirror -eq $true) "Wrong dress back pair $code"
    }
    $markerJobs++
}
if ($SuitPhoto) {
    Assert-StudioEvidence ((Get-FileHash -LiteralPath $SuitPhoto -Algorithm SHA256).Hash -eq $suitHash) 'The suit input photograph changed.'
    $used = @($result.folder, $result.seriesFolder)
    if ($ReferencePhoto) { $used += @($result.referenceFolder, $result.blouseFolder) }
    if ($DressPhoto) { $used += $result.dressFolder }
    foreach ($spec in @(
        @{ name='ceket'; mm=620; templates=12; copies=21; ids=37; notches=66 },
        @{ name='pantolon'; mm=1120; templates=3; copies=5; ids=19; notches=28 }
    )) {
        $name = $spec.name
        $folderKey = $name + 'Folder'
        $folder = (Get-Item -LiteralPath $result.$folderKey).FullName
        Assert-StudioEvidence ((Get-Item -LiteralPath $folder).Parent.FullName -eq $jobs -and $folder -notin $used) "$name job was not isolated."
        $used += $folder
        $job = Read-StudioJson (Join-Path $folder 'marker.json')
        $record = Read-StudioJson (Join-Path $folder 'fotograf.json')
        Assert-StudioEvidence ($job.component -ceq $name -and $job.model -ceq $name -and
            $job.photoSha256 -eq $suitHash -and $job.inputMode -ceq 'saved' -and $job.status -ceq 'paper_review' -and
            $job.size -eq 36 -and $job.lengthMm -eq $spec.mm -and $job.widthMm -eq 1500 -and $job.sets -eq 1 -and
            $job.templates -eq $spec.templates -and $job.quantity -eq $spec.copies -and
            $job.productionApproved -eq $false -and $job.physicalFit -eq $false -and $job.deviceSent -eq $false -and
            $record.component -ceq $name -and $record.photoSha256 -eq $suitHash -and $record.match -ceq 'exact_sha256' -and
            $record.decision.kind -ceq $name -and $record.decision.inputs.lengthMm -eq $spec.mm
        ) "Wrong $name reference, measurements or approval flags."
        Assert-RegisteredPaper $name $folder $job $spec.templates $spec.ids
        foreach ($entry in 'kalip.json', 'kalip.dxf', 'kayit.json', 'fotograf.json') {
            $null = Get-StudioPreviewHash (Join-Path $folder $entry) $job.sources.$entry
        }
        $null = Get-StudioPreviewHash (Join-Path $folder 'review.json') $job.reviewMetadataSha256
        $review = Read-StudioJson (Join-Path $folder 'review.json')
        $null = Get-StudioPreviewHash (Join-Path $folder 'review.tcad') $review.reviewSha256
        $savedKey = $name + 'SavedCad'
        $saved = Get-Item -LiteralPath $result.$savedKey
        Assert-StudioEvidence ($saved.DirectoryName -eq $target -and $saved.Name -ceq "$name.tcad" -and
            $saved.Length -gt 0 -and -not ($saved.Attributes -band [IO.FileAttributes]::ReparsePoint)
        ) "Missing independent $name CAD file."
        $copies = @($job.layouts | ForEach-Object { $_.pieces })
        Assert-StudioEvidence ($copies.Count -eq $spec.copies -and
            @($copies.copyId | Sort-Object -Unique).Count -eq $spec.copies -and
            ($copies | Measure-Object -Property notches -Sum).Sum -eq $spec.notches
        ) "Wrong $name copy inventory or notch count."
        if ($name -ceq 'ceket') {
            $jacket = $job
            $folds = @($job.layouts | Where-Object { $_.fold } | ForEach-Object { $_.pieces } | ForEach-Object { $_.code })
            Assert-StudioEvidence (@($copies | Where-Object { $_.material -ceq 'Ana dokuma' }).Count -eq 14 -and
                @($copies | Where-Object { $_.material -ceq 'Desenli dantel' }).Count -eq 2 -and
                @($copies | Where-Object { $_.material -ceq 'İnce dokuma tela' }).Count -eq 5 -and
                (($folds | Sort-Object) -join ',') -ceq 'J03,J09,J11') 'Wrong jacket materials or fold pieces.'
        } else {
            Assert-StudioEvidence ($job.sources.'kayit.json' -ne $jacket.sources.'kayit.json' -and
                $job.reviewMetadataSha256 -ne $jacket.reviewMetadataSha256 -and
                @($copies | Where-Object { $_.material -ceq 'ana kumaş' }).Count -eq 5 -and
                @($job.layouts | Where-Object { $_.fold }).Count -eq 0) 'Reused jacket data or wrong trousers fabric.'
            $legs = @($copies | Where-Object { $_.code -cin @('T01','T02') })
            Assert-StudioEvidence ((($legs.code | Sort-Object) -join ',') -ceq 'T01,T01,T02,T02') 'Missing front or back trousers pair.'
            foreach ($piece in $legs) {
                $stops = @($piece.marks | Where-Object { $_.role -ceq 'left-copy-zip-stop' })
                Assert-StudioEvidence ($stops.Count -eq 1 -and $stops[0].copyScope -ceq 'wearer-left-only' -and
                    $stops[0].plot -eq $false) 'Left zipper instruction lost or plotted on both sides.'
            }
        }
        $markerJobs++
    }
    $markerJobs++ # One additional verified job from the registered iPhone request.
}
Assert-StudioEvidence ((Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash -eq $photoHash) 'The input photograph changed.'
$summary = [ordered]@{
    status='PASS'; executable=$exe; sha256=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
    report=$report; checks=$result.checks.Count; sizes=$series.sizes; jobs=$markerJobs
    interactiveLaunch=$false; physicalOutput=$false; productionApproved=$false
}
$summary | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'result.json') -Encoding UTF8
Write-Output ($summary | ConvertTo-Json -Compress)

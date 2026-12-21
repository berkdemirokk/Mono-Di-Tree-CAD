[CmdletBinding()]
param([string]$Python = 'python', [string]$Dotnet = 'dotnet', [string]$Workspace, [switch]$Pdf)
$ErrorActionPreference = 'Stop'
$pythonPath = (Get-Command $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$dotnetPath = (Get-Command $Dotnet -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$runtime = Join-Path $PSScriptRoot 'runtime'
if (Test-Path -LiteralPath $runtime) { throw 'Use a fresh checkout. Do not overwrite an existing runtime.' }
if ($Workspace) {
    $Workspace = (Resolve-Path -LiteralPath $Workspace).ProviderPath
    if (!(Test-Path -LiteralPath (Join-Path $Workspace 'tools\kalip_atolye\atolye.py'))) {throw 'Missing workshop engine.'}
}
& $pythonPath -I -c 'import sys; sys.exit(int(sys.version_info < (3,11)))'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required.' }
$null = New-Item -ItemType Directory -Path $runtime
& $dotnetPath publish (Join-Path $PSScriptRoot 'backend\SartoriaBridge.csproj') -c Release --self-contained false -o (Join-Path $runtime 'dotnet-app') --artifacts-path (Join-Path $PSScriptRoot 'backend\obj\artifacts') -p:DebugType=None
if ($LASTEXITCODE -ne 0) {throw 'Bridge build failed.'}
& $pythonPath -I -m pip install --only-binary=:all: --target (Join-Path $runtime 'python-site') click==8.2.1 colorama==0.4.6 prompt-toolkit==3.0.52 wcwidth==0.2.14
if ($LASTEXITCODE -ne 0) {throw 'Dependency setup failed.'}
if ($Pdf) {
    & $pythonPath -I -m pip install --only-binary=:all: --target (Join-Path $runtime 'pdf-site') PyMuPDF==1.26.6
    if ($LASTEXITCODE -ne 0) {throw 'PDF setup failed.'}
}
$utf8 = [System.Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText((Join-Path $runtime 'python.txt'), $pythonPath, $utf8)
[IO.File]::WriteAllText((Join-Path $runtime 'dotnet.txt'), $dotnetPath, $utf8)
if ($Workspace) { [IO.File]::WriteAllText((Join-Path $runtime 'workspace.txt'), $Workspace, $utf8) }
& (Join-Path $PSScriptRoot 'cli-anything-sartoria.cmd') --json demo
if ($LASTEXITCODE -ne 0) {throw 'Bridge smoke test failed.'}

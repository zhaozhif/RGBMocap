$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'prepare.py'
foreach ($name in @('py','python')) {
    $command = Get-Command $name -ErrorAction SilentlyContinue
    if (!$command -or $command.Source -like '*\Microsoft\WindowsApps\python.exe') { continue }
    $prefix = @()
    if ($name -eq 'py') { $prefix = @('-3') }
    & $command.Source @prefix -c 'import sys;sys.exit(sys.version_info < (3,9))'
    if ($LASTEXITCODE -eq 0) { & $command.Source @prefix $entry @args; exit $LASTEXITCODE }
}
$cache = $env:WHITEBOX_CACHE
if (!$cache) { $cache = Join-Path $HOME '.cache/basic-whitebox' }
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (!$uv) {
    $env:UV_UNMANAGED_INSTALL = Join-Path $cache 'bootstrap'
    $uv = Join-Path $env:UV_UNMANAGED_INSTALL 'uv.exe'
    if (!(Test-Path $uv)) {
        New-Item -ItemType Directory -Force $env:UV_UNMANAGED_INSTALL | Out-Null
        $installer = Join-Path $env:UV_UNMANAGED_INSTALL ("install-" + [guid]::NewGuid() + ".ps1")
        try {
            Invoke-WebRequest -UseBasicParsing https://astral.sh/uv/install.ps1 -OutFile $installer
            & $installer
        } finally { Remove-Item $installer -ErrorAction SilentlyContinue }
    }
}
& $uv run --no-project --python 3.12 $entry @args
exit $LASTEXITCODE

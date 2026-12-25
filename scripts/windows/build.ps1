<#
.SYNOPSIS
Builds the Windows packages into dist\windows.

.DESCRIPTION
Builds the application with PyInstaller, checks that it starts, and makes the portable ZIP and the
installer. Work files stay in the temporary folder. Existing artifacts are kept unless -Force is given.

Signing is optional. It needs signtool.exe (Windows SDK) and a code-signing certificate in the
certificate store of the current user. Give its thumbprint with -Thumbprint or in the environment
variable DNS_INSPECTOR_SIGN_THUMBPRINT. Without it the packages are unsigned test builds.

.PARAMETER Target
App (only the application folder), Portable, Installer or All.

.EXAMPLE
.\scripts\windows\build.ps1 -Force
#>
[CmdletBinding()]
param(
    [ValidateSet('App', 'Portable', 'Installer', 'All')][string]$Target = 'All',
    [string]$Python,
    [string]$Dist,
    [string]$Work = (Join-Path $env:TEMP 'dns-inspector-build'),
    [string]$Thumbprint = $env:DNS_INSPECTOR_SIGN_THUMBPRINT,
    [string]$TimestampUrl = 'http://timestamp.digicert.com',
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $Dist) { $Dist = Join-Path $project 'dist' }
$name = 'DNS Inspector'

function Invoke-Native([string]$What, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" }
}

if (-not $Python) {
    $Python = @(
        (Join-Path $HOME '.venvs\dns-inspector\Scripts\python.exe'),
        (Join-Path $HOME '.venvs\waf-dns-inspector\Scripts\python.exe'),
        (Join-Path $project '.venv\Scripts\python.exe')
    ) | Where-Object {
        (Test-Path -LiteralPath $_) -and
        (Test-Path -LiteralPath (Join-Path (Split-Path -Parent (Split-Path -Parent $_)) 'Lib\site-packages\PyInstaller'))
    } | Select-Object -First 1
}
if (-not $Python) { throw 'No virtual environment with PyInstaller was found. See docs\BUILD_GUIDE.md.' }
$machine = & $Python -c 'import platform; print(platform.machine())'
if ($machine -ne 'AMD64') { throw "An x64 Python is needed, but this one is $machine" }

$release = Join-Path $project 'packaging\release_info.py'
$version = & $Python $release version
$revision = & $Python $release revision
$output = Join-Path $Dist 'windows'
$base = "DNS-Inspector-$version-Windows-x64"
$portable = Join-Path $output "$base-Portable.zip"
$setup = Join-Path $output "$base-Setup.exe"
$wanted = @()
if ($Target -in 'Portable', 'All') { $wanted += $portable }
if ($Target -in 'Installer', 'All') { $wanted += $setup }
foreach ($file in $wanted) {
    if ((Test-Path -LiteralPath $file) -and -not $Force) { throw "This file exists: $file. Use -Force to replace it." }
}

# Look for the tools before the long build starts.
$iscc = $null
if ($Target -in 'Installer', 'All') {
    $iscc = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it with: winget install JRSoftware.InnoSetup' }
}
$signtool = $null
if ($Thumbprint) {
    if ($Thumbprint -notmatch '^[0-9A-Fa-f]{40}$') { throw 'The thumbprint must have 40 hexadecimal digits.' }
    $signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
    if (-not $signtool) {
        $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName | Select-Object -Last 1 -ExpandProperty FullName
    }
    if (-not $signtool) { throw 'signtool.exe was not found. Install the Windows SDK signing tools.' }
}

Write-Output "Building $name $version from $revision with $Python"
$stage = Join-Path $Work 'dist'
Push-Location $project
try {
    Invoke-Native 'PyInstaller' {
        & $Python -m PyInstaller packaging\dns_inspector.spec --noconfirm --clean --log-level WARN `
            --workpath (Join-Path $Work 'work') --distpath $stage
    }
} finally { Pop-Location }
$app = Join-Path $stage $name
$exe = Join-Path $app "$name.exe"

if ($signtool) {
    # Files that Microsoft, Python or Qt already signed keep their signature.
    # Not -Include: Windows PowerShell ignores it together with -LiteralPath.
    $unsigned = Get-ChildItem -LiteralPath $app -Recurse -File |
        Where-Object { $_.Extension -in '.exe', '.dll', '.pyd' -and (Get-AuthenticodeSignature -LiteralPath $_.FullName).Status -ne 'Valid' }
    foreach ($file in $unsigned) {
        Invoke-Native 'Signing' { & $signtool sign /q /sha1 $Thumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 $file.FullName }
    }
}

# The package must start before it is worth packing. The folder is new, so no user data is opened.
$check = Join-Path $Work "check-$([guid]::NewGuid().ToString('N'))"
$process = Start-Process -FilePath $exe -ArgumentList '--self-check', '--storage-dir', "`"$check`"" -PassThru
$null = $process.Handle  # keeps the exit code readable
if (-not $process.WaitForExit(90000)) { $process.Kill(); throw 'The start check did not finish.' }
$log = Join-Path $check 'logs\app.log'
if ($process.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log }
    throw "The packaged application failed its start check with exit code $($process.ExitCode)"
}
Get-Content -LiteralPath $log | Select-Object -First 1
Write-Output 'The packaged application passed its start check.'

if ($Target -eq 'App') { Write-Output "Application folder: $app"; return }
New-Item -ItemType Directory -Force $output | Out-Null
if ($portable -in $wanted) {
    if (Test-Path -LiteralPath $portable) { Remove-Item -LiteralPath $portable }
    # tar.exe is part of Windows and, unlike Compress-Archive, handles long paths and is fast.
    Invoke-Native 'Packing the ZIP' { & "$env:SystemRoot\System32\tar.exe" -a -c -f $portable -C $stage $name }
}
if ($setup -in $wanted) {
    $options = @("/DAppVersion=$version", "/DSourceDir=$app", "/DOutputDir=$output", '/Q')
    if ($signtool) {
        # $q is a quotation mark and $f the file name in the notation of Inno Setup.
        $options += '/DSign', "/Srelease=`$q$signtool`$q sign /q /sha1 $Thumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 `$f"
    }
    Invoke-Native 'Inno Setup' { & $iscc @options (Join-Path $project 'packaging\installer.iss') }
}

$signed = if ($signtool) { "Signed with certificate $Thumbprint" } else {
    'UNSIGNED TEST BUILD. Windows can warn about it, and Smart App Control can block it.'
}
@(
    "DNS Inspector $version for Windows x64", "Source revision: $revision", $signed,
    "Built with: Python $(& $Python -c 'import platform; print(platform.python_version())')"
) | Set-Content -LiteralPath (Join-Path $output 'BUILD-INFO.txt') -Encoding utf8
Invoke-Native 'Writing the checksums' { & $Python $release checksums $Dist }
foreach ($file in $wanted) {
    Write-Output ('{0}  {1:N1} MB' -f $file, ((Get-Item -LiteralPath $file).Length / 1MB))
}
Write-Output $signed

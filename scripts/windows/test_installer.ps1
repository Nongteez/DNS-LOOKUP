<#
.SYNOPSIS
Installs, updates, starts and uninstalls the Windows package, and checks every step.

.DESCRIPTION
It uses the setup program in dist\windows. By default it also tests the Desktop shortcut, so it refuses
to run when an application or a shortcut with that name exists: it must not replace anything of the
user. For a computer in use, compile a test installer with other names:

  .\scripts\windows\test_installer.ps1 -TestNames -SourceDir "$env:TEMP\dns-inspector-build\dist\DNS Inspector"

No DNS query is sent. The application opens only a new, temporary data folder.
#>
[CmdletBinding()]
param([switch]$TestNames, [string]$SourceDir, [string]$Setup)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$name = 'DNS Inspector'
$guid = '7E0B9C1D-52B4-4E0C-9A43-6B7E5D0F4A11'
$work = Join-Path $env:TEMP "dns-inspector-test-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory $work | Out-Null

function Assert([bool]$Condition, [string]$What) {
    if (-not $Condition) { throw "FAILED: $What" }
    Write-Output "ok  $What"
}
function Invoke-Program([string]$Path, [string[]]$Arguments) {
    $process = Start-Process -FilePath $Path -ArgumentList $Arguments -PassThru
    $null = $process.Handle
    if (-not $process.WaitForExit(180000)) { $process.Kill(); throw "$Path did not finish" }
    $process.ExitCode
}

if ($TestNames) {
    $name = 'DNS Inspector Test Build'
    $guid = '0F3B7A52-6C1D-4B7E-8E55-2D9A41C7B6E0'
    $iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
    if (-not (Test-Path -LiteralPath $iscc)) { $iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe' }
    & $iscc "/DAppVersion=0.0.1" "/DAppName=$name" "/DAppGuid=$guid" "/DSourceDir=$SourceDir" "/DOutputDir=$work" /Q `
        (Join-Path $project 'packaging\installer.iss')
    if ($LASTEXITCODE -ne 0) { throw 'The test installer could not be compiled' }
    $Setup = (Get-ChildItem $work -Filter '*-Setup.exe').FullName
} elseif (-not $Setup) {
    $Setup = (Get-ChildItem (Join-Path $project 'dist\windows') -Filter '*-Setup.exe' | Select-Object -Last 1).FullName
}

$app = Join-Path $env:LOCALAPPDATA "Programs\$name"
$exe = Join-Path $app 'DNS Inspector.exe'
$desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) "$name.lnk"
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) "$name.lnk"
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{$guid}_is1"
foreach ($path in $app, $desktop, $menu, $key) {
    if (Test-Path -LiteralPath $path) { throw "This exists already, so nothing was tested: $path" }
}
$quiet = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
$shell = New-Object -ComObject WScript.Shell
$data = Join-Path $work 'data folder'

try {
    Assert ((Invoke-Program $Setup ($quiet + "/LOG=`"$work\install.log`"")) -eq 0) 'Installation without administrator rights'
    Assert (Test-Path -LiteralPath $exe) 'The application is in the programs folder of the user'
    foreach ($link in $desktop, $menu) {
        $shortcut = $shell.CreateShortcut($link)
        Assert ($shortcut.TargetPath -eq $exe -and -not $shortcut.Arguments) "Shortcut to the installed application: $(Split-Path -Leaf (Split-Path -Parent $link))"
    }
    $entry = Get-ItemProperty -LiteralPath $key
    Assert ($entry.DisplayName -eq $name -and $entry.DisplayVersion -and $entry.Publisher) "Listed in Installed Apps as $($entry.DisplayName) $($entry.DisplayVersion)"
    # Not -Include: Windows PowerShell ignores it together with -LiteralPath.
    $private = Get-ChildItem -LiteralPath $app -Recurse -File |
        Where-Object { $_.Extension -in '.db', '.py' -or $_.Name -in 'settings.json', 'location.json' -or $_.Name -like '.git*' }
    Assert (-not $private) 'No source code or user data in the package'

    $check = '--self-check', '--storage-dir', "`"$data`""
    Assert ((Invoke-Program $exe $check) -eq 0) 'The installed application starts and creates its data folder'
    Assert ((Test-Path "$data\data\inspector.db") -and (Test-Path "$data\logs\app.log")) 'Database and log exist'
    Set-Content -LiteralPath "$data\exports\report.txt" 'kept'
    $before = (Get-FileHash "$data\data\inspector.db").Hash

    $stale = Join-Path $app '_internal\removed-in-new-version.dll'
    Set-Content -LiteralPath $stale 'old'
    Assert ((Invoke-Program $Setup $quiet) -eq 0) 'Installation over the existing version'
    Assert (-not (Test-Path -LiteralPath $stale)) 'Files of the earlier version are gone'
    Assert (@(Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' | Where-Object { $_.PSChildName -like "*$guid*" }).Count -eq 1) 'Still one installation'
    Assert ((Get-FileHash "$data\data\inspector.db").Hash -eq $before) 'The update did not change the data'
    Assert ((Invoke-Program $exe $check) -eq 0) 'The updated application opens the same data'

    $bad = Join-Path $work 'chosen by mistake'
    New-Item -ItemType Directory "$bad\data" -Force | Out-Null
    Set-Content "$bad\data\inspector.db" 'x'
    Assert ((Invoke-Program $Setup ($quiet + "/DIR=`"$bad`"")) -ne 0) 'A data folder is refused as the application folder'
    Assert (-not (Test-Path "$bad\DNS Inspector.exe")) 'Nothing was written there'

    $running = Start-Process -FilePath $exe -ArgumentList '--storage-dir', "`"$data`"" -PassThru
    try {
        $until = (Get-Date).AddSeconds(30)
        while ($running.MainWindowTitle -notlike '*DNS Inspector*' -and (Get-Date) -lt $until) { Start-Sleep -Milliseconds 300; $running.Refresh() }
        Assert ($running.MainWindowTitle -like '*DNS Inspector*') "The window opens: $($running.MainWindowTitle)"
        Assert ((Invoke-Program $Setup $quiet) -ne 0) 'No update while the application is open'
        $null = $running.CloseMainWindow()
        Assert ($running.WaitForExit(20000)) 'The application closes'
    } finally { if (-not $running.HasExited) { $running.Kill() } }
} finally {
    $uninstaller = Join-Path $app 'unins000.exe'
    if (Test-Path -LiteralPath $uninstaller) {
        $code = Invoke-Program $uninstaller $quiet
        Start-Sleep -Seconds 3  # the uninstaller finishes in a copy of itself
    }
}
Assert ($code -eq 0 -and -not (Test-Path -LiteralPath $app)) 'Uninstalled completely'
Assert (-not ((Test-Path -LiteralPath $desktop) -or (Test-Path -LiteralPath $menu) -or (Test-Path -LiteralPath $key))) 'Shortcuts and the entry in Installed Apps are gone'
Assert ((Test-Path "$data\data\inspector.db") -and (Get-Content "$data\exports\report.txt") -eq 'kept') 'The data folder was kept'

if (-not $TestNames) {
    Assert ((Invoke-Program $Setup ($quiet + '/MERGETASKS=!desktopicon')) -eq 0) 'Installation without a Desktop shortcut'
    Assert (-not (Test-Path -LiteralPath $desktop)) 'The Desktop shortcut can be switched off'
    $null = Invoke-Program (Join-Path $app 'unins000.exe') $quiet
}
Remove-Item -LiteralPath $work -Recurse -Force
Write-Output 'All installer checks passed.'

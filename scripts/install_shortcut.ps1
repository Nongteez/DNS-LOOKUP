<#
.SYNOPSIS
Creates the "WAF DNS Inspector" shortcut on the Windows Desktop.

.DESCRIPTION
The shortcut starts the application from source with pythonw.exe, so no console window appears. It
needs no administrator rights and does not touch application data. Run the script again after the
project folder or the virtual environment has moved.

.PARAMETER Python
pythonw.exe of the virtual environment. By default the script looks in
~\.venvs\waf-dns-inspector and then in .venv in the project folder.

.PARAMETER Destination
Folder for the shortcut. By default the real Desktop, also when it is redirected to OneDrive.

.PARAMETER Force
Replace a shortcut with the same name that starts something else.

.EXAMPLE
.\scripts\install_shortcut.ps1
#>
[CmdletBinding()]
param(
    [string]$Python,
    [string]$Destination = [Environment]::GetFolderPath('Desktop'),
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
$name = 'WAF DNS Inspector'
$arguments = '-m waf_dns_inspector'
$project = Split-Path -Parent $PSScriptRoot
$icon = Join-Path $project 'src\waf_dns_inspector\assets\app.ico'

if (-not $Python) {
    $Python = @(
        (Join-Path $HOME '.venvs\waf-dns-inspector\Scripts\pythonw.exe'),
        (Join-Path $project '.venv\Scripts\pythonw.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python)) {
    throw 'The virtual environment was not found. Create it as described in README.md.'
}
if (-not $Destination -or -not (Test-Path -LiteralPath $Destination)) {
    throw "The destination folder was not found: $Destination"
}

# pythonw.exe cannot show an error, so find problems now with python.exe.
$console = Join-Path (Split-Path -Parent $Python) 'python.exe'
Push-Location $env:TEMP
try { & $console -c 'import PySide6.QtWidgets, waf_dns_inspector' } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) {
    throw "The application is not installed in this environment. Run: & '$console' -m pip install -e '$project'"
}

$path = Join-Path $Destination "$name.lnk"
$shell = New-Object -ComObject WScript.Shell
if (Test-Path -LiteralPath $path) {
    if ($shell.CreateShortcut($path).Arguments -ne $arguments -and -not $Force) {
        throw "A different shortcut with this name exists: $path. Use -Force to replace it."
    }
}
$link = $shell.CreateShortcut($path)
$link.TargetPath = $Python
$link.Arguments = $arguments
$link.WorkingDirectory = $project
$link.IconLocation = "$icon,0"
$link.Description = 'Check which domains resolve to the Internal WAF'
$link.Save()

$saved = $shell.CreateShortcut($path)
if ($saved.TargetPath -ne $Python -or $saved.WorkingDirectory -ne $project) {
    throw "The shortcut could not be saved correctly: $path"
}
Write-Output "Created $path"

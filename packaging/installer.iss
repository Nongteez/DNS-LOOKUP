; Optional Windows installer. Build the application first, then compile this file
; with Inno Setup 6. It installs for the current user and needs no administrator.
[Setup]
AppId={{7E0B9C1D-52B4-4E0C-9A43-6B7E5D0F4A11}
AppName=DNS Inspector
AppVersion=1.2.0
DefaultDirName={autopf}\DNS Inspector
DefaultGroupName=DNS Inspector
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=DNS-Inspector-1.2.0-Setup
SetupIconFile=..\src\dns_inspector\assets\app.ico
UninstallDisplayIcon={app}\DNS Inspector.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "..\dist\DNS Inspector\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\DNS Inspector"; Filename: "{app}\DNS Inspector.exe"
Name: "{autodesktop}\DNS Inspector"; Filename: "{app}\DNS Inspector.exe"; Tasks: desktopicon

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

; Windows installer. scripts/windows/build.ps1 compiles it with Inno Setup 6 and passes
; AppVersion, SourceDir and OutputDir. It installs for the current user, needs no administrator and
; downloads nothing. It never touches the data folder.
#ifndef AppVersion
  #error Build with scripts\windows\build.ps1
#endif
; A test build can use other names, so that it does not replace an installed application.
#ifndef AppName
  #define AppName "DNS Inspector"
#endif
#ifndef AppGuid
  #define AppGuid "7E0B9C1D-52B4-4E0C-9A43-6B7E5D0F4A11"
#endif
#define Exe "DNS Inspector.exe"

[Setup]
; The AppId identifies the installation for updates. Never change it.
AppId={{{#AppGuid}}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=The DNS Inspector authors
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup
DefaultDirName={autopf}\{#AppName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableWelcomePage=no
DisableProgramGroupPage=yes
DisableDirPage=no
WizardStyle=modern
WizardImageFile=icon\wizard.png
WizardSmallImageFile=icon\wizard-small.png
SetupIconFile=..\src\dns_inspector\assets\app.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#AppName}
; The running application holds this name; Setup and the uninstaller ask to close it first.
AppMutex=DNSInspector.Desktop
Compression=lzma2/max
SolidCompression=yes
OutputDir={#OutputDir}
OutputBaseFilename=DNS-Inspector-{#AppVersion}-Windows-x64-Setup
#ifdef Sign
; build.ps1 defines this tool. It also signs the uninstaller.
SignTool=release
SignedUninstaller=yes
#endif

[Messages]
WelcomeLabel2=This will install [name/ver] for your user account.%n%nYour data is stored in a separate folder that you choose at the first start. Installing, updating and uninstalling never change that folder.
ConfirmUninstall=Remove %1 from this computer?%n%nYour data folder, with profiles, results, reports and settings, is kept.

[Tasks]
Name: desktopicon; Description: "Create a &Desktop shortcut"

[InstallDelete]
; Files of an earlier version that this version no longer has. Only inside our own installation.
Type: filesandordirs; Name: "{app}\_internal"; Check: IsUpdate

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#Exe}"; AppUserModelID: "DNSInspector.Desktop"; Comment: "DNS Lookup & Network Analysis"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#Exe}"; AppUserModelID: "DNSInspector.Desktop"; Comment: "DNS Lookup & Network Analysis"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Exe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
function IsUpdate: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\{#Exe}'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  { The data folder has the same name as the application, so it is easily chosen by mistake. }
  if FileExists(ExpandConstant('{app}\data\inspector.db')) then
    Result := 'This folder holds your DNS Inspector data. Go back and choose another folder for the application.';
end;

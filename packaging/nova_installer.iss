; NOVA — Inno Setup 6 Windows Installer Script (Current-User, No Admin Required)
#ifndef MyAppVersion
  #define MyAppVersion "2.1.0"
#endif

[Setup]
AppId={{8F6E3D7A-1C42-4B9E-A8E5-3D9F7C21B401}
AppName=NOVA
AppVersion={#MyAppVersion}
AppVerName=NOVA {#MyAppVersion}
AppPublisher=NOVA Contributors
DefaultDirName={localappdata}\Programs\NOVA
DefaultGroupName=NOVA
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=NOVA-Setup-v{#MyAppVersion}-x64
SetupIconFile=..\logo\nova.ico
UninstallDisplayIcon={app}\NOVA.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
CloseApplications=yes
RestartApplications=no
AppMutex=Local\NOVA_Qt_MidnightAurora_SingleInstance

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Launch NOVA automatically at Windows sign-in"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\NOVA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\NOVA"; Filename: "{app}\NOVA.exe"; WorkingDir: "{app}"; IconFilename: "{app}\NOVA.exe"
Name: "{autodesktop}\NOVA"; Filename: "{app}\NOVA.exe"; WorkingDir: "{app}"; IconFilename: "{app}\NOVA.exe"; Tasks: desktopicon
Name: "{userstartup}\NOVA"; Filename: "{app}\NOVA.exe"; WorkingDir: "{app}"; IconFilename: "{app}\NOVA.exe"; Tasks: startup

[Run]
Filename: "{app}\NOVA.exe"; Description: "Launch NOVA now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Never delete user settings, credentials, or SQLite memory on uninstall/update!
Type: filesandordirs; Name: "{app}\_internal\__pycache__"

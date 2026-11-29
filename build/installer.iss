#define AppName "停机位调度实验台"
#define AppVersion "1.0.3"

[Setup]
AppId={{972AC34D-3CF8-4AF6-9E72-9E8E073F12C4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=GateLab
DefaultDirName={localappdata}\Programs\GateLab
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=GateLab-Setup-{#AppVersion}
SetupIconFile=..\code\gatelab.ico
UninstallDisplayIcon={app}\GateLab.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
MinVersion=10.0

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："

[Files]
Source: "artifacts\release\{#AppVersion}\GateLab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\GateLab.exe"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\GateLab.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.gatesched\OpenWithProgids"; ValueType: string; ValueName: "GateLab.Scene"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\GateLab.Scene"; ValueType: string; ValueData: "停机位调度场景"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\GateLab.Scene\DefaultIcon"; ValueType: string; ValueData: "{app}\GateLab.exe,0"
Root: HKA; Subkey: "Software\Classes\GateLab.Scene\shell\open\command"; ValueType: string; ValueData: """{app}\GateLab.exe"" ""%1"""

[Run]
Filename: "{app}\GateLab.exe"; Description: "启动{#AppName}"; Flags: nowait postinstall skipifsilent

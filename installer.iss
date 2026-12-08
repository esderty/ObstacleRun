
#define MyAppName "Obstacle Run"
#define MyAppVersion "0.9.2.1"
#define MyAppPublisher "Artem Grudin"
#define MyAppExeName "ObstacleRun.exe"
#ifndef BuildRoot
  #define BuildRoot "build\stage0921"
#endif

[Setup]
AppId=ObstacleRun.ArtemGrudin
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/esderty/ObstacleRun
DefaultDirName={localappdata}\Programs\ObstacleRun
DefaultGroupName={#MyAppName}
OutputDir=dist
OutputBaseFilename=ObstacleRun_Setup_{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupLogging=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked

[Files]
Source: "{#BuildRoot}\win_amd64\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить Obstacle Run"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

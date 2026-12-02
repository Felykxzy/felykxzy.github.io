[Setup]
#ifdef PreviewBuild
AppName=Zexora Launcher Preview
AppId=ZexoraPreview
DefaultDirName={localappdata}\Programs\ZexoraPreview
DefaultGroupName=Zexora Preview
#else
AppName=Zexora Launcher
AppId=Torchlight
DefaultDirName={localappdata}\Programs\Torchlight
DefaultGroupName=Zexora
#endif
AppVersion=2.0.0-rc.2
AppPublisher=Zexora
PrivilegesRequired=lowest
OutputDir=..\installer-out
OutputBaseFilename=Torchlight-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=zeksi.ico
UninstallDisplayIcon={app}\Torchlight.exe
DisableProgramGroupPage=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
russian.Desktop=Добавить ярлык на рабочий стол
russian.Shortcuts=Ярлыки:
russian.RunNow=Запустить Zexora
english.Desktop=Create a desktop shortcut
english.Shortcuts=Shortcuts:
english.RunNow=Start Zexora

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"; GroupDescription: "{cm:Shortcuts}"

[Files]
Source: "..\dist\Torchlight\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
#ifdef PreviewBuild
Name: "{autoprograms}\Zexora Preview"; Filename: "{app}\Torchlight.exe"
Name: "{autodesktop}\Zexora Preview"; Filename: "{app}\Torchlight.exe"; Tasks: desktopicon
#else
Name: "{autoprograms}\Zexora"; Filename: "{app}\Torchlight.exe"
Name: "{autodesktop}\Zexora"; Filename: "{app}\Torchlight.exe"; Tasks: desktopicon
#endif

[Run]
Filename: "{app}\Torchlight.exe"; Description: "{cm:RunNow}"; Flags: nowait postinstall

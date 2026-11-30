[Setup]
AppName=Torchlight
AppVersion=2.0
AppPublisher=Torchlight
DefaultDirName={localappdata}\Programs\Torchlight
DefaultGroupName=Torchlight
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
russian.RunNow=Запустить Torchlight
english.Desktop=Create a desktop shortcut
english.Shortcuts=Shortcuts:
english.RunNow=Start Torchlight

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"; GroupDescription: "{cm:Shortcuts}"

[Files]
Source: "..\dist\Torchlight\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Torchlight"; Filename: "{app}\Torchlight.exe"
Name: "{autodesktop}\Torchlight"; Filename: "{app}\Torchlight.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Torchlight.exe"; Description: "{cm:RunNow}"; Flags: nowait postinstall skipifsilent

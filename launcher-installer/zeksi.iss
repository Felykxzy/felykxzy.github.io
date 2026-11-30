[Setup]
AppName=Zeksi Launcher
AppVersion=2.0
AppPublisher=Zeksi
DefaultDirName={localappdata}\Programs\ZeksiLauncher
DefaultGroupName=Zeksi Launcher
PrivilegesRequired=lowest
OutputDir=..\installer-out
OutputBaseFilename=ZeksiLauncher-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=zeksi.ico
UninstallDisplayIcon={app}\ZeksiLauncher.exe
DisableProgramGroupPage=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
russian.Desktop=Добавить ярлык на рабочий стол
russian.Shortcuts=Ярлыки:
russian.RunNow=Запустить Zeksi Launcher
english.Desktop=Create a desktop shortcut
english.Shortcuts=Shortcuts:
english.RunNow=Start Zeksi Launcher

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"; GroupDescription: "{cm:Shortcuts}"

[Files]
Source: "..\dist\ZeksiLauncher\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Zeksi Launcher"; Filename: "{app}\ZeksiLauncher.exe"
Name: "{autodesktop}\Zeksi Launcher"; Filename: "{app}\ZeksiLauncher.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ZeksiLauncher.exe"; Description: "{cm:RunNow}"; Flags: nowait postinstall skipifsilent

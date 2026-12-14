[Setup]
AppId={{8D7F2B3A-4C9E-4F1D-9A2B-1E7B9C0D4A11}
AppName=ITFix Pro
AppVersion=1.1.0
AppPublisher=ITFix Pro
DefaultDirName={localappdata}\ITFixPro
DefaultGroupName=ITFix Pro
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=yes
OutputDir=output
OutputBaseFilename=ITFixPro_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ITFixPro.exe

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "..\dist\ITFixPro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ITFix Pro"; Filename: "{app}\ITFixPro.exe"
Name: "{group}\Uninstall ITFix Pro"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ITFix Pro"; Filename: "{app}\ITFixPro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ITFixPro.exe"; Description: "Launch ITFix Pro"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\ITFixPro"

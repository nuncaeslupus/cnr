; Inno Setup script: installs CNr per machine, with a Start menu shortcut and the example config.
#define Version "2.0.0"
[Setup]
AppName=CNr
AppVersion={#Version}
DefaultDirName={autopf}\CNr
DefaultGroupName=CNr
OutputDir=..\dist
OutputBaseFilename=CNr-instalador-{#Version}
SetupIconFile=cnr.ico
PrivilegesRequired=admin
[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
[Files]
Source: "..\dist\CNr\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\config.ejemplo.toml"; DestDir: "{commonappdata}\CNr"
Source: "..\config.ejemplo.toml"; DestDir: "{commonappdata}\CNr"; DestName: "config.toml"; Flags: onlyifdoesntexist
[Icons]
Name: "{group}\CNr"; Filename: "{app}\CNr.exe"
Name: "{autodesktop}\CNr"; Filename: "{app}\CNr.exe"; Tasks: escritorio
[Tasks]
Name: escritorio; Description: "Crear un acceso directo en el escritorio"

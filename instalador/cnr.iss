; Inno Setup script: installs CNr per machine, with a Start menu shortcut and the example config.
; construir.ps1 passes /DVersion from cnr.__version__.
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppName=CNr
AppVersion={#Version}
AppPublisher=Ivan Marcos
AppPublisherURL=https://github.com/nuncaeslupus/cnr
UninstallDisplayIcon={app}\CNr.exe
WizardStyle=modern
LicenseFile=..\LICENSE
DefaultDirName={autopf}\CNr
DefaultGroupName=CNr
OutputDir=..\dist
OutputBaseFilename=CNr-instalador-{#Version}
SetupIconFile=cnr.ico
PrivilegesRequired=admin
[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
[Dirs]
; Users must be able to write the reviewed-tables snapshot next to config.toml.
Name: "{commonappdata}\CNr"; Permissions: users-modify
[Files]
Source: "..\dist\CNr\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\config.ejemplo.toml"; DestDir: "{commonappdata}\CNr"
Source: "..\config.ejemplo.toml"; DestDir: "{commonappdata}\CNr"; DestName: "config.toml"; Flags: onlyifdoesntexist
[Icons]
Name: "{group}\CNr"; Filename: "{app}\CNr.exe"
Name: "{autodesktop}\CNr"; Filename: "{app}\CNr.exe"; Tasks: escritorio
[Tasks]
Name: escritorio; Description: "Crear un acceso directo en el escritorio"

; Makes MSIView-Setup.exe with Inno Setup. It installs for one user, so no administrator password is needed.
; iscc /DVersion=1.5 packaging\installer.iss
[Setup]
AppId={{B2C7A9D4-3E51-4F0B-8A6D-91C4E7F2D608}
AppName=MSIView
AppVersion={#Version}
AppVerName=MSIView {#Version} (beta)
AppPublisher=thealchemist26
AppPublisherURL=https://github.com/thealchemist26/MSIView-MassSpecImaging-Software
DefaultDirName={autopf}\MSIView
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SourceDir=..
OutputDir=dist
OutputBaseFilename=MSIView-Setup
SetupIconFile=packaging\icon.ico
UninstallDisplayIcon={app}\MSIView.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[Files]
Source: "dist\MSIView\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MSIView"; Filename: "{app}\MSIView.exe"
Name: "{autodesktop}\MSIView"; Filename: "{app}\MSIView.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MSIView.exe"; Description: "Open MSIView"; Flags: nowait postinstall skipifsilent

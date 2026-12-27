#ifndef AppVersion
  #error AppVersion must be supplied with /DAppVersion=x.y.z
#endif

[Setup]
AppId={{C78E473E-75BD-4F15-A5F2-46CEBA7506E5}
AppName=MTG Collection Tracker
AppVersion={#AppVersion}
AppPublisher=MTG Collection Tracker
DefaultDirName={localappdata}\Programs\MTG Collection Tracker
DefaultGroupName=MTG Collection Tracker
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\release\windows
OutputBaseFilename=MTG-Collection-Tracker-Setup
SetupIconFile=..\..\assets\app_icon.ico
UninstallDisplayIcon={app}\MTG Collection Tracker.exe
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\dist\MTG Collection Tracker.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\release\vendor\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\packaging\third_party\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\MTG Collection Tracker"; Filename: "{app}\MTG Collection Tracker.exe"
Name: "{autodesktop}\MTG Collection Tracker"; Filename: "{app}\MTG Collection Tracker.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MTG Collection Tracker.exe"; Description: "Launch MTG Collection Tracker"; Flags: nowait

#ifndef StudioBundle
#define StudioBundle "bundle"
#endif
#ifndef StudioShell
#define StudioShell "target\release\pygmalion-studio.exe"
#endif
[Setup]
CloseApplications=no
DiskSpanning=yes
DiskSliceSize=2000000000
AppName=Pygmalion Studio Preview
AppVersion=0.10.13
AppId=PygmalionStudioLocalPreview
DefaultDirName={localappdata}\Programs\Pygmalion Studio Preview
DefaultGroupName=Pygmalion Studio Preview
PrivilegesRequired=lowest
Uninstallable=not IsolatedCheck
CreateUninstallRegKey=not IsolatedCheck
UsePreviousAppDir=no
OutputBaseFilename=Pygmalion-Studio-AI-0.10.13-x64
OutputDir=..\..\..\outputs
SetupIconFile=icons\icon.ico
UninstallDisplayIcon={app}\pygmalion-studio.exe
Compression=lzma2/fast
SolidCompression=yes
ArchitecturesAllowed=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes
AllowNoIcons=yes
MinVersion=10.0
[Files]
Source: "{#StudioShell}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StudioBundle}\*"; DestDir: "{app}"; Excludes: ".gitkeep,*.pyc,__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{group}\Pygmalion Studio Preview"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Check: not IsolatedCheck
Name: "{userdesktop}\Pygmalion Studio Preview"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Description: "Open Pygmalion Studio"; Flags: nowait postinstall skipifsilent
[Code]
function IsolatedCheck: Boolean;
begin
  Result := ExpandConstant('{param:StudioTest|0}') = '1';
end;

; Pygmalion Studio 纯原生桌面工作台安装脚本（Inno Setup 6）
; 唯一桌面壳为 native/studio 构建的 pygmalion-studio.exe（零本地 Web 前端 / 零 WebView）。
; 可用 /DStudioBundle=... /DStudioShell=... 覆盖默认路径（CI 传绝对路径）。
#ifndef StudioBundle
#define StudioBundle "..\desktop\bundle"
#endif
#ifndef StudioShell
#define StudioShell "..\native\studio\target\release\pygmalion-studio.exe"
#endif
[Setup]
CloseApplications=no
DiskSpanning=yes
DiskSliceSize=2000000000
AppName=Pygmalion Studio
AppVersion=0.10.18
AppId=PygmalionStudioLocalPreview
DefaultDirName={code:GetDefaultInstallDir}
DefaultGroupName=Pygmalion Studio
PrivilegesRequired=lowest
Uninstallable=not IsolatedCheck
CreateUninstallRegKey=not IsolatedCheck
UsePreviousAppDir=no
OutputBaseFilename=Pygmalion-Studio-{#SetupSetting("AppVersion")}-x64
OutputDir=..\dist\installer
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
Source: "{#StudioShell}"; DestDir: "{app}"; DestName: "pygmalion-studio.exe"; Flags: ignoreversion
Source: "{#StudioBundle}\*"; DestDir: "{app}"; Excludes: ".gitkeep,*.pyc,__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\Pygmalion Studio"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Check: not IsolatedCheck
Name: "{userdesktop}\Pygmalion Studio"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Description: "Open Pygmalion Studio"; Flags: nowait postinstall skipifsilent
[Code]
function GetDefaultInstallDir(Param: String): String;
var
  LocalAppData: String;
begin
  // Read the environment first. This avoids ExpandConstant('{localappdata}')
  // and therefore does not depend on a healthy Shell Folders registry entry.
  LocalAppData := Trim(GetEnv('LOCALAPPDATA'));
  if LocalAppData <> '' then
    Result := AddBackslash(LocalAppData) + 'Programs\Pygmalion Studio'
  else begin
    // Some managed Windows profiles omit LOCALAPPDATA even though the
    // conventional per-user location is available.
    LocalAppData := Trim(GetEnv('USERPROFILE'));
    if LocalAppData <> '' then
      Result := AddBackslash(LocalAppData) + 'AppData\Local\Programs\Pygmalion Studio'
    else begin
      // Keep the last fallback inside a guarded block. A broken ShellFolder
      // mapping must produce a usable default, rather than aborting setup.
      try
        LocalAppData := Trim(ExpandConstant('{tmp}'));
      except
        LocalAppData := '';
      end;
      if LocalAppData = '' then
        Result := 'Pygmalion Studio'
      else
        Result := AddBackslash(LocalAppData) + 'Pygmalion Studio';
    end;
  end;
end;

function IsolatedCheck: Boolean;
begin
  Result := ExpandConstant('{param:StudioTest|0}') = '1';
end;

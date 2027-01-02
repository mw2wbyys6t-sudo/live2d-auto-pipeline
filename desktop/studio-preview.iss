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
AppName=Pygmalion Studio
AppVersion=0.12.4
#ifdef StudioSign
; CI 正式发布传 /DStudioSign=1 与 --signtool=studio=...，编译期签名安装器本体、临时自复制体与卸载器。
; 本地开发不传 /DStudioSign 时不启用 SignTool，无需证书即可构建。
SignTool=studio
SignedUninstaller=yes
#endif
AppId=PygmalionStudio
DefaultDirName={localappdata}\Programs\Pygmalion Studio
DefaultGroupName=Pygmalion Studio
PrivilegesRequired=lowest
Uninstallable=not IsolatedCheck
CreateUninstallRegKey=not IsolatedCheck
UsePreviousAppDir=no
UsePreviousGroup=no
UsePreviousTasks=no
UsePreviousSetupType=no
UsePreviousLanguage=no
OutputBaseFilename=Pygmalion-Studio-{#SetupSetting("AppVersion")}-x64
OutputDir=..\dist\installer
SetupIconFile=icons\icon.ico
UninstallDisplayIcon={app}\Pygmalion.ico
#ifdef LocalFastBuild
Compression=none
SolidCompression=no
#else
Compression=lzma2/fast
SolidCompression=yes
#endif
ArchitecturesAllowed=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes
AllowNoIcons=no
MinVersion=10.0
[Files]
Source: "{#StudioShell}"; DestDir: "{app}"; DestName: "pygmalion-studio.exe"; Flags: ignoreversion
Source: "{#StudioBundle}\*"; DestDir: "{app}"; Excludes: ".gitkeep,*.pyc,__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "icons\icon.ico"; DestName: "Pygmalion.ico"; DestDir: "{app}"; Flags: ignoreversion
[InstallDelete]
; 覆盖安装时先清掉旧的程序目录内容，避免旧版模型/字节码/测试残留混入新包。
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\pycache"
Type: files; Name: "{app}\*.exe"
Type: files; Name: "{app}\*.dll"
Type: files; Name: "{app}\*.json"
Type: files; Name: "{app}\LICENSE"
Type: files; Name: "{app}\NOTICE"
[Registry]
; 清掉旧预览安装留下的卸载登记；新版本不读取旧版本保存在注册表/本地的信息。
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\PygmalionStudioLocalPreview_is1"; Flags: deletekey
[INI]
Filename: "{app}\studio-stable.ini"; Section: "updates"; Key: "channel"; String: "stable"; Check: not IsolatedCheck; Flags: uninsdeleteentry uninsdeletesectionifempty
[UninstallDelete]
Type: files; Name: "{app}\studio-stable.ini"
[Icons]
Name: "{group}\Pygmalion Studio"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Pygmalion.ico"; Check: not IsolatedCheck
Name: "{userdesktop}\Pygmalion Studio"; Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Pygmalion.ico"; Tasks: desktopicon; Check: not IsolatedCheck
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Check: not IsolatedCheck
[Run]
Filename: "{app}\pygmalion-studio.exe"; WorkingDir: "{app}"; Description: "Open Pygmalion Studio"; Check: not IsolatedCheck; Flags: nowait postinstall skipifsilent
[Code]
function OpenProcess(Access: Cardinal; Inherit: Boolean; Pid: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Millis: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function InitializeSetup: Boolean;
var Pid: Integer;
    ProcessHandle: THandle;
begin
  Result := True;
  Pid := StrToIntDef(ExpandConstant('{param:StudioWait|0}'), 0);
  if Pid <= 0 then Exit;
  ProcessHandle := OpenProcess($00100000, False, Pid);
  if ProcessHandle = 0 then Exit;
  Result := WaitForSingleObject(ProcessHandle, 90000) = 0;
  CloseHandle(ProcessHandle);
end;

function IsolatedCheck: Boolean;
begin
  Result := ExpandConstant('{param:StudioTest|0}') = '1';
end;

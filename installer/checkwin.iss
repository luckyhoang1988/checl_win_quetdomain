; Inno Setup 6 — bộ cài PFVN Check Win.
; Build: ISCC.exe installer\checkwin.iss (chạy SAU khi PyInstaller ra dist\PFVN_CheckWin\).
; Đường dẫn trong file này tương đối với thư mục installer\.

#define MyAppName "PFVN Check Win"
#define MyAppVersion "1.3.0"
#define MyAppPublisher "PFVN IT"
#define MyAppExeName "PFVN_CheckWin.exe"

[Setup]
AppId={{37A056E0-3DC9-49C5-9879-BA42A2873AF1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; App cần admin (sfc/DISM/SMART) nên bộ cài cũng yêu cầu admin
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
OutputDir=Output
OutputBaseFilename=PFVN_CheckWin_Setup_{#MyAppVersion}
SetupIconFile=..\assets\checkwin.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\PFVN_CheckWin\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent shellexec

; Uninstall: KHÔNG xóa %LOCALAPPDATA%\PFVN_CheckWin (giữ lịch sử quét/DB của người dùng).

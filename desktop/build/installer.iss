; Inno Setup 설정: dist\MoaFinder 폴더를 설치 파일 하나로 만든다. 관리자 권한 없이 사용자 폴더에 설치한다.
#define AppVer GetEnv("MOA_VERSION")
#if AppVer == ""
  #define AppVer "0.1.0"
#endif
#define Edition GetEnv("MOA_EDITION")
#if Edition == "work"
  #define SrcDir "..\dist-work\MoaFinder"
  #define OutName "Moa-Work-Setup"
#else
  #define SrcDir "..\dist\MoaFinder"
  #define OutName "Moa-Setup"
#endif
[Setup]
AppId={{6C0B7B1E-5C0E-4E0A-9D2B-5A3B8C1F7E21}
AppName=모아
AppVersion={#AppVer}
AppPublisher=MoaFinder
DefaultDirName={localappdata}\Programs\MoaFinder
DefaultGroupName=모아
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename={#OutName}-{#AppVer}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=모아
SetupIconFile=moafinder.ico
UninstallDisplayIcon={app}\MoaFinder.exe
CloseApplications=force
RestartApplications=no

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로 가기 만들기"; Flags: unchecked

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
; 이름을 바꾸기 전(모아찾기)의 바로 가기를 지운다
Type: files; Name: "{group}\모아찾기.lnk"
Type: files; Name: "{userdesktop}\모아찾기.lnk"

[Icons]
Name: "{group}\모아"; Filename: "{app}\MoaFinder.exe"
Name: "{userdesktop}\모아"; Filename: "{app}\MoaFinder.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MoaFinder.exe"; Description: "모아 실행"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM MoaFinder.exe"; Flags: runhidden; RunOnceId: "StopMoa"

[Code]
// 모아가 켜져 있으면(트레이에 숨어 있어도) 파일을 바꿀 수 없어 설치가 실패한다. 설치 전에 끝낸다.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM MoaFinder.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1200);
  Result := '';
end;

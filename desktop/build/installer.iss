; Inno Setup 설정: dist\MoaFinder 폴더를 설치 파일 하나로 만든다. 관리자 권한 없이 사용자 폴더에 설치한다.
#define AppVer GetEnv("MOA_VERSION")
#if AppVer == ""
  #define AppVer "0.1.0"
#endif
#define Edition GetEnv("MOA_EDITION")
#if Edition == "work"
  #define SrcDir "..\dist-work\MoaFinder"
  #define OutName "MoaFinder-Work-Setup"
#else
  #define SrcDir "..\dist\MoaFinder"
  #define OutName "MoaFinder-Setup"
#endif
[Setup]
AppId={{6C0B7B1E-5C0E-4E0A-9D2B-5A3B8C1F7E21}
AppName=모아찾기
AppVersion={#AppVer}
AppPublisher=MoaFinder
DefaultDirName={localappdata}\Programs\MoaFinder
DefaultGroupName=모아찾기
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename={#OutName}-{#AppVer}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=모아찾기

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로 가기 만들기"; Flags: unchecked

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\모아찾기"; Filename: "{app}\MoaFinder.exe"
Name: "{userdesktop}\모아찾기"; Filename: "{app}\MoaFinder.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MoaFinder.exe"; Description: "모아찾기 실행"; Flags: nowait postinstall skipifsilent

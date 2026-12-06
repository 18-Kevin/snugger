; Snugger installer. Build with:
;   python scripts\build_windows.py --installer
; Requires Inno Setup 6.3 or newer (ISCC.exe on PATH or in LOCALAPPDATA).

#ifndef MyAppVersion
  #define MyAppVersion "1.1.5-dev"
#endif
#define MyAppName "Snugger"
#define MyAppPublisher "Snugger"
#define MyAppExeName "Snugger.exe"

[Setup]
AppId={{4F7A3C2E-6C1B-4B7E-9D0A-8E5F3B61C9A2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\Snugger
DefaultGroupName=Snugger
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Snugger-{#MyAppVersion}-installer
SetupIconFile=..\assets\snugger.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
#if Ver >= EncodeVer(7, 0, 0)
SetupArchitecture=x64
#endif
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
AppMutex=Snugger.DesktopAssistant
UsePreviousAppDir=yes
LicenseFile=..\LICENSE
InfoBeforeFile=..\packaging\installer-notes.txt
ChangesAssociations=no
SetupLogging=yes
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\Snugger\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Snugger"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\Snugger"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Start Snugger"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Only logs and caches that the installed program itself may leave behind.
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\cache"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Answer: Integer;
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  if UninstallSilent then
    Exit;
  if not DirExists(ExpandConstant('{localappdata}\Snugger')) then
    Exit;
  Answer := MsgBox(
    'Also remove Snugger''s settings, keys, conversations, tasks and local mail cache?' + #13#10 + #13#10 +
    'Choose No to keep them for a future install. This cannot be undone. ' +
    'Documents\Snugger is never removed.',
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2);
  if Answer = IDYES then
    DelTree(ExpandConstant('{localappdata}\Snugger'), True, True, True);
end;

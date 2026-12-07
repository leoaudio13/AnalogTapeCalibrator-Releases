; AnalogTapeCalibrator - Windows installer (Inno Setup 6.3+ or 7). Built automatically by build_windows.bat:
;   ISCC.exe /DMyAppVersion=X.Y.Z "/DSrcDir=<app folder>" installer\AnalogTapeCalibrator.iss
; Double-click and it installs: current user only (no admin / UAC prompt), Start menu + Desktop shortcuts,
; an uninstaller (Settings > Apps > AnalogTapeCalibrator, or Start menu), then offers to open the app.
; Installing a newer version over an older one upgrades it in place; a running AnalogTapeCalibrator is closed first
; (installer and uninstaller), so the files can always be replaced.
; Measurements (Documents\AnalogTapeCalibrator) and settings are kept when uninstalling.
; The in-app updater runs it as: Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS
; Clarity Productions - Engineered for Clarity.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef SrcDir
  #define SrcDir "..\dist\AnalogTapeCalibrator"
#endif
#define MyAppName "AnalogTapeCalibrator"
#define MyAppExe "AnalogTapeCalibrator.exe"

[Setup]
AppId={{D5913D01-6FF4-41F1-84C2-21DF1CB31CF3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Clarity Productions
AppPublisherURL=https://www.facebook.com/ClarityProductionsVietnam
AppSupportURL=https://www.facebook.com/ClarityProductionsVietnam
AppCopyright=Copyright (C) 2026 Leo Ngo - Clarity Productions
AppComments=Analog tape machine alignment. Designed and developed by Leo Ngo - Engineered for Clarity.
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany=Clarity Productions
VersionInfoDescription={#MyAppName} Setup
VersionInfoCopyright=Copyright (C) 2026 Leo Ngo - Clarity Productions
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
; per-user install: %LOCALAPPDATA%\Programs\AnalogTapeCalibrator, no administrator rights needed
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; no questions: no welcome / folder / start-menu pages - one "Install" click, then "Finish"
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
ShowLanguageDialog=no
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
WizardImageFile=..\assets\setup_side.bmp,..\assets\setup_side_2x.bmp
WizardSmallImageFile=..\assets\setup_small.bmp,..\assets\setup_small_2x.bmp
OutputBaseFilename=AnalogTapeCalibrator-{#MyAppVersion}-Windows-Setup
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
FinishedHeadingLabel=AnalogTapeCalibrator is installed
FinishedLabelNoIcons=[name/ver] is ready.%n%nClarity Productions - Engineered for Clarity.
FinishedLabel=[name/ver] is ready - open it from the Desktop or the Start menu.%n%nTo remove it later: Settings > Apps > AnalogTapeCalibrator > Uninstall.%n%nClarity Productions - Engineered for Clarity.

[InstallDelete]
; remove the previous version's libraries before copying the new ones
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SrcDir}\*"; Excludes: "unins*.*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Comment: "Analog tape machine alignment - Engineered for Clarity."
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"; Comment: "Remove {#MyAppName} from this PC"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Comment: "Analog tape machine alignment - Engineered for Clarity."

[Run]
; normal install: "Open AnalogTapeCalibrator" on the last page
Filename: "{app}\{#MyAppExe}"; Description: "Open {#MyAppName}"; Flags: nowait postinstall skipifsilent
; silent install by the in-app updater (/VERYSILENT): start the new version again
Filename: "{app}\{#MyAppExe}"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
; files the app itself may have left in its install folder
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"

[Code]
{ Close a running AnalogTapeCalibrator before files are replaced or removed: first a normal close
  (like clicking X), then force it if it is still running. taskkill returns 0 when it found the app. }
procedure CloseRunningApp();
var
  Code: Integer;
begin
  if Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "{#MyAppExe}"', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) then
  begin
    Sleep(1500);
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#MyAppExe}"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(500);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseRunningApp();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  CloseRunningApp();
  Result := True;
end;

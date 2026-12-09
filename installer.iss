; Inno Setup script for ShahmatAnalyst (https://jrsoftware.org/isinfo.php)
; Installs for the current user only - no administrator rights needed.
#define AppVer "1.1.3"

[Setup]
AppId={{9D4E2A71-5B3C-4F8E-A6D2-1C7B8E3F5A49}
AppName=ShahmatAnalyst
AppVersion={#AppVer}
AppPublisher=ShahmatAnalyst
DefaultDirName={localappdata}\Programs\ShahmatAnalyst
DefaultGroupName=ShahmatAnalyst
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=ShahmatAnalyst-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\ShahmatAnalyst.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; always show the welcome page, also when updating an existing install
DisableWelcomePage=no
AppVerName=ShahmatAnalyst {#AppVer}
; updating over an installed copy: close the running program, keep the folder, skip the extra pages
CloseApplications=force
RestartApplications=no
DisableDirPage=auto

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
#if FileExists(AddBackslash(CompilerPath) + "Languages\Hebrew.isl")
Name: "hebrew"; MessagesFile: "compiler:Languages\Hebrew.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\ShahmatAnalyst\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; older versions were one big exe with the files inside - clear leftovers of the folder layout before installing
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\ShahmatAnalyst"; Filename: "{app}\ShahmatAnalyst.exe"
Name: "{group}\{cm:UninstallProgram,ShahmatAnalyst}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ShahmatAnalyst"; Filename: "{app}\ShahmatAnalyst.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ShahmatAnalyst.exe"; Description: "{cm:LaunchProgram,ShahmatAnalyst}"; Flags: nowait postinstall skipifsilent
; a silent update started from inside the program reopens it by itself
Filename: "{app}\ShahmatAnalyst.exe"; Flags: nowait; Check: WizardSilent

[Code]
function IsUpgrade(): Boolean;
var K: String;
begin
  K := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{9D4E2A71-5B3C-4F8E-A6D2-1C7B8E3F5A49}_is1';
  Result := RegKeyExists(HKCU, K) or RegKeyExists(HKLM, K);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { an update only needs: welcome -> install -> finish }
  Result := IsUpgrade() and ((PageID = wpSelectTasks) or (PageID = wpReady));
end;

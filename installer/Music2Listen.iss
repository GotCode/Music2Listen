; Music2Listen - standard Windows installer (Inno Setup 6.3+)
; Build: open this file in Inno Setup Compiler and press Ctrl+F9 (or: ISCC.exe Music2Listen.iss)
; Output: ..\dist\Music2Listen-Setup-<version>.exe
;
; The wizard copies the app, creates Start Menu/Desktop shortcuts and the Apps & features
; entry (with uninstaller). Component setup (Python, FFmpeg, Deno via winget + the app's
; Python environment) is done by install.ps1 -RuntimeOnly, run hidden at the end of setup.

#define AppName      "Music2Listen"
#define AppVersion   "4.2.0"
#define AppPublisher "Code4Food"
#define AppExeArgs   "--window"

[Setup]
; Never change AppId: Windows uses it to recognise upgrades of the same app
AppId={{269C31B1-BD4A-414F-8F6D-108E15793AAF}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppComments=Play YouTube videos and playlists and save them as MP3 or MP4
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup
; Per-user install, no administrator rights needed
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=music2listen.ico
UninstallDisplayIcon={app}\music2listen.ico
UninstallDisplayName={#AppName}
WizardStyle=modern
WizardImageFile=wizard-164.bmp,wizard-328.bmp
WizardSmallImageFile=wizard-small-55.bmp,wizard-small-110.bmp
Compression=lzma2
SolidCompression=yes
MinVersion=10.0
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "installdeps"; Description: "Download and install missing components (Python, FFmpeg, Deno) from their official sources with winget. By continuing you accept their license terms."; GroupDescription: "Required components:"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\app.py";           DestDir: "{app}"; Flags: ignoreversion
Source: "..\desktop.py";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\config.py";        DestDir: "{app}"; Flags: ignoreversion
Source: "..\settings.py";      DestDir: "{app}"; Flags: ignoreversion
Source: "..\urls.py";          DestDir: "{app}"; Flags: ignoreversion
Source: "..\jobs.py";          DestDir: "{app}"; Flags: ignoreversion
Source: "..\media.py";         DestDir: "{app}"; Flags: ignoreversion
Source: "..\updater.py";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\captions.py";      DestDir: "{app}"; Flags: ignoreversion
Source: "..\id3lite.py";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\library.py";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\logbook.py";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\tracks.py";        DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md";        DestDir: "{app}"; Flags: ignoreversion
Source: "..\ARCHITECTURE.md";  DestDir: "{app}"; Flags: ignoreversion
Source: "..\static\*";         DestDir: "{app}\static"; Flags: ignoreversion recursesubdirs
Source: "music2listen.ico";    DestDir: "{app}"; Flags: ignoreversion
Source: "install.ps1";         DestDir: "{app}\installer"; Flags: ignoreversion
; extracted to a temp folder before installing, to stop running copies
Source: "install.ps1";         Flags: dontcopy

[InstallDelete]
; remove the old script-installer's own uninstaller and launcher
Type: files; Name: "{app}\uninstall.ps1"
Type: files; Name: "{app}\Music2Listen.cmd"
Type: filesandordirs; Name: "{app}\__pycache__"

[Registry]
; remove the Apps & features entry left by the earlier script installer (Setup.cmd)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\Music2Listen"; ValueType: none; Flags: deletekey

[Icons]
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app.py"" {#AppExeArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\music2listen.ico"; Comment: "Play YouTube videos and playlists and save them as MP3 or MP4"
Name: "{autoprograms}\{#AppName}\Uninstall {#AppName}"; Filename: "{uninstallexe}"; IconFilename: "{app}\music2listen.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app.py"" {#AppExeArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\music2listen.ico"; Comment: "Play YouTube videos and playlists and save them as MP3 or MP4"; Tasks: desktopicon

[Run]
Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app.py"" {#AppExeArgs}"; WorkingDir: "{app}"; Description: "Launch {#AppName}"; Flags: postinstall nowait skipifsilent; Check: RuntimeReady

[UninstallRun]
; stop the app if it is running, so its files can be removed
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ""Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -like '{app}\*' } | Stop-Process -Force"""; Flags: runhidden waituntilterminated; RunOnceId: "StopMusic2Listen"

[UninstallDelete]
; files the app creates at run time (your saved music is never touched)
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\settings.json"
Type: files; Name: "{app}\Music2Listen.log"
Type: filesandordirs; Name: "{localappdata}\{#AppName}"
Type: dirifempty; Name: "{app}"

[Messages]
FinishedLabel=Setup has installed [name] on your computer. Open it from the Start Menu or the Desktop icon.

[Code]
var
  RuntimeOk: Boolean;

function PowerShellExe(): String;
begin
  Result := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
end;

function RuntimeReady(): Boolean;
begin
  Result := RuntimeOk;
end;

{ Before copying files: stop any running Music2Listen (installed copy, or an old run.bat window) }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  ExtractTemporaryFile('install.ps1');
  Exec(PowerShellExe(),
       '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\install.ps1') +
       '" -StopOnly -Yes -TargetDir "' + ExpandConstant('{app}') + '"',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

{ After copying files: check/install components and build the app's Python environment }
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Params: String;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Checking components and setting up Python packages...';
    WizardForm.FilenameLabel.Caption := 'This can take a few minutes the first time (downloads Python, FFmpeg, Deno if missing).';
    WizardForm.ProgressGauge.Style := npbstMarquee;
    Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer\install.ps1') +
              '" -RuntimeOnly -Yes -TargetDir "' + ExpandConstant('{app}') + '"';
    if not WizardIsTaskSelected('installdeps') then
      Params := Params + ' -SkipComponents';
    RuntimeOk := Exec(PowerShellExe(), Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
    WizardForm.ProgressGauge.Style := npbstNormal;
    if not RuntimeOk then
      MsgBox('{#AppName} was installed, but setting up its components did not finish (code ' + IntToStr(ResultCode) + ').' + #13#10#13#10 +
             'Details are in:' + #13#10 + ExpandConstant('{%TEMP}') + '\{#AppName}-install.log' + #13#10#13#10 +
             'Check your internet connection and run Setup again.', mbError, MB_OK);
  end;
end;

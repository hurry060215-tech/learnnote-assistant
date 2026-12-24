#define MyAppName "LearnNote"
#ifndef MyAppVersion
#define MyAppVersion "0.2.26"
#endif

[Setup]
AppId={{A173D688-10E4-46FB-8B34-596A9A9BD08E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=LearnNote
AppPublisherURL=https://hurry060215-tech.github.io/learnnote-assistant/
AppSupportURL=https://github.com/hurry060215-tech/learnnote-assistant/issues
AppUpdatesURL=https://github.com/hurry060215-tech/learnnote-assistant/releases/latest
VersionInfoCompany=LearnNote contributors
VersionInfoDescription=LearnNote local-first video learning assistant
LicenseFile=..\LICENSE
DefaultDirName=D:\LearnNote
DefaultGroupName=LearnNote
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=LearnNote-Setup-x64
SetupIconFile=..\assets\brand\learnnote.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\LearnNote.exe

[Files]
; The staged tree already contains the audited unpacked MV3 package.
; Only skip root user data. Packages such as cv2 have their own data folder.
Source: "..\dist\LearnNote\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "\data\*"

[Registry]
Root: HKCU; Subkey: "Software\Classes\learnnote"; ValueType: string; ValueData: "URL:LearnNote"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\learnnote"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\learnnote\DefaultIcon"; ValueType: string; ValueData: """{app}\LearnNote.exe"",0"
Root: HKCU; Subkey: "Software\Classes\learnnote\shell\open\command"; ValueType: string; ValueData: """{app}\LearnNote.exe"" --protocol ""%1"""

[Icons]
Name: "{group}\LearnNote"; Filename: "{app}\LearnNote.exe"
Name: "{autodesktop}\LearnNote"; Filename: "{app}\LearnNote.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts"

[Code]
var
  VerifiedUpgrade: Boolean;

function LearnNoteAttributes(FileName: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function PlainLocalPath(const FileName: String; WantDirectory: Boolean): Boolean;
var
  I: Integer;
  Attributes: Cardinal;
begin
  Result := False;
  if (Length(FileName) < 4) or (Copy(FileName, 2, 2) <> ':\') then Exit;
  { Check every parent before opening a file. Never enter a junction,
    a symlink or a different reparse target under the selected folder. }
  for I := 4 to Length(FileName) do
    if FileName[I] = '\' then
    begin
      Attributes := LearnNoteAttributes(Copy(FileName, 1, I - 1));
      if ((Attributes and $400) <> 0) or ((Attributes and $10) = 0) then Exit;
    end;
  Attributes := LearnNoteAttributes(FileName);
  if (Attributes and $400) <> 0 then Exit;
  Result := ((Attributes and $10) <> 0) = WantDirectory;
end;

function PlainLocalFile(const FileName: String): Boolean;
begin
  Result := PlainLocalPath(FileName, False);
end;

function MatchesKnownFile(const RelativeName, Digest: String): Boolean;
var
  Path: String;
begin
  Result := False;
  try
    Path := AddBackslash(ExpandConstant('{app}')) + RelativeName;
    if not PlainLocalFile(Path) then Exit;
    Result := CompareText(GetSHA256OfFile(Path), Digest) = 0;
  except
    Result := False;
  end;
end;

procedure RetireKnownFile(const RelativeName, Digest: String);
var
  Path: String;
begin
  if not MatchesKnownFile(RelativeName, Digest) then Exit;
  Path := AddBackslash(ExpandConstant('{app}')) + RelativeName;
  if PlainLocalFile(Path) then
    if not DeleteFile(Path) then Log('Left an unavailable legacy component in place.');
end;

procedure RetireEmptyDirectory(const RelativeName: String);
var
  Path: String;
begin
  Path := AddBackslash(ExpandConstant('{app}')) + RelativeName;
  { RemoveDir only removes an empty directory. Unknown contents stay put. }
  if PlainLocalPath(Path, True) then
    if not RemoveDir(Path) then Log('Preserved a nonempty or busy legacy directory.');
end;

{ Generated after all runtime files have been staged. Paths in the incoming
  release are never added to this exact-path and exact-hash inventory. }
#include "..\build\learnnote-retired.iss"

procedure CurStepChanged(CurStep: TSetupStep);
var
  Base: String;
begin
  if CurStep = ssInstall then
  begin
    VerifiedUpgrade := False;
    Base := AddBackslash(ExpandConstant('{app}'));
    try
      if PlainLocalFile(Base + 'LearnNote.exe') and
         PlainLocalFile(Base + 'unins000.exe') and PlainLocalFile(Base + 'unins000.dat') then
        VerifiedUpgrade := KnownEarlierRelease(GetSHA256OfFile(Base + 'LearnNote.exe'));
    except
      VerifiedUpgrade := False;
    end;
  end;
  { ssDone is reached only after successful installation. }
  if (CurStep = ssDone) and VerifiedUpgrade then RetireKnownFiles;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    if CompareText(ExtractFileDrive(WizardDirValue), 'C:') = 0 then
    begin
      MsgBox('LearnNote stores large video and model files. Choose D: or another non-system drive.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

; Inno Setup 6 script for Deney Tasarla Vi (per-user install, no admin rights).
; Saved as UTF-8 with a BOM: ISCC reads a script without one as ANSI (Turkish letters below).
; Built by packaging/build.ps1:  ISCC.exe /DMyAppVersion=2.0.0 packaging\installer.iss
; Input:  build\pyinstaller\dist\DeneyTasarlaVi\   (PyInstaller onedir output)
; Output: dist\DeneyTasarlaVi-Setup-<version>.exe

#ifndef MyAppVersion
  #define MyAppVersion "2.0.0"
#endif
#define MyAppName "Deney Tasarla Vi"
#define MyAppExeName "DeneyTasarlaVi.exe"
#define MyProgId "DeneyTasarlaVi.Project"
#define MyFileExt ".doeproj"

[Setup]
AppId={{A3D7F2C9-5B14-4E8A-B6D0-2F9C71E4835B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Fırat Tekmanlı
AppPublisherURL=https://github.com/toklutimur
AppSupportURL=https://github.com/toklutimur/deney-tasarla-vi
AppCopyright=Copyright (c) 2026 Fırat Tekmanlı
; MIT licence page; build.ps1 copies LICENSE to build\LICENSE.txt with a UTF-8 BOM (Inno reads a
; text file without one as ANSI, which would garble the Turkish letters of the name)
LicenseFile=..\build\LICENSE.txt
VersionInfoVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
OutputDir=..\dist
OutputBaseFilename=DeneyTasarlaVi-Setup-{#MyAppVersion}
SetupIconFile=deney_tasarla_vi.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\build\pyinstaller\dist\DeneyTasarlaVi\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; per-user file association (HKA = HKCU for a per-user install)
Root: HKA; Subkey: "Software\Classes\.doeproj"; ValueType: string; ValueName: ""; ValueData: "{#MyProgId}"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\{#MyProgId}"; ValueType: string; ValueName: ""; ValueData: "{#MyAppName} projesi"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\Applications\{#MyAppExeName}"; ValueType: none; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\Applications\{#MyAppExeName}\SupportedTypes"; ValueType: string; ValueName: "{#MyFileExt}"; ValueData: ""

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

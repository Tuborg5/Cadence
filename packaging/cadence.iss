; Inno Setup installer script for CADENCE (DAP-01)
; Build with: iscc /DMyAppVersion=0.1.0 packaging\cadence.iss

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif

[Setup]
AppId={{8F7B2D5C-4E12-4A9E-9B7A-3C8F0D2E1A01}
AppName=CADENCE
AppVersion={#MyAppVersion}
AppVerName=CADENCE {#MyAppVersion}
AppPublisher=Tobias Matzon
AppPublisherURL=https://github.com/Tuborg5/MusicPlayer
AppSupportURL=https://github.com/Tuborg5/MusicPlayer/issues
AppUpdatesURL=https://github.com/Tuborg5/MusicPlayer/releases
DefaultDirName={autopf}\CADENCE
DefaultGroupName=CADENCE
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=cadence-windows-x86_64-setup
SetupIconFile=..\cadence\assets\cadence.ico
UninstallDisplayIcon={app}\cadence.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\cadence.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\cadence\assets\cadence.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\CADENCE"; Filename: "{app}\cadence.exe"; IconFilename: "{app}\cadence.ico"
Name: "{group}\Uninstall CADENCE"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CADENCE"; Filename: "{app}\cadence.exe"; IconFilename: "{app}\cadence.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\cadence.exe"; Description: "{cm:LaunchProgram,CADENCE}"; Flags: nowait postinstall skipifsilent

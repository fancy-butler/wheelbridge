; Inno Setup script for Wheel Bridge. Built by CI: iscc /DAppVersion=x.y.z wheelbridge.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E2B6A0C-3F5B-4C8E-9C61-5B1E0F7A9D21}
AppName=Wheel Bridge
AppVersion={#AppVersion}
AppPublisher=Fancy Butler
AppPublisherURL=https://github.com/fancy-butler/wheelbridge
DefaultDirName={autopf}\Wheel Bridge
DefaultGroupName=Wheel Bridge
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=WheelBridge-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\WheelBridge.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\dist\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Wheel Bridge"; Filename: "{app}\WheelBridge.exe"
Name: "{group}\Wheel Bridge Probe"; Filename: "{app}\WheelBridgeProbe.exe"; WorkingDir: "{userdocs}"
Name: "{group}\Uninstall Wheel Bridge"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Wheel Bridge"; Filename: "{app}\WheelBridge.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\WheelBridge.exe"; Description: "Start Wheel Bridge"; Flags: nowait postinstall skipifsilent

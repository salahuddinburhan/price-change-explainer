; Inno Setup script (task 2.13). Compiled on the GitHub Actions windows-latest runner:
;   iscc /DAppVersion=1.0.0 installer\PriceChangeExplainer.iss
; Installs per user (no admin rights): %LOCALAPPDATA%\Programs\PriceChangeExplainer
; Settings, cache and logs live in %APPDATA%\PriceChangeExplainer and are kept on uninstall.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6F1E4B7A-7C2D-4E61-9A43-2B8F0C5D1E77}
AppName=Price Change Explainer
AppVersion={#AppVersion}
AppPublisher=Price Change Explainer
DefaultDirName={localappdata}\Programs\PriceChangeExplainer
DefaultGroupName=Price Change Explainer
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PriceChangeExplainer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
UninstallDisplayName=Price Change Explainer

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"
Name: "{group}\Uninstall Price Change Explainer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PriceChangeExplainer.exe"; Description: "Start Price Change Explainer"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if SuppressibleMsgBox('Remove your saved settings, API key, cache and logs?', mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(ExpandConstant('{userappdata}\PriceChangeExplainer'), True, True, True);
end;

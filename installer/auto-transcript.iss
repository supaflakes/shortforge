; Recette de l'installateur Windows (Inno Setup 6).
; Le dossier « build\Auto Transcript » est préparé avant par build_windows.py.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3C2A51-7B1E-4C5D-9A0E-2D6B4F1A7C93}
AppName=Auto Transcript
AppVersion={#AppVersion}
AppVerName=Auto Transcript {#AppVersion}
AppPublisher=Auto Transcript
AppPublisherURL=https://github.com/supaflakes/auto-transcript
; Installation dans le dossier de l'utilisateur : pas besoin de droits administrateur.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Auto Transcript
DefaultGroupName=Auto Transcript
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=AutoTranscript-Installateur-{#AppVersion}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\icone.ico
UninstallDisplayName=Auto Transcript
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\build\Auto Transcript\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; pythonw.exe : l'application s'ouvre dans sa fenêtre, sans fenêtre noire.
Name: "{group}\Auto Transcript"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; IconFilename: "{app}\icone.ico"; Comment: "Transcrire et sous-titrer vos vidéos"; AppUserModelID: "AutoTranscript.Application"
Name: "{group}\Désinstaller Auto Transcript"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Auto Transcript"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; IconFilename: "{app}\icone.ico"; Comment: "Transcrire et sous-titrer vos vidéos"; AppUserModelID: "AutoTranscript.Application"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; Description: "Lancer Auto Transcript"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Les modèles téléchargés (plusieurs Go) sont supprimés avec l'application.
Type: filesandordirs; Name: "{app}\modeles"
; Script DaVinci Resolve et dossier d'échange laissés par les versions 1.1 et 1.2.
Type: files; Name: "{userappdata}\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility\Auto Transcript.lua"
Type: filesandordirs; Name: "{userappdata}\Auto Transcript"

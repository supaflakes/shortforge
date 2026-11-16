; Recette de l'installateur Windows (Inno Setup 6).
; Le dossier « build\ShortForge » est préparé avant par build_windows.py.
; L'application s'appelait « Auto Transcript » jusqu'à la version 2.10 : l'identifiant
; (AppId) ne change pas, pour que ShortForge remplace l'ancienne installation (même
; dossier, modèles déjà téléchargés gardés) au lieu de s'installer à côté.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3C2A51-7B1E-4C5D-9A0E-2D6B4F1A7C93}
AppName=ShortForge
AppVersion={#AppVersion}
AppVerName=ShortForge {#AppVersion}
AppPublisher=ShortForge
AppPublisherURL=https://github.com/supaflakes/shortforge
; Installation dans le dossier de l'utilisateur : pas besoin de droits administrateur.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ShortForge
DefaultGroupName=ShortForge
DisableProgramGroupPage=yes
; Menu Démarrer : le dossier « ShortForge », pas celui de l'ancien nom.
UsePreviousGroup=no
OutputDir=..\dist
OutputBaseFilename=ShortForge-Installateur-{#AppVersion}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\icone.ico
UninstallDisplayName=ShortForge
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
Source: "..\build\ShortForge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; pythonw.exe : l'application s'ouvre dans sa fenêtre, sans fenêtre noire.
Name: "{group}\ShortForge"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; IconFilename: "{app}\icone.ico"; Comment: "Transcrire et sous-titrer vos vidéos"; AppUserModelID: "AutoTranscript.Application"
Name: "{group}\Désinstaller ShortForge"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ShortForge"; Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; IconFilename: "{app}\icone.ico"; Comment: "Transcrire et sous-titrer vos vidéos"; AppUserModelID: "AutoTranscript.Application"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-B -m autotranscript"; WorkingDir: "{app}"; Description: "Lancer ShortForge"; Flags: postinstall nowait skipifsilent

[InstallDelete]
; Mise à jour : l'ancien programme est retiré avant d'installer le nouveau, pour ne
; pas garder de vieux fichiers Python (bibliothèques ou code supprimés depuis).
; Seuls les dossiers du programme sont concernés : les modèles téléchargés
; ({app}\modeles) et les données de l'utilisateur (autre dossier) sont gardés.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\autotranscript"
; Raccourcis de l'ancien nom (Auto Transcript), remplacés par ceux de ShortForge.
Type: filesandordirs; Name: "{autoprograms}\Auto Transcript"
Type: files; Name: "{autodesktop}\Auto Transcript.lnk"

[UninstallDelete]
; Les modèles téléchargés (plusieurs Go) sont supprimés avec l'application.
Type: filesandordirs; Name: "{app}\modeles"
; Script DaVinci Resolve et dossier d'échange laissés par les versions 1.1 et 1.2.
Type: files; Name: "{userappdata}\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility\Auto Transcript.lua"
Type: filesandordirs; Name: "{userappdata}\Auto Transcript"

## Nouveautés de la version 2.8.0

- **Texte cliquable pour les fichiers audio** : le texte complet suit la lecture. Un clic
  sur un mot va à ce moment, un double-clic le corrige, une sélection de plusieurs mots
  corrige tout le passage (Ctrl+Z pour annuler). Les corrections sont reportées dans le
  texte exporté.
- **Sous-titres sur deux lignes** : un sous-titre trop large pour l'image passe à la ligne
  (une, deux ou trois lignes au plus, au choix) au lieu d'être réduit.
- **Repères TikTok, Instagram Reels, Facebook Reels, YouTube Shorts** : les zones de l'image
  souvent cachées par ces applications (boutons, légende, barres) s'affichent sur l'aperçu,
  pour placer le sous-titre au bon endroit.
- **Transcription par la carte graphique NVIDIA** (Windows) : installez « Accélération
  NVIDIA » dans la liste des modèles, et la transcription est plusieurs fois plus rapide.
- **Transcription par la puce Apple** (Mac à puce M1, M2, M3…) : utilisée automatiquement,
  bien plus rapide que le processeur.
- L'écran de progression indique ce qui fait le calcul (processeur, carte graphique NVIDIA
  ou puce Apple).
- **Corrections** : les corrections et les noms des personnes ne sont plus jamais perdus,
  deux transcriptions ouvertes coup sur coup ne se mélangent plus, les anciennes
  transcriptions retrouvent l'aperçu exact et la création de la vidéo, et un modèle dont le
  téléchargement a été coupé n'est plus installé abîmé.
- Et depuis la version 2.7.0 : corrections gardées avec la transcription, fichier lu là où
  il est, mots en couleur, création de la vidéo avec la carte graphique, notifications.

## Installer Auto Transcript sur Windows

1. Téléchargez le fichier **AutoTranscript-Installateur-….exe** ci-dessous (rubrique *Assets*).
2. Double-cliquez dessus.
   - Si Windows affiche « **Windows a protégé votre ordinateur** », cliquez sur
     **Informations complémentaires**, puis **Exécuter quand même**. Ce message apparaît
     parce que l'application n'est pas signée par un éditeur payant ; il est normal.
3. Suivez les étapes (aucun droit administrateur n'est nécessaire).
4. Lancez **Auto Transcript** depuis le menu Démarrer ou le raccourci du Bureau :
   l'application s'ouvre dans sa propre fenêtre. Fermez-la pour quitter.
5. Au premier lancement, téléchargez un modèle (*Whisper Large V3 Turbo* recommandé, 1,6 Go).

Tout est inclus : il n'est pas nécessaire d'installer Python.
Pour désinstaller : menu Démarrer › Auto Transcript › Désinstaller (les modèles
téléchargés sont supprimés en même temps).

Windows 10 ou 11, 64 bits. Prévoyez environ 2 Go d'espace libre avec le modèle recommandé.

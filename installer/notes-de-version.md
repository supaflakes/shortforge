## Nouveautés de la version 2.7.0

- **Corrections gardées** : les sous-titres corrigés à la main, les mots en couleur et le
  style sont enregistrés avec la transcription, et retrouvés en la rouvrant depuis l'accueil.
  Une correction du texte d'un sous-titre est aussi reportée dans le texte exporté (Texte,
  Word, Dialogue) ; Ctrl+Z l'annule partout.
- **Fichier lu là où il est** : dans la fenêtre de l'application, le fichier audio ou vidéo
  n'est plus copié (plus d'étape « Envoi »), et une transcription rouverte retrouve sa vidéo
  tant que le fichier n'a pas été déplacé.
- **Mots en couleur** : le pinceau à droite d'un sous-titre permet de mettre un mot clé en
  couleur, gardée dans la vidéo même pendant qu'il est prononcé.
- **Création de la vidéo avec la carte graphique** (NVIDIA, AMD, Intel, puce Apple) quand
  elle est disponible : bien plus rapide, qualité équivalente, repli automatique sur le
  processeur.
- **Prévenu quand c'est terminé** : un son, et une notification si la fenêtre n'est pas au
  premier plan.
- **Pas de mise en veille** pendant un calcul, et **confirmation avant de fermer**
  l'application pendant une transcription ou la création d'une vidéo.
- Et depuis la version 2.6.0 : lecteur audio avec forme d'onde, historique des
  transcriptions, annuler/rétablir, recherche dans le texte, couleur par personne, thème
  clair.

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

## Correction de la version 3.4.2

- Au lancement, la liste des modèles restait parfois vide (il fallait attendre ou relancer
  l'application) : la vérification de la carte NVIDIA, lente la première fois, bloquait
  l'application. Elle se fait maintenant à part : la liste affiche « Chargement des
  modèles… » le temps qu'il faut, puis les modèles, sans relancer.

## Correction de la version 3.4.1

- Dans la fenêtre de l'application, **« Enregistrer »** (la vidéo, les sous-titres, le texte,
  la miniature, une copie d'un morceau de musique) affichait l'erreur « *Fichier .mp4 (\*.mp4)
  is not a valid file filter* » au lieu d'ouvrir la fenêtre « Enregistrer sous ». C'est réglé.

## Nouveautés de la version 3.4.0

Des morceaux plus riches dans le module **Musique** :

- **Plan du morceau** : choisissez les étapes du morceau (*Montée progressive*, *Couplets et
  refrains*, *Montée et drop*, *Épique*…) ou écrivez les vôtres, pour un morceau qui évolue
  au lieu de tourner en rond. La musique reste toujours instrumentale.
- **Morceau de référence** : donnez un fichier audio (ou une vidéo) dont l'IA reprend le son
  (instruments, mixage, ambiance), sans sa mélodie.
- **Variantes** : un morceau vous plaît presque ? Le bouton *variante* en crée d'autres
  versions à partir du même point de départ, très proches ou assez différentes.
- **Refaire un passage** : un morceau est bon sauf à un endroit ? Choisissez le passage
  (de 3 secondes à 1 min 30), écoutez-le, et faites-le recréer, éventuellement avec une autre
  description. Le reste du morceau est gardé tel quel, et l'original reste dans la
  bibliothèque.
- **Versions détaillées** : *ACE-Step Détaillée* (carte graphique de 8 Go ou plus) et
  *ACE-Step XL Détaillée* (16 Go ou plus). Elles font 50 étapes de calcul au lieu de 8 : plus
  de détails et une description mieux suivie, mais beaucoup plus lentes.
- **Compositeur** : l'application dit si le « compositeur » (le modèle qui prépare la
  structure des morceaux) a pu travailler, et sinon pourquoi (pas de carte graphique, ou pas
  assez de mémoire). Les morceaux créés sans lui sont marqués dans la bibliothèque.

## Installer ShortForge sur Windows

1. Téléchargez le fichier **ShortForge-Installateur-….exe** ci-dessous (rubrique *Assets*).
2. Double-cliquez dessus.
   - Si Windows affiche « **Windows a protégé votre ordinateur** », cliquez sur
     **Informations complémentaires**, puis **Exécuter quand même**. Ce message apparaît
     parce que l'application n'est pas signée par un éditeur payant ; il est normal.
3. Suivez les étapes (aucun droit administrateur n'est nécessaire).
4. Lancez **ShortForge** depuis le menu Démarrer ou le raccourci du Bureau :
   l'application s'ouvre dans sa propre fenêtre. Fermez-la pour quitter.
5. Au premier lancement, téléchargez un modèle (*Whisper Large V3 Turbo* recommandé, 1,6 Go).

Tout est inclus : il n'est pas nécessaire d'installer Python.
Pour désinstaller : menu Démarrer › ShortForge › Désinstaller (les modèles
téléchargés sont supprimés en même temps).

Windows 10 ou 11, 64 bits. Prévoyez environ 2 Go d'espace libre avec le modèle recommandé.

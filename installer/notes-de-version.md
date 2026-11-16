## Nouveautés de la version 4.2.1

Une version de corrections et d'accélérations, sans nouveau bouton.

**Corrections importantes**

- Les corrections faites dans un **ancien projet rouvert** ne disparaissent plus quand on
  transcrit ensuite une nouvelle vidéo.
- Avec le **format vertical**, la miniature placée au début de la vidéo n'est plus coupée sur
  les côtés.
- L'image de la miniature suit maintenant les **corrections des sous-titres**.
- Ouvrir un autre projet juste après avoir cliqué sur **Créer la vidéo** ne crée plus la vidéo
  du mauvais projet.
- Une vidéo **annulée puis relancée** dans la file d'attente n'est plus transcrite deux fois, et
  les vidéos qui attendent **Créer toutes les vidéos** ne sont plus effacées trop tôt.
- Relancer **Créer la vidéo** pendant une création, ou cliquer deux fois sur **Créer toutes les
  vidéos**, ne provoque plus d'erreur.
- Si la **carte NVIDIA** manque de mémoire pendant une transcription, celle-ci reprend toute
  seule sur le processeur.

**Plus rapide**

- **Suivre le visage** est bien plus rapide sur la plupart des vidéos.
- Les vidéos d'**iPhone** (format H.265) sont créées environ 30 % plus vite.
- La lecture est plus fluide dans le module **Miniature** et avec le suivi du visage.
- Moins de mémoire utilisée pour lire le son des longues vidéos.

**Plus sûr**

- Un autre site ouvert dans votre navigateur ne peut plus rien demander à l'application.
- Les données (historique, styles, lexique) sont enregistrées de façon plus sûre, et les
  fichiers temporaires ou téléchargements abandonnés sont nettoyés.
- Le fichier journal garde la trace de la séance précédente (utile après un plantage).
- La mise à jour par l'installateur retire proprement l'ancienne version.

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

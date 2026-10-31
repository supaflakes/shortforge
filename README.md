# ShortForge

*Anciennement **Auto Transcript**.*

ShortForge est un atelier pour vos vidéos courtes, qui fonctionne entièrement sur votre
ordinateur. Chaque outil est un **module** : aujourd'hui **Sous-titres** (incrustés dans la
vidéo), **Transcription** (le texte en Texte, Word, Dialogue ou .srt), **Miniature** (l'image
de couverture de la vidéo) et **Musique** (des morceaux instrumentaux créés par une IA, sur
votre ordinateur). D'autres modules arriveront petit à petit : voix sans hésitations,
filtres.

Transformez un fichier **audio ou vidéo** en texte, directement sur votre ordinateur.
Rien n'est envoyé sur Internet : la transcription est faite par un modèle **Whisper**
(par exemple *Whisper Large V3 Turbo*) que l'application télécharge une seule fois.

*English: the interface is also available in English (**FR / EN** button at the bottom of
the left column of the home screen).*

Ce que l'application sait faire :

- transcrire un fichier audio (MP3, WAV, M4A…) ou vidéo (MP4, MOV, MKV…), ou
  **plusieurs fichiers à la suite** (file d'attente) ;
- **traduire en anglais** ce qui est dit, quelle que soit la langue parlée ;
- **relire et corriger le texte** d'un fichier audio en cliquant sur les mots : le texte
  suit la lecture, un double-clic corrige un mot, une sélection corrige un passage ;
- aller **plusieurs fois plus vite** avec la carte graphique NVIDIA (Windows) ou la puce
  Apple (Mac) ;
- **incruster des sous-titres animés dans une vidéo**, façon TikTok : le mot prononcé
  s'allume en couleur ou sur un fond de couleur, les mots peuvent apparaître un par un,
  chaque sous-titre apparaît en « pop », avec des styles prêts à l'emploi. Vous corrigez
  le texte (directement sur la vidéo si vous voulez), vous choisissez le style, et
  l'application crée la vidéo finale, en qualité identique à l'original ;
- **créer la miniature de la vidéo** (sa couverture), façon TikTok : vous choisissez une
  image de la vidéo (ou une image proposée), un style prêt à l'emploi ou un des vôtres, et
  votre titre (proposé d'après la transcription), en vertical 9:16 ou en horizontal 16:9 ;
  la miniature peut aussi être placée au tout début de la vidéo ;
- **créer de la musique instrumentale** pour vos vidéos, façon Suno : vous choisissez un style
  (lo-fi, cinématique, électro…) ou décrivez une ambiance, la durée et le tempo, et l'IA
  **ACE-Step** compose des morceaux uniques, libres de droits, rangés dans votre
  **bibliothèque** (écoute, recherche, favoris). La version du modèle est proposée d'après la
  puissance de votre ordinateur ;
- **distinguer les personnes** qui parlent (Personne 1, Personne 2…), et vous laisser
  les renommer (« Marie », « Paul »…) ;
- **signaler les mots douteux** (mal entendus, noms propres incertains, mots répétés) :
  vous les validez ou les corrigez en un clic, partout à la fois si besoin ;
- retenir vos **noms propres et mots rares** (lexique), pour que Whisper les écrive
  correctement (« Hotuarii » plutôt que « Hotu Ali ») ;
- **réécouter** le fichier dans l'application (forme d'onde, lecture au clavier), **rechercher**
  un mot ou une phrase et aller directement à ce moment ;
- garder un **historique** des transcriptions, pour rouvrir un texte sans refaire le calcul ;
- s'afficher **en français ou en anglais** ;

- exporter le texte en :
  - **Texte** (`.txt`) ;
  - **Word** (`.docx`) ;
  - **Dialogue** (`.txt`, une réplique par personne) ;
  - **Sous-titres** (`.srt`) à importer dans **DaVinci Resolve**, avec le nombre de mots
    par sous-titre que vous voulez (2 à 4 mots pour un style TikTok), en majuscules ou
    sans ponctuation si vous le souhaitez.

---

## 1. Installation

### Windows : l'installateur (le plus simple)

1. Ouvrez la page des [versions publiées (Releases)](https://github.com/supaflakes/shortforge/releases/latest)
   et téléchargez **ShortForge-Installateur-….exe**.
2. Double-cliquez dessus. Si Windows affiche « Windows a protégé votre ordinateur », cliquez sur
   **Informations complémentaires** puis **Exécuter quand même** (l'application n'est pas signée
   par un éditeur payant, ce message est normal).
3. Lancez **ShortForge** depuis le menu Démarrer ou le Bureau : l'application s'ouvre
   dans sa propre fenêtre. Pour la quitter, fermez simplement cette fenêtre.

Tout est inclus, il n'y a rien d'autre à installer. Passez directement à la partie 3.

Vous aviez **Auto Transcript** ? Installez simplement ShortForge : il remplace l'ancienne
application et garde vos modèles déjà téléchargés, vos projets récents, votre lexique et vos
réglages.

### Mac, Linux, ou Windows sans l'installateur

L'application a besoin de **Python**, un programme gratuit qui permet de la faire fonctionner.

1. Allez sur <https://www.python.org/downloads/> et installez **Python 3.12**
   (les versions 3.10 à 3.13 fonctionnent aussi).
   - **Sur Windows** : sur le premier écran de l'installation, cochez bien la case
     **« Add python.exe to PATH »**.
2. Téléchargez ce dossier (bouton vert **Code › Download ZIP** sur GitHub) et décompressez-le
   où vous voulez (par exemple dans *Documents*).

## 2. Lancer l'application (sans l'installateur)

Double-cliquez sur le fichier qui correspond à votre ordinateur :

| Ordinateur | Fichier à ouvrir |
|---|---|
| Windows | `Lancer-Windows.bat` |
| Mac | `Lancer-Mac.command` |
| Linux | `Lancer-Linux.sh` |

Une fenêtre noire (le « terminal ») s'ouvre, puis l'application s'ouvre dans sa propre
fenêtre (sur Linux, elle peut s'ouvrir dans votre navigateur internet).

- **La première fois**, l'installation des bibliothèques prend quelques minutes.
- **Laissez la fenêtre noire ouverte** pendant que vous utilisez l'application.
  Pour arrêter l'application, fermez la fenêtre de l'application ou la fenêtre noire.
- **Sur Mac**, si un message dit que le fichier « ne peut pas être ouvert », faites un
  **clic droit › Ouvrir** sur `Lancer-Mac.command`, puis confirmez.

## 3. Utilisation

**L'accueil et ses modules.** À gauche de l'accueil, une colonne avec les quatre modules :
**Sous-titres** (choisi au démarrage), **Transcription**, **Miniature** et **Musique**. Chaque
module a son propre espace, dans sa couleur (vert-jaune, bleu, orange, violet) : son nom, la zone
où déposer un fichier, ses projets récents et ses réglages. Le studio a la même colonne à gauche
(sans Musique), avec les mêmes couleurs. Le module choisi décide de ce que devient le fichier que
vous déposez :

- **Sous-titres** : la vidéo est transcrite, puis le studio s'ouvre sur ses sous-titres (un
  fichier audio s'ouvre sur sa transcription). C'est le choix du démarrage : glisser une vidéo
  sur l'accueil suffit, comme avant.
- **Transcription** : même chose, mais le studio s'ouvre sur le texte, à relire et à exporter.
- **Miniature** : pas de réglages ni de transcription, la vidéo s'ouvre **tout de suite** dans
  le module Miniature (voir la partie 5). Une vidéo qui a déjà un projet (miniature commencée,
  ou transcription) le retrouve, au lieu d'en créer un autre.
- **Musique** : ouvre l'atelier de musique (voir la partie 6).

En bas de la colonne : **Modèles** (les modèles de transcription et les réglages de
l'application), le bouton **FR / EN** et le bouton du thème.

Pour les sous-titres et la transcription :

1. **Téléchargez un modèle** : au premier lancement, les réglages proposent directement
   *Whisper Large V3 Turbo* (1,6 Go), le modèle recommandé. Les autres modèles se téléchargent
   (ou se suppriment) dans **« Gérer les modèles… »**, sous le choix du modèle. Le
   téléchargement ne se fait qu'une fois.
2. **Glissez votre fichier** audio ou vidéo dans la zone prévue (ou cliquez dessus pour le
   choisir). Vous pouvez en glisser **plusieurs d'un coup** : voir « Plusieurs fichiers à la
   suite », plus bas. Dans la fenêtre de l'application (Windows, Mac), le fichier est lu directement
   là où il est, sans copie : la transcription pourra être rouverte plus tard avec sa vidéo,
   tant que le fichier n'a pas été déplacé.
3. Choisissez la **langue** (ou laissez « Détection automatique »). Si vos fichiers
   contiennent des noms propres rares, ajoutez-les au **Lexique** (voir la partie 7).
   Pour obtenir le texte **en anglais** (une interview en espagnol, par exemple), activez
   **« Traduire en anglais »** : Whisper traduit pendant la transcription, et le texte, les
   sous-titres et les exports sont en anglais. *Whisper Large V3 Turbo* ne sait pas traduire :
   choisissez *Whisper Large V3* (le meilleur résultat) ou *Medium*. La traduction ne se fait
   que vers l'anglais.
4. Pour savoir qui parle, activez **« Distinguer les personnes qui parlent »**.
   Si vous connaissez le nombre de personnes, indiquez-le : le résultat sera bien plus fiable.
5. Cliquez sur **Lancer la transcription** et patientez. L'écran montre l'avancement, les
   grandes étapes (lecture, modèle, transcription, pauses, personnes), le temps écoulé,
   une estimation du temps restant, et ce qui fait le calcul (processeur, carte graphique
   NVIDIA ou puce Apple : voir la partie 9). Vous pouvez faire autre chose pendant ce temps : un
   son vous prévient quand c'est terminé, et une notification si la fenêtre n'est pas au
   premier plan (réglage **« Prévenir quand c'est terminé »**). L'ordinateur ne se met pas
   en veille pendant le calcul, et l'application demande confirmation si vous la fermez
   avant la fin.
6. Une fois terminé :
   - pour une **vidéo**, le studio s'ouvre sur le module choisi sur l'accueil : **Sous-titres**
     (voir la partie 4) ou **Transcription**.
     Le module **Transcription**, dans la colonne de gauche, exporte le texte, et le module
     **Miniature** crée l'image de couverture (voir la partie 5) ;
   - pour un **fichier audio**, le lecteur (la forme d'onde du son, avec un trait de couleur
     par personne) s'affiche au-dessus du **texte cliquable** : le mot prononcé se surligne
     pendant la lecture ; un clic sur un mot (ou sur l'horaire d'un paragraphe) va à ce
     moment. **Double-cliquez** sur un mot pour le corriger (Entrée pour valider, Échap pour
     annuler ; un texte vide supprime le mot), ou **sélectionnez plusieurs mots** à la souris
     puis cliquez sur « Corriger la sélection » (ou Entrée) pour corriger tout le passage.
     Les flèches au-dessus du texte (ou **Ctrl+Z** / **Ctrl+Maj+Z**) annulent et
     rétablissent chaque correction. L'export du texte (module **Transcription**) est à
     droite, avec un aperçu du fichier replié dessous (« Aperçu du fichier exporté »).

   Dans les deux cas, la carte **« À vérifier »** montre les mots douteux (voir la partie 7),
   et la loupe en haut à gauche (ou **Ctrl+F**) cherche un mot ou une phrase dans le texte :
   chaque passage trouvé est affiché avec son horaire, cliquez dessus (ou Entrée) pour y
   aller.


   Pour exporter le texte : donnez un nom à chaque personne si vous le souhaitez, choisissez
   le format, regardez l'aperçu, puis cliquez sur **Enregistrer** et choisissez où ranger
   le fichier. Vous pouvez enregistrer plusieurs formats à partir de la même transcription.
   Le bouton **« Copier le texte »** copie le texte complet pour le coller ailleurs.

> Astuce : si deux « personnes » sont en réalité la même, donnez-leur le même nom : leurs
> répliques seront fusionnées.

**Plusieurs fichiers à la suite.** Glissez (ou choisissez) plusieurs fichiers d'un coup, puis
cliquez sur **« Lancer les … transcriptions »** : ils sont transcrits l'un après l'autre,
avec les mêmes réglages. La **file d'attente** s'affiche sur l'accueil, sous la zone de
dépôt : l'avancement de chaque fichier, une croix pour annuler un fichier, et **Ouvrir** pour
voir le résultat d'un fichier terminé (la suite de la file continue pendant ce temps). Un
fichier lancé pendant que la file tourne y est simplement ajouté. Un son et une notification
préviennent quand toute la file est passée. Les transcriptions terminées rejoignent les
« Projets récents » ; **« Retirer les fichiers terminés »** vide la file.

**Langue de l'interface.** Le bouton **FR / EN**, en bas de la colonne de gauche de l'accueil,
passe l'interface en anglais (ou en français). Au premier démarrage, l'application prend la
langue de l'ordinateur. Les noms par défaut dans les fichiers exportés suivent aussi
(« Personne 1 » ou « Speaker 1 »).

**Projets récents.** Le texte de chaque transcription est gardé sur votre ordinateur
(les 30 dernières) : la liste est sur l'accueil, sous la zone de dépôt. Chaque module montre
les siens : les vidéos pour Sous-titres et Miniature, tous les fichiers pour Transcription ; un
projet ouvert depuis un module s'ouvre sur ce module. Ouvrir une
transcription affiche à nouveau le texte, les mots à vérifier, les noms des personnes, les
sous-titres corrigés (avec leurs mots en couleur et le style choisi), la miniature et les exports, sans
refaire le calcul. Une transcription faite dans la fenêtre de l'application retrouve aussi
son fichier audio ou vidéo, tant qu'il n'a pas été déplacé ni supprimé (l'application n'en
fait pas de copie ; la liste indique « fichier déplacé » sinon). Un fichier envoyé depuis un
navigateur, lui, n'est gardé que pour les trois dernières transcriptions et jusqu'à la
fermeture de l'application : une transcription plus ancienne s'ouvre « texte seul » (pas de
lecture, pas de création de vidéo). La croix retire une transcription de la liste et de
l'ordinateur.

**Thème.** L'application suit le réglage clair ou sombre de votre ordinateur. Le bouton à côté
de **FR / EN**, en bas de la colonne de gauche de l'accueil, permet de forcer le thème clair ou
sombre.


## 4. Sous-titres incrustés dans la vidéo

Faites d'abord tout le montage (dans DaVinci Resolve par exemple), exportez la vidéo
finale, puis transcrivez-la avec ShortForge. Pour une vidéo, le studio montre à gauche la
colonne des modules, puis la vidéo, et à droite les réglages du module choisi : ici
**Sous-titres** ; **Transcription** sert à exporter le texte.

- **Aperçu en direct** : la vidéo avec ses sous-titres, comme dans la vidéo finale. La
  frise sous la vidéo montre chaque sous-titre (de la couleur de la personne qui parle, si
  les personnes sont distinguées) ; cliquez dessus pour vous déplacer. Le bouton
  **« Aperçu exact »** montre l'image réellement calculée. Au clavier : **Espace** lance ou
  arrête la lecture, les **flèches ← →** reculent ou avancent d'une seconde (5 secondes
  avec Maj).
- **Repères** : la liste « Repères », sous la vidéo, affiche sur l'aperçu les zones de
  l'image souvent cachées par **TikTok**, **Instagram Reels**, **Facebook Reels** ou
  **YouTube Shorts** (boutons, nom et légende, barres) : placez le sous-titre en dehors
  (curseur « Hauteur à l'écran », ou glissez le sous-titre). Ces repères sont approximatifs
  (l'interface varie selon le téléphone), prévus pour les vidéos verticales, et
  n'apparaissent jamais dans la vidéo créée.
- **Directement sur la vidéo** : **double-cliquez sur le sous-titre** pour corriger son
  texte sur place (Entrée pour valider, Échap pour annuler), ou **faites-le glisser** vers
  le haut ou le bas pour changer sa hauteur à l'écran. Un clic ailleurs sur la vidéo lance
  ou arrête la lecture.
- **Onglet Texte** : en haut, le découpage : le nombre de mots maximum par sous-titre
  (boutons − et + ; 2 à 4 pour un style TikTok), la ponctuation, les pauses. Les
  sous-titres sont refaits aussitôt ; après des corrections à la main, cliquez plutôt sur
  **« Recréer »** (vos corrections seront remplacées, l'application le demande avant).
  Dessous, la ligne **Personnes** (si les personnes sont distinguées) : une couleur et un
  nom par personne ; le nom sert aussi aux exports du texte. Puis la liste : le sous-titre
  en cours est surligné, avec le mot prononcé en couleur ; un point de couleur devant
  l'horaire indique la personne qui parle, et son nom apparaît quand la personne change.
  Cliquez sur un texte pour le corriger (ses horaires apparaissent alors aussi), sur
  l'horaire pour aller à ce moment. Une correction du texte est aussi reportée dans le texte
  exporté (Texte, Word, Dialogue). Les icônes à droite mettent un mot en couleur, coupent le
  sous-titre en deux, le fusionnent avec le suivant ou le suppriment (supprimer un sous-titre
  ne retire pas ses mots du texte exporté). Un sous-titre ne déborde jamais de l'image :
  trop large, il passe à la ligne (deux lignes au plus par défaut, réglable dans l'onglet
  Style), et s'il faut encore plus de place, il est réduit.
  Les flèches en bas (ou **Ctrl+Z** / **Ctrl+Maj+Z**) annulent et rétablissent chaque
  modification des sous-titres, y compris un nouveau découpage ou une correction du texte
  (le texte exporté suit). Vos corrections, les mots en couleur et le style sont
  **enregistrés avec la transcription** : en la rouvrant depuis l'accueil, vous les retrouvez.
- **Mots en couleur** : le pinceau, à droite d'un sous-titre, ouvre un petit panneau.
  Choisissez une couleur, puis cliquez sur les mots : ils gardent cette couleur dans la
  vidéo, même pendant qu'ils sont prononcés (pratique pour un mot clé). Un second clic la
  retire.

- **Onglet Style** : des styles prêts à l'emploi (*Hormozi*, *MrBeast*, *Surligneur*,
  *Mot à mot*, *Néon*, *Marqueur*, *Fond noir*, *Impact*), puis la police (8 au choix), la
  taille, la hauteur à l'écran, le nombre de **lignes par sous-titre** (une, deux ou
  trois au plus : un sous-titre trop large pour l'image passe à la ligne, aux largeurs les
  plus égales possible, au lieu d'être réduit), les couleurs, le contour, l'ombre ou un
  fond derrière le texte. Le **mot prononcé** peut s'afficher en couleur, en couleur et un peu plus gros,
  ou sur un fond de couleur arrondi (**« Surligneur »**). Avec **« Mots un par un »**,
  chaque mot apparaît au moment où il est prononcé. Chaque sous-titre peut apparaître en
  **« pop »** ou en fondu. Avec **« Une couleur de texte par personne »** (quand les
  personnes sont distinguées), le texte prend la couleur de la personne qui parle, réglable
  pour chacune : pratique pour une interview. Le style est mémorisé pour la prochaine fois,
  et avec chaque transcription.
- **Création de la vidéo** (en bas de l'onglet Style) : si une carte graphique compatible est
  trouvée (NVIDIA, AMD ou Intel sous Windows ; puce Apple ou Mac Intel), l'option
  **« Utiliser la carte graphique »** la fait travailler à la place du processeur : la vidéo
  est créée bien plus vite, pour une qualité équivalente. Si la carte graphique ne répond
  pas, la vidéo est créée par le processeur et l'application le signale. Les vidéos ProRes
  et 10 bits sont toujours créées par le processeur.
  Juste dessous, **« Miniature au tout début de la vidéo »** place la miniature sur les
  toutes premières images (voir la partie 5).


Cliquez ensuite sur **« Créer la vidéo »** (en haut à droite), puis sur **« Enregistrer la vidéo »**. La vidéo
garde la même taille, le même nombre d'images par seconde et le son d'origine. Elle est
réencodée en très haute qualité (H.264, ou ProRes si votre vidéo est en ProRes) : la
différence avec l'original ne se voit pas. Comptez de quelques secondes à quelques minutes
selon la durée de la vidéo et votre ordinateur (beaucoup moins avec la carte graphique). Un
son vous prévient quand la vidéo est prête. Vous pouvez revenir à l'accueil pendant ce temps
(l'application le demande) : la vidéo continue d'être créée, et en rouvrant la transcription
depuis « Projets récents », vous retrouvez son avancement ou le bouton pour
l'enregistrer.

## 5. Miniature de la vidéo

La miniature est l'image qui donne envie de regarder la vidéo : la « couverture » sur TikTok,
la vignette sur YouTube. Dans le studio d'une vidéo, choisissez le module **Miniature**, dans
la colonne de gauche : l'aperçu de la miniature prend la place de la vidéo.

**Sans transcription.** Sur l'accueil, choisissez le module **Miniature**, puis la vidéo : elle
s'ouvre directement dans ce module, sans attendre de transcription. Seuls les **titres
proposés** (des phrases de la vidéo) en ont besoin : « Proposer un titre » propose alors de
transcrire la vidéo, et les modules Sous-titres et Transcription affichent « Cette vidéo n'est
pas encore transcrite », avec le bouton **« Transcrire la vidéo »**. La transcription se fait
dans le même projet, avec les réglages de l'accueil (modèle, langue…) : la miniature est
gardée. Dans « Projets récents », une telle vidéo est marquée « pas encore transcrite ».

- **Format** : **Vertical 9:16** (TikTok, Instagram Reels, YouTube Shorts) ou
  **Horizontal 16:9** (YouTube). Vous pouvez faire les deux : chaque format garde la place
  de ses textes.
- **Image** : choisissez le moment sur la frise, sous l'aperçu (les boutons ‹ › ou les
  touches **,** et **.** avancent image par image), ou cliquez sur une **image proposée** :
  l'application repère des images nettes, bien éclairées et colorées, réparties dans la
  vidéo (la « Conseillée » est prise d'office la première fois). **« Avec les
  sous-titres »** montre les sous-titres de ce moment, dans leur style. Si l'image n'a pas la
  forme du format (une vidéo verticale en 16:9, par exemple), **« Remplir »** la recadre et
  **« Image entière, fond flou »** la montre en entier sur un fond flou. **« Agrandir
  l'image »** zoome ; glissez l'image sur l'aperçu pour choisir la partie visible.
- **Ma miniature** : vous avez déjà fait votre miniature dans un autre logiciel (Canva,
  Photoshop…) ? Choisissez **« Ma miniature »** à côté de « Image de la vidéo », puis
  **« Choisir mon image… »** (JPG, PNG ou WebP). Elle est utilisée **telle quelle** : les
  styles, les textes et les retouches sont cachés. Le cadrage (« Remplir », « Image entière,
  fond flou », agrandir, glisser) sert si elle n'a pas la forme de la vidéo. Elle est gardée
  avec le projet ; **« Remplacer mon image… »** en change. Revenir à « Image de la vidéo »
  retrouve la miniature faite dans l'application, telle que vous l'aviez laissée.
- **Styles prêts à l'emploi** : *Gros titre*, *Bandeau*, *Citation*, *Minimal*, *Surligneur*,
  *Néon*, *BD* et *Cadre*. Chaque vignette montre le style posé sur votre image, avec votre
  titre ; un clic l'applique. Un style, c'est une mise en page (dégradé sombre, bandeau,
  cadre…), des polices, des couleurs et des retouches de l'image.
- **Texte** : le titre est proposé d'après la transcription (en général la phrase
  d'accroche) ; **« Proposer un titre »** passe à une autre phrase. Écrivez ce que vous
  voulez, sur plusieurs lignes si besoin. Mettez des mots **entre étoiles** pour les mettre en
  valeur : `Comment *doubler* ses ventes` (en couleur, ou sur un fond de couleur selon le
  style). Selon le style, un **texte secondaire** et une **étiquette** (« Nouveau »,
  « Partie 1 ») s'ajoutent. Pour chaque texte : police, taille, couleurs, majuscules.
  **Glissez un texte sur l'aperçu** pour le déplacer ; un double-clic dessus va à son champ.
- **Retouche de l'image** : luminosité, contraste, couleurs, bords assombris.
- **Repères** (sous l'aperçu) : en vertical, le haut et le bas sont assombris : ils dépassent
  de la **grille du profil** (TikTok et Instagram y montrent la couverture en 3:4), gardez
  votre titre entre les deux. En horizontal, l'emplacement de la durée affichée par YouTube.
  Les repères n'apparaissent jamais dans l'image enregistrée.
- **Mes styles** : **« Enregistrer comme style… »** garde votre mise en page, vos polices,
  vos couleurs et vos retouches (avec le texte secondaire et l'étiquette, mais pas le titre)
  pour vos prochaines vidéos. Un style du même nom est remplacé ; la corbeille, sur sa
  vignette, le supprime.

Cliquez sur **« Enregistrer la miniature »** (en haut à droite) : l'image est créée en pleine
qualité (1080 × 1920 en vertical, 1920 × 1080 en horizontal), en **JPG** (léger, accepté
partout ; YouTube demande 2 Mo au plus) ou en **PNG** (sans aucune perte). Les flèches en bas
(ou **Ctrl+Z** / **Ctrl+Maj+Z**) annulent et rétablissent chaque modification. Tout est gardé
avec le projet : en le rouvrant, vous retrouvez votre miniature.

**La miniature au tout début de la vidéo.** Certaines applications (TikTok notamment) ne
laissent choisir comme couverture qu'une image de la vidéo. Activez **« Mettre la miniature
au tout début de la vidéo »** (en bas du module Miniature, ou dans l'onglet Style du module
Sous-titres) : quand vous cliquez sur **« Créer la vidéo »**, la miniature recouvre les toutes
premières images (une seule image, 0,5 s ou 1 s). Rien n'est décalé : le son, les
sous-titres et la durée restent ceux de la vidéo. Dans l'application, choisissez ensuite la
toute première image comme couverture. La miniature est mise au format de la vidéo (les
textes reprennent leur place pour ce format). Avec **« Ma miniature »**, c'est votre propre
image qui est posée au début.

**Créer la vidéo depuis le module Miniature.** Quand « Mettre la miniature au tout début de la
vidéo » est activé, le bouton **« Créer la vidéo avec la miniature »** apparaît juste dessous :
pas besoin de passer par le module Sous-titres. Pour une vidéo déjà transcrite, la case **« Avec
les sous-titres »** (cochée au départ) incruste aussi ses sous-titres, dans le style choisi au
module Sous-titres ; décochée, ou pour une vidéo pas encore transcrite, la vidéo n'a que la
miniature au début (« … - avec miniature.mp4 »). L'avancement puis le bouton **« Enregistrer
la vidéo »** s'affichent en haut du module, comme dans le module Sous-titres : c'est la même
création de vidéo (une à la fois par projet).

## 6. Musique : des morceaux instrumentaux pour vos vidéos

Le module **Musique** (dans la colonne de gauche de l'accueil, avec les autres modules) ouvre
un atelier qui crée des **morceaux instrumentaux** (sans voix), un peu comme Suno, mais
**entièrement sur votre ordinateur** et gratuitement. Le calcul est fait par **ACE-Step 1.5**,
un modèle de musique libre (licence MIT) : les morceaux créés vous appartiennent et peuvent
servir dans vos vidéos, même monétisées.

**La première fois : choisir une version du modèle.** À droite, l'application indique ce
qu'elle a trouvé dans votre ordinateur et propose les versions qui peuvent y tourner, la
**« Conseillée pour cet ordinateur »** en premier :

| Version | Pour qui | À télécharger |
|---|---|---|
| **ACE-Step Turbo** | La plupart des ordinateurs : carte graphique NVIDIA avec 4 Go de mémoire ou plus, Mac à puce Apple, ou, à défaut, le processeur (lent) | 8 à 11 Go |
| **ACE-Step Détaillée** | Carte graphique avec 8 Go de mémoire ou plus (ou Mac avec 16 Go) : plus de détails et la description mieux suivie, mais beaucoup plus lente que Turbo | 8 à 11 Go |
| **ACE-Step XL** | Carte graphique avec 16 Go de mémoire ou plus (ou Mac avec 32 Go) : un son plus riche | 26 à 29 Go |
| **ACE-Step XL Détaillée** | Comme XL, en plus détaillé, mais beaucoup plus lente que XL | 26 à 29 Go |
| **ACE-Step XL Max** | Carte graphique avec 24 Go de mémoire ou plus (ou Mac avec 48 Go) : un « compositeur » plus puissant, des morceaux mieux construits | 30 à 34 Go |

Les versions **détaillées** utilisent un autre modèle de son d'ACE-Step (« SFT ») : il fait
50 étapes de calcul au lieu de 8, avec un guidage qui suit mieux la description. Le son est
plus fouillé, mais chaque morceau prend plusieurs fois plus de temps ; elles ne sont donc
jamais « Conseillées » : à vous de les essayer pour les morceaux qui comptent.

Une seule version suffit. Le téléchargement comprend le **moteur de calcul** (la bibliothèque
PyTorch, environ 3,5 Go avec une carte NVIDIA, beaucoup moins sur Mac ou sans carte) et le
modèle lui-même ; il ne se fait qu'une fois, ensuite tout fonctionne sans Internet. Les
pièces communes à plusieurs versions ne sont téléchargées qu'une fois. **« Gérer les
versions… »** permet ensuite d'en ajouter ou d'en supprimer une (supprimer la dernière
supprime aussi le moteur ; les morceaux déjà créés sont gardés).

- **Carte graphique NVIDIA** : c'est le plus rapide (quelques secondes à une minute par
  morceau selon la carte). Les cartes récentes (GeForce RTX) comme les plus anciennes
  (GeForce GTX 10 et 16) sont prises en charge ; un pilote NVIDIA à jour est nécessaire.
- **Mac à puce Apple** (M1 ou plus récent) : la puce fait le calcul.
- **Sans carte graphique adaptée** : la version Turbo tourne sur le processeur si
  l'ordinateur a au moins 16 Go de mémoire, mais c'est **lent** (plusieurs minutes par
  morceau). Les cartes AMD et Intel ne sont pas encore utilisées.

**Créer un morceau.** À droite :

- **Style** : un clic sur *Lo-fi chill*, *Pop joyeuse*, *Cinématique épique*, *Électro / EDM*,
  *Hip-hop / Trap*, *Acoustique douce*, *Ambiance calme*, *Motivant*, *Suspense*, *Rock
  énergique*, *Jazz lounge* ou *Funk groovy* remplit la description : quelques phrases en
  anglais, écrites comme celles avec lesquelles le modèle a appris, qui donnent le genre,
  l'ambiance, six ou sept instruments, le grain du son et **comment l'arrangement évolue**
  (qui ouvre le morceau, qui joue la mélodie, les solos). Des morceaux riches sans rien
  écrire.
- **Description** : le style, l'ambiance et les instruments, de préférence **en anglais** (le
  modèle le comprend mieux), par exemple `calm lo-fi beat, soft piano, warm, relaxed`. Vous
  pouvez modifier celle d'un style ou écrire la vôtre. Plus elle est précise (plusieurs
  instruments, le grain du son, l'époque, comment le morceau évolue), plus le résultat est
  riche.
- **Morceau à reprendre** (facultatif) : un de vos morceaux (fichier audio, ou vidéo), que
  l'IA rejoue dans le style décrit : c'est une **reprise**. Voir « Les reprises » plus bas.
- **Plan du morceau** : les étapes du morceau, dans l'ordre, pour qu'il évolue au lieu de
  tourner en rond. *Automatique* : avec un style dont vous n'avez pas changé la description,
  le morceau suit un plan fait pour ce style, qui met chaque instrument en avant (pour *Jazz
  lounge* : le thème au saxophone, un solo de piano, un solo de trompette, puis le retour du
  thème) ; il faut au moins 30 secondes de musique pour ces étapes. Sinon, *Automatique*
  laisse le modèle décider. *Montée progressive*,
  *Couplets et refrains*, *Fond sonore régulier*, *Montée et drop (électro)* et *Épique
  (bande-annonce)* remplissent les étapes, que vous pouvez modifier (*Personnalisé*) : une
  étape par ligne, entre crochets, de préférence en anglais, par exemple `[Intro - calm]`,
  `[Climax - powerful]`. Il n'y a jamais de paroles : un texte écrit sans crochets y est mis,
  pour que la musique reste instrumentale.
- **Créativité du compositeur** : *Normale* (le réglage conseillé par ACE-Step) ou
  *Inventive* : le compositeur (voir plus bas) fait des choix moins attendus pour la mélodie
  et l'arrangement, mais parfois moins cohérents. Essayez-la si les morceaux vous semblent
  trop simples ; sans compositeur, elle ne change rien. Les morceaux créés ainsi sont marqués
  « compositeur inventif » dans la bibliothèque.
- **Morceau de référence** (facultatif) : un fichier audio, ou une vidéo, dont l'IA reprend
  **le son** (instruments, mixage, ambiance), sans sa mélodie. L'application en garde une
  copie (les 5 premières minutes) jusqu'à ce que vous la retiriez avec la croix. Utilisez un
  morceau que vous avez le droit d'utiliser.
- **Durée** (10 secondes à 5 minutes) et **Tempo** (automatique, ou de *Lent · 70 BPM* à
  *Rapide · 150 BPM*).
- **Nombre de morceaux** : avec la même description, chaque morceau est différent. Pratique
  pour choisir le meilleur, ou pour remplir votre bibliothèque d'un coup.

Cliquez sur **« Créer la musique »**. La première création charge le modèle (une minute ou
plus) ; il reste ensuite chargé quelques minutes, les suivantes démarrent tout de suite.
Chaque morceau apparaît dans la bibliothèque dès qu'il est prêt ; **« Annuler »** arrête la
création (les morceaux déjà finis sont gardés).

**Les reprises.** Vous avez composé un morceau et voulez l'entendre dans un autre style ?
Choisissez-le dans **« Morceau à reprendre »** : l'IA garde sa mélodie, son rythme et ses
accords, ainsi que sa durée et son tempo (le plan, la durée et le tempo du formulaire
disparaissent donc), et change le reste d'après la description (par exemple `jazz piano
trio, upright bass, brushed drums`). La description est facultative ici : sans elle, la
reprise garde le style de l'original (il sert alors aussi de morceau de référence, pour ses
instruments et son ambiance), pratique pour réinterpréter une maquette sans changer d'esprit. L'application en garde une copie (les 10 premières
minutes, 10 secondes au moins) jusqu'à ce que vous la retiriez avec la croix. Trois
réglages :

- **Fidélité à l'original** : *Libre* pour un grand changement de genre (de la country au
  metal), *Équilibrée*, *Fidèle* (le réglage de départ) ou *Très fidèle* pour un changement
  léger. Plus c'est fidèle, plus la reprise suit l'original, mais moins le style change.
- **Garder la mélodie** : le calcul part du son de l'original au lieu de partir de rien ; la
  mélodie est mieux gardée, mais le style change moins.
- **Fidélité maximale** : d'habitude, l'IA suit un résumé de votre morceau (environ 5
  instants par seconde) ; ici, elle suit son son exact. Les accords sont mieux gardés, mais
  le style change difficilement.

Cliquez sur **« Créer la reprise »** ; les reprises sont nommées « … – reprise 1 »… L'IA
« écoute » votre morceau, elle ne lit pas une partition : avec une fidélité élevée, les
accords sont en général gardés, mais des changements d'accords très rapides, ou des accords
riches (septièmes, neuvièmes), peuvent être simplifiés. Créez-en plusieurs d'un coup
(« Nombre de morceaux ») et gardez la meilleure ; un morceau clair donne de meilleurs
résultats. Le **morceau de référence** se combine avec la reprise : la structure de votre
morceau, le son de la référence. Le compositeur ne sert pas ici. Utilisez un morceau que
vous avez le droit d'utiliser.

**Le compositeur.** Chaque version comprend un « compositeur », un modèle qui prépare la
structure du morceau, sa mélodie et le choix des instruments (et précise la description)
avant que le son soit créé. Il lui faut de
la mémoire : sans carte graphique, ou avec une carte de 6 Go de mémoire ou moins, ACE-Step
s'en passe, et les morceaux sont plus simples. Après une première création avec une version,
l'application indique sous celle-ci si le compositeur a travaillé, et sinon pourquoi (elle
s'en souvient d'un lancement à l'autre) ; les
morceaux créés sans lui sont marqués « sans compositeur » dans la bibliothèque.

**Les variantes.** Un morceau vous plaît presque ? Le bouton **variante** (les deux flèches)
remet ses réglages dans le formulaire et prépare des variantes : elles partent du même point
de départ que lui, plus ou moins modifié (*Très proche*, *Proche*, *Assez différente*). Vous
pouvez aussi changer la description ou le plan. Elles sont nommées « … – variante 1 »,
« … – variante 2 »… La croix du cadre « Variante de … » revient à des morceaux tout neufs.
La variante d'une reprise suit encore l'original tant qu'il est le morceau à reprendre.

**Refaire un passage.** Un morceau est bon, sauf à un endroit ? Le bouton **passage** (les
barres entre crochets) ouvre le cadre « Refaire un passage de … » : choisissez le début et la
fin du passage avec les deux curseurs (de 3 secondes à 1 min 30), écoutez-le avec **« Écouter
ce passage »**, changez si besoin la description (par exemple `soft piano interlude`), puis
**« Refaire le passage »**. Seul ce passage est recréé, le reste du morceau est gardé tel quel ;
le résultat est un nouveau morceau, « … – passage refait 1 », et l'original reste dans la
bibliothèque. Avec « Nombre de morceaux », vous obtenez plusieurs versions du passage pour
choisir la meilleure. Le compositeur ne sert pas ici : ACE-Step travaille directement sur le
son du morceau.

**La bibliothèque**, à gauche, garde tous vos morceaux : ▶ pour écouter (cliquez sur la barre
pour avancer), l'étoile pour les **favoris**, les deux flèches pour une **variante**, les
barres entre crochets pour **refaire un passage**, le crayon pour **renommer**, la flèche pour
**enregistrer une copie** ailleurs, la corbeille pour supprimer. La **recherche** trouve un
morceau par son titre, son style ou un mot de sa description (« piano », « drums »…). Les
morceaux sont des fichiers **WAV** (qualité CD, acceptés par tous les logiciels de montage),
rangés dans le dossier **Musique › ShortForge** de votre ordinateur : **« Ouvrir le dossier »**
y mène directement, pour les glisser dans DaVinci Resolve, Premiere ou CapCut. Si le modèle
termine un morceau un peu avant la durée demandée, le silence de la fin est coupé.

## 7. Mots à vérifier et lexique

Whisper se trompe parfois, surtout sur les noms propres qu'il ne connaît pas :
« Hotuarii » peut devenir « Hotu Ali ». L'application repère les mots douteux et les
montre un par un dans la carte **« À vérifier »**, au-dessus des sous-titres (au-dessus de
l'export pour un fichier audio). Ils sont aussi soulignés en orange dans la liste des
sous-titres, et marqués d'un point orange sur la frise sous la vidéo.

Sont signalés :

- les mots dont Whisper n'est pas sûr (il donne à chaque mot une note de confiance) ;
- les noms propres un peu incertains (« Hotu Ali » est montré en entier) ;
- les mots répétés (« le le ») ;
- les passages qui ressemblent à un mot de votre lexique, avec la bonne orthographe
  proposée (« Hotu Ali » → « Hotuarii »).

Pour chaque mot :

- **Écouter** réécoute le passage (avec une seconde avant) ;
- **C'est juste** garde le texte : il ne sera plus signalé ;
- ou corrigez le texte, puis **Corriger** (ou touche Entrée). Videz-le pour supprimer le mot.
- **Partout (4 fois)** fait la même chose partout où ces mots apparaissent (coché d'office
  pour un nom propre) ;
- **Ajouter au lexique** retient le mot pour les prochaines transcriptions.

Les flèches passent d'un mot à l'autre ; cliquer sur un sous-titre souligné montre son mot
dans la carte. Les corrections s'appliquent aux sous-titres **et** au texte exporté, et
sont gardées si vous cliquez sur « Recréer ». Corriger un sous-titre à la main fonctionne
toujours : ses mots ne sont alors plus signalés.

> Tous les mots faux ne sont pas forcément signalés : Whisper se trompe parfois en étant
> sûr de lui. Une relecture rapide reste utile.

**Le lexique** est votre liste de noms propres et de mots rares (prénoms, lieux,
marques…), écrits correctement, un par ligne. Ouvrez-le depuis l'accueil (« Lexique ») ou
depuis la carte « À vérifier ». Il sert de deux façons :

- pendant la transcription, Whisper reçoit la liste et écrit ces mots plus souvent
  correctement ;
- après, les passages qui leur ressemblent sont signalés avec la bonne orthographe.

Mettez seulement des mots rares : une liste trop longue peut gêner Whisper. Le lexique est
enregistré sur votre ordinateur, dans le fichier `lexique.json` du dossier des données de
l'application (`%LOCALAPPDATA%\ShortForge` sous Windows).

## 8. Sous-titres .srt (DaVinci Resolve, Premiere, CapCut…)

1. Dans l'application, choisissez **Sous-titres** dans l'export du texte (module
   **Transcription**), réglez le nombre
   de mots par sous-titre (3 par exemple), puis enregistrez le fichier `.srt`. Après des
   corrections dans l'éditeur de sous-titres, utilisez plutôt le bouton « Enregistrer ces
   sous-titres (.srt) », en bas de l'onglet Texte.
2. Dans DaVinci Resolve, page **Edit**, menu **File › Import › Subtitle…**, choisissez le
   fichier `.srt`.
3. Faites glisser le fichier qui apparaît dans le *Media Pool* sur la timeline, au début.
4. Pour modifier la police, la taille ou la position des sous-titres : sélectionnez la piste
   de sous-titres et ouvrez l'**Inspector**.

Vous pouvez aussi limiter le **nombre de caractères** par sous-titre (espaces compris) : un
groupe de mots trop long est alors coupé, et un mot très long part dans un sous-titre à lui
seul. L'aperçu indique le sous-titre le plus long : s'il rentre à l'écran dans DaVinci,
tous les autres rentrent aussi.

Les sous-titres ne mélangent jamais deux personnes, et (si l'option est cochée) jamais
deux phrases. Ils sont aussi coupés à chaque pause. Les mots sont répartis équitablement : avec 3 mots maximum, une phrase de
4 mots donne 2 + 2 plutôt que 3 + 1. Les coupures ont du sens : un sous-titre évite de
finir par un petit mot qui annonce la suite (« de », « la », « et », « pour »…), et coupe
de préférence après une virgule. Les mots avec une apostrophe ou un trait d'union
(« s'est », « aujourd'hui », « peut-être ») ne sont jamais coupés.

## 9. Bon à savoir

- **La fenêtre** (Windows) n'a pas de barre de titre : pour la déplacer, faites glisser
  le haut de la fenêtre ; double-cliquez dessus pour l'agrandir. Les boutons réduire,
  agrandir et fermer sont en haut à droite. Tirez un bord ou un coin pour changer la taille
  de la fenêtre. Sur Mac et Linux, la fenêtre garde sa barre de titre habituelle.
- **Durée du calcul** : elle dépend beaucoup de votre ordinateur. Une estimation du temps
  restant s'affiche pendant la transcription, ainsi que ce qui fait le calcul. Les modèles
  *Small* et *Base* sont bien plus rapides mais moins précis.
- **Carte graphique NVIDIA** (Windows) : la transcription peut être faite par la carte,
  plusieurs fois plus vite. Il lui faut les bibliothèques NVIDIA cuBLAS et cuDNN, trop
  volumineuses pour être fournies avec l'application : si une carte NVIDIA est détectée,
  l'accueil propose **« Accélération NVIDIA »** directement dans les réglages, et toujours
  dans « Gérer les modèles… » (environ 1,2 Go à télécharger, 2 Go sur le disque, une seule
  fois ; paquets officiels de NVIDIA sur PyPI).
  Dès le calcul suivant, la carte est utilisée, et l'écran de progression le confirme
  (« Calcul par la carte graphique NVIDIA »). Si la carte ne répond pas, le processeur
  prend le relais et la raison est indiquée. Sous Linux, installez les bibliothèques
  cuBLAS et cuDNN (CUDA 12) avec votre système.
- **Puce Apple** (Mac M1, M2, M3…) : la transcription passe automatiquement par la puce,
  avec la bibliothèque MLX d'Apple, bien plus vite que par le processeur. Le lanceur
  installe ce qu'il faut (mlx-whisper) ; les modèles sont alors téléchargés au format MLX
  (dossiers `modeles/<modèle>-mlx`). Les Mac Intel utilisent le processeur.
- **Où sont les modèles ?** Dans le dossier `modeles` de l'application. Vous pouvez les
  supprimer depuis l'application (« Gérer les modèles… ») pour libérer de la place (sauf
  pendant une transcription qui l'utilise).
- **Où est l'historique ?** Dans le dossier `historique` des données de l'application
  (`%LOCALAPPDATA%\ShortForge` sous Windows), un fichier par transcription. Il contient
  le texte, les sous-titres corrigés, le style, les réglages de la miniature et l'emplacement
  du fichier d'origine, mais pas le son ni la vidéo. Une miniature importée (« Ma
  miniature ») est rangée à côté (`<projet>-miniature.jpg`, `.png` ou `.webp`) et supprimée
  avec le projet. Vos styles de miniature sont dans le fichier `styles-miniature.json` du
  même dossier de données.
- **Mise en veille** : l'ordinateur ne se met pas en veille pendant une transcription, la
  création d'une vidéo ou d'une musique, ou le téléchargement d'un modèle (l'écran, lui, peut
  s'éteindre).
- **Où sont les morceaux de musique ?** Dans le dossier `Musique/ShortForge` de votre
  ordinateur. La liste de la bibliothèque (titres, descriptions, favoris) est dans le fichier
  `musique.json` des données de l'application. Un fichier supprimé à la main disparaît de
  la bibliothèque. Le moteur et les versions du modèle sont dans `modeles/musique`, le
  morceau de référence (converti en WAV) dans `musique-reference.wav` des données.
- **Fermer pendant un calcul** : l'application demande confirmation ; le calcul en cours
  serait perdu.

- **Fichier abîmé** : si un morceau du fichier audio ou vidéo est illisible, il est ignoré
  et le reste est transcrit normalement.
- **Séparation des voix** : un petit modèle (47 Mo) est téléchargé automatiquement la première
  fois que vous activez « Distinguer les personnes ». Elle fonctionne mieux quand les voix sont
  bien distinctes et que les personnes ne parlent pas en même temps.

## 10. En cas de problème

- **« Python est introuvable »** : installez Python 3.12 (voir plus haut). Sur Windows,
  pensez à cocher « Add python.exe to PATH ».
- **L'installation échoue** : vérifiez votre connexion Internet. Si vous utilisez une version
  très récente de Python, installez plutôt Python 3.12, supprimez le dossier `.venv` (dossier
  caché dans le dossier de l'application) puis relancez.
- **La fenêtre de l'application ne s'ouvre pas** (Windows) : elle utilise *Microsoft Edge
  WebView2*, présent sur Windows 10 et 11. S'il manque, l'application s'ouvre dans votre
  navigateur ; vous pouvez l'installer depuis
  <https://developer.microsoft.com/microsoft-edge/webview2/>. En cas d'erreur, le détail est
  noté dans `%LOCALAPPDATA%\ShortForge\journal.txt`.
- **Sur Linux, l'application s'ouvre dans le navigateur** : c'est normal si les bibliothèques
  de fenêtres (GTK ou Qt pour Python) ne sont pas installées. Si la page ne s'ouvre pas,
  copiez dans votre navigateur l'adresse affichée dans la fenêtre noire (par exemple
  `http://127.0.0.1:8765`).
- **Le modèle n'a pas pu être chargé** : il est peut-être incomplet. Supprimez-le dans
  l'application (« Gérer les modèles… ») puis téléchargez-le de nouveau.
- **La carte graphique NVIDIA n'est pas utilisée** : vérifiez que « Accélération NVIDIA »
  est installée (accueil, « Gérer les modèles… » ; elle n'est proposée que si une carte NVIDIA
  et son pilote sont détectés) et que le pilote NVIDIA est à jour (CUDA 12 demande un
  pilote récent). L'écran de progression indique la raison quand la carte ne peut pas
  servir ; le détail est dans le journal (`%LOCALAPPDATA%\ShortForge\journal.txt`).
  Supprimer l'accélération pendant que l'application l'utilise est remis au prochain
  démarrage.
- **Sur Mac, la transcription est lente** : sur un Mac à puce Apple, la puce est utilisée
  si mlx-whisper est installé (le lanceur l'installe au premier démarrage ; en cas d'échec,
  un message le dit dans la fenêtre noire : vérifiez la connexion Internet et relancez).
  L'écran de progression indique « Calcul par la puce Apple (MLX) » quand c'est le cas.
- **La musique ne peut pas être créée** : l'écran Musique en donne la raison. Avec le lanceur
  (Mac, Linux), la musique demande **Python 3.11 ou 3.12** : installez Python 3.12, supprimez
  le dossier `.venv` puis relancez. Si la création s'arrête (« mémoire insuffisante ? »),
  essayez une durée plus courte, ou la version Turbo, et fermez les logiciels gourmands. Le
  détail du dernier calcul est noté dans `musique.log`, dans les données de l'application
  (`%LOCALAPPDATA%\ShortForge` sous Windows).
- **La vidéo ne se lit pas dans l'aperçu** : certains formats (ProRes par exemple) ne
  peuvent pas être lus dans l'aperçu. Les sous-titres s'affichent quand même, le bouton
  « Aperçu exact » montre l'image réelle, et la vidéo finale est créée normalement.

---

## Pour les curieux : comment ça marche ?

- **Transcription** : [faster-whisper](https://github.com/SYSTRAN/faster-whisper), une version
  optimisée de Whisper (OpenAI). Les modèles viennent de [Hugging Face](https://huggingface.co).
  Sous Windows avec une carte NVIDIA, faster-whisper utilise les bibliothèques cuBLAS et
  cuDNN téléchargées depuis PyPI (paquets officiels de NVIDIA, empreinte vérifiée) et
  rangées dans `modeles/acceleration-nvidia`. Sur les Mac à puce Apple, la transcription
  passe par [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper)
  (modèles de la communauté MLX, sur Hugging Face), avec le même détecteur de silences que
  faster-whisper. La variable d'environnement `AUTOTRANSCRIPT_ENGINE` (`ctranslate2` ou
  `mlx`) force un moteur, pour le dépannage.
- **Séparation des voix** : [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) avec les modèles
  *pyannote segmentation 3.0* et *NeMo TitaNet*. Ce calcul tourne dans un processus séparé.
- **Sous-titres incrustés** : [FFmpeg](https://ffmpeg.org) (fourni par
  [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)) dessine les sous-titres avec
  libass, à partir d'un fichier `.ass`, puis encode la vidéo. Polices sous licence libre
  (dossier `autotranscript/static/fonts`, licences incluses) : Montserrat, Poppins, Anton,
  Bangers, Luckiest Guy, Bebas Neue, Lilita One, Permanent Marker. L'interface utilise
  Geist et Geist Mono (même dossier). Pour ajouter une police : la copier dans ce dossier
  avec sa licence, l'ajouter dans `outils/mesurer_polices.py`, puis lancer ce script.
- **Miniature** : dessinée par la page elle-même, sur un *canvas* (une zone de dessin) : ce
  que vous voyez est exactement l'image enregistrée. L'image de la vidéo est lue par FFmpeg
  en pleine qualité (avec les sous-titres si demandé) ; les images proposées sont choisies
  avec [PyAV](https://pyav.org) d'après leur netteté, leur éclairage et leurs couleurs. La
  miniature posée au début de la vidéo est ajoutée par FFmpeg au moment de créer la vidéo.
- **Musique** : [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5) (licence MIT),
  version figée du code téléchargée depuis GitHub, modèles depuis Hugging Face. Le moteur
  (PyTorch et les bibliothèques d'ACE-Step) est installé à la demande par pip dans
  `modeles/musique/moteur` : CUDA 12.8 pour les cartes NVIDIA récentes, 12.6 pour les plus
  anciennes, MPS et MLX sur Mac, processeur sinon (modèle réduit à 8 bits pour tenir en
  mémoire). Le calcul tourne dans un processus séparé (`music_worker.py`), qui garde le
  modèle chargé entre deux créations puis s'arrête après 5 minutes sans rien faire, pour
  rendre la mémoire de la carte graphique. Rien n'y est téléchargé : les modèles sont déjà
  sur le disque.
- **Interface** : une page web servie uniquement sur votre ordinateur (`127.0.0.1`), elle n'est
  pas accessible depuis le réseau. Elle s'affiche dans une fenêtre de l'ordinateur grâce à
  [pywebview](https://pywebview.flowrl.com) (Edge WebView2 sous Windows, WebKit sur Mac).

Organisation du code (dossier `autotranscript/`) :

| Fichier | Rôle |
|---|---|
| `models.py` | Catalogue et téléchargement des modèles |
| `audio.py` | Lecture du son des fichiers audio et vidéo |
| `acceleration.py` | Choix du moteur (processeur, carte NVIDIA, puce Apple) et bibliothèques NVIDIA |
| `engine.py` | Transcription avec Whisper (faster-whisper, ou mlx-whisper sur les Mac à puce Apple) |
| `diarize.py` | Séparation des voix |
| `transcript.py` | Mots, personnes, répliques et paragraphes |
| `review.py` | Mots à vérifier, corrections, lexique et recherche dans le texte |
| `history.py` | Historique des transcriptions (texte, sous-titres corrigés, style, miniature et emplacement du fichier, gardés sur l'ordinateur) |
| `exporters.py` | Création des fichiers texte, Word, dialogue et `.srt`, découpage en sous-titres |
| `subtitles.py` | Style et effets des sous-titres incrustés, fichier `.ass` |
| `fonts.py` | Polices des sous-titres et largeur du texte |
| `thumbnail.py` | Miniature : styles prêts à l'emploi et styles enregistrés, vérification des réglages, images et titres proposés (la miniature importée est rangée par `history.py`) |
| `video.py` | Analyse de la vidéo, aperçu exact, image pour la miniature, création de la vidéo sous-titrée (processeur ou carte graphique, miniature au début) |
| `music.py` | Musique : versions du modèle selon l'ordinateur (dont les versions détaillées et leurs réglages), installation du moteur (pip) et des modèles |
| `music_generation.py`, `music_worker.py` | Musique : création des morceaux (une demande à la fois), dans un processus séparé qui fait tourner ACE-Step |
| `music_library.py` | Musique : bibliothèque des morceaux (fichiers WAV, liste, titres), styles (description et plan de chacun) et plans proposés, morceau de référence |
| `awake.py` | Empêche la mise en veille pendant un calcul |
| `jobs.py` | Déroulement d'une transcription en arrière-plan, file d'attente (une transcription à la fois, dans l'ordre), vidéo ouverte pour sa miniature sans transcription (transcrite ensuite dans le même projet) |
| `server.py`, `static/` | Serveur local et interface (`studio.js` : lecteur, forme d'onde, éditeur de sous-titres, repères, recherche ; `transcript.js` : texte cliquable des fichiers audio ; `review.js` : mots à vérifier et lexique ; `thumbnail.js` : miniature (dessin, styles, textes, enregistrement) ; `music.js` : écran Musique (versions, création, plan, morceau de référence, variantes, passages refaits, bibliothèque) ; `frame.js` : boutons et bords de la fenêtre) |
| `static/i18n.js`, `static/i18n-en*.js` | Interface en anglais : le texte français sert de clé dans les dictionnaires anglais (`tr("…")` dans les scripts ; les textes de `index.html` sont traduits au démarrage). Un texte ajouté à l'interface doit avoir sa traduction (le test `tests/test_i18n.py` le vérifie) |
| `i18n.py` | Langue de l'interface côté Python : textes des fichiers exportés et des fenêtres de l'ordinateur |
| `desktop.py` | Fenêtre de l'application (sans barre de titre), fenêtres « Ouvrir » et « Enregistrer sous », notifications, confirmation avant de fermer |

L'installateur Windows est fabriqué automatiquement par GitHub Actions
(`.github/workflows/installateur-windows.yml`, dossier `installer/`) : il embarque une
version privée de Python et toutes les bibliothèques. Pour publier une nouvelle version :
onglet **Actions › Installateur Windows › Run workflow**, en indiquant le numéro de version
(par exemple `2.1.0`). L'installateur est testé sur Windows avec de vrais modèles avant
d'être publié.

Lancer les tests (après un premier démarrage) :

```
.venv/bin/python -m pip install -r requirements-dev.txt      (Windows : .venv\Scripts\python)
.venv/bin/python -m pytest
```

Les tests couvrent le découpage des sous-titres, les mots à vérifier, les corrections
reportées dans le texte (et leur annulation), le fichier `.ass` et le rendu réel avec FFmpeg
(y compris les mots en couleur et le repli sur le processeur quand la carte graphique
échoue), la lecture du son (y compris un fichier abîmé), le téléchargement des modèles (connexion
coupée, reprise), l'historique (sous-titres, style, fichier retrouvé), la fenêtre de l'application et le serveur local (protections et
validation des demandes), les sous-titres sur plusieurs lignes (y compris le rendu réel),
le texte cliquable (mots et paragraphes), et l'accélération (bibliothèques NVIDIA
téléchargées depuis de faux paquets, moteur MLX avec un faux mlx-whisper). Ils sont aussi
lancés automatiquement sur GitHub à chaque modification du code (onglet **Actions ›
Tests**, sous Linux, avec Python 3.10 et 3.13).

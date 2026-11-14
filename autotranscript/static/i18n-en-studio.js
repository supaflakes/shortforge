"use strict";
// Interface en anglais : textes de l'éditeur de sous-titres (studio.js).
Object.assign(I18N.en, {
  // Sur la vidéo
  "Double-clic : modifier le texte · Glisser : changer la hauteur": "Double-click: edit the text · Drag: change the height",

  // Repères : zones souvent cachées par les applications
  "Haut de l'écran": "Top of the screen",
  "Boutons": "Buttons",
  "Barre de navigation": "Navigation bar",
  "Nom, légende, audio": "Name, caption, audio",
  "Nom, légende": "Name, caption",
  "Chaîne, titre": "Channel, title",
  "{name} : zones souvent cachées (repères approximatifs)": "{name}: areas often hidden (approximate guides)",

  // Onglet Style
  "Couleur de {name}": "Color for {name}",
  "{n} sous-titre est affiché un peu plus petit pour tenir dans l'image.": "{n} subtitle is shown a little smaller to fit in the picture.",
  "{n} sous-titres sont affichés un peu plus petits pour tenir dans l'image.": "{n} subtitles are shown a little smaller to fit in the picture.",
  "Pour les recouper : onglet « Découpage » › « Recréer les sous-titres ».": "To re-split them: “Splitting” › “Rebuild”.",
  "Le": "The", // vignettes des styles prêts à l'emploi : « Le mot »
  "mot": "word",
  "Style « {name} »": "“{name}” style",

  // Sous-titres corrigés
  "Les sous-titres corrigés n'ont pas pu être enregistrés : {message}": "The corrected subtitles couldn't be saved: {message}",
  "La correction n'a pas pu être reportée dans le texte : {message}": "The correction couldn't be applied to the text: {message}",
  "Le texte n'a pas pu être remis comme avant : {message}": "The text couldn't be restored: {message}",
  "Aucun passage ne correspond.": "No matching passages.",

  // Liste des sous-titres
  "Aller à ce moment": "Go to this moment",
  "Texte du sous-titre {n}": "Subtitle {n} text",
  "Début (secondes)": "Start (seconds)",
  "Fin (secondes)": "End (seconds)",
  "De {start} à {end} s": "From {start} to {end} s",
  "Mettre un mot en couleur": "Color a word",
  "Couper en deux sous-titres": "Split into two subtitles",
  "Fusionner avec le sous-titre suivant": "Merge with the next subtitle",
  "Supprimer ce sous-titre": "Delete this subtitle",
  "Couleur": "Color",
  "Couleur {color}": "Color {color}",
  "Autre couleur…": "Other color…",
  "Autre couleur": "Other color",
  "Retirer la couleur": "Remove the color",
  "{word} : {color}. Cliquez pour changer ou retirer la couleur.": "{word}: {color}. Click to change or remove the color.",
  "Mettre « {word} » en couleur": "Color “{word}”",
  "Choisissez une couleur, puis cliquez sur les mots : ils gardent cette couleur dans la vidéo, même pendant qu'ils sont prononcés. Un second clic la retire.":
    "Pick a color, then click the words: they keep this color in the video, even while they're being spoken. Click again to remove it.",
  "{n} sous-titre": "{n} subtitle",
  "{n} sous-titres": "{n} subtitles",
  "Personnes": "Speakers",
  "Le nom sert aussi aux exports du texte": "The name is also used when exporting the text",
  "Horaires impossibles : le sous-titre doit durer au moins 0,1 seconde, sans chevaucher ses voisins.":
    "Invalid times: the subtitle must last at least 0.1 second, without overlapping its neighbors.",
  "sous-titres": "subtitles", // nom du fichier .srt proposé

  // Création de la vidéo
  "Création de la vidéo (carte graphique)…": "Creating the video (graphics card)…",
  "Création de la vidéo…": "Creating the video…",
  "{percent} %": "{percent}%",
  "Création de la vidéo · encore {eta}": "Creating the video · {eta} left",
  "progression|Création de la vidéo": "Creating the video",
  "Enregistrer la vidéo ({size})": "Save the video ({size})",
  "Vidéo prête (carte graphique) : « {file} »": "Video ready (graphics card): “{file}”",
  "Vidéo prête : « {file} »": "Video ready: “{file}”",
  "Vidéo prête": "Video ready",
  "La vidéo n'a pas pu être créée.": "The video couldn't be created.",
  "La vidéo n'a pas pu être créée": "The video couldn't be created",
  "Recherche d'une carte graphique compatible…": "Looking for a compatible graphics card…",
  "Aucune carte graphique compatible : la vidéo est créée par le processeur.": "No compatible graphics card: the video is created by the processor.",
  "{name} : création bien plus rapide, qualité équivalente.": "{name}: much faster, same quality.",

  // Découpage
  "Recréer les sous-titres ?": "Rebuild the subtitles?",
  "Vos corrections de texte et d'horaires seront remplacées par un nouveau découpage (Annuler permet d'y revenir).":
    "Your text and timing corrections will be replaced by a new split (Undo lets you go back).",
  "Recréer": "Rebuild",

  // index.html et studio.js : remplacer la vidéo par une nouvelle version
  "Remplacer la vidéo": "Replace video",
  "Une nouvelle version du même montage (volume ou couleurs corrigés…) : le texte, les sous-titres, le style et la miniature sont gardés.":
    "A new version of the same edit (volume or colors fixed…): the text, subtitles, style and thumbnail are kept.",
  "Cette vidéo n'a pas la même durée": "This video doesn't have the same length",
  "L'ancienne vidéo dure {old}, la nouvelle {new}. Si des passages ont été coupés ou déplacés, les sous-titres ne tomberont plus au bon moment.":
    "The old video lasts {old}, the new one {new}. If parts were cut or moved, the subtitles won't line up anymore.",
  "Remplacer quand même": "Replace anyway",
  "Vidéo remplacée : le texte, les sous-titres et le style sont gardés.": "Video replaced: the text, subtitles and style are kept.",
  "La vidéo n'a pas pu être remplacée : {message}": "The video couldn't be replaced: {message}",

  // Mise en valeur : mots-clés agrandis, emojis (et leurs propositions automatiques)
  "Mots-clés automatiques": "Automatic keywords",
  "Dans chaque sous-titre, un mot important (nombre, nom propre, mot du lexique, mot long) est agrandi et mis dans la couleur choisie pour les mots. Annuler (Ctrl+Z) permet d'y revenir.":
    "In each subtitle, one important word (a number, a proper name, a word from your word list, a long word) is enlarged and shown in the color chosen for words. Undo (Ctrl+Z) takes you back.",
  "Emojis automatiques": "Automatic emojis",
  "Un emoji est ajouté au-dessus des sous-titres dont un mot l'évoque (argent, idée, attention…), sans en mettre trop. Annuler (Ctrl+Z) permet d'y revenir.":
    "An emoji is added above the subtitles where a word suggests one (money, idea, warning…), without overdoing it. Undo (Ctrl+Z) takes you back.",
  "Changer l'emoji": "Change the emoji",
  "Ajouter un emoji": "Add an emoji",
  "Mettre un mot en valeur (couleur, taille)": "Make a word stand out (color, size)",
  "Emoji {emoji}": "Emoji {emoji}",
  "Sans emoji": "No emoji",
  "L'emoji s'affiche au-dessus du sous-titre, pendant toute sa durée.": "The emoji appears above the subtitle, for as long as it lasts.",
  "Les mots cliqués sont aussi affichés plus gros (mots-clés)": "The words you click are also shown bigger (keywords)",
  "Plus gros": "Bigger",
  "« {word} » est mis en valeur. Cliquez pour changer ou retirer sa mise en valeur.":
    "“{word}” stands out. Click to change it or make it plain again.",
  "Mettre « {word} » en valeur": "Make “{word}” stand out",
  "Choisissez une couleur (et « Plus gros » pour un mot-clé), puis cliquez sur les mots : ils gardent cette mise en valeur dans la vidéo, même pendant qu'ils sont prononcés. Un second clic la retire.":
    "Choose a color (and “Bigger” for a keyword), then click the words: they keep this look in the video, even while they're spoken. Click again to remove it.",
  "Aucun mot-clé à proposer : les sous-titres ont déjà un mot mis en valeur, ou aucun mot ne se distingue.":
    "No keywords to suggest: the subtitles already have a word that stands out, or no word stands out.",
  "Aucun emoji à proposer : aucun mot des sous-titres n'en évoque un.": "No emojis to suggest: no word in the subtitles suggests one.",
  "{n} mot-clé mis en valeur.": "{n} keyword highlighted.",
  "{n} mots-clés mis en valeur.": "{n} keywords highlighted.",
  "{n} emoji ajouté.": "{n} emoji added.",
  "{n} emojis ajoutés.": "{n} emojis added.",

  // Mes styles (sous-titres)
  "Enregistrer ce style…": "Save this style…",
  "Enregistrer ce style": "Save this style",
  "Garde ces réglages sous un nom, pour les retrouver d'un clic sur vos prochaines vidéos":
    "Keeps these settings under a name, so you can reuse them in one click on your next videos",
  "Réglez les sous-titres à votre goût, puis « Enregistrer ce style… » : vous les retrouverez ici pour vos prochaines vidéos.":
    "Set up the subtitles the way you like, then “Save this style…”: you'll find them here for your next videos.",
  "Le style garde la police, la taille, la hauteur à l'écran, les couleurs et les effets des sous-titres.":
    "The style keeps the subtitles' font, size, height on screen, colors and effects.",
  "Les vidéos déjà créées ne changent pas.": "Videos you've already created don't change.",

  // Création de la vidéo : format vertical et coupe des blancs
  "Format vertical (9:16)": "Vertical format (9:16)",
  "Recadre la vidéo horizontale pour TikTok, Reels et Shorts : seule la partie claire de l'aperçu est gardée.":
    "Crops the horizontal video for TikTok, Reels and Shorts: only the bright part of the preview is kept.",
  "Cadrage, de la gauche à la droite de l'image": "Framing, from the left to the right of the picture",
  "À gauche": "Left",
  "À droite": "Right",
  "Au centre": "Center",
  "Couper les blancs de plus de": "Cut silences longer than",
  "Ne pas couper": "Don't cut",
  "0,4 s": "0.4 s",
  "0,7 s": "0.7 s",
  "Les silences sont raccourcis dans la vidéo créée (un petit blanc est gardé autour de la parole). Les passages coupés sont hachurés en rouge sur la frise, et sautés pendant la lecture.":
    "Silences are shortened in the created video (a short pause is kept around speech). The cut parts are hatched in red on the timeline, and skipped during playback.",
  "Retirer les « euh »": "Remove the “uh”s",
  "Les hésitations (« euh », « hum »…) écrites dans la transcription sont coupées.":
    "Hesitations (“uh”, “um”…) written in the transcription are cut out.",
  "Passage coupé dans la vidéo créée": "Part cut from the created video",
  "Aucun passage à couper avec ces réglages.": "Nothing to cut with these settings.",
  "{n} passage coupé.": "{n} part cut.",
  "{n} passages coupés.": "{n} parts cut.",
  "La vidéo créée durera {duration} au lieu de {original}.": "The created video will last {duration} instead of {original}.",
});

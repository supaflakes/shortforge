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
});

"use strict";
// Interface en anglais : montage de la vidéo créée (montage.js) — extrait,
// coupes à la main, zooms, cadrage, son, musique, logo, texte de publication.
Object.assign(I18N.en, {
  // Animations des sous-titres
  "Glissé": "Slide",
  "Rebond": "Bounce",

  // Zooms
  "L'image s'agrandit légèrement pendant les moments forts (mot-clé, chiffre, nom propre, question), pas plus d'une fois toutes les quelques secondes. Le bouton loupe d'un sous-titre ajoute ou retire un zoom à la main. Annuler (Ctrl+Z) permet d'y revenir.":
    "The picture zooms in slightly on strong moments (keyword, number, proper noun, question), no more than once every few seconds. The magnifier button on a subtitle adds or removes a zoom by hand. Undo (Ctrl+Z) brings things back.",
  "Zooms automatiques": "Automatic zooms",
  "Retirer le zoom": "Remove the zoom",
  "Zoomer sur l'image pendant ce sous-titre": "Zoom in on the picture during this subtitle",
  "Aucun zoom à proposer : aucun moment fort ne se distingue, ou ils ont déjà un zoom.":
    "No zoom to suggest: no strong moment stands out, or they already have a zoom.",
  "{n} zoom ajouté.": "{n} zoom added.",
  "{n} zooms ajoutés.": "{n} zooms added.",

  // Passages coupés à la main
  "Remettre ce passage dans la vidéo": "Put this passage back in the video",
  "Retirer ce passage de la vidéo": "Remove this passage from the video",

  // Meilleurs passages
  "Vidéo courte": "Short video",
  "Propose les meilleurs passages de 20 à 60 secondes de la vidéo, pour en faire des vidéos courtes. Seul le passage choisi est gardé dans la vidéo créée.":
    "Suggests the best 20 to 60 second passages of the video, to turn them into short videos. Only the chosen passage is kept in the created video.",
  "Meilleurs passages…": "Best passages…",
  "Meilleurs passages": "Best passages",
  "Garder toute la vidéo": "Keep the whole video",
  "Des passages de 20 à 60 secondes qui commencent et finissent sur une phrase entière, choisis d'après le texte : une accroche forte, peu de temps morts. Choisissez-en un : la vidéo créée ne gardera que lui. Pour en faire plusieurs vidéos, créez-les l'une après l'autre.":
    "Passages of 20 to 60 seconds that start and end on a full sentence, chosen from the text: a strong hook, few dead moments. Pick one: the created video will keep only that passage. To make several videos, create them one after the other.",
  "Extrait : {start} → {end}": "Excerpt: {start} → {end}",
  "Recherche des meilleurs passages…": "Looking for the best passages…",
  "Aucun passage à proposer : la vidéo est trop courte, ou la parole trop rare.":
    "No passage to suggest: the video is too short, or there is too little speech.",
  "Passage gardé": "Passage kept",
  "Garder ce passage": "Keep this passage",
  "Seul ce passage sera dans la vidéo créée ({duration}).": "Only this passage will be in the created video ({duration}).",
  "Passage {n}": "Passage {n}",
  "note {score}/100": "score {score}/100",

  // Texte de publication
  "Propose des titres, une description et des mots-dièse (hashtags) d'après ce qui est dit dans la vidéo, à copier au moment de publier.":
    "Suggests titles, a description and hashtags from what is said in the video, to copy when you publish.",
  "Texte de publication…": "Post text…",
  "Texte de publication": "Post text",
  "Des propositions tirées de ce qui est dit dans la vidéo, à retoucher avant de publier. Cliquez sur un titre pour le copier.":
    "Suggestions taken from what is said in the video, to adjust before publishing. Click a title to copy it.",
  "Titres": "Titles",
  "Description": "Description",
  "Mots-dièse (hashtags)": "Hashtags",
  "Copier les mots-dièse": "Copy the hashtags",
  "Copier la description et les mots-dièse": "Copy the description and hashtags",
  "Préparation des propositions…": "Preparing the suggestions…",
  "Rien à proposer : la vidéo n'a pas assez de texte.": "Nothing to suggest: the video doesn't have enough text.",
  "Copier ce titre": "Copy this title",
  "Titre copié.": "Title copied.",
  "Description et mots-dièse copiés.": "Description and hashtags copied.",
  "Mots-dièse copiés.": "Hashtags copied.",

  // Format vertical : suivre le visage
  "Suivre le visage": "Follow the face",
  "Le cadre se déplace tout seul pour garder la personne au centre.": "The frame moves by itself to keep the person in the center.",
  "Recherche du visage dans la vidéo…": "Looking for the face in the video…",
  "Aucun visage trouvé : le cadrage choisi ci-dessus est gardé.": "No face found: the framing chosen above is kept.",
  "Le visage n'a pas pu être suivi : le cadrage choisi ci-dessus est gardé.": "The face couldn't be followed: the framing chosen above is kept.",

  // Son et habillage
  "Son et habillage": "Sound and branding",
  "Volume au bon niveau": "Volume at the right level",
  "Le son est mis au volume attendu par TikTok, Reels et Shorts : ni trop faible, ni saturé.":
    "The sound is set to the volume expected by TikTok, Reels and Shorts: neither too quiet nor distorted.",
  "Réduire le bruit de fond": "Reduce background noise",
  "Le souffle et les ronflements sont atténués. À essayer si la vidéo a été tournée dans un lieu bruyant.":
    "Hiss and hum are reduced. Worth trying if the video was shot in a noisy place.",
  "Musique de fond": "Background music",
  "Choisir une musique…": "Choose a music file…",
  "Musique choisie": "Music chosen",
  "Changer…": "Change…",
  "Retirer la musique": "Remove the music",
  "Ajouter la musique à la vidéo": "Add the music to the video",
  "Volume de la musique": "Music volume",
  "Baisser quand quelqu'un parle": "Lower it when someone speaks",
  "La musique remonte dans les silences (dans la vidéo créée, pas dans l'aperçu).":
    "The music comes back up in the silences (in the created video, not in the preview).",
  "Un fichier de votre ordinateur (MP3, M4A, WAV…), gardé pour vos prochaines vidéos. Elle est répétée si elle est plus courte que la vidéo. Vérifiez que vous avez le droit de l'utiliser.":
    "A file from your computer (MP3, M4A, WAV…), kept for your next videos. It is repeated if it is shorter than the video. Check that you have the right to use it.",
  "Barre de progression": "Progress bar",
  "Une fine barre se remplit en haut de l'image pendant la vidéo, de la couleur du mot prononcé.":
    "A thin bar fills up at the top of the picture during the video, in the color of the spoken word.",
  "Logo": "Logo",
  "Choisir un logo…": "Choose a logo…",
  "Logo choisi": "Logo chosen",
  "Retirer le logo": "Remove the logo",
  "Afficher le logo sur la vidéo": "Show the logo on the video",
  "Coin du logo": "Logo corner",
  "Haut gauche": "Top left",
  "Haut droite": "Top right",
  "Bas gauche": "Bottom left",
  "Bas droite": "Bottom right",
  "Taille du logo": "Logo size",
  "Opacité du logo": "Logo opacity",
  "Une image PNG (fond transparent de préférence), JPG ou WebP, gardée pour vos prochaines vidéos.":
    "A PNG (preferably with a transparent background), JPG or WebP image, kept for your next videos.",

  // Traitement en série
  "Crée la vidéo sous-titrée de chaque vidéo transcrite de la file, l'une après l'autre, avec le style et les réglages actuels du module Sous-titres. Elles sont enregistrées à côté des fichiers d'origine.":
    "Creates the subtitled video for each transcribed video in the queue, one after the other, with the current style and settings of the Subtitles module. They are saved next to the original files.",
  "Créer toutes les vidéos": "Create all the videos",
  "Ouvrir le dossier": "Open the folder",
  "Les vidéos horizontales passent au format vertical.": "Landscape videos are switched to the vertical format.",
  "Créer la vidéo de {n} fichier ?": "Create the video for {n} file?",
  "Créer les vidéos de {n} fichiers ?": "Create the videos for {n} files?",
  "Chaque vidéo de la file est créée avec le style et les réglages actuels du module Sous-titres (découpage, coupe des blancs, son, logo, musique…), puis enregistrée à côté du fichier d'origine. Un projet dont vous avez déjà corrigé les sous-titres garde ses corrections.":
    "Each video in the queue is created with the current style and settings of the Subtitles module (splitting, silence cutting, sound, logo, music…), then saved next to the original file. A project whose subtitles you already corrected keeps its corrections.",
  "Créer les vidéos": "Create the videos",
  "Vidéos créées": "Videos created",
  "{n} vidéo créée": "{n} video created",
  "{n} vidéos créées": "{n} videos created",
  "Création des vidéos : {done} sur {total}": "Creating the videos: {done} of {total}",
  "(à côté des fichiers d'origine)": "(next to the original files)",
  "(ouvrez chaque projet pour l'enregistrer)": "(open each project to save it)",
  "Des vidéos sont déjà en cours de création.": "Videos are already being created.",
  "Aucune vidéo transcrite dans la file d'attente.": "No transcribed video in the queue.",
  "La vidéo n'a pas pu être créée.": "The video couldn't be created.",

  // Nouvelle version
  "Nouvelle version {version} disponible : la télécharger": "New version {version} available: download it",

  // Messages du serveur (server.py)
  "Le visage n'a pas pu être suivi : {detail}": "The face couldn't be followed: {detail}",
  "Fichier inconnu.": "Unknown file.",
  "Fichier trop volumineux.": "The file is too large.",
  "Choisissez un fichier de musique MP3, M4A, WAV, FLAC ou OGG.": "Choose an MP3, M4A, WAV, FLAC or OGG music file.",
  "Ce fichier de musique n'a pas pu être lu.": "This music file couldn't be read.",
  "Le fichier n'a pas pu être gardé : {detail}": "The file couldn't be kept: {detail}",
  "Aucun fichier.": "No file.",
});

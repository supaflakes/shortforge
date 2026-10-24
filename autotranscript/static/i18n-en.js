"use strict";
// Interface en anglais : textes de la page (index.html) et de l'accueil (app.js).
Object.assign(I18N.en, {
  // index.html : fenêtre et accueil
  "Réduire": "Minimize",
  "Fermer": "Close",
  "Tout reste sur votre ordinateur": "Everything stays on your computer",
  "Langue de l'interface": "Interface language",
  "Thème": "Theme",
  "Thème : automatique": "Theme: automatic",
  "Glissez une vidéo ou un fichier audio": "Drop a video or an audio file",
  "Un fichier, ou plusieurs à la suite. Tout se fait sur votre ordinateur, sans Internet.":
    "One file, or several in a row. Everything happens on your computer, without the Internet.",
  "Choisir des fichiers": "Choose files",
  "File d'attente": "Queue",
  "Retirer les fichiers terminés": "Remove finished files",
  "Projets récents": "Recent projects",
  "Réglages": "Settings",
  "Réglages de la transcription": "Transcription settings",
  "Modèles": "Models",
  "Bientôt : voix sans hésitations, filtres": "Coming soon: voice without hesitations, filters",
  "Modèle": "Model",
  "Gérer les modèles…": "Manage models…",
  "Carte graphique NVIDIA détectée": "NVIDIA graphics card detected",
  "Ne plus proposer": "Don't suggest again",
  "Ne plus proposer (l'accélération reste dans « Gérer les modèles… »)":
    "Don't suggest again (acceleration stays available in “Manage models…”)",
  "Langue parlée": "Spoken language",
  "Détection automatique": "Automatic detection",
  "Traduire en anglais": "Translate into English",
  "Le texte et les sous-titres seront en anglais, quelle que soit la langue parlée.":
    "The text and subtitles will be in English, whatever language is spoken.",
  "Lexique": "Word list",
  "Noms propres et mots rares…": "Proper nouns and rare words…",
  "Prénoms, lieux, marques… : Whisper les écrira plus souvent correctement.":
    "First names, places, brands…: Whisper will spell them right more often.",
  "Distinguer les personnes qui parlent": "Tell speakers apart",
  "« Personne 1 », « Personne 2 »… Un peu plus long.": "“Speaker 1”, “Speaker 2”… Takes a little longer.",
  "Nombre de personnes": "Number of speakers",
  "Si vous le connaissez, indiquez-le : le résultat sera bien plus fiable.":
    "If you know it, enter it: the result will be much more reliable.",
  "Prévenir quand c'est terminé": "Let me know when it's done",
  "Un son, et une notification si la fenêtre n'est pas au premier plan.":
    "A sound, and a notification if the window isn't in front.",
  "Lancer la transcription": "Start transcription",
  "Choisissez d'abord un fichier.": "Choose a file first.",
  "Modèles et application": "Models and application",
  "Modèles de transcription": "Transcription models",
  "Un modèle se télécharge une seule fois. Ensuite, tout fonctionne sans Internet.":
    "A model is downloaded only once. After that, everything works without the Internet.",
  "Vitesse": "Speed",
  "Application": "Application",

  // index.html : progression
  "Transcription en cours": "Transcription in progress",
  "Étapes": "Steps",
  "Préparation…": "Getting ready…",
  "Annuler": "Cancel",

  // index.html : résultat (lecteur, texte, sous-titres)
  "Fichier": "File",
  "Nouvelle transcription": "New transcription",
  "Rechercher dans le texte": "Search the text",
  "Rechercher dans le texte (Ctrl+F)": "Search the text (Ctrl+F)",
  "Un mot ou une phrase…": "A word or a phrase…",
  "Texte à rechercher": "Text to search for",
  "Résultat précédent": "Previous result",
  "Précédent (Maj+Entrée)": "Previous (Shift+Enter)",
  "Résultat suivant": "Next result",
  "Suivant (Entrée)": "Next (Enter)",
  "Fermer la recherche": "Close search",
  "Fermer (Échap)": "Close (Esc)",
  "Texte du sous-titre": "Subtitle text",
  "Aperçu exact de l'image": "Exact preview of the frame",
  "Aperçu exact (image de la vidéo finale)": "Exact preview (frame of the final video)",
  "Ce format de vidéo ne peut pas être lu dans l'aperçu. Les sous-titres s'affichent quand même, et le bouton « Aperçu exact » montre l'image réelle.":
    "This video format can't be played in the preview. The subtitles still show, and the “Exact preview” button shows the real frame.",
  "Texte": "Text",
  "Cliquez sur un mot pour aller à ce moment. Double-cliquez sur un mot pour le corriger ; sélectionnez plusieurs mots à la souris pour corriger tout le passage (Entrée ou le bouton « Corriger la sélection »). Les corrections sont reportées dans le texte exporté.":
    "Click a word to go to that moment. Double-click a word to fix it; select several words with the mouse to fix the whole passage (Enter or the “Fix selection” button). Fixes are carried over to the exported text.",
  "Cliquez sur un mot pour y aller, double-cliquez pour le corriger ; sélectionnez plusieurs mots pour corriger un passage.":
    "Click a word to go there, double-click to fix it; select several words to fix a passage.",
  "Annuler la dernière correction": "Undo the last fix",
  "Annuler (Ctrl+Z)": "Undo (Ctrl+Z)",
  "Rétablir la correction annulée": "Redo the undone fix",
  "Rétablir (Ctrl+Maj+Z)": "Redo (Ctrl+Shift+Z)",
  "Texte de la transcription": "Transcription text",
  "Corriger la sélection": "Fix selection",
  "Ce format audio ne peut pas être lu dans l'application. Le texte reste disponible.":
    "This audio format can't be played in the app. The text is still available.",
  "Position dans le fichier": "Position in the file",
  "Lecture": "Play",
  "Lecture ou pause (Espace). Flèches : avancer ou reculer d'une seconde (5 s avec Maj).":
    "Play or pause (Space). Arrows: move forward or back one second (5 s with Shift).",
  "Raccourcis clavier : Espace pour lire ou mettre en pause, flèches pour avancer ou reculer d'une seconde (5 secondes avec Maj)":
    "Keyboard shortcuts: Space to play or pause, arrows to move forward or back one second (5 seconds with Shift)",
  "Espace": "Space",
  "lecture": "play",
  "Affiche sur l'aperçu les zones de l'image souvent cachées par l'application (boutons, nom, légende, barres) : placez le sous-titre en dehors. Repères approximatifs, prévus pour les vidéos verticales ; ils n'apparaissent jamais dans la vidéo.":
    "Shows on the preview the parts of the frame often hidden by the app (buttons, name, caption, bars): keep the subtitle outside them. Approximate guides, made for vertical videos; they never appear in the video.",
  "Repères des zones cachées par les applications": "Guides for the areas hidden by apps",
  "Repères : aucun": "Guides: none",
  "Montre l'image exacte de la vidéo finale à cet instant": "Shows the exact frame of the final video at this moment",
  "Aperçu exact": "Exact preview",
  "Modules": "Modules",
  "Sous-titres incrustés dans la vidéo : texte et style": "Subtitles burned into the video: text and style",
  "Transcription": "Transcript",
  "Le texte de la transcription : Texte, Word, Dialogue ou sous-titres .srt": "The transcript text: Text, Word, Dialogue or .srt subtitles",
  "Bientôt": "Coming soon",
  "Bientôt : voix sans hésitations, musique de fond, filtres, miniature":
    "Coming soon: voice without hesitations, background music, filters, thumbnail",
  "Onglets": "Tabs",
  "Exporter le texte": "Export text",
  "Même taille et même fluidité que la vidéo d'origine, son d'origine conservé, qualité visuellement identique.":
    "Same size and smoothness as the original video, original sound kept, visually identical quality.",
  "Créer la vidéo": "Create video",

  // index.html : onglet Texte
  "Le découpage tient compte de la police et de la taille choisies : un sous-titre ne déborde jamais de l'image.":
    "Splitting takes the chosen font and size into account: a subtitle never goes past the edge of the frame.",
  "Découpage": "Splitting",
  "Nombre de mots maximum par sous-titre (style TikTok : 2 à 4)": "Maximum number of words per subtitle (TikTok style: 2 to 4)",
  "Moins de mots par sous-titre": "Fewer words per subtitle",
  "mots max": "words max",
  "Plus de mots par sous-titre": "More words per subtitle",
  "Retirer la ponctuation (virgules, points…)": "Remove punctuation (commas, periods…)",
  "Sans ponctuation": "No punctuation",
  "Ne pas mélanger deux phrases dans un même sous-titre": "Don't mix two sentences in the same subtitle",
  "Une phrase à la fois": "One sentence at a time",
  "Couper le sous-titre quand la personne fait une pause plus longue que cette durée":
    "Split the subtitle when the speaker pauses for longer than this",
  "Couper le sous-titre aux pauses de plus de": "Split the subtitle at pauses longer than",
  "Pause 0,3 s": "Pause 0.3 s",
  "Pause 0,5 s": "Pause 0.5 s",
  "Pause 1 s": "Pause 1 s",
  "Refait le découpage avec ces réglages. Vos corrections de texte seront remplacées.":
    "Splits the subtitles again with these settings. Your text fixes will be replaced.",
  "À vérifier": "To check",
  "Aucun mot à vérifier.": "No words to check.",
  "Noms propres et mots rares que l'application doit connaître": "Proper nouns and rare words the app should know",
  "Mot à vérifier précédent": "Previous word to check",
  "Précédent": "Previous",
  "Mot à vérifier suivant": "Next word to check",
  "Suivant": "Next",
  "Le texte est juste : il ne sera plus signalé": "The text is correct: it won't be flagged again",
  "C'est juste": "It's correct",
  "Réécouter ce passage": "Listen to this passage again",
  "Écouter": "Listen",
  "Faire la même chose partout où ces mots apparaissent": "Do the same everywhere these words appear",
  "Partout": "Everywhere",
  "Retenir ce mot pour les prochaines transcriptions": "Remember this word for future transcriptions",
  "Ajouter au lexique": "Add to word list",
  "Sous-titres": "Subtitles",
  "Les corrections, les mots en couleur et le style sont gardés avec la transcription, et reportés dans le texte exporté.":
    "Fixes, colored words and the style are kept with the transcription, and carried over to the exported text.",
  "Cliquez sur un texte pour le corriger, sur l'horaire pour y aller. Tout est gardé.":
    "Click a text to fix it, or its time to go there. Everything is kept.",
  "Annuler la dernière modification": "Undo the last change",
  "Rétablir la modification annulée": "Redo the undone change",
  "Enregistrer ces sous-titres (.srt)": "Save these subtitles (.srt)",

  // index.html : onglet Style
  "Styles prêts à l'emploi": "Ready-made styles",
  "Police": "Font",
  "Taille du texte": "Text size",
  "% de la largeur": "% of the width",
  "Hauteur à l'écran": "Height on screen",
  "% depuis le bas": "% from the bottom",
  "Lignes par sous-titre, au plus": "Lines per subtitle, at most",
  "Un sous-titre trop large pour l'image passe à la ligne ; au-delà, il est réduit pour tenir.":
    "A subtitle too wide for the frame wraps to the next line; beyond that, it is shrunk to fit.",
  "Apparition de chaque sous-titre": "How each subtitle appears",
  "« Pop »": "“Pop”",
  "Fondu": "Fade",
  "Aucune": "None",
  "Mots un par un": "Words one by one",
  "Chaque mot apparaît quand il est prononcé.": "Each word appears when it is spoken.",
  "Tout en majuscules": "All caps",
  "Mise en valeur": "Highlighting",
  "Mot prononcé": "Spoken word",
  "Couleur + taille": "Color + size",
  "Couleurs": "Colors",
  "Contour": "Outline",
  "Fond": "Background",
  "Épaisseur du contour": "Outline thickness",
  "Ombre portée": "Drop shadow",
  "Fond derrière le texte": "Background behind the text",
  "Une couleur de texte par personne": "One text color per speaker",
  "Le texte prend la couleur de la personne qui parle.": "The text takes the color of the person speaking.",
  "Création de la vidéo": "Video creation",
  "Utiliser la carte graphique": "Use the graphics card",

  // index.html : export du texte
  "Aperçu du fichier exporté": "Preview of the exported file",
  "Nommer les personnes": "Name the speakers",
  "(facultatif)": "(optional)",
  "Remplacez « Personne 1 », « Personne 2 »… par les vrais prénoms. Donnez le même nom à deux personnes pour les fusionner.":
    "Replace “Speaker 1”, “Speaker 2”… with their real names. Give two speakers the same name to merge them.",
  "Fichier .txt avec tout le texte": ".txt file with all the text",
  "Document .docx mis en page": "Formatted .docx document",
  "Une réplique par personne": "One line per speaker turn",
  "Fichier .srt (texte seul)": ".srt file (text only)",
  "Pour un dialogue, activez « Distinguer les personnes qui parlent » avant de lancer la transcription. Sans cela, le fichier contiendra le texte découpé en paragraphes.":
    "For a dialogue, turn on “Tell speakers apart” before starting the transcription. Otherwise, the file will contain the text split into paragraphs.",
  "Afficher les noms des personnes": "Show speaker names",
  "Afficher le minutage": "Show timestamps",
  "Par exemple [00:01:23]": "For example [00:01:23]",
  "Mots maximum par sous-titre": "Maximum words per subtitle",
  "Style TikTok : 2 à 4": "TikTok style: 2 to 4",
  "Limiter aussi le nombre de caractères": "Also limit the number of characters",
  "Caractères maximum (espaces compris)": "Maximum characters (spaces included)",
  "Les mots longs partent dans un sous-titre à part": "Long words go into a subtitle of their own",
  "Tout en MAJUSCULES": "ALL CAPS",
  "Retirer la ponctuation": "Remove punctuation",
  "Virgules, points…": "Commas, periods…",
  "Couper le sous-titre quand la personne fait une pause de plus de": "Split the subtitle when the speaker pauses for more than",
  "0,3 seconde": "0.3 second",
  "0,5 seconde": "0.5 second",
  "1 seconde": "1 second",
  "2 secondes": "2 seconds",
  "Après une pause, les mots suivants partent dans un nouveau sous-titre, même s'il en contient moins que le nombre choisi.":
    "After a pause, the next words go into a new subtitle, even if it holds fewer than the chosen number.",
  "Comment importer les sous-titres dans DaVinci Resolve ?": "How do I import the subtitles into DaVinci Resolve?",
  "Dans DaVinci Resolve, ouvrez votre projet, page": "In DaVinci Resolve, open your project on the",
  "(montage).": "page.",
  "Menu": "Menu",
  "(Fichier › Importer › Sous-titres) et choisissez le fichier": "and select your",
  "Le fichier apparaît dans le": "The file appears in the",
  ": faites-le glisser sur la timeline, au tout début (00:00:00:00) si votre vidéo commence au début de la timeline.":
    ": drag it onto the timeline, at the very start (00:00:00:00) if your video starts at the beginning of the timeline.",
  "Pour changer la police, la taille ou la position : sélectionnez la piste de sous-titres puis ouvrez l'":
    "To change the font, size or position: select the subtitle track, then open the ",
  "Enregistrer": "Save",
  "Aperçu du fichier": "File preview",
  "Copier tout le texte dans le presse-papiers": "Copy all the text to the clipboard",
  "Copier le texte": "Copy text",

  // index.html : lexique et questions
  "Écrivez ici les noms propres et les mots rares de vos vidéos (prénoms, lieux, marques…),":
    "Write the proper nouns and rare words from your videos here (first names, places, brands…),",
  "un par ligne": "one per line",
  ", avec la bonne orthographe.": ", spelled correctly.",
  "Mots du lexique, un par ligne": "Words of the word list, one per line",
  "Whisper les écrira plus souvent correctement, et les passages qui leur ressemblent (« Hotu Ali » pour « Hotuarii ») seront signalés dans « À vérifier », avec la bonne orthographe proposée. Mettez seulement les mots rares : une liste trop longue peut gêner Whisper.":
    "Whisper will spell them right more often, and passages that look like them (“Hotu Ali” for “Hotuarii”) will be flagged in “To check”, with the right spelling suggested. Only add rare words: a list that is too long can confuse Whisper.",
  "Confirmer": "Confirm",

  // app.js : thème et langue
  "automatique (réglage de l'ordinateur)": "automatic (computer setting)",
  "clair": "light",
  "sombre": "dark",
  "Thème : {label}. Cliquez pour changer.": "Theme: {label}. Click to change.",
  "Thème : {label}": "Theme: {label}",
  "Thème {label}.": "Theme: {label}.",
  "Langue de l'interface : français. Cliquez pour passer en anglais.": "Interface language: English. Click to switch to French.",

  // app.js : outils
  "Erreur {status}": "Error {status}",
  "{size} Go": "{size} GB",
  "{size} Mo": "{size} MB",
  "moins d'une minute": "less than a minute",
  "environ {duration}": "about {duration}",
  "Enregistré : {path}": "Saved: {path}",
  "Afficher dans le dossier": "Show in folder",

  // app.js : modèles
  "Recommandé": "Recommended",
  "Supprimée au prochain démarrage": "Deleted at next startup",
  "Installé": "Installed",
  "Supprimer ce modèle": "Delete this model",
  "Supprimer le modèle {name}": "Delete the {name} model",
  "Annuler le téléchargement": "Cancel download",
  "Réessayer": "Try again",
  "Télécharger": "Download",
  "{n} modèle installé": "{n} model installed",
  "{n} modèles installés": "{n} models installed",
  "Aucun modèle installé": "No model installed",
  "Supprimer le modèle « {name} » ?": "Delete the “{name}” model?",
  "Il faudra le télécharger à nouveau pour l'utiliser.": "You'll have to download it again to use it.",

  // app.js : projets récents
  "aujourd'hui à {time}": "today at {time}",
  "hier à {time}": "yesterday at {time}",
  "{n} projet": "{n} project",
  "{n} projets": "{n} projects",
  "traduit en anglais": "translated into English",
  "{n} personne": "{n} speaker",
  "{n} personnes": "{n} speakers",
  "texte seul (fichier déplacé)": "text only (file moved)",
  "texte seul": "text only",
  "Vidéo": "Video",
  "Fichier audio": "Audio file",
  "Ouvrir": "Open",
  "Retirer de la liste": "Remove from the list",
  "Retirer « {name} » de la liste": "Remove “{name}” from the list",
  "Retirer « {name} » des projets récents ?": "Remove “{name}” from recent projects?",
  "Le texte transcrit sera supprimé de l'ordinateur. Les fichiers déjà exportés ne sont pas touchés.":
    "The transcribed text will be deleted from the computer. Files you already exported are not touched.",
  "Retirer": "Remove",

  // app.js : personnes
  "Personne {n}": "Speaker {n}",
  "Les noms des personnes n'ont pas pu être enregistrés : {message}": "The speaker names could not be saved: {message}",
  "Nom de la personne {n}": "Name of speaker {n}",

  // app.js : choix des fichiers
  "Choisir d'autres fichiers": "Choose other files",
  "vidéo": "video",
  "audio": "audio",
  "{n} fichier": "{n} file",
  "{n} fichiers": "{n} files",
  "et {n} autre": "and {n} more",
  "et {n} autres": "and {n} more",
  "Lancer les {n} transcriptions": "Start the {n} transcriptions",
  "Ajouter à la file d'attente": "Add to queue",
  "Téléchargez d'abord un modèle (ci-dessus).": "Download a model first (above).",
  "Chargement des modèles…": "Loading models…",

  // Accueil : les modules
  "Des sous-titres animés, incrustés dans la vidéo.": "Animated subtitles, burned into the video.",
  "Le texte de ce qui est dit, à relire et à exporter.": "The text of what is said, to review and export.",
  "L'image de couverture, sans attendre de transcription.": "The cover image, without waiting for a transcription.",
  "Des morceaux instrumentaux créés par l'IA.": "Instrumental tracks created by AI.",
  "Glissez une vidéo": "Drop a video",
  "Elle est transcrite, puis vous préparez ses sous-titres. Un fichier, ou plusieurs à la suite.":
    "It is transcribed, then you prepare its subtitles. One file, or several in a row.",
  "Le texte de ce qui est dit, à relire et à exporter. Un fichier, ou plusieurs à la suite.":
    "The text of what is said, to review and export. One file, or several in a row.",
  "Elle s'ouvre tout de suite dans le module Miniature, sans transcription.":
    "It opens right away in the Thumbnail module, without a transcription.",
  "Choisir une vidéo": "Choose a video",
  "Ouverture de la vidéo…": "Opening the video…",
  "Choisissez une vidéo : elle s'ouvre tout de suite dans le module Miniature, sans transcription.":
    "Choose a video: it opens right away in the Thumbnail module, without a transcription.",
  "Les titres proposés pour la miniature viennent de ce qui est dit dans la vidéo : vous pourrez la transcrire depuis le module, quand vous le voulez, sans perdre votre miniature.":
    "The titles suggested for the thumbnail come from what is said in the video: you can transcribe it from the module whenever you want, without losing your thumbnail.",

  // Vidéo pas encore transcrite
  "pas encore transcrite": "not transcribed yet",
  "vidéo plus disponible": "video no longer available",
  "Cette vidéo n'est pas encore transcrite": "This video isn't transcribed yet",
  "Les sous-titres et le texte viennent de ce qui est dit dans la vidéo. Votre miniature est gardée.":
    "The subtitles and the text come from what is said in the video. Your thumbnail is kept.",
  "Transcrire la vidéo": "Transcribe the video",
  "Avec les réglages de l'accueil : {model}, {language}.": "With the home screen settings: {model}, {language}.",
  "Téléchargez d'abord un modèle de transcription (accueil, « Gérer les modèles… »).":
    "First download a transcription model (home screen, “Manage models…”).",
  "La vidéo n'est plus disponible : elle a été déplacée ou supprimée.": "The video is no longer available: it was moved or deleted.",
  "Les titres proposés viennent de ce qui est dit : transcrivez d'abord la vidéo.":
    "Suggested titles come from what is said: transcribe the video first.",
  "La miniature a besoin d'une vidéo : ce fichier n'a pas d'image.": "The thumbnail needs a video: this file has no picture.",
  "Cette vidéo est déjà transcrite.": "This video is already transcribed.",
  "Cette vidéo est déjà en cours de transcription.": "This video is already being transcribed.",
  "Le modèle {name} ne sait pas traduire : choisissez un autre modèle (Whisper Large V3 ou Medium de préférence).":
    "The {name} model can't translate: choose another model (preferably Whisper Large V3 or Medium).",
  "Les fichiers sont transcrits l'un après l'autre, avec ces réglages. Suivez-les dans la file d'attente.":
    "The files are transcribed one after the other, with these settings. Follow them in the queue.",
  "Impossible d'ouvrir le fichier : {message}": "The file couldn't be opened: {message}",
  "Lecture du fichier…": "Reading the file…",

  // app.js : progression
  "Écoulé : {duration}": "Elapsed: {duration}",
  "le processeur": "the processor",
  "la carte graphique NVIDIA": "the NVIDIA graphics card",
  "la puce Apple (MLX)": "the Apple chip (MLX)",
  "Calcul par {device}.": "Computed by {device}.",
  "Envoi du fichier à l'application…": "Sending the file to the app…",
  "Le fichier n'a pas pu être lu.": "The file could not be read.",
  "L'envoi du fichier a échoué.": "Sending the file failed.",
  "Impossible de joindre l'application. Est-elle toujours ouverte ?": "Can't reach the app. Is it still open?",
  "Transcription terminée": "Transcription finished",
  "La transcription a échoué.": "The transcription failed.",
  "Transcription interrompue": "Transcription stopped",
  "Temps restant estimé pour cette étape : {eta}": "Estimated time left for this step: {eta}",
  "En attente de la fin des autres transcriptions…": "Waiting for the other transcriptions to finish…",
  "Annulation…": "Canceling…",

  // app.js : file d'attente
  "« {name} » n'a pas pu être ajouté à la file d'attente : {message}": "“{name}” couldn't be added to the queue: {message}",
  "{n} fichier transcrit": "{n} file transcribed",
  "{n} fichiers transcrits": "{n} files transcribed",
  "{n} erreur": "{n} error",
  "{n} erreurs": "{n} errors",
  "File d'attente terminée": "Queue finished",
  "Prochaine transcription": "Next up",
  "En attente": "Waiting",
  "reste {eta}": "{eta} left",
  "Terminé": "Done",
  "Annulé": "Canceled",
  "Annuler la transcription de « {name} »": "Cancel the transcription of “{name}”",
  "En attente d'envoi": "Waiting to be sent",
  "{n} à faire": "{n} to do",
  "{n} terminée": "{n} done",
  "{n} terminées": "{n} done",

  // app.js : résultat et export
  "Modèle : {name}": "Model: {name}",
  "Traduit en anglais par Whisper": "Translated into English by Whisper",
  "Calculé en {duration} par {device}": "Computed in {duration} by {device}",
  "Transcription rouverte : la vidéo n'est plus disponible. Le texte, les sous-titres et les exports restent utilisables ; pour créer la vidéo sous-titrée, relancez la transcription du fichier.":
    "Reopened transcription: the video is no longer available. The text, subtitles and exports can still be used; to create the subtitled video, transcribe the file again.",
  "Transcription rouverte : le fichier audio n'est plus disponible. Le texte et les exports restent utilisables.":
    "Reopened transcription: the audio file is no longer available. The text and exports can still be used.",
  "Enregistrer le fichier texte": "Save the text file",
  "Enregistrer le document Word": "Save the Word document",
  "Enregistrer le dialogue": "Save the dialogue",
  "Enregistrer les sous-titres (.srt)": "Save the subtitles (.srt)",
  "Sous-titre le plus long : {n} caractères (« {text} »). S'il rentre à l'écran, tous les autres rentrent aussi.":
    "Longest subtitle: {n} characters (“{text}”). If it fits on screen, all the others fit too.",
  "le presse-papiers n'est pas accessible.": "the clipboard can't be accessed.",
  "Texte copié dans le presse-papiers.": "Text copied to the clipboard.",
  "Impossible de copier : {message}": "Couldn't copy: {message}",
  "Revenir à l'accueil pendant la création de la vidéo ?": "Go back to the home screen while the video is being created?",
  "La vidéo continue d'être créée. Pour l'enregistrer, rouvrez ensuite ce projet depuis « Projets récents ».":
    "The video keeps being created. To save it, reopen this project later from “Recent projects”.",
  "Revenir à l'accueil": "Back to home",

  // app.js : démarrage
  "ShortForge {version} · Modèles enregistrés dans : {folder}": "ShortForge {version} · Models saved in: {folder}",
  "Impossible de joindre l'application. Relancez-la puis rechargez cette page.": "Can't reach the app. Restart it, then reload this page.",
});

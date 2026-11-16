"use strict";
// Interface en anglais : messages envoyés par le serveur (fichiers Python).
Object.assign(I18N.en, {
  // models.py : catalogue des modèles (noms et descriptions)
  "Séparation des voix": "Speaker separation",
  "Accélération NVIDIA": "NVIDIA acceleration",
  "Le meilleur compromis : très précis et rapide.": "The best balance: very accurate and fast.",
  "Le plus précis, mais nettement plus lent.": "The most accurate, but much slower.",
  "Bonne précision, vitesse moyenne.": "Good accuracy, medium speed.",
  "Rapide, précision correcte.": "Fast, with decent accuracy.",
  "Très rapide et léger, pour faire des essais.": "Very fast and light, good for trying things out.",
  "Permet de distinguer les personnes qui parlent (Personne 1, Personne 2…). Téléchargé automatiquement si besoin.":
    "Tells apart the people speaking (Speaker 1, Speaker 2…). Downloaded automatically when needed.",
  "Plusieurs fois plus rapide avec votre carte graphique NVIDIA.": "Several times faster with your NVIDIA graphics card.",

  // models.py : erreurs de téléchargement (fenêtre « Gérer les modèles… ») et suppression
  "Le dépôt {repo} ne contient pas de modèle utilisable.": "The {repo} repository doesn't contain a usable model.",
  "Le téléchargement a été interrompu (connexion coupée) : réessayez, il reprendra là où il s'est arrêté.":
    "The download was interrupted (connection lost): try again, it will pick up where it left off.",
  "Fichier {name} introuvable dans l'archive.": "File {name} not found in the archive.",
  "Le paquet {name} {version} n'existe pas pour Windows.": "The {name} {version} package isn't available for Windows.",
  "Aucune bibliothèque trouvée dans {name}.": "No library found in {name}.",
  "Le fichier {name} est abîmé : réessayez.": "The {name} file is damaged: try again.",
  "Le téléchargement a échoué.": "The download failed.",
  "Plus assez d'espace sur le disque.": "Not enough disk space.",
  "Le serveur a refusé le téléchargement (erreur {code}).": "The server refused the download (error {code}).",
  "Impossible de se connecter. Vérifiez votre connexion Internet.": "Can't connect. Check your internet connection.",
  "Le téléchargement a échoué : {detail}": "The download failed: {detail}",
  "Ces fichiers sont utilisés par l'application : ils seront supprimés au prochain démarrage.":
    "These files are in use by the app: they will be deleted the next time it starts.",

  // jobs.py : étapes en cours (job.stage)
  "En attente…": "Waiting…",
  "Téléchargement du modèle de séparation des voix": "Downloading the speaker separation model",
  "Lecture du fichier": "Reading the file",
  "Chargement du modèle {model}": "Loading the {model} model",
  "Reconnaissance de la parole": "Recognizing speech",
  "Reconnaissance de la parole et traduction en anglais": "Recognizing speech and translating into English",
  "Détection des pauses": "Detecting pauses",
  "Identification des personnes": "Identifying speakers",
  "La carte graphique a échoué : nouvel essai avec le processeur": "The graphics card failed: trying again with the processor",
  "Reconnaissance de la parole avec le processeur": "Recognizing speech with the processor",
  "Terminé": "Done",
  "Annulé": "Canceled",

  // jobs.py : grandes étapes (job.steps), affichées avec trc("étape", nom) ; « Envoi » vient de app.js
  "étape|Envoi": "Upload",
  "étape|Téléchargement": "Download",
  "étape|Lecture": "Reading",
  "étape|Modèle": "Model",
  "étape|Transcription": "Transcription",
  "étape|Traduction": "Translation",
  "étape|Pauses": "Pauses",
  "étape|Personnes": "Speakers",

  // jobs.py : erreurs (job.error) ; « Une erreur inattendue… » vient aussi de video.py
  "Le modèle {model} n'est pas téléchargé.": "The {model} model isn't downloaded.",
  "Le modèle {model} ne sait pas traduire : choisissez un autre modèle (Whisper Large V3 ou Medium de préférence).":
    "The {model} model can't translate: choose another model (preferably Whisper Large V3 or Medium).",
  "Le modèle {model} n'a pas pu être chargé. Il est peut-être incomplet : supprimez-le puis téléchargez-le à nouveau.":
    "The {model} model could not be loaded. It may be incomplete: delete it and download it again.",
  "Impossible de télécharger le modèle de séparation des voix : {detail} Vous pouvez aussi décocher « Distinguer les personnes ».":
    "Couldn't download the speaker separation model: {detail} You can also uncheck “Tell speakers apart”.",
  // … le même, avec les erreurs de téléchargement qui contiennent déjà une valeur (models.py)
  "Impossible de télécharger le modèle de séparation des voix : Le serveur a refusé le téléchargement (erreur {code}). Vous pouvez aussi décocher « Distinguer les personnes ».":
    "Couldn't download the speaker separation model: The server refused the download (error {code}). You can also uncheck “Tell speakers apart”.",
  "Impossible de télécharger le modèle de séparation des voix : Le téléchargement a échoué : {detail} Vous pouvez aussi décocher « Distinguer les personnes ».":
    "Couldn't download the speaker separation model: The download failed: {detail} You can also uncheck “Tell speakers apart”.",
  "Impossible de télécharger le modèle de séparation des voix : Fichier {name} introuvable dans l'archive. Vous pouvez aussi décocher « Distinguer les personnes ».":
    "Couldn't download the speaker separation model: File {name} not found in the archive. You can also uncheck “Tell speakers apart”.",
  "Pas assez de mémoire. Essayez un modèle plus petit.": "Not enough memory. Try a smaller model.",
  "Une erreur inattendue s'est produite : {detail}": "An unexpected error occurred: {detail}",

  // jobs.py : remarques sur le résultat (transcript.warnings)
  "Les personnes n'ont pas pu être distinguées ({detail}). Le texte reste disponible.":
    "Speakers couldn't be told apart ({detail}). The text is still available.",
  // … le même, avec l'erreur de diarize.py qui contient déjà une valeur
  "Les personnes n'ont pas pu être distinguées (Le calcul s'est arrêté de façon inattendue (code {code}).). Le texte reste disponible.":
    "Speakers couldn't be told apart (The processing stopped unexpectedly (code {code}).). The text is still available.",
  "Aucune parole n'a été détectée dans ce fichier.": "No speech was detected in this file.",

  // server.py
  "Modèle inconnu.": "Unknown model.",
  "Ce modèle est utilisé par une transcription en cours : attendez la fin ou annulez-la.":
    "This model is being used by a transcription in progress: wait until it finishes or cancel it.",
  "Choisissez un modèle de transcription déjà téléchargé.": "Choose a transcription model that's already downloaded.",
  "Ce fichier est introuvable. A-t-il été déplacé ou supprimé ?": "This file can't be found. Was it moved or deleted?",
  "Réception du fichier…": "Receiving the file…",
  "Le fichier envoyé est vide.": "The file you sent is empty.",
  "La réception du fichier a échoué.": "The file couldn't be received.",
  "Fichier introuvable.": "File not found.",
  "Transcription introuvable.": "Transcription not found.",
  "Noms invalides : {detail}": "Invalid names: {detail}",
  "Sous-titres invalides : {detail}": "Invalid subtitles: {detail}",
  "corps invalide": "invalid data",
  "Format d'export inconnu : {format}": "Unknown export format: {format}",
  "Options d'export invalides : {detail}": "Invalid export options: {detail}",
  "Lexique invalide : {detail}": "Invalid word list: {detail}",
  "Le lexique n'a pas pu être enregistré : {detail}": "The word list couldn't be saved: {detail}",
  "Action inconnue.": "Unknown action.",
  "{detail} La liste des mots à vérifier a été mise à jour.": "{detail} The list of words to check has been updated.",
  "Demande invalide : {detail}": "Invalid request: {detail}",
  "Réglages invalides : {detail}": "Invalid settings: {detail}",
  "La vidéo n'est plus disponible : relancez la transcription du fichier.":
    "The video is no longer available: transcribe the file again.",
  "Le fichier n'est plus disponible : relancez la transcription.": "The file is no longer available: run the transcription again.",
  "Il n'y a aucun sous-titre à incruster.": "There are no subtitles to burn into the video.",
  "Aucun export en cours.": "No export in progress.",
  "La vidéo n'est pas disponible.": "The video isn't available.",
  "Requête refusée.": "Request refused.",

  // engine.py : ce qui fait le calcul, et pourquoi la carte graphique n'est pas utilisée
  "processeur": "processor",
  "carte graphique NVIDIA": "NVIDIA graphics card",
  "puce Apple (MLX)": "Apple chip (MLX)",
  "Carte graphique NVIDIA détectée : installez « Accélération NVIDIA » (accueil, « Gérer les modèles… ») pour qu'elle fasse la transcription.":
    "NVIDIA graphics card detected: install “NVIDIA acceleration” (home screen, “Manage models…”) so it can do the transcription.",
  "La carte graphique NVIDIA n'a pas pu être utilisée ({detail}) : transcription par le processeur.":
    "The NVIDIA graphics card couldn't be used ({detail}): transcribing with the processor instead.",
  "La carte graphique NVIDIA a échoué pendant la transcription : transcription par le processeur.":
    "The NVIDIA graphics card failed during the transcription: transcribing with the processor instead.",

  // audio.py
  "Impossible de lire ce fichier. Vérifiez qu'il s'agit bien d'un fichier audio ou vidéo.":
    "This file can't be read. Make sure it's an audio or video file.",
  "Ce fichier ne contient pas de piste audio.": "This file has no audio track.",
  "La piste audio de ce fichier est vide.": "This file's audio track is empty.",

  // diarize.py (dans la remarque « Les personnes n'ont pas pu être distinguées (…) », voir jobs.py)
  "Les fichiers du modèle de séparation des voix sont invalides.": "The speaker separation model files are invalid.",
  "Le calcul s'est arrêté de façon inattendue (code {code}).": "The processing stopped unexpectedly (code {code}).",

  // review.py (dans « {detail} La liste des mots à vérifier a été mise à jour. » et « Demande invalide : {detail} »)
  "Ce passage a changé entre-temps.": "This passage has changed in the meantime.",
  "Les mots de ce sous-titre ne se suivent pas dans le texte (sous-titres fusionnés après une suppression) : la correction reste dans les sous-titres, mais n'est pas reportée dans le texte exporté.":
    "The words in this subtitle aren't next to each other in the text (subtitles merged after a deletion): the correction stays in the subtitles, but isn't carried over to the exported text.",
  "mot invalide": "invalid word",

  // video.py : aperçu et vidéo sous-titrée ; « L'aperçu… » vient aussi de server.py
  "L'aperçu n'a pas pu être créé : {detail}": "The preview couldn't be created: {detail}",
  "erreur inconnue": "unknown error",
  "La vidéo n'a pas pu être créée.": "The video couldn't be created.",
  "La vidéo n'a pas pu être créée. {detail}": "The video couldn't be created. {detail}",
  "La carte graphique n'a pas pu être utilisée : la vidéo a été créée par le processeur.":
    "The graphics card couldn't be used: the video was created with the processor instead.",

  // subtitles.py : noms des styles prêts à l'emploi (Hormozi, MrBeast, Impact : noms propres)
  "Surligneur": "Highlighter",
  "Mot à mot": "Word by word",
  "Néon": "Neon",
  "Marqueur": "Marker",
  "Fond noir": "Black background",

  // languages.py : menu des langues, puis language_name() (en minuscules) dans le résumé du résultat
  "Français": "French",
  "Anglais": "English",
  "Espagnol": "Spanish",
  "Allemand": "German",
  "Italien": "Italian",
  "Portugais": "Portuguese",
  "Néerlandais": "Dutch",
  "Arabe": "Arabic",
  "Russe": "Russian",
  "Chinois": "Chinese",
  "Japonais": "Japanese",
  "Coréen": "Korean",
  "Turc": "Turkish",
  "Polonais": "Polish",
  "Ukrainien": "Ukrainian",
  "Hindi": "Hindi",
  "français": "French",
  "anglais": "English",
  "espagnol": "Spanish",
  "allemand": "German",
  "italien": "Italian",
  "portugais": "Portuguese",
  "néerlandais": "Dutch",
  "arabe": "Arabic",
  "russe": "Russian",
  "chinois": "Chinese",
  "japonais": "Japanese",
  "coréen": "Korean",
  "turc": "Turkish",
  "polonais": "Polish",
  "ukrainien": "Ukrainian",
  "hindi": "Hindi",

  // server.py et jobs.py : remplacer la vidéo d'un projet
  "Seule la vidéo d'un projet vidéo peut être remplacée.": "Only the video of a video project can be replaced.",
  "Attendez la fin de la transcription ou de la création de la vidéo.": "Wait until the transcription or the video creation is finished.",
  "Ce fichier n'est pas une vidéo : choisissez la nouvelle version de la vidéo.": "This file isn't a video: choose the new version of the video.",
  "Durée différente.": "Different length.",

  // server.py, subtitles.py : styles de sous-titres enregistrés, propositions, coupes, recadrage
  "Demande inconnue.": "Unknown request.",
  "style invalide": "invalid style",
  "réglages du style absents": "the style settings are missing",
  "durée des blancs invalide": "invalid silence length",
  "position du recadrage invalide": "invalid framing position",
});

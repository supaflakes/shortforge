# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

ShortForge (anciennement « Auto Transcript ») : application de bureau locale pour transcrire des
vidéos courtes (Whisper), les sous-titrer (incrustation FFmpeg) et créer leur miniature. Tout le
projet — code, commentaires, messages de commit, notes de version — est écrit **en français**,
dans un langage simple destiné à des non-techniciens ; garder ce ton.

## Commandes

Le lanceur (`lancer.py`, appelé par `Lancer-Windows.bat` / `Lancer-Mac.command` / `Lancer-Linux.sh`)
crée `.venv`, installe `requirements.txt` (une fois par empreinte du fichier, notée dans
`.venv/installation-ok.txt`) puis exécute `python -m autotranscript`.

```bash
.venv/Scripts/python -m pip install -r requirements-dev.txt   # Mac/Linux : .venv/bin/python
.venv/Scripts/python -m pytest -q                              # tous les tests (~15 s)
.venv/Scripts/python -m pytest tests/test_subtitles.py -k nom_du_test
.venv/Scripts/python -m autotranscript --browser               # interface dans le navigateur
.venv/Scripts/python -m autotranscript --no-browser --port 8765  # serveur seul
```

Pas de linter ni d'étape de build pour l'interface (JS/CSS servis tels quels). La CI
(`.github/workflows/tests.yml`) lance pytest sous Linux avec Python 3.10 et 3.13 : rester
compatible 3.10. `AUTOTRANSCRIPT_ENGINE` force le moteur de transcription (`mlx`, `ctranslate2`).

## Architecture

- **Démarrage** : `__main__.py` lance uvicorn (Starlette, `server.py`) dans un thread sur
  `127.0.0.1`, puis ouvre la fenêtre pywebview (`desktop.py`, sans barre de titre) ou, à défaut,
  le navigateur. Fermer la fenêtre arrête le serveur ; le `lifespan` du serveur nettoie les
  dossiers de travail temporaires (`autotranscript-*`).
- **Sécurité du serveur local** : `TrustedHostMiddleware` (127.0.0.1/localhost) et toutes les
  requêtes d'API doivent porter l'en-tête `X-Auto-Transcript: 1` (ajouté par `API_HEADERS` dans
  `static/app.js`). Toute nouvelle requête côté page doit passer par ces en-têtes. La langue de
  la page est envoyée par `X-Auto-Transcript-Lang`.
- **Projets = `Job`** (`jobs.py`) : `JobManager` exécute une transcription à la fois, en file
  d'attente, en arrière-plan (audio → détection de parole → Whisper via `engine.py` → séparation
  des voix `diarize.py` → `transcript.py`). Un projet peut aussi être une vidéo ouverte sans
  transcription (module Miniature) puis transcrite plus tard dans le même projet. La page
  interroge l'état par `job_status`.
- **Moteurs** : `acceleration.py` choisit processeur, NVIDIA (bibliothèques CUDA téléchargées
  à la demande) ou puce Apple (mlx-whisper, installé par le lanceur avec `--no-deps`).
  `models.py` gère le catalogue et les téléchargements (reprise, annulation) dans `modeles/`.
- **Sous-titres** : `exporters.py` découpe en `Cue` et produit texte/Word/dialogue/`.srt` ;
  `subtitles.py` gère le style et génère le `.ass` ; `video.py` fait l'aperçu, les images et le
  rendu FFmpeg (`imageio-ffmpeg`), avec repli sur le processeur si l'encodeur GPU échoue, et
  pose la miniature au début de la vidéo. `fonts.py` + `resources/polices.json` donnent la
  largeur du texte par police : pour ajouter une police, la mettre dans `static/fonts/` avec sa
  licence, l'ajouter dans `outils/mesurer_polices.py` et relancer ce script.
- **Mise en valeur et montage** : un mot peut être agrandi (`CueWord.big`, `EMPHASIS_SCALE`) et
  un sous-titre avoir un emoji (`Cue.emoji`) ; `keywords.py` et `emojis.py` font les propositions
  automatiques. Les emojis sont des images Twemoji (`static/emojis/`, catalogue
  `resources/emojis.json`) posées par FFmpeg ; leur place est calculée par `emojis.emoji_box`,
  reproduite dans `studio.js` (`emojiBox`). `cuts.py` calcule les blancs et les « euh » retirés
  (la page les saute pendant la lecture) ; `video.Edit` porte le recadrage vertical
  (`vertical_crop`) et les coupes jusqu'au graphe de filtres FFmpeg. Les styles de sous-titres
  enregistrés (« Mes styles ») sont dans `subtitles.py` (`styles-sous-titres.json`).
- **Montage de la vidéo créée** : `video.Edit` porte aussi l'extrait gardé (`trim`, lu par FFmpeg
  avec `-ss`/`-t` : `Edit.local` remet alors tous les moments à zéro), les coupes à la main, les
  zooms (`Cue.zoom`, `video.zoom_at`), le cadrage qui suit le visage (`faces.py`, modèle
  `resources/visages.onnx` calculé par onnxruntime ; trajet `Edit.track`), le son (`loudnorm`,
  réduction du bruit), la musique de fond et le logo (fichiers de l'utilisateur gardés par
  `montage.py`) et la barre de progression (`subtitles.progress_event`). Côté serveur, `_edit`
  construit l'`Edit` à partir de la demande de la page ; côté page, `static/montage.js` tient ces
  réglages (`montageBody`) et reproduit les calculs dans l'aperçu (`zoomAt`, `trackPosition`,
  `renderLogo`). `passages.py` (meilleurs passages), `publish.py` (titres, description,
  mots-dièse) et `keywords.suggest_zooms` sont des règles simples sur le texte, sans modèle.
  Le traitement en série (`server.Batch`) crée les vidéos de la file d'attente l'une après
  l'autre. `updates.py` demande à GitHub la dernière version publiée (une fois par lancement).
- **Miniature** : dessinée côté page sur un canvas (`static/thumbnail.js`) — l'image vue est
  l'image enregistrée ; `thumbnail.py` fournit styles, validation et images proposées.
- **Données utilisateur** : sous `desktop.data_dir()` (`%LOCALAPPDATA%\ShortForge` sous Windows,
  avec migration depuis l'ancien dossier Auto Transcript) : `historique/` (`history.py`, format
  versionné par `history.VERSION`), lexique, langue, styles de miniature, `journal.txt`.
  `tests/conftest.py` redirige automatiquement tous ces chemins vers un dossier temporaire :
  tout nouveau fichier de données doit avoir une fonction de chemin et être ajouté à ce fixture.
- **Interface** (`static/`) : scripts classiques chargés par `index.html` (pas de modules ES),
  qui partagent donc un même espace de noms global — `tests/test_page_scripts.py` interdit deux
  noms de premier niveau identiques entre fichiers, et deux éléments de `index.html` avec le même `id`. `app.js` (accueil, réglages, appels API),
  `studio.js` (lecteur, forme d'onde, éditeur de sous-titres), `montage.js` (montage, voir plus haut), `transcript.js`, `review.js`,
  `thumbnail.js`, `frame.js` (bords de fenêtre).

## Traduction (fr/en)

Le texte français écrit dans le code **est la clé** de traduction : `tr("…")`, `trn(n, sing, plur)`,
`trc(…)` dans les scripts, textes de `index.html` traduits au démarrage, dictionnaires dans
`static/i18n-en*.js` (`i18n-en-server.js` pour les messages renvoyés par Python). Côté Python,
`i18n.py` traduit les fichiers exportés et les fenêtres natives. Tout texte ajouté ou modifié
dans l'interface ou dans un message serveur doit avoir son entrée anglaise :
`tests/test_i18n.py` échoue sinon.

## Versions et installateur

Une nouvelle version = changer `__version__` dans `autotranscript/__init__.py` et réécrire
`installer/notes-de-version.md` (commit « Version X.Y.Z : … »). L'installateur Windows (Python
3.12 embarqué, Inno Setup `installer/auto-transcript.iss`, `installer/build_windows.py`,
`installer/smoke_test.py`) est fabriqué par le workflow GitHub « Installateur Windows », lancé
à la main avec le numéro de version. `legacy.py` supprime au démarrage les restes des anciennes
versions (script DaVinci Resolve).

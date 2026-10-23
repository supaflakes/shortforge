"""Langue de l'interface (français ou anglais), côté Python.

La page web se traduit elle-même (static/i18n.js). Python n'a besoin de la
langue que pour ce qu'il écrit lui-même : le contenu des fichiers exportés
(« Personne 1 », titres du document Word…) et les fenêtres de l'ordinateur
(« Enregistrer sous », question avant de fermer, menus du Mac).

La page envoie sa langue avec chaque demande (en-tête X-Auto-Transcript-Lang).
La dernière langue utilisée est retenue sur l'ordinateur, pour que les menus
et les fenêtres soient dans la bonne langue dès le démarrage suivant.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

LANGS = ("fr", "en")
DEFAULT = "fr"

_lock = threading.Lock()
_current: Optional[str] = None

# Textes écrits par Python, en anglais (la clé est le texte français).
EN = {
    # Fichiers exportés (exporters.py)
    "Personne {n}": "Speaker {n}",
    "{name} : {text}": "{name}: {text}",
    "Transcription – {name}": "Transcription – {name}",
    "Date : {date}": "Date: {date}",
    "Durée : {duration}": "Duration: {duration}",
    "Langue : {language}": "Language: {language}",
    "Personnes : {names}": "Speakers: {names}",
    "%d/%m/%Y": "%m/%d/%Y",
    # Fenêtres de l'ordinateur (desktop.py)
    "Fichiers audio et vidéo": "Audio and video files",
    "Tous les fichiers": "All files",
    "Fichier {extension}": "{extension} file",
    "{reason}\nFermer quand même ? Le calcul sera perdu.": "{reason}\nClose anyway? The work in progress will be lost.",
    "La transcription de « {name} » est en cours.": "The transcription of “{name}” is in progress.",
    "{n} transcriptions sont en cours ou en attente.": "{n} transcriptions are in progress or waiting.",
    "La vidéo sous-titrée de « {name} » est en cours de création.": "The subtitled video of “{name}” is being created.",
    "La musique est en cours de création.": "Music is being created.",
    "La musique est en cours de téléchargement.": "Music is being downloaded.",
}


def settings_path() -> Path:
    from .desktop import data_dir  # pas au chargement : desktop.py utilise ce module

    return data_dir() / "langue.txt"


def language() -> str:
    """Langue de l'interface : la dernière choisie dans la page, sinon le français."""
    global _current
    with _lock:
        if _current is None:
            try:
                saved = settings_path().read_text(encoding="utf-8").strip()
            except OSError:
                saved = ""
            _current = saved if saved in LANGS else DEFAULT
        return _current


def set_language(lang: str) -> None:
    """Retient la langue de la page (enregistrée seulement si elle change)."""
    global _current
    if lang not in LANGS or lang == language():
        return
    with _lock:
        _current = lang
        try:
            settings_path().write_text(lang, encoding="utf-8")
        except OSError:
            pass  # sans importance : elle sera redemandée au prochain démarrage


def tr(text: str, lang: Optional[str] = None, /, **values) -> str:
    """Le texte dans la langue `lang` (par défaut celle de l'interface), avec
    les valeurs `values` glissées à la place des {…}."""
    template = EN.get(text, text) if (lang or language()) == "en" else text
    return template.format(**values) if values else template

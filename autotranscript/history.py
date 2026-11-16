"""Historique des transcriptions : le texte de chaque transcription est gardé sur
l'ordinateur pour pouvoir le rouvrir plus tard, sans refaire le calcul.

Le fichier audio ou vidéo, lui, n'est pas gardé (il peut peser plusieurs Go) :
une transcription rouverte permet d'exporter et de corriger le texte, et de
préparer les sous-titres, mais pas de créer la vidéo sous-titrée.

Chaque transcription est rangée dans le dossier « historique » des données de
l'application (« <id>.json »), et le fichier « index.json » en garde la liste.
Une vidéo ouverte pour sa miniature, sans transcription, y est aussi (texte vide,
« transcribed » à false).

Avec le texte sont gardés : les noms des personnes, les sous-titres corrigés à
la main, le style choisi et la miniature (pour retrouver le travail en cours), et le chemin
du fichier d'origine quand il a été lu directement là où il est : s'il n'a pas
bougé, la transcription rouverte retrouve sa vidéo. Une miniature faite dans un
autre logiciel et importée par l'utilisateur est rangée à côté
(« <id>-miniature.jpg », « .png » ou « .webp »).
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from .desktop import data_dir, write_atomic
from .subtitles import cue_to_json
from .transcript import Transcript, Word

MAX_ENTRIES = 30
IMAGE_EXTENSIONS = ("jpg", "png", "webp")  # miniature importée par l'utilisateur
VERSION = 3  # 2 : sous-titres corrigés, style et chemin du fichier d'origine ; 3 : miniature

_lock = threading.Lock()


def history_dir() -> Path:
    folder = data_dir() / "historique"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def valid_id(job_id) -> bool:
    """Un numéro de projet n'a que des lettres et des chiffres (jamais « .. » ni « \\ »)."""
    return isinstance(job_id, str) and bool(job_id) and all(ch.isalnum() for ch in job_id)


def entry_path(job_id: str) -> Path:
    return history_dir() / f"{job_id}.json"


# --------------------------------------------------------------------------
# Transcription ↔ JSON
# --------------------------------------------------------------------------


def transcript_to_dict(transcript: Transcript) -> dict:
    return {
        "source_name": transcript.source_name,
        "language": transcript.language,
        "translated_from": transcript.translated_from,
        "duration": transcript.duration,
        "model_name": transcript.model_name,
        "has_speakers": transcript.has_speakers,
        "warnings": list(transcript.warnings),
        "speech_regions": [[round(a, 3), round(b, 3)] for a, b in transcript.speech_regions],
        "peaks": list(transcript.peaks),
        "next_id": transcript.next_id,
        # Un mot : début, fin, texte, passage, personne, confiance, vérifié, numéro.
        "words": [
            [round(w.start, 3), round(w.end, 3), w.text, w.segment, w.speaker, round(w.probability, 3),
             w.checked, w.id]
            for w in transcript.words
        ],
    }


def transcript_from_dict(data: dict) -> Transcript:
    words = [
        Word(start=float(w[0]), end=float(w[1]), text=str(w[2]), segment=int(w[3]),
             speaker=None if w[4] is None else int(w[4]), probability=float(w[5]),
             checked=bool(w[6]), id=int(w[7]))
        for w in data.get("words", [])
    ]
    transcript = Transcript(
        source_name=str(data.get("source_name", "transcription")),
        language=str(data.get("language", "")),
        duration=float(data.get("duration", 0.0)),
        model_name=str(data.get("model_name", "")),
        words=words,
        has_speakers=bool(data.get("has_speakers", False)),
        warnings=[str(w) for w in data.get("warnings", [])],
        speech_regions=[(float(a), float(b)) for a, b in data.get("speech_regions", [])],
        peaks=[int(p) for p in data.get("peaks", [])],
        translated_from=str(data.get("translated_from") or ""),
    )
    transcript.next_id = max(int(data.get("next_id", 0)), *(w.id + 1 for w in words), 0)
    return transcript


# --------------------------------------------------------------------------
# Enregistrement et liste
# --------------------------------------------------------------------------


def _write_json(path: Path, data) -> None:
    write_atomic(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def remove_leftovers() -> None:
    """Supprime les fichiers « .tmp » laissés par un enregistrement interrompu
    (coupure de courant, application fermée de force). Appelé au démarrage."""
    with _lock:
        try:
            for path in history_dir().glob("*.tmp"):
                path.unlink(missing_ok=True)
        except OSError:
            pass


def _read_index() -> list[dict]:
    try:
        data = json.loads((history_dir() / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict) and e.get("id")] if isinstance(data, list) else []


def _write_index(entries: list[dict]) -> None:
    _write_json(history_dir() / "index.json", entries)


def summary(job) -> dict:
    """Ce que la page affiche dans la liste des projets récents."""
    transcript = job.transcript
    return {
        "id": job.id,
        "name": job.source_name,
        "created_at": job.created_at,
        # Dernier enregistrement : la liste montre d'abord le projet modifié le plus récemment.
        "updated_at": getattr(job, "updated_at", None) or job.created_at,
        "duration": transcript.duration,
        "word_count": len(transcript.words),
        "language": transcript.language,
        "translated_from": transcript.translated_from,
        "has_speakers": transcript.has_speakers,
        "speakers": len(transcript.speakers),
        "kind": "video" if job.video is not None else "audio",
        "model_name": transcript.model_name,
        # Fichier d'origine, lu directement là où il est (sinon None).
        "source_path": str(job.source_path) if job.source_path is not None else None,
        "transcribed": job.transcribed,  # False : vidéo ouverte pour sa miniature, pas encore transcrite
    }


def _recency(entry: dict) -> float:
    """Moment du dernier enregistrement (les anciens projets n'ont que leur date de création)."""
    try:
        return float(entry.get("updated_at") or entry.get("created_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def save(job) -> None:
    """Enregistre (ou met à jour) une transcription terminée.

    Les projets sont rangés par date du dernier enregistrement : le projet
    enregistré passe en tête, et ce sont les projets laissés de côté depuis le
    plus longtemps qui sont supprimés au-delà de MAX_ENTRIES (jamais celui
    qu'on enregistre)."""
    if job.transcript is None:
        return
    job.updated_at = max(stamp(), float(getattr(job, "updated_at", 0) or 0))
    entry = {
        "version": VERSION,
        "id": job.id,
        "name": job.source_name,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "model_id": job.options.model_id,
        "source_path": str(job.source_path) if job.source_path is not None else None,
        "video": asdict(job.video) if job.video is not None else None,
        "audio": asdict(job.audio) if job.audio is not None else None,
        "names": {str(k): v for k, v in job.names.items()},
        # Sous-titres corrigés à la main (None : aucun, ils sont recréés à l'ouverture).
        "cues": [cue_to_json(c) for c in job.cues] if job.cues is not None else None,
        "style": job.style,
        "thumbnail": job.thumbnail,  # réglages de la miniature (None : pas encore faite)
        "transcribed": job.transcribed,
        "transcript": transcript_to_dict(job.transcript),
    }
    with _lock:
        _write_json(entry_path(job.id), entry)
        before = _read_index()
        entries = [e for e in before if e["id"] != job.id]
        new = summary(job)
        entries.insert(0, new)
        entries.sort(key=lambda e: -_recency(e))
        kept, removed = entries[:MAX_ENTRIES], entries[MAX_ENTRIES:]
        for old in removed:
            if old["id"] == job.id:  # jamais le projet qu'on enregistre
                continue
            entry_path(old["id"]).unlink(missing_ok=True)
            _remove_image(old["id"])
        if not any(e["id"] == job.id for e in kept):
            kept = [new, *kept[:MAX_ENTRIES - 1]]
        if not _same_index(before, kept, job.id):
            _write_index(kept)


def _same_index(before: list[dict], after: list[dict], job_id: str) -> bool:
    """Vrai si la liste ne change pas (même ordre, mêmes résumés) : inutile de
    la réécrire. La date du dernier enregistrement du projet enregistré compte
    seulement s'il n'était pas déjà en tête."""
    if [e["id"] for e in before] != [e["id"] for e in after]:
        return False
    for old, new in zip(before, after):
        if old["id"] == job_id:
            old = {k: v for k, v in old.items() if k != "updated_at"}
            new = {k: v for k, v in new.items() if k != "updated_at"}
        if old != new:
            return False
    return True


def list_entries() -> list[dict]:
    """Les transcriptions enregistrées, la plus récente d'abord."""
    with _lock:
        entries = [e for e in _read_index() if entry_path(e["id"]).exists()]
    return entries


def load(job_id: str) -> Optional[dict]:
    if not valid_id(job_id):
        return None
    try:
        data = json.loads(entry_path(job_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("transcript") else None


def delete(job_id: str) -> None:
    if not valid_id(job_id):
        return
    with _lock:
        entry_path(job_id).unlink(missing_ok=True)
        _remove_image(job_id)
        _write_index([e for e in _read_index() if e["id"] != job_id])


# --------------------------------------------------------------------------
# Miniature importée : une image faite dans un autre logiciel (Canva, Photoshop…)
# --------------------------------------------------------------------------


def image_path(job_id: str) -> Optional[Path]:
    """La miniature importée pour ce projet (None : aucune)."""
    for extension in IMAGE_EXTENSIONS:
        path = history_dir() / f"{job_id}-miniature.{extension}"
        if path.is_file():
            return path
    return None


def _remove_image(job_id: str) -> None:
    for extension in IMAGE_EXTENSIONS:
        (history_dir() / f"{job_id}-miniature.{extension}").unlink(missing_ok=True)


def save_image(job_id: str, data: bytes, extension: str) -> None:
    """Garde la miniature importée avec le projet (elle remplace la précédente)."""
    if extension not in IMAGE_EXTENSIONS:
        raise ValueError("type d'image inconnu")
    if not valid_id(job_id):
        raise ValueError("projet inconnu")
    path = history_dir() / f"{job_id}-miniature.{extension}"
    temporary = path.with_name(path.name + ".tmp")
    with _lock:
        with open(temporary, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _remove_image(job_id)
        os.replace(temporary, path)


def stamp() -> float:
    return time.time()

"""Module Musique : la bibliothèque des morceaux créés, et les styles proposés.

Les morceaux (fichiers WAV) sont rangés dans le dossier « Musique » de
l'utilisateur, sous-dossier « ShortForge » : faciles à retrouver pour les
glisser dans un logiciel de montage. Leur liste, avec ce qui a servi à les
créer (description, style, tempo…), est gardée dans les données de
l'application (« musique.json »). Un morceau dont le fichier a disparu
(supprimé à la main) n'apparaît plus dans la liste.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .desktop import data_dir

MAX_TITLE = 80

_lock = threading.Lock()


# --------------------------------------------------------------------------
# Styles proposés : un nom, et la description (en anglais, la langue qu'ACE-Step
# comprend le mieux) qui remplit le champ « Description ».
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Style:
    id: str
    name: str
    name_en: str
    prompt: str


STYLES = (
    Style("lofi", "Lo-fi chill", "Lo-fi chill",
          "lo-fi hip hop, mellow, warm Rhodes piano, dusty drums, soft vinyl crackle, relaxed, chill"),
    Style("pop", "Pop joyeuse", "Happy pop",
          "upbeat pop, happy and catchy, bright synth melody, acoustic guitar, energetic drums, feel-good"),
    Style("cinematique", "Cinématique épique", "Epic cinematic",
          "epic cinematic orchestral, powerful strings, brass, taiko drums, heroic, building tension, trailer"),
    Style("edm", "Électro / EDM", "Electro / EDM",
          "energetic EDM, electronic dance music, punchy kick, big synth drop, festival energy"),
    Style("hiphop", "Hip-hop / Trap", "Hip-hop / Trap",
          "hip hop trap beat, deep 808 bass, crisp hi-hats, dark piano, confident and modern"),
    Style("acoustique", "Acoustique douce", "Soft acoustic",
          "soft acoustic guitar, gentle folk, warm and intimate, light percussion, peaceful"),
    Style("ambiance", "Ambiance calme", "Calm ambient",
          "ambient, atmospheric pads, calm and meditative, soft evolving textures, slow"),
    Style("motivant", "Motivant", "Uplifting",
          "inspiring uplifting background music, piano and strings, light percussion, positive, motivational"),
    Style("suspense", "Suspense", "Suspense",
          "suspenseful dark cinematic, tense pulsing synth, low strings, mysterious, thriller"),
    Style("rock", "Rock énergique", "Energetic rock",
          "energetic rock, driving electric guitars, powerful drums, bass, anthemic"),
    Style("jazz", "Jazz lounge", "Jazz lounge",
          "smooth jazz lounge, upright bass, brushed drums, piano, saxophone, relaxed evening"),
    Style("funk", "Funk groovy", "Groovy funk",
          "funky groove, slap bass, wah guitar, tight drums, brass stabs, upbeat and fun"),
)


def get_style(style_id: str) -> Optional[Style]:
    return next((s for s in STYLES if s.id == style_id), None)


def styles() -> list[dict]:
    return [{"id": s.id, "name": s.name, "prompt": s.prompt} for s in STYLES]


# --------------------------------------------------------------------------
# Dossiers
# --------------------------------------------------------------------------


def library_dir() -> Path:
    """Dossier des morceaux : Musique/ShortForge (ou, sans dossier Musique,
    dans les données de l'application). Il est créé avec le premier morceau."""
    home = Path.home()
    for name in ("Music", "Musique"):
        if (home / name).is_dir():
            return home / name / "ShortForge"
    return data_dir() / "musique"


def index_path() -> Path:
    return data_dir() / "musique.json"


# --------------------------------------------------------------------------
# Titres et noms de fichiers
# --------------------------------------------------------------------------


def clean_title(title: str) -> str:
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    return title[:MAX_TITLE].strip()


def safe_filename(title: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    return (stem or "morceau")[:MAX_TITLE]


def base_title(prompt: str, style_id: str = "", lang: str = "fr") -> str:
    """Titre d'un nouveau morceau : le nom du style, sinon les premiers mots
    de la description."""
    style = get_style(style_id)
    if style is not None and (not prompt or prompt.strip() == style.prompt):
        return style.name_en if lang == "en" else style.name
    words = re.findall(r"[\w'’-]+", prompt or "")[:4]
    title = " ".join(words) or ("Track" if lang == "en" else "Morceau")
    return title[:1].upper() + title[1:]


def numbered_title(base: str, taken: set[str]) -> str:
    """« Lo-fi chill 3 » : le premier numéro libre pour ce titre."""
    base = clean_title(base) or "Morceau"
    number = 1
    while f"{base} {number}".lower() in taken:
        number += 1
    return f"{base} {number}"


def free_path(folder: Path, title: str, keep: Optional[Path] = None) -> Path:
    """Fichier « <titre>.wav » qui n'existe pas encore dans le dossier
    (« <titre> (2).wav » sinon). `keep` : fichier actuel du morceau, accepté."""
    stem = safe_filename(title)
    path = folder / f"{stem}.wav"
    number = 2
    while path.exists() and path != keep:
        path = folder / f"{stem} ({number}).wav"
        number += 1
    return path


# --------------------------------------------------------------------------
# Liste des morceaux
# --------------------------------------------------------------------------


def _read() -> list[dict]:
    try:
        data = json.loads(index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [t for t in data if isinstance(t, dict) and t.get("id") and t.get("file")] if isinstance(data, list) else []


def _write(tracks: list[dict]) -> None:
    path = index_path()
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(tracks, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def _present(tracks: list[dict]) -> list[dict]:
    folder = library_dir()
    return [t for t in tracks if (folder / t["file"]).is_file()]


def list_tracks() -> list[dict]:
    """Les morceaux, le plus récent d'abord, avec le chemin de leur fichier."""
    folder = library_dir()
    with _lock:
        tracks = _present(_read())
    tracks.sort(key=lambda t: -float(t.get("created_at", 0)))
    return [{**t, "path": str(folder / t["file"])} for t in tracks]


def taken_titles() -> set[str]:
    with _lock:
        return {str(t.get("title", "")).lower() for t in _present(_read())}


def add_track(*, title: str, path: Path, prompt: str, style: str, duration: float, bpm: Optional[int],
              keyscale: str, seed: int, version: str) -> dict:
    track = {
        "id": uuid.uuid4().hex[:12],
        "title": clean_title(title),
        "file": path.name,
        "prompt": prompt,
        "style": style,
        "duration": round(float(duration), 2),
        "bpm": int(bpm) if bpm else None,
        "keyscale": str(keyscale or ""),
        "seed": int(seed),
        "version": version,
        "created_at": time.time(),
        "favorite": False,
    }
    with _lock:
        tracks = _present(_read())
        tracks.append(track)
        _write(tracks)
    return {**track, "path": str(path)}


def get_track(track_id: str) -> Optional[dict]:
    return next((t for t in list_tracks() if t["id"] == track_id), None)


def update_track(track_id: str, title: Optional[str] = None, favorite: Optional[bool] = None) -> dict:
    """Renomme un morceau (son fichier aussi, si possible) ou le met dans les favoris."""
    folder = library_dir()
    with _lock:
        tracks = _present(_read())
        track = next((t for t in tracks if t["id"] == track_id), None)
        if track is None:
            raise KeyError(track_id)
        if favorite is not None:
            track["favorite"] = bool(favorite)
        if title is not None:
            title = clean_title(title)
            if not title:
                raise ValueError("le titre est vide")
            track["title"] = title
            current = folder / track["file"]
            wanted = free_path(folder, title, keep=current)
            if wanted != current:
                try:
                    os.replace(current, wanted)
                    track["file"] = wanted.name
                except OSError:
                    pass  # fichier ouvert ailleurs : il garde son nom
        _write(tracks)
    return {**track, "path": str(folder / track["file"])}


def delete_track(track_id: str) -> None:
    folder = library_dir()
    with _lock:
        tracks = _read()
        track = next((t for t in tracks if t["id"] == track_id), None)
        if track is None:
            raise KeyError(track_id)
        (folder / track["file"]).unlink(missing_ok=True)
        _write([t for t in tracks if t["id"] != track_id])

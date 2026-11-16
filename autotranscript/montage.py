"""Fichiers de l'utilisateur réutilisés d'une vidéo à l'autre : son logo et
sa musique de fond. Ils sont copiés dans les données de l'application
(dossier « montage ») : l'original peut être déplacé ou supprimé sans gêner.
Un seul logo et une seule musique à la fois ; en choisir un autre remplace
le précédent.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

LOGO_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
MUSIC_TYPES = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "wav": "audio/wav", "flac": "audio/flac",
               "ogg": "audio/ogg", "opus": "audio/ogg"}
KINDS = {"logo": LOGO_TYPES, "music": MUSIC_TYPES}
MAX_LOGO_BYTES = 20_000_000
MAX_MUSIC_BYTES = 200_000_000


def assets_dir() -> Path:
    from .desktop import data_dir

    return data_dir() / "montage"


def asset_path(kind: str) -> Optional[Path]:
    """Le logo (« logo ») ou la musique (« music ») gardés, ou None."""
    folder = assets_dir()
    for extension in KINDS[kind]:
        path = folder / f"{kind}.{extension}"
        if path.is_file():
            return path
    return None


def delete_asset(kind: str) -> None:
    folder = assets_dir()
    for extension in KINDS[kind]:
        (folder / f"{kind}.{extension}").unlink(missing_ok=True)
    (folder / f"{kind}.txt").unlink(missing_ok=True)


def save_asset(kind: str, data: bytes, extension: str, name: str = "") -> Path:
    """Garde le fichier (il remplace le précédent) ; `name` : son nom d'origine, montré dans la page."""
    if extension not in KINDS[kind]:
        raise ValueError("format de fichier non reconnu")
    folder = assets_dir()
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f"{kind}.part"
    with open(temporary, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())  # bien posé sur le disque avant de remplacer l'ancien
    delete_asset(kind)
    target = folder / f"{kind}.{extension}"
    os.replace(temporary, target)
    (folder / f"{kind}.txt").write_text(name[:200], encoding="utf-8")
    return target


def asset_name(kind: str) -> str:
    """Nom d'origine du fichier gardé (vide s'il n'y en a pas)."""
    if asset_path(kind) is None:
        return ""
    try:
        return (assets_dir() / f"{kind}.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def music_extension(data: bytes) -> str:
    """Format d'un fichier de musique d'après son début (vide : non reconnu)."""
    head = bytes(data[:16])
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06 != 0):
        return "mp3"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xF6 == 0xF0:
        return "aac"
    return ""

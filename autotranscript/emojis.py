"""Emojis des sous-titres : le catalogue, leur place dans l'image et les
emojis proposés automatiquement d'après les mots prononcés.

Un emoji est attaché à un sous-titre : il s'affiche au-dessus du texte (ou
dessous, s'il n'y a pas la place), pendant toute la durée du sous-titre. Les
images (Twemoji, licence CC-BY 4.0) sont dans static/emojis/ : la page les
montre dans l'aperçu, FFmpeg les pose sur la vidéo (video.py). L'aperçu de la
page (static/studio.js, emojiBox) refait le même calcul de place : toute
modification ici doit y être reportée.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .exporters import Cue
from .fonts import get_font

EMOJIS_DIR = Path(__file__).resolve().parent / "static" / "emojis"
CATALOG_FILE = Path(__file__).resolve().parent / "resources" / "emojis.json"

EMOJI_SCALE = 1.6  # taille de l'emoji, en multiples de la taille de police du sous-titre
EMOJI_GAP = 0.15  # espace entre l'emoji et le texte, idem
SUGGEST_SPACING = 2  # emojis proposés : au moins ce nombre de sous-titres sans emoji entre deux
ELISION = re.compile(r"^(?:l|d|j|m|t|s|n|c|qu|jusqu|lorsqu|puisqu)'(?=\w)")  # l'argent, d'idée, qu'on…


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    """Les emojis proposés : [{"code", "char", "mots"}], dans l'ordre du fichier."""
    data = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    return [e for e in data["emojis"] if (EMOJIS_DIR / f"{e['code']}.png").exists()]


def is_known(code: str) -> bool:
    return any(e["code"] == code for e in catalog())


def image_path(code: str) -> Path:
    return EMOJIS_DIR / f"{code}.png"


@dataclass(frozen=True)
class Placement:
    """Un emoji posé sur la vidéo : image, coin haut gauche et côté (pixels), moment (secondes)."""

    code: str
    x: int
    y: int
    size: int
    start: float
    end: float


def emoji_box(cue: Cue, style, width: int, height: int) -> tuple[int, int, int]:
    """Place de l'emoji d'un sous-titre dans une image de `width` × `height`
    pixels : (gauche, haut, côté), centré au-dessus du texte."""
    from .subtitles import cue_lines, size_for_lines, word_scales

    lines = cue_lines(cue, style)
    em = size_for_lines(lines, style, word_scales(cue)) * width
    block = len(lines) * em * get_font(style.font).line_height  # hauteur du texte
    size = max(2, _round(EMOJI_SCALE * em))
    cy = height * (1 - style.position)
    top = cy - block / 2 - EMOJI_GAP * em - size
    if top < 0:  # texte tout en haut de l'image : l'emoji passe dessous
        top = cy + block / 2 + EMOJI_GAP * em
    return _round(width / 2 - size / 2), _round(min(max(top, 0), height - size)), size


def _round(value: float) -> int:
    """Arrondi à l'entier le plus proche (comme Math.round dans la page)."""
    return math.floor(value + 0.5)


def placements(cues: list[Cue], style, width: int, height: int) -> list[Placement]:
    """Les emojis à poser sur la vidéo, un par sous-titre qui en a un."""
    result = []
    for cue in cues:
        if cue.emoji and is_known(cue.emoji) and cue.end > cue.start:
            x, y, size = emoji_box(cue, style, width, height)
            result.append(Placement(cue.emoji, x, y, size, cue.start, cue.end))
    return result


# --------------------------------------------------------------------------
# Emojis proposés automatiquement
# --------------------------------------------------------------------------

def normalize(text: str) -> str:
    """Mot en minuscules, sans la ponctuation autour, apostrophe droite."""
    text = unicodedata.normalize("NFC", text.lower()).replace("’", "'")
    return re.sub(r"^[^\w']+|[^\w']+$", "", text)


@lru_cache(maxsize=1)
def _keywords() -> dict[str, str]:
    """Mot (ou expression) → code de l'emoji : le premier emoji du catalogue qui l'a gagne."""
    table: dict[str, str] = {}
    for emoji in catalog():
        for word in emoji["mots"]:
            table.setdefault(normalize(word), emoji["code"])
    return table


def emoji_for(words: list[str]) -> str:
    """Emoji qui correspond à ces mots (code), ou rien : le premier mot (ou
    groupe de deux ou trois mots) qui est dans le catalogue, au pluriel aussi."""
    table = _keywords()
    keys = [ELISION.sub("", normalize(w)) for w in words]  # « l'argent » → « argent »
    for i in range(len(keys)):
        for size in (3, 2, 1):
            key = " ".join(k for k in keys[i:i + size] if k)
            if i + size > len(keys) or not key:
                continue
            for candidate in (key, key[:-1] if key[-1:] in ("s", "x") else None):
                if candidate and candidate in table:
                    return table[candidate]
    return ""


def suggest(cues: list[Cue]) -> list[tuple[int, str]]:
    """Emojis proposés : (numéro du sous-titre, code), pour les sous-titres
    sans emoji dont un mot évoque un emoji du catalogue. Pas deux emojis trop
    proches (SUGGEST_SPACING sous-titres sans emoji entre deux), ni le même
    emoji deux fois de suite."""
    result: list[tuple[int, str]] = []
    last_index, last_code = -SUGGEST_SPACING - 1, ""
    for index, cue in enumerate(cues):
        if cue.emoji:
            last_index, last_code = index, cue.emoji
            continue
        if index - last_index <= SUGGEST_SPACING:
            continue
        code = emoji_for([w.text for w in cue.words] or cue.text.split())
        if code and code != last_code:
            result.append((index, code))
            last_index, last_code = index, code
    return result

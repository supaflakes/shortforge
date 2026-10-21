"""Largeur du texte à l'écran, mesurée avec les dimensions réelles d'Open Sans Bold.

Les largeurs sont exprimées en multiples de la taille de police : « 2,5 » veut
dire que le texte est 2,5 fois plus large que la taille de la police.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

WIDTHS_FILE = Path(__file__).resolve().parent / "resources" / "open-sans-bold-largeurs.json"
# Largeur utilisée pour un caractère absent du tableau (lettre d'un autre alphabet…).
DEFAULT_WIDTH = 0.7


@lru_cache(maxsize=1)
def _widths() -> dict[str, float]:
    return json.loads(WIDTHS_FILE.read_text(encoding="utf-8"))["widths"]


def text_width(text: str) -> float:
    widths = _widths()
    return sum(widths.get(ch, DEFAULT_WIDTH) for ch in text)

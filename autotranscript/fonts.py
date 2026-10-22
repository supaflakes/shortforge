"""Polices des sous-titres incrustés, et largeur du texte à l'écran.

Les polices (fichiers .ttf, licence libre) sont dans « static/fonts » : la page
de l'application les utilise pour l'aperçu, et FFmpeg pour la vidéo finale.
Leurs mesures, extraites avec fontTools (outils/mesurer_polices.py), sont dans
« resources/polices.json » :
  - la largeur de chaque caractère, en multiples de la taille de police
    (« 2,5 » veut dire 2,5 fois plus large que la taille de la police) ;
  - la hauteur de ligne utilisée par libass (le moteur de sous-titres de
    FFmpeg) : pour une taille demandée de 100, libass dessine les lettres
    comme une police de taille 100 / line_height ;
  - la hauteur au-dessus de la ligne de base (ascent), pour placer le texte
    dans l'aperçu exactement comme libass ;
  - la hauteur des majuscules, pour placer le fond coloré derrière le mot
    prononcé (effet « Surligneur »).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
FONTS_DIR = PACKAGE_DIR / "static" / "fonts"
METRICS_FILE = PACKAGE_DIR / "resources" / "polices.json"
DEFAULT_FONT = "montserrat"
# Largeur utilisée pour un caractère absent de la police (lettre d'un autre alphabet…).
DEFAULT_WIDTH = 0.7


@dataclass(frozen=True)
class Font:
    id: str
    name: str  # nom affiché dans l'application
    file: str  # fichier dans static/fonts
    family: str  # nom de la police pour libass
    line_height: float
    ascent: float
    cap_height: float
    widths: dict

    @property
    def path(self) -> Path:
        return FONTS_DIR / self.file


@lru_cache(maxsize=1)
def all_fonts() -> dict[str, Font]:
    data = json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    return {font_id: Font(id=font_id, **info) for font_id, info in data.items()}


def get_font(font_id: str) -> Font:
    fonts = all_fonts()
    return fonts.get(font_id) or fonts[DEFAULT_FONT]


def text_width(text: str, font_id: str = DEFAULT_FONT) -> float:
    widths = get_font(font_id).widths
    return sum(widths.get(ch, DEFAULT_WIDTH) for ch in text)

"""Mesure les polices des sous-titres et écrit « autotranscript/resources/polices.json ».

Outil pour les développeurs (pas nécessaire pour utiliser l'application). À
relancer après avoir ajouté une police dans « autotranscript/static/fonts » et
dans la liste FONTS ci-dessous :

    python -m pip install fonttools
    python outils/mesurer_polices.py

Les mesures sont celles qu'utilise libass, le moteur de sous-titres de FFmpeg
(voir autotranscript/fonts.py), en multiples de la taille de police :
  - hauteur de ligne : usWinAscent + usWinDescent (table OS/2) ;
  - ascent : usWinAscent ;
  - hauteur des majuscules : sCapHeight ;
  - largeur de chaque caractère : son avance (table hmtx).
"""

import json
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "autotranscript" / "static" / "fonts"
METRICS_FILE = ROOT / "autotranscript" / "resources" / "polices.json"

# identifiant : (fichier, nom affiché dans l'application)
FONTS = {
    "montserrat": ("Montserrat-Black.ttf", "Montserrat Black"),
    "poppins": ("Poppins-ExtraBold.ttf", "Poppins ExtraBold"),
    "anton": ("Anton-Regular.ttf", "Anton"),
    "bangers": ("Bangers-Regular.ttf", "Bangers"),
    "luckiest": ("LuckiestGuy-Regular.ttf", "Luckiest Guy"),
    "bebas": ("BebasNeue-Regular.ttf", "Bebas Neue"),
    "lilita": ("LilitaOne-Regular.ttf", "Lilita One"),
    "marker": ("PermanentMarker-Regular.ttf", "Permanent Marker"),
}

# Caractères mesurés : alphabets latins, ponctuation et espaces (« – », « … »,
# espace insécable), « € » et « ™ ».
CHARACTERS = [*range(0x20, 0x250), *range(0x2000, 0x2070), 0x20AC, 0x2122]


def measure(file: str, name: str) -> dict:
    font = TTFont(FONTS_DIR / file)
    units = font["head"].unitsPerEm
    os2 = font["OS/2"]
    cmap = font.getBestCmap()
    advances = font["hmtx"].metrics
    widths = {
        chr(code): round(advances[cmap[code]][0] / units, 4)
        for code in CHARACTERS
        if code in cmap
    }
    return {
        "name": name,
        "file": file,
        "family": font["name"].getDebugName(1),  # nom de famille, cherché par libass
        "line_height": round((os2.usWinAscent + os2.usWinDescent) / units, 4),
        "ascent": round(os2.usWinAscent / units, 4),
        "cap_height": round(os2.sCapHeight / units, 4),
        "widths": widths,
    }


def main() -> None:
    metrics = {font_id: measure(file, name) for font_id, (file, name) in FONTS.items()}
    METRICS_FILE.write_text(json.dumps(metrics, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for font_id, info in metrics.items():
        print(f"{font_id} : {info['family']}, {len(info['widths'])} caractères")


if __name__ == "__main__":
    main()

"""Sous-titres pour DaVinci Resolve.

L'application prépare tout dans un dossier d'échange :
  - « sous-titres.lua » : la liste des sous-titres (début, fin, texte) et le
    mode choisi ;
  - mode « subtitles » (vrais sous-titres) : un fichier « .srt », placé par le
    script sur une piste de sous-titres de la timeline. Le style et
    l'animation se règlent ensuite dans DaVinci Resolve ;
  - mode « titles » (titres animés) : « comps/0001.comp »…, pour chaque
    sous-titre un titre Text+ déjà stylé et animé, au format de Fusion (le
    module d'effets de DaVinci Resolve), et « fond-transparent.png », une
    image vide qui sert de support aux titres sur une piste vidéo.

Dans DaVinci Resolve, le script « Auto Transcript » (menu Workspace > Scripts)
lit ce dossier et place les sous-titres au bon moment dans la timeline.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import sys
import unicodedata
import zlib
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Optional

from .exporters import ExportOptions, build_cues, srt_text
from .fonts import text_width
from .transcript import Transcript

FORMAT_VERSION = 2
DATA_FILE = "sous-titres.lua"
CARRIER_FILE = "fond-transparent.png"
SCRIPT_NAME = "Auto Transcript.lua"
SCRIPT_SOURCE = Path(__file__).resolve().parent / "resources" / SCRIPT_NAME


@dataclass
class DavinciStyle:
    font: str = "Open Sans"
    font_style: str = "Bold"
    size: float = 0.08  # taille de la police, en part de la largeur de l'image
    position: float = 0.30  # hauteur du texte : 0 = tout en bas, 1 = tout en haut
    color: str = "#FFD400"
    outline_color: str = "#000000"
    outline: float = 0.10  # épaisseur du contour
    animation: bool = True  # apparition « petit vers grand »
    usable_width: float = 0.86  # part de la largeur que le texte peut occuper

    @property
    def max_text_width(self) -> float:
        """Largeur maximale d'un sous-titre, en multiples de la taille de police."""
        return self.usable_width / self.size


# --------------------------------------------------------------------------
# Emplacements
# --------------------------------------------------------------------------


def data_dir() -> Path:
    """Dossier d'échange, le même que celui cherché par le script DaVinci."""
    override = os.environ.get("AUTOTRANSCRIPT_DAVINCI_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "Auto Transcript" / "davinci"
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Auto Transcript" / "davinci"
    return home / ".local" / "share" / "auto-transcript" / "davinci"


def resolve_scripts_dir() -> Optional[Path]:
    """Dossier des scripts de DaVinci Resolve, ou None si Resolve n'est pas installé."""
    override = os.environ.get("AUTOTRANSCRIPT_RESOLVE_SCRIPTS_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", "")) / "Blackmagic Design" / "DaVinci Resolve"
        scripts = base / "Support" / "Fusion" / "Scripts" / "Utility"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Blackmagic Design" / "DaVinci Resolve"
        scripts = base / "Fusion" / "Scripts" / "Utility"
    else:
        base = Path.home() / ".local" / "share" / "DaVinciResolve"
        scripts = base / "Fusion" / "Scripts" / "Utility"
    return scripts if base.is_dir() else None


def install_script() -> dict:
    """Installe (ou met à jour) le script dans le menu Workspace > Scripts de Resolve."""
    scripts = resolve_scripts_dir()
    if scripts is None:
        return {"resolve_found": False, "installed": False, "path": "", "error": ""}
    target = scripts / SCRIPT_NAME
    try:
        source = SCRIPT_SOURCE.read_bytes()
        if not target.exists() or target.read_bytes() != source:
            scripts.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source)
        return {"resolve_found": True, "installed": True, "path": str(target), "error": ""}
    except OSError as exc:
        return {"resolve_found": True, "installed": False, "path": str(target), "error": str(exc)}


# --------------------------------------------------------------------------
# Fichiers au format Fusion / Lua
# --------------------------------------------------------------------------


def ascii_name(filename: str) -> str:
    """Nom de fichier sans accents ni symboles : sous Windows, les scripts de
    DaVinci Resolve n'arrivent pas toujours à ouvrir les autres."""
    stem = unicodedata.normalize("NFKD", Path(filename).stem)
    stem = stem.encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9 ._'()-]+", " ", stem)
    return re.sub(r"\s+", " ", stem).strip(" .") or "transcription"


def lua_string(text: str) -> str:
    text = "".join(ch for ch in text if ch == "\n" or ord(ch) >= 32)
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{text}"'


def _number(value: float) -> str:
    return f"{value:.6g}"


def _rgb(color: str) -> tuple[float, float, float]:
    color = color.lstrip("#")
    if len(color) != 6:
        raise ValueError(f"Couleur invalide : #{color}")
    return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _keyframes(points: list[tuple[int, float]]) -> str:
    """Images clés linéaires d'une courbe Fusion (temps en images depuis le début du titre)."""
    lines = []
    for i, (frame, value) in enumerate(points):
        parts = [_number(value)]
        if i > 0:  # poignée gauche, au tiers du segment précédent
            prev_frame, prev_value = points[i - 1]
            parts.append("LH = { %s, %s }" % (
                _number(frame - (frame - prev_frame) / 3),
                _number(value - (value - prev_value) / 3)))
        if i + 1 < len(points):  # poignée droite, au tiers du segment suivant
            next_frame, next_value = points[i + 1]
            parts.append("RH = { %s, %s }" % (
                _number(frame + (next_frame - frame) / 3),
                _number(value + (next_value - value) / 3)))
        parts.append("Flags = { Linear = true }")
        lines.append(f"\t\t\t\t[{frame}] = {{ {', '.join(parts)} }},")
    return "\n".join(lines)


def fitted_size(text: str, style: DavinciStyle) -> float:
    """Taille de police du sous-titre : celle choisie, réduite si un mot seul
    est trop long pour tenir dans la largeur de l'image."""
    width = text_width(text)
    if width <= 0:
        return style.size
    return min(style.size, style.usable_width / width)


def comp_file(text: str, style: DavinciStyle) -> str:
    """Composition Fusion d'un sous-titre : un Text+ stylé, relié à la sortie."""
    style = replace(style, size=fitted_size(text, style))
    red, green, blue = _rgb(style.color)
    o_red, o_green, o_blue = _rgb(style.outline_color)
    if style.animation:
        size_input = 'Size = Input { SourceOp = "AutoTranscriptTaille", Source = "Value", },'
        # Petit (55 %) → un peu trop grand (108 %) → taille normale, en 4 images.
        spline = """
		AutoTranscriptTaille = BezierSpline {
			SplineColor = { Red = 225, Green = 255, Blue = 0 },
			NameSet = true,
			KeyFrames = {
%s
			},
		},""" % _keyframes([(0, style.size * 0.55), (2, style.size * 1.08), (4, style.size)])
    else:
        size_input = f"Size = Input {{ Value = {_number(style.size)}, }},"
        spline = ""
    return f"""Composition {{
	CurrentTime = 0,
	Tools = ordered() {{
		AutoTranscriptTexte = TextPlus {{
			Inputs = {{
				UseFrameFormatSettings = Input {{ Value = 1, }},
				StyledText = Input {{ Value = {lua_string(text)}, }},
				Font = Input {{ Value = {lua_string(style.font)}, }},
				Style = Input {{ Value = {lua_string(style.font_style)}, }},
				{size_input}
				VerticalJustificationNew = Input {{ Value = 3, }},
				HorizontalJustificationNew = Input {{ Value = 3, }},
				LayoutType = Input {{ Value = 1, }},
				Wrap = Input {{ Value = 1, }},
				LayoutWidth = Input {{ Value = {_number(min(0.95, style.usable_width + 0.06))}, }},
				Center = Input {{ Value = {{ 0.5, {_number(style.position)} }}, }},
				Red1 = Input {{ Value = {_number(red)}, }},
				Green1 = Input {{ Value = {_number(green)}, }},
				Blue1 = Input {{ Value = {_number(blue)}, }},
				Name2 = Input {{ Value = "Outline", }},
				Enabled2 = Input {{ Value = {1 if style.outline > 0 else 0}, }},
				Thickness2 = Input {{ Value = {_number(style.outline)}, }},
				OutsideOnly2 = Input {{ Value = 1, }},
				Red2 = Input {{ Value = {_number(o_red)}, }},
				Green2 = Input {{ Value = {_number(o_green)}, }},
				Blue2 = Input {{ Value = {_number(o_blue)}, }},
			}},
			ViewInfo = OperatorInfo {{ Pos = {{ 0, 0 }} }},
		}},{spline}
		MediaOut1 = MediaOut {{
			Inputs = {{
				Index = Input {{ Value = "0", }},
				Input = Input {{ SourceOp = "AutoTranscriptTexte", Source = "Output", }},
			}},
			ViewInfo = OperatorInfo {{ Pos = {{ 110, 0 }} }},
		}},
	}},
}}
"""


def transparent_png(width: int = 1920, height: int = 1920) -> bytes:
    """Image PNG entièrement transparente (support invisible des titres)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    row = b"\x00" + b"\x00" * (width * 4)
    pixels = zlib.compress(row * height, 9)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


# --------------------------------------------------------------------------
# Envoi vers DaVinci Resolve
# --------------------------------------------------------------------------


def davinci_cues(transcript: Transcript, options: ExportOptions, style: DavinciStyle):
    """Sous-titres découpés pour ne jamais dépasser la largeur de l'image."""
    options = replace(options, max_width=style.max_text_width, max_chars=0)
    return build_cues(transcript, options)


def send(transcript: Transcript, options: ExportOptions, style: DavinciStyle,
         folder: Optional[Path] = None, mode: str = "subtitles") -> dict:
    """Prépare le dossier d'échange lu par le script DaVinci Resolve."""
    folder = folder or data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    comps = folder / "comps"
    if comps.exists():
        shutil.rmtree(comps)
    for old_srt in folder.glob("*.srt"):
        old_srt.unlink()

    header = []
    lines = []
    if mode == "titles":
        cues = davinci_cues(transcript, options, style)
        comps.mkdir()
        carrier = folder / CARRIER_FILE
        if not carrier.exists():
            carrier.write_bytes(transparent_png())
        header.append(f"\tcarrier = {lua_string(CARRIER_FILE)},")
        for number, cue in enumerate(cues, start=1):
            name = f"comps/{number:04d}.comp"
            (folder / name).write_text(comp_file(cue.text, style), encoding="utf-8")
            lines.append(
                f"\t\t{{ {cue.start:.3f}, {cue.end:.3f}, {lua_string(name)}, {lua_string(cue.text)} }},"
            )
    else:
        cues = build_cues(transcript, options)
        # Un nom différent à chaque envoi : DaVinci Resolve ne confond pas avec
        # un fichier déjà importé.
        srt_name = f"{ascii_name(transcript.source_name)} - {datetime.now().strftime('%Y-%m-%d %Hh%Mm%Ss')}.srt"
        (folder / srt_name).write_text(srt_text(cues), encoding="utf-8")
        header.append(f"\tsrt = {lua_string(srt_name)},")
        for cue in cues:
            lines.append(f"\t\t{{ {cue.start:.3f}, {cue.end:.3f}, \"\", {lua_string(cue.text)} }},")

    content = "\n".join([
        "-- Sous-titres préparés par Auto Transcript pour DaVinci Resolve.",
        "-- Dans DaVinci Resolve : menu Workspace > Scripts > Auto Transcript.",
        "return {",
        f"\tversion = {FORMAT_VERSION},",
        f"\tmode = {lua_string(mode)},",
        f"\tsource = {lua_string(transcript.source_name)},",
        f"\tcreated = {lua_string(datetime.now().strftime('%d/%m/%Y à %H:%M'))},",
        f"\tdir = {lua_string(str(folder) + os.sep)},",
        *header,
        "\tcues = {",
        *lines,
        "\t},",
        "}",
        "",
    ])
    temporary = folder / (DATA_FILE + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, folder / DATA_FILE)

    longest = max((c.text for c in cues), key=len, default="")
    return {"count": len(cues), "folder": str(folder), "longest": longest, "mode": mode,
            "script": install_script()}

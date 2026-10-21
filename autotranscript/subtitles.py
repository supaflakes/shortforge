"""Sous-titres incrustés dans la vidéo : style, effets et fichier .ass.

Le fichier .ass (« Advanced SubStation Alpha ») décrit chaque sous-titre avec
son style et ses animations. FFmpeg le dessine sur la vidéo avec libass.
L'aperçu de la page (static/app.js) reproduit les mêmes calculs : toute
modification ici doit y être reportée.

Effets proposés, les plus courants sur TikTok :
  - le mot prononcé change de couleur, et peut grossir légèrement ;
  - chaque sous-titre apparaît en « pop » (petit, puis un peu trop grand,
    puis à sa taille) ou en fondu ;
  - texte en majuscules, contour épais, ombre portée, ou fond derrière le texte.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, fields

from .exporters import Cue, CueWord
from .fonts import all_fonts, get_font, text_width

HIGHLIGHTS = ("none", "color", "scale")  # mot prononcé : rien, couleur, couleur + agrandi
ANIMATIONS = ("none", "pop", "fade")
HIGHLIGHT_SCALE = 1.15  # agrandissement du mot prononcé
POP_SCALES = (0.55, 1.08, 1.0)  # taille au début, au milieu et à la fin du « pop »
POP_STEP_MS = 80  # durée de chaque moitié du « pop »
FADE_MS = 150
SHADOW_OFFSET = 0.06  # décalage de l'ombre, en part de la taille de police
SHADOW_ALPHA = 0x60  # transparence de l'ombre (0 = opaque, 255 = invisible)
BOX_PADDING = 0.22  # marge du fond autour du texte, en part de la taille de police

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass
class SubtitleStyle:
    font: str = "montserrat"
    size: float = 0.075  # taille de police, en part de la largeur de la vidéo
    position: float = 0.30  # centre du texte : 0 = tout en bas, 1 = tout en haut
    uppercase: bool = True
    color: str = "#FFFFFF"
    outline_color: str = "#000000"
    outline: float = 0.12  # épaisseur du contour, en part de la taille de police
    shadow: bool = False
    box: bool = False  # fond derrière le texte (à la place du contour)
    box_color: str = "#000000"
    box_opacity: float = 0.8
    highlight: str = "scale"
    highlight_color: str = "#FFE14D"
    animation: str = "pop"
    usable_width: float = 0.86  # part de la largeur que le texte peut occuper

    @classmethod
    def from_dict(cls, data: dict | None) -> "SubtitleStyle":
        """Style envoyé par la page, avec des valeurs remises dans les limites."""
        data = data or {}
        default = cls()
        values = {}
        for f in fields(cls):
            values[f.name] = data.get(f.name, getattr(default, f.name))
        style = cls(**values)
        style.font = style.font if style.font in all_fonts() else default.font
        style.size = _clamp(float(style.size), 0.02, 0.3)
        style.position = _clamp(float(style.position), 0.0, 1.0)
        style.outline = _clamp(float(style.outline), 0.0, 0.4)
        style.box_opacity = _clamp(float(style.box_opacity), 0.0, 1.0)
        style.usable_width = _clamp(float(style.usable_width), 0.3, 1.0)
        for name in ("uppercase", "shadow", "box"):
            setattr(style, name, bool(getattr(style, name)))
        for name in ("color", "outline_color", "box_color", "highlight_color"):
            if not COLOR.match(str(getattr(style, name))):
                setattr(style, name, getattr(default, name))
        if style.highlight not in HIGHLIGHTS:
            style.highlight = default.highlight
        if style.animation not in ANIMATIONS:
            style.animation = default.animation
        return style

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp(value: float, low: float, high: float) -> float:
    if math.isnan(value):
        return low
    return max(low, min(value, high))


# --------------------------------------------------------------------------
# Sous-titres modifiés dans la page
# --------------------------------------------------------------------------

MAX_CUES = 20000
MAX_TEXT = 300


def cues_from_json(items: list, duration: float) -> list[Cue]:
    """Sous-titres envoyés par la page (après corrections), remis en ordre."""
    cues: list[Cue] = []
    for item in list(items)[:MAX_CUES]:
        start = _clamp(float(item.get("start", 0)), 0.0, duration)
        end = _clamp(float(item.get("end", 0)), 0.0, duration)
        words = []
        for w in item.get("words") or []:
            text = _clean_text(str(w.get("text", "")))
            if text:
                words.append(CueWord(float(w.get("start", start)), float(w.get("end", end)), text))
        if not words:
            words = [CueWord(start, end, w) for w in _clean_text(str(item.get("text", ""))).split()]
        if not words or end - start < 0.01:
            continue
        for w in words:
            w.start = _clamp(w.start, start, end)
            w.end = _clamp(w.end, w.start, end)
        words.sort(key=lambda w: w.start)
        cues.append(Cue(start, end, " ".join(w.text for w in words), words))
    cues.sort(key=lambda c: c.start)
    for previous, cue in zip(cues, cues[1:]):  # pas de chevauchement
        previous.end = min(previous.end, cue.start)
    return [c for c in cues if c.end - c.start >= 0.01]


def _clean_text(text: str) -> str:
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


# --------------------------------------------------------------------------
# Mise en page
# --------------------------------------------------------------------------


def shown_text(text: str, style: SubtitleStyle) -> str:
    return text.upper() if style.uppercase else text


def needed_width(cue: Cue, style: SubtitleStyle) -> float:
    """Largeur du sous-titre, en multiples de la taille de police, avec le
    contour (ou le fond) et l'agrandissement du mot prononcé."""
    words = [shown_text(w.text, style) for w in cue.words] or [shown_text(cue.text, style)]
    width = text_width(" ".join(words), style.font)
    if style.highlight == "scale":
        width += (HIGHLIGHT_SCALE - 1) * max(text_width(w, style.font) for w in words)
    border = BOX_PADDING if style.box else style.outline
    return width + 2 * border


def cue_size(cue: Cue, style: SubtitleStyle) -> float:
    """Taille de police du sous-titre : celle du style, réduite si le texte
    est trop large pour l'image (en part de la largeur de la vidéo)."""
    width = needed_width(cue, style)
    if width <= 0:
        return style.size
    return min(style.size, style.usable_width / width)


def max_text_width(style: SubtitleStyle) -> float:
    """Largeur maximale d'un sous-titre (en multiples de la taille de police),
    pour le découpage du texte : au-delà, il faudrait réduire le texte."""
    border = BOX_PADDING if style.box else style.outline
    return max(1.0, style.usable_width / style.size - 2 * border)


def measure_for(style: SubtitleStyle):
    """Fonction qui mesure un texte tel qu'il sera affiché avec ce style."""
    return lambda text: text_width(shown_text(text, style), style.font)


# --------------------------------------------------------------------------
# Fichier .ass
# --------------------------------------------------------------------------


def ass_color(color: str, alpha: int = 0) -> str:
    """« #RRGGBB » → « &HAABBGGRR » (format des couleurs .ass)."""
    color = color.lstrip("#")
    return f"&H{alpha:02X}{color[4:6]}{color[2:4]}{color[0:2]}".upper()


def centiseconds(seconds: float) -> int:
    return int(round(max(seconds, 0) * 100))


def ass_time(seconds: float) -> str:
    cs = centiseconds(seconds)
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_text(text: str) -> str:
    """Texte sans les caractères qui ont un sens spécial dans un fichier .ass."""
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def _scale(value: float) -> str:
    return f"\\fscx{value:g}\\fscy{value:g}"


def _scale_tags(factor: float, pop_ms: int | None) -> str:
    """Taille d'un mot. `pop_ms` : temps écoulé depuis l'apparition du
    sous-titre, pour l'animation « pop » (None = pas d'animation)."""
    a, b, c = (round(v * factor * 100, 1) for v in POP_SCALES)
    step = POP_STEP_MS
    if pop_ms is None or pop_ms >= 2 * step:
        return _scale(c)
    if pop_ms >= step:  # deuxième moitié : de « un peu trop grand » à la taille normale
        now = round(b + (c - b) * (pop_ms - step) / step, 1)
        return _scale(now) + f"\\t(0,{2 * step - pop_ms},{_scale(c)})"
    now = round(a + (b - a) * pop_ms / step, 1)
    return _scale(now) + f"\\t(0,{step - pop_ms},{_scale(b)})\\t({step - pop_ms},{2 * step - pop_ms},{_scale(c)})"


def _fade_tags(style: SubtitleStyle, fade_ms: int) -> str:
    """Apparition en fondu : la transparence de chaque élément (texte, contour
    ou fond, ombre) va de « invisible » à sa valeur normale."""
    targets = {"1a": 0, "3a": 0, "4a": _box_alpha(style) if style.box else SHADOW_ALPHA}
    if fade_ms >= FADE_MS:
        return ""
    done = fade_ms / FADE_MS
    start = "".join(f"\\{k}&H{round(255 + (v - 255) * done):02X}&" for k, v in targets.items())
    end = "".join(f"\\{k}&H{v:02X}&" for k, v in targets.items())
    return f"{start}\\t(0,{FADE_MS - fade_ms},{end})"


def _box_alpha(style: SubtitleStyle) -> int:
    return round((1 - style.box_opacity) * 255)


def _event_text(words: list[str], active: int, style: SubtitleStyle, elapsed_ms: int) -> str:
    """Texte d'un moment du sous-titre : le mot n° `active` est mis en valeur
    (-1 = aucun). `elapsed_ms` : temps écoulé depuis l'apparition du sous-titre."""
    pop_ms = elapsed_ms if style.animation == "pop" else None
    base = ass_color(style.color)
    parts = []
    for i, word in enumerate(words):
        is_active = i == active and style.highlight != "none"
        factor = HIGHLIGHT_SCALE if is_active and style.highlight == "scale" else 1.0
        color = ass_color(style.highlight_color) if is_active else base
        space = " " if i + 1 < len(words) else ""
        parts.append(f"{{\\1c{color}{_scale_tags(factor, pop_ms)}}}{ass_text(word)}{space}")
    return "".join(parts)


def build_ass(cues: list[Cue], style: SubtitleStyle, width: int, height: int) -> str:
    """Fichier .ass pour une vidéo de `width` × `height` pixels."""
    font = get_font(style.font)
    x, y = width / 2, height * (1 - style.position)
    # Fond : « BorderStyle 4 » de libass, un seul rectangle (couleur BackColour)
    # autour de toute la ligne, avec une marge égale à l'épaisseur du contour.
    if style.box:
        border_style, back_color = 4, ass_color(style.box_color, _box_alpha(style))
    else:
        border_style, back_color = 1, ass_color("#000000", SHADOW_ALPHA)  # ombre
    lines = [
        "[Script Info]",
        "; Créé par Auto Transcript",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: None",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Sous-titres,{font.family},100,{ass_color(style.color)},{ass_color(style.color)},"
        f"{ass_color(style.outline_color)},{back_color},0,0,0,0,100,100,0,0,{border_style},0,0,5,0,0,0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in cues:
        em = cue_size(cue, style) * width  # taille de police en pixels
        border = (BOX_PADDING if style.box else style.outline) * em
        shadow = SHADOW_OFFSET * em if style.shadow and not style.box else 0
        head = (f"\\an5\\pos({x:.1f},{y:.1f})\\fs{em * font.line_height:.2f}"
                f"\\bord{border:.2f}\\shad{shadow:.2f}")
        words = [shown_text(w.text, style) for w in cue.words] or [shown_text(cue.text, style)]

        # Un moment par mot (du début du mot au début du suivant) pour mettre
        # en valeur le mot prononcé, sinon un seul moment.
        if style.highlight == "none" or not cue.words:
            moments = [(centiseconds(cue.start), centiseconds(cue.end), -1)]
        else:
            starts = [cue.start] + [w.start for w in cue.words[1:]] + [cue.end]
            starts = [centiseconds(t) for t in starts]
            moments = [(starts[i], starts[i + 1], i) for i in range(len(cue.words))]
        appear = moments[0][0]

        for start, end, active in moments:
            if end <= start:
                continue  # mot trop court pour être affiché seul
            elapsed = (start - appear) * 10
            tags = head + (_fade_tags(style, elapsed) if style.animation == "fade" else "")
            text = _event_text(words, active, style, elapsed)
            lines.append(f"Dialogue: 0,{ass_time(start / 100)},{ass_time(end / 100)},Sous-titres,,0,0,0,,"
                         f"{{{tags}}}{text}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Styles prêts à l'emploi
# --------------------------------------------------------------------------

PRESETS = {
    "hormozi": {
        "name": "Hormozi", "font": "montserrat", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.14, "shadow": False, "box": False,
        "highlight": "scale", "highlight_color": "#FFE14D", "animation": "pop",
    },
    "mrbeast": {
        "name": "MrBeast", "font": "luckiest", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.16, "shadow": True, "box": False,
        "highlight": "scale", "highlight_color": "#2EE86B", "animation": "pop",
    },
    "neon": {
        "name": "Néon", "font": "poppins", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.12, "shadow": True, "box": False,
        "highlight": "color", "highlight_color": "#39FF14", "animation": "pop",
    },
    "boite": {
        "name": "Fond noir", "font": "poppins", "uppercase": False, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.0, "shadow": False, "box": True,
        "box_color": "#000000", "box_opacity": 0.8,
        "highlight": "color", "highlight_color": "#FFE14D", "animation": "fade",
    },
    "impact": {
        "name": "Impact", "font": "anton", "uppercase": True, "color": "#FFE14D",
        "outline_color": "#000000", "outline": 0.12, "shadow": True, "box": False,
        "highlight": "none", "highlight_color": "#FFFFFF", "animation": "pop",
    },
}

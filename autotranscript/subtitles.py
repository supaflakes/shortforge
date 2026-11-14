"""Sous-titres incrustés dans la vidéo : style, effets et fichier .ass.

Le fichier .ass (« Advanced SubStation Alpha ») décrit chaque sous-titre avec
son style et ses animations. FFmpeg le dessine sur la vidéo avec libass.
L'aperçu de la page (static/app.js) reproduit les mêmes calculs : toute
modification ici doit y être reportée.

Effets proposés, les plus courants sur TikTok :
  - le mot prononcé change de couleur, et peut grossir légèrement, ou il a un
    fond de couleur arrondi derrière lui (« surligneur ») ;
  - les mots peuvent apparaître un par un, quand ils sont prononcés ;
  - chaque sous-titre apparaît en « pop » (petit, puis un peu trop grand,
    puis à sa taille) ou en fondu ;
  - texte en majuscules, contour épais, ombre portée, ou fond derrière le texte.

Un sous-titre trop large pour l'image passe sur deux lignes (ou trois, selon le
réglage « Lignes par sous-titre »), aux largeurs les plus égales possible ; si
même cela ne suffit pas, le texte est réduit pour tenir dans l'image.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


from .exporters import Cue, CueWord
from .fonts import all_fonts, get_font, text_width

# Mot prononcé : rien, couleur, couleur + agrandi, fond de couleur (surligneur).
HIGHLIGHTS = ("none", "color", "scale", "box")
ANIMATIONS = ("none", "pop", "fade", "slide", "bounce")
HIGHLIGHT_SCALE = 1.15  # agrandissement du mot prononcé
EMPHASIS_SCALE = 1.3  # agrandissement d'un mot-clé mis en valeur à la main
POP_SCALES = (0.55, 1.08, 1.0)  # taille au début, au milieu et à la fin du « pop »
POP_STEP_MS = 80  # durée de chaque moitié du « pop »
FADE_MS = 150
BOUNCE_SCALES = (0.3, 1.22, 0.93, 1.0)  # « rebond » : le texte dépasse sa taille, revient trop petit, puis se pose
BOUNCE_STEP_MS = 90
SLIDE_MS = 180  # « glissé » : le texte monte à sa place (et apparaît en fondu)
SLIDE_OFFSET = 0.7  # hauteur du glissement, en part de la taille de police
# Animations qui changent la taille du texte : (tailles successives, durée de chaque étape).
SCALE_ANIMATIONS = {"pop": (POP_SCALES, POP_STEP_MS), "bounce": (BOUNCE_SCALES, BOUNCE_STEP_MS)}
PROGRESS_HEIGHT = 0.012  # barre de progression : épaisseur, en part de la hauteur de l'image
SHADOW_OFFSET = 0.06  # décalage de l'ombre, en part de la taille de police
SHADOW_ALPHA = 0x60  # transparence de l'ombre (0 = opaque, 255 = invisible)
BOX_PADDING = 0.22  # marge du fond autour du texte, en part de la taille de police
WORD_BOX_PADDING = 0.16  # marge du surligneur autour du mot prononcé, idem
WORD_BOX_SPACE_SHARE = 0.45  # sur les côtés, au plus cette part d'une espace : il ne touche pas les voisins
WORD_BOX_RADIUS = 0.2  # arrondi des coins du surligneur, idem

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
# Une couleur de texte par personne (claires : lisibles sur une vidéo).
SPEAKER_COLORS = ("#FFFFFF", "#FFE14D", "#4DE1FF", "#9BFF4D", "#FF8AD8", "#FFB347", "#B39DFF", "#7DFFC8")
MAX_LINES = 3  # lignes au plus par sous-titre



@dataclass
class SubtitleStyle:
    font: str = "montserrat"
    size: float = 0.075  # taille de police, en part de la largeur de la vidéo
    position: float = 0.30  # centre du texte : 0 = tout en bas, 1 = tout en haut
    max_lines: int = 2  # lignes au plus par sous-titre (au-delà, le texte est réduit)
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
    reveal: bool = False  # les mots apparaissent un par un, quand ils sont prononcés
    usable_width: float = 0.86  # part de la largeur que le texte peut occuper
    by_speaker: bool = False  # une couleur de texte par personne qui parle
    speaker_colors: list = field(default_factory=lambda: list(SPEAKER_COLORS))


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
        style.size = clamp(float(style.size), 0.02, 0.3)
        style.position = clamp(float(style.position), 0.0, 1.0)
        style.max_lines = int(clamp(float(style.max_lines), 1, MAX_LINES))
        style.outline = clamp(float(style.outline), 0.0, 0.4)
        style.box_opacity = clamp(float(style.box_opacity), 0.0, 1.0)
        style.usable_width = clamp(float(style.usable_width), 0.3, 1.0)
        for name in ("uppercase", "shadow", "box", "reveal", "by_speaker"):
            setattr(style, name, bool(getattr(style, name)))
        for name in ("color", "outline_color", "box_color", "highlight_color"):
            if not COLOR.match(str(getattr(style, name))):
                setattr(style, name, getattr(default, name))
        given = style.speaker_colors if isinstance(style.speaker_colors, (list, tuple)) else []
        style.speaker_colors = [
            str(given[i]) if i < len(given) and COLOR.match(str(given[i])) else SPEAKER_COLORS[i]
            for i in range(len(SPEAKER_COLORS))
        ]

        if style.highlight not in HIGHLIGHTS:
            style.highlight = default.highlight
        if style.animation not in ANIMATIONS:
            style.animation = default.animation
        return style

    def to_dict(self) -> dict:
        return asdict(self)


def clamp(value: float, low: float, high: float) -> float:
    """Ramène `value` entre `low` et `high` (une valeur qui n'est pas un nombre devient `low`)."""
    if math.isnan(value):
        return low
    return max(low, min(value, high))


# --------------------------------------------------------------------------
# Sous-titres modifiés dans la page
# --------------------------------------------------------------------------

MAX_CUES = 20000
MAX_TEXT = 300


def _word_id(value) -> int:
    """Numéro d'un mot envoyé par la page (-1 si absent ou invalide)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else -1


def _word_color(value) -> str:
    return value.upper() if isinstance(value, str) and COLOR.match(value) else ""


def _emoji(value) -> str:
    """Emoji d'un sous-titre envoyé par la page : un de ceux du catalogue, ou rien."""
    from .emojis import is_known

    return value if isinstance(value, str) and is_known(value) else ""


def cues_from_json(items: list, duration: float) -> list[Cue]:
    """Sous-titres envoyés par la page (après corrections), remis en ordre.

    Chaque mot garde son numéro dans la transcription (pour les mots à
    vérifier), sa couleur choisie à la main et son agrandissement (mot-clé),
    s'il en a ; le sous-titre garde son emoji."""
    cues: list[Cue] = []
    for item in list(items)[:MAX_CUES]:
        start = clamp(float(item.get("start", 0)), 0.0, duration)
        end = clamp(float(item.get("end", 0)), 0.0, duration)
        words = []
        for w in item.get("words") or []:
            text = _clean_text(str(w.get("text", "")))
            if text:
                words.append(CueWord(float(w.get("start", start)), float(w.get("end", end)), text,
                                     _word_id(w.get("id")), _word_color(w.get("color")), w.get("big") is True))
        if not words:
            words = [CueWord(start, end, w) for w in _clean_text(str(item.get("text", ""))).split()]
        if not words or end - start < 0.01:
            continue
        for w in words:
            w.start = clamp(w.start, start, end)
            w.end = clamp(w.end, w.start, end)
        words.sort(key=lambda w: w.start)
        speaker = item.get("speaker")
        speaker = speaker if isinstance(speaker, int) and not isinstance(speaker, bool) and speaker >= 0 else None
        cues.append(Cue(start, end, " ".join(w.text for w in words), words, speaker, _emoji(item.get("emoji")),
                        item.get("zoom") is True))
    cues.sort(key=lambda c: c.start)
    for previous, cue in zip(cues, cues[1:]):  # pas de chevauchement
        previous.end = min(previous.end, cue.start)
    return [c for c in cues if c.end - c.start >= 0.01]


def _clean_text(text: str) -> str:
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


def cue_to_json(cue: Cue) -> dict:
    """Un sous-titre tel qu'il est envoyé à la page (et gardé dans l'historique)."""
    words = []
    for w in cue.words:
        word = {"id": w.id, "start": round(w.start, 3), "end": round(w.end, 3), "text": w.text}
        if w.color:
            word["color"] = w.color
        if w.big:
            word["big"] = True
        words.append(word)
    data = {
        "start": round(cue.start, 3),
        "end": round(cue.end, 3),
        "text": cue.text,
        "speaker": cue.speaker,
        "words": words,
    }
    if cue.emoji:
        data["emoji"] = cue.emoji
    if cue.zoom:
        data["zoom"] = True
    return data


# --------------------------------------------------------------------------
# Mise en page
# --------------------------------------------------------------------------


def shown_text(text: str, style: SubtitleStyle) -> str:
    return text.upper() if style.uppercase else text


def cue_color(cue: Cue, style: SubtitleStyle) -> str:
    """Couleur du texte d'un sous-titre : celle de la personne qui parle, si demandé."""
    if style.by_speaker and cue.speaker is not None:
        return style.speaker_colors[cue.speaker % len(style.speaker_colors)]
    return style.color



def _side_margin(style: SubtitleStyle) -> float:
    """Ce qui dépasse du texte de chaque côté : contour, fond ou surligneur."""
    margin = BOX_PADDING if style.box else style.outline
    return max(margin, WORD_BOX_PADDING) if style.highlight == "box" else margin


def shown_words(cue: Cue, style: SubtitleStyle) -> list[str]:
    """Les mots d'un sous-titre tels qu'affichés (majuscules éventuelles)."""
    return [shown_text(w.text, style) for w in cue.words] or [shown_text(cue.text, style)]


def word_scales(cue: Cue) -> list[float]:
    """Agrandissement de chaque mot affiché : les mots-clés mis en valeur à la
    main sont plus gros (l'espace qui les suit aussi, comme dans libass)."""
    return [EMPHASIS_SCALE if w.big else 1.0 for w in cue.words] or [1.0]


def _scaled(scales) -> bool:
    return bool(scales) and any(s != 1.0 for s in scales)


def _split_scales(lines: list[list[str]], scales) -> list:
    """Les agrandissements (un par mot, tous les mots à la suite), ligne par ligne."""
    if not _scaled(scales):
        return [None] * len(lines)
    result, first = [], 0
    for line in lines:
        result.append(list(scales[first:first + len(line)]))
        first += len(line)
    return result


def _text_width(words: list[str], style: SubtitleStyle, scales=None) -> float:
    """Largeur du texte d'une ligne (sans contour), en multiples de la taille de police."""
    if not _scaled(scales):
        return text_width(" ".join(words), style.font)
    space = text_width(" ", style.font)
    return (sum(text_width(w, style.font) * s for w, s in zip(words, scales))
            + sum(space * s for s in scales[:len(words) - 1]))


def line_width(words: list[str], style: SubtitleStyle, scales=None) -> float:
    """Largeur d'une ligne de mots affichés, en multiples de la taille de
    police, avec le contour (ou le fond) et l'agrandissement du mot prononcé.
    `scales` : l'agrandissement de chaque mot (mots-clés), ou rien."""
    if not words:
        return 0.0
    width = _text_width(words, style, scales)
    if style.highlight == "scale":
        sizes = [text_width(w, style.font) * (scales[i] if _scaled(scales) else 1.0) for i, w in enumerate(words)]
        width += (HIGHLIGHT_SCALE - 1) * max(sizes)
    return width + 2 * _side_margin(style)


def _balanced_lines(words: list[str], count: int, style: SubtitleStyle, scales=None) -> list[list[str]]:
    """Répartit les mots sur `count` lignes (au plus : jamais plus que de
    mots), en gardant les lignes les plus courtes possible : d'abord la ligne
    la plus large la plus étroite possible, puis les largeurs les plus égales."""
    n = len(words)
    count = max(1, min(count, n))
    if count == 1:
        return [list(words)]
    scaled = _scaled(scales)
    widths = [text_width(w, style.font) * (scales[i] if scaled else 1.0) for i, w in enumerate(words)]
    space = text_width(" ", style.font)
    extra = (HIGHLIGHT_SCALE - 1) if style.highlight == "scale" else 0.0
    margin = 2 * _side_margin(style)
    prefix = [0.0]
    for w in widths:
        prefix.append(prefix[-1] + w)
    spaces = [0.0]  # espaces après chaque mot, à la taille du mot (mots-clés agrandis)
    for i in range(n):
        spaces.append(spaces[-1] + space * (scales[i] if scaled else 1.0))
    infinity = float("inf")
    # best[k][j] : (largeur de la ligne la plus large, somme des carrés des
    # largeurs, début de la dernière ligne) pour les j premiers mots sur k lignes.
    best = [[(infinity, infinity, -1)] * (n + 1) for _ in range(count + 1)]
    best[0][0] = (0.0, 0.0, -1)
    for k in range(1, count + 1):
        for j in range(k, n + 1):
            widest = 0.0
            for i in range(j - 1, k - 2, -1):  # la dernière ligne est words[i:j]
                widest = max(widest, widths[i])
                previous = best[k - 1][i]
                if previous[0] == infinity:
                    continue
                gaps = spaces[j - 1] - spaces[i] if scaled else (j - i - 1) * space
                width = prefix[j] - prefix[i] + gaps + extra * widest + margin
                candidate = (max(previous[0], width), previous[1] + width * width, i)
                if candidate[:2] < best[k][j][:2]:
                    best[k][j] = candidate
    lines: list[list[str]] = []
    j = n
    for k in range(count, 0, -1):
        i = best[k][j][2]
        lines.append(list(words[i:j]))
        j = i
    return lines[::-1]


def wrap_words(words: list[str], style: SubtitleStyle, scales=None) -> list[list[str]]:
    """Les lignes d'un sous-titre : une seule si elle tient dans l'image à la
    taille demandée, sinon le moins de lignes possible (au plus
    style.max_lines) aux largeurs les plus égales. Si même ce nombre de
    lignes ne suffit pas, le texte sera réduit (cue_size). `scales` :
    l'agrandissement de chaque mot (mots-clés), ou rien."""
    if len(words) <= 1:
        return [list(words)]
    limit = style.usable_width / style.size  # largeur de l'image, en multiples de la taille de police
    lines = [list(words)]
    for count in range(1, min(style.max_lines, len(words)) + 1):
        lines = _balanced_lines(words, count, style, scales)
        if max(line_width(line, style, s) for line, s in zip(lines, _split_scales(lines, scales))) <= limit + 1e-9:
            break
    return lines


def cue_lines(cue: Cue, style: SubtitleStyle) -> list[list[str]]:
    """Les mots affichés d'un sous-titre, ligne par ligne."""
    return wrap_words(shown_words(cue, style), style, word_scales(cue))


def needed_width(cue: Cue, style: SubtitleStyle) -> float:
    """Largeur de la ligne la plus large du sous-titre, en multiples de la
    taille de police, avec le contour (ou le fond) et l'agrandissement du mot
    prononcé."""
    lines = cue_lines(cue, style)
    return max(line_width(line, style, s) for line, s in zip(lines, _split_scales(lines, word_scales(cue))))


def size_for_lines(lines: list[list[str]], style: SubtitleStyle, scales=None) -> float:
    """Taille de police pour ces lignes : celle du style, réduite si la ligne
    la plus large déborderait de l'image (en part de la largeur de la vidéo).
    `scales` : l'agrandissement de chaque mot, tous les mots à la suite."""
    width = max(line_width(line, style, s) for line, s in zip(lines, _split_scales(lines, scales)))
    if width <= 0:
        return style.size
    return min(style.size, style.usable_width / width)


def cue_size(cue: Cue, style: SubtitleStyle) -> float:
    """Taille de police du sous-titre : celle du style, réduite si le texte
    est trop large pour l'image (en part de la largeur de la vidéo)."""
    return size_for_lines(cue_lines(cue, style), style, word_scales(cue))


def highlight_extra(style: SubtitleStyle) -> float:
    """Part de la largeur du mot le plus large d'une ligne que le mot prononcé
    agrandi peut ajouter à la ligne (pour le découpage du texte)."""
    return HIGHLIGHT_SCALE - 1 if style.highlight == "scale" else 0.0


def max_text_width(style: SubtitleStyle) -> float:
    """Largeur maximale d'un sous-titre (en multiples de la taille de police),
    pour le découpage du texte : au-delà, il faudrait réduire le texte."""
    return max(1.0, style.usable_width / style.size - 2 * _side_margin(style))


def measure_for(style: SubtitleStyle):
    """Fonction qui mesure un texte tel qu'il sera affiché avec ce style."""
    return lambda text: text_width(shown_text(text, style), style.font)


def _as_lines(words) -> list[list[str]]:
    """Une liste de mots (une seule ligne) ou une liste de lignes → des lignes."""
    return list(words) if words and isinstance(words[0], list) else [list(words)]


def flatten(lines: list[list[str]]) -> tuple[list[str], set[int]]:
    """Tous les mots dans l'ordre, et les numéros des mots qui finissent une
    ligne (sauf la dernière)."""
    words: list[str] = []
    breaks: set[int] = set()
    for line in lines:
        words.extend(line)
        breaks.add(len(words) - 1)
    breaks.discard(len(words) - 1)
    return words, breaks


def word_box(words, index: int, style: SubtitleStyle, em: float,
             x: float, y: float, scales=None) -> tuple[float, float, float, float]:
    """Rectangle du surligneur derrière le mot n° `index` (gauche, haut,
    droite, bas, en pixels de la vidéo), pour un sous-titre centré sur (x, y)
    avec une police de `em` pixels : de la hauteur des majuscules, avec une
    marge. `words` : les mots affichés, en une liste (une seule ligne) ou une
    liste de lignes ; `index` compte tous les mots, ligne après ligne ;
    `scales` : l'agrandissement de chaque mot (mots-clés), ou rien."""
    lines = _as_lines(words)
    font = get_font(style.font)
    height = em * font.line_height  # hauteur d'une ligne pour libass
    top = y - len(lines) * height / 2
    row, first = 0, 0
    for row, line in enumerate(lines):
        if index < first + len(line):
            break
        first += len(line)
    line = lines[row]
    position = index - first
    line_scales = _split_scales(lines, scales)[row]
    left = x - _text_width(line, style, line_scales) * em / 2
    factor = 1.0
    if line_scales is None:
        if position:
            left += text_width(" ".join(line[:position]) + " ", style.font) * em
    else:
        space = text_width(" ", style.font)
        left += sum((text_width(w, style.font) + space) * s
                    for w, s in zip(line[:position], line_scales[:position])) * em
        factor = line_scales[position]
    right = left + text_width(line[position], style.font) * factor * em
    baseline = top + row * height + em * font.ascent
    pad = WORD_BOX_PADDING * em
    side = min(WORD_BOX_PADDING, WORD_BOX_SPACE_SHARE * text_width(" ", style.font)) * em
    return left - side, baseline - em * factor * font.cap_height - pad, right + side, baseline + pad


def intro_ms(style: SubtitleStyle) -> int:
    """Durée de l'animation d'apparition d'un sous-titre. Le surligneur
    n'apparaît qu'après : pendant le « pop », le texte change de taille."""
    if style.animation in SCALE_ANIMATIONS:
        scales, step = SCALE_ANIMATIONS[style.animation]
        return (len(scales) - 1) * step
    return {"fade": FADE_MS, "slide": SLIDE_MS}.get(style.animation, 0)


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


def _scale_tags(factor: float, pop_ms: int | None, scales=POP_SCALES, step: int = POP_STEP_MS) -> str:
    """Taille d'un mot. `pop_ms` : temps écoulé depuis l'apparition du
    sous-titre, pour les animations « pop » et « rebond » (None = pas
    d'animation) ; `scales` : les tailles successives, une toutes les `step` ms."""
    values = [round(v * factor * 100, 1) for v in scales]
    last = len(values) - 1
    if pop_ms is None or pop_ms >= last * step:
        return _scale(values[-1])
    k = max(pop_ms, 0) // step  # étape en cours : de values[k] à values[k + 1]
    now = round(values[k] + (values[k + 1] - values[k]) * (pop_ms - k * step) / step, 1)
    tags, previous, until = _scale(now), 0, (k + 1) * step - pop_ms
    for target in values[k + 1:]:
        tags += f"\\t({previous},{until},{_scale(target)})"
        previous, until = until, until + step
    return tags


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


def word_color(style: SubtitleStyle, own: str, base: str, active: bool) -> str:
    """Couleur d'un mot : celle choisie à la main pour lui (`own`) passe avant
    tout ; sinon la couleur du mot prononcé s'il l'est, sinon celle du texte."""
    if own:
        return own
    return style.highlight_color if active else base


def _event_text(lines, spoken: int, style: SubtitleStyle, elapsed_ms: int,
                color: str | None = None, colors: list[str] | None = None, scales=None) -> str:
    """Texte d'un moment du sous-titre, pendant que le mot n° `spoken` est
    prononcé (-1 = aucun) : ce mot est mis en couleur (et agrandi) ; avec
    « mots un par un », les mots suivants sont cachés, mais gardent leur place.
    `lines` : les mots affichés, en une liste (une seule ligne) ou une liste
    de lignes (séparées par un retour à la ligne « \\N ») ; `elapsed_ms` :
    temps écoulé depuis l'apparition du sous-titre ; `color` : couleur du
    texte (celle du style par défaut) ; `colors` : couleur choisie à la main
    pour chaque mot (vide : aucune) ; `scales` : l'agrandissement de chaque
    mot (mots-clés), ou rien."""
    scales_anim, step = SCALE_ANIMATIONS.get(style.animation, (POP_SCALES, POP_STEP_MS))
    pop_ms = elapsed_ms if style.animation in SCALE_ANIMATIONS else None
    base = color or style.color
    words, breaks = flatten(_as_lines(lines))

    parts = []
    for i, word in enumerate(words):
        is_active = i == spoken and style.highlight in ("color", "scale")
        factor = HIGHLIGHT_SCALE if is_active and style.highlight == "scale" else 1.0
        if scales and i < len(scales):
            factor *= scales[i]
        own = colors[i] if colors and i < len(colors) else ""
        color = ass_color(word_color(style, own, base, is_active))
        hidden = "\\alpha&HFF&" if style.reveal and 0 <= spoken < i else ""
        if i + 1 >= len(words):
            space = ""
        elif i in breaks:
            space = "\\N"  # retour à la ligne (sans espace avant : la ligne reste centrée)
        else:
            space = " "
        parts.append(f"{{\\1c{color}{_scale_tags(factor, pop_ms, scales_anim, step)}{hidden}}}{ass_text(word)}{space}")
    return "".join(parts)


def _rounded_rect(x0: float, y0: float, x1: float, y1: float, radius: float) -> str:
    """Rectangle aux coins arrondis, en commandes de dessin .ass (pixels)."""
    r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    c = r * 0.5523  # points de contrôle d'un quart de cercle
    path = [
        ("m", x0 + r, y0), ("l", x1 - r, y0), ("b", x1 - r + c, y0, x1, y0 + r - c, x1, y0 + r),
        ("l", x1, y1 - r), ("b", x1, y1 - r + c, x1 - r + c, y1, x1 - r, y1),
        ("l", x0 + r, y1), ("b", x0 + r - c, y1, x0, y1 - r + c, x0, y1 - r),
        ("l", x0, y0 + r), ("b", x0, y0 + r - c, x0 + r - c, y0, x0 + r, y0),
    ]
    return " ".join(f"{cmd} " + " ".join(str(round(v)) for v in values) for cmd, *values in path)


def _slide_tags(x: float, y: float, em: float, elapsed_ms: int) -> str:
    """« Glissé » : le sous-titre monte jusqu'à sa place ; `elapsed_ms` :
    temps écoulé depuis son apparition (vide : il est déjà en place)."""
    if elapsed_ms >= SLIDE_MS:
        return ""
    start = y + SLIDE_OFFSET * em * (1 - elapsed_ms / SLIDE_MS)
    return f"\\move({x:.1f},{start:.1f},{x:.1f},{y:.1f},0,{SLIDE_MS - elapsed_ms})"


def progress_event(color: str, width: int, height: int, duration: float, fraction: float | None = None) -> str:
    """Barre de progression, tout en haut de l'image : elle se remplit de
    gauche à droite pendant `duration` secondes. `fraction` (aperçu d'une
    seule image) : la barre est fixe, remplie à cette part."""
    thickness = max(2, round(height * PROGRESS_HEIGHT))
    shape = f"m 0 0 l {width} 0 {width} {thickness} 0 {thickness}"
    if fraction is None:
        place = f"\\move({-width},0,0,0)"
    else:
        place = f"\\pos({-width * (1 - clamp(fraction, 0.0, 1.0)):.1f},0)"
    end = ass_time(math.ceil(max(duration, 0.01) * 100) / 100)
    return (f"Dialogue: 3,0:00:00.00,{end},Sous-titres,,0,0,0,,"
            f"{{\\an7{place}\\bord0\\shad0\\1c{ass_color(color)}\\1a&H00&\\3a&HFF&\\4a&HFF&\\p1}}{shape}")


def build_ass(cues: list[Cue], style: SubtitleStyle, width: int, height: int,
              progress: float = 0.0, progress_at: float | None = None) -> str:
    """Fichier .ass pour une vidéo de `width` × `height` pixels. `progress` :
    durée de la vidéo créée, pour y dessiner la barre de progression (0 : pas
    de barre) ; `progress_at` : voir progress_event."""
    font = get_font(style.font)
    x, y = width / 2, height * (1 - style.position)
    # Fond : « BorderStyle 4 » de libass, un seul rectangle (couleur BackColour)
    # autour de tout le sous-titre (même sur plusieurs lignes), avec une marge
    # égale à l'épaisseur du contour.
    if style.box:
        border_style, back_color = 4, ass_color(style.box_color, _box_alpha(style))
    else:
        border_style, back_color = 1, ass_color("#000000", SHADOW_ALPHA)  # ombre
    events = [
        "[Script Info]",
        "; Créé par ShortForge",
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
    if progress > 0:
        events.append(progress_event(style.highlight_color, width, height, progress, progress_at))
    for cue in cues:
        lines = cue_lines(cue, style)  # les mots affichés, ligne par ligne
        scales = word_scales(cue)  # mots-clés agrandis
        em = size_for_lines(lines, style, scales) * width  # taille de police en pixels
        border = (BOX_PADDING if style.box else style.outline) * em
        shadow = SHADOW_OFFSET * em if style.shadow and not style.box else 0
        head = (f"\\an5\\pos({x:.1f},{y:.1f})\\fs{em * font.line_height:.2f}"
                f"\\bord{border:.2f}\\shad{shadow:.2f}")
        color = cue_color(cue, style)
        colors = [w.color for w in cue.words]  # couleurs choisies à la main

        # Un moment par mot (du début du mot au début du suivant) pour mettre

        # en valeur le mot prononcé ou faire apparaître les mots un par un,
        # sinon un seul moment.
        if (style.highlight == "none" and not style.reveal) or not cue.words:
            moments = [(centiseconds(cue.start), centiseconds(cue.end), -1)]
        else:
            starts = [cue.start] + [w.start for w in cue.words[1:]] + [cue.end]
            starts = [centiseconds(t) for t in starts]
            moments = [(starts[i], starts[i + 1], i) for i in range(len(cue.words))]
        appear = moments[0][0]

        for start, end, spoken in moments:
            if end <= start:
                continue  # mot trop court pour être affiché seul
            elapsed = (start - appear) * 10
            tags = head + (_fade_tags(style, elapsed) if style.animation in ("fade", "slide") else "")
            if style.animation == "slide":  # (le dernier ordre de position l'emporte)
                tags = tags.replace(f"\\pos({x:.1f},{y:.1f})", _slide_tags(x, y, em, elapsed) or f"\\pos({x:.1f},{y:.1f})")
            text = _event_text(lines, spoken, style, elapsed, color, colors, scales)
            events.append(f"Dialogue: 0,{ass_time(start / 100)},{ass_time(end / 100)},Sous-titres,,0,0,0,,"
                          f"{{{tags}}}{text}")
            if style.highlight == "box" and spoken >= 0:
                events.extend(_word_box_events(lines, spoken, style, em, x, y, head,
                                               max(start, appear + intro_ms(style) // 10), end, appear, color,
                                               colors, scales))
    return "\n".join(events) + "\n"


def _word_box_events(lines: list[list[str]], spoken: int, style: SubtitleStyle, em: float, x: float, y: float,
                     head: str, start: int, end: int, appear: int, color: str | None = None,
                     colors: list[str] | None = None, scales=None) -> list[str]:

    """Surligneur derrière le mot prononcé, de `start` à `end` (centièmes de
    seconde) : le fond arrondi (calque 1), puis le texte du sous-titre
    redessiné par-dessus, mais seulement dans le fond, sans contour ni ombre :
    c'est le fond qui rend le mot lisible (calque 2). Le texte du calque 0
    reste dessous : le sous-titre ne bouge pas d'un pixel."""
    if end <= start:
        return []
    x0, y0, x1, y1 = word_box(lines, spoken, style, em, x, y, scales)
    when = f"{ass_time(start / 100)},{ass_time(end / 100)},Sous-titres,,0,0,0,"
    shape = _rounded_rect(x0, y0, x1, y1, WORD_BOX_RADIUS * em)
    clip = f"\\clip({math.floor(x0)},{math.floor(y0)},{math.ceil(x1)},{math.ceil(y1)})"
    no_line_box = "\\4a&HFF&" if style.box else ""  # le fond de toute la ligne est déjà dessous
    text = _event_text(lines, spoken, style, (start - appear) * 10, color, colors, scales)

    return [
        f"Dialogue: 1,{when},{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{ass_color(style.highlight_color)}\\p1}}{shape}",
        f"Dialogue: 2,{when},{{{head}\\bord0\\shad0{clip}{no_line_box}}}{text}",
    ]


# --------------------------------------------------------------------------
# Styles prêts à l'emploi
# --------------------------------------------------------------------------

PRESETS = {
    "hormozi": {
        "name": "Hormozi", "font": "montserrat", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.14, "shadow": False, "box": False,
        "highlight": "scale", "highlight_color": "#FFE14D", "animation": "pop", "reveal": False,
    },
    "mrbeast": {
        "name": "MrBeast", "font": "luckiest", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.16, "shadow": True, "box": False,
        "highlight": "scale", "highlight_color": "#2EE86B", "animation": "pop", "reveal": False,
    },
    "surligneur": {
        "name": "Surligneur", "font": "montserrat", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.1, "shadow": False, "box": False,
        "highlight": "box", "highlight_color": "#8B3DFF", "animation": "pop", "reveal": False,
    },
    "motamot": {
        "name": "Mot à mot", "font": "lilita", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.12, "shadow": True, "box": False,
        "highlight": "color", "highlight_color": "#FFE14D", "animation": "pop", "reveal": True,
    },
    "neon": {
        "name": "Néon", "font": "poppins", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.12, "shadow": True, "box": False,
        "highlight": "color", "highlight_color": "#39FF14", "animation": "pop", "reveal": False,
    },
    "marqueur": {
        "name": "Marqueur", "font": "marker", "uppercase": True, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.1, "shadow": True, "box": False,
        "highlight": "color", "highlight_color": "#00E5FF", "animation": "pop", "reveal": False,
    },
    "boite": {
        "name": "Fond noir", "font": "poppins", "uppercase": False, "color": "#FFFFFF",
        "outline_color": "#000000", "outline": 0.0, "shadow": False, "box": True,
        "box_color": "#000000", "box_opacity": 0.8,
        "highlight": "color", "highlight_color": "#FFE14D", "animation": "fade", "reveal": False,
    },
    "impact": {
        "name": "Impact", "font": "anton", "uppercase": True, "color": "#FFE14D",
        "outline_color": "#000000", "outline": 0.12, "shadow": True, "box": False,
        "highlight": "none", "highlight_color": "#FFFFFF", "animation": "pop", "reveal": False,
    },
}


# --------------------------------------------------------------------------
# Styles enregistrés par l'utilisateur (« Mes styles »)
# --------------------------------------------------------------------------

STYLES_FILE = "styles-sous-titres.json"
MAX_STYLES = 50
MAX_NAME = 40
# Réglages qui ne font pas partie d'un style enregistré : ils dépendent de la vidéo.
NOT_IN_SAVED_STYLE = ("speaker_colors", "by_speaker")

_styles_lock = threading.Lock()


def styles_path() -> Path:
    from .desktop import data_dir

    return data_dir() / STYLES_FILE


def clean_saved_style(data) -> dict:
    """Un style enregistré : un identifiant, un nom et les réglages (remis dans les limites)."""
    if not isinstance(data, dict):
        raise ValueError("style invalide")
    name = re.sub(r"\s+", " ", "".join(ch for ch in str(data.get("name", "")) if ch.isprintable())).strip()[:MAX_NAME]
    if not name:
        raise ValueError("donnez un nom au style")
    if not isinstance(data.get("style"), dict):
        raise ValueError("réglages du style absents")
    style = SubtitleStyle.from_dict(data["style"]).to_dict()
    for key in NOT_IN_SAVED_STYLE:
        style.pop(key, None)
    style_id = str(data.get("id", ""))
    if not re.fullmatch(r"s[0-9a-f]{8}", style_id):
        style_id = "s" + uuid.uuid4().hex[:8]
    return {"id": style_id, "name": name, "style": style}


def load_styles() -> list[dict]:
    try:
        data = json.loads(styles_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    styles = []
    for item in (data.get("styles") if isinstance(data, dict) else None) or []:
        try:
            styles.append(clean_saved_style(item))
        except (ValueError, TypeError):
            continue
    return styles[:MAX_STYLES]


def _write_styles(styles: list[dict]) -> None:
    path = styles_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"styles": styles}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def save_style(data) -> tuple[dict, list[dict]]:
    """Enregistre un style (un style du même nom est remplacé) ; il passe en tête de la liste."""
    style = clean_saved_style(data)
    with _styles_lock:
        styles = load_styles()
        same = [s for s in styles if s["name"].casefold() == style["name"].casefold()]
        if same:
            style["id"] = same[0]["id"]
        styles = [style, *(s for s in styles if s["id"] != style["id"] and s not in same)][:MAX_STYLES]
        _write_styles(styles)
    return style, styles


def delete_style(style_id: str) -> list[dict]:
    with _styles_lock:
        styles = [s for s in load_styles() if s["id"] != style_id]
        _write_styles(styles)
    return styles

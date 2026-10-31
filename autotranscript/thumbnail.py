"""Miniature de la vidéo : une image de la vidéo, un style posé dessus, un titre
(ou une miniature déjà prête, faite dans un autre logiciel et importée).

La miniature est dessinée par la page (static/thumbnail.js), sur un « canvas »
(une zone de dessin) : l'aperçu est exactement l'image enregistrée. Ici :

  - les styles prêts à l'emploi, et ceux que l'utilisateur enregistre ;
  - la vérification des réglages envoyés par la page (gardés avec le projet) ;
  - les images proposées : des moments nets, bien exposés et colorés, répartis
    dans la vidéo ;
  - les titres proposés : des phrases courtes de la transcription.

Un style est une liste de « calques » posés sur l'image, du bas vers le haut :
  - « gradient » : un dégradé sombre depuis un bord, pour que le texte se lise ;
  - « rect » : un rectangle de couleur (bandeau, voile sur toute l'image) ;
  - « frame » : un cadre autour de l'image ;
  - « text » : un texte (titre, texte secondaire ou étiquette).
Plus des retouches de l'image (luminosité, contraste, saturation, vignette).

Les positions sont des parts de la largeur et de la hauteur de l'image, les
tailles de texte des parts de son petit côté : le même style s'adapte au format
vertical (9:16) et horizontal (16:9). Chaque calque peut avoir des valeurs à
part pour le format horizontal (« wide »).
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Iterable, Optional

from .desktop import data_dir
from .fonts import DEFAULT_FONT, all_fonts
from .transcript import Word, ends_sentence
from .video import safe_stem

FORMATS = ("9:16", "16:9")
FITS = ("fill", "blur")  # image qui remplit tout, ou image entière sur un fond flou
ROLES = ("title", "subtitle", "tag")  # titre, texte secondaire, étiquette
ANCHORS = ("top", "middle", "bottom")  # point du bloc de texte placé en (x, y)
ALIGNS = ("left", "center", "right")
ACCENT_MODES = ("color", "box")  # mots entre *étoiles* : en couleur, ou sur un fond de couleur
BOXES = ("none", "lines", "block")  # fond derrière chaque ligne, ou derrière tout le texte
EDGES = ("top", "bottom", "left", "right")
IMAGE_FORMATS = ("jpg", "png")
INTRO_SECONDS = (0.0, 0.5, 1.0)  # miniature au début de la vidéo : une seule image, 0,5 s ou 1 s

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_LAYERS = 16
MAX_TEXT = 200
MAX_TEXT_LINES = 4
MAX_NAME = 40
MAX_STYLES = 50
STYLES_FILE = "styles-miniature.json"

FILTER_DEFAULTS = {"brightness": 1.0, "contrast": 1.0, "saturation": 1.0, "vignette": 0.0}
FILTER_LIMITS = {"brightness": (0.5, 1.5), "contrast": (0.5, 1.5), "saturation": (0.0, 2.0), "vignette": (0.0, 1.0)}

# Chaque calque, avec toutes ses valeurs : la page reçoit toujours des calques complets.
LAYER_DEFAULTS = {
    "gradient": {"type": "gradient", "edge": "bottom", "size": 0.4, "color": "#000000", "opacity": 0.7, "wide": {}},
    "rect": {"type": "rect", "x": 0.0, "y": 0.0, "w": 1.0, "h": 0.2, "color": "#000000", "opacity": 0.5,
             "radius": 0.0, "rotate": 0.0, "wide": {}},
    "frame": {"type": "frame", "inset": 0.03, "width": 0.01, "color": "#FFFFFF", "opacity": 1.0, "radius": 0.0,
              "wide": {}},
    "text": {
        "type": "text", "role": "title", "font": DEFAULT_FONT,
        "size": 0.1,  # taille des lettres, en part du petit côté de l'image
        "scale": 1.0,  # agrandissement choisi par l'utilisateur
        "x": 0.5, "y": 0.5, "anchor": "middle", "max_width": 0.9, "align": "center",
        "color": "#FFFFFF", "accent": "#FFE14D", "accent_mode": "color", "accent_text": "#FFFFFF",
        "uppercase": False, "quotes": False,
        "outline": 0.0,  # épaisseur du contour, en part de la taille des lettres
        "outline_color": "#000000",
        "shadow": 0.0,  # ombre portée : 0 (aucune) à 1 (marquée)
        "glow": "",  # halo de couleur autour des lettres (vide : aucun)
        "box": "none", "box_color": "#000000", "box_opacity": 0.8,
        "rotate": 0.0, "line_height": 1.1,
        "default": "",  # texte proposé quand ce texte n'a pas encore été écrit
        "wide": {},
    },
}

# Valeurs qu'un calque peut avoir à part pour le format horizontal (16:9).
WIDE_KEYS = {
    "gradient": ("edge", "size"),
    "rect": ("x", "y", "w", "h", "radius", "rotate"),
    "frame": ("inset", "width"),
    "text": ("x", "y", "size", "max_width", "anchor", "align", "rotate"),
}

NUMBERS = {  # limites des valeurs numériques
    "size": (0.01, 1.0), "scale": (0.3, 3.0), "x": (-0.5, 1.5), "y": (-0.5, 1.5), "w": (0.0, 1.0), "h": (0.0, 1.0),
    "max_width": (0.15, 1.0), "outline": (0.0, 0.4), "shadow": (0.0, 1.0), "opacity": (0.0, 1.0),
    "box_opacity": (0.0, 1.0), "rotate": (-45.0, 45.0), "line_height": (0.7, 2.0), "radius": (0.0, 0.5),
    "inset": (0.0, 0.2), "width": (0.0, 0.1),
}
CHOICES = {"edge": EDGES, "anchor": ANCHORS, "align": ALIGNS, "accent_mode": ACCENT_MODES, "box": BOXES,
           "role": ROLES}
COLORS = ("color", "accent", "accent_text", "outline_color", "box_color")


def _text(role: str, **values) -> dict:
    return {**LAYER_DEFAULTS["text"], "role": role, **values}


# Styles prêts à l'emploi (les noms et les textes proposés sont traduits par la page).
BUILTIN_STYLES = [
    {
        "id": "gros-titre", "name": "Gros titre",
        "filters": {"brightness": 1.05, "contrast": 1.1, "saturation": 1.2, "vignette": 0.25},
        "layers": [
            {**LAYER_DEFAULTS["gradient"], "edge": "bottom", "size": 0.5, "opacity": 0.75},
            _text("title", font="anton", size=0.15, y=0.74, anchor="bottom", uppercase=True, outline=0.08,
                  shadow=0.6, rotate=-2.0, line_height=1.0, wide={"y": 0.8, "size": 0.17, "max_width": 0.8}),
            _text("subtitle", font="montserrat", size=0.045, y=0.77, anchor="top", outline=0.1,
                  wide={"y": 0.83}),
        ],
    },
    {
        "id": "bandeau", "name": "Bandeau",
        "filters": {"brightness": 1.0, "contrast": 1.05, "saturation": 1.1, "vignette": 0.0},
        "layers": [
            _text("tag", font="montserrat", size=0.045, y=0.62, anchor="bottom", uppercase=True, color="#000000",
                  box="lines", box_color="#FFE14D", box_opacity=1.0, default="À ne pas rater",
                  wide={"y": 0.6, "size": 0.055}),
            _text("title", font="montserrat", size=0.085, y=0.64, anchor="top", uppercase=True, box="lines",
                  box_color="#E5312F", box_opacity=1.0, line_height=1.18,
                  wide={"y": 0.62, "size": 0.115, "max_width": 0.85}),
        ],
    },
    {
        "id": "citation", "name": "Citation",
        "filters": {"brightness": 0.9, "contrast": 1.05, "saturation": 0.85, "vignette": 0.5},
        "layers": [
            {**LAYER_DEFAULTS["rect"], "h": 1.0, "opacity": 0.35},
            _text("title", font="poppins", size=0.085, anchor="middle", max_width=0.82, quotes=True, shadow=0.7,
                  line_height=1.15, wide={"max_width": 0.7}),
            _text("subtitle", font="poppins", size=0.04, y=0.68, anchor="top", color="#E6E6E6",
                  wide={"y": 0.78}),
        ],
    },
    {
        "id": "minimal", "name": "Minimal",
        "filters": {"brightness": 1.0, "contrast": 1.0, "saturation": 1.0, "vignette": 0.15},
        "layers": [
            {**LAYER_DEFAULTS["gradient"], "edge": "top", "size": 0.35, "opacity": 0.55},
            _text("title", font="poppins", size=0.075, y=0.16, anchor="top", max_width=0.86, accent="#FFD84D",
                  shadow=0.5, wide={"y": 0.1}),
        ],
    },
    {
        "id": "surligneur", "name": "Surligneur",
        "filters": {"brightness": 1.05, "contrast": 1.1, "saturation": 1.15, "vignette": 0.2},
        "layers": [
            {**LAYER_DEFAULTS["gradient"], "edge": "bottom", "size": 0.45, "opacity": 0.6},
            _text("title", font="montserrat", size=0.1, y=0.76, anchor="bottom", uppercase=True, outline=0.1,
                  accent="#8B3DFF", accent_mode="box", line_height=1.12,
                  wide={"y": 0.84, "max_width": 0.85}),
        ],
    },
    {
        "id": "neon", "name": "Néon",
        "filters": {"brightness": 0.85, "contrast": 1.15, "saturation": 1.3, "vignette": 0.6},
        "layers": [
            _text("title", font="bebas", size=0.16, anchor="middle", uppercase=True, glow="#39FF14",
                  accent="#FF4DE1", line_height=0.95, wide={"size": 0.2, "max_width": 0.8}),
            _text("subtitle", font="poppins", size=0.04, y=0.64, anchor="top", uppercase=True, color="#39FF14",
                  wide={"y": 0.72}),
        ],
    },
    {
        "id": "bd", "name": "BD",
        "filters": {"brightness": 1.05, "contrast": 1.2, "saturation": 1.35, "vignette": 0.1},
        "layers": [
            _text("tag", font="bangers", size=0.07, y=0.15, anchor="top", uppercase=True, rotate=-4.0,
                  box="block", box_color="#E5312F", box_opacity=1.0, default="Partie 1",
                  wide={"x": 0.2, "y": 0.08}),
            _text("title", font="bangers", size=0.14, y=0.8, anchor="bottom", uppercase=True, color="#FFE14D",
                  accent="#FFFFFF", outline=0.1, shadow=0.8, rotate=-4.0, wide={"y": 0.86, "size": 0.16}),
        ],
    },
    {
        "id": "cadre", "name": "Cadre",
        "filters": {"brightness": 1.0, "contrast": 1.05, "saturation": 1.05, "vignette": 0.2},
        "layers": [
            {**LAYER_DEFAULTS["frame"], "inset": 0.035, "width": 0.012, "radius": 0.02},
            {**LAYER_DEFAULTS["gradient"], "edge": "bottom", "size": 0.4, "opacity": 0.7},
            _text("tag", font="montserrat", size=0.04, y=0.15, anchor="top", uppercase=True, color="#000000",
                  box="lines", box_color="#FFFFFF", box_opacity=1.0, default="Nouveau", wide={"y": 0.1}),
            _text("title", font="lilita", size=0.11, y=0.8, anchor="bottom", outline=0.08, shadow=0.5,
                  line_height=1.05, wide={"y": 0.86}),
        ],
    },
]
DEFAULT_STYLE = "gros-titre"


# --------------------------------------------------------------------------
# Vérification des réglages envoyés par la page
# --------------------------------------------------------------------------


def _number(value, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return round(max(low, min(number, high)), 4)


def _color(value, default: str) -> str:
    return value.upper() if isinstance(value, str) and COLOR.match(value) else default


def clean_text(value, max_lines: int = MAX_TEXT_LINES) -> str:
    """Texte tapé par l'utilisateur : quelques lignes au plus, sans caractères invisibles."""
    lines = []
    for line in str(value if value is not None else "").replace("\r", "\n").split("\n")[:max_lines]:
        line = "".join(ch if ch.isprintable() else " " for ch in line)
        lines.append(re.sub(r"\s+", " ", line).strip())
    return "\n".join(lines).strip("\n")[:MAX_TEXT]


def clean_name(value) -> str:
    return clean_text(value, 1)[:MAX_NAME]


def _clean_value(key: str, value, default):
    if key in NUMBERS:
        return _number(value, *NUMBERS[key], default)
    if key in CHOICES:
        return value if value in CHOICES[key] else default
    if key in COLORS:
        return _color(value, default)
    if key == "glow":
        return _color(value, "") if value else ""
    if key == "font":
        return value if value in all_fonts() else default
    if key == "default":
        return clean_text(value)
    if isinstance(default, bool):
        return bool(value)
    return default


def clean_layer(data) -> Optional[dict]:
    """Un calque complet et dans les limites, ou None s'il est inconnu."""
    if not isinstance(data, dict) or data.get("type") not in LAYER_DEFAULTS:
        return None
    defaults = LAYER_DEFAULTS[data["type"]]
    layer = {"type": data["type"]}
    for key, default in defaults.items():
        if key in ("type", "wide"):
            continue
        layer[key] = _clean_value(key, data.get(key, default), default)
    wide = data.get("wide") if isinstance(data.get("wide"), dict) else {}
    layer["wide"] = {key: _clean_value(key, wide[key], layer[key]) for key in WIDE_KEYS[data["type"]] if key in wide}
    return layer


def clean_filters(data) -> dict:
    data = data if isinstance(data, dict) else {}
    return {key: _number(data.get(key, default), *FILTER_LIMITS[key], default)
            for key, default in FILTER_DEFAULTS.items()}


def clean_layers(items) -> list[dict]:
    layers = [clean_layer(item) for item in (items if isinstance(items, list) else [])[:MAX_LAYERS]]
    return [layer for layer in layers if layer is not None]


def clean_design(data) -> Optional[dict]:
    """Réglages de la miniature d'un projet (None s'ils sont absents ou illisibles)."""
    if not isinstance(data, dict):
        return None
    texts = data.get("texts") if isinstance(data.get("texts"), dict) else {}
    design = {
        "time": _number(data.get("time"), 0.0, 1e7, 0.0),
        "format": data.get("format") if data.get("format") in FORMATS else FORMATS[0],
        "subtitles": bool(data.get("subtitles", False)),
        # Sa propre miniature, faite dans un autre logiciel (rangée avec le projet,
        # voir history.image_path) : posée telle quelle, sans style ni retouche.
        "own_image": bool(data.get("own_image", False)),
        "fit": data.get("fit") if data.get("fit") in FITS else FITS[0],
        "zoom": _number(data.get("zoom"), 1.0, 4.0, 1.0),
        "pan_x": _number(data.get("pan_x"), 0.0, 1.0, 0.5),
        "pan_y": _number(data.get("pan_y"), 0.0, 1.0, 0.5),
        "style": clean_name(data.get("style", "")),
        "filters": clean_filters(data.get("filters")),
        "layers": clean_layers(data.get("layers")),
        # Textes par rôle (titre, texte secondaire, étiquette) : gardés d'un style à l'autre.
        "texts": {role: clean_text(texts[role]) for role in ROLES if isinstance(texts.get(role), str)},
        "intro": bool(data.get("intro", False)),
        "intro_seconds": min(INTRO_SECONDS, key=lambda s: abs(s - _number(data.get("intro_seconds"), 0, 5, 0))),
        "image_format": data.get("image_format") if data.get("image_format") in IMAGE_FORMATS else "jpg",
    }
    return design


def clean_style(data) -> dict:
    """Un style enregistré par l'utilisateur : un nom, des retouches et des calques."""
    if not isinstance(data, dict):
        raise ValueError("style invalide")
    name = clean_name(data.get("name", ""))
    if not name:
        raise ValueError("donnez un nom au style")
    layers = clean_layers(data.get("layers"))
    if not layers:
        raise ValueError("le style est vide")
    style_id = str(data.get("id", ""))
    if not re.fullmatch(r"u[0-9a-f]{8}", style_id):
        style_id = "u" + uuid.uuid4().hex[:8]
    return {"id": style_id, "name": name, "filters": clean_filters(data.get("filters")), "layers": layers}


def builtin_styles() -> list[dict]:
    return copy.deepcopy(BUILTIN_STYLES)


# --------------------------------------------------------------------------
# Styles enregistrés par l'utilisateur (« Mes styles »)
# --------------------------------------------------------------------------

_lock = threading.Lock()


def styles_path() -> Path:
    return data_dir() / STYLES_FILE


def load_styles() -> list[dict]:
    try:
        data = json.loads(styles_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    styles = []
    for item in (data.get("styles") if isinstance(data, dict) else None) or []:
        try:
            styles.append(clean_style(item))
        except ValueError:
            continue
    return styles[:MAX_STYLES]


def _write_styles(styles: list[dict]) -> None:
    path = styles_path()
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"styles": styles}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def save_style(data) -> tuple[dict, list[dict]]:
    """Enregistre un style (un style du même nom est remplacé) ; il passe en tête de la liste."""
    style = clean_style(data)
    with _lock:
        styles = load_styles()
        same = [s for s in styles if s["name"].casefold() == style["name"].casefold()]
        if same:
            style["id"] = same[0]["id"]
        styles = [style, *(s for s in styles if s["id"] != style["id"] and s not in same)][:MAX_STYLES]
        _write_styles(styles)
    return style, styles


def delete_style(style_id: str) -> list[dict]:
    with _lock:
        styles = [s for s in load_styles() if s["id"] != style_id]
        _write_styles(styles)
    return styles


# --------------------------------------------------------------------------
# Titres proposés : des phrases courtes de la transcription
# --------------------------------------------------------------------------

MIN_TITLE_WORDS = 3
MAX_TITLE_WORDS = 10
GREETINGS = {"bonjour", "salut", "coucou", "bienvenue", "hello", "hi", "hey", "welcome", "bonsoir", "yo"}
_EDGE_PUNCTUATION = re.compile(r"^[\s«“\"'(\[—–-]+|[\s»”\"')\].,;:…—–-]+$")


def _sentences(words: list[Word]) -> list[list[Word]]:
    sentences: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if current and word.start - current[-1].end > 1.0:  # longue pause : nouvelle phrase
            sentences.append(current)
            current = []
        current.append(word)
        if ends_sentence(word):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    return sentences


def _title_text(words: list[Word]) -> str:
    text = re.sub(r"\s+", " ", " ".join(w.text for w in words)).strip()
    text = _EDGE_PUNCTUATION.sub("", text)
    return text[:1].upper() + text[1:]


def _short_part(words: list[Word]) -> list[Word]:
    """Une phrase trop longue : son début, jusqu'à la première virgule (ou ses premiers mots)."""
    for i, word in enumerate(words[:MAX_TITLE_WORDS]):
        if i + 1 >= MIN_TITLE_WORDS + 1 and word.text.rstrip("»”\"')").endswith((",", ";", ":")):
            return words[:i + 1]
    return []


def title_suggestions(words: Iterable[Word], at: Optional[float] = None, limit: int = 8) -> list[str]:
    """Titres proposés pour la miniature, le meilleur d'abord : des phrases de 3 à
    10 mots, en préférant la première phrase (l'accroche), les questions et les
    exclamations, et la phrase dite au moment de l'image choisie."""
    words = [w for w in words if w.text.strip()]
    scored: list[tuple[float, int, str]] = []
    hook = True  # la première vraie phrase (après « Bonjour à tous ») : l'accroche
    for index, sentence in enumerate(_sentences(words)):
        part = sentence if len(sentence) <= MAX_TITLE_WORDS else _short_part(sentence)
        if len(part) < MIN_TITLE_WORDS:
            continue
        text = _title_text(part)
        if not text:
            continue
        score = 1.0
        greeting = re.sub(r"\W", "", part[0].text.casefold()) in GREETINGS
        if greeting:
            score -= 1.2
        elif hook:
            score += 1.5
            hook = False
        if text.endswith("?"):
            score += 1.0
        elif text.endswith("!"):
            score += 0.6
        if 3 <= len(part) <= 9:
            score += 0.5
        if part is not sentence:
            score -= 0.4
        if at is not None and sentence[0].start - 0.5 <= at <= sentence[-1].end + 0.5:
            score += 1.0
        scored.append((score, index, text))
    scored.sort(key=lambda item: (-item[0], item[1]))
    titles: list[str] = []
    seen: set[str] = set()
    for _, _, text in scored:
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            titles.append(text)
        if len(titles) >= limit:
            break
    return titles


# --------------------------------------------------------------------------
# Images proposées : des moments nets, bien exposés et colorés
# --------------------------------------------------------------------------

PROPOSALS = 8  # images proposées
SAMPLES = 24  # moments examinés dans la vidéo
PROPOSAL_BUDGET = 6.0  # secondes de calcul au plus (longue vidéo, très haute définition…)
MAX_DECODED = 40  # images décodées au plus pour atteindre un moment après un saut


def image_measures(rgb) -> dict:
    """Netteté, luminosité, contraste et couleurs d'une petite image (tableau numpy rgb)."""
    import numpy as np

    pixels = rgb.astype(np.float32)
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    gray = 0.299 * r + 0.587 * g + 0.114 * b
    laplacian = (4 * gray[1:-1, 1:-1] - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:])
    rg = r - g
    yb = 0.5 * (r + g) - b
    colorfulness = math.hypot(float(rg.std()), float(yb.std())) + 0.3 * math.hypot(float(rg.mean()), float(yb.mean()))
    return {
        "sharpness": float(laplacian.var()) if laplacian.size else 0.0,
        "brightness": float(gray.mean()) / 255,
        "contrast": float(gray.std()) / 255,
        "colorfulness": colorfulness / 255,
    }


def score_frames(candidates: list[dict]) -> list[dict]:
    """Note de 0 à 1 pour chaque image (comparée aux autres images de la vidéo)."""
    if not candidates:
        return []
    sharpest = max(math.log1p(c["sharpness"]) for c in candidates) or 1.0
    most_colorful = max(c["colorfulness"] for c in candidates) or 1.0
    most_contrast = max(c["contrast"] for c in candidates) or 1.0
    scored = []
    for c in candidates:
        exposure = max(0.0, 1.0 - abs(c["brightness"] - 0.5) / 0.4)
        score = (0.5 * math.log1p(c["sharpness"]) / sharpest + 0.2 * c["colorfulness"] / most_colorful
                 + 0.15 * c["contrast"] / most_contrast + 0.15 * exposure)
        if c["brightness"] < 0.08 or c["brightness"] > 0.95:  # image noire ou blanche (transition)
            score *= 0.2
        scored.append({**c, "score": round(score, 4)})
    return scored


def pick_frames(scored: list[dict], duration: float, count: int = PROPOSALS) -> list[dict]:
    """Les meilleures images, assez éloignées les unes des autres, dans l'ordre de la vidéo."""
    gap = duration / (count * 1.5) if duration > 0 else 0.0
    chosen: list[dict] = []
    for candidate in sorted(scored, key=lambda c: -c["score"]):
        if all(abs(candidate["time"] - c["time"]) >= gap for c in chosen):
            chosen.append(candidate)
        if len(chosen) >= count:
            break
    best = chosen[0]["time"] if chosen else None
    return [{"time": round(c["time"], 3), "score": c["score"], "best": c["time"] == best}
            for c in sorted(chosen, key=lambda c: c["time"])]


def _frame_near(container, stream, target: float, keyframes: bool):
    """L'image de la vidéo à `target` secondes (ou juste après), en partant de
    l'image clé précédente ; avec `keyframes`, cette image clé elle-même."""
    container.seek(max(0, int(target / stream.time_base)), stream=stream, backward=True, any_frame=False)
    previous = None
    for decoded, frame in enumerate(container.decode(stream)):
        if frame.time is None:
            continue
        if keyframes or frame.time >= target - 0.02 or decoded >= MAX_DECODED:
            return frame
        previous = frame
    return previous


def _sample(path: Path, duration: float, samples: int, deadline: float, keyframes: bool) -> list[dict]:
    import av

    candidates: list[dict] = []
    with av.open(str(path)) as container:
        streams = [s for s in container.streams.video if not (s.disposition & av.stream.Disposition.attached_pic)]
        if not streams:
            return []
        stream = streams[0]
        stream.thread_type = "AUTO"
        if keyframes:
            stream.codec_context.skip_frame = "NONKEY"  # seules les images clés sont décodées : très rapide
        margin = min(0.5, duration * 0.03)  # ni la toute première image, ni la toute dernière
        for i in range(samples):
            if time.monotonic() > deadline:
                break
            target = margin + (duration - 2 * margin) * (i + 0.5) / samples
            try:
                frame = _frame_near(container, stream, target, keyframes)
            except (av.error.FFmpegError, ValueError):
                continue
            if frame is None or frame.time < margin or any(abs(frame.time - c["time"]) < 0.04 for c in candidates):
                continue
            width = 160
            height = max(2, round(width * frame.height / max(frame.width, 1) / 2) * 2)
            small = frame.reformat(width=width, height=height, format="rgb24").to_ndarray()
            candidates.append({"time": float(frame.time), **image_measures(small)})
    return candidates


def propose_frames(path: Path, duration: float, count: int = PROPOSALS, samples: int = SAMPLES,
                   budget: float = PROPOSAL_BUDGET) -> list[dict]:
    """Moments de la vidéo qui feraient une bonne miniature (voir image_measures).

    Les images clés (régulières dans les vidéos de téléphone) suffisent et se
    lisent très vite ; si la vidéo en a trop peu, les autres images sont lues."""
    if duration <= 0:
        return []
    deadline = time.monotonic() + budget
    candidates = _sample(path, duration, samples, deadline, keyframes=True)
    if len(candidates) < count // 2:
        candidates = _sample(path, duration, samples, deadline, keyframes=False) or candidates
    return pick_frames(score_frames(candidates), duration, count)


def image_name(source_name: str, image_format: str, kind: str, lang: str = "fr") -> str:
    """« Ma vidéo - miniature 9x16.jpg » (« thumbnail » en anglais)."""
    word = "thumbnail" if lang == "en" else "miniature"
    extension = "png" if image_format == "png" else "jpg"
    return f"{safe_stem(source_name)} - {word} {kind.replace(':', 'x')}.{extension}"

"""Mots-clés proposés automatiquement : dans chaque sous-titre, au plus un
mot qui mérite d'être mis en valeur (plus gros et en couleur).

Par ordre de préférence : un nombre (« 3 », « 50 % », « 1000 € »), un mot du
lexique (noms propres et mots rares de l'utilisateur), un nom propre (une
majuscule ailleurs qu'en début de phrase), puis un mot long (au moins
LONG_WORD lettres) qui n'est pas un mot courant. Rien n'est proposé pour un
sous-titre qui a déjà un mot en couleur ou agrandi.
"""

from __future__ import annotations

import re

from .emojis import normalize
from .exporters import Cue
from .transcript import SENTENCE_END

LONG_WORD = 8
# Mots longs mais trop courants pour être mis en valeur (français, anglais).
COMMON_LONG = set("""
    maintenant toujours vraiment beaucoup quelque quelques quelqu'un quelqu'une aujourd'hui
    pourquoi pendant pourtant justement seulement simplement absolument tellement exactement
    finalement évidemment également directement forcément d'ailleurs quelquefois parfois
    certainement probablement personnellement effectivement réellement complètement
    actuellement totalement rapidement facilement généralement normalement autrement
    lorsqu'il lorsqu'on puisqu'il puisqu'on jusqu'à jusqu'au c'est-à-dire peut-être
    something everything anything nothing actually probably basically literally
    because whatever whenever although therefore however everyone everybody somebody
    sometimes definitely obviously especially absolutely seriously honestly
""".split())
NUMBER = re.compile(r"\d")


def _score(text: str, first_of_sentence: bool, lexicon: set[str]) -> int:
    key = normalize(text)
    if not key:
        return 0
    if NUMBER.search(key):
        return 4
    if key in lexicon:
        return 3
    bare = re.sub(r"^\W+", "", text)
    if not first_of_sentence and bare[:1].isupper() and len(key) > 1:
        return 2
    letters = re.sub(r"[^\w]", "", key)
    if len(letters) >= LONG_WORD and key not in COMMON_LONG:
        return 1
    return 0


def _ends_sentence(text: str) -> bool:
    return text.rstrip("»”’\"')]").endswith(tuple(SENTENCE_END))


def suggest(cues: list[Cue], lexicon: list[str] | None = None,
            originals: dict[int, str] | None = None) -> list[tuple[int, int]]:
    """Mots-clés proposés : (numéro du sous-titre, numéro du mot dans le sous-titre).

    `originals` : le texte de chaque mot dans la transcription (par numéro de
    mot), avec sa ponctuation, souvent retirée des sous-titres : elle sert à
    reconnaître les débuts de phrase."""
    known = {normalize(entry) for entry in lexicon or [] if " " not in entry.strip()}
    originals = originals or {}
    result: list[tuple[int, int]] = []
    sentence_start = True
    for index, cue in enumerate(cues):
        best, best_score = -1, 0
        for position, word in enumerate(cue.words):
            text = originals.get(word.id, word.text)
            score = _score(text, sentence_start, known)
            if score > best_score:
                best, best_score = position, score
            sentence_start = _ends_sentence(text)
        if best >= 0 and not any(w.color or w.big for w in cue.words):
            result.append((index, best))
    return result


ZOOM_SPACING = 4.0  # secondes au moins entre deux zooms proposés
MIN_ZOOM = 0.4  # un sous-titre plus court n'est pas zoomé


def suggest_zooms(cues: list[Cue], lexicon: list[str] | None = None,
                  originals: dict[int, str] | None = None) -> list[int]:
    """Zooms proposés : les numéros des sous-titres pendant lesquels l'image
    peut s'agrandir légèrement (moments forts). Ce sont ceux qui ont déjà un
    mot-clé agrandi ou un emoji, un chiffre, un nom propre ou un mot du
    lexique, ou qui finissent une question ou une exclamation ; jamais deux
    zooms à moins de ZOOM_SPACING secondes l'un de l'autre."""
    known = {normalize(entry) for entry in lexicon or [] if " " not in entry.strip()}
    originals = originals or {}
    result: list[int] = []
    last_end = -ZOOM_SPACING
    sentence_start = True
    for index, cue in enumerate(cues):
        strong = bool(cue.emoji) or any(w.big for w in cue.words)
        for word in cue.words:
            text = originals.get(word.id, word.text)
            if _score(text, sentence_start, known) >= 2:
                strong = True
            sentence_start = _ends_sentence(text)
            if text.rstrip("»”’\"')]").endswith(("?", "!")):
                strong = True
        if cue.zoom:  # déjà choisi à la main : il compte pour l'espacement
            last_end = cue.end
            continue
        if strong and cue.end - cue.start >= MIN_ZOOM and cue.start - last_end >= ZOOM_SPACING:
            result.append(index)
            last_end = cue.end
    return result

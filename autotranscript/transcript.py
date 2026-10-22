"""Le texte transcrit, mot par mot, et qui prononce chaque mot."""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

import numpy as np

SENTENCE_END = ".?!…。？！"
OPENING = "«“‘([{¿¡"
NO_SPACE_BEFORE = ",.)]}…"
# Whisper coupe les mots à l'apostrophe et au trait d'union (« s » + « 'est »,
# « aujourd » + « 'hui », « peut » + « -être ») : ces morceaux sont recollés.
JOINING = "'’-"
PUNCTUATION_ONLY = re.compile(r"^[^\w]+$")

# Un groupe de mots plus court que ça, attribué à une autre personne au
# milieu d'une phrase, est considéré comme une erreur et corrigé.
MIN_RUN_SECONDS = 1.0
# Au-delà de ce silence entre deux mots, on considère qu'une nouvelle phrase commence.
SENTENCE_PAUSE = 1.0


@dataclass
class Word:
    start: float
    end: float
    text: str
    segment: int = 0
    speaker: Optional[int] = None
    probability: float = 1.0  # confiance de Whisper, de 0 (incertain) à 1 (sûr)
    checked: bool = False  # vérifié par l'utilisateur (juste, ou corrigé)
    id: int = -1  # numéro du mot, qui ne change pas quand on corrige le texte


@dataclass
class Transcript:
    source_name: str
    language: str
    duration: float
    model_name: str
    words: list[Word] = field(default_factory=list)
    has_speakers: bool = False
    warnings: list[str] = field(default_factory=list)
    # Moments où quelqu'un parle vraiment (début, fin), en secondes.
    speech_regions: list[tuple[float, float]] = field(default_factory=list)
    # Forme d'onde résumée (volume de 0 à 100 par tranche), pour la frise de la page.
    peaks: list[int] = field(default_factory=list)
    next_id: int = 0
    # Traduction en anglais : la langue parlée dans le fichier (le texte, lui,
    # est dans `language`). Vide : le texte est dans la langue parlée.
    translated_from: str = ""


    def __post_init__(self) -> None:
        self.number_words(self.words)

    def number_words(self, words: Iterable[Word]) -> None:
        """Donne un numéro aux mots qui n'en ont pas encore (mots ajoutés)."""
        for word in words:
            if word.id < 0:
                word.id = self.next_id
                self.next_id += 1

    @property
    def speakers(self) -> list[int]:
        return sorted({w.speaker for w in self.words if w.speaker is not None})


@dataclass
class Block:
    """Un passage continu : la réplique d'une personne ou un paragraphe."""

    speaker: Optional[int]
    words: list[Word]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end

    @property
    def text(self) -> str:
        return join_words(self.words)


def join_words(words: Iterable[Word]) -> str:
    return " ".join(w.text for w in words)


def ends_sentence(word: Word) -> bool:
    return word.text.rstrip("»”’\"')]").endswith(tuple(SENTENCE_END))


# --------------------------------------------------------------------------
# Nettoyage des mots renvoyés par Whisper
# --------------------------------------------------------------------------


def clean_words(raw_words: Iterable[tuple]) -> list[Word]:
    """Rattache la ponctuation isolée (« ! », « ? », « « »…) au mot voisin, et
    recolle les mots coupés à l'apostrophe ou au trait d'union (« s'est »).

    Sans cela, un « ! » seul compterait comme un mot dans les sous-titres, et
    « s'est » pourrait être coupé entre deux sous-titres.

    Chaque élément : (début, fin, texte, passage) suivi, si on la connaît, de
    la confiance de Whisper. Un mot recollé garde la plus basse des deux.
    """
    words: list[Word] = []
    prefix = ""
    for start, end, token, segment, *rest in raw_words:
        probability = float(rest[0]) if rest else 1.0
        stripped = token.strip()
        if not stripped:
            continue
        if PUNCTUATION_ONLY.match(stripped):
            if stripped[0] in OPENING or not words:
                prefix += stripped
            elif stripped[0] in NO_SPACE_BEFORE:
                words[-1].text += stripped
            else:  # « ! », « ? », « : »… on garde l'espace d'origine (français)
                words[-1].text += token.rstrip()
            continue
        glued = not token[:1].isspace() and (
            stripped[0] in JOINING or (words and words[-1].text.endswith(tuple(JOINING)))
        )
        if words and glued and not prefix:
            words[-1].text += stripped
            words[-1].end = max(words[-1].end, end)
            words[-1].probability = min(words[-1].probability, probability)
            continue
        if prefix:
            stripped = prefix + (" " if prefix.endswith("«") else "") + stripped
            prefix = ""
        words.append(Word(start=start, end=max(end, start), text=stripped, segment=segment,
                          probability=probability))
    if prefix and words:
        words[-1].text += prefix
    return words


# --------------------------------------------------------------------------
# Pauses : recalage des mots sur les moments où l'on parle vraiment
# --------------------------------------------------------------------------


def _overlapping(regions: list[tuple[float, float]], start: float, end: float):
    """Régions de parole qui chevauchent [start, end] (régions triées, disjointes)."""
    starts = [r[0] for r in regions]
    ends = [r[1] for r in regions]
    first = bisect_right(ends, start)
    last = bisect_left(starts, end)
    return regions[first:last]


def fit_words_to_speech(words: list[Word], regions: list[tuple[float, float]]) -> None:
    """Retire des mots les morceaux de silence que Whisper leur attribue parfois.

    Whisper a tendance à « étirer » le mot qui précède (ou qui suit) une pause
    pour couvrir le silence. Sans correction, la pause devient invisible et un
    sous-titre peut afficher des mots qui ne seront prononcés que plus tard.
    """
    if not regions:
        return
    for i, word in enumerate(words):
        inside = _overlapping(regions, word.start, word.end)
        if not inside:
            continue  # rien de détecté : on garde les horaires de Whisper
        # Un mot ne contient pas de vraie pause : s'il déborde sur plusieurs
        # passages de parole, il n'appartient qu'à l'un d'eux. Whisper commence
        # un nouveau passage après une pause : son premier mot, étiré vers
        # l'arrière, est prononcé après le silence, et son dernier mot avant.
        # Sinon, le mot appartient au passage qu'il recouvre le plus.
        opens = i > 0 and words[i - 1].segment != word.segment
        closes = i + 1 < len(words) and words[i + 1].segment != word.segment
        if len(inside) > 1 and opens != closes:
            r_start, r_end = inside[-1] if opens else inside[0]
        else:
            r_start, r_end = max(
                inside, key=lambda r: min(r[1], word.end) - max(r[0], word.start)
            )
        start = max(word.start, r_start)
        end = min(word.end, r_end)
        if end - start >= 0.05:
            word.start, word.end = start, end


def silence_between(regions: list[tuple[float, float]], start: float, end: float) -> float:
    """Durée de vrai silence entre deux instants (toute la durée si on ne sait pas)."""
    if end <= start:
        return 0.0
    if not regions:
        return end - start
    speech = sum(
        min(r_end, end) - max(r_start, start)
        for r_start, r_end in _overlapping(regions, start, end)
    )
    return max(0.0, (end - start) - speech)


# --------------------------------------------------------------------------
# Attribution de chaque mot à une personne
# --------------------------------------------------------------------------


def assign_speakers(words: list[Word], turns: list[tuple[float, float, int]]) -> None:
    """Associe chaque mot à la personne qui parle à ce moment-là."""
    if not words:
        return
    if not turns:
        for word in words:
            word.speaker = 0
        return

    starts = np.array([t[0] for t in turns], dtype=np.float64)
    ends = np.array([t[1] for t in turns], dtype=np.float64)
    labels = np.array([t[2] for t in turns], dtype=np.int64)

    for word in words:
        start, end = word.start, max(word.end, word.start + 0.01)
        overlap = np.clip(np.minimum(ends, end) - np.maximum(starts, start), 0, None)
        if overlap.max() > 0:
            word.speaker = int(np.argmax(np.bincount(labels, weights=overlap)))
        else:  # mot entre deux passages : on prend le passage le plus proche
            gap = np.maximum(starts - end, start - ends)
            word.speaker = int(labels[np.argmin(gap)])

    _smooth(words)
    _renumber(words)


def _sentences(words: list[Word]) -> list[list[Word]]:
    sentences: list[list[Word]] = []
    current: list[Word] = []
    for i, word in enumerate(words):
        current.append(word)
        next_word = words[i + 1] if i + 1 < len(words) else None
        if (
            next_word is None
            or ends_sentence(word)
            or next_word.start - word.end >= SENTENCE_PAUSE
        ):
            sentences.append(current)
            current = []
    return sentences


def _runs(words: list[Word]) -> list[list[Word]]:
    runs: list[list[Word]] = []
    for word in words:
        if runs and runs[-1][0].speaker == word.speaker:
            runs[-1].append(word)
        else:
            runs.append([word])
    return runs


def _duration(run: list[Word]) -> float:
    return run[-1].end - run[0].start


def _smooth(words: list[Word]) -> None:
    """Corrige les changements de personne très courts au milieu d'une phrase."""
    for sentence in _sentences(words):
        while True:
            runs = _runs(sentence)
            short = [r for r in runs if _duration(r) < MIN_RUN_SECONDS]
            if len(runs) < 2 or not short:
                break
            run = min(short, key=_duration)
            i = next(k for k, r in enumerate(runs) if r is run)
            neighbours = [r for r in (runs[i - 1] if i > 0 else None,
                                      runs[i + 1] if i + 1 < len(runs) else None) if r]
            target = max(neighbours, key=_duration)
            for word in run:
                word.speaker = target[0].speaker


def _renumber(words: list[Word]) -> None:
    """Numérote les personnes dans leur ordre d'apparition (0, 1, 2…)."""
    order: dict[int, int] = {}
    for word in words:
        if word.speaker not in order:
            order[word.speaker] = len(order)
        word.speaker = order[word.speaker]


# --------------------------------------------------------------------------
# Découpage en répliques et en paragraphes
# --------------------------------------------------------------------------


def speaker_blocks(
    words: list[Word], label: Callable[[Optional[int]], str]
) -> list[Block]:
    """Regroupe les mots consécutifs d'une même personne.

    Le regroupement se fait sur le nom affiché : si l'utilisateur donne le même
    nom à deux personnes, leurs répliques sont fusionnées.
    """
    blocks: list[Block] = []
    for word in words:
        if blocks and label(blocks[-1].speaker) == label(word.speaker):
            blocks[-1].words.append(word)
        else:
            blocks.append(Block(speaker=word.speaker, words=[word]))
    return blocks


def paragraphs(
    words: list[Word], max_chars: int = 600, pause: float = 2.0
) -> list[list[Word]]:
    """Découpe un long texte en paragraphes lisibles."""
    result: list[list[Word]] = []
    current: list[Word] = []
    length = 0
    for word in words:
        if current:
            previous = current[-1]
            long_pause = word.start - previous.end >= pause
            too_long = length >= max_chars and ends_sentence(previous)
            if (long_pause and ends_sentence(previous)) or too_long:
                result.append(current)
                current, length = [], 0
        current.append(word)
        length += len(word.text) + 1
    if current:
        result.append(current)
    return result

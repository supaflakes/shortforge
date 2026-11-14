"""Coupe des blancs et des hésitations (« euh ») dans la vidéo créée.

Les moments de parole viennent de la transcription (le début et la fin de
chaque mot). Un blanc plus long que le réglage choisi est raccourci : on garde
PAD secondes de chaque côté de la parole, pour ne pas couper une syllabe ni
rendre le montage trop sec. Les hésitations (« euh », « hum »…) sont retirées
entièrement.

La page reçoit les passages retirés : elle les montre sur la frise et les
saute pendant la lecture de l'aperçu. FFmpeg ne garde que le reste (video.py),
et les sous-titres sont recalés sur la nouvelle durée (remap_cues).
"""

from __future__ import annotations

import bisect
from dataclasses import replace
from typing import Optional

from .emojis import normalize
from .exporters import Cue

PAD = 0.12  # parole gardée autour de chaque coupe (secondes)
MIN_CUT = 0.08  # un passage plus court n'est pas retiré
SILENCES = (0.0, 0.4, 0.7, 1.0)  # réglages proposés : blancs de plus de … secondes (0 = ne rien couper)
# Hésitations (français et anglais), en minuscules, sans ponctuation.
FILLERS = {
    "euh", "euhh", "euuh", "euuuh", "heu", "heuu", "hum", "humm", "hmm", "hmmm", "mmh", "mmm", "hm",
    "uh", "uhh", "um", "umm", "uhm", "erm", "er", "ehm",
}

Span = tuple[float, float]


def is_filler(text: str) -> bool:
    return normalize(text) in FILLERS


def removed_spans(words, duration: float, silence: float = 0.0, fillers: bool = False) -> list[Span]:
    """Passages retirés (début, fin), en secondes de la vidéo d'origine, dans
    l'ordre et sans chevauchement. `words` : les mots de la transcription
    (start, end, text) ; `silence` : les blancs plus longs que ça sont
    raccourcis (0 : on n'y touche pas) ; `fillers` : retirer les hésitations."""
    words = sorted((w for w in words if w.end > w.start), key=lambda w: w.start)
    speech = [w for w in words if not (fillers and is_filler(w.text))]
    spans: list[Span] = []
    if fillers:
        spans.extend((w.start, w.end) for w in words if is_filler(w.text))
    if silence > 0 and speech:
        edges = [0.0] + [t for w in speech for t in (w.start, w.end)] + [max(duration, speech[-1].end)]
        for k in range(0, len(edges), 2):  # (fin de la parole, début de la suivante)
            gap_start, gap_end = edges[k], edges[k + 1]
            if gap_end - gap_start <= silence:
                continue
            start = gap_start + PAD if k else 0.0  # le début de la vidéo : coupé jusqu'à la parole
            end = gap_end - PAD if k + 2 < len(edges) else gap_end  # la fin aussi
            spans.append((start, end))
    return _merge(spans, duration)


def _merge(spans: list[Span], duration: float) -> list[Span]:
    result: list[Span] = []
    for start, end in sorted(spans):
        start, end = max(0.0, start), min(end, duration) if duration > 0 else end
        if end - start <= 0:
            continue
        if result and start <= result[-1][1] + 1e-6:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return [(round(a, 3), round(b, 3)) for a, b in result if b - a >= MIN_CUT]


MAX_MANUAL = 2000  # passages coupés à la main, au plus


def manual_spans(value, duration: float) -> list[Span]:
    """Passages coupés à la main, envoyés par la page ([[début, fin], …]) :
    remis en ordre, dans la vidéo, sans chevauchement."""
    spans: list[Span] = []
    for item in list(value or [])[:MAX_MANUAL]:
        start, end = item
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (start, end)):
            raise TypeError("passage coupé invalide")
        if start == start and end == end:  # (pas « NaN »)
            spans.append((float(start), float(end)))
    return _merge(spans, duration)


def trim_span(value, duration: float) -> Optional[Span]:
    """Passage gardé (« extrait »), envoyé par la page ([début, fin]) ; None :
    toute la vidéo."""
    if value is None:
        return None
    start, end = value
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or v != v for v in (start, end)):
        raise TypeError("extrait invalide")
    start, end = max(0.0, float(start)), min(float(end), duration)
    if end - start < 0.5 or (start <= 0.01 and end >= duration - 0.01):
        return None
    return round(start, 3), round(end, 3)


def outside(trim: Optional[Span], duration: float) -> list[Span]:
    """Ce qui est en dehors de l'extrait gardé : le début et la fin de la vidéo."""
    if trim is None:
        return []
    return [span for span in ((0.0, trim[0]), (trim[1], duration)) if span[1] - span[0] > 0]


def combine(duration: float, *groups: list[Span]) -> list[Span]:
    """Plusieurs listes de passages retirés réunies en une seule."""
    return _merge([span for group in groups for span in group], duration)


def window(removed: list[Span], start: float, end: float) -> list[Span]:
    """Les passages retirés à l'intérieur de [start, end], en secondes comptées depuis `start`."""
    return _merge([(a - start, b - start) for a, b in removed if b > start and a < end], end - start)


def kept_spans(removed: list[Span], duration: float) -> list[Span]:
    """Les passages gardés : tout ce qui n'est pas retiré, entre 0 et `duration`."""
    kept, position = [], 0.0
    for start, end in removed:
        if start > position:
            kept.append((position, start))
        position = max(position, end)
    if duration > position:
        kept.append((position, duration))
    return kept


def removed_total(removed: list[Span]) -> float:
    return sum(end - start for start, end in removed)


class TimeMap:
    """Temps de la vidéo d'origine → temps de la vidéo créée (passages retirés en moins)."""

    def __init__(self, removed: list[Span]) -> None:
        self.removed = list(removed)
        self.starts = [s for s, _ in self.removed]
        self.before = [0.0]  # durée retirée avant chaque passage
        for start, end in self.removed:
            self.before.append(self.before[-1] + end - start)

    def inside(self, t: float) -> bool:
        k = bisect.bisect_right(self.starts, t) - 1
        return k >= 0 and t < self.removed[k][1]

    def __call__(self, t: float) -> float:
        k = bisect.bisect_right(self.starts, t) - 1
        if k < 0:
            return t
        start, end = self.removed[k]
        if t < end:  # dans un passage retiré : le moment de la coupe
            return start - self.before[k]
        return t - self.before[k + 1]


def remap_cues(cues: list[Cue], removed: list[Span]) -> list[Cue]:
    """Les sous-titres recalés sur la vidéo coupée. Un mot entièrement dans un
    passage retiré (une hésitation) disparaît ; un sous-titre qui n'a plus
    rien à montrer aussi."""
    if not removed:
        return cues
    shift = TimeMap(removed)
    result = []
    for cue in cues:
        words = []
        for w in cue.words:
            if shift.inside((w.start + w.end) / 2) and shift.inside(w.start + 0.01) and shift.inside(w.end - 0.01):
                continue
            words.append(replace(w, start=shift(w.start), end=shift(w.end)))
        if cue.words and not words:
            continue
        start, end = shift(cue.start), shift(cue.end)
        if end - start < 0.05:
            continue
        text = " ".join(w.text for w in words) if cue.words else cue.text
        result.append(replace(cue, start=start, end=end, text=text, words=words))
    return result


def select_expression(kept: list[Span]) -> str:
    """Expression FFmpeg vraie pour les images (ou le son) des passages gardés."""
    return "+".join(f"between(t,{a:.3f},{b - 0.0005:.4f})" for a, b in kept) or "0"


def shift_expression(kept: list[Span]) -> str:
    """Expression FFmpeg du nouvel horodatage (setpts, asetpts) : chaque image
    avance de la durée retirée avant son passage."""
    terms, position = [], 0.0
    for start, end in kept:
        gap = start - position
        if gap > 1e-6:
            terms.append(f"{gap:.4f}*gte(T,{start:.3f})")
        position = end
    return "PTS-(" + "+".join(terms) + ")/TB" if terms else "PTS"

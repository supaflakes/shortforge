"""Meilleurs passages d'une longue vidéo, pour en tirer des vidéos courtes.

Aucune intelligence artificielle ici : des règles simples appliquées au
texte transcrit. Un passage commence au début d'une phrase et finit à la fin
d'une phrase, dure entre MIN_SECONDS et MAX_SECONDS, et reçoit une note :

- son accroche (la première phrase) : une question, un chiffre, « tu » ou
  « vous », un mot fort (« secret », « erreur », « jamais »…) la font monter ;
  un « bonjour » ou un début par « et », « donc », « mais » la font baisser ;
- sa densité : beaucoup de mots à la seconde, peu de longs silences ;
- sa richesse : des chiffres, des noms propres, des mots du lexique ;
- sa durée : autour de IDEAL_SECONDS.

Les passages proposés ne se chevauchent pas ; le mieux noté est donné d'abord.
"""

from __future__ import annotations

import re

from .emojis import normalize
from .thumbnail import GREETINGS, _sentences, _title_text
from .transcript import Word

MIN_SECONDS = 20.0
MAX_SECONDS = 60.0
IDEAL_SECONDS = 40.0
PROPOSALS = 6
MIN_VIDEO_SECONDS = 45.0  # une vidéo plus courte est déjà un passage à elle seule
PAD_BEFORE = 0.15  # marge gardée avant le premier mot et après le dernier (secondes)
PAD_AFTER = 0.3
LONG_GAP = 1.5  # silence compté comme un temps mort
MAX_TITLE = 90

CONNECTORS = set("et mais donc alors car parce puis ensuite ou or and but so because then also or".split())
SECOND_PERSON = set("tu te toi ton ta tes vous votre vos you your".split())
STRONG = set("""
    secret secrets erreur erreurs jamais toujours meilleur meilleure meilleurs pire astuce astuces conseil conseils
    incroyable vérité pourquoi comment attention arrêtez arrête imaginez imagine personne problème solution
    gratuit gratuitement argent facile simple rapide résultat résultats preuve méthode
    never always best worst mistake mistakes tip tips truth why how stop imagine nobody problem solution
    free money easy simple fast result results proof method
""".split())
NUMBER = re.compile(r"\d")


def _key(word: Word) -> str:
    return normalize(word.text)


def hook_score(sentence: list[Word]) -> float:
    """Note de l'accroche : la phrase donne-t-elle envie d'écouter la suite ?"""
    keys = [_key(w) for w in sentence]
    text = " ".join(w.text for w in sentence).strip()
    score = 0.0
    if text.rstrip("»”\"') ").endswith("?"):
        score += 2.0
    elif text.rstrip("»”\"') ").endswith("!"):
        score += 1.0
    if any(NUMBER.search(k) for k in keys):
        score += 1.0
    if any(k in SECOND_PERSON for k in keys):
        score += 0.7
    if any(k in STRONG for k in keys):
        score += 0.8
    if 4 <= len(sentence) <= 16:
        score += 0.5
    first = re.sub(r"\W", "", keys[0]) if keys else ""
    if first in GREETINGS:
        score -= 1.5
    elif first in CONNECTORS:
        score -= 1.0
    return score


def _richness(words: list[Word], lexicon: set[str]) -> float:
    """Chiffres, noms propres et mots du lexique, pour dix secondes de parole."""
    count = 0
    for previous, word in zip([None, *words], words):
        key = _key(word)
        bare = re.sub(r"^\W+", "", word.text)
        starts_sentence = previous is None or previous.text.rstrip("»”\"')").endswith((".", "?", "!", "…"))
        if NUMBER.search(key) or key in lexicon or (not starts_sentence and bare[:1].isupper() and len(key) > 1):
            count += 1
    seconds = max(words[-1].end - words[0].start, 1.0)
    return min(count * 10 / seconds, 3.0)


def _window_score(sentences: list[list[Word]], lexicon: set[str]) -> float:
    words = [w for sentence in sentences for w in sentence]
    seconds = max(words[-1].end - words[0].start, 1.0)
    dead = sum(max(0.0, b.start - a.end - LONG_GAP) for a, b in zip(words, words[1:]))
    score = 2.0 * hook_score(sentences[0])
    score += min(len(words) / seconds / 2.5, 1.2)  # débit de parole
    score += 0.4 * _richness(words, lexicon)
    score -= 3.0 * dead / seconds
    score -= abs(seconds - IDEAL_SECONDS) / IDEAL_SECONDS
    if sentences[-1][-1].text.rstrip("»”\"')").endswith((".", "!", "…")):
        score += 0.5  # se termine sur une phrase finie
    return score


def propose(words: list[Word], duration: float, lexicon: list[str] | None = None, count: int = PROPOSALS,
            min_seconds: float = MIN_SECONDS, max_seconds: float = MAX_SECONDS) -> list[dict]:
    """Passages proposés, le meilleur d'abord : [{"start", "end", "title",
    "score" (de 0 à 100, par rapport au meilleur), "words"}]. Liste vide pour
    une vidéo courte ou sans parole."""
    words = [w for w in words if w.text.strip() and w.end > w.start]
    if duration < MIN_VIDEO_SECONDS or len(words) < 20:
        return []
    known = {normalize(entry) for entry in lexicon or [] if " " not in entry.strip()}
    sentences = _sentences(words)
    candidates: list[tuple[float, int, int]] = []
    for first in range(len(sentences)):
        start = sentences[first][0].start
        best: tuple[float, int, int] | None = None
        for last in range(first, len(sentences)):
            seconds = sentences[last][-1].end - start
            if seconds > max_seconds:
                break
            if seconds < min_seconds:
                continue
            score = _window_score(sentences[first:last + 1], known)
            if best is None or score > best[0]:
                best = (score, first, last)
        if best is not None:
            candidates.append(best)
    candidates.sort(key=lambda item: (-item[0], item[1]))
    chosen: list[tuple[float, int, int]] = []
    for score, first, last in candidates:
        if all(last < a or first > b for _, a, b in chosen):
            chosen.append((score, first, last))
        if len(chosen) >= count:
            break
    if not chosen:
        return []
    top, low = chosen[0][0], min(item[0] for item in chosen)
    spread = max(top - low, 1e-6)
    result = []
    for score, first, last in chosen:
        inside = [w for sentence in sentences[first:last + 1] for w in sentence]
        title = _title_text(sentences[first])
        if len(title) > MAX_TITLE:
            title = title[:MAX_TITLE].rsplit(" ", 1)[0] + "…"
        result.append({
            "start": round(max(0.0, inside[0].start - PAD_BEFORE), 3),
            "end": round(min(duration, inside[-1].end + PAD_AFTER), 3),
            "title": title,
            "score": round(60 + 40 * (score - low) / spread) if len(chosen) > 1 else 100,
            "words": len(inside),
        })
    return result

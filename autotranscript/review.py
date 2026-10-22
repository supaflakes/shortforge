"""Relecture de la transcription : mots à vérifier, corrections et lexique.

Whisper donne à chaque mot une note de confiance, de 0 à 1. Un mot mal entendu,
en particulier un nom propre qu'il ne connaît pas (« Hotuarii » devient
« Hotu Ali »), a souvent une note basse : il est signalé, et l'utilisateur dit
s'il est juste ou le corrige.

Le lexique est la liste des noms et mots rares de l'utilisateur (prénoms,
lieux, marques…). Il est donné à Whisper pendant la transcription, qui les écrit
alors plus souvent correctement. Après coup, les passages qui ressemblent à un
mot du lexique sont signalés, avec ce mot comme correction proposée.
"""

from __future__ import annotations

import dataclasses
import json
import re
import threading
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable, Optional

from .desktop import data_dir
from .exporters import WEAK_ENDINGS, clean_subtitle_text
from .transcript import Transcript, Word, clean_words, ends_sentence, join_words

# Sous cette confiance, un mot est signalé. Le seuil est plus haut pour un nom
# propre : ce sont les mots que Whisper écrit le plus souvent de travers.
LOW_CONFIDENCE = 0.6
NAME_CONFIDENCE = 0.8
# Ressemblance minimum avec un mot du lexique (de 0 à 1 ; « Hotu Ali » et
# « Hotuarii » : 0,8).
LEXICON_SIMILARITY = 0.75
# Un mot du lexique peut être écrit en plusieurs morceaux (« Hotu Ali »).
MAX_PIECES = 4
# Un nom propre peut être écrit en plusieurs mots (« Hotu Ali ») : un mot à
# vérifier englobe les mots voisins qui ressemblent aussi à un nom.
MAX_NAME_WORDS = 4
CONTEXT_WORDS = 6  # mots montrés avant et après un mot à vérifier
MAX_TEXT = 200  # longueur maximum d'une correction

LEXICON_FILE = "lexique.json"
LEXICON_MAX_WORDS = 300
LEXICON_MAX_LENGTH = 60

_EDGES = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


def normalize(text: str) -> str:
    """« Hotu Ali, » → « hotuali » : minuscules, sans accents, lettres et chiffres seulement."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in text if ch.isalnum())


# Petits mots très courants : un mot du lexique n'est jamais cherché dans « de »
# ou « mon » (« mon » ressemble à « Moana »).
COMMON_WORDS = {normalize(w) for words in WEAK_ENDINGS.values() for w in words}


def split_punctuation(text: str) -> tuple[str, str, str]:
    """« « Salut, » → (« « », « Salut », « , ») : ponctuation avant, texte, ponctuation après."""
    match = _EDGES.match(text)
    return match.group(1), match.group(2), match.group(3)


# --------------------------------------------------------------------------
# Lexique (enregistré dans le dossier des données de l'application)
# --------------------------------------------------------------------------


def lexicon_path() -> Path:
    return data_dir() / LEXICON_FILE


def clean_lexicon(entries: Iterable) -> list[str]:
    """Mots du lexique, sans espaces en trop, lignes vides ni doublons."""
    result: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        text = re.sub(r"\s+", " ", str(entry)).strip(" ,;")[:LEXICON_MAX_LENGTH].strip()
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            result.append(text)
    return result[:LEXICON_MAX_WORDS]


def load_lexicon() -> list[str]:
    try:
        data = json.loads(lexicon_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return clean_lexicon(data.get("mots", []) if isinstance(data, dict) else [])


def save_lexicon(entries: Iterable) -> list[str]:
    words = clean_lexicon(entries)
    path = lexicon_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"mots": words}, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)
    return words


def add_to_lexicon(text: str) -> list[str]:
    """Ajoute un mot (sans sa ponctuation) en tête du lexique."""
    word = split_punctuation(text.strip())[1]
    lexicon = load_lexicon()
    if not word or word.casefold() in {w.casefold() for w in lexicon}:
        return lexicon
    return save_lexicon([word, *lexicon])


def hotwords(lexicon: list[str]) -> str:
    """Le lexique tel qu'il est donné à Whisper (« Hotuarii, Papeete, Fare Ute »)."""
    return ", ".join(lexicon)


class _LexiconMatcher:
    """Cherche le mot du lexique qui ressemble le plus à un texte."""

    def __init__(self, lexicon: list[str]) -> None:
        self.by_length: dict[int, list] = defaultdict(list)
        for entry in lexicon:
            key = normalize(entry)
            if len(key) >= 3:
                matcher = SequenceMatcher(None, autojunk=False)
                matcher.set_seq2(key)
                self.by_length[len(key)].append((key, matcher, entry))
        self.longest = max(self.by_length, default=0)
        self.cache: dict[str, Optional[tuple[float, str]]] = {}

    def best(self, text: str) -> Optional[tuple[float, str]]:
        """(ressemblance, mot du lexique) pour un texte déjà normalisé, ou None."""
        if text in self.cache:
            return self.cache[text]
        found = None
        size = len(text)
        for length in range(max(3, size - size // 3 - 1), size + size // 3 + 2):
            for key, matcher, entry in self.by_length.get(length, ()):
                if abs(size - length) > max(1, length // 4):
                    continue  # longueurs trop différentes
                if text == key:
                    score = 1.0
                else:
                    matcher.set_seq1(text)
                    if (matcher.real_quick_ratio() < LEXICON_SIMILARITY
                            or matcher.quick_ratio() < LEXICON_SIMILARITY):
                        continue
                    score = matcher.ratio()
                if score >= LEXICON_SIMILARITY and (found is None or score > found[0]):
                    found = (score, entry)
        self.cache[text] = found
        return found


_matcher_lock = threading.Lock()
_matcher: tuple[tuple[str, ...], Optional[_LexiconMatcher]] = ((), None)


def _lexicon_matcher(lexicon: list[str]) -> _LexiconMatcher:
    """Le même tant que le lexique ne change pas : ses résultats sont gardés."""
    global _matcher
    key = tuple(lexicon)
    if _matcher[1] is None or _matcher[0] != key:
        _matcher = (key, _LexiconMatcher(lexicon))
    return _matcher[1]


def _lexicon_matches(words: list[Word], keys: list[str], lexicon: list[str]) -> list[tuple]:
    """Passages qui ressemblent à un mot du lexique : (ressemblance, début, fin, mot)."""
    found = []
    with _matcher_lock:
        matcher = _lexicon_matcher(lexicon)
        if not matcher.longest:
            return found
        for first in range(len(words)):
            text = ""
            for last in range(first + 1, min(first + MAX_PIECES, len(words)) + 1):
                if not keys[last - 1]:
                    break
                text += keys[last - 1]
                if len(text) > matcher.longest * 4 // 3 + 2:
                    break
                best = matcher.best(text) if len(text) >= 3 else None
                if best and _edges_allowed(keys[first], keys[last - 1], best[1]):
                    found.append((best[0], first, last, best[1]))
    return found


def _edges_allowed(first_key: str, last_key: str, entry: str) -> bool:
    """Un passage ne commence ni ne finit par un petit mot courant (« à Papeté »),
    sauf si le mot du lexique commence ou finit lui aussi par ce mot."""
    parts = [normalize(p) for p in entry.split()] or [""]
    if first_key in COMMON_WORDS and first_key != parts[0]:
        return False
    return not (last_key in COMMON_WORDS and last_key != parts[-1])


# --------------------------------------------------------------------------
# Mots à vérifier
# --------------------------------------------------------------------------


@dataclass
class Doubt:
    first: int  # premier mot (position dans la liste des mots)
    last: int  # position après le dernier mot
    reason: str  # "lexique", "repetition", "nom" ou "incertain"
    suggestion: str  # texte proposé (le texte actuel s'il n'y a pas de proposition)


def _looks_like_name(words: list[Word], i: int) -> bool:
    """Majuscule au milieu d'une phrase : sans doute un nom propre."""
    core = split_punctuation(words[i].text)[1]
    if not core[:1].isupper() or i == 0:
        return False
    previous = words[i - 1]
    return not ends_sentence(previous) and previous.segment == words[i].segment


def find_doubts(words: list[Word], lexicon: list[str]) -> list[Doubt]:
    """Passages à faire vérifier, dans l'ordre du texte, sans chevauchement.

    Par ordre de priorité : ressemblance avec un mot du lexique, mot répété
    (« le le »), mot dont Whisper n'est pas sûr. Les mots déjà vérifiés par
    l'utilisateur, et ceux écrits exactement comme dans le lexique, ne sont
    jamais signalés.
    """
    keys = [normalize(w.text) for w in words]
    taken = [w.checked for w in words]
    doubts: list[Doubt] = []

    def add(first: int, last: int, reason: str, suggestion: str) -> None:
        if any(taken[first:last]):
            return
        taken[first:last] = [True] * (last - first)
        doubts.append(Doubt(first, last, reason, suggestion))

    # 1. Ressemblance avec un mot du lexique (la plus forte d'abord).
    for score, first, last, entry in sorted(_lexicon_matches(words, keys, lexicon),
                                             key=lambda m: (-m[0], m[1])):
        prefix, core, suffix = split_punctuation(join_words(words[first:last]))
        if core == entry:  # déjà bien écrit : rien à vérifier
            if not any(taken[first:last]):
                taken[first:last] = [True] * (last - first)
        else:
            add(first, last, "lexique", prefix + entry + suffix)

    # 2. Mot répété juste après lui-même (« le le », « merci merci merci »).
    i = 1
    while i < len(words):
        end = i
        while (end < len(words) and keys[end] and keys[end] == keys[end - 1]
               and words[end].speaker == words[end - 1].speaker
               and not split_punctuation(words[end - 1].text)[2]):  # « Non, non » est voulu
            end += 1
        if end > i:
            first = i - 1
            prefix = split_punctuation(words[first].text)[0]
            _, core, suffix = split_punctuation(words[end - 1].text)
            add(first, end, "repetition", prefix + core + suffix)
            i = end
        i += 1

    # 3. Mots dont Whisper n'est pas sûr. Les mots voisins douteux, ou qui font
    # partie du même nom propre, sont regroupés (« Hotu Ali » se corrige d'un coup).
    def doubtful(k: int) -> bool:
        limit = NAME_CONFIDENCE if _looks_like_name(words, k) else LOW_CONFIDENCE
        return bool(keys[k]) and not taken[k] and words[k].probability < limit

    def joins(k: int, name: bool) -> bool:
        """Le mot k prolonge le passage qui finit au mot k - 1."""
        if taken[k] or not keys[k] or ends_sentence(words[k - 1]):
            return False
        if words[k].speaker != words[k - 1].speaker:
            return False
        return doubtful(k) or (name and _looks_like_name(words, k))

    i = 0
    while i < len(words):
        if not doubtful(i):
            i += 1
            continue
        first, last = i, i + 1
        name = _looks_like_name(words, i)
        while last < len(words) and last - first < MAX_NAME_WORDS and joins(last, name):
            name = name or _looks_like_name(words, last)
            last += 1
        # Début du nom, que Whisper a bien entendu (« Hotu » dans « Hotu Ali »).
        while (name and first > 0 and last - first < MAX_NAME_WORDS and not taken[first - 1]
               and _looks_like_name(words, first - 1)
               and words[first - 1].speaker == words[first].speaker):
            first -= 1
        add(first, last, "nom" if name else "incertain", join_words(words[first:last]))
        i = last

    doubts.sort(key=lambda d: d.first)
    return doubts


def _occurrences(words: list[Word], keys: list[str], first: int, last: int,
                 positions: Optional[dict[str, list[int]]] = None) -> list[int]:
    """Débuts des passages identiques à words[first:last] (aux majuscules,
    accents et ponctuation près), sans chevauchement, hors mots déjà vérifiés.
    Le passage lui-même en fait toujours partie."""
    target = keys[first:last]
    size = last - first
    candidates = positions[target[0]] if positions is not None else range(len(words) - size + 1)
    found: list[int] = []
    for p in candidates:
        if p != first:
            if p < first + size and p + size > first:
                continue  # chevauche le passage lui-même
            if keys[p:p + size] != target or any(w.checked for w in words[p:p + size]):
                continue
        if found and p < found[-1] + size:
            continue  # chevauche le passage précédent
        found.append(p)
    return found


def describe(words: list[Word], lexicon: list[str]) -> list[dict]:
    """Les mots à vérifier, tels qu'envoyés à la page."""
    doubts = find_doubts(words, lexicon)
    keys = [normalize(w.text) for w in words]
    positions: dict[str, list[int]] = defaultdict(list)
    for i, key in enumerate(keys):
        positions[key].append(i)
    result = []
    for doubt in doubts:
        part = words[doubt.first:doubt.last]
        result.append({
            "ids": [w.id for w in part],
            "text": join_words(part),
            "start": round(part[0].start, 3),
            "end": round(part[-1].end, 3),
            "reason": doubt.reason,
            "suggestion": doubt.suggestion,
            "count": len(_occurrences(words, keys, doubt.first, doubt.last, positions)),
            "before": join_words(words[max(0, doubt.first - CONTEXT_WORDS):doubt.first]),
            "after": join_words(words[doubt.last:doubt.last + CONTEXT_WORDS]),
        })
    return result


# --------------------------------------------------------------------------
# Recherche dans le texte
# --------------------------------------------------------------------------

SEARCH_CONTEXT = 5  # mots montrés avant et après un passage trouvé
SEARCH_LIMIT = 200


def search(words: list[Word], query: str, limit: int = SEARCH_LIMIT) -> list[dict]:
    """Passages qui correspondent à `query` (majuscules, accents et ponctuation
    ignorés), dans l'ordre du texte.

    Un seul mot cherché est trouvé aussi à l'intérieur d'un mot (« papeet »
    trouve « Papeete »). Plusieurs mots doivent se suivre ; le dernier peut être
    incomplet (« fare u » trouve « Fare Ute »).
    """
    wanted = [normalize(t) for t in query.split()]
    wanted = [t for t in wanted if t]
    if not wanted:
        return []
    keys = [normalize(w.text) for w in words]
    size = len(wanted)
    found: list[dict] = []
    for first in range(len(words) - size + 1):
        if size == 1:
            ok = wanted[0] in keys[first]
        else:
            ok = all(keys[first + k] == wanted[k] for k in range(size - 1)) and \
                keys[first + size - 1].startswith(wanted[-1])
        if not ok:
            continue
        last = first + size
        found.append({
            "ids": [w.id for w in words[first:last]],
            "start": round(words[first].start, 3),
            "end": round(words[last - 1].end, 3),
            "before": join_words(words[max(0, first - SEARCH_CONTEXT):first]),
            "text": join_words(words[first:last]),
            "after": join_words(words[last:last + SEARCH_CONTEXT]),
        })
        if len(found) >= limit:
            break
    return found


# --------------------------------------------------------------------------
# Corrections
# --------------------------------------------------------------------------



class PassageChanged(ValueError):
    """Les mots demandés n'existent plus (corrigés entre-temps)."""


@dataclass
class Change:
    """Un passage du texte remplacé par un autre (pour la page, et pour annuler)."""

    before: list[Word]  # copies des mots d'avant
    after: list[Word]  # les mots qui les remplacent (les mêmes objets, modifiés sur place, si le nombre n'a pas changé)
    anchor: Optional[int]  # numéro du mot juste avant le passage (None : début du texte)

    @property
    def ids(self) -> list[int]:
        return [w.id for w in self.before]


def locate(words: list[Word], ids: list[int]) -> tuple[int, int]:
    """Position (début, fin) des mots `ids`, qui doivent se suivre dans le texte."""
    index = {w.id: i for i, w in enumerate(words)}
    try:
        positions = [index[i] for i in ids]
    except KeyError:
        raise PassageChanged("Ce passage a changé entre-temps.") from None
    if not positions or positions != list(range(positions[0], positions[0] + len(positions))):
        raise PassageChanged("Ce passage a changé entre-temps.")
    return positions[0], positions[-1] + 1


def _new_words(old: list[Word], text: str) -> list[Word]:
    """Mots qui remplacent `old`, répartis sur la même durée selon leur longueur."""
    tokens = text.split()
    if not tokens:
        return []
    start, end = old[0].start, max(old[-1].end, old[0].start)
    total = sum(len(t) + 1 for t in tokens)
    raw, t = [], start
    for token in tokens:
        step = (end - start) * (len(token) + 1) / total
        raw.append((t, t + step, " " + token, old[0].segment))
        t += step
    words = clean_words(raw)  # « Hotuarii ? » : le « ? » reste collé au mot
    for word in words:
        word.speaker = old[0].speaker
        word.checked = True
    return words


def fix(transcript: Transcript, ids: list[int], text: str,
        everywhere: bool = False) -> list[Change]:
    """Remplace les mots `ids` par `text` (vide : les supprime).

    Avec `everywhere`, les mêmes mots sont aussi remplacés partout ailleurs
    (sauf là où l'utilisateur les a déjà vérifiés), chacun en gardant sa propre
    ponctuation : corriger « Hotu Ali, » en « Hotuarii, » change aussi
    « Hotu Ali. » en « Hotuarii. ».

    Renvoie les changements, dans l'ordre du texte.
    """
    words = transcript.words
    first, last = locate(words, ids)
    text = re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]
    prefix, _, suffix = split_punctuation(join_words(words[first:last]))
    new_core = None  # le texte sans la ponctuation du passage d'origine
    if len(text) >= len(prefix) + len(suffix) and text.startswith(prefix) and text.endswith(suffix):
        new_core = text[len(prefix):len(text) - len(suffix)].strip()

    starts = [first]
    if everywhere:
        keys = [normalize(w.text) for w in words]
        starts = _occurrences(words, keys, first, last)
    size = last - first
    changes = []
    for p in reversed(starts):  # de la fin vers le début : les positions restent justes
        old = words[p:p + size]
        if p == first or new_core is None:
            replacement = text
        elif not new_core:
            replacement = ""
        else:
            own_prefix, _, own_suffix = split_punctuation(join_words(old))
            replacement = own_prefix + new_core + own_suffix
        new = _new_words(old, replacement)
        transcript.number_words(new)
        anchor = words[p - 1].id if p > 0 else None
        words[p:p + size] = new
        changes.append(Change([dataclasses.replace(w) for w in old], new, anchor))
    return changes[::-1]


def check(transcript: Transcript, ids: list[int], everywhere: bool = False) -> None:
    """Marque des mots comme justes (vérifiés par l'utilisateur).

    Avec `everywhere`, les mots `ids` doivent se suivre : les mêmes mots sont
    aussi marqués partout ailleurs.
    """
    words = transcript.words
    wanted = set(ids)
    if everywhere:
        first, last = locate(words, ids)
        keys = [normalize(w.text) for w in words]
        for p in _occurrences(words, keys, first, last):
            wanted.update(w.id for w in words[p:p + last - first])
    for word in words:
        if word.id in wanted:
            word.checked = True


# --------------------------------------------------------------------------
# Sous-titre corrigé à la main : la correction est reportée dans le texte
# --------------------------------------------------------------------------


def _has_edge_punctuation(text: str) -> bool:
    prefix, _, suffix = split_punctuation(text)
    return bool(prefix or suffix)


def edit(transcript: Transcript, ids: list[int], text: str,
         no_punctuation: bool = False) -> list[Change]:
    """Remplace le texte des mots `ids` (qui se suivent) par `text`, tel que
    l'utilisateur l'a tapé dans un sous-titre.

    Mot pour mot si le nombre de mots est le même : seuls les mots changés
    sont modifiés, et ils gardent leur numéro, leur horaire et leur personne.
    Sinon, tout le passage est remplacé (comme `fix`).

    `no_punctuation` : les sous-titres étaient affichés sans ponctuation. La
    ponctuation du texte d'origine est alors gardée autour des mots corrigés
    (« monde. » corrigé en « Monde » donne « Monde. »), sauf si l'utilisateur
    en a tapé une lui-même.

    Renvoie le changement (un seul), avec une copie des mots d'avant pour
    pouvoir annuler.
    """
    words = transcript.words
    index = {w.id: i for i, w in enumerate(words)}
    try:
        positions = [index[i] for i in ids]
    except KeyError:
        raise PassageChanged("Ce passage a changé entre-temps.") from None
    if not positions:
        raise PassageChanged("Ce passage a changé entre-temps.")
    old = [words[p] for p in positions]
    before = [dataclasses.replace(w) for w in old]
    anchor = words[positions[0] - 1].id if positions[0] > 0 else None
    tokens = re.sub(r"\s+", " ", text).strip()[:MAX_TEXT].split()

    if len(tokens) == len(old):
        # Mot pour mot : les mots n'ont même pas besoin de se suivre dans le
        # texte (sous-titres fusionnés après une suppression).
        for word, token in zip(old, tokens):
            if token != clean_subtitle_text(word.text, False, no_punctuation):
                if no_punctuation and not _has_edge_punctuation(token):
                    prefix, _, suffix = split_punctuation(word.text)
                    token = prefix + token + suffix
                word.text = token
            word.checked = True  # l'utilisateur a relu ce sous-titre
        return [Change(before, list(old), anchor)]

    first, last = positions[0], positions[-1] + 1
    if positions != list(range(first, last)):
        raise PassageChanged(
            "Les mots de ce sous-titre ne se suivent pas dans le texte (sous-titres fusionnés après "
            "une suppression) : la correction reste dans les sous-titres, mais n'est pas reportée "
            "dans le texte exporté."
        )
    replacement = " ".join(tokens)
    if no_punctuation and replacement and not _has_edge_punctuation(replacement):
        prefix, _, suffix = split_punctuation(join_words(old))
        replacement = prefix + replacement + suffix
    new = _new_words(old, replacement)
    transcript.number_words(new)
    words[first:last] = new
    return [Change(before, new, anchor)]


def word_record(word: Word) -> dict:
    """Un mot complet, tel qu'il est gardé par la page pour annuler ou rétablir."""
    return {
        "id": word.id, "start": round(word.start, 3), "end": round(word.end, 3), "text": word.text,
        "segment": word.segment, "speaker": word.speaker, "probability": round(word.probability, 3),
        "checked": word.checked,
    }


def word_from_record(data: dict) -> Word:
    text = re.sub(r"\s+", " ", str(data.get("text", ""))).strip()[:MAX_TEXT]
    word_id = data.get("id")
    if not text or not isinstance(word_id, int) or isinstance(word_id, bool) or word_id < 0:
        raise ValueError("mot invalide")
    speaker = data.get("speaker")
    start = float(data.get("start", 0.0))
    return Word(
        start=start, end=max(float(data.get("end", start)), start), text=text,
        segment=int(data.get("segment", 0)),
        speaker=None if speaker is None else int(speaker),
        probability=min(1.0, max(0.0, float(data.get("probability", 1.0)))),
        checked=bool(data.get("checked", True)), id=word_id,
    )


def restore(transcript: Transcript, ids: list[int], records: list[dict],
            after: Optional[int] = None) -> list[Word]:
    """Remet des mots tels qu'ils étaient (annuler ou rétablir une correction) :
    les mots `ids`, qui se suivent, sont remplacés par `records` (mots complets,
    avec leur numéro d'origine). Si `ids` est vide, les mots sont insérés après
    le mot `after` (ou au début du texte si `after` est None).
    """
    words = transcript.words
    new = [word_from_record(r) for r in records]
    if ids and len(new) == len(ids) and all(w.id == i for w, i in zip(new, ids)):
        # Mot pour mot (mêmes numéros) : chaque mot est remis à sa place, même
        # si les mots ne se suivent pas dans le texte.
        index = {w.id: i for i, w in enumerate(words)}
        try:
            positions = [index[i] for i in ids]
        except KeyError:
            raise PassageChanged("Ce passage a changé entre-temps.") from None
        for position, word in zip(positions, new):
            words[position] = word
        return new
    if ids:
        first, last = locate(words, ids)
    else:
        index = {w.id: i for i, w in enumerate(words)}
        if after is not None and after not in index:
            raise PassageChanged("Ce passage a changé entre-temps.")
        first = last = 0 if after is None else index[after] + 1
    kept = {w.id for i, w in enumerate(words) if not first <= i < last}
    new_ids = [w.id for w in new]
    if len(set(new_ids)) != len(new_ids) or any(i in kept for i in new_ids):
        raise PassageChanged("Ce passage a changé entre-temps.")
    words[first:last] = new
    transcript.next_id = max(transcript.next_id, *(w.id + 1 for w in new), 0)
    return new

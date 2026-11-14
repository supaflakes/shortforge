"""Texte de publication proposé : titres, description et mots-dièse
(hashtags), tirés de ce qui est dit dans la vidéo.

Des règles simples, sans intelligence artificielle : les titres sont les
phrases les plus accrocheuses (thumbnail.title_suggestions), la description
reprend les premières phrases, et les mots-dièse sont les mots importants
les plus répétés (noms propres, mots du lexique, mots longs), sans les mots
courants. Ce sont des points de départ, à retoucher.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .emojis import ELISION, normalize
from .thumbnail import GREETINGS, _sentences, title_suggestions
from .transcript import Word

TITLES = 5
MAX_DESCRIPTION = 220
HASHTAGS = 6
MIN_LETTERS = 4
GREETING_WORDS = 12  # une première phrase de salutation plus courte que ça est sautée dans la description
# Mots courants (français et anglais), jamais proposés comme mots-dièse.
STOP_WORDS = set("""
    alors après assez aucun aussi autre autres avant avec avoir beaucoup bien bon cela celle celui cette
    chaque chez chose choses comme comment dans depuis donc dont elle elles encore enfin entre est
    était être fait faire faut font hein juste leur leurs lors mais même mêmes moins mon mes notre nos nous
    oui non par parce pas peu peut peux plus pour pourquoi quand que quel quelle quelles quels qui quoi
    sans ses son sont sous sur tous tout toute toutes très trop une vers voilà votre vos vous vraiment
    déjà jamais toujours ici ça cest ceux aux des les eux ils été avait avez avons ont suis sera
    aller vais vas vont dire dit dis voir vois veux veut vouloir pouvoir savoir sais sait
    genre truc trucs gens fois temps coup petit petite grand grande
    about after again also because been before being both could does doing down each every from going
    gonna have having here into just know like make more most much need only other over really right
    said same should some such than that their them then there these they thing things think this those
    through very want were what when where which while will with would your yeah okay well
""".split())


def _letters(text: str) -> str:
    return re.sub(r"[^\w]", "", text)


def hashtag(text: str) -> str:
    """« Marie-Claire » → « #marieclaire » : en minuscules, sans espace ni ponctuation."""
    return "#" + _letters(unicodedata.normalize("NFC", text.lower()))


def hashtags(words: list[Word], lexicon: list[str] | None = None, limit: int = HASHTAGS) -> list[str]:
    known = {normalize(entry) for entry in lexicon or [] if " " not in entry.strip()}
    counts: Counter[str] = Counter()
    weights: dict[str, float] = {}
    sentence_start = True
    for word in words:
        key = ELISION.sub("", normalize(word.text))
        bare = re.sub(r"^\W+", "", word.text)
        proper = not sentence_start and bare[:1].isupper()
        sentence_start = word.text.rstrip("»”\"')").endswith((".", "?", "!", "…"))
        letters = _letters(key)
        if len(letters) < MIN_LETTERS or key in STOP_WORDS or letters.isdigit():
            continue
        counts[key] += 1
        weight = 3.0 if key in known else 2.0 if proper else 1.0 + min(len(letters), 10) / 20
        weights[key] = max(weights.get(key, 0.0), weight)
    scored = sorted(counts, key=lambda k: (-(counts[k] * weights[k]), k))
    # Un mot dit une seule fois n'est gardé que si c'est un nom propre ou un mot du lexique.
    kept = [k for k in scored if counts[k] >= 2 or weights[k] >= 2.0]
    tags: list[str] = []
    for key in kept:
        tag = hashtag(key)
        if len(tag) > 2 and tag not in tags:
            tags.append(tag)
        if len(tags) >= limit:
            break
    return tags


def description(words: list[Word], limit: int = MAX_DESCRIPTION) -> str:
    """Les premières phrases de la vidéo (sans le « bonjour »), en `limit` caractères au plus."""
    parts: list[str] = []
    for sentence in _sentences(words):
        if not parts and re.sub(r"\W", "", sentence[0].text.casefold()) in GREETINGS and len(sentence) <= GREETING_WORDS:
            continue
        text = re.sub(r"\s+", " ", " ".join(w.text for w in sentence)).strip()
        if not text:
            continue
        if parts and len(" ".join(parts)) + 1 + len(text) > limit:
            break
        parts.append(text)
        if len(" ".join(parts)) >= limit * 0.6:
            break
    result = " ".join(parts)
    if len(result) > limit:
        result = result[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return result[:1].upper() + result[1:]


def suggest(words: list[Word], lexicon: list[str] | None = None) -> dict:
    """Titres, description et mots-dièse proposés pour publier la vidéo."""
    words = [w for w in words if w.text.strip()]
    return {
        "titles": title_suggestions(words, limit=TITLES),
        "description": description(words),
        "hashtags": hashtags(words, lexicon),
    }

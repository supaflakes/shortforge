"""Nouvelle version disponible ?

Au lancement, l'application demande à GitHub le numéro de la dernière version
publiée (une seule question, sans rien envoyer d'autre que le nom du
programme) et le compare au sien. Sans connexion, ou si GitHub ne répond pas
vite, rien n'est affiché : la vérification ne gêne jamais le travail.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.request
from typing import Optional

from . import __version__

RELEASES_URL = "https://api.github.com/repos/supaflakes/shortforge/releases/latest"
RELEASES_PAGE = "https://github.com/supaflakes/shortforge/releases/latest"
TIMEOUT = 5.0

_lock = threading.Lock()
_answer: Optional[dict] = None  # réponse gardée jusqu'à la fermeture de l'application


def parse(version: str) -> tuple[int, ...]:
    """« v4.2.0 » → (4, 2, 0) ; () si ce n'est pas un numéro de version."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(version).strip())
    return tuple(int(part) for part in match.group(1).split(".")) if match else ()


def newer(latest: str, current: str = __version__) -> bool:
    a, b = parse(latest), parse(current)
    if not a or not b:
        return False
    size = max(len(a), len(b))
    return a + (0,) * (size - len(a)) > b + (0,) * (size - len(b))


def _fetch() -> dict:
    from .models import _ssl_context

    request = urllib.request.Request(RELEASES_URL, headers={
        "User-Agent": "shortforge", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT, context=_ssl_context()) as response:
        return json.loads(response.read(200_000).decode("utf-8"))


def check() -> dict:
    """{"current", "latest", "available", "url"} ; `available` est faux si la
    dernière version n'a pas pu être connue."""
    global _answer
    with _lock:
        if _answer is None:
            latest, url = "", RELEASES_PAGE
            try:
                data = _fetch()
                latest = str(data.get("tag_name", "")).lstrip("v")
                page = str(data.get("html_url", ""))
                if page.startswith("https://github.com/"):
                    url = page
            except Exception:  # pas de connexion, dépôt introuvable, réponse inattendue…
                latest = ""
            _answer = {"current": __version__, "latest": latest if parse(latest) else "",
                       "available": newer(latest), "url": url}
        return dict(_answer)

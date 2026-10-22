"""Nouvelle version d'Auto Transcript : la dernière version publiée sur GitHub.

L'accueil le signale par un bandeau (réglage « Chercher les nouvelles
versions »). Seule la page publique des versions est consultée : rien n'est
envoyé, à part la demande elle-même.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Optional

from . import __version__, models

REPO = "supaflakes/auto-transcript"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
CHECK_EVERY = 12 * 3600  # l'application peut rester ouverte longtemps

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "result": None}


def parse_version(text: str) -> Optional[tuple[int, ...]]:
    """« v2.9.0 » ou « 2.9.0 » → (2, 9, 0) ; None si ce n'est pas un numéro de version."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", (text or "").strip())
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def latest_release() -> dict:
    """La dernière version publiée (sans les versions d'essai) : numéro et page."""
    with models._open(LATEST_URL, {"Accept": "application/vnd.github+json"}) as response:
        data = json.load(response)
    version = str(data.get("tag_name") or "").strip()
    url = str(data.get("html_url") or "")
    if not url.startswith(f"https://github.com/{REPO}/"):
        url = RELEASES_PAGE
    return {"version": version.lstrip("v"), "url": url}


def compare(current: str, latest: dict) -> dict:
    newer = parse_version(latest.get("version", ""))
    mine = parse_version(current)
    available = bool(newer and mine and newer > mine)
    return {"available": available, "current": current, "version": latest.get("version", ""),
            "url": latest.get("url") or RELEASES_PAGE}


def check(current: str = __version__) -> dict:
    """Une nouvelle version est-elle disponible ? Sans Internet (ou si GitHub
    ne répond pas), la réponse est simplement « non » : rien ne s'affiche."""
    with _lock:
        if _cache["result"] is not None and time.monotonic() - _cache["at"] < CHECK_EVERY:
            return _cache["result"]
        checked_at = time.monotonic()
        try:
            result = compare(current, latest_release())
        except Exception as exc:  # pas d'Internet, GitHub indisponible, réponse inattendue…
            print(f"Recherche d'une nouvelle version impossible : {exc}")
            result = {"available": False, "current": current, "version": "", "url": RELEASES_PAGE,
                      "failed": True}
            checked_at -= CHECK_EVERY - 3600  # nouvel essai dans une heure
        _cache.update(at=checked_at, result=result)
        return result

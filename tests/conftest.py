"""Réglages communs aux tests : rien n'est écrit dans les vraies données de l'utilisateur."""

import pytest

from autotranscript import history, i18n, montage, review, subtitles, thumbnail, updates


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "donnees"
    folder.mkdir()
    monkeypatch.setattr(history, "history_dir", lambda: folder)
    monkeypatch.setattr(review, "lexicon_path", lambda: folder / "lexique.json")
    monkeypatch.setattr(i18n, "settings_path", lambda: folder / "langue.txt")
    monkeypatch.setattr(thumbnail, "styles_path", lambda: folder / "styles-miniature.json")
    monkeypatch.setattr(subtitles, "styles_path", lambda: folder / "styles-sous-titres.json")
    monkeypatch.setattr(montage, "assets_dir", lambda: folder / "montage")
    # Pas d'appel à Internet pendant les tests : aucune nouvelle version n'est annoncée.
    monkeypatch.setattr(updates, "_answer", {"current": "0", "latest": "", "available": False, "url": ""})
    monkeypatch.setattr(i18n, "_current", None)
    return folder

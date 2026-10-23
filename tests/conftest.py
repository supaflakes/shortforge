"""Réglages communs aux tests : rien n'est écrit dans les vraies données de l'utilisateur."""

import pytest

from autotranscript import history, i18n, music_generation, music_library, review, thumbnail


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "donnees"
    folder.mkdir()
    monkeypatch.setattr(history, "history_dir", lambda: folder)
    monkeypatch.setattr(review, "lexicon_path", lambda: folder / "lexique.json")
    monkeypatch.setattr(i18n, "settings_path", lambda: folder / "langue.txt")
    monkeypatch.setattr(thumbnail, "styles_path", lambda: folder / "styles-miniature.json")
    monkeypatch.setattr(i18n, "_current", None)
    tracks = folder / "Musique"
    tracks.mkdir()
    monkeypatch.setattr(music_library, "library_dir", lambda: tracks)
    monkeypatch.setattr(music_library, "index_path", lambda: folder / "musique.json")
    monkeypatch.setattr(music_library, "data_dir", lambda: folder)
    monkeypatch.setattr(music_generation, "data_dir", lambda: folder)
    return folder

"""Réglages communs aux tests : rien n'est écrit dans les vraies données de l'utilisateur."""

import pytest

from autotranscript import history, review


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "donnees"
    folder.mkdir()
    monkeypatch.setattr(history, "history_dir", lambda: folder)
    monkeypatch.setattr(review, "lexicon_path", lambda: folder / "lexique.json")
    return folder

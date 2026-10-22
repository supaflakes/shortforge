"""Nouvelle version publiée sur GitHub."""

import pytest

from autotranscript import updates


def test_parse_version():
    assert updates.parse_version("v2.10.1") == (2, 10, 1)
    assert updates.parse_version("2.9") == (2, 9, 0)
    assert updates.parse_version("v3.0.0-beta") is None and updates.parse_version("") is None


@pytest.mark.parametrize("latest, available", [("2.9.0", True), ("2.10.0", True), ("2.8.0", False), ("2.7.9", False),
                                               ("n'importe quoi", False)])
def test_compare(latest, available):
    result = updates.compare("2.8.0", {"version": latest, "url": "https://github.com/x"})
    assert result["available"] is available and result["version"] == latest


def test_check_without_internet_says_nothing(monkeypatch):
    def offline():
        raise OSError("pas de réseau")

    monkeypatch.setattr(updates, "latest_release", offline)
    monkeypatch.setattr(updates, "_cache", {"at": 0.0, "result": None})
    result = updates.check("2.8.0")
    assert result["available"] is False and result["failed"] is True
    # Nouvel essai dans une heure seulement, pas à chaque ouverture de l'accueil.
    monkeypatch.setattr(updates, "latest_release", lambda: {"version": "9.0.0", "url": updates.RELEASES_PAGE})
    assert updates.check("2.8.0")["available"] is False


def test_release_page_stays_on_the_project(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, *args):
            return b'{"tag_name": "v2.9.0", "html_url": "https://exemple.com/piege"}'

    monkeypatch.setattr(updates.models, "_open", lambda url, headers=None: Response())
    assert updates.latest_release() == {"version": "2.9.0", "url": updates.RELEASES_PAGE}

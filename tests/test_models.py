"""Téléchargement des modèles : un fichier incomplet n'est jamais installé."""

import io
import threading
import urllib.error

import pytest

from autotranscript import models

CONTENT = b"0123456789"


class FakeResponse(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


def fake_server(monkeypatch, cut_after=None):
    """Serveur qui envoie CONTENT (en coupant la connexion après `cut_after`
    octets, sans erreur, comme le fait parfois une connexion qui saute)."""
    requests = []

    def open_url(url, headers=None):
        requests.append(headers)
        offset = int(headers["Range"][6:-1]) if headers else 0
        if offset >= len(CONTENT):
            raise urllib.error.HTTPError(url, 416, "Range Not Satisfiable", {}, None)
        sent = CONTENT[offset:cut_after] if cut_after and offset < cut_after else CONTENT[offset:]
        if offset:
            return FakeResponse(sent, 206, {"Content-Range": f"bytes {offset}-{len(CONTENT) - 1}/{len(CONTENT)}"})
        return FakeResponse(sent, 200, {"Content-Length": str(len(CONTENT))})

    monkeypatch.setattr(models, "_open", open_url)
    return requests


def download(dest, size=None):
    counted = []
    models._download_file("https://exemple/modele.bin", dest, counted.append, threading.Event(), size=size)
    return sum(counted)


def test_cut_download_is_refused_then_resumed(tmp_path, monkeypatch):
    dest = tmp_path / "model.bin"
    fake_server(monkeypatch, cut_after=6)
    with pytest.raises(models.DownloadError, match="interrompu"):
        download(dest)
    assert not dest.exists()
    assert (tmp_path / "model.bin.part").read_bytes() == CONTENT[:6]  # gardé pour reprendre

    requests = fake_server(monkeypatch)
    assert download(dest) == len(CONTENT)
    assert requests == [{"Range": "bytes=6-"}]  # reprise là où il s'était arrêté
    assert dest.read_bytes() == CONTENT
    assert not (tmp_path / "model.bin.part").exists()


def test_complete_part_file_is_accepted_when_nothing_is_left(tmp_path, monkeypatch):
    dest = tmp_path / "model.bin"
    (tmp_path / "model.bin.part").write_bytes(CONTENT)  # fini juste avant un plantage
    fake_server(monkeypatch)
    assert download(dest, size=len(CONTENT)) == len(CONTENT)
    assert dest.read_bytes() == CONTENT


def test_damaged_part_file_is_downloaded_again(tmp_path, monkeypatch):
    dest = tmp_path / "model.bin"
    (tmp_path / "model.bin.part").write_bytes(CONTENT + b"en trop")
    fake_server(monkeypatch)
    download(dest)
    assert dest.read_bytes() == CONTENT


def test_incomplete_file_from_an_older_version_is_downloaded_again(tmp_path, monkeypatch):
    dest = tmp_path / "model.bin"
    dest.write_bytes(CONTENT[:4])
    fake_server(monkeypatch)
    download(dest, size=len(CONTENT))
    assert dest.read_bytes() == CONTENT
    download(dest, size=len(CONTENT))  # complet : rien n'est refait
    assert dest.read_bytes() == CONTENT

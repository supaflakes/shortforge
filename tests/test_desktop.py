"""Tests de l'application de bureau : enregistrement des fichiers et journal."""

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

from autotranscript import desktop


class FakeWindow:
    """Imitation de la fenêtre pywebview : la boîte « Enregistrer sous »
    renvoie le chemin choisi d'avance."""

    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def create_file_dialog(self, dialog_type, directory="", allow_multiple=False, save_filename="", file_types=()):
        from webview.util import parse_file_type

        for file_type in file_types:
            parse_file_type(file_type)  # la vraie fenêtre refuse un type mal écrit (ValueError)
        self.asked.append((save_filename, file_types))
        return self.answer


@pytest.fixture
def local_server():
    received = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _reply(self, body: bytes):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            received.append(("GET", self.path, self.headers.get("X-Auto-Transcript"), b""))
            self._reply(b"video" * 1000)

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append(("POST", self.path, self.headers.get("X-Auto-Transcript"), body))
            self._reply("texte exporté".encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()


def test_save_url_writes_the_server_response(local_server, tmp_path):
    url, received = local_server
    api = desktop.Api(url)
    api._window = FakeWindow(str(tmp_path / "Ma vidéo - sous-titres.mp4"))
    saved = api.save_url("Ma vidéo - sous-titres.mp4", "/api/jobs/1/render/file")
    assert saved == str(tmp_path / "Ma vidéo - sous-titres.mp4")
    assert Path(saved).read_bytes() == b"video" * 1000
    assert received[0][:3] == ("GET", "/api/jobs/1/render/file", "1")
    assert api._window.asked[0] == ("Ma vidéo - sous-titres.mp4", ("Fichier MP4 (*.mp4)",))

    api._window = FakeWindow((str(tmp_path / "texte"),))  # sans extension : ajoutée
    saved = api.save_url("Interview.txt", "/api/jobs/1/export", json.dumps({"format": "texte"}))
    assert saved == str(tmp_path / "texte.txt")
    assert Path(saved).read_text(encoding="utf-8") == "texte exporté"
    assert received[1][0] == "POST" and json.loads(received[1][3]) == {"format": "texte"}


def test_cancelled_dialog_saves_nothing(local_server, tmp_path):
    url, received = local_server
    api = desktop.Api(url)
    api._window = FakeWindow(None)
    assert api.save_url("a.txt", "/x") is None
    assert api.save_text("a.srt", "1\n") is None
    assert received == []


def test_save_text(tmp_path):
    api = desktop.Api("http://127.0.0.1:1")
    api._window = FakeWindow(str(tmp_path / "sous-titres.srt"))
    saved = api.save_text("sous-titres.srt", "1\n00:00:00,000 --> 00:00:01,000\nÉté\n")
    assert Path(saved).read_text(encoding="utf-8").endswith("Été\n")


def test_data_of_auto_transcript_are_kept(tmp_path, monkeypatch):
    """Le dossier d'Auto Transcript (l'ancien nom) devient celui de ShortForge."""
    new, old = tmp_path / "ShortForge", tmp_path / "Auto Transcript"
    monkeypatch.setattr(desktop, "data_dirs", lambda: (new, old))
    (old / "historique").mkdir(parents=True)
    (old / "lexique.json").write_text("[]", encoding="utf-8")
    assert desktop.data_dir() == new
    assert (new / "lexique.json").read_text(encoding="utf-8") == "[]" and (new / "historique").is_dir()
    assert not old.exists()
    assert desktop.data_dir() == new  # les fois suivantes : rien à reprendre


def test_log_file_without_console(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    path = desktop.log_to_file_if_no_console()
    try:
        print("bonjour")
        assert path == tmp_path / "journal.txt"
        assert "bonjour" in path.read_text(encoding="utf-8")
    finally:
        sys.stdout.close()


def test_log_file_not_used_with_a_console():
    assert desktop.log_to_file_if_no_console() is None


class FakeFrameWindow:
    """Imitation de la fenêtre pywebview : note les ordres reçus."""

    def __init__(self):
        self.orders = []

    def resize(self, width, height, fix_point):
        self.orders.append(("resize", width, height, fix_point))

    def move(self, x, y):
        self.orders.append(("move", x, y))


def test_window_resize_keeps_the_opposite_edge_in_place():
    from webview.window import FixPoint

    api = desktop.Api("http://127.0.0.1:1")
    api._window = FakeFrameWindow()
    api.window_resize(1000.4, 700, "se")
    api.window_resize(1000, 700, "nw")
    api.window_resize(1000, 700, "e")
    api.window_resize(300, 200, "s")  # jamais plus petit que la taille minimale
    api.window_move(10.6, -3)
    assert api._window.orders == [
        ("resize", 1000, 700, FixPoint.NORTH | FixPoint.WEST),
        ("resize", 1000, 700, FixPoint.SOUTH | FixPoint.EAST),
        ("resize", 1000, 700, FixPoint.NORTH | FixPoint.WEST),
        ("resize", *desktop.MIN_SIZE, FixPoint.NORTH | FixPoint.WEST),
        ("move", 10, -3),
    ]
    info = api.window_info()
    assert info["frameless"] == (sys.platform == "win32")
    assert (info["min_width"], info["min_height"]) == desktop.MIN_SIZE


def test_choose_file_gives_the_path_name_and_size(tmp_path):
    from webview.util import parse_file_type

    api = desktop.Api("http://127.0.0.1:1")
    source = tmp_path / "Ma vidéo.mp4"
    source.write_bytes(b"abc")
    api._window = FakeWindow(str(source))
    assert api.choose_file() == {"path": str(source), "name": "Ma vidéo.mp4", "size": 3}
    assert api._last_open_dir == str(tmp_path)
    filters = api._window.asked[0][1]
    assert filters[0] == desktop.MEDIA_FILTER and parse_file_type(filters[0])[1].startswith("*.mp4;")
    assert parse_file_type(filters[1]) == ("Tous les fichiers", "*.*")
    api._window = FakeWindow(None)
    assert api.choose_file() is None
    api._window = FakeWindow((str(tmp_path / "absent.mp4"),))
    assert api.choose_file() is None


def test_closing_guard_asks_only_during_a_calculation():
    class Window:
        confirm_close = False
        localization = {"global.quitConfirmation": "?"}

    window = Window()
    busy = {"reason": "La transcription de « a.mp4 » est en cours."}
    guard = desktop.closing_guard(window, lambda: busy["reason"])
    assert guard() is True and window.confirm_close is True
    assert window.localization["global.quitConfirmation"].startswith(busy["reason"])
    busy["reason"] = None
    assert guard() is True and window.confirm_close is False

    def broken():
        raise RuntimeError("x")

    assert desktop.closing_guard(window, broken)() is True and window.confirm_close is False


def test_dropped_paths():
    event = {"dataTransfer": {"files": [{"name": "a.mp4", "pywebviewFullPath": "/tmp/a.mp4"}, {"name": "b.mp4"}, "x"]}}
    assert desktop.dropped_paths(event) == ["/tmp/a.mp4"]
    assert desktop.dropped_paths({}) == [] and desktop.dropped_paths({"dataTransfer": None}) == []


def test_notify_never_fails(monkeypatch):
    api = desktop.Api("http://127.0.0.1:1")  # pas de fenêtre : la notification est juste abandonnée
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    assert api.notify("Terminé", "x" * 500) in (True, False)


def test_keep_awake_is_harmless(monkeypatch):
    from autotranscript import awake

    with awake.keep_awake("test"):
        pass
    monkeypatch.setattr(awake.shutil, "which", lambda name: None)
    with awake.keep_awake("test"):
        pass


def test_keep_awake_helper_stops_with_the_app(monkeypatch):
    # Le programme qui empêche la veille surveille l'application : il s'arrête
    # avec elle, même après un plantage (sinon l'ordinateur ne dormirait plus).
    from autotranscript import awake

    started = []

    class FakePopen:
        def __init__(self, command, **kwargs):
            started.append(command)

    monkeypatch.setattr(awake.subprocess, "Popen", FakePopen)
    pid = str(awake.os.getpid())
    monkeypatch.setattr(awake.sys, "platform", "darwin")
    awake._start_helper("test")
    assert started[-1] == ["caffeinate", "-i", "-w", pid]
    monkeypatch.setattr(awake.sys, "platform", "linux")
    monkeypatch.setattr(awake.shutil, "which", lambda name: "/usr/bin/" + name)
    awake._start_helper("test")
    assert started[-1][0] == "systemd-inhibit"
    assert started[-1][-4:] == ["tail", f"--pid={pid}", "-f", "/dev/null"]


def test_choose_files_gives_every_chosen_file(tmp_path):
    api = desktop.Api("http://127.0.0.1:1")
    first, second = tmp_path / "a.mp4", tmp_path / "b.wav"
    first.write_bytes(b"abc")
    second.write_bytes(b"de")
    api._window = FakeWindow((str(first), str(tmp_path / "absent.mp3"), str(second)))
    assert api.choose_files() == [{"path": str(first), "name": "a.mp4", "size": 3},
                                  {"path": str(second), "name": "b.wav", "size": 2}]
    api._window = FakeWindow(None)
    assert api.choose_files() == []


def test_file_types_are_accepted_by_pywebview():
    from webview.util import parse_file_type

    for extension in (".mp4", ".mov", ".srt", ".docx", ".png", ".jpg", ".wav", ".txt"):
        assert parse_file_type(desktop.save_filter(extension)[0]) == (f"Fichier {extension[1:].upper()}",
                                                                        f"*{extension}")
    assert desktop.save_filter("") == () and desktop.save_filter(".tar.gz") == ()
    assert parse_file_type(desktop.media_filter())[0] == "Fichiers audio et vidéo"
    assert parse_file_type("Tous les fichiers (*.*)") == ("Tous les fichiers", "*.*")


def test_dialogs_follow_the_interface_language(tmp_path):
    from autotranscript import i18n

    i18n.set_language("en")
    assert desktop.localization()["global.cancel"] == "Cancel"
    assert desktop.media_filter().startswith("Audio and video files (*.mp4;")
    api = desktop.Api("http://127.0.0.1:1")
    api._window = FakeWindow(None)
    api.save_text("a.srt", "1\n")
    assert api._window.asked[0][1] == ("SRT file (*.srt)",)

    class Window:
        confirm_close = False
        localization = {}

    window = Window()
    desktop.closing_guard(window, lambda: "The transcription of “a.mp4” is in progress.")()
    assert window.localization["global.quitConfirmation"].endswith("Close anyway? The work in progress will be lost.")
    assert window.localization["global.quit"] == "Close"


def test_data_folder_is_looked_for_only_once(tmp_path, monkeypatch):
    new, old = tmp_path / "ShortForge", tmp_path / "Auto Transcript"
    monkeypatch.setattr(desktop, "data_dirs", lambda: (new, old))
    monkeypatch.setattr(desktop, "_data_dir_found", {})
    assert desktop.data_dir() == new and new.is_dir()
    made = []
    monkeypatch.setattr(desktop.Path, "mkdir", lambda self, *a, **k: made.append(self))
    assert desktop.data_dir() == new and made == []  # gardé en mémoire : plus de vérification sur le disque


def test_data_files_are_written_whole(tmp_path):
    target = tmp_path / "styles.json"
    desktop.write_atomic(target, '{"a": 1}')
    desktop.write_atomic(target, '{"a": 2}')
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2}
    assert not list(tmp_path.glob("*.tmp"))  # pas de fichier « .tmp » laissé


def test_a_big_journal_is_kept_as_the_old_one(tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    (tmp_path / "journal.txt").write_text("plantage d'hier\n" + "x" * 2_000_001, encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    path = desktop.log_to_file_if_no_console()
    try:
        assert (tmp_path / "journal-ancien.txt").read_text(encoding="utf-8").startswith("plantage d'hier")
        assert path.stat().st_size == 0
    finally:
        sys.stdout.close()

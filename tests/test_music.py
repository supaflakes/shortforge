"""Module Musique : versions proposées selon l'ordinateur, installation du
moteur (avec un faux pip) et des modèles (avec un faux Hugging Face),
bibliothèque des morceaux, et création par le vrai processus de calcul,
avec un faux ACE-Step."""

import io
import json
import sys
import textwrap
import time
import wave
import zipfile
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from autotranscript import acceleration, models, music, music_generation, music_library, server
from autotranscript.acceleration import GpuInfo

HEADERS = {"X-Auto-Transcript": "1"}


# --------------------------------------------------------------------------
# Ordinateur : versions proposées
# --------------------------------------------------------------------------


def computer(monkeypatch, system="win32", machine="AMD64", cards=(), ram=16.0):
    monkeypatch.setattr(music.sys, "platform", system)
    monkeypatch.setattr(music.platform, "machine", lambda: machine)
    monkeypatch.setattr(acceleration, "nvidia_cards", lambda: list(cards))
    monkeypatch.setattr(acceleration, "system_memory_gb", lambda: ram)
    return music.detect_hardware()


def fits(hardware):
    return {v.id: music.fit(v, hardware) for v in music.VERSIONS}


def test_versions_follow_the_graphics_card_memory(monkeypatch):
    hardware = computer(monkeypatch, cards=[GpuInfo("NVIDIA GeForce RTX 4070", 12.0, (8, 9))])
    assert (hardware.kind, hardware.torch, hardware.memory_gb) == ("nvidia", "cu128", 12.0)
    assert fits(hardware) == {"turbo": "ok", "xl": "trop_lourd", "xl-max": "trop_lourd"}
    assert music.recommended_version(hardware).id == "turbo"

    hardware = computer(monkeypatch, cards=[GpuInfo("RTX 4060 Ti", 15.6, (8, 9))])
    assert music.recommended_version(hardware).id == "xl"  # 16 Go annoncés, un peu moins lus

    hardware = computer(monkeypatch, system="linux", machine="x86_64",
                        cards=[GpuInfo("petite", 2.0, (8, 6)), GpuInfo("RTX 4090", 24.0, (8, 9))])
    assert hardware.name == "RTX 4090"  # la carte qui a le plus de mémoire
    assert fits(hardware) == {"turbo": "ok", "xl": "ok", "xl-max": "ok"}
    assert music.recommended_version(hardware).id == "xl-max"


def test_older_nvidia_cards_get_cuda_12_6(monkeypatch):
    hardware = computer(monkeypatch, cards=[GpuInfo("GeForce GTX 1070", 8.0, (6, 1))])
    assert (hardware.kind, hardware.torch) == ("nvidia", "cu126")


def test_without_a_suitable_card_the_processor_is_used_slowly(monkeypatch):
    hardware = computer(monkeypatch, cards=[GpuInfo("GT 710", 2.0, (3, 5))], ram=32.0)
    assert (hardware.kind, hardware.torch) == ("cpu", "cpu")
    assert fits(hardware) == {"turbo": "lent", "xl": "trop_lourd", "xl-max": "trop_lourd"}
    assert music.recommended_version(hardware).id == "turbo"

    hardware = computer(monkeypatch, ram=8.0)
    assert hardware.kind == "" and "16 Go" in hardware.reason
    assert set(fits(hardware).values()) == {"impossible"}
    assert music.recommended_version(hardware) is None


def test_macs(monkeypatch):
    hardware = computer(monkeypatch, system="darwin", machine="arm64", ram=32.0)
    assert (hardware.kind, hardware.torch, hardware.memory_gb) == ("apple", "mac", 16.0)
    assert music.recommended_version(hardware).id == "xl"
    hardware = computer(monkeypatch, system="darwin", machine="x86_64", ram=32.0)
    assert hardware.kind == "" and "puce Apple" in hardware.reason


def test_blocker_explains_what_is_missing(monkeypatch):
    hardware = music.Hardware("cpu", "Processeur", 32, "cpu")
    monkeypatch.setattr(music.sys, "version_info", (3, 12, 4))
    assert music.blocker(hardware) == ""
    monkeypatch.setattr(music.sys, "version_info", (3, 13, 1))
    assert "Python 3.13" in music.blocker(hardware)
    assert music.blocker(music.Hardware("", "Mac Intel", 0, "", "Il faut un Mac")) == "Il faut un Mac"


# --------------------------------------------------------------------------
# Installation du moteur : pip (faux) et code d'ACE-Step (fausse archive)
# --------------------------------------------------------------------------


def test_pip_progress_counts_downloaded_bytes():
    raw = music.PipProgress(raw=True)
    for line in ["Collecting torch", "Downloading torch.whl (175.8 MB)", "Progress 0 of 1000", "Progress 400 of 1000"]:
        raw.feed(line)
    assert raw.bytes == 400
    raw.feed("Progress 1000 of 1000")
    raw.feed("Downloading numpy.whl (16.6 MB)")  # annoncé, mais compté par « Progress »
    assert raw.bytes == 1000

    old = music.PipProgress(raw=False)  # pip ancien : seulement « Downloading … (taille) »
    old.feed("  Downloading torch-2.7.1.whl (175.8 MB)")
    assert old.bytes == 0
    old.feed("  Downloading numpy.whl (16.6 MB)")
    assert old.bytes == 175_800_000
    old.feed("Installing collected packages: numpy, torch")
    assert old.bytes == 175_800_000 + 16_600_000


def test_pip_command(monkeypatch, tmp_path):
    monkeypatch.setattr(music, "_pip_version", lambda: (26, 0))
    command = music.pip_command("cu128", tmp_path / "lib", tmp_path / "paquets.txt")
    assert command[:4] == [sys.executable, "-m", "pip", "install"]
    assert command[command.index("--target") + 1] == str(tmp_path / "lib")
    assert command[command.index("--progress-bar") + 1] == "raw"
    assert command[-2:] == ["--extra-index-url", "https://download.pytorch.org/whl/cu128"]
    assert {"--only-binary", "--no-cache-dir", "--no-compile"} <= set(command)
    monkeypatch.setattr(music, "_pip_version", lambda: (24, 0))
    command = music.pip_command("mac", tmp_path / "lib", tmp_path / "paquets.txt")
    assert "--extra-index-url" not in command and command[command.index("--progress-bar") + 1] == "off"
    assert "torch==2.7.1+cu128" in music.engine_packages("cu128")
    assert any(p.startswith("mlx") for p in music.engine_packages("mac"))


FAKE_PIP = """
import sys
from pathlib import Path
target = Path(sys.argv[sys.argv.index("--target") + 1])
requirements = Path(sys.argv[sys.argv.index("--requirement") + 1]).read_text(encoding="utf-8")
if "echec" in str(target.parent.parent):
    print("ERROR: No matching distribution found for torch==2.7.1+cpu")
    sys.exit(1)
print("Downloading torch.whl (1.0 MB)")
for done in (0, 500_000, 1_000_000):
    print(f"Progress {done} of 1000000", flush=True)
(target / "torch").mkdir()
(target / "torch" / "__init__.py").write_text("# faux torch", encoding="utf-8")
(target / "paquets.txt").write_text(requirements, encoding="utf-8")
"""


def fake_acestep_archive(path):
    root = f"ACE-Step-1.5-{music.ACESTEP_COMMIT}"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{root}/README.md", "lisez-moi")
        archive.writestr(f"{root}/acestep/__init__.py", "")
        archive.writestr(f"{root}/acestep/inference.py", "# inférence")
        archive.writestr(f"{root}/acestep/handler_test.py", "# test")
        archive.writestr(f"{root}/acestep/ui/gradio.py", "# interface")
        archive.writestr(f"{root}/acestep/models/turbo/model.py", "# modèle")


@pytest.fixture
def fake_internet(tmp_path, monkeypatch):
    """Faux pip, fausse archive d'ACE-Step et faux Hugging Face : tout
    s'installe dans un dossier de test."""
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "modeles")
    pip_script = tmp_path / "faux_pip.py"
    pip_script.write_text(FAKE_PIP, encoding="utf-8")
    monkeypatch.setattr(music, "pip_command", lambda flavor, target, requirements: [
        sys.executable, str(pip_script), "--target", str(target), "--requirement", str(requirements), "raw"])
    archive = tmp_path / "ace-step.zip"
    fake_acestep_archive(archive)
    downloaded = []

    def download_file(url, dest, on_bytes, cancel, size=None):
        downloaded.append(url)
        if url == music.ACESTEP_ARCHIVE:
            dest.write_bytes(archive.read_bytes())
        else:
            dest.write_bytes(b"poids " + url.encode())
        on_bytes(dest.stat().st_size)

    def open_url(url, headers=None):
        # Liste des fichiers d'un dépôt (ou d'un de ses dossiers) : « …/tree/main/<dossier>?recursive=true »
        folder = url.split("/tree/main")[1].split("?")[0].strip("/")
        prefix = f"{folder}/" if folder else ""
        files = [{"type": "file", "path": f"{prefix}{name}", "size": 10}
                 for name in ("config.json", "model.safetensors", "README.md")]
        files.append({"type": "directory", "path": f"{prefix}sous-dossier"})
        return io.BytesIO(json.dumps(files).encode())

    monkeypatch.setattr(models, "_download_file", download_file)
    monkeypatch.setattr(models, "_open", open_url)
    return downloaded


CPU = music.Hardware("cpu", "Processeur", 32.0, "cpu")


def manager(hardware=CPU):
    downloads = music.MusicDownloads()
    downloads._hardware = hardware
    return downloads


def test_a_version_installs_the_engine_then_its_model_files(fake_internet, monkeypatch):
    monkeypatch.setattr(music, "blocker", lambda hardware: "")
    downloads = manager()
    state = downloads.start("turbo")
    assert state.done.wait(30) and state.status == "termine", state.error
    assert music.engine_ready(CPU) and music.version_ready(music.get_version("turbo"), CPU)
    # Le moteur : bibliothèques installées par pip, et seulement le paquet « acestep » d'ACE-Step.
    assert (music.lib_dir() / "torch" / "__init__.py").is_file()
    assert "torch==2.7.1+cpu" in (music.lib_dir() / "paquets.txt").read_text(encoding="utf-8")
    code = music.acestep_dir() / "acestep"
    assert (code / "inference.py").is_file() and (code / "models" / "turbo" / "model.py").is_file()
    assert not (code / "handler_test.py").exists() and not (code / "ui").exists()
    assert not (music.acestep_dir() / "README.md").exists()
    # Les pièces : sous-dossiers du dépôt principal ou dépôt entier, sans le README.
    for name in music.get_version("turbo").components:
        assert sorted(p.name for p in (music.checkpoints_dir() / name).iterdir()) == ["config.json", "model.safetensors"]
    assert f"{models.HF_URL}/ACE-Step/Ace-Step1.5/resolve/main/vae/model.safetensors" in fake_internet
    assert f"{models.HF_URL}/ACE-Step/acestep-5Hz-lm-0.6B/resolve/main/model.safetensors" in fake_internet
    assert not list(music.music_root().glob("*.telechargement"))
    assert state.downloaded > 1_000_000  # l'avancement de pip est compté

    turbo = downloads.describe()["versions"][0]
    assert turbo["installed"] and turbo["status"] == "installe" and turbo["download_mb"] == 0

    # Une deuxième version ne retélécharge ni le moteur ni les pièces communes.
    fake_internet.clear()
    monkeypatch.setattr(music, "fit", lambda version, hardware: "ok")
    state = downloads.start("xl")
    assert state.done.wait(30) and state.status == "termine", state.error
    assert all("acestep-v15-xl-turbo" in url or "lm-1.7B" in url for url in fake_internet)

    # Supprimer une version garde ce qui sert à l'autre ; la dernière emporte le moteur.
    downloads.delete("turbo")
    assert not music.component_ready("acestep-v15-turbo") and not music.component_ready("acestep-5Hz-lm-0.6B")
    assert music.component_ready("vae") and music.engine_ready(CPU)
    downloads.delete("xl")
    assert not music.engine_installed() and not music.component_ready("vae")


def test_engine_install_failure_is_explained(fake_internet, monkeypatch, tmp_path):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "echec" / "modeles")
    monkeypatch.setattr(music, "blocker", lambda hardware: "")
    state = manager().start("turbo")
    assert state.done.wait(30) and state.status == "erreur"
    assert "No matching distribution" in state.error and "moteur de musique" in state.error
    assert not music.engine_installed()


def test_too_heavy_or_blocked_versions_are_refused(fake_internet, monkeypatch):
    monkeypatch.setattr(music, "blocker", lambda hardware: "")
    with pytest.raises(music.MusicError, match="trop lourde"):
        manager().start("xl")
    monkeypatch.setattr(music, "blocker", lambda hardware: "Il faut Python 3.12.")
    with pytest.raises(music.MusicError, match="Python 3.12"):
        manager().start("turbo")


def test_engine_must_match_python_and_torch(fake_internet, monkeypatch):
    monkeypatch.setattr(music, "blocker", lambda hardware: "")
    state = manager().start("turbo")
    assert state.done.wait(30) and state.status == "termine", state.error
    assert music.lib_ready("cpu") and not music.lib_ready("cu128")  # nouvelle carte : à réinstaller
    monkeypatch.setattr(music.sys, "version_info", (3, 11, 9))
    assert not music.lib_ready("cpu")  # autre version de Python : à réinstaller


# --------------------------------------------------------------------------
# Bibliothèque
# --------------------------------------------------------------------------


def write_wav(path, seconds=1.0):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes(b"\0\0\0\0" * int(48000 * seconds))


def add(title, **extra):
    path = music_library.free_path(music_library.library_dir(), title)
    write_wav(path)
    values = dict(prompt="calm piano", style="", duration=30, bpm=90, keyscale="C major", seed=1, version="turbo")
    values.update(extra)
    return music_library.add_track(title=title, path=path, **values)


def test_titles_and_file_names():
    assert music_library.base_title("", "lofi") == "Lo-fi chill"
    assert music_library.base_title(music_library.get_style("lofi").prompt, "lofi", "en") == "Lo-fi chill"
    assert music_library.base_title(music_library.get_style("pop").prompt, "pop", "en") == "Happy pop"
    assert music_library.base_title("dark cinematic drums, strings and choir", "suspense") == "Dark cinematic drums strings"
    assert music_library.base_title("", "") == "Morceau"
    assert music_library.numbered_title("Lo-fi chill", {"lo-fi chill 1", "lo-fi chill 2"}) == "Lo-fi chill 3"
    folder = music_library.library_dir()
    assert music_library.free_path(folder, 'Mon: titre?') == folder / "Mon titre.wav"
    (folder / "Mon titre.wav").write_bytes(b"x")
    assert music_library.free_path(folder, "Mon titre") == folder / "Mon titre (2).wav"


def test_library_rename_favorite_and_delete():
    first = add("Lo-fi chill 1", style="lofi")
    time.sleep(0.01)
    second = add("Lo-fi chill 2", style="lofi")
    tracks = music_library.list_tracks()
    assert [t["title"] for t in tracks] == ["Lo-fi chill 2", "Lo-fi chill 1"]  # le plus récent d'abord
    assert tracks[0]["path"] == str(music_library.library_dir() / "Lo-fi chill 2.wav")
    assert music_library.taken_titles() == {"lo-fi chill 1", "lo-fi chill 2"}

    renamed = music_library.update_track(first["id"], title="  Intro   calme ")
    assert renamed["title"] == "Intro calme" and renamed["file"] == "Intro calme.wav"
    assert (music_library.library_dir() / "Intro calme.wav").is_file()
    assert not (music_library.library_dir() / "Lo-fi chill 1.wav").exists()
    assert music_library.update_track(first["id"], favorite=True)["favorite"] is True
    with pytest.raises(ValueError):
        music_library.update_track(first["id"], title="   ")

    music_library.delete_track(second["id"])
    assert [t["id"] for t in music_library.list_tracks()] == [first["id"]]
    assert not (music_library.library_dir() / "Lo-fi chill 2.wav").exists()
    with pytest.raises(KeyError):
        music_library.delete_track(second["id"])


def test_tracks_whose_file_was_deleted_by_hand_disappear():
    track = add("Disparu")
    (music_library.library_dir() / track["file"]).unlink()
    assert music_library.list_tracks() == []
    assert music_library.get_track(track["id"]) is None


def test_requests_are_checked():
    parsed = music_generation.parse_request({"style": "lofi", "duration": 3, "count": 2, "version": "turbo"})
    assert parsed["prompt"] == music_library.get_style("lofi").prompt  # le style sert de description
    assert parsed["duration"] == music_generation.MIN_DURATION and parsed["bpm"] is None
    parsed = music_generation.parse_request({"prompt": "  piano \n doux ", "style": "inconnu", "bpm": 128})
    assert (parsed["prompt"], parsed["style"], parsed["bpm"], parsed["count"]) == ("piano doux", "", 128, 1)
    for body, message in [({}, "Décrivez"), ({"prompt": "x", "bpm": 500}, "tempo"),
                          ({"prompt": "x", "count": 50}, "nombre"), ({"prompt": "x", "duration": "long"}, "Durée")]:
        with pytest.raises(ValueError, match=message):
            music_generation.parse_request(body)


# --------------------------------------------------------------------------
# Création : le vrai processus de calcul (music_worker.py), avec un faux ACE-Step
# --------------------------------------------------------------------------

FAKE_ACESTEP = {
    "acestep/__init__.py": "",
    "acestep/gpu_config.py": """
        from types import SimpleNamespace

        def get_global_gpu_config():
            return SimpleNamespace(init_lm_default=False, available_lm_models=[], offload_to_cpu_default=False,
                                   offload_dit_to_cpu_default=False, quantization_default=False)
    """,
    "acestep/handler.py": """
        import json, os

        class AceStepHandler:
            def initialize_service(self, **settings):
                if os.environ.get("FAUX_ACESTEP_PANNE"):
                    return "pas de modèle", False
                with open(os.path.join(os.environ["ACESTEP_PROJECT_ROOT"], "reglages.json"), "w") as out:
                    json.dump(settings, out)
                return "ok", True
    """,
    "acestep/llm_inference.py": """
        class LLMHandler:
            pass
    """,
    "acestep/inference.py": """
        import os, time, wave
        from types import SimpleNamespace

        class GenerationParams:
            def __init__(self, **values):
                self.__dict__.update(values)

        class GenerationConfig:
            def __init__(self, **values):
                self.__dict__.update(values)

        def generate_music(handler, llm, params, config, save_dir=None, progress=None):
            print("journal d'ACE-Step : ne doit pas gêner les messages")
            progress(0.6, desc="Generating")
            if "lent" in params.caption:
                time.sleep(60)
            if "plante" in params.caption:
                return SimpleNamespace(success=False, error="le modèle a planté", status_message="", audios=[])
            path = os.path.join(save_dir, "sortie.wav")
            with wave.open(path, "wb") as out:  # 2 s de son, puis 2 s de silence
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(48000)
                out.writeframes(b"\\0\\x40\\0\\x40" * 96000 + b"\\0\\0\\0\\0" * 96000)
            progress(0.9, desc="Decoding")
            used = {"duration": params.duration, "cot_bpm": 96, "cot_keyscale": "A minor", "caption": params.caption,
                    "instrumental": params.instrumental, "seed": params.seed}
            return SimpleNamespace(success=True, error=None, status_message="", audios=[{"path": path, "params": used}])
    """,
}

# soundfile, réduit à ce que le processus de calcul utilise (WAV 16 bits).
FAKE_SOUNDFILE = """
import wave
import numpy as np

def read(path, dtype="float32", always_2d=True):
    with wave.open(path, "rb") as source:
        channels, rate = source.getnchannels(), source.getframerate()
        frames = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    return (frames.reshape(-1, channels) / 32768).astype(dtype), rate

def write(path, data, rate, subtype="PCM_16"):
    with wave.open(path, "wb") as out:
        out.setnchannels(data.shape[1])
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((data * 32767).astype("<i2").tobytes())
"""

FAKE_TORCH = """
class _Cuda:
    @staticmethod
    def is_available():
        return False

cuda = _Cuda()

class backends:
    mps = None
"""


@pytest.fixture
def fake_engine(tmp_path, monkeypatch):
    """Un moteur installé (faux torch, faux ACE-Step) et la version Turbo."""
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "modeles")
    (music.lib_dir() / "torch").mkdir(parents=True)
    (music.lib_dir() / "torch" / "__init__.py").write_text(FAKE_TORCH, encoding="utf-8")
    (music.lib_dir() / "soundfile.py").write_text(FAKE_SOUNDFILE, encoding="utf-8")
    (music.lib_dir() / "installation.json").write_text(json.dumps(music._lib_signature("cpu")), encoding="utf-8")
    for name, source in FAKE_ACESTEP.items():
        path = music.acestep_dir() / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source), encoding="utf-8")  # du code avec des accents
    (music.acestep_dir() / "installation.json").write_text(json.dumps({"commit": music.ACESTEP_COMMIT}), encoding="utf-8")
    for name in music.get_version("turbo").components:
        (music.checkpoints_dir() / name).mkdir(parents=True)
    maker = music_generation.MusicGenerator(manager())
    yield maker
    maker.stop_worker()


def wait_for(task, timeout=60):
    deadline = time.monotonic() + timeout
    while task.status == "en_cours" and time.monotonic() < deadline:
        time.sleep(0.05)
    return task.status


def test_tracks_are_created_one_after_the_other(fake_engine):
    task = fake_engine.start({"style": "lofi", "duration": 20, "count": 2, "version": "turbo"}, "fr")
    assert wait_for(task) == "termine", task.error
    assert task.device == "cpu" and task.to_dict()["progress"] == 1.0
    tracks = music_library.list_tracks()
    assert sorted(t["title"] for t in tracks) == ["Lo-fi chill 1", "Lo-fi chill 2"]
    assert sorted(task.tracks) == sorted(t["id"] for t in tracks)
    for track in tracks:
        assert Path(track["path"]).is_file() and track["style"] == "lofi"
        # Le silence de la fin est coupé (en gardant 0,3 s).
        assert (track["duration"], track["bpm"], track["keyscale"], track["version"]) == (2.3, 96, "A minor", "turbo")
        with wave.open(track["path"]) as audio:
            assert audio.getsampwidth() == 2 and audio.getnframes() == 96000 + 14400
    assert tracks[0]["seed"] != tracks[1]["seed"]  # deux morceaux différents
    # Processeur seul : le modèle réduit à 8 bits, pour tenir en mémoire.
    settings = json.loads((music.music_root() / "reglages.json").read_text(encoding="utf-8"))
    assert settings["config_path"] == "acestep-v15-turbo" and settings["quantization"] == "int8_weight_only"
    assert not list((music.music_root() / "travail").iterdir())  # rien ne traîne

    # Le modèle reste chargé pour la demande suivante (même processus).
    process = fake_engine._worker.process
    task = fake_engine.start({"prompt": "soft piano", "duration": 10, "version": "turbo"}, "en")
    assert wait_for(task) == "termine", task.error
    assert fake_engine._worker.process is process
    assert music_library.get_track(task.tracks[0])["title"] == "Soft piano 1"


def test_a_creation_can_be_cancelled(fake_engine):
    task = fake_engine.start({"prompt": "piano lent", "version": "turbo"}, "fr")
    deadline = time.monotonic() + 30
    while task.stage != "creation" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert task.stage == "creation" and 0 < task.fraction < 1
    with pytest.raises(music.MusicBusy):
        fake_engine.start({"prompt": "autre", "version": "turbo"}, "fr")
    fake_engine.cancel()
    assert wait_for(task, 15) == "annule" and task.error == ""
    assert music_library.list_tracks() == []


def test_errors_are_reported(fake_engine, monkeypatch):
    task = fake_engine.start({"prompt": "ça plante", "version": "turbo"}, "fr")
    assert wait_for(task) == "erreur" and "le modèle a planté" in task.error
    assert fake_engine._worker is None or not fake_engine._worker.alive()  # relancé proprement la fois suivante

    monkeypatch.setenv("FAUX_ACESTEP_PANNE", "1")
    task = fake_engine.start({"prompt": "piano", "version": "turbo"}, "fr")
    assert wait_for(task) == "erreur" and "n'a pas pu être chargé" in task.error
    assert (music_generation.data_dir() / "musique.log").is_file()  # le journal, pour comprendre


def test_creation_needs_an_installed_version(fake_engine):
    with pytest.raises(music.MusicError, match="Choisissez une version"):
        fake_engine.start({"prompt": "piano", "version": "inconnue"}, "fr")
    with pytest.raises(music.MusicError, match="pas installée"):
        fake_engine.start({"prompt": "piano", "version": "xl"}, "fr")


# --------------------------------------------------------------------------
# Serveur
# --------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "modeles")
    monkeypatch.setattr(server.music_downloads, "_hardware", CPU)
    with TestClient(server.app, base_url="http://127.0.0.1") as client:
        yield client


def test_music_state_and_tracks_endpoints(client):
    state = client.get("/api/music").json()
    assert state["hardware"]["kind"] == "cpu" and [v["id"] for v in state["versions"]] == ["turbo", "xl", "xl-max"]
    assert state["versions"][0]["recommended"] and state["styles"][0]["id"] == "lofi"
    assert state["tracks"] == [] and state["task"] is None

    track = add("Essai")
    tracks = client.get("/api/music/tracks").json()
    assert [t["id"] for t in tracks] == [track["id"]]
    audio = client.get(f"/api/music/tracks/{track['id']}/audio")
    assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
    assert client.put(f"/api/music/tracks/{track['id']}", json={"favorite": True}).status_code == 403  # sans l'en-tête
    changed = client.put(f"/api/music/tracks/{track['id']}", json={"title": "Générique", "favorite": True}, headers=HEADERS)
    assert changed.json()["title"] == "Générique" and changed.json()["favorite"] is True
    assert client.put(f"/api/music/tracks/{track['id']}", json={"title": 3}, headers=HEADERS).status_code == 400
    assert client.delete(f"/api/music/tracks/{track['id']}", headers=HEADERS).json() == {"ok": True}
    assert client.delete(f"/api/music/tracks/{track['id']}", headers=HEADERS).status_code == 404
    assert client.get(f"/api/music/tracks/{track['id']}/audio").status_code == 404


def test_music_actions_are_checked(client):
    response = client.post("/api/music/generate", json={"prompt": "piano", "version": "turbo"}, headers=HEADERS)
    assert response.status_code == 400 and "pas installée" in response.json()["error"]
    response = client.post("/api/music/generate", json={"prompt": "", "version": "turbo"}, headers=HEADERS)
    assert response.status_code == 400 and "Décrivez" in response.json()["error"]
    assert client.post("/api/music/versions/inconnue/download", headers=HEADERS).status_code == 404
    response = client.post("/api/music/versions/xl/download", headers=HEADERS)
    assert response.status_code == 400 and response.json()["error"]  # trop lourde, ou Python à changer
    assert client.post("/api/music/cancel", headers=HEADERS).json() == {"ok": True}
    assert client.get("/api/music/task").json() is None


def test_closing_warns_about_music_in_progress(monkeypatch):
    monkeypatch.setattr(server.music_maker, "busy", lambda: True)
    assert server.busy_with() == "La musique est en cours de création."

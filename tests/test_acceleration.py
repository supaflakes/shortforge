"""Tests de l'accélération : choix du moteur, bibliothèques NVIDIA (téléchargées
depuis de faux paquets PyPI), moteur MLX (avec un faux mlx-whisper)."""

import os
import shutil
import sys
import threading
import types
import zipfile

import numpy as np
import pytest

from autotranscript import acceleration, engine, models


def test_engine_can_be_forced(monkeypatch):
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "MLX")
    assert acceleration.engine_name() == "mlx"
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "ctranslate2")
    assert acceleration.engine_name() == "ctranslate2"
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "n'importe quoi")
    assert acceleration.engine_name() == ("mlx" if acceleration.mlx_available() else "ctranslate2")


def test_mlx_models_have_their_own_folder(monkeypatch):
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "mlx")
    assert models.model_dir("base").name == "base-mlx"
    assert models.model_dir(models.DIARIZATION_ID).name == models.DIARIZATION_ID
    assert models.model_dir(models.NVIDIA_ID).name == models.NVIDIA_ID
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "ctranslate2")
    assert models.model_dir("base").name == "base"
    assert models.model_dir("inconnu").name == "inconnu"


def test_create_engine_follows_the_choice(monkeypatch):
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "mlx")
    assert isinstance(engine.create_engine(), engine.MlxEngine)
    monkeypatch.setenv("AUTOTRANSCRIPT_ENGINE", "ctranslate2")
    whisper = engine.create_engine()
    assert isinstance(whisper, engine.WhisperEngine) and whisper.device == "cpu"


# --------------------------------------------------------------------------
# Accélération NVIDIA
# --------------------------------------------------------------------------


def test_nvidia_libraries_are_added_to_the_search_path(tmp_path, monkeypatch):
    folder = tmp_path / "acceleration-nvidia"
    assert acceleration.prepare_nvidia_libraries(folder) is False  # rien à faire : pas de dossier
    folder.mkdir()
    assert acceleration.nvidia_libraries_ready(folder) is False
    (folder / "cublas64_12.dll").write_bytes(b"x")
    (folder / "cudnn64_9.dll").write_bytes(b"x")
    assert acceleration.nvidia_libraries_ready(folder) is True
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    monkeypatch.setattr(acceleration, "_prepared", set())
    assert acceleration.prepare_nvidia_libraries(folder) is True
    assert os.environ["PATH"].split(os.pathsep)[0] == str(folder)
    assert acceleration.prepare_nvidia_libraries(folder) is True  # une seule fois
    assert os.environ["PATH"].split(os.pathsep).count(str(folder)) == 1


def test_whisper_engine_explains_why_the_graphics_card_is_not_used(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(acceleration, "nvidia_supported", lambda: True)
    assert "Accélération NVIDIA" in engine.WhisperEngine().device_note
    folder = tmp_path / models.NVIDIA_ID
    folder.mkdir()
    for name in ("cublas64_12.dll", "cudnn64_9.dll"):
        (folder / name).write_bytes(b"x")
    assert engine.WhisperEngine().device_note == ""
    monkeypatch.setattr(acceleration, "nvidia_supported", lambda: False)
    assert engine.WhisperEngine().device_note == ""


def fake_wheel(folder, package, library, dll):
    """Un faux paquet NVIDIA : une DLL utile, une variante « .alt », et des fichiers sans intérêt."""
    path = folder / f"{package.replace('-', '_')}-1.0-py3-none-win_amd64.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"nvidia/{library}/bin/{dll}", b"dll " + dll.encode())
        archive.writestr(f"nvidia/{library}/bin/{dll[:-4]}.alt.dll", b"variante")
        archive.writestr(f"nvidia/{library}/lib/x64/{dll[:-4]}.lib", b"lib")
        archive.writestr(f"nvidia/{library}/include/{library}.h", b"h")
        archive.writestr(f"{package.replace('-', '_')}-1.0.dist-info/METADATA", b"meta")
    return path


@pytest.fixture
def fake_pypi(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    source = tmp_path / "pypi"
    source.mkdir()
    wheels = {
        "nvidia-cublas-cu12": fake_wheel(source, "nvidia-cublas-cu12", "cublas", "cublas64_12.dll"),
        "nvidia-cudnn-cu12": fake_wheel(source, "nvidia-cudnn-cu12", "cudnn", "cudnn64_9.dll"),
    }
    digests = {name: models._sha256(path) for name, path in wheels.items()}

    def pypi_wheel(name, version):
        path = wheels[name]
        return models.Wheel(name, path.name, f"file://{path}", path.stat().st_size, digests[name])

    def download_file(url, dest, on_bytes, cancel):
        shutil.copy(url.removeprefix("file://"), dest)
        on_bytes(dest.stat().st_size)

    monkeypatch.setattr(models, "_pypi_wheel", pypi_wheel)
    monkeypatch.setattr(models, "_download_file", download_file)
    return wheels, digests


def test_nvidia_acceleration_is_downloaded_from_pypi_and_extracted(fake_pypi):
    manager = models.DownloadManager()
    state = manager.start(models.NVIDIA_ID)
    assert state.done.wait(10) and state.status == "termine", state.error
    folder = models.model_dir(models.NVIDIA_ID)
    assert sorted(p.name for p in folder.iterdir()) == [
        "cublas64_12.dll", "cudnn64_9.dll", "nvidia-cublas-cu12.ok", "nvidia-cudnn-cu12.ok"]
    assert (folder / "cublas64_12.dll").read_bytes() == b"dll cublas64_12.dll"
    assert acceleration.nvidia_libraries_ready(folder)
    assert state.total == sum(p.stat().st_size for p in fake_pypi[0].values())
    assert state.downloaded == state.total
    item = next(i for i in manager.describe() if i["id"] == models.NVIDIA_ID)
    assert item["installed"] and item["kind"] == "cuda"
    assert item["available"] is acceleration.nvidia_supported()  # caché sans carte NVIDIA (ou hors Windows)


def test_damaged_nvidia_package_is_refused(fake_pypi, monkeypatch):
    wheels, _ = fake_pypi
    monkeypatch.setattr(models, "_pypi_wheel", lambda name, version: models.Wheel(
        name, wheels[name].name, f"file://{wheels[name]}", wheels[name].stat().st_size, "0" * 64))
    state = models.DownloadManager().start(models.NVIDIA_ID)
    assert state.done.wait(10) and state.status == "erreur"
    assert "abîmé" in state.error
    assert not models.is_installed(models.NVIDIA_ID)


def test_interrupted_nvidia_download_resumes_where_it_stopped(fake_pypi, monkeypatch):
    tmp = models.MODELS_DIR / f"{models.NVIDIA_ID}.telechargement"
    tmp.mkdir()
    (tmp / "nvidia-cublas-cu12.ok").write_text("cublas64_12.dll")  # déjà extrait lors d'un essai précédent
    (tmp / "cublas64_12.dll").write_bytes(b"ancien")
    downloaded = []
    original = models._download_file

    def download_file(url, dest, on_bytes, cancel):
        downloaded.append(dest.name)
        original(url, dest, on_bytes, cancel)

    monkeypatch.setattr(models, "_download_file", download_file)
    state = models.DownloadManager().start(models.NVIDIA_ID)
    assert state.done.wait(10) and state.status == "termine", state.error
    assert downloaded == ["nvidia_cudnn_cu12-1.0-py3-none-win_amd64.whl"]  # seul le second paquet est téléchargé
    assert state.downloaded == state.total
    assert (models.model_dir(models.NVIDIA_ID) / "cublas64_12.dll").read_bytes() == b"ancien"


def test_locked_nvidia_libraries_are_deleted_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    folder = tmp_path / models.NVIDIA_ID
    folder.mkdir()
    (folder / "cublas64_12.dll").write_bytes(b"x")
    real_rmtree = shutil.rmtree
    monkeypatch.setattr(models.shutil, "rmtree", lambda *args, **kwargs: None)  # Windows refuse : fichiers utilisés
    manager = models.DownloadManager()
    note = manager.delete(models.NVIDIA_ID)
    assert note and "prochain démarrage" in note
    assert folder.exists()
    assert next(i for i in manager.describe() if i["id"] == models.NVIDIA_ID)["status"] == "a_supprimer"
    monkeypatch.setattr(models.shutil, "rmtree", real_rmtree)
    models.remove_flagged()
    assert not folder.exists() and not list(tmp_path.glob("*.a-supprimer"))
    assert manager.delete("base") is None  # suppression normale : pas de remarque


# --------------------------------------------------------------------------
# Puce Apple : moteur MLX, avec un faux mlx-whisper
# --------------------------------------------------------------------------


@pytest.fixture
def fake_mlx(monkeypatch):
    """Un faux mlx-whisper : transcrit « bonjour tout le monde. » et fait avancer la barre de progression."""
    core = types.ModuleType("mlx.core")
    core.float16 = "float16"
    mlx = types.ModuleType("mlx")
    mlx.core = core
    transcribe_module = types.ModuleType("mlx_whisper.transcribe")
    transcribe_module.tqdm = types.SimpleNamespace(tqdm=None)  # remplacé par le moteur pendant le calcul
    calls = {}

    class ModelHolder:
        model = None
        model_path = None

        @classmethod
        def get_model(cls, path, dtype):
            cls.model, cls.model_path = f"modèle {path} {dtype}", path
            return cls.model

    def transcribe(audio, **options):
        calls["audio"] = audio
        calls["options"] = options
        with transcribe_module.tqdm.tqdm(total=100, unit="frames", disable=True) as bar:
            bar.update(40)
            bar.update(60)
        return {
            "language": "fr",
            "segments": [
                {"start": 0.0, "end": 1.0, "text": " bonjour tout", "words": [
                    {"word": " bonjour", "start": 0.0, "end": 0.4, "probability": 0.9},
                    {"word": " tout", "start": 0.5, "end": 0.8, "probability": 0.7}]},
                {"start": 1.0, "end": 2.0, "text": " le monde.", "words": []},
            ],
        }

    transcribe_module.ModelHolder = ModelHolder
    package = types.ModuleType("mlx_whisper")
    package.transcribe = transcribe
    monkeypatch.setitem(sys.modules, "mlx", mlx)
    monkeypatch.setitem(sys.modules, "mlx.core", core)
    monkeypatch.setitem(sys.modules, "mlx_whisper", package)
    monkeypatch.setitem(sys.modules, "mlx_whisper.transcribe", transcribe_module)
    return calls


def test_mlx_engine_transcribes_with_progress_and_real_timings(fake_mlx, monkeypatch, tmp_path):
    # Le son : 4 s, avec de la parole de 1 à 3 s seulement (d'après le détecteur, remplacé ici).
    audio = np.zeros(4 * 16000, dtype=np.float32)
    monkeypatch.setattr(engine, "speech_chunks", lambda a: [(16000, 48000)])
    mlx_engine = engine.MlxEngine()
    model = mlx_engine.load("base", tmp_path / "base-mlx")
    assert model == f"modèle {tmp_path / 'base-mlx'} float16" and mlx_engine.device == "mlx"
    progress = []
    words, language = mlx_engine.transcribe(model, audio, "", progress.append, threading.Event(), "Hotuarii")
    assert language == "fr"
    assert [w.text for w in words] == ["bonjour", "tout", "le", "monde."]
    assert [round(w.start, 2) for w in words] == [1.0, 1.5, 2.0, 2.5]  # horaires dans le fichier d'origine
    assert [w.probability for w in words] == [0.9, 0.7, 1.0, 1.0]
    assert progress == [0.4, 1.0, 1.0]
    assert len(fake_mlx["audio"]) == 32000  # seul le passage de parole est transcrit
    options = fake_mlx["options"]
    assert options["path_or_hf_repo"] == str(tmp_path / "base-mlx")
    assert options["language"] is None and options["word_timestamps"] is True
    assert options["initial_prompt"] == "Hotuarii"
    assert options["task"] == "transcribe"
    assert sys.modules["mlx_whisper.transcribe"].tqdm.tqdm is None  # la barre d'origine est remise en place


def test_mlx_engine_can_be_cancelled(fake_mlx, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "speech_chunks", lambda a: [(0, 16000)])
    cancel = threading.Event()
    cancel.set()
    mlx_engine = engine.MlxEngine()
    model = mlx_engine.load("base", tmp_path / "base-mlx")
    with pytest.raises(engine.TranscriptionCancelled):
        mlx_engine.transcribe(model, np.zeros(16000, dtype=np.float32), "fr", lambda f: None, cancel)


def test_mlx_engine_gives_no_words_for_silence(fake_mlx, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "speech_chunks", lambda a: [])
    mlx_engine = engine.MlxEngine()
    model = mlx_engine.load("base", tmp_path / "base-mlx")
    result = mlx_engine.transcribe(model, np.zeros(16000, dtype=np.float32), "fr", lambda f: None, threading.Event())
    assert result == ([], "fr")


def test_speech_only_audio_keeps_the_real_timings():
    mapping = [(1.0, 2.0, 0.0), (5.0, 6.0, 1.0)]
    assert engine.original_time(0.5, mapping) == 1.5
    assert engine.original_time(1.2, mapping) == pytest.approx(5.2)
    assert engine.original_time(2.5, mapping) == 6.0  # au-delà : borné à la fin du passage
    assert engine.original_time(0.3, []) == 0.3
    audio = np.arange(10, dtype=np.float32)
    speech, mapping = engine.keep_speech(audio, [(2, 4), (7, 9)])
    assert speech.tolist() == [2, 3, 7, 8]
    assert mapping == [(2 / 16000, 4 / 16000, 0.0), (7 / 16000, 9 / 16000, 2 / 16000)]


def test_speech_detector_runs_on_real_audio():
    rng = np.random.default_rng(0)
    audio = np.zeros(3 * 16000, dtype=np.float32)
    audio[16000:32000] = rng.normal(0, 0.3, 16000).astype(np.float32)
    chunks = engine.speech_chunks(audio)
    assert all(isinstance(a, int) and isinstance(b, int) and a < b for a, b in chunks)


def test_model_is_reloaded_once_the_nvidia_libraries_arrive(tmp_path, monkeypatch):
    """Transcription faite par le processeur, puis « Accélération NVIDIA »
    installée depuis l'accueil : au calcul suivant, le modèle est rechargé
    (pour essayer la carte graphique) sans redémarrer l'application."""
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    loads = []

    class FakeModel:
        def __init__(self, path, device="cpu", **kwargs):
            loads.append(device)

    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = FakeModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    monkeypatch.setattr(engine, "_cuda_available", lambda: False)
    whisper = engine.WhisperEngine()
    whisper.load("base", tmp_path / "base")
    whisper.load("base", tmp_path / "base")
    assert loads == ["cpu"]  # le même modèle n'est pas rechargé
    folder = tmp_path / models.NVIDIA_ID
    folder.mkdir()
    for name in ("cublas64_12.dll", "cudnn64_9.dll"):
        (folder / name).write_bytes(b"x")
    whisper.load("base", tmp_path / "base")
    whisper.load("base", tmp_path / "base")
    assert loads == ["cpu", "cpu"]  # rechargé une fois, les bibliothèques étant arrivées


def test_mlx_engine_can_translate(fake_mlx, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "speech_chunks", lambda a: [(0, 16000)])
    mlx_engine = engine.MlxEngine()
    model = mlx_engine.load("base", tmp_path / "base-mlx")
    mlx_engine.transcribe(model, np.zeros(16000, dtype=np.float32), "fr", lambda f: None, threading.Event(), translate=True)
    assert fake_mlx["options"]["task"] == "translate"


def test_graphics_card_note_is_computed_only_when_asked(monkeypatch):
    """Le moteur se crée sans chercher la carte NVIDIA (ce qui peut prendre du
    temps) : la remarque est calculée à la première demande."""
    asked = []
    monkeypatch.setattr(acceleration, "nvidia_supported", lambda: asked.append(1) or False)
    whisper = engine.WhisperEngine()
    assert asked == []
    assert whisper.device_note == "" and asked == [1]


def test_graphics_card_failures_are_recognised():
    assert engine.gpu_failure(RuntimeError("CUDA failed with error out of memory"))
    assert engine.gpu_failure(RuntimeError("cuBLAS failed with status CUBLAS_STATUS_ALLOC_FAILED"))
    assert engine.gpu_failure(RuntimeError("cuDNN failed with status CUDNN_STATUS_EXECUTION_FAILED"))
    assert not engine.gpu_failure(RuntimeError("fichier abîmé"))
    assert not engine.gpu_failure(ValueError("CUDA"))

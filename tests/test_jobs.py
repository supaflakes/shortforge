"""Transcriptions gardées en mémoire : rien n'est arrêté ni effacé en plein calcul."""

from pathlib import Path

import pytest

from autotranscript import jobs as jobs_module
from autotranscript.jobs import Job, JobManager, JobOptions


class FakeRender:
    def __init__(self, status):
        self.status = status
        self.cancel_event = jobs_module.threading.Event()


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(jobs_module, "create_engine", lambda: None)
    manager = JobManager(downloads=None)
    yield manager
    manager.cleanup()


def finished(manager, name, render=None):
    job = manager.create(name, JobOptions(model_id="base"), Path(__file__))
    job.status = "termine"
    job.render = render
    return job


def test_rendering_job_keeps_its_files_and_its_place(manager):
    rendering = finished(manager, "rendu.mp4", FakeRender("en_cours"))
    older = finished(manager, "ancien.mp4")
    for i in range(jobs_module.MAX_JOBS_KEPT + 2):
        finished(manager, f"autre-{i}.mp4")
    # La vidéo en cours de création n'est ni arrêtée, ni privée de ses fichiers.
    assert manager.get(rendering.id) is rendering
    assert not rendering.render.cancel_event.is_set()
    assert rendering.work_dir.is_dir()
    # Les autres transcriptions anciennes sont oubliées comme avant.
    assert manager.get(older.id) is None and older.cancel_event.is_set()
    assert len(manager._jobs) == jobs_module.MAX_JOBS_KEPT


def test_finished_render_no_longer_protects_the_job(manager):
    done = finished(manager, "rendu.mp4", FakeRender("termine"))
    for i in range(jobs_module.MAX_MEDIA_KEPT):
        finished(manager, f"autre-{i}.mp4")
    assert manager.get(done.id) is done
    assert not done.work_dir.exists()  # fichiers de travail effacés : recréés au besoin (video.prepare)


# --------------------------------------------------------------------------
# File d'attente : plusieurs fichiers transcrits l'un après l'autre
# --------------------------------------------------------------------------


def test_queue_runs_jobs_one_by_one_in_order(manager, monkeypatch):
    order = []
    release = jobs_module.threading.Event()

    def fake_pipeline(job):
        order.append(job.source_name)
        if job.source_name == "a.mp4":
            release.wait(5)  # le premier fichier prend son temps : les autres attendent leur tour
        return "texte"

    monkeypatch.setattr(manager, "_pipeline", fake_pipeline)
    monkeypatch.setattr(jobs_module.history, "save", lambda job: None)
    created = [manager.create(name, JobOptions(model_id="base"), Path(__file__)) for name in ("a.mp4", "b.mp4", "c.mp4")]
    for job in created:
        job.queued = True
        manager.start(job)
    manager.cancel(created[2])  # pas encore commencé : annulé tout de suite
    assert created[2].status == "annule"
    assert created[1].status == "en_attente"
    release.set()
    for _ in range(100):
        if created[1].status == "termine":
            break
        jobs_module.time.sleep(0.05)
    assert order == ["a.mp4", "b.mp4"]
    assert [job.status for job in created] == ["termine", "termine", "annule"]
    assert manager.queue() == created
    manager.clear_queue()
    assert manager.queue() == []


def test_queued_jobs_are_not_forgotten(manager):
    queued = finished(manager, "file.mp4")
    queued.queued = True
    for i in range(jobs_module.MAX_JOBS_KEPT + 2):
        finished(manager, f"autre-{i}.mp4")
    assert manager.get(queued.id) is queued  # toujours dans la file d'attente de l'accueil


def test_busy_with_counts_the_waiting_files(manager):
    assert manager.busy_with() is None
    first = manager.create("a.mp4", JobOptions(model_id="base"), Path(__file__))
    assert manager.busy_with() == "La transcription de « a.mp4 » est en cours."
    manager.create("b.mp4", JobOptions(model_id="base"), Path(__file__))
    assert manager.busy_with() == "2 transcriptions sont en cours ou en attente."
    first.status = "termine"
    from autotranscript import i18n
    i18n.set_language("en")  # la question avant de fermer suit la langue de la page
    assert manager.busy_with() == "The transcription of “b.mp4” is in progress."


def test_turbo_refuses_to_translate(manager, monkeypatch):
    monkeypatch.setattr(jobs_module.models, "is_installed", lambda model_id: True)
    job = manager.create("a.mp4", JobOptions(model_id="large-v3-turbo", translate=True), Path(__file__))
    manager._run(job)
    assert job.status == "erreur"
    assert "ne sait pas traduire" in job.error


def test_waiting_video_project_cancelled_then_transcribed_runs_once(manager, monkeypatch):
    """Une vidéo ouverte sans transcription, mise en file puis annulée, redevient
    le projet qu'elle était ; transcrite ensuite, elle ne l'est qu'une fois."""
    from autotranscript.transcript import Transcript

    runs = []
    monkeypatch.setattr(manager, "_pipeline", lambda job: runs.append(job.id) or Transcript("v.mp4", "fr", 1.0, "T"))
    monkeypatch.setattr(jobs_module.history, "save", lambda job: None)
    busy = manager.create("long.mp4", JobOptions(model_id="base"), Path(__file__))
    placeholder = Transcript("v.mp4", "", 1.0, "")
    job = manager.create("v.mp4", JobOptions(model_id="base"), Path(__file__))
    job.transcript, job.transcribed, job.status = placeholder, False, "termine"
    with manager._run_lock:  # une autre transcription occupe le moteur : la vidéo attend son tour
        manager.start(busy)
        manager.transcribe(job, JobOptions(model_id="base"))
        manager.cancel(job)
        assert job.status == "termine" and job.transcript is placeholder and not job.transcribed
        manager.transcribe(job, JobOptions(model_id="base"))
    for _ in range(100):
        if job.transcribed and manager._waiting.empty():
            break
        jobs_module.time.sleep(0.05)
    jobs_module.time.sleep(0.2)
    assert runs.count(job.id) == 1 and job.transcribed and job.status == "termine"


def test_queued_job_keeps_its_media(manager):
    queued = finished(manager, "file.mp4")
    queued.queued = True
    for i in range(jobs_module.MAX_MEDIA_KEPT + 1):
        finished(manager, f"autre-{i}.mp4")
    assert queued.work_dir.is_dir()  # pas supprimé : la série de vidéos peut encore en avoir besoin


def test_graphics_card_failure_falls_back_to_the_processor(manager, monkeypatch, tmp_path):
    """La carte NVIDIA manque de mémoire pendant la transcription : le modèle
    est rechargé sur le processeur et la transcription aboutit."""
    import numpy as np

    from autotranscript.transcript import Word

    class FakeWhisper:
        device, device_note = "cuda", ""

        def __init__(self):
            self.loads = []

        def load(self, model_id, path, cpu=False):
            self.loads.append(cpu)
            if cpu:
                self.device = "cpu"
            return "modèle-" + self.device

        def transcribe(self, model, audio, language, update, cancel, hotwords, translate=False):
            if model == "modèle-cuda":
                raise RuntimeError("CUDA failed with error out of memory")
            return [Word(0.0, 0.5, "Bonjour")], "fr"

    manager.whisper = FakeWhisper()
    monkeypatch.setattr(jobs_module.models, "is_installed", lambda model_id: True)
    monkeypatch.setattr(jobs_module, "decode_audio", lambda path, update=None: np.zeros(16000, dtype=np.float32))
    monkeypatch.setattr(jobs_module, "detect_speech", lambda audio, update, cancel: [(0.0, 0.5)])
    monkeypatch.setattr(jobs_module, "probe", lambda path: None)
    monkeypatch.setattr(jobs_module.history, "save", lambda job: None)
    job = manager.create("a.wav", JobOptions(model_id="base"), Path(__file__))
    manager._run(job)
    assert job.status == "termine", job.error
    assert [w.text for w in job.transcript.words] == ["Bonjour"]
    assert manager.whisper.loads == [False, True] and manager.whisper.device == "cpu"
    assert "processeur" in manager.whisper.device_note


def test_other_errors_are_not_retried_on_the_processor(manager, monkeypatch):
    import numpy as np

    class FakeWhisper:
        device, device_note = "cuda", ""

        def load(self, model_id, path, cpu=False):
            assert not cpu
            return "modèle"

        def transcribe(self, *args, **kwargs):
            raise RuntimeError("fichier abîmé")

    manager.whisper = FakeWhisper()
    monkeypatch.setattr(jobs_module.models, "is_installed", lambda model_id: True)
    monkeypatch.setattr(jobs_module, "decode_audio", lambda path, update=None: np.zeros(16000, dtype=np.float32))
    monkeypatch.setattr(jobs_module, "probe", lambda path: None)
    job = manager.create("a.wav", JobOptions(model_id="base"), Path(__file__))
    manager._run(job)
    assert job.status == "erreur" and "abîmé" in job.error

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

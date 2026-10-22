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

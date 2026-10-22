"""Tests du serveur local : protections, validation des demandes, état des transcriptions."""

import pytest
from starlette.testclient import TestClient

from autotranscript import server
from autotranscript.jobs import Job, JobOptions
from autotranscript.transcript import Transcript, Word

HEADERS = {"X-Auto-Transcript": "1"}


@pytest.fixture
def client():
    with TestClient(server.app, base_url="http://127.0.0.1") as client:
        yield client


@pytest.fixture
def finished_job():
    """Une transcription terminée, rangée dans le serveur comme après un vrai calcul."""
    job = Job("Interview.wav", JobOptions(model_id="base"))
    words = [Word(i * 0.5, i * 0.5 + 0.4, t) for i, t in enumerate("Bonjour à tous et merci.".split())]
    job.transcript = Transcript("Interview.wav", "fr", 2.5, "Test", words)
    job.status = "termine"
    job.steps = ["Lecture", "Modèle", "Transcription", "Pauses"]
    job.step_index = 3
    server.jobs._jobs[job.id] = job
    yield job
    server.jobs.discard(job)


def test_actions_need_the_application_header(client):
    assert client.post("/api/jobs?model=base&name=x.wav", content=b"abc").status_code == 403
    assert client.get("/api/info").status_code == 200  # la lecture reste possible


def test_other_hosts_are_refused(client):
    response = client.get("/api/info", headers={"Host": "exemple.com"})
    assert response.status_code == 400


@pytest.mark.parametrize("model_id", ["", "..", "inconnu", "separation-voix"])
def test_job_needs_an_installed_whisper_model(client, model_id):
    response = client.post(f"/api/jobs?model={model_id}&name=x.wav", content=b"abc", headers=HEADERS)
    assert response.status_code == 400
    assert "modèle" in response.json()["error"]


def test_unknown_export_format_is_a_clear_error(client, finished_job):
    response = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "pdf"}, headers=HEADERS)
    assert response.status_code == 400
    assert "pdf" in response.json()["error"]


def test_export_preview_and_file(client, finished_job):
    response = client.post(f"/api/jobs/{finished_job.id}/export",
                           json={"format": "srt", "preview": True, "words_per_subtitle": 2}, headers=HEADERS)
    data = response.json()
    assert data["filename"] == "Interview.srt" and data["longest"] == "et merci."
    assert data["text"].startswith("1\n00:00:00,000 --> ")
    response = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "texte"}, headers=HEADERS)
    assert response.status_code == 200
    assert response.content == "Bonjour à tous et merci.\n".encode("utf-8")
    assert "Interview.txt" in response.headers["content-disposition"]


def test_job_status_lists_the_steps(client, finished_job):
    data = client.get(f"/api/jobs/{finished_job.id}").json()
    assert data["steps"] == ["Lecture", "Modèle", "Transcription", "Pauses"]
    assert data["step_index"] == 3 and data["status"] == "termine"
    assert data["result"]["word_count"] == 5
    assert client.get("/api/jobs/inconnu").status_code == 404


def test_cues_and_review_use_the_transcript(client, finished_job):
    response = client.post(f"/api/jobs/{finished_job.id}/cues",
                           json={"words_per_subtitle": 2, "remove_punctuation": True}, headers=HEADERS)
    cues = response.json()["cues"]
    assert [c["text"] for c in cues] == ["Bonjour", "à tous", "et merci"]
    assert [w["id"] for c in cues for w in c["words"]] == [0, 1, 2, 3, 4]
    assert all(c["speaker"] is None for c in cues)  # pas de séparation des voix
    review = client.get(f"/api/jobs/{finished_job.id}/review").json()
    assert review["doubts"] == [] and isinstance(review["lexicon"], list)


def test_model_in_use_cannot_be_deleted(client):
    job = Job("x.wav", JobOptions(model_id="base"))
    job.status = "en_cours"
    server.jobs._jobs[job.id] = job
    try:
        response = client.delete("/api/models/base", headers=HEADERS)
        assert response.status_code == 409
    finally:
        server.jobs.discard(job)
    assert client.delete("/api/models/inconnu", headers=HEADERS).status_code == 404

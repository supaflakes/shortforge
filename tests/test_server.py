"""Tests du serveur local : protections, validation des demandes, état des transcriptions."""

import subprocess
import threading
import time

import pytest
from starlette.testclient import TestClient

from autotranscript import history, server, video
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


def test_a_slow_graphics_card_check_does_not_block_the_app(client, monkeypatch):
    """Au premier lancement, la vérification de la carte NVIDIA (pour la liste
    des modèles) peut prendre plusieurs secondes : le reste répond pendant ce temps."""
    describe = server.downloads.describe
    monkeypatch.setattr(server.downloads, "describe", lambda: time.sleep(1.5) or describe())
    answers = []
    slow = threading.Thread(target=lambda: answers.append(client.get("/api/models")))
    slow.start()
    time.sleep(0.2)
    started = time.monotonic()
    assert client.get("/api/info").status_code == 200
    assert time.monotonic() - started < 1.0
    slow.join(10)
    assert answers[0].status_code == 200 and isinstance(answers[0].json(), list)


def test_the_graphics_card_is_looked_for_at_startup(monkeypatch):
    looked = threading.Event()
    monkeypatch.setattr(server.acceleration, "nvidia_cards", lambda: looked.set() or [])
    with TestClient(server.app, base_url="http://127.0.0.1"):
        assert looked.wait(5)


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


def test_names_are_kept_with_the_transcription(client, finished_job):
    finished_job.transcript.has_speakers = True
    for i, word in enumerate(finished_job.transcript.words):
        word.speaker = i % 2
    response = client.post(f"/api/jobs/{finished_job.id}/names", json={"names": {"0": " Marie ", "1": "", "x": "y"}},
                           headers=HEADERS)
    assert response.status_code == 400  # « x » n'est pas un numéro de personne
    response = client.post(f"/api/jobs/{finished_job.id}/names", json={"names": {"0": " Marie ", "1": ""}},
                           headers=HEADERS)
    assert response.json() == {"names": {"0": "Marie"}}
    assert finished_job.names == {0: "Marie"}
    assert client.get(f"/api/jobs/{finished_job.id}").json()["result"]["names"] == {"0": "Marie"}
    # Gardé dans l'historique, avec le texte.
    from autotranscript import history
    assert history.load(finished_job.id)["names"] == {"0": "Marie"}


def test_search_endpoint(client, finished_job):
    data = client.get(f"/api/jobs/{finished_job.id}/search?q=TOUS").json()
    assert [m["text"] for m in data["matches"]] == ["tous"]
    assert data["matches"][0]["start"] == 1.0 and data["matches"][0]["ids"] == [2]
    assert client.get(f"/api/jobs/{finished_job.id}/search?q=").json() == {"matches": []}


def test_media_file_is_served_or_clearly_missing(client, finished_job):
    assert client.get(f"/api/jobs/{finished_job.id}/media").status_code == 404
    finished_job.input_path.write_bytes(b"RIFF" + b"\0" * 40)
    response = client.get(f"/api/jobs/{finished_job.id}/media")
    assert response.status_code == 200 and response.headers["content-type"].startswith("audio/wav")
    assert response.content.startswith(b"RIFF")


def test_history_endpoints(client, finished_job):
    from autotranscript import history
    history.save(finished_job)
    entries = client.get("/api/history").json()["entries"]
    assert [e["id"] for e in entries] == [finished_job.id]
    assert entries[0]["word_count"] == 5 and entries[0]["has_file"] is False
    # Une transcription absente de la mémoire est rouverte depuis l'historique.
    server.jobs.discard(finished_job)
    data = client.get(f"/api/jobs/{finished_job.id}").json()
    assert data["status"] == "termine" and data["result"]["word_count"] == 5 and data["result"]["has_file"] is False
    assert client.delete(f"/api/history/{finished_job.id}", headers=HEADERS).json() == {"ok": True}
    assert client.get("/api/history").json()["entries"] == []
    assert client.get(f"/api/jobs/{finished_job.id}").status_code == 404


def test_edited_subtitles_are_kept_with_the_transcription(client, finished_job):
    cues = [{"start": 0, "end": 1, "text": "Bonjour à", "words": [
        {"id": 0, "start": 0, "end": 0.4, "text": "Bonjour", "color": "#ffe14d"},
        {"id": 1, "start": 0.5, "end": 0.9, "text": "à"}]}]
    response = client.put(f"/api/jobs/{finished_job.id}/cues",
                          json={"cues": cues, "style": {"font": "anton", "size": 0.1}}, headers=HEADERS)
    assert response.json() == {"ok": True, "edited": True}
    result = client.get(f"/api/jobs/{finished_job.id}").json()["result"]
    assert result["cues"][0]["words"][0] == {"id": 0, "start": 0.0, "end": 0.4, "text": "Bonjour", "color": "#FFE14D"}
    assert result["style"]["font"] == "anton" and result["style"]["size"] == 0.1
    saved = history.load(finished_job.id)
    assert saved["cues"][0]["text"] == "Bonjour à" and saved["style"]["font"] == "anton"
    # Plus de corrections (« Recréer ») : le style, lui, reste.
    response = client.put(f"/api/jobs/{finished_job.id}/cues", json={"cues": None}, headers=HEADERS)
    assert response.json() == {"ok": True, "edited": False}
    result = client.get(f"/api/jobs/{finished_job.id}").json()["result"]
    assert result["cues"] is None and result["style"]["font"] == "anton"
    assert client.put(f"/api/jobs/{finished_job.id}/cues", json={"cues": "x"}, headers=HEADERS).status_code == 400
    assert client.put(f"/api/jobs/{finished_job.id}/cues", json=[], headers=HEADERS).status_code == 400


def test_subtitle_text_edits_reach_the_exported_text(client, finished_job):
    url = f"/api/jobs/{finished_job.id}/review"
    # Les sous-titres étaient affichés sans ponctuation : « merci » pour « merci. ».
    data = client.post(url, json={"action": "edit", "ids": [3, 4], "text": "et MERCI", "remove_punctuation": True},
                       headers=HEADERS).json()
    assert [w.text for w in finished_job.transcript.words] == ["Bonjour", "à", "tous", "et", "MERCI."]
    change = data["changes"][0]
    assert change["ids"] == [3, 4] and [w["text"] for w in change["words"]] == ["et", "MERCI"]
    assert change["undo"]["ids"] == [3, 4] and [w["text"] for w in change["undo"]["words"]] == ["et", "merci."]
    assert change["redo"]["words"][1]["text"] == "MERCI." and change["undo"]["after"] == 2
    exported = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "texte"}, headers=HEADERS)
    assert exported.content == "Bonjour à tous et MERCI.\n".encode("utf-8")
    assert history.load(finished_job.id)["transcript"]["words"][4][2] == "MERCI."
    # Annuler, puis rétablir.
    assert client.post(url, json={"action": "restore", "items": [change["undo"]]}, headers=HEADERS).status_code == 200
    assert [w.text for w in finished_job.transcript.words][3:] == ["et", "merci."]
    assert client.post(url, json={"action": "restore", "items": [change["redo"]]}, headers=HEADERS).status_code == 200
    assert [w.text for w in finished_job.transcript.words][3:] == ["et", "MERCI."]
    # Nombre de mots différent : de nouveaux numéros, pour les sous-titres de la page.
    change = client.post(url, json={"action": "edit", "ids": [0], "text": "Bonjour bonjour", "remove_punctuation": True},
                         headers=HEADERS).json()["changes"][0]
    assert [w["text"] for w in change["words"]] == ["Bonjour", "bonjour"] and change["words"][0]["id"] >= 5
    assert change["undo"]["ids"] == [w["id"] for w in change["words"]] and change["undo"]["after"] is None
    response = client.post(url, json={"action": "restore", "items": [{"ids": [999], "words": []}]}, headers=HEADERS)
    assert response.status_code == 409


def test_job_can_read_a_file_where_it_is(client, tmp_path, monkeypatch):
    monkeypatch.setattr(server.models, "is_installed", lambda model_id: model_id == "base")
    started = []
    monkeypatch.setattr(server.jobs, "start", started.append)  # pas de vrai calcul
    response = client.post("/api/jobs", params={"model": "base", "path": str(tmp_path / "absent.mp4")}, headers=HEADERS)
    assert response.status_code == 404 and "introuvable" in response.json()["error"]
    source = tmp_path / "Ma vidéo.mp4"
    source.write_bytes(b"x" * 10)
    response = client.post("/api/jobs", params={"model": "base", "name": "autre.mp4", "path": str(source)},
                           headers=HEADERS)
    assert response.status_code == 200
    job = server.jobs.get(response.json()["id"])
    try:
        assert started == [job]
        assert job.source_path == source.resolve() and job.input_path == source.resolve()
        assert job.source_name == "Ma vidéo.mp4"  # le vrai nom du fichier
        assert not (job.work_dir / "entree.mp4").exists()  # pas de copie
    finally:
        server.jobs.discard(job)
    assert source.exists()


def test_file_info_describes_a_local_file(client, tmp_path):
    assert client.get("/api/file-info", params={"path": "/nulle/part.mp3"}).status_code == 404
    audio = tmp_path / "son.wav"
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "sine=duration=1", str(audio)], check=True)
    data = client.get("/api/file-info", params={"path": str(audio)}).json()
    assert data["kind"] == "audio" and data["readable"] and data["duration"] == pytest.approx(1.0, abs=0.1)
    assert data["name"] == "son.wav" and data["size"] > 0


def test_history_shows_whether_the_file_is_still_there(client, finished_job, tmp_path):
    source = tmp_path / "Interview.wav"
    source.write_bytes(b"x")
    finished_job.source_path = finished_job.input_path = source
    history.save(finished_job)
    server.jobs.discard(finished_job)  # plus en mémoire : seul l'historique sait où est le fichier
    entries = client.get("/api/history").json()["entries"]
    assert entries[0]["has_file"] is True and entries[0]["source_path"] == str(source)
    source.unlink()
    assert client.get("/api/history").json()["entries"][0]["has_file"] is False


def test_encoders_endpoint(client):
    data = client.get("/api/encoders").json()
    assert set(data) == {"hardware", "name"}
    assert data["hardware"] is None or data["hardware"] in video.HARDWARE_ENCODERS


def test_text_endpoint_gives_words_and_paragraphs(client, finished_job):
    finished_job.transcript.has_speakers = True
    for i, word in enumerate(finished_job.transcript.words):
        word.speaker = 0 if i < 3 else 1
    finished_job.names = {1: "Paul"}
    data = client.get(f"/api/jobs/{finished_job.id}/text").json()
    assert data["has_speakers"] is True
    assert [w[3] for w in data["words"]] == "Bonjour à tous et merci.".split()
    assert [w[0] for w in data["words"]] == [0, 1, 2, 3, 4]  # les numéros des mots
    assert [w[4] for w in data["words"]] == [0, 0, 0, 1, 1]
    assert data["paragraphs"] == [{"speaker": 0, "from": 0, "to": 3}, {"speaker": 1, "from": 3, "to": 5}]
    # Deux personnes du même nom : leurs répliques sont fusionnées, comme dans les exports.
    finished_job.names = {0: "Paul", 1: "Paul"}
    data = client.get(f"/api/jobs/{finished_job.id}/text").json()
    assert data["paragraphs"] == [{"speaker": 0, "from": 0, "to": 5}]
    assert client.get("/api/jobs/inconnu/text").status_code == 404


def test_info_and_status_tell_what_does_the_computing(client, finished_job):
    assert client.get("/api/info").json()["engine"] in ("ctranslate2", "mlx")
    data = client.get(f"/api/jobs/{finished_job.id}").json()
    assert data["device"] in ("cpu", "cuda", "mlx") and isinstance(data["device_note"], str)
    models_shown = client.get("/api/models").json()
    nvidia = next(m for m in models_shown if m["id"] == "acceleration-nvidia")
    assert nvidia["kind"] == "cuda" and isinstance(nvidia["available"], bool)


def test_queue_lists_the_queued_files(client, finished_job):
    waiting = Job("Deuxième.wav", JobOptions(model_id="base"))
    waiting.queued = True
    finished_job.queued = True
    server.jobs._jobs[waiting.id] = waiting
    try:
        data = client.get("/api/queue").json()
        assert [(j["name"], j["status"], j["position"]) for j in data["jobs"]] == [
            ("Interview.wav", "termine", 0), ("Deuxième.wav", "en_attente", 1)]
        assert data["busy"] is True and data["jobs"][0]["word_count"] == 5
        assert client.post(f"/api/jobs/{waiting.id}/cancel", headers=HEADERS).json() == {"ok": True}
        assert waiting.status == "annule"  # il attendait son tour : annulé tout de suite
        assert client.post("/api/queue/clear", headers=HEADERS).status_code == 200
        assert client.get("/api/queue").json() == {"jobs": [], "busy": False}
    finally:
        server.jobs.discard(waiting)


def test_a_model_that_cannot_translate_is_refused(client, monkeypatch):
    monkeypatch.setattr(server.models, "is_installed", lambda model_id: True)
    response = client.post("/api/jobs?model=large-v3-turbo&name=x.wav&translate=1", content=b"abc", headers=HEADERS)
    assert response.status_code == 400 and "ne sait pas traduire" in response.json()["error"]
    models = {m["id"]: m for m in client.get("/api/models").json()}
    assert models["large-v3-turbo"]["translates"] is False and models["large-v3"]["translates"] is True


def test_translated_result_names_both_languages(client, finished_job):
    finished_job.transcript.language, finished_job.transcript.translated_from = "en", "fr"
    result = client.get(f"/api/jobs/{finished_job.id}").json()["result"]
    assert (result["language_name"], result["source_language_name"]) == ("anglais", "français")


def test_page_language_for_exports_and_dialogs(client, finished_job):
    from autotranscript import i18n
    finished_job.transcript.has_speakers = True
    for word in finished_job.transcript.words:
        word.speaker = 0
    english = {**HEADERS, "X-Auto-Transcript-Lang": "en"}
    response = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "texte"}, headers=english)
    assert response.content.decode() == "Speaker 1: Bonjour à tous et merci.\n"
    response = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "texte"}, headers=HEADERS)
    assert response.content.decode() == "Personne 1 : Bonjour à tous et merci.\n"
    assert i18n.language() == "fr"
    client.get("/api/info", headers=english)  # la page dit sa langue au démarrage
    assert i18n.language() == "en"
    assert i18n.settings_path().read_text() == "en"  # retenue pour le prochain démarrage


# --------------------------------------------------------------------------
# Module Miniature depuis l'accueil : vidéo ouverte sans transcription
# --------------------------------------------------------------------------


def make_clip(path, seconds=2.0):
    """Petite vidéo de test (mire de couleurs, avec du son)."""
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"testsrc2=size=360x640:rate=25:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def wait_until_done(job_id, timeout=20):
    deadline = time.monotonic() + timeout
    while server.jobs.get(job_id).status in ("en_attente", "en_cours") and time.monotonic() < deadline:
        time.sleep(0.05)
    return server.jobs.get(job_id).status


def test_a_video_opens_for_its_thumbnail_without_transcription(client, tmp_path):
    clip = make_clip(tmp_path / "Ma vidéo.mp4")
    response = client.post("/api/projects", params={"path": str(clip)}, headers=HEADERS)
    job_id = response.json()["id"]
    job = client.get(f"/api/jobs/{job_id}").json()
    result = job["result"]
    assert job["status"] == "termine" and job["name"] == "Ma vidéo.mp4"
    assert result["transcribed"] is False and result["word_count"] == 0 and result["has_file"]
    assert result["video"]["width"] == 360 and result["duration"] == pytest.approx(2.0, abs=0.2)
    # Le module Miniature fonctionne : images proposées ; pas de titre proposé sans transcription.
    assert isinstance(client.get(f"/api/jobs/{job_id}/thumbnail/proposals").json()["frames"], list)
    assert client.get(f"/api/jobs/{job_id}/thumbnail/titles").json() == {"titles": []}
    # Rangée dans les projets récents, comme une vidéo pas encore transcrite.
    entry = next(e for e in client.get("/api/history").json()["entries"] if e["id"] == job_id)
    assert entry["transcribed"] is False and entry["kind"] == "video"
    # La même vidéo, ouverte à nouveau : son projet est repris (pas de doublon).
    again = client.post("/api/projects", params={"path": str(clip)}, headers=HEADERS).json()
    assert again == {"id": job_id, "existing": True}
    server.jobs.discard(server.jobs.get(job_id))
    assert client.get(f"/api/jobs/{job_id}").json()["result"]["transcribed"] is False  # rouverte

    # Envoyée par la page (navigateur), elle aussi.
    response = client.post("/api/projects", params={"name": "envoi.mp4"}, content=clip.read_bytes(), headers=HEADERS)
    assert client.get(f"/api/jobs/{response.json()['id']}").json()["result"]["transcribed"] is False


def test_the_waveform_of_a_video_opened_without_transcription_comes_just_after(client, tmp_path):
    clip = make_clip(tmp_path / "clip.mp4")
    job_id = client.post("/api/projects", params={"path": str(clip)}, headers=HEADERS).json()["id"]
    assert client.get(f"/api/jobs/{job_id}").json()["result"]["peaks"] == []  # ouverte sans attendre
    first = client.get(f"/api/jobs/{job_id}/peaks").json()
    assert first["pending"] or first["peaks"]
    deadline = time.monotonic() + 20
    while (data := client.get(f"/api/jobs/{job_id}/peaks").json())["pending"] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(data["peaks"]) == 1200 and max(data["peaks"]) == 100
    assert client.get(f"/api/jobs/{job_id}").json()["result"]["peaks"] == data["peaks"]
    assert history.load(job_id)["transcript"]["peaks"] == data["peaks"]  # gardée pour la prochaine fois
    server.jobs.discard(server.jobs.get(job_id))
    assert client.get(f"/api/jobs/{job_id}/peaks").json() == {"peaks": data["peaks"], "pending": False}

    # Vidéo sans son : pas de forme d'onde, et pas de nouvel essai à chaque demande.
    silent = tmp_path / "muette.mp4"
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc2=size=360x640:rate=25:duration=1", "-pix_fmt", "yuv420p", str(silent)], check=True)
    job_id = client.post("/api/projects", params={"path": str(silent)}, headers=HEADERS).json()["id"]
    deadline = time.monotonic() + 20
    while (data := client.get(f"/api/jobs/{job_id}/peaks").json())["pending"] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert data == {"peaks": [], "pending": False}
    assert client.get(f"/api/jobs/{job_id}/peaks").json() == {"peaks": [], "pending": False}
    server.jobs.discard(server.jobs.get(job_id))


def test_the_thumbnail_needs_a_video(client, tmp_path):
    sound = tmp_path / "son.wav"
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "sine=duration=1", str(sound)], check=True)
    response = client.post("/api/projects", params={"path": str(sound)}, headers=HEADERS)
    assert response.status_code == 400 and "besoin d'une vidéo" in response.json()["error"]
    response = client.post("/api/projects", params={"path": str(tmp_path / "absente.mp4")}, headers=HEADERS)
    assert response.status_code == 404
    assert client.post("/api/projects", params={"path": str(sound)}).status_code == 403  # sans l'en-tête


def test_the_video_can_be_transcribed_later_in_the_same_project(client, tmp_path, monkeypatch):
    clip = make_clip(tmp_path / "clip.mp4")
    job_id = client.post("/api/projects", params={"path": str(clip)}, headers=HEADERS).json()["id"]
    server.jobs.get(job_id).thumbnail = {"time": 1.0}  # une miniature déjà commencée
    monkeypatch.setattr(server.models, "is_installed", lambda model_id: True)

    # Échec : le projet reste tel qu'il était (vidéo, miniature), avec le message.
    def broken(job):
        raise RuntimeError("Le modèle a planté.")

    monkeypatch.setattr(server.jobs, "_pipeline", broken)
    assert client.post(f"/api/jobs/{job_id}/transcribe", params={"model": "large-v3-turbo"},
                       headers=HEADERS).json() == {"id": job_id}
    assert wait_until_done(job_id) == "termine"
    result = client.get(f"/api/jobs/{job_id}").json()["result"]
    assert result["transcribed"] is False and result["transcribe_error"] == "Le modèle a planté."
    assert result["has_file"] and result["video"] is not None and result["thumbnail"] == {"time": 1.0}

    def pipeline(job):
        words = [Word(i * 0.4, i * 0.4 + 0.3, t) for i, t in enumerate("Voici ma super astuce du jour !".split())]
        return Transcript(job.source_name, "fr", 2.0, "Test", words)

    monkeypatch.setattr(server.jobs, "_pipeline", pipeline)
    client.post(f"/api/jobs/{job_id}/transcribe", params={"model": "large-v3-turbo", "language": "fr"}, headers=HEADERS)
    assert wait_until_done(job_id) == "termine"
    result = client.get(f"/api/jobs/{job_id}").json()["result"]
    assert result["transcribed"] is True and result["transcribe_error"] == "" and result["word_count"] == 7
    assert result["thumbnail"] == {"time": 1.0}  # même projet : la miniature est gardée
    assert client.get(f"/api/jobs/{job_id}/thumbnail/titles").json()["titles"]
    entry = next(e for e in client.get("/api/history").json()["entries"] if e["id"] == job_id)
    assert entry["transcribed"] is True and entry["word_count"] == 7
    response = client.post(f"/api/jobs/{job_id}/transcribe", params={"model": "large-v3-turbo"}, headers=HEADERS)
    assert response.status_code == 400 and "déjà transcrite" in response.json()["error"]
    server.jobs.discard(server.jobs.get(job_id))


def test_the_video_can_be_replaced_by_a_new_version_of_the_same_edit(client, tmp_path):
    clip = make_clip(tmp_path / "clip.mp4")
    job_id = client.post("/api/projects", params={"path": str(clip)}, headers=HEADERS).json()["id"]
    job = server.jobs.get(job_id)
    job.transcribed = True
    words = [Word(0.2, 0.6, "Bonjour"), Word(0.7, 1.2, "tout")]
    job.transcript = Transcript("clip.mp4", "fr", 2.0, "Test", words)
    cues = [{"start": 0.2, "end": 1.2, "text": "BONJOUR TOUT LE MONDE"}]
    assert client.put(f"/api/jobs/{job_id}/cues", json={"cues": cues, "style": {}}, headers=HEADERS).status_code == 200
    job.thumbnail = {"time": 1.0}
    job.proposals = [{"time": 0.5}]
    before = client.get(f"/api/jobs/{job_id}").json()["result"]["media_version"]

    # Nouvelle version (autre fichier, autre nom), lue là où elle est : le travail est gardé.
    louder = make_clip(tmp_path / "clip plus fort.mp4")
    response = client.post(f"/api/jobs/{job_id}/replace-video", params={"path": str(louder)}, headers=HEADERS)
    assert response.json() == {"id": job_id}
    result = client.get(f"/api/jobs/{job_id}").json()["result"]
    assert result["source_path"] == str(louder) and result["has_file"]
    assert result["cues"][0]["text"] == "BONJOUR TOUT LE MONDE" and result["word_count"] == 2
    assert result["thumbnail"] == {"time": 1.0} and result["peaks"]
    assert result["media_version"] and result["media_version"] != before
    assert job.proposals is None  # images de la miniature : reprises dans la nouvelle vidéo
    assert history.load(job_id)["source_path"] == str(louder)  # retrouvée à la prochaine ouverture

    # Durée différente : refusé, sauf si l'utilisateur confirme.
    longer = make_clip(tmp_path / "plus longue.mp4", seconds=4.0)
    response = client.post(f"/api/jobs/{job_id}/replace-video", params={"path": str(longer)}, headers=HEADERS)
    assert response.status_code == 409 and response.json()["mismatch"]
    assert response.json()["new_duration"] == pytest.approx(4.0, abs=0.2)
    assert server.jobs.get(job_id).input_path == louder
    response = client.post(f"/api/jobs/{job_id}/replace-video", params={"path": str(longer), "force": "1"},
                           headers=HEADERS)
    assert response.status_code == 200 and server.jobs.get(job_id).input_path == longer

    # Envoyée par la page (navigateur) : copiée dans le dossier de travail.
    response = client.post(f"/api/jobs/{job_id}/replace-video", params={"name": "v2.mp4", "force": "1"},
                           content=clip.read_bytes(), headers=HEADERS)
    assert response.status_code == 200
    assert job.source_path is None and job.input_path.parent == job.work_dir and job.input_path.exists()
    assert client.get(f"/api/jobs/{job_id}/media").status_code == 200

    # Pas une vidéo : refusé clairement, le projet ne change pas.
    sound = tmp_path / "son.wav"
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "sine=duration=2", str(sound)], check=True)
    response = client.post(f"/api/jobs/{job_id}/replace-video", params={"path": str(sound)}, headers=HEADERS)
    assert response.status_code == 400 and "pas une vidéo" in response.json()["error"]
    assert job.input_path.exists()
    server.jobs.discard(server.jobs.get(job_id))


def test_other_websites_cannot_use_the_api_even_to_read(client, tmp_path):
    """Un autre site ouvert dans le navigateur ne peut rien demander à l'application,
    pas même une lecture (il pourrait sinon lui faire ouvrir le fichier de son choix)."""
    audio = tmp_path / "son.wav"
    audio.write_bytes(b"x")
    params = {"path": str(audio)}
    for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                    {"Origin": "https://exemple.com"}, {"Origin": "http://127.0.0.1:9999"}, {"Origin": "null"}):
        assert client.get("/api/file-info", params=params, headers=headers).status_code == 403, headers
        assert client.get("/api/history", headers=headers).status_code == 403, headers
    # La page elle-même (même site) et la fenêtre de l'application passent.
    for headers in ({"Sec-Fetch-Site": "same-origin", "Origin": "http://127.0.0.1"}, {"Sec-Fetch-Site": "none"},
                    {"Origin": "http://localhost"}, {}):
        assert client.get("/api/history", headers=headers).status_code == 200, headers
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200  # la page, pas l'API


@pytest.mark.parametrize("path", ["\\\\serveur\\partage\\x.mp4", "//serveur/partage/x.mp4"])
def test_file_info_never_reaches_the_network(client, path, monkeypatch):
    looked = []
    monkeypatch.setattr(server.Path, "is_file", lambda self: looked.append(self) or True)
    assert client.get("/api/file-info", params={"path": path}).status_code == 404
    assert looked == []


def test_huge_numbers_are_a_clear_error(client, finished_job):
    for body in ('{"format": "srt", "words_per_subtitle": 1e999}', '{"format": "srt", "max_chars": Infinity}'):
        response = client.post(f"/api/jobs/{finished_job.id}/export", content=body,
                               headers={**HEADERS, "Content-Type": "application/json"})
        assert response.status_code == 400, response.text


def test_export_preview_gives_the_longest_subtitle(client, finished_job):
    data = client.post(f"/api/jobs/{finished_job.id}/export", json={"format": "srt", "preview": True},
                       headers=HEADERS).json()
    assert data["longest"] and data["text"].startswith("1\n")


def test_a_second_batch_request_is_refused_until_the_first_is_read(client):
    """La série est réservée avant même la lecture de la demande ; une demande
    invalide la libère."""
    assert not server.batch.running
    assert client.post("/api/batch", content=b"{pas du json", headers=HEADERS).status_code == 400
    assert not server.batch.running
    server.batch.running = True
    try:
        assert client.post("/api/batch", json={}, headers=HEADERS).status_code == 409
    finally:
        server.batch.running = False


def test_deleting_a_model_does_not_block_the_server(client, monkeypatch):
    """Le moteur peut être occupé à charger un modèle : la suppression attend à
    côté, le reste de l'application répond."""
    release = threading.Event()
    monkeypatch.setattr(server.jobs.whisper, "unload", lambda model_id: release.wait(5))
    monkeypatch.setattr(server.downloads, "delete", lambda model_id: None)
    answers = []
    slow = threading.Thread(target=lambda: answers.append(client.delete("/api/models/base", headers=HEADERS)))
    slow.start()
    time.sleep(0.2)
    started = time.monotonic()
    assert client.get("/api/info").status_code == 200
    assert time.monotonic() - started < 1.0
    release.set()
    slow.join(10)
    assert answers[0].status_code == 200

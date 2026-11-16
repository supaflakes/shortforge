"""Tests de l'historique, de la recherche, de la forme d'onde et des couleurs par personne."""

import numpy as np
import pytest

from autotranscript import history, review, server
from autotranscript.audio import peaks
from autotranscript.exporters import Cue, CueWord
from autotranscript.jobs import Job, JobOptions
from autotranscript.subtitles import SPEAKER_COLORS, SubtitleStyle, build_ass, cue_color, cues_from_json
from autotranscript.transcript import Transcript, Word
from autotranscript.video import AudioInfo, VideoInfo


def make_job(name="Interview.mp4", video=True):
    job = Job(name, JobOptions(model_id="base"))
    words = [Word(i * 0.5, i * 0.5 + 0.4, t, speaker=i % 2, probability=0.9 if i else 0.4)
             for i, t in enumerate("Bonjour Marie, on part à Papeete demain.".split())]
    job.transcript = Transcript(name, "fr", 4.0, "Whisper Base", words, has_speakers=True)
    job.transcript.speech_regions = [(0.0, 4.0)]
    job.transcript.peaks = [10, 50, 100]
    if video:
        job.video = VideoInfo(1080, 1920, 4.0, 30.0, "h264", "yuv420p", ["aac"], ".mp4")
    else:
        job.audio = AudioInfo(4.0, "mp3", ".mp3")
    job.names = {0: "Marie"}
    job.status, job.started_at, job.finished_at = "termine", 100.0, 160.0
    return job


def test_peaks_summarise_the_sound():
    audio = np.zeros(16000, dtype=np.float32)
    audio[8000:12000] = 0.5  # du son au troisième quart seulement
    assert peaks(audio, 4) == [0, 0, 100, 0]
    assert peaks(np.zeros(0, dtype=np.float32)) == []
    assert len(peaks(np.ones(5, dtype=np.float32), 1200)) == 5


def test_transcript_round_trip():
    job = make_job()
    review.check(job.transcript, [1])
    data = history.transcript_to_dict(job.transcript)
    back = history.transcript_from_dict(data)
    assert [(w.text, w.speaker, w.checked, w.id) for w in back.words] == \
        [(w.text, w.speaker, w.checked, w.id) for w in job.transcript.words]
    assert back.peaks == [10, 50, 100] and back.speech_regions == [(0.0, 4.0)]
    assert back.next_id == job.transcript.next_id and back.has_speakers


def test_history_saves_lists_and_prunes(isolated_data_dir):
    jobs = [make_job(f"Fichier {i}.mp4") for i in range(3)]
    for i, job in enumerate(jobs):
        job.created_at = 1000.0 + i
        history.save(job)
    entries = history.list_entries()
    assert [e["name"] for e in entries] == ["Fichier 2.mp4", "Fichier 1.mp4", "Fichier 0.mp4"]
    assert entries[0]["word_count"] == 7 and entries[0]["kind"] == "video" and entries[0]["speakers"] == 2
    loaded = history.load(jobs[1].id)
    assert loaded["names"] == {"0": "Marie"} and loaded["video"]["width"] == 1080
    assert history.load("../index") is None and history.load("inconnu") is None
    # Une miniature importée est rangée avec le projet, et supprimée avec lui.
    history.save_image(jobs[0].id, b"\xff\xd8\xffjpeg", "jpg")
    history.save_image(jobs[1].id, b"\xff\xd8\xffjpeg", "jpg")
    history.save_image(jobs[1].id, b"\x89PNG\r\n\x1a\npng", "png")  # remplace la précédente
    assert history.image_path(jobs[1].id).name == f"{jobs[1].id}-miniature.png"
    assert sorted(p.name for p in isolated_data_dir.glob(f"{jobs[1].id}-*")) == [f"{jobs[1].id}-miniature.png"]
    assert history.image_path(jobs[2].id) is None
    with pytest.raises(ValueError):
        history.save_image(jobs[2].id, b"GIF89a", "gif")
    history.delete(jobs[1].id)
    assert [e["id"] for e in history.list_entries()] == [jobs[2].id, jobs[0].id]
    assert history.image_path(jobs[1].id) is None
    # Au-delà de la limite, les plus anciennes disparaissent.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(history, "MAX_ENTRIES", 2)
        extra = make_job("Fichier 9.mp4")
        extra.created_at = 2000.0
        history.save(extra)
    assert [e["name"] for e in history.list_entries()] == ["Fichier 9.mp4", "Fichier 2.mp4"]
    assert not history.entry_path(jobs[0].id).exists() and history.image_path(jobs[0].id) is None


def test_restored_job_keeps_text_but_not_the_file():
    job = make_job(video=False)
    history.save(job)
    restored = server.jobs.restore(job.id)
    try:
        assert restored is not None and restored.id == job.id and restored.status == "termine"
        assert [w.text for w in restored.transcript.words] == [w.text for w in job.transcript.words]
        assert restored.audio.codec == "mp3" and restored.video is None and restored.names == {0: "Marie"}
        assert not restored.input_path.exists()
        assert server.jobs.restore(job.id) is restored  # déjà en mémoire : le même objet
        result = server._result(restored)
        assert result["has_file"] is False and result["audio"]["playable"] is False
        assert result["names"] == {"0": "Marie"} and result["peaks"] == [10, 50, 100]
    finally:
        server.jobs.discard(restored)
    assert server.jobs.restore("inconnu") is None


def test_search_ignores_case_and_accents():
    words = make_job().transcript.words
    found = review.search(words, "papeet")
    assert [m["text"] for m in found] == ["Papeete"] and found[0]["ids"] == [5]
    assert found[0]["before"] == "Bonjour Marie, on part à" and found[0]["after"] == "demain."
    assert [m["text"] for m in review.search(words, "On PART")] == ["on part"]
    assert [m["text"] for m in review.search(words, "part à pap")] == ["part à Papeete"]
    assert review.search(words, "absent") == [] and review.search(words, "  ") == []
    assert len(review.search(words, "a", limit=2)) == 2


def test_speaker_colours_in_the_video():
    style = SubtitleStyle.from_dict({"by_speaker": True, "speaker_colors": ["#FF0000", "pas une couleur"],
                                     "highlight": "none"})

    assert style.speaker_colors[:3] == ["#FF0000", SPEAKER_COLORS[1], SPEAKER_COLORS[2]]
    first = Cue(0, 1, "a", [CueWord(0, 1, "a")], speaker=0)
    second = Cue(1, 2, "b", [CueWord(1, 2, "b")], speaker=1)
    nobody = Cue(2, 3, "c", [CueWord(2, 3, "c")])
    assert cue_color(first, style) == "#FF0000" and cue_color(second, style) == SPEAKER_COLORS[1]
    assert cue_color(nobody, style) == style.color
    lines = [line for line in build_ass([first, second], style, 1080, 1920).splitlines() if line.startswith("Dialogue")]
    assert "\\1c&H000000FF" in lines[0] and "\\1c&H004DE1FF" in lines[1]  # rouge, puis jaune
    plain = SubtitleStyle.from_dict({"by_speaker": False})
    assert cue_color(second, plain) == plain.color


def test_history_keeps_subtitles_style_and_the_source_file(tmp_path):
    job = make_job()
    source = tmp_path / "Interview.mp4"
    source.write_bytes(b"video")
    job.source_path = job.input_path = source  # fichier lu là où il est
    job.cues = cues_from_json([{"start": 0, "end": 1, "text": "Bonjour Marie", "speaker": 0, "words": [
        {"id": 0, "start": 0, "end": 0.4, "text": "Bonjour", "color": "#ff0000"},
        {"id": 1, "start": 0.5, "end": 0.9, "text": "Marie"}]}], 4.0)
    job.style = SubtitleStyle.from_dict({"font": "anton", "color": "#112233"}).to_dict()
    history.save(job)
    assert history.list_entries()[0]["source_path"] == str(source)
    restored = server.jobs.restore(job.id)
    try:
        assert restored.source_path == source and restored.input_path == source
        assert [(w.id, w.color) for w in restored.cues[0].words] == [(0, "#FF0000"), (1, "")]
        assert restored.style["font"] == "anton" and restored.style["color"] == "#112233"
        result = server._result(restored)
        assert result["has_file"] is True and result["video"]["playable"] is True
        assert result["cues"][0]["words"][0]["color"] == "#FF0000" and result["style"]["font"] == "anton"
        assert result["source_path"] == str(source)
    finally:
        server.jobs.discard(restored)
    assert source.exists()  # jamais supprimé par l'application
    # Fichier déplacé : la transcription s'ouvre en texte seul, avec ses sous-titres.
    source.unlink()
    restored = server.jobs.restore(job.id)
    try:
        assert restored.source_path is None and not restored.input_path.exists()
        assert server._result(restored)["has_file"] is False
        assert restored.cues[0].text == "Bonjour Marie"
    finally:
        server.jobs.discard(restored)


def test_busy_with_describes_the_running_work():
    job = make_job("Film.mp4")
    job.status = "en_cours"
    server.jobs._jobs[job.id] = job
    try:
        assert server.jobs.busy_with() == "La transcription de « Film.mp4 » est en cours."
        job.status = "termine"
        assert server.jobs.busy_with() is None
        from autotranscript import video as video_module
        job.render = video_module.Render(job.work_dir / "sortie.mp4")
        job.render.status = "en_cours"
        assert server.jobs.busy_with() == "La vidéo sous-titrée de « Film.mp4 » est en cours de création."
    finally:
        server.jobs.discard(job)


def test_translation_is_remembered():
    job = make_job()
    job.transcript.language, job.transcript.translated_from = "en", "fr"
    history.save(job)
    assert history.list_entries()[0]["translated_from"] == "fr"
    restored = history.transcript_from_dict(history.load(job.id)["transcript"])
    assert (restored.language, restored.translated_from) == ("en", "fr")
    old = history.load(job.id)["transcript"]
    del old["translated_from"]  # transcription enregistrée par une version précédente
    assert history.transcript_from_dict(old).translated_from == ""


def test_reopened_old_project_is_not_deleted_by_its_own_save(isolated_data_dir, monkeypatch):
    """Rouvrir le plus ancien projet (liste pleine) puis le modifier : il passe
    en tête de la liste au lieu d'être supprimé juste après son enregistrement."""
    monkeypatch.setattr(history, "MAX_ENTRIES", 2)
    old, middle = make_job("Ancien.mp4"), make_job("Milieu.mp4")
    old.created_at, middle.created_at = 1000.0, 2000.0
    history.save(old)
    history.save(middle)
    new = make_job("Nouveau.mp4")
    new.created_at = 3000.0
    history.save(new)  # « Ancien » est le plus ancien : il disparaît
    assert [e["name"] for e in history.list_entries()] == ["Nouveau.mp4", "Milieu.mp4"]
    reopened = server.jobs.restore(middle.id)
    try:
        newest = make_job("Encore plus récent.mp4")
        history.save(newest)
        reopened.names = {0: "Léa"}
        history.save(reopened)  # modifié après : en tête, et toujours là
        assert history.load(middle.id)["names"] == {"0": "Léa"}
        assert [e["name"] for e in history.list_entries()] == ["Milieu.mp4", "Encore plus récent.mp4"]
        assert history.list_entries()[0]["updated_at"] >= history.list_entries()[1]["updated_at"]
    finally:
        server.jobs.discard(reopened)


def test_index_is_rewritten_only_when_the_list_changes(monkeypatch):
    job = make_job()
    history.save(job)
    writes = []
    monkeypatch.setattr(history, "_write_index", lambda entries: writes.append(entries))
    history.save(job)  # rien de changé dans la liste (déjà en tête)
    assert writes == []
    job.names = {0: "Léa"}
    history.save(job)  # le texte change, pas la liste
    assert writes == []
    job.source_name = "Autre nom.mp4"
    history.save(job)
    assert len(writes) == 1 and writes[0][0]["name"] == "Autre nom.mp4"


def test_delete_refuses_strange_names(isolated_data_dir):
    outside = isolated_data_dir.parent / "precieux.json"
    outside.write_text("{}", encoding="utf-8")
    history.delete("..\\precieux")
    history.delete("../precieux")
    history.delete("")
    assert outside.exists()


def test_leftover_temporary_files_are_removed(isolated_data_dir):
    job = make_job()
    history.save(job)
    (isolated_data_dir / "index.json.tmp").write_text("[", encoding="utf-8")
    history.remove_leftovers()
    assert not list(isolated_data_dir.glob("*.tmp")) and history.load(job.id) is not None

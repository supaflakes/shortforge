"""Tests de l'historique, de la recherche, de la forme d'onde et des couleurs par personne."""

import numpy as np
import pytest

from autotranscript import history, review, server
from autotranscript.audio import peaks
from autotranscript.exporters import Cue, CueWord
from autotranscript.jobs import Job, JobOptions
from autotranscript.subtitles import SPEAKER_COLORS, SubtitleStyle, build_ass, cue_color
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
    history.delete(jobs[1].id)
    assert [e["id"] for e in history.list_entries()] == [jobs[2].id, jobs[0].id]
    # Au-delà de la limite, les plus anciennes disparaissent.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(history, "MAX_ENTRIES", 2)
        extra = make_job("Fichier 9.mp4")
        extra.created_at = 2000.0
        history.save(extra)
    assert [e["name"] for e in history.list_entries()] == ["Fichier 9.mp4", "Fichier 2.mp4"]
    assert not history.entry_path(jobs[0].id).exists()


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

"""Montage de la vidéo créée : extrait, coupes à la main, zooms, cadrage qui
suit le visage, son, musique de fond, logo, barre de progression, animations."""

import io
import subprocess
import threading
import time
from pathlib import Path

import av
import numpy as np
import pytest

from autotranscript import cuts, subtitles, video
from autotranscript.exporters import Cue, CueWord
from autotranscript.subtitles import SubtitleStyle


def ffmpeg(*args) -> None:
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def make_clip(path: Path, seconds=6.0, sound=True) -> Path:
    """Vidéo grise 640×360 avec un carré blanc au centre et un coin rouge en haut à gauche."""
    picture = (f"color=c=0x404040:size=640x360:rate=25:duration={seconds},"
               "drawbox=x=300:y=160:w=40:h=40:c=white:t=fill,drawbox=x=0:y=0:w=60:h=360:c=red:t=fill")
    audio = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"] if sound else []
    ffmpeg("-f", "lavfi", "-i", picture, *audio, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path))
    return path


def frame_at(path: Path, time_s: float) -> np.ndarray:
    data = subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-ss", f"{time_s}", "-i", str(path),
                           "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"], capture_output=True).stdout
    return decode(data)


def decode(data: bytes) -> np.ndarray:
    with av.open(io.BytesIO(data)) as container:
        return next(container.decode(video=0)).to_ndarray(format="rgb24")


def white_box(image: np.ndarray) -> tuple[int, int, int, int]:
    rows, columns = np.where(image.min(axis=2) > 200)
    return columns.min(), columns.max(), rows.min(), rows.max()


def cue(start=0.5, end=2.0, **more) -> Cue:
    return Cue(start, end, "bonjour", [CueWord(start, end, "bonjour")], **more)


# --------------------------------------------------------------------------
# Calculs
# --------------------------------------------------------------------------


def test_manual_cuts_and_trim():
    assert cuts.manual_spans([[3, 4], [1, 2], [1.5, 2.5]], 10) == [(1.0, 2.5), (3.0, 4.0)]
    assert cuts.manual_spans(None, 10) == []
    with pytest.raises(TypeError):
        cuts.manual_spans([["a", 2]], 10)
    assert cuts.trim_span([2, 8], 10) == (2.0, 8.0)
    assert cuts.trim_span([0, 10], 10) is None and cuts.trim_span(None, 10) is None
    assert cuts.outside((2.0, 8.0), 10) == [(0.0, 2.0), (8.0, 10)]
    assert cuts.combine(10, [(1.0, 2.0)], [(1.5, 3.0)], [(8.0, 10.0)]) == [(1.0, 3.0), (8.0, 10.0)]
    assert cuts.window([(1.0, 3.0), (5.0, 6.0), (9.0, 10.0)], 2.0, 8.0) == [(0.0, 1.0), (3.0, 4.0)]


def test_edit_with_a_trim_is_seen_from_its_start():
    info = video.VideoInfo(640, 360, 10, 25, "h264", "yuv420p", ["aac"], ".mp4")
    edit = video.Edit(removed=((1.0, 3.0), (5.0, 6.0)), trim=(2.0, 8.0), zooms=((1.0, 2.5), (7.0, 9.0)),
                      track=((0.0, 10), (4.0, 50)))
    local, local_info, offset = edit.local(info)
    assert offset == 2.0 and local_info.duration == 6.0 and local.trim is None
    assert local.removed == ((0.0, 1.0), (3.0, 4.0))
    assert local.zooms == ((0.0, 0.5), (5.0, 6.0))
    assert local.track == ((-2.0, 10), (2.0, 50))
    assert edit.output(info).duration == pytest.approx(4.0)


def test_zoom_and_track_follow_the_same_curve_as_ffmpeg():
    zooms = video.merge_zooms([(3.0, 4.0), (1.0, 2.0), (2.1, 2.5)])
    assert zooms == ((1.0, 2.5), (3.0, 4.0))
    assert video.zoom_at(zooms, 0.5) == 1 and video.zoom_at(zooms, 2.0) == pytest.approx(video.ZOOM_SCALE)
    assert 1 < video.zoom_at(zooms, 1.1) < video.ZOOM_SCALE
    assert "clip((t-1.000)/0.25,0,1)" in video.zoom_expression(zooms)
    track = ((0.0, 100), (2.0, 300), (4.0, 300), (6.0, 200))
    assert [video.track_at(track, t) for t in (0, 1, 3, 5, 9)] == [100, 200, 300, 250, 200]
    assert video.track_expression(track) == "100+200*clip((t-(0.000))/2.000,0,1)-100*clip((t-(4.000))/2.000,0,1)"


def test_new_animations_in_the_ass_file():
    style = SubtitleStyle(animation="slide", highlight="none")
    text = subtitles.build_ass([cue()], style, 1080, 1920)
    assert "\\move(540.0," in text and "\\pos(540.0" not in text and subtitles.intro_ms(style) == subtitles.SLIDE_MS
    style = SubtitleStyle(animation="bounce", highlight="none")
    text = subtitles.build_ass([cue()], style, 1080, 1920)
    assert text.count("\\t(") == 3 and subtitles.intro_ms(style) == 3 * subtitles.BOUNCE_STEP_MS
    assert subtitles._scale_tags(1.0, 100, subtitles.BOUNCE_SCALES, 90).startswith("\\fscx118.8")
    assert SubtitleStyle.from_dict({"animation": "bounce"}).animation == "bounce"


def test_progress_bar_event():
    text = subtitles.build_ass([], SubtitleStyle(), 1080, 1920, progress=12.5)
    assert "\\move(-1080,0,0,0)" in text and ",0:00:12.50," in text
    fixed = subtitles.build_ass([], SubtitleStyle(), 1080, 1920, progress=12.5, progress_at=0.25)
    assert "\\pos(-810.0,0)" in fixed


def test_zoom_flag_is_kept_with_the_cue():
    items = [{"start": 0, "end": 1, "text": "a", "zoom": True}, {"start": 1, "end": 2, "text": "b", "zoom": "oui"}]
    result = subtitles.cues_from_json(items, 10)
    assert [c.zoom for c in result] == [True, False]
    assert subtitles.cue_to_json(result[0])["zoom"] is True and "zoom" not in subtitles.cue_to_json(result[1])


# --------------------------------------------------------------------------
# Rendu réel
# --------------------------------------------------------------------------


def test_burn_an_excerpt_with_cuts(tmp_path):
    clip = make_clip(tmp_path / "source.mp4", seconds=8.0)
    info = video.probe(clip)
    edit = video.Edit(removed=((3.0, 4.0),), trim=(2.0, 7.0))
    work = tmp_path / "travail"
    video.burn(clip, work / "sortie.mp4", work, [cue(2.2, 2.8), cue(0.2, 1.0)], SubtitleStyle(), info, edit=edit)
    result = video.probe(work / "sortie.mp4")
    assert result.duration == pytest.approx(4.0, abs=0.15) and result.audio_codecs == ["aac"]
    ass = (work / video.ASS_FILE).read_text(encoding="utf-8")
    assert ass.count("Dialogue:") == 1 and "0:00:00.20,0:00:00.80" in ass  # recalé sur l'extrait


def test_burn_zooms_on_a_strong_moment(tmp_path):
    clip = make_clip(tmp_path / "source.mp4", seconds=3.0)
    info = video.probe(clip)
    work = tmp_path / "travail"
    video.burn(clip, work / "sortie.mp4", work, [], SubtitleStyle(), info, edit=video.Edit(zooms=((1.0, 2.0),)))
    before, during = white_box(frame_at(work / "sortie.mp4", 0.4)), white_box(frame_at(work / "sortie.mp4", 1.6))
    assert before[1] - before[0] == pytest.approx(39, abs=2)
    assert during[1] - during[0] == pytest.approx(40 * video.ZOOM_SCALE - 1, abs=2)
    assert (during[0] + during[1]) / 2 == pytest.approx(319.5, abs=2)  # toujours au centre
    assert video.probe(work / "sortie.mp4").width == 640


def test_burn_follows_the_face(tmp_path):
    clip = make_clip(tmp_path / "source.mp4", seconds=4.0)
    info = video.probe(clip)
    crop = video.vertical_crop(info, 0.5)  # 202 pixels de large, à partir de 219
    work = tmp_path / "travail"
    edit = video.Edit(crop, track=((0.0, 219), (1.0, 219), (3.0, 119)))
    video.burn(clip, work / "sortie.mp4", work, [], SubtitleStyle(), info, edit=edit)
    start, end = white_box(frame_at(work / "sortie.mp4", 0.5)), white_box(frame_at(work / "sortie.mp4", 3.5))
    assert start[0] == pytest.approx(300 - 219, abs=2) and end[0] == pytest.approx(300 - 119, abs=2)


def test_burn_with_better_sound_music_logo_and_progress_bar(tmp_path):
    clip = make_clip(tmp_path / "source.mp4", seconds=4.0)
    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    ffmpeg("-f", "lavfi", "-i", "color=c=0x00ff00:size=80x40", "-frames:v", "1", str(work / video.LOGO_FILE))
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=1.5", str(tmp_path / "musique.mp3"))
    edit = video.Edit(normalize=True, denoise=True, progress=True,
                      logo=video.Logo(video.LOGO_FILE, "br", 0.25), music=video.Music(str(tmp_path / "musique.mp3")))
    style = SubtitleStyle(highlight_color="#0000FF")
    video.burn(clip, work / "sortie.mp4", work, [], style, info, edit=edit)
    result = video.probe(work / "sortie.mp4")
    assert result.duration == pytest.approx(4.0, abs=0.15) and result.audio_codecs == ["aac"]
    image = frame_at(work / "sortie.mp4", 2.0)
    blue = (image[..., 2] > 180) & (image[..., 0] < 80) & (image[..., 1] < 80)
    rows, columns = np.where(blue)  # la barre de progression : à moitié remplie, tout en haut
    assert rows.max() <= 6 and columns.max() == pytest.approx(320, abs=12)
    green = (image[..., 1] > 180) & (image[..., 0] < 80) & (image[..., 2] < 80)
    rows, columns = np.where(green)  # le logo : en bas à droite, large d'un quart de l'image
    assert columns.max() - columns.min() == pytest.approx(159, abs=3)
    assert columns.max() == pytest.approx(640 - 26 - 1, abs=3) and rows.max() == pytest.approx(360 - 26 - 1, abs=3)


def test_music_on_a_silent_video(tmp_path):
    clip = make_clip(tmp_path / "muet.mp4", seconds=3.0, sound=False)
    info = video.probe(clip)
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=1", str(tmp_path / "musique.mp3"))
    work = tmp_path / "travail"
    video.burn(clip, work / "sortie.mp4", work, [], SubtitleStyle(), info,
               edit=video.Edit(music=video.Music(str(tmp_path / "musique.mp3"), duck=False)))
    result = video.probe(work / "sortie.mp4")
    assert result.audio_codecs == ["aac"] and result.duration == pytest.approx(3.0, abs=0.15)


def test_exact_frame_shows_zoom_logo_and_progress(tmp_path):
    clip = make_clip(tmp_path / "source.mp4", seconds=2.0)
    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    ffmpeg("-f", "lavfi", "-i", "color=c=0x00ff00:size=80x40", "-frames:v", "1", str(work / video.LOGO_FILE))
    image = decode(video.render_frame(clip, work, [], SubtitleStyle(highlight_color="#0000FF"), info, 1.0, zoom=1.5,
                                      progress_at=0.5, logo=video.Logo(video.LOGO_FILE, "tl", 0.2)))
    box = white_box(image)
    assert box[1] - box[0] == pytest.approx(59, abs=3)
    blue = (image[..., 2] > 180) & (image[..., 0] < 80) & (image[..., 1] < 80)
    assert np.where(blue)[1].max() == pytest.approx(320, abs=6)
    green = (image[..., 1] > 180) & (image[..., 0] < 80) & (image[..., 2] < 80)
    assert np.where(green)[1].min() == pytest.approx(26, abs=3)


# --------------------------------------------------------------------------
# Meilleurs passages, texte de publication, suivi du visage, nouvelle version
# --------------------------------------------------------------------------

from autotranscript import faces, keywords, montage, passages, publish, server, updates  # noqa: E402
from autotranscript.transcript import Transcript, Word  # noqa: E402

TEXT = """Bonjour à tous et bienvenue sur la chaîne.
Pourquoi 90 % des vidéos courtes ne décollent jamais ? La réponse tient en un mot : l'accroche.
Si vous ne captez pas l'attention en 3 secondes, c'est fini. Voici le secret que Marie m'a appris à Paris.
Commencez toujours par une question. Ensuite, coupez tous les blancs, et ajoutez des sous-titres.
Et donc on a testé cette méthode sur 50 vidéos. Le résultat est incroyable : deux fois plus de vues !
Mais attention, il y a une erreur que tout le monde fait. Les gens publient au mauvais moment de la journée.
Vous voulez connaître la meilleure heure ? Regardez vos statistiques, et publiez quand votre audience est en ligne.
Dernier conseil, restez régulier. Une vidéo par jour pendant 30 jours change tout. Merci et à bientôt."""


def spoken(text=TEXT) -> list[Word]:
    words, t = [], 0.5
    for line in text.split("\n"):
        for w in line.split():
            length = 0.16 + 0.03 * len(w)
            words.append(Word(round(t, 2), round(t + length, 2), w))
            t += length + 0.06 + (0.5 if w[-1] in ".?!:" else 0)
        t += 1.2
    return words


def test_best_passages_start_on_a_hook_and_do_not_overlap():
    words = spoken()
    duration = words[-1].end + 1
    found = passages.propose(words, duration, min_seconds=12, max_seconds=30)
    assert len(found) >= 2 and found[0]["score"] == 100
    assert found[0]["title"].startswith("Pourquoi 90 %")  # une question avec un chiffre : la meilleure accroche
    assert not any(p["title"].startswith(("Bonjour", "Et donc")) for p in found)
    ordered = sorted(found, key=lambda p: p["start"])
    assert all(a["end"] <= b["start"] + 0.5 for a, b in zip(ordered, ordered[1:]))
    assert all(12 <= p["end"] - p["start"] <= 31 for p in found)
    assert passages.propose(words[:30], 20.0) == []  # vidéo courte : rien à proposer


def test_publish_text_is_made_from_the_words():
    result = publish.suggest(spoken(), lexicon=["accroche"])
    assert result["titles"] and len(result["description"]) <= publish.MAX_DESCRIPTION + 1
    assert not result["description"].startswith("Bonjour")
    assert "#vidéos" in result["hashtags"] and "#marie" in result["hashtags"] and "#paris" in result["hashtags"]
    assert "#accroche" in result["hashtags"]  # un mot du lexique, même dit une seule fois
    assert all(tag.startswith("#") and " " not in tag for tag in result["hashtags"])
    assert publish.hashtag("Marie-Claire") == "#marieclaire"
    assert publish.suggest([]) == {"titles": [], "description": "", "hashtags": []}


def test_zooms_are_suggested_on_strong_moments_and_spaced():
    cues = [Cue(i * 1.5, i * 1.5 + 1.2, text, [CueWord(i * 1.5, i * 1.5 + 1.2, text)])
            for i, text in enumerate(["salut", "50 vidéos", "3 idées", "bla", "bla", "vraiment ?", "fin"])]
    assert keywords.suggest_zooms(cues) == [1, 5]  # « 3 idées » est trop près du zoom précédent
    cues[1].zoom = True
    assert keywords.suggest_zooms(cues) == [5]


def test_the_frame_follows_the_face_like_a_camera_operator():
    still = [(t * 0.5, 0.5 + (0.01 if t % 2 else -0.01)) for t in range(20)]
    assert faces.camera_path(still, 0.32) == [(0.0, pytest.approx(0.5, abs=0.02))]  # petits mouvements : le cadre ne bouge pas
    moving = [(t * 0.5, 0.3) for t in range(8)] + [(4 + t * 0.5, 0.6) for t in range(8)]
    path = faces.camera_path(moving, 0.32)
    assert path[0] == (0.0, 0.3) and path[-1][1] == pytest.approx(0.6) and len(path) == 3
    assert path[-1][0] - path[-2][0] == pytest.approx(faces.MOVE_SECONDS)  # un glissement, pas un saut
    jump = [(0.0, 0.2), (0.5, 0.2), (1.0, 0.8), (1.5, 0.8), (2.0, 0.8)]
    path = faces.camera_path(jump, 0.32)
    assert path[-1][0] - path[-2][0] == pytest.approx(faces.JUMP_SECONDS)  # changement de plan
    assert faces.camera_path([(0.0, None), (0.5, None)], 0.32) == []
    with_gaps = [(0.0, None), (0.5, 0.4), (1.0, None), (1.5, 0.4)]
    assert faces.camera_path(with_gaps, 0.32) == [(0.0, 0.4)]
    assert faces.to_positions([(0.0, 0.16), (1.0, 0.5), (2.0, 0.84)], 0.32) == [(0.0, 0.0), (1.0, 0.5), (2.0, 1.0)]


def test_the_followed_face_stays_the_same_person():
    left, right = (0.1, 0.3, 0.22, 0.6, 0.99), (0.6, 0.2, 0.8, 0.6, 0.99)  # celui de droite est plus grand
    assert faces.main_face([left, right]) == pytest.approx(0.7)
    assert faces.main_face([left, right], previous=0.7) == pytest.approx(0.7)
    assert faces.main_face([left, right], previous=0.18) == pytest.approx(0.16)  # déjà suivi : on le garde
    tiny = (0.1, 0.3, 0.12, 0.33, 0.99)
    assert faces.main_face([tiny, right], previous=0.11) == pytest.approx(0.7)  # devenu trop petit
    assert faces.main_face([]) is None


def test_face_detection_model_runs():
    assert faces.detect(np.zeros((faces.MODEL_SIZE[1], faces.MODEL_SIZE[0], 3), dtype=np.uint8)) == []


def test_new_version_is_compared_properly():
    assert updates.parse("v4.2.0") == (4, 2, 0) and updates.parse("bêta") == ()
    assert updates.newer("4.10.0", "4.9.3") and updates.newer("v5", "4.9")
    assert not updates.newer("4.1", "4.1.0") and not updates.newer("4.0.9", "4.1.0") and not updates.newer("", "4.1.0")


def test_music_formats_are_recognised():
    assert montage.music_extension(b"ID3\x04\x00\x00\x00\x00\x00\x00") == "mp3"
    assert montage.music_extension(b"RIFF\x00\x00\x00\x00WAVEfmt ") == "wav"
    assert montage.music_extension(b"\x00\x00\x00\x20ftypM4A ") == "m4a"
    assert montage.music_extension(b"fLaC\x00\x00") == "flac" and montage.music_extension(b"OggS\x00") == "ogg"
    assert montage.music_extension(b"du texte") == ""


# --------------------------------------------------------------------------
# Serveur
# --------------------------------------------------------------------------

from starlette.testclient import TestClient  # noqa: E402

HEADERS = {"X-Auto-Transcript": "1"}


@pytest.fixture
def client():
    with TestClient(server.app, base_url="http://127.0.0.1") as client:
        yield client


@pytest.fixture
def video_job(tmp_path):
    from autotranscript.jobs import Job, JobOptions

    clip = make_clip(tmp_path / "Ma vidéo.mp4", seconds=8.0)
    job = Job("Ma vidéo.mp4", JobOptions(model_id="base"), source_path=clip)
    words = [Word(0.5 + i * 0.5, 0.9 + i * 0.5, t) for i, t in enumerate("Voici 3 idées pour vos vidéos courtes aujourd'hui".split())]
    job.transcript = Transcript("Ma vidéo.mp4", "fr", 8.0, "Test", words)
    job.video = video.probe(clip)
    job.status = "termine"
    server.jobs._jobs[job.id] = job
    yield job
    server.jobs.discard(job)


def test_cuts_include_manual_cuts_and_the_excerpt(client, video_job):
    url = f"/api/jobs/{video_job.id}/cuts"
    data = client.post(url, json={"silence": 0, "manual": [[2.0, 3.0]], "trim": [1.0, 6.0]}, headers=HEADERS).json()
    assert data["removed"] == [[0.0, 1.0], [2.0, 3.0], [6.0, 8.0]] and data["trim"] == [1.0, 6.0]
    assert data["removed_total"] == pytest.approx(4.0)
    assert client.post(url, json={"manual": [["x", 1]]}, headers=HEADERS).status_code == 400
    assert client.post(url, json={"trim": [0, 8]}, headers=HEADERS).json()["trim"] is None


def test_passages_publish_track_and_update_endpoints(client, video_job, monkeypatch):
    assert client.get(f"/api/jobs/{video_job.id}/passages").json()["passages"] == []  # vidéo courte
    text = client.post(f"/api/jobs/{video_job.id}/publish", json={"trim": [0.4, 2.2]}, headers=HEADERS).json()
    assert set(text) == {"titles", "description", "hashtags"} and text["description"] == "Voici 3 idées"
    # Pas de visage dans cette vidéo : le suivi renvoie une liste vide (et n'est calculé qu'une fois).
    calls = []
    follow = faces.follow
    monkeypatch.setattr(faces, "follow", lambda *args, **more: calls.append(args) or follow(*args, **more))
    for _ in range(2):
        assert client.post(f"/api/jobs/{video_job.id}/track", json={}, headers=HEADERS).json() == {"track": []}
    assert len(calls) == 1
    assert client.get("/api/update").json()["available"] is False
    constants = client.get("/api/fonts").json()["constants"]
    assert constants["zoom_scale"] == video.ZOOM_SCALE and constants["slide_ms"] == subtitles.SLIDE_MS
    zooms = client.post(f"/api/jobs/{video_job.id}/suggest", headers=HEADERS,
                        json={"kind": "zooms", "cues": [{"start": 0.5, "end": 2.0, "text": "Voici 3 idées"}]}).json()
    assert zooms == {"zooms": [0]}


def test_logo_and_music_are_kept_for_the_next_videos(client, tmp_path):
    assert client.get("/api/montage").json() == {"logo": None, "music": None}
    ffmpeg("-f", "lavfi", "-i", "color=c=0x00ff00:size=80x40", "-frames:v", "1", str(tmp_path / "logo.png"))
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=1", str(tmp_path / "air.mp3"))
    state = client.put("/api/montage/logo?name=logo.png", content=(tmp_path / "logo.png").read_bytes(), headers=HEADERS).json()
    assert state["logo"]["name"] == "logo.png" and state["music"] is None
    assert client.put("/api/montage/logo", content=b"pas une image", headers=HEADERS).status_code == 400
    state = client.put("/api/montage/music?name=air.mp3", content=(tmp_path / "air.mp3").read_bytes(), headers=HEADERS).json()
    assert state["music"]["name"] == "air.mp3" and montage.asset_path("music").suffix == ".mp3"
    assert client.put("/api/montage/music", content=b"ID3 mais pas de musique", headers=HEADERS).status_code == 400
    assert montage.asset_path("music") is None  # le fichier illisible n'est pas gardé
    assert client.get("/api/montage/logo").headers["content-type"] == "image/png"
    assert client.put("/api/montage/autre", content=b"x", headers=HEADERS).status_code == 404
    assert client.delete("/api/montage/logo", headers=HEADERS).json()["logo"] is None
    assert client.get("/api/montage/logo").status_code == 404


def wait_for(condition, seconds=60.0):
    import time

    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if condition():
            return True
        time.sleep(0.1)
    return False


def test_render_with_the_whole_montage(client, video_job, tmp_path):
    ffmpeg("-f", "lavfi", "-i", "color=c=0x00ff00:size=80x40", "-frames:v", "1", str(tmp_path / "logo.png"))
    client.put("/api/montage/logo?name=logo.png", content=(tmp_path / "logo.png").read_bytes(), headers=HEADERS)
    body = {
        "cues": [{"start": 0.5, "end": 2.0, "text": "Voici 3 idées", "zoom": True}], "style": {},
        "crop": {"position": 0.5, "follow": True}, "cuts": {"silence": 0, "manual": [[3.0, 4.0]], "trim": [0.0, 6.0]},
        "sound": {"normalize": True, "denoise": True}, "progress": True, "logo": {"corner": "bl", "size": 0.3},
        "music": {"volume": 0.3},  # aucune musique gardée : ignorée
    }
    frame = client.post(f"/api/jobs/{video_job.id}/frame", json={**body, "time": 1.0}, headers=HEADERS)
    assert frame.status_code == 200 and decode(frame.content).shape[:2] == (360, 202)
    assert client.post(f"/api/jobs/{video_job.id}/render", json=body, headers=HEADERS).status_code == 200
    assert wait_for(lambda: video_job.render.status not in ("en_attente", "en_cours"))
    assert video_job.render.status == "termine", video_job.render.error
    result = video.probe(video_job.render.output_path)
    assert (result.width, result.height) == (202, 360) and result.duration == pytest.approx(5.0, abs=0.2)
    assert video_job.render.edit.zooms == ((0.5, 2.0),) and video_job.render.edit.logo.corner == "bl"
    assert video_job.render.edit.music is None and video_job.render.edit.track == ()  # pas de visage : cadrage fixe


def test_batch_creates_the_videos_of_the_queue(client, video_job):
    assert client.post("/api/batch", json={"style": {}}, headers=HEADERS).status_code == 400  # file vide
    video_job.queued = True
    body = {"style": {"font": "anton"}, "cutting": {"words_per_subtitle": 2}, "crop": {"position": 0.5},
            "cuts": {"silence": 0, "manual": [[0, 7]], "trim": [1, 2]}, "progress": True}
    started = client.post("/api/batch", json=body, headers=HEADERS).json()
    assert started["running"] and [item["name"] for item in started["items"]] == ["Ma vidéo.mp4"]
    assert client.post("/api/batch", json=body, headers=HEADERS).status_code == 409  # une série à la fois
    assert wait_for(lambda: not server.batch.running)
    item = client.get("/api/batch").json()["items"][0]
    assert item["status"] == "termine" and item["progress"] == 1.0, item
    created = Path(item["path"])
    assert created.parent == video_job.source_path.parent and created.name == "Ma vidéo - sous-titres.mp4"
    result = video.probe(created)
    assert result.width == 202 and result.duration == pytest.approx(8.0, abs=0.2)  # ni extrait ni coupe à la main
    # Une deuxième série n'écrase pas la première vidéo.
    client.post("/api/batch", json=body, headers=HEADERS)
    assert wait_for(lambda: not server.batch.running)
    assert Path(client.get("/api/batch").json()["items"][0]["path"]).name == "Ma vidéo - sous-titres (2).mp4"


def test_face_track_is_computed_once_even_when_asked_twice_at_once(client, video_job, monkeypatch):
    calls = []

    def slow_follow(*args, **more):
        calls.append(args)
        time.sleep(0.5)
        return faces.Track([(0.0, 0.5)])

    monkeypatch.setattr(faces, "follow", slow_follow)
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(
        client.post(f"/api/jobs/{video_job.id}/track", json={"trim": [0, 3]}, headers=HEADERS).json()))
        for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert answers == [{"track": [[0.0, 0.5]]}] * 2 and len(calls) == 1


def test_interrupted_face_track_is_not_kept(client, video_job, monkeypatch):
    calls = []

    def unfinished(*args, **more):
        calls.append(args)
        track = faces.Track([(0.0, 0.5)])
        track.complete = False  # temps de calcul dépassé
        return track

    monkeypatch.setattr(faces, "follow", unfinished)
    for _ in range(2):
        client.post(f"/api/jobs/{video_job.id}/track", json={"trim": [0, 4]}, headers=HEADERS)
    assert len(calls) == 2  # recalculé la fois suivante


def test_faces_are_sampled_on_keyframes_when_they_are_close(tmp_path):
    dense = tmp_path / "dense.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=6", "-c:v", "libx264", "-g", "25", str(dense))
    samples = faces.sample_faces(dense, 0.0, 6.0)
    assert samples.complete and [moment for moment, _ in samples] == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    sparse = tmp_path / "rare.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=3", "-c:v", "libx264", "-g", "250", str(sparse))
    moments = [moment for moment, _ in faces.sample_faces(sparse, 0.0, 3.0)]
    assert len(moments) >= 6 and all(0.4 <= b - a <= 0.6 for a, b in zip(moments, moments[1:]))  # toutes les ½ s
    assert faces.sample_faces(sparse, 0.0, 3.0, budget=-1).complete is False


def test_faces_see_a_rotated_phone_video_upright():
    class Frame:
        rotation = -90

        def to_ndarray(self, width, height, format):
            image = np.zeros((height, width, 3), dtype=np.uint8)
            image[0, 0] = 255  # coin en haut à gauche de l'image enregistrée
            return image

    image = faces._picture(Frame())
    assert image.shape == (faces.MODEL_SIZE[1], faces.MODEL_SIZE[0], 3)
    assert image[0, -1, 0] == 255  # tournée d'un quart de tour dans le sens des aiguilles : en haut à droite


def test_preview_and_filter_files_are_cleaned_up(client, video_job, tmp_path):
    body = {"time": 1.0, "style": {}, "cues": [{"start": 0.5, "end": 2.0, "text": "Voici 3 idées"}]}
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(
        client.post(f"/api/jobs/{video_job.id}/frame", json=body, headers=HEADERS).status_code)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert answers == [200, 200, 200]
    assert not list(video_job.work_dir.glob("apercu*.ass"))
    args = video._graph_args(tmp_path, ["x" * (video.MAX_INLINE_GRAPH + 1)])
    assert (tmp_path / args[1]).exists()
    video._remove_graph_files(tmp_path, ["ffmpeg", *args])
    assert not list(tmp_path.glob("filtres-*.txt"))


def test_hevc_is_encoded_with_a_faster_preset():
    hevc = video.VideoInfo(1080, 1920, 4.0, 30.0, "hevc", "yuv420p", [], ".mp4")
    h264 = video.VideoInfo(1080, 1920, 4.0, 30.0, "h264", "yuv420p", [], ".mp4")
    args = video.video_args(hevc)
    assert args[args.index("-preset") + 1] == video.X265_PRESET == "fast"
    args = video.video_args(h264)
    assert args[args.index("-preset") + 1] == video.ENCODER_PRESET


def test_batch_video_is_written_next_to_the_original_without_a_copy(client, video_job):
    video_job.queued = True
    assert client.post("/api/batch", json={"style": {}}, headers=HEADERS).status_code == 200
    assert wait_for(lambda: not server.batch.running)
    item = client.get("/api/batch").json()["items"][0]
    assert item["status"] == "termine", item
    folder = video_job.source_path.parent
    assert sorted(p.name for p in folder.iterdir() if p.suffix in (".mp4", ".part")) == [
        "Ma vidéo - sous-titres.mp4", "Ma vidéo.mp4"]
    assert not list(video_job.work_dir.glob("*.mp4"))  # pas de seconde vidéo dans le dossier temporaire
    assert video_job.render.output_path == Path(item["path"])  # toujours téléchargeable depuis le projet

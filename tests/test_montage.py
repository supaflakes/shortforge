"""Montage de la vidéo créée : extrait, coupes à la main, zooms, cadrage qui
suit le visage, son, musique de fond, logo, barre de progression, animations."""

import io
import subprocess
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

"""Tests de la miniature : styles, réglages gardés avec le projet, titres et images
proposés, image de la vidéo, miniature au début de la vidéo, et routes du serveur."""

import json
import subprocess
import time
from pathlib import Path

import av
import numpy as np
import pytest
from starlette.testclient import TestClient

from autotranscript import history, server, thumbnail, video
from autotranscript.exporters import Cue, CueWord
from autotranscript.jobs import Job, JobOptions
from autotranscript.subtitles import SubtitleStyle
from autotranscript.transcript import Transcript, Word

HEADERS = {"X-Auto-Transcript": "1"}


def words_of(text: str, step: float = 0.4) -> list[Word]:
    return [Word(i * step, i * step + step * 0.8, w) for i, w in enumerate(text.split())]


# --------------------------------------------------------------------------
# Styles et réglages
# --------------------------------------------------------------------------


def test_builtin_styles_are_complete_and_valid():
    ids = [style["id"] for style in thumbnail.BUILTIN_STYLES]
    assert len(ids) == len(set(ids)) >= 6 and thumbnail.DEFAULT_STYLE in ids
    for style in thumbnail.BUILTIN_STYLES:
        assert thumbnail.clean_layers(style["layers"]) == style["layers"], style["id"]
        assert thumbnail.clean_filters(style["filters"]) == style["filters"], style["id"]
        texts = [layer for layer in style["layers"] if layer["type"] == "text"]
        assert any(layer["role"] == "title" for layer in texts), style["id"]
        assert len({layer["role"] for layer in texts}) == len(texts), style["id"]  # un calque par rôle


def test_design_values_are_kept_in_bounds():
    design = thumbnail.clean_design({
        "time": -3, "format": "4:3", "subtitles": 1, "fit": "stretch", "zoom": 12, "pan_x": "x", "pan_y": 0.2,
        "filters": {"brightness": 9, "saturation": -1, "vignette": float("nan")},
        "layers": [
            {"type": "text", "role": "boss", "font": "comic-sans", "size": 5, "color": "rouge", "x": 0.3,
             "glow": "#00ff00", "box": "cloud", "wide": {"y": 0.9, "color": "#123456", "rotate": 99}},
            {"type": "video"},
            {"type": "gradient", "edge": "bottom", "opacity": 0.5},
            "nimporte quoi",
        ],
        "texts": {"title": "Ligne 1\nLigne 2\n\x00Ligne 3\n4\n5\n6", "tag": 12, "autre": "x"},
        "intro": True, "intro_seconds": 0.7, "image_format": "gif", "own_image": 1,
    })
    assert design["time"] == 0 and design["format"] == "9:16" and design["subtitles"] is True
    assert design["fit"] == "fill" and design["zoom"] == 4 and design["pan_x"] == 0.5 and design["pan_y"] == 0.2
    assert design["filters"] == {"brightness": 1.5, "contrast": 1.0, "saturation": 0.0, "vignette": 0.0}
    text, gradient = design["layers"]  # calques inconnus retirés
    assert text["role"] == "title" and text["font"] == thumbnail.DEFAULT_FONT and text["size"] == 1.0
    assert text["color"] == "#FFFFFF" and text["glow"] == "#00FF00" and text["box"] == "none" and text["x"] == 0.3
    assert text["wide"] == {"y": 0.9, "rotate": 45.0}  # seulement la géométrie, dans les limites
    assert set(text) == set(thumbnail.LAYER_DEFAULTS["text"])
    assert gradient == {**thumbnail.LAYER_DEFAULTS["gradient"], "opacity": 0.5}
    assert design["texts"] == {"title": "Ligne 1\nLigne 2\nLigne 3\n4"}  # 4 lignes au plus, pas d'invisibles
    assert design["intro"] is True and design["intro_seconds"] == 0.5 and design["image_format"] == "jpg"
    assert design["own_image"] is True
    assert thumbnail.clean_design(None) is None and thumbnail.clean_design([]) is None
    many = thumbnail.clean_design({"layers": [{"type": "rect"}] * 40, "style": "y" * 999, "texts": {"tag": "z" * 999}})
    assert len(many["layers"]) == thumbnail.MAX_LAYERS and len(many["style"]) == 40 and len(many["texts"]["tag"]) == 200
    assert many["own_image"] is False  # l'image de la vidéo, au départ


def test_saved_styles_are_kept_replaced_and_deleted(isolated_data_dir):
    layers = thumbnail.BUILTIN_STYLES[0]["layers"]
    first, styles = thumbnail.save_style({"name": "  Ma chaîne ", "filters": {"contrast": 1.2}, "layers": layers})
    assert first["name"] == "Ma chaîne" and first["id"].startswith("u") and first["filters"]["contrast"] == 1.2
    second, styles = thumbnail.save_style({"name": "Podcast", "layers": layers[:1]})
    assert [s["name"] for s in styles] == ["Podcast", "Ma chaîne"]
    # Même nom : le style est remplacé (il garde son numéro) et passe en tête.
    again, styles = thumbnail.save_style({"name": "MA CHAÎNE", "layers": layers[:1], "id": "u12345678"})
    assert again["id"] == first["id"] and [s["name"] for s in styles] == ["MA CHAÎNE", "Podcast"]
    assert thumbnail.load_styles() == styles
    assert json.loads((isolated_data_dir / "styles-miniature.json").read_text(encoding="utf-8"))["styles"] == styles
    assert [s["name"] for s in thumbnail.delete_style(second["id"])] == ["MA CHAÎNE"]
    for bad in ({"name": "", "layers": layers}, {"name": "Vide", "layers": []}, "style"):
        with pytest.raises(ValueError):
            thumbnail.save_style(bad)
    (isolated_data_dir / "styles-miniature.json").write_text("{pas du json", encoding="utf-8")
    assert thumbnail.load_styles() == []


# --------------------------------------------------------------------------
# Titres et images proposés
# --------------------------------------------------------------------------


def test_title_suggestions_prefer_the_hook():
    words = words_of("Salut tout le monde. Comment j'ai doublé mes ventes en un mois ? C'est simple, il suffit "
                     "de regarder les chiffres chaque matin avant le café et de tout noter. Incroyable ! "
                     "Le secret des meilleurs vendeurs !")
    titles = thumbnail.title_suggestions(words)
    assert titles[0] == "Comment j'ai doublé mes ventes en un mois ?"  # l'accroche, après le bonjour
    assert "Le secret des meilleurs vendeurs !" in titles
    assert "C'est simple, il suffit de regarder les chiffres chaque matin avant le café et de tout noter" not in titles
    assert titles[-1] == "Salut tout le monde"  # salutation : en dernier, sans ponctuation finale
    assert "Incroyable !" not in titles  # trop court
    # La phrase dite au moment de l'image choisie remonte (l'accroche reste la première).
    words = words_of("Il fait vraiment beau. Le chat dort ici. Nous partons demain matin.")
    assert thumbnail.title_suggestions(words)[1:] == ["Le chat dort ici", "Nous partons demain matin"]
    later = thumbnail.title_suggestions(words, at=words[-1].start)
    assert later == ["Il fait vraiment beau", "Nous partons demain matin", "Le chat dort ici"]
    # Phrase trop longue : son début, jusqu'à la virgule.
    long = words_of("Alors voilà mon histoire, je suis parti à Tahiti avec mon sac et rien d'autre que ma guitare")
    assert thumbnail.title_suggestions(long) == ["Alors voilà mon histoire"]
    assert thumbnail.title_suggestions([]) == []


def test_frames_are_scored_and_spread():
    sharp = {"sharpness": 900.0, "brightness": 0.5, "contrast": 0.3, "colorfulness": 0.4}
    soft = {"sharpness": 20.0, "brightness": 0.5, "contrast": 0.1, "colorfulness": 0.1}
    black = {"sharpness": 900.0, "brightness": 0.02, "contrast": 0.3, "colorfulness": 0.4}
    scored = thumbnail.score_frames([{"time": 1.0, **sharp}, {"time": 2.0, **soft}, {"time": 3.0, **black}])
    assert scored[0]["score"] > scored[1]["score"] and scored[0]["score"] > scored[2]["score"] * 2
    # Les meilleures, assez éloignées les unes des autres, dans l'ordre de la vidéo.
    candidates = [{"time": t, "score": s} for t, s in [(1.0, 0.9), (1.1, 0.95), (5.0, 0.5), (9.0, 0.7)]]
    picked = thumbnail.pick_frames(candidates, 10.0, count=3)
    assert [p["time"] for p in picked] == [1.1, 5.0, 9.0] and [p["best"] for p in picked] == [True, False, False]
    assert thumbnail.pick_frames([], 10.0) == []


def make_video(path: Path, width=360, height=640, seconds=4.0, black_until=0.0) -> Path:
    """Vidéo de test : mire de couleurs (noire au début si `black_until`), avec du son."""
    source = f"testsrc2=size={width}x{height}:rate=25:duration={seconds}"
    picture = f"drawbox=c=black:t=fill:enable='lt(t,{black_until})'" if black_until else "null"
    subprocess.run([
        video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", source, "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
        "-vf", picture, "-c:v", "libx264", "-g", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


@pytest.fixture
def clip(tmp_path):
    return make_video(tmp_path / "entree.mp4")


def test_proposed_frames_avoid_black_pictures(tmp_path):
    path = make_video(tmp_path / "noir.mp4", seconds=6.0, black_until=3.0)
    frames = thumbnail.propose_frames(path, 6.0, count=4)
    assert 2 <= len(frames) <= 4 and sum(f["best"] for f in frames) == 1
    assert [f["time"] for f in frames] == sorted(f["time"] for f in frames)
    best = next(f for f in frames if f["best"])
    assert best["time"] >= 3.0  # pas dans la partie noire
    assert thumbnail.propose_frames(path, 0.0) == []


def test_image_name():
    assert thumbnail.image_name("Ma vidéo.mp4", "jpg", "9:16") == "Ma vidéo - miniature 9x16.jpg"
    assert thumbnail.image_name("a/b:c.mov", "png", "16:9", "en") == "b c - thumbnail 16x9.png"


# --------------------------------------------------------------------------
# Image de la vidéo et miniature au début de la vidéo (FFmpeg)
# --------------------------------------------------------------------------


def decode(data: bytes) -> np.ndarray:
    import io

    with av.open(io.BytesIO(data)) as container:
        return next(container.decode(video=0)).to_ndarray(format="rgb24")


def test_frame_capture_in_full_size_small_and_with_subtitles(clip, tmp_path):
    info = video.probe(clip)
    work = tmp_path / "travail"
    full = video.capture_frame(clip, work, info, 1.0)
    assert full.startswith(b"\x89PNG") and decode(full).shape == (640, 360, 3)
    small = video.capture_frame(clip, work, info, 1.0, max_height=120)
    assert small.startswith(b"\xff\xd8\xff") and decode(small).shape[0] == 120
    cue = Cue(0.5, 1.5, "OK", [CueWord(0.5, 1.5, "OK")])
    style = SubtitleStyle(color="#FF0000", highlight="none", animation="none", box=True, box_color="#FF0000",
                          box_opacity=1.0, position=0.5)
    with_subtitles = decode(video.capture_frame(clip, work, info, 1.0, [cue], style))

    def red(picture):  # points rouges au milieu de l'image (fond rouge du sous-titre)
        middle = picture[280:360, 140:220].astype(int)
        return int(((middle[..., 0] > 200) & (middle[..., 1] < 60) & (middle[..., 2] < 60)).sum())

    assert red(decode(full)) == 0 and red(with_subtitles) > 500
    assert not list(work.glob("miniature-*.ass"))  # fichier de sous-titres de l'image retiré


def make_intro(path: Path, color: str = "red") -> Path:
    subprocess.run([video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", f"color=c={color}:size=180x320", "-frames:v", "1", str(path)], check=True)
    return path


def test_thumbnail_covers_the_first_frames_without_shifting_anything(clip, tmp_path):
    info = video.probe(clip)
    work = tmp_path / "travail"
    work.mkdir()
    make_intro(work / "miniature-debut-test.png")
    output = tmp_path / "sortie.mp4"
    intro = video.Intro("miniature-debut-test.png", video.intro_frame_count(info, 0.1))
    assert intro.frames == 2 and video.intro_frame_count(info, 0) == 1
    video.burn(clip, output, work, [], SubtitleStyle(), info, intro=intro)
    with av.open(str(output)) as container:
        stream = container.streams.video[0]
        assert container.streams.audio and container.streams.audio[0].codec_context.name == "aac"
        frames = [f.to_ndarray(format="rgb24") for f in container.decode(stream)]
    with av.open(str(clip)) as container:
        original = sum(1 for _ in container.decode(video=0))
    assert len(frames) == original  # même nombre d'images : rien n'est décalé
    assert frames[0].shape == (640, 360, 3)  # miniature mise à la taille de la vidéo
    for picture in frames[:2]:
        assert picture[320, 180, 0] > 200 and picture[320, 180, 1] < 60 and picture[320, 180, 2] < 60
    assert not (frames[2][320, 180, 0] > 200 and frames[2][320, 180, 1] < 60 and frames[2][320, 180, 2] < 60)


# --------------------------------------------------------------------------
# Routes du serveur
# --------------------------------------------------------------------------


@pytest.fixture
def client():
    with TestClient(server.app, base_url="http://127.0.0.1") as client:
        yield client


@pytest.fixture
def video_job(clip):
    """Une vidéo transcrite, lue là où elle est (comme dans la fenêtre de l'application)."""
    job = Job(clip.name, JobOptions(model_id="base"), clip)
    job.transcript = Transcript(clip.name, "fr", 4.0, "Test",
                                words_of("Bonjour à tous. Voici comment réussir une miniature ? Facile !"))
    job.video = video.probe(clip)
    job.status = "termine"
    server.jobs._jobs[job.id] = job
    yield job
    server.jobs.discard(job)


def test_style_routes(client):
    data = client.get("/api/thumbnail/styles").json()
    assert [s["id"] for s in data["builtin"]] == [s["id"] for s in thumbnail.BUILTIN_STYLES]
    assert data["mine"] == [] and data["default_style"] == thumbnail.DEFAULT_STYLE
    assert set(data["layer_defaults"]) == {"gradient", "rect", "frame", "text"}
    layers = data["builtin"][0]["layers"]
    assert client.post("/api/thumbnail/styles", json={"name": "Moi", "layers": layers}).status_code == 403
    saved = client.post("/api/thumbnail/styles", json={"name": "Moi", "layers": layers}, headers=HEADERS).json()
    assert saved["style"]["name"] == "Moi" and [s["name"] for s in saved["mine"]] == ["Moi"]
    assert client.get("/api/thumbnail/styles").json()["mine"] == saved["mine"]
    assert client.post("/api/thumbnail/styles", json={"name": "", "layers": layers}, headers=HEADERS).status_code == 400
    response = client.delete(f"/api/thumbnail/styles/{saved['style']['id']}", headers=HEADERS)
    assert response.json() == {"mine": []}


def test_thumbnail_settings_are_kept_with_the_project(client, video_job):
    url = f"/api/jobs/{video_job.id}/thumbnail"
    design = {"time": 1.5, "format": "16:9", "layers": thumbnail.BUILTIN_STYLES[1]["layers"],
              "texts": {"title": "Mon *titre*"}, "intro": True, "intro_seconds": 1}
    assert client.put(url, json={"design": design}, headers=HEADERS).json() == {"ok": True}
    result = client.get(f"/api/jobs/{video_job.id}").json()["result"]
    assert result["thumbnail"]["format"] == "16:9" and result["thumbnail"]["texts"] == {"title": "Mon *titre*"}
    assert history.load(video_job.id)["thumbnail"]["intro_seconds"] == 1.0
    # Projet rouvert plus tard : la miniature est retrouvée.
    server.jobs.discard(video_job)
    reopened = server.jobs.restore(video_job.id)
    assert reopened.thumbnail == result["thumbnail"]
    # Réglages illisibles dans l'historique : le projet s'ouvre quand même, sans miniature.
    server.jobs.discard(reopened)
    entry = history.load(video_job.id)
    entry["thumbnail"] = "abîmé"
    history._write_json(history.entry_path(video_job.id), entry)
    assert server.jobs.restore(video_job.id).thumbnail is None
    assert client.put(url, json={"design": "x"}, headers=HEADERS).json() == {"ok": True}
    assert client.put(url, json=[], headers=HEADERS).status_code == 400


def test_titles_proposals_and_frames_routes(client, video_job):
    base = f"/api/jobs/{video_job.id}/thumbnail"
    assert client.get(f"{base}/titles").json()["titles"][0] == "Voici comment réussir une miniature ?"
    frames = client.get(f"{base}/proposals").json()["frames"]
    assert frames and all(0 <= f["time"] <= 4.0 for f in frames)
    small = client.get(f"{base}/frame", params={"time": 1, "height": 100})
    assert small.headers["content-type"] == "image/jpeg" and decode(small.content).shape[0] == 100
    full = client.post(f"{base}/frame", json={"time": 1}, headers=HEADERS)
    assert full.headers["content-type"] == "image/png" and decode(full.content).shape == (640, 360, 3)
    cues = [{"start": 0.5, "end": 1.5, "text": "OK", "words": [{"start": 0.5, "end": 1.5, "text": "OK"}]}]
    subtitled = client.post(f"{base}/frame", json={"time": 1, "subtitles": True, "cues": cues, "style": {}},
                            headers=HEADERS)
    assert subtitled.status_code == 200 and subtitled.content != full.content
    assert client.post(f"{base}/frame", json={"time": "x"}, headers=HEADERS).status_code == 400
    video_job.source_path = video_job.input_path = video_job.work_dir / "absente.mp4"
    assert client.get(f"{base}/proposals").status_code == 404


def test_thumbnail_image_is_prepared_then_saved(client, video_job):
    url = f"/api/jobs/{video_job.id}/thumbnail/image"
    jpeg = video.capture_frame(video_job.input_path, video_job.work_dir, video_job.video, 1.0, max_height=100)
    assert client.get(url).status_code == 404
    response = client.put(url, params={"kind": "export", "format": "jpg", "size": "16:9"}, content=jpeg, headers=HEADERS)
    assert response.json() == {"filename": "entree - miniature 16x9.jpg", "size": len(jpeg)}
    saved = client.get(url)
    assert saved.content == jpeg and saved.headers["content-type"] == "image/jpeg"
    assert "miniature%2016x9.jpg" in saved.headers["content-disposition"]
    # Une image qui n'est pas un JPEG ou un PNG est refusée, comme un format inconnu.
    for params, body in [({"kind": "export", "format": "png"}, jpeg), ({"kind": "export", "format": "gif"}, jpeg),
                         ({"kind": "intro", "format": "jpg"}, jpeg), ({"kind": "autre", "format": "jpg"}, jpeg)]:
        assert client.put(url, params=params, content=body, headers=HEADERS).status_code == 400
    assert client.put(url, params={"kind": "export", "format": "jpg"}, content=jpeg).status_code == 403


def test_own_thumbnail_is_kept_with_the_project(client, video_job):
    url = f"/api/jobs/{video_job.id}/thumbnail/own"
    jpeg = video.capture_frame(video_job.input_path, video_job.work_dir, video_job.video, 1.0, max_height=100)
    assert client.get(f"/api/jobs/{video_job.id}").json()["result"]["own_thumbnail"] is False
    assert client.get(url).status_code == 404
    assert client.put(url, content=jpeg).status_code == 403  # sans l'en-tête
    response = client.put(url, content=b"GIF89a" + bytes(40), headers=HEADERS)
    assert response.status_code == 400 and "JPG, PNG ou WebP" in response.json()["error"]
    assert client.put(url, content=jpeg, headers=HEADERS).json() == {"ok": True}
    saved = client.get(url)
    assert saved.content == jpeg and saved.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/jobs/{video_job.id}").json()["result"]["own_thumbnail"] is True
    # Une autre image la remplace (PNG, WebP).
    webp = b"RIFF\x10\x00\x00\x00WEBPVP8 " + bytes(8)
    assert client.put(url, content=webp, headers=HEADERS).json() == {"ok": True}
    saved = client.get(url)
    assert saved.content == webp and saved.headers["content-type"] == "image/webp"
    assert history.image_path(video_job.id).suffix == ".webp"
    # Projet rouvert plus tard : la miniature importée est retrouvée.
    design = {"own_image": True}
    assert client.put(f"/api/jobs/{video_job.id}/thumbnail", json={"design": design}, headers=HEADERS).status_code == 200
    server.jobs.discard(video_job)
    assert client.get(url).content == webp
    result = client.get(f"/api/jobs/{video_job.id}").json()["result"]
    assert result["own_thumbnail"] is True and result["thumbnail"]["own_image"] is True


def test_render_with_the_thumbnail_at_the_start(client, video_job, tmp_path):
    render_url = f"/api/jobs/{video_job.id}/render"
    # Sans miniature préparée : erreur claire. Sans sous-titres ni miniature : rien à faire.
    assert client.post(render_url, json={"cues": [], "intro": 0}, headers=HEADERS).status_code == 400
    assert client.post(render_url, json={"cues": []}, headers=HEADERS).status_code == 400
    assert client.post(render_url, json={"cues": [], "intro": True}, headers=HEADERS).status_code == 400
    png = make_intro(tmp_path / "debut.png").read_bytes()
    response = client.put(f"/api/jobs/{video_job.id}/thumbnail/image", params={"kind": "intro", "format": "png"},
                          content=png, headers=HEADERS)
    assert response.json() == {"ok": True} and (video_job.work_dir / video_job.intro_file).read_bytes() == png
    # La miniature seule suffit pour créer la vidéo.
    response = client.post(render_url, json={"cues": [], "intro": 0}, headers=HEADERS)
    assert response.status_code == 200
    assert video_job.render.intro == video.Intro(video_job.intro_file, 1)
    for _ in range(300):
        if video_job.render.status in ("termine", "erreur"):
            break
        time.sleep(0.1)
    assert video_job.render.status == "termine", video_job.render.error
    assert video_job.render.output_path.name == "entree - avec miniature.mp4"  # pas de sous-titres
    with av.open(str(video_job.render.output_path)) as container:
        first = next(container.decode(video=0)).to_ndarray(format="rgb24")
    assert first[320, 180, 0] > 200 and first[320, 180, 1] < 60

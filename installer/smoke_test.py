"""Test complet, sur une vraie machine, avant de publier l'installateur.

- télécharge de vrais modèles (Whisper et séparation des voix) ;
- transcrit un vrai fichier audio, avec séparation des voix et un lexique ;
- cherche les mots à vérifier ;
- crée les quatre exports ;
- transcrit une vidéo faite avec ce son et y incruste les sous-titres ;
- musique : reconnaît l'ordinateur, et vérifie que le Python de l'application
  sait installer des bibliothèques avec pip (comme le moteur de musique) ;
- démarre le serveur et interroge l'interface ;
- ouvre la fenêtre de l'application et vérifie que l'interface s'y affiche.

Usage : python installer/smoke_test.py fichier_audio [modèle ...]
Définir AUTOTRANSCRIPT_MODELS_DIR pour ne pas mélanger les modèles de test
avec ceux de l'application.
"""

import os
import shutil
import subprocess
import sys
import time
import urllib.request


def check_transcription(audio_path: str, model_id: str) -> None:
    from autotranscript import models, review
    from autotranscript.exporters import FORMATS, ExportOptions, export
    from autotranscript.jobs import JobManager, JobOptions

    downloads = models.DownloadManager()
    for needed in (model_id, models.DIARIZATION_ID):
        started = time.monotonic()
        downloads.ensure(needed)
        print(f"[ok] modèle {needed} téléchargé ({time.monotonic() - started:.0f} s)")

    jobs = JobManager(downloads)
    lexicon = ["Kennedy", "Hotuarii"]  # le lexique est donné à Whisper
    job = jobs.create("jfk.flac", JobOptions(model_id=model_id, diarize=True,
                                             hotwords=review.hotwords(lexicon)))
    shutil.copy(audio_path, job.input_path)
    started = time.monotonic()
    jobs._run(job)  # exécution directe (sans fil d'exécution séparé)
    assert job.status == "termine", f"échec : {job.status} {job.error}"
    transcript = job.transcript
    text = " ".join(w.text for w in transcript.words)
    print(f"[ok] transcription avec {model_id} en {time.monotonic() - started:.0f} s "
          f"(langue {transcript.language}, {len(transcript.speakers)} personne(s))")
    print("     " + text)
    assert "country" in text.lower(), "le texte attendu n'a pas été reconnu"
    assert transcript.has_speakers, f"séparation des voix absente : {transcript.warnings}"
    assert any(w.probability < 1 for w in transcript.words), "confiance de Whisper absente"
    doubts = review.describe(transcript.words, lexicon)
    print(f"[ok] {len(doubts)} mot(s) à vérifier : "
          + ", ".join(f"{d['text']} ({d['reason']})" for d in doubts))

    for name in FORMATS:
        exported = export(transcript, ExportOptions(format=name, words_per_subtitle=3))
        assert exported.content, name
        print(f"[ok] export {name} : {exported.filename} ({len(exported.content)} octets)")
    print(f"     {len(transcript.speech_regions)} passages de parole détectés : "
          + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in transcript.speech_regions))
    options = ExportOptions(format="srt", words_per_subtitle=3, split_on_sentences=False)
    print(export(transcript, options).content.decode())



def check_video(audio_path: str, model_id: str) -> None:
    """Vidéo verticale faite avec le son de test : transcription, puis vidéo sous-titrée."""
    from autotranscript import models, video
    from autotranscript.exporters import ExportOptions, build_cues
    from autotranscript.jobs import JobManager, JobOptions
    from autotranscript.subtitles import PRESETS, SubtitleStyle, max_text_width, measure_for

    jobs = JobManager(models.DownloadManager())
    job = jobs.create("Vidéo d'essai été.mp4", JobOptions(model_id=model_id))
    subprocess.run([
        video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30", "-i", audio_path, "-shortest",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(job.input_path),
    ], check=True)
    jobs._run(job)
    assert job.status == "termine", f"échec : {job.status} {job.error}"
    assert job.video is not None and job.input_path.exists(), "la vidéo n'a pas été gardée"
    print(f"[ok] vidéo transcrite : {job.video}")
    hardware = video.hardware_encoder()
    print(f"[ok] carte graphique pour l'encodage : {video.hardware_name(hardware) or 'aucune (processeur)'}")

    for name, preset in PRESETS.items():
        style = SubtitleStyle.from_dict({k: v for k, v in preset.items() if k != "name"})
        cues = build_cues(job.transcript, ExportOptions(words_per_subtitle=3), measure_for(style),
                          max_text_width(style))
        image = video.render_frame(job.input_path, job.work_dir, cues, style, job.video, cues[0].start + 0.2)
        assert image[:2] == b"\xff\xd8", "l'aperçu n'est pas une image JPEG"
        output = job.work_dir / f"sortie-{name}.mp4"
        started = time.monotonic()
        video.burn(job.input_path, output, job.work_dir, cues, style, job.video)
        result = video.probe(output)
        assert (result.width, result.height) == (1080, 1920), result
        assert abs(result.duration - job.video.duration) < 0.2, result
        assert result.audio_codecs == ["aac"], result
        print(f"[ok] vidéo sous-titrée « {preset['name']} » en {time.monotonic() - started:.0f} s "
              f"({output.stat().st_size // 1000} ko, {len(cues)} sous-titres)")

    # Miniature : images proposées, image en pleine taille, miniature au début de la vidéo.
    from autotranscript import thumbnail

    proposals = thumbnail.propose_frames(job.input_path, job.video.duration)
    assert proposals and any(p["best"] for p in proposals), proposals
    image = video.capture_frame(job.input_path, job.work_dir, job.video, proposals[0]["time"], cues, style)
    assert image[:4] == b"\x89PNG", "l'image de la miniature n'est pas un PNG"
    (job.work_dir / "miniature-debut-essai.png").write_bytes(image)
    output = job.work_dir / "sortie-miniature.mp4"
    video.burn(job.input_path, output, job.work_dir, cues, style, job.video,
               intro=video.Intro("miniature-debut-essai.png", 3))
    result = video.probe(output)
    assert abs(result.duration - job.video.duration) < 0.2 and result.audio_codecs == ["aac"], result
    print(f"[ok] miniature : {len(proposals)} images proposées, posée au début de la vidéo")
    jobs.cleanup()
    assert not job.work_dir.exists(), "les fichiers de travail n'ont pas été supprimés"


def check_music() -> None:
    """Module Musique : l'ordinateur est reconnu, et le Python de l'application
    sait installer des bibliothèques avec pip, comme pour le moteur de musique
    (ici un petit paquet, dans un dossier à part)."""
    import tempfile
    from pathlib import Path

    from autotranscript import music

    hardware = music.detect_hardware()
    print(f"[ok] musique : ordinateur reconnu ({hardware.kind or 'non pris en charge'}, {hardware.name}, "
          f"{hardware.memory_gb} Go)")
    reason = music.blocker(music.Hardware("cpu", "Processeur", 32, "cpu"))
    assert not reason, reason
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "lib"
        requirements = Path(folder) / "paquets.txt"
        requirements.write_text("toml\n", encoding="utf-8")
        result = subprocess.run(music.pip_command("cpu", target, requirements), capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=300)
        assert result.returncode == 0, result.stdout + result.stderr
        assert (target / "toml").is_dir(), "le paquet n'a pas été installé"
    print("[ok] musique : pip installe des bibliothèques avec le Python de l'application")


def check_server() -> None:
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "autotranscript", "--no-browser", "--port", "8765"]
    )
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen("http://127.0.0.1:8765/api/models", timeout=2) as r:
                    assert r.status == 200
                    print("[ok] serveur démarré, interface joignable")
                    return
            except OSError:
                time.sleep(1)
        raise AssertionError("le serveur n'a pas démarré")
    finally:
        process.terminate()
        process.wait(timeout=10)


def check_window() -> None:
    """La fenêtre de l'application (Edge WebView2 sous Windows) s'ouvre et
    affiche l'interface, puis se referme toute seule."""
    result = subprocess.run(
        [sys.executable, "-B", "-m", "autotranscript", "--test-window", "--port", "8766"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    output = (result.stdout + result.stderr).strip()
    # La console Windows ne sait pas toujours afficher tous les caractères.
    encoding = sys.stdout.encoding or "utf-8"
    print(output.encode(encoding, "replace").decode(encoding))
    assert result.returncode == 0, "la fenêtre ne s'est pas ouverte (détail ci-dessus)"
    print("[ok] fenêtre de l'application ouverte, interface affichée")


def main() -> None:
    audio_path = sys.argv[1]
    model_ids = sys.argv[2:] or ["base"]
    for model_id in model_ids:
        check_transcription(audio_path, model_id)
    check_video(audio_path, model_ids[0])
    check_music()
    check_server()
    check_window()
    print("Tous les tests sont passés.")


if __name__ == "__main__":
    main()

"""Test complet, sur une vraie machine, avant de publier l'installateur.

- télécharge de vrais modèles (Whisper et séparation des voix) ;
- transcrit un vrai fichier audio, avec séparation des voix ;
- crée les quatre exports ;
- démarre le serveur et interroge l'interface.

Usage : python installer/smoke_test.py fichier_audio [modèle ...]
Définir AUTOTRANSCRIPT_MODELS_DIR pour ne pas mélanger les modèles de test
avec ceux de l'application.
"""

import shutil
import subprocess
import sys
import time
import urllib.request


def check_transcription(audio_path: str, model_id: str) -> None:
    from autotranscript import models
    from autotranscript.exporters import FORMATS, ExportOptions, export
    from autotranscript.jobs import JobManager, JobOptions

    downloads = models.DownloadManager()
    for needed in (model_id, models.DIARIZATION_ID):
        started = time.monotonic()
        downloads.ensure(needed)
        print(f"[ok] modèle {needed} téléchargé ({time.monotonic() - started:.0f} s)")

    jobs = JobManager(downloads)
    job = jobs.create("jfk.flac", JobOptions(model_id=model_id, diarize=True))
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

    for name in FORMATS:
        exported = export(transcript, ExportOptions(format=name, words_per_subtitle=3))
        assert exported.content, name
        print(f"[ok] export {name} : {exported.filename} ({len(exported.content)} octets)")
    print(f"     {len(transcript.speech_regions)} passages de parole détectés : "
          + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in transcript.speech_regions))
    options = ExportOptions(format="srt", words_per_subtitle=3, split_on_sentences=False)
    print(export(transcript, options).content.decode())

    from autotranscript import davinci

    summary = davinci.send(transcript, ExportOptions(format="srt", uppercase=True), davinci.DavinciStyle())
    data_file = davinci.data_dir() / davinci.DATA_FILE
    assert data_file.exists() and summary["count"] > 0, summary
    print(f"[ok] envoi vers DaVinci Resolve : {summary['count']} sous-titres dans {summary['folder']}"
          f" (script : {summary['script']})")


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


def main() -> None:
    audio_path = sys.argv[1]
    for model_id in sys.argv[2:] or ["base"]:
        check_transcription(audio_path, model_id)
    check_server()
    print("Tous les tests sont passés.")


if __name__ == "__main__":
    main()

"""Tests de la lecture du son : fichiers normaux et fichiers abîmés."""

import subprocess

import numpy as np
import pytest

from autotranscript import video
from autotranscript.audio import SAMPLE_RATE, AudioError, decode_audio


def make_tone(path, seconds=2.0, codec="libmp3lame"):
    subprocess.run([
        video.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}:sample_rate=44100",
        "-c:a", codec, str(path),
    ], check=True)
    return path


def test_decode_gives_mono_16khz(tmp_path):
    audio = decode_audio(str(make_tone(tmp_path / "son.mp3")))
    assert audio.dtype == np.float32
    assert abs(len(audio) / SAMPLE_RATE - 2.0) < 0.1
    assert 0.1 < abs(audio).max() <= 1.0


def test_decode_reports_progress(tmp_path):
    reported = []
    decode_audio(str(make_tone(tmp_path / "son.mp3")), reported.append)
    assert reported and reported[-1] == 1.0
    assert reported == sorted(reported)


def test_damaged_file_is_read_as_far_as_possible(tmp_path):
    # Un morceau du fichier est écrasé : la lecture continue après le passage abîmé.
    path = make_tone(tmp_path / "son.mp3", seconds=4.0)
    data = bytearray(path.read_bytes())
    middle = len(data) // 2
    data[middle:middle + 4000] = b"\0" * 4000
    path.write_bytes(data)
    audio = decode_audio(str(path))
    assert len(audio) / SAMPLE_RATE > 3.0  # presque tout le fichier, pas seulement le début


def test_unreadable_files_give_a_clear_message(tmp_path):
    with pytest.raises(AudioError):
        decode_audio(str(tmp_path / "absent.mp3"))
    text = tmp_path / "pas-du-son.txt"
    text.write_text("bonjour")
    with pytest.raises(AudioError):
        decode_audio(str(text))

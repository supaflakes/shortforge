"""Tests du lanceur (lancer.py) : sans Internet, sans vraie installation."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

LANCER = Path(__file__).resolve().parent.parent / "lancer.py"


@pytest.fixture
def lancer(tmp_path, monkeypatch):
    """Le lanceur, avec un faux dossier « .venv » et de fausses commandes."""
    spec = importlib.util.spec_from_file_location("lancer_test", LANCER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    venv_dir = tmp_path / ".venv"
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("numpy>=1.24,<3\n")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "VENV_DIR", venv_dir)
    monkeypatch.setattr(module, "REQUIREMENTS", requirements)
    monkeypatch.setattr(module, "STAMP", venv_dir / "installation-ok.txt")
    monkeypatch.setattr(module.sys, "argv", ["lancer.py"])
    monkeypatch.setattr(module.sys, "platform", "linux")

    module.commands = []  # commandes « pip install » demandées
    module.started = []   # démarrages de l'application
    module.pip_ok = True  # réponse de la fausse installation
    module.created = []   # créations de « .venv »

    def fake_run(command):
        command = [str(part) for part in command]
        module.commands.append(command)
        return 0 if module.pip_ok else 1

    def fake_call(command, cwd=None):
        module.started.append(command)
        return 0

    def fake_create(folder, with_pip=True, clear=False):
        module.created.append(folder)
        python = module.venv_python()
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("")

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(module.subprocess, "call", fake_call)
    monkeypatch.setattr(module.venv, "create", fake_create)
    monkeypatch.setattr(module, "pip_works", lambda python: python.exists())
    return module


def wanted(lancer):
    import hashlib

    return hashlib.sha256(lancer.REQUIREMENTS.read_bytes()).hexdigest()


def start(lancer):
    with pytest.raises(SystemExit) as exit_info:
        lancer.main()
    return exit_info.value.code


def make_venv(lancer, stamp=None):
    python = lancer.venv_python()
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("")
    if stamp is not None:
        lancer.STAMP.write_text(stamp)


def test_first_launch_installs_then_starts(lancer):
    assert start(lancer) == 0
    assert lancer.created
    assert any("-r" in command for command in lancer.commands)
    assert lancer.STAMP.read_text() == wanted(lancer)
    assert lancer.started and lancer.started[0][1:3] == ["-m", "autotranscript"]


def test_nothing_installed_when_already_up_to_date(lancer):
    make_venv(lancer, stamp=wanted(lancer))
    assert start(lancer) == 0
    assert lancer.commands == []  # ni pip, ni mise à jour de pip : pas besoin d'Internet
    assert lancer.created == []
    assert lancer.started


def test_offline_update_starts_with_previous_install(lancer, capsys):
    make_venv(lancer, stamp="ancienne-empreinte")
    lancer.pip_ok = False
    assert start(lancer) == 0
    assert lancer.started  # l'application démarre quand même
    assert "ATTENTION" in capsys.readouterr().out
    # L'empreinte n'est pas changée : la mise à jour sera retentée la prochaine fois.
    assert lancer.STAMP.read_text() == "ancienne-empreinte"


def test_failed_first_install_stops_with_message(lancer, capsys):
    lancer.pip_ok = False
    assert start(lancer) == 1
    assert lancer.started == []
    assert "ERREUR" in capsys.readouterr().out
    assert not lancer.STAMP.exists()


def test_interrupted_venv_is_recreated(lancer, monkeypatch):
    make_venv(lancer)  # Python présent, mais pip ne marche pas
    leftover = lancer.VENV_DIR / "reste.txt"
    leftover.write_text("préparation interrompue")
    monkeypatch.setattr(lancer, "pip_works", lambda python: False)
    assert start(lancer) == 0
    assert lancer.created == [lancer.VENV_DIR]
    assert not leftover.exists()
    assert lancer.STAMP.read_text() == wanted(lancer)
    assert lancer.started


def test_mlx_whisper_installed_without_dependencies_on_apple_chip(lancer, monkeypatch):
    monkeypatch.setattr(lancer.sys, "platform", "darwin")
    monkeypatch.setattr(lancer.platform, "machine", lambda: "arm64")
    assert start(lancer) == 0
    mlx = [command for command in lancer.commands if lancer.MLX_WHISPER in command]
    assert mlx and "--no-deps" in mlx[0]


def test_pip_works_with_real_missing_and_broken_python(tmp_path):
    spec = importlib.util.spec_from_file_location("lancer_vrai", LANCER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.pip_works(Path(sys.executable)) is (
        subprocess.run([sys.executable, "-m", "pip", "--version"], capture_output=True).returncode == 0
    )
    assert module.pip_works(tmp_path / "absent" / "python") is False
    broken = tmp_path / "python-abime"
    broken.write_text("")  # fichier vide : ne démarre pas
    assert module.pip_works(broken) is False

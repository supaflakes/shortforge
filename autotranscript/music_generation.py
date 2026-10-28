"""Module Musique : création des morceaux, une demande à la fois (d'un ou
plusieurs morceaux, rangés dans la bibliothèque au fur et à mesure).

Le calcul se fait dans un processus à part (music_worker.py), lancé avec les
bibliothèques du moteur. Il garde le modèle chargé entre deux demandes (le
chargement prend du temps), puis s'arrête après quelques minutes sans rien
faire, pour rendre la mémoire de la carte graphique (la transcription en a
besoin aussi). Annuler arrête ce processus net.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import i18n, models, music, music_library
from .awake import keep_awake
from .desktop import data_dir

IDLE_SECONDS = 300  # le modèle reste chargé 5 minutes après la dernière demande
MIN_DURATION, MAX_DURATION = 10, 600  # secondes (limites d'ACE-Step)
MAX_COUNT = 10
MAX_PROMPT = 500
MAX_STRUCTURE = 1000
# Variante d'un morceau : même point de départ, mélangé avec un nouveau
# (« retake » d'ACE-Step) ; 0 : le même morceau, 1 : un morceau tout autre.
VARIATIONS = {"tres_proche": 0.15, "proche": 0.3, "differente": 0.5}
MIN_PASSAGE, MAX_PASSAGE = 3, 90  # passage refait : de 3 s à 1 min 30 (conseil d'ACE-Step)
# Reprise d'un morceau (« cover » d'ACE-Step) : la part du calcul guidée par la
# structure de l'original (mélodie, rythme, accords), le reste suivant
# librement la description (valeurs conseillées par ACE-Step selon le
# changement de style voulu, du plus grand au plus léger).
FIDELITIES = {"libre": 0.4, "equilibree": 0.6, "fidele": 0.8, "tres_fidele": 1.0}
# « Garder la mélodie » : le calcul part du son de l'original, brouillé, plutôt
# que de rien (ACE-Step conseille de 0,1 à 0,25).
MELODY = 0.2
# Créativité du compositeur : la « température » à laquelle il choisit la
# mélodie et l'arrangement. 0,85 : le réglage d'ACE-Step ; plus haut, des choix
# moins attendus mais parfois moins cohérents (ACE-Step conseille de 0,9 à 1,1
# pour des morceaux plus variés).
CREATIVITY = {"normale": 0.85, "inventive": 1.1}


class WorkerStopped(Exception):
    pass


def _composers_path() -> Path:
    return data_dir() / "musique-compositeur.json"


def known_composers() -> dict:
    """Le compositeur de chaque version, la dernière fois qu'elle a servi sur
    cet ordinateur (gardé d'un lancement à l'autre) : {"xl": {"used": true,
    "reason": ""}} ; sans compositeur, « reason » dit pourquoi."""
    try:
        composers = json.loads(_composers_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return composers if isinstance(composers, dict) else {}


def _remember_composer(version_id: str, used: bool, reason: str) -> None:
    composers = known_composers()
    if composers.get(version_id) == {"used": used, "reason": reason}:
        return
    composers[version_id] = {"used": used, "reason": reason}
    path = _composers_path()
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(json.dumps(composers), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass  # connu seulement jusqu'à la fermeture


class Worker:
    """Le processus qui crée la musique, avec une version du modèle chargée."""

    def __init__(self, version: music.MusicVersion) -> None:
        self.version = version
        self.device = ""
        self.lm = False
        self.lm_reason = ""  # sans compositeur : « processeur », « memoire » ou « erreur »
        self.log_path = data_dir() / "musique.log"  # journal d'ACE-Step, en cas de problème
        work = music.music_root() / "travail"
        shutil.rmtree(work, ignore_errors=True)  # restes d'une création interrompue
        work.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        with open(self.log_path, "w", encoding="utf-8") as log:
            self.process = subprocess.Popen(
                [music.python_exe(), "-m", "autotranscript.music_worker", str(music.engine_dir()),
                 str(music.checkpoints_dir()), version.dit, version.lm],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                encoding="utf-8", errors="replace", cwd=str(models.ROOT_DIR), env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

    def alive(self) -> bool:
        return self.process.poll() is None

    def read(self) -> dict:
        """Le message suivant du processus (WorkerStopped s'il s'est arrêté)."""
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise WorkerStopped()
            try:
                return json.loads(line)
            except ValueError:
                continue  # ligne qui n'est pas un message

    def wait_ready(self) -> None:
        event = self.read()
        if event.get("event") == "error":
            raise music.MusicError(event.get("message") or "Le modèle de musique n'a pas pu être chargé.")
        if event.get("event") != "ready":
            raise WorkerStopped()
        self.device = str(event.get("device", ""))
        self.lm = bool(event.get("lm"))
        self.lm_reason = "" if self.lm else str(event.get("lm_reason") or "erreur")

    def send(self, request: dict) -> None:
        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()
        except OSError as exc:
            raise WorkerStopped() from exc

    def stop(self) -> None:
        if self.alive():
            self.process.kill()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            pass


@dataclass
class MusicTask:
    """Une demande : `count` morceaux d'après la même description. `origin` :
    le morceau d'origine, pour des variantes ou pour refaire un de ses
    passages (`passage` : début et fin, en secondes) ; `reference` : nom du
    morceau de référence, s'il sert ; `cover` : pour une reprise, le nom du
    morceau à reprendre (`of`) et les réglages (`fidelity`, `melody`, `exact`)."""

    prompt: str
    style: str
    structure: str
    duration: int
    bpm: Optional[int]
    count: int
    version: str
    lang: str
    reference: str = ""
    origin: Optional[dict] = None
    variation: str = ""  # écart des variantes (VARIATIONS)
    passage: Optional[tuple[float, float]] = None
    cover: Optional[dict] = None
    creativity: str = "normale"  # du compositeur (CREATIVITY)
    style_plan: str = ""  # plan « Automatique » : celui du style, s'il sert (music_library.style_plan)
    composer: Optional[bool] = None  # le compositeur a-t-il préparé les morceaux ? (connu au chargement)
    composer_reason: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "en_cours"  # en_cours, termine, erreur, annule
    index: int = 0  # morceau en cours (0 : le premier)
    stage: str = "preparation"  # preparation, chargement (du modèle), composition, creation, finition
    fraction: float = 0.0  # avancement du morceau en cours
    tracks: list = field(default_factory=list)  # morceaux créés (identifiants)
    error: str = ""
    device: str = ""
    started_at: float = field(default_factory=time.time)
    cancel: threading.Event = field(default_factory=threading.Event)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "status": self.status,
            "index": self.index,
            "count": self.count,
            "stage": self.stage,
            "fraction": self.fraction,
            "progress": min((self.index + self.fraction) / self.count, 1.0),
            "tracks": list(self.tracks),
            "error": self.error,
            "device": self.device,
            "composer": self.composer,
            "composer_reason": self.composer_reason,
            "variant_of": self.origin["title"] if self.origin and not self.passage else "",
            "passage_of": self.origin["title"] if self.origin and self.passage else "",
            "cover_of": self.cover["of"] if self.cover else "",
            "elapsed": round(time.time() - self.started_at, 1),
            "prompt": self.prompt,
            "duration": self.duration,
        }


def parse_request(body: dict) -> dict:
    """Vérifie une demande de la page ; ValueError avec un message clair sinon."""
    prompt = " ".join(str(body.get("prompt") or "").split())[:MAX_PROMPT]
    style = str(body.get("style") or "")
    if music_library.get_style(style) is None:
        style = ""
    if not prompt and style:
        prompt = music_library.get_style(style).prompt
    if not prompt and body.get("cover") is None:  # une reprise sans description garde le style de l'original
        raise ValueError("Décrivez la musique, ou choisissez un style.")
    structure = body.get("structure") or ""
    if not isinstance(structure, str):
        raise ValueError("Plan du morceau invalide.")
    variant = body.get("variant")
    if variant is not None:
        if not isinstance(variant, dict) or not isinstance(variant.get("track"), str) \
                or variant.get("amount", "proche") not in VARIATIONS:
            raise ValueError("Variante invalide.")
        variant = {"track": variant["track"], "amount": variant.get("amount", "proche")}
    passage = body.get("passage")
    if passage is not None:
        if not isinstance(passage, dict) or variant is not None or not isinstance(passage.get("track"), str):
            raise ValueError("Passage invalide.")
        start, end = passage.get("start"), passage.get("end")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (start, end)):
            raise ValueError("Passage invalide.")
        if start < 0 or not MIN_PASSAGE <= end - start <= MAX_PASSAGE:
            raise ValueError(f"Le passage doit durer entre {MIN_PASSAGE} secondes et 1 min 30.")
        passage = {"track": passage["track"], "start": round(float(start), 2), "end": round(float(end), 2)}
    cover = body.get("cover")
    if cover is not None:
        if not isinstance(cover, dict) or passage is not None or cover.get("fidelity", "fidele") not in FIDELITIES \
                or not all(isinstance(cover.get(name, False), bool) for name in ("melody", "exact")):
            raise ValueError("Reprise invalide.")
        cover = {"fidelity": cover.get("fidelity", "fidele"), "melody": cover.get("melody", False),
                 "exact": cover.get("exact", False)}
    duration = body.get("duration", 60)
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError("Durée invalide.")
    bpm = body.get("bpm")
    if bpm in ("", 0):
        bpm = None
    if bpm is not None and (isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not 30 <= bpm <= 300):
        raise ValueError("Le tempo doit être entre 30 et 300 BPM.")
    count = body.get("count", 1)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
        raise ValueError(f"Le nombre de morceaux doit être entre 1 et {MAX_COUNT}.")
    creativity = body.get("creativity") or "normale"
    if not isinstance(creativity, str) or creativity not in CREATIVITY:
        raise ValueError("Créativité invalide.")
    return {
        "prompt": prompt,
        "style": style,
        "structure": music_library.clean_structure(structure, MAX_STRUCTURE),
        "duration": int(min(max(duration, MIN_DURATION), MAX_DURATION)),
        "bpm": int(bpm) if bpm is not None else None,
        "count": count,
        "creativity": creativity,
        "version": str(body.get("version") or ""),
        "reference": bool(body.get("reference")),
        "variant": variant,
        "passage": passage,
        "cover": cover,
    }


class MusicGenerator:
    def __init__(self, downloads: music.MusicDownloads) -> None:
        self.downloads = downloads
        self._lock = threading.Lock()
        self.task: Optional[MusicTask] = None
        self._worker: Optional[Worker] = None
        self._idle: Optional[threading.Timer] = None

    def busy(self) -> bool:
        task = self.task
        return task is not None and task.status == "en_cours"

    def start(self, body: dict, lang: str = "fr") -> MusicTask:
        request = parse_request(body)
        try:
            version = music.get_version(request["version"])
        except KeyError:
            raise music.MusicError("Choisissez une version du modèle de musique.") from None
        if not music.version_ready(version, self.downloads.hardware()):
            raise music.MusicError(f"La version {version.name} n'est pas installée.")
        if self.downloads.busy():
            raise music.MusicError("Attendez la fin du téléchargement de la musique.")
        reference = ""
        if request["reference"]:
            info = music_library.reference_info()
            if info is None:
                raise music.MusicError("Le morceau de référence est introuvable : choisissez-le à nouveau.")
            reference = info["name"]
        origin = None
        if request["variant"]:
            track = music_library.get_track(request["variant"]["track"])
            if track is None:
                raise music.MusicError("Le morceau d'origine de cette variante n'existe plus.")
            origin = {"id": track["id"], "title": track["title"], "seed": int(track.get("seed") or 0)}
        passage = None
        if request["passage"]:
            track = music_library.get_track(request["passage"]["track"])
            if track is None:
                raise music.MusicError("Ce morceau n'existe plus.")
            start, end = request["passage"]["start"], request["passage"]["end"]
            if end > float(track.get("duration") or 0) + 0.5:
                raise music.MusicError("Le passage dépasse la fin du morceau.")
            origin = {"id": track["id"], "title": track["title"], "path": track["path"],
                      "duration": float(track.get("duration") or 0)}
            passage = (start, end)
        cover = None
        if request["cover"]:
            info = music_library.reference_info("cover")
            if info is None:
                raise music.MusicError("Le morceau à reprendre est introuvable : choisissez-le à nouveau.")
            cover = {"of": info["name"], **request["cover"]}
            # La reprise suit l'original : sa durée, son tempo et ses étapes.
            request.update(duration=round(info["duration"]), bpm=None, structure="")
        # Plan « Automatique » avec un style : le plan de ce style (pas pour une reprise).
        style_plan = "" if cover or request["structure"] else music_library.style_plan(
            request["style"], request["prompt"], request["duration"])
        with self._lock:
            if self.busy():
                raise music.MusicBusy("Une création de musique est déjà en cours.")
            task = MusicTask(prompt=request["prompt"], style=request["style"], structure=request["structure"],
                             duration=request["duration"], bpm=request["bpm"], count=request["count"],
                             version=request["version"], lang=lang, reference=reference, origin=origin,
                             variation=request["variant"]["amount"] if request["variant"] else "", passage=passage,
                             cover=cover, creativity=request["creativity"], style_plan=style_plan)
            self.task = task
            self._cancel_idle()
        threading.Thread(target=self._run, args=(task, version), daemon=True).start()
        return task

    def cancel(self) -> None:
        task = self.task
        if task is not None and task.status == "en_cours":
            task.cancel.set()
            worker = self._worker
            if worker is not None:
                worker.stop()  # le calcul en cours s'arrête net

    def uses(self, version_id: str) -> bool:
        """Cette version est-elle chargée ou en train de servir ?"""
        worker = self._worker
        return self.busy() or (worker is not None and worker.alive() and worker.version.id == version_id)

    def _worker_for(self, version: music.MusicVersion, task: MusicTask) -> Worker:
        worker = self._worker
        if worker is not None and worker.alive() and worker.version.id == version.id:
            return worker
        if worker is not None:
            worker.stop()
        task.stage, task.fraction = "chargement", 0.0
        worker = Worker(version)
        self._worker = worker
        if task.cancel.is_set():  # annulé pendant le lancement
            worker.stop()
        worker.wait_ready()
        return worker

    def _run(self, task: MusicTask, version: music.MusicVersion) -> None:
        status, error = "termine", ""
        with keep_awake("création de musique"):
            try:
                for index in range(task.count):
                    if task.cancel.is_set():
                        raise WorkerStopped()
                    task.index, task.fraction = index, 0.0
                    worker = self._worker_for(version, task)
                    task.device = worker.device
                    _remember_composer(version.id, worker.lm, worker.lm_reason)
                    if not task.passage and not task.cover:  # ACE-Step s'en passe pour un passage ou une reprise
                        task.composer, task.composer_reason = worker.lm, worker.lm_reason
                    self._make_track(task, version, worker)
            except WorkerStopped:
                status, error = "erreur", ("La création de musique s'est arrêtée (mémoire insuffisante ?). "
                                           "Essayez une durée plus courte ou une version plus légère.")
            except music.MusicError as exc:
                status, error = "erreur", str(exc)
            except Exception as exc:
                status, error = "erreur", f"La création de musique a échoué : {exc}"
            if task.cancel.is_set():
                status, error = "annule", ""
            if status != "termine":
                if status == "erreur":
                    self.stop_worker()  # à recharger proprement la prochaine fois
                shutil.rmtree(music.music_root() / "travail", ignore_errors=True)
            # L'état est donné en dernier : tout est rangé quand la page l'apprend.
            task.error = error
            task.status = status
            self._schedule_idle()

    def _make_track(self, task: MusicTask, version: music.MusicVersion, worker: Worker) -> None:
        folder = music_library.library_dir()
        folder.mkdir(parents=True, exist_ok=True)
        if task.passage:
            base = music_library.passage_title(task.origin["title"], task.lang)
        elif task.origin:
            base = music_library.variant_title(task.origin["title"], task.lang)
        elif task.cover:
            base = music_library.cover_title(task.cover["of"], task.lang)
        else:
            base = music_library.base_title(task.prompt, task.style, task.lang)
        title = music_library.numbered_title(base, music_library.taken_titles())
        output = music_library.free_path(folder, title)
        # Une variante part du point de départ de son morceau d'origine, mélangé à un nouveau.
        variant = task.origin is not None and not task.passage
        seed = task.origin["seed"] if variant else random.randint(0, 2**31 - 1)
        variation = None
        if variant:
            variation = {"of": task.origin["id"], "seed": random.randint(0, 2**31 - 1),
                         "amount": VARIATIONS[task.variation]}
        work = music.music_root() / "travail"
        passage = None
        if task.passage:
            # Une copie du morceau d'origine : il peut être renommé ou supprimé pendant ce temps.
            source = work / f"origine-{task.id}.wav"
            try:
                work.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(task.origin["path"], source)
            except OSError:
                raise music.MusicError("Le morceau d'origine est introuvable.") from None
            passage = {"source": str(source), "start": task.passage[0], "end": task.passage[1],
                       "ending": task.passage[1] >= task.origin["duration"] - 1}  # la fin aussi est refaite
        cover = reference = None
        if task.reference:
            reference = music_library.reference_path()
        elif task.cover and not task.prompt:
            reference = music_library.reference_path("cover")  # sans description : le son de l'original
        if task.cover:
            cover = {"source": str(music_library.reference_path("cover")),
                     "strength": FIDELITIES[task.cover["fidelity"]],
                     "melody": MELODY if task.cover["melody"] else 0.0, "exact": task.cover["exact"]}
        try:
            worker.send({
                "prompt": task.prompt, "structure": task.structure or task.style_plan, "duration": task.duration,
                "bpm": task.bpm, "seed": seed, "retake_seed": variation["seed"] if variation else None,
                "retake_variance": variation["amount"] if variation else 0.0,
                "reference": str(reference) if reference else None,
                "passage": passage, "cover": cover, **version.settings,
                "lm_temperature": CREATIVITY[task.creativity], "output": str(output), "work": str(work),
            })
            while True:
                event = worker.read()
                kind = event.get("event")
                if kind == "progress":
                    task.stage = str(event.get("stage") or task.stage)
                    task.fraction = float(event.get("fraction") or 0.0)
                elif kind == "error":
                    raise music.MusicError(f"La création du morceau a échoué : {event.get('message', '')}")
                elif kind == "done":
                    break
        finally:
            if passage:
                try:
                    Path(passage["source"]).unlink(missing_ok=True)
                except OSError:
                    pass  # encore ouvert (Windows) : le dossier de travail est vidé au prochain lancement
        if not output.is_file():
            raise music.MusicError("Le morceau créé est introuvable.")
        track = music_library.add_track(
            title=title, path=output, prompt=task.prompt, style=task.style, structure=task.structure,
            reference=task.reference, duration=event.get("duration") or task.duration, bpm=event.get("bpm"),
            keyscale=event.get("keyscale", ""), seed=seed, version=version.id,
            composer=None if task.passage or task.cover else worker.lm,
            creativity=None if task.passage or task.cover else task.creativity, variation=variation, cover=task.cover,
            passage={"of": task.origin["id"], "start": task.passage[0], "end": task.passage[1]} if task.passage else None)
        task.tracks.append(track["id"])
        task.fraction = 1.0

    def _cancel_idle(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None

    def _schedule_idle(self) -> None:
        with self._lock:
            self._cancel_idle()
            self._idle = threading.Timer(IDLE_SECONDS, self._stop_if_idle)
            self._idle.daemon = True
            self._idle.start()

    def _stop_if_idle(self) -> None:
        with self._lock:
            if not self.busy():
                self.stop_worker()

    def stop_worker(self) -> None:
        """Arrête le processus de création (mémoire rendue)."""
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.stop()

    def busy_with(self) -> Optional[str]:
        """Ce qui est en cours, en une phrase (None si rien) : avant de fermer l'application."""
        if self.busy():
            return i18n.tr("La musique est en cours de création.")
        if self.downloads.busy():
            return i18n.tr("La musique est en cours de téléchargement.")
        return None

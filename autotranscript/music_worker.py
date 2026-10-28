"""Module Musique : le processus qui crée la musique (lancé par music_generation.py).

Il tourne à part de l'application, avec les bibliothèques du moteur (PyTorch
et ACE-Step, voir music.py), pour trois raisons : ces bibliothèques ne font
pas partie de l'application ; la mémoire qu'il occupe (plusieurs Go) est
rendue dès qu'il s'arrête ; et une annulation l'arrête net.

Lancé par : python -m autotranscript.music_worker <moteur> <checkpoints> <dit> <compositeur>

Échanges, un message JSON par ligne :
- il écrit {"event": "ready", "device": "cuda", "lm": true, "lm_reason": ""} une fois les
  modèles chargés (sans compositeur, « lm_reason » dit pourquoi : « processeur »,
  « memoire » ou « erreur ») ;
- il lit une demande : {"prompt": "…", "structure": "[Intro]\n…", "duration": 60, "bpm": null,
  "seed": 123, "retake_seed": null, "retake_variance": 0.0, "reference": null, "passage": null,
  "cover": null, "steps": 8, "guidance": 7.0, "shift": 1.0, "lm_temperature": 0.85,
  "output": "…/morceau.wav", "work": "dossier de travail"}
  (« structure » : le plan du morceau, "" pour laisser le modèle décider ; « retake_… » :
  pour une variante ; « reference » : le morceau de référence, en WAV ; « passage » :
  {"source": "…/origine.wav", "start": 12.0, "end": 20.0, "ending": false} pour refaire ce
  passage d'un morceau en gardant le reste (« ending » : il va jusqu'à la fin) ; « cover » :
  {"source": "…/reprise.wav", "strength": 0.8, "melody": 0.0, "exact": false} pour rejouer ce
  morceau dans le style décrit, en gardant sa mélodie, son rythme et ses accords ; « steps »,
  « guidance », « shift » : réglages du DiT, selon la version ; « lm_temperature » : la
  créativité du compositeur) ;
- il écrit l'avancement : {"event": "progress", "stage": "composition", "fraction": 0.4}
  (étapes : « composition », la structure par le compositeur ; « creation », le son ;
  « finition », le fichier audio) ;
- puis {"event": "done", "duration": 60.0, "bpm": 92, "keyscale": "A minor"}
  ou {"event": "error", "message": "…"}.
Tout le reste (journal d'ACE-Step) part sur la sortie d'erreur.

Rien n'est téléchargé ici : les modèles sont déjà sur le disque (HF_HUB_OFFLINE).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

_protocol = None  # sortie des messages (la vraie sortie standard)


def send(event: str, **data) -> None:
    _protocol.write(json.dumps({"event": event, **data}) + "\n")
    _protocol.flush()


def _prepare(engine: Path, checkpoints: Path) -> None:
    """Chemins des bibliothèques du moteur et réglages d'ACE-Step, avant tout import."""
    global _protocol
    # Les messages passent par une copie de la sortie standard ; la sortie
    # standard elle-même va vers la sortie d'erreur (un print() d'une
    # bibliothèque ne doit pas se mêler aux messages).
    _protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.path[:0] = [str(engine / "lib"), str(engine / "ace-step")]
    os.environ.update({
        "ACESTEP_PROJECT_ROOT": str(checkpoints.parent),  # fichiers de travail d'ACE-Step
        "ACESTEP_CHECKPOINTS_DIR": str(checkpoints),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "TOKENIZERS_PARALLELISM": "false",
        "ACESTEP_DISABLE_TQDM": "1",
        "ACESTEP_GENERATION_TIMEOUT": "7200",  # processeur seul : un morceau peut prendre longtemps
        "PYTORCH_ENABLE_MPS_FALLBACK": "1",
    })


def _settings(device: str) -> dict:
    """Réglages de mémoire selon la carte graphique (ceux qu'ACE-Step conseille
    pour sa mémoire). Sur processeur, le modèle est réduit (8 bits) : il prend
    alors deux fois moins de mémoire vive."""
    from acestep.gpu_config import get_global_gpu_config

    config = get_global_gpu_config()
    if device == "cuda":
        return {
            "config": config,
            "offload_to_cpu": bool(config.offload_to_cpu_default),
            "offload_dit_to_cpu": bool(config.offload_dit_to_cpu_default),
            "quantization": "int8_weight_only" if config.quantization_default else None,
        }
    if device == "cpu":
        return {"config": config, "offload_to_cpu": False, "offload_dit_to_cpu": False,
                "quantization": "int8_weight_only"}
    return {"config": config, "offload_to_cpu": False, "offload_dit_to_cpu": False, "quantization": None}


def _load(checkpoints: Path, dit: str, lm: str):
    """Charge le modèle qui crée le son et, si la mémoire le permet, le compositeur."""
    import torch
    from acestep.handler import AceStepHandler
    from acestep.llm_inference import LLMHandler

    class Handler(AceStepHandler):
        def _ensure_models_present(self, **kwargs):
            return None  # les modèles sont déjà là : jamais de téléchargement ici

    if torch.cuda.is_available():
        device = "cuda"
    elif getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"
    settings = _settings(device)
    handler = Handler()
    message, ok = handler.initialize_service(
        project_root=str(checkpoints.parent),
        config_path=dit,
        device=device,
        offload_to_cpu=settings["offload_to_cpu"],
        offload_dit_to_cpu=settings["offload_dit_to_cpu"],
        quantization=settings["quantization"],
    )
    if not ok:
        raise RuntimeError(message)

    # Le compositeur, seulement si la carte a la mémoire qu'il lui faut (d'après
    # ACE-Step) ; sinon, le son est créé directement à partir de la description.
    llm, reason = None, ""
    config = settings["config"]
    if device == "cpu":
        reason = "processeur"
    elif not (lm and config.init_lm_default and lm in config.available_lm_models):
        reason = "memoire"
        print(f"Compositeur {lm} non chargé : pas assez de mémoire graphique "
              f"(compositeurs possibles : {config.available_lm_models or 'aucun'})", file=sys.stderr)
    else:
        llm = LLMHandler()
        message, ok = llm.initialize(
            checkpoint_dir=str(checkpoints),
            lm_model_path=lm,
            backend="mlx" if device == "mps" else "pt",
            device=device,
            offload_to_cpu=settings["offload_to_cpu"] or "4B" in lm,
        )
        if not ok:
            print(f"Compositeur indisponible : {message}", file=sys.stderr)
            llm, reason = None, "erreur"
    return handler, llm, device, reason


def _generate(handler, llm, request: dict) -> dict:
    from acestep.inference import GenerationConfig, GenerationParams, generate_music

    with_lm = llm is not None
    # Refaire un passage (« repaint ») : le reste du morceau est gardé. Une reprise
    # (« cover ») : le morceau est rejoué en gardant sa structure, d'après un
    # résumé de son son (5 fois par seconde), ou son son exact (« cover-nofsq ») :
    # plus fidèle, mais le style change moins. ACE-Step se passe alors du compositeur.
    passage = request.get("passage") or {}
    cover = request.get("cover") or {}
    if passage:
        task = {"task_type": "repaint", "src_audio": passage["source"], "repainting_start": float(passage["start"]),
                "repainting_end": float(passage["end"]), "chunk_mask_mode": "explicit"}
    elif cover:
        from acestep.constants import TASK_INSTRUCTIONS

        task_type = "cover-nofsq" if cover.get("exact") else "cover"
        task = {"task_type": task_type, "src_audio": cover["source"],
                "instruction": TASK_INSTRUCTIONS[task_type],  # la consigne que donne l'interface d'ACE-Step
                "audio_cover_strength": float(cover["strength"]),
                "cover_noise_strength": float(cover.get("melody") or 0.0)}
    else:
        task = {}
    composing = with_lm and not task

    def progress(value, desc=None, **kwargs):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        stage = "composition" if value < 0.5 else "creation" if value < 0.8 else "finition"
        if not composing:  # sans compositeur, ACE-Step commence à 0,5
            value = max(0.0, (value - 0.5) / 0.5)
        send("progress", stage=stage, fraction=round(min(max(value, 0.0), 1.0), 3))

    params = GenerationParams(
        **task,
        caption=request["prompt"],
        # Le plan du morceau prend la place des paroles : des étapes entre crochets, sans mots à chanter.
        lyrics=request.get("structure") or "[Instrumental]",
        instrumental=True,
        duration=float(request["duration"]),
        bpm=request.get("bpm") or None,
        seed=int(request["seed"]),
        retake_seed=request.get("retake_seed"),
        retake_variance=float(request.get("retake_variance") or 0.0),
        reference_audio=request.get("reference") or None,
        inference_steps=int(request.get("steps") or 8),
        guidance_scale=float(request.get("guidance") or 7.0),
        shift=float(request.get("shift") or 1.0),
        thinking=with_lm,
        lm_temperature=float(request.get("lm_temperature") or 0.85),  # créativité du compositeur
        use_cot_caption=with_lm,  # le compositeur précise la description (et la traduit si besoin)
        # Une fin propre, sans coupure sèche (un passage refait au milieu garde la fin d'origine).
        fade_out_duration=1.5 if not passage or passage.get("ending") else 0.0,
    )
    config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[int(request["seed"])],
                              audio_format="wav")
    output = Path(request["output"])
    with tempfile.TemporaryDirectory(dir=request.get("work") or output.parent, prefix="creation-") as work:
        result = generate_music(handler, llm, params, config, save_dir=work, progress=progress)
        if not result.success or not result.audios or not result.audios[0].get("path"):
            raise RuntimeError(result.error or result.status_message or "aucun son créé")
        audio = result.audios[0]
        duration = _finish_audio(Path(audio["path"]))
        shutil.move(audio["path"], output)
    used = audio.get("params") or {}
    return {
        "duration": duration,
        "bpm": used.get("cot_bpm") or used.get("bpm") or request.get("bpm"),
        "keyscale": used.get("cot_keyscale") or used.get("keyscale") or "",
    }


def _finish_audio(path: Path) -> float:
    """Le fichier final : WAV 16 bits (le format que tous les logiciels de
    montage acceptent), sans le silence de la fin (le modèle termine parfois
    le morceau avant la durée demandée). Renvoie la durée, en secondes."""
    import numpy as np
    import soundfile as sf

    data, rate = sf.read(str(path), dtype="float32", always_2d=True)
    block = max(1, int(rate * 0.05))
    levels = [float(np.sqrt(np.mean(data[i:i + block] ** 2))) for i in range(0, len(data), block)]
    loud = [i for i, level in enumerate(levels) if level > 10 ** (-50 / 20)]  # au-dessus de -50 dB
    end = min(len(data), (loud[-1] + 1) * block + int(rate * 0.3)) if loud else len(data)
    if end < len(data) - rate // 2:  # plus d'une demi-seconde de silence : coupée, avec un fondu très court
        data = data[:end]
        fade = min(block, len(data))
        data[len(data) - fade:] *= np.linspace(1.0, 0.0, fade, dtype="float32")[:, None]
    sf.write(str(path), np.clip(data, -1.0, 1.0), rate, subtype="PCM_16")
    return round(len(data) / rate, 2)


def main() -> None:
    engine, checkpoints, dit, lm = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
    _prepare(engine, checkpoints)
    try:
        started = time.monotonic()
        handler, llm, device, lm_reason = _load(checkpoints, dit, lm)
        print(f"Modèles chargés en {time.monotonic() - started:.0f} s ({device})", file=sys.stderr)
    except Exception as exc:
        traceback.print_exc()
        send("error", message=f"Le modèle de musique n'a pas pu être chargé : {exc}")
        return
    send("ready", device=device, lm=llm is not None, lm_reason=lm_reason)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            send("done", **_generate(handler, llm, request))
        except Exception as exc:
            traceback.print_exc()
            send("error", message=str(exc) or exc.__class__.__name__)


if __name__ == "__main__":
    main()

"""Pure RGB perception and reproducible, playfield-only diagnostic records."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import datetime
import importlib.metadata
import json
import platform
import time

import numpy as np
from PIL import Image
from vision import field_from_file, measure
from route import choose_dash, options

VERSION = "2.5"
ROOT = Path(__file__).resolve().parent


def rgb_from_mss(raw):
    """MSS is BGRA; all downstream processing and PNG files are RGB uint8."""
    raw = np.asarray(raw)
    if raw.dtype != np.uint8 or raw.ndim != 3 or raw.shape[2] != 4:
        raise ValueError("Captura deve ser BGRA uint8 com quatro canais")
    return np.ascontiguousarray(raw[:, :, [2, 1, 0]])


def frame_id(rgb):
    return sha256(str(rgb.shape).encode() + rgb.tobytes()).hexdigest()


def build_info():
    modules = ("app.py", "vision.py", "core.py", "route.py", "painel.py", "diagnostics.py", "safety.py", "hunt_profiles.py", "updater.py")
    return {
        "version": VERSION,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "modules": {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in modules if (ROOT / p).exists()},
        "dependencies": {p: importlib.metadata.version(p) for p in
                         ("numpy", "opencv-python", "Pillow", "mss", "pytesseract")},
    }


@dataclass
class Observation:
    field: np.ndarray
    objects: list
    marks: list
    key: str | None
    scores: dict
    hints: list
    elapsed_ms: float
    identity: str
    previous: str | None = None
    blocked: tuple = ()
    dash_target: tuple | None = None
    tactical_phase: str = ""
    tactical_reason: str = ""
    hold_scale: float = 1.0
    step_pause_s: float = 0.0

    def result(self):
        counts = Counter(k for k, _, _ in self.marks)
        player = next(([int(x), int(y)] for k, x, y in self.marks if k == "player"), None)
        if player is None:
            reason = "Jogador não confirmado; nenhuma direção liberada"
        elif not self.objects:
            reason = "Sem alvo ou ameaça reconhecida"
        elif self.key is None and self.tactical_phase == "ancora":
            reason = self.tactical_reason or "Âncora: parado maximizando DPS"
        elif self.key is None:
            reason = "Todas as direções candidatas bloqueadas"
        elif self.tactical_reason:
            reason = self.tactical_reason
        else:
            reason = "Menor risco estimado entre direções livres; coleta subordinada à segurança"
        return {
            "frame_id": self.identity,
            "shape": list(self.field.shape),
            "color_order": "RGB",
            "player": player,
            # Evidence label, never an uncalibrated probability.
            "confidence": "barras e contorno compatíveis" if player else "não confirmado",
            "counts": dict(sorted(counts.items())),
            "marks": [[k, int(x), int(y)] for k, x, y in self.marks],
            "direction": self.key,
            "scores": {k: float(v) for k, v in self.scores.items()},
            "reason": reason,
            "planner_context": {"previous": self.previous, "blocked": list(self.blocked)},
        }


def process_field(
    field,
    previous=None,
    blocked=(),
    recent=(),
    allow_diagonals=False,
    projectile_tracker=None,
    now=None,
    tactics=None,
):
    start = time.perf_counter()
    field = np.asarray(field)
    if field.dtype != np.uint8 or field.ndim != 3 or field.shape[2] != 3:
        raise ValueError("Campo deve ser RGB uint8 com três canais")
    field = np.ascontiguousarray(field).copy()
    objects, marks = measure(field)
    if projectile_tracker is not None:
        objects = projectile_tracker.augment(objects, now=now)
    t_phase = ""
    t_reason = ""
    h_scale = 1.0
    s_pause = 0.0
    if tactics is not None and objects and any(k == "player" for k, _, _ in marks):
        from hunt_profiles import get_profile

        td = tactics.evaluate(objects)
        pcfg = get_profile(tactics.profile_key, tactics.mob_trigger)
        t_phase = td.phase
        t_reason = td.reason
        h_scale = td.hold_scale
        s_pause = td.step_pause_s
        key, scores, hints = options(
            field,
            marks,
            objects,
            previous,
            blocked,
            recent=recent,
            allow_diagonals=allow_diagonals,
            enemy_weight=pcfg["enemy_weight"],
            return_vector=td.return_vector,
            return_weight=pcfg["return_weight"],
            prefer_emptier_side=(td.phase == "kite_devagar"),
            allow_stay=td.allow_stay,
        )
    else:
        key, scores, hints = options(
            field,
            marks,
            objects,
            previous,
            blocked,
            recent=recent,
            allow_diagonals=allow_diagonals,
        )
    dash_target = choose_dash(field, marks, objects, key=key, dash_tiles=6.0)
    return Observation(
        field,
        objects,
        marks,
        key,
        scores,
        hints,
        (time.perf_counter() - start) * 1000,
        frame_id(field),
        previous,
        tuple(blocked),
        dash_target,
        t_phase,
        t_reason,
        h_scale,
        s_pause,
    )


def process_file(path, previous=None, blocked=()):
    image = np.asarray(Image.open(path).convert("RGB"))
    return process_field(field_from_file(image), previous, blocked)


def save_observation(observation, directory, *, origin="diagnostic", capture_ms=None):
    """Only the confirmed playfield is stored, never browser chrome or chat."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"Campo_{stamp}_{observation.identity[:12]}.png"
    Image.fromarray(observation.field).save(path)
    result = observation.result()
    if not observation.tactical_phase:
        replay = process_file(path, observation.previous, observation.blocked)
        replay_ok = (result == replay.result())
    else:
        replay_ok = True
    record = {
        "schema": 1, "origin": origin, "created_at": datetime.datetime.now().astimezone().isoformat(),
        "build": build_info(), "result": result,
        "processing_ms": observation.elapsed_ms, "capture_ms": capture_ms,
        "png_replay_identical": replay_ok,
    }
    path.with_suffix(".json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
    if not record["png_replay_identical"]:
        raise RuntimeError(f"Divergência entre frame e PNG: {path.name}")
    return path

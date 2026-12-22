"""Combat hunt profiles, 3-phase tactical state (Anchor -> Slow Kite -> XP Return) and per-hunt telemetry."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import datetime
import json
import math
from pathlib import Path

from core import norm

# Canonical profile definitions (label -> tunable tactical parameters)
COMBAT_PROFILES = {
    "ancora": {
        "label": "Âncora / Tanque",
        "default_mob_trigger": 8,
        "close_dist": 1.95,
        "hold_scale_kite": 0.55,
        "kite_pause_s": 0.14,
        "orb_trigger": 5,
        "orb_radius": 8.5,
        "enemy_weight": 0.72,
        "return_weight": 1.35,
        "allow_stay": True,
    },
    "equilibrado": {
        "label": "Equilibrado",
        "default_mob_trigger": 6,
        "close_dist": 2.50,
        "hold_scale_kite": 0.78,
        "kite_pause_s": 0.06,
        "orb_trigger": 4,
        "orb_radius": 10.5,
        "enemy_weight": 0.95,
        "return_weight": 1.15,
        "allow_stay": True,
    },
    "kite": {
        "label": "Kite / Mago",
        "default_mob_trigger": 4,
        "close_dist": 3.20,
        "hold_scale_kite": 1.00,
        "kite_pause_s": 0.0,
        "orb_trigger": 3,
        "orb_radius": 11.5,
        "enemy_weight": 1.18,
        "return_weight": 0.85,
        "allow_stay": True,
    },
    "rush": {
        "label": "Rush XP / Baú",
        "default_mob_trigger": 12,
        "close_dist": 1.45,
        "hold_scale_kite": 0.88,
        "kite_pause_s": 0.0,
        "orb_trigger": 2,
        "orb_radius": 12.0,
        "enemy_weight": 0.48,
        "return_weight": 1.45,
        "allow_stay": True,
    },
}

PROFILE_LABEL_TO_KEY = {v["label"]: k for k, v in COMBAT_PROFILES.items()}
PROFILE_LABELS = tuple(v["label"] for v in COMBAT_PROFILES.values())

_DIR_VECTORS = {
    "w": (0.0, -1.0),
    "a": (-1.0, 0.0),
    "s": (0.0, 1.0),
    "d": (1.0, 0.0),
    "wa": (-0.7071, -0.7071),
    "wd": (0.7071, -0.7071),
    "sa": (-0.7071, 0.7071),
    "sd": (0.7071, 0.7071),
}


def resolve_profile_key(raw: str | None) -> str:
    """Resolve either internal key ('ancora') or UI label ('Âncora / Tanque') cleanly."""
    if not raw:
        return "equilibrado"
    s = str(raw).strip()
    if s in COMBAT_PROFILES:
        return s
    if s in PROFILE_LABEL_TO_KEY:
        return PROFILE_LABEL_TO_KEY[s]
    n = norm(s)
    for k, cfg in COMBAT_PROFILES.items():
        if norm(k) == n or norm(cfg["label"]) == n or k in n:
            return k
    return "equilibrado"


def get_profile(raw: str | None, mob_trigger: int | None = None) -> dict:
    key = resolve_profile_key(raw)
    cfg = dict(COMBAT_PROFILES[key])
    cfg["key"] = key
    if mob_trigger is not None:
        try:
            cfg["mob_trigger"] = max(1, min(40, int(mob_trigger)))
        except (TypeError, ValueError):
            cfg["mob_trigger"] = cfg["default_mob_trigger"]
    else:
        cfg["mob_trigger"] = cfg["default_mob_trigger"]
    return cfg


@dataclass
class TacticalDecision:
    phase: str  # "ancora" | "kite_devagar" | "retornar_xp" | "coletar" | "esquiva"
    allow_stay: bool
    hold_scale: float
    step_pause_s: float
    return_vector: tuple[float, float] | None
    reason: str


class CombatTactics:
    """Stateful 3-phase combat brain: Anchor (stay) -> Slow Kite (>= X mobs) -> Return to XP cloud."""

    def __init__(self, profile_key: str = "equilibrado", mob_trigger: int | None = None):
        self.profile_key = resolve_profile_key(profile_key)
        self.mob_trigger = mob_trigger
        self.drift_x = 0.0
        self.drift_y = 0.0
        self.kiting_active = False
        self.return_active = False
        self.return_steps_left = 0
        self.last_phase = "ancora"
        self._last_chests = 0

    def configure(self, profile_key: str, mob_trigger: int | None = None):
        self.profile_key = resolve_profile_key(profile_key)
        self.mob_trigger = mob_trigger

    def reset(self):
        self.drift_x = 0.0
        self.drift_y = 0.0
        self.kiting_active = False
        self.return_active = False
        self.return_steps_left = 0
        self.last_phase = "ancora"
        self._last_chests = 0

    def evaluate(self, objects) -> TacticalDecision:
        cfg = get_profile(self.profile_key, self.mob_trigger)
        monsters = [o for o in objects if o.kind == "enemy"]
        threats = [o for o in objects if o.kind == "danger"]
        chests = [o for o in objects if o.kind == "chest"]
        orbs = [o for o in objects if o.kind in ("blue", "green", "red")]

        mob_count = len(monsters)
        trig = cfg["mob_trigger"]
        min_m = min((math.hypot(m.x, m.y) for m in monsters), default=99.0)
        min_d = min((math.hypot(t.x, t.y) for t in threats), default=99.0)

        # 1. Absolute priority: incoming attack sprites / Boss SQMs
        if threats and min_d < 4.5:
            self.last_phase = "esquiva"
            return TacticalDecision(
                phase="esquiva",
                allow_stay=False,
                hold_scale=1.0,
                step_pause_s=0.0,
                return_vector=None,
                reason=f"ESQUIVA ({len(threats)} ameaças a {min_d:.1f} SQM)",
            )

        # 2. High-priority loot: Chests & Pirate Bags ALWAYS wake up from anchor
        if chests:
            self.last_phase = "coletar"
            return TacticalDecision(
                phase="coletar",
                allow_stay=False,
                hold_scale=1.0,
                step_pause_s=0.0,
                return_vector=None,
                reason=f"COLETAR ({len(chests)} baú/bag na tela)",
            )

        # 3. Slow-kite trigger: >= X mobs on screen OR a mob closing inside profile safe radius
        # Hysteresis prevents frantic on/off oscillation at the exact boundary.
        release_mobs = max(1, int(math.floor(trig * 0.65)))
        crowded = mob_count >= trig or min_m < cfg["close_dist"]
        still_crowded = mob_count > release_mobs or min_m < (cfg["close_dist"] + 0.45)

        if crowded or (self.kiting_active and still_crowded):
            self.kiting_active = True
            self.return_active = False
            self.last_phase = "kite_devagar"
            return TacticalDecision(
                phase="kite_devagar",
                allow_stay=False,
                hold_scale=cfg["hold_scale_kite"],
                step_pause_s=cfg["kite_pause_s"],
                return_vector=None,
                reason=f"KITE DEVAGAR ({mob_count}/{trig} mobs, +perto {min_m:.1f} SQM)",
            )

        # 4. Transition out of kiting -> return toward where mobs died to vacuum XP!
        drift_mag = math.hypot(self.drift_x, self.drift_y)
        if self.kiting_active:
            self.kiting_active = False
            if drift_mag >= 1.2 or orbs:
                self.return_active = True
                self.return_steps_left = max(6, min(22, int(round(drift_mag * 2.5)) + 4))

        # Check valuable/safe orbs worth walking to collect right now
        safe_orbs = []
        high_val_orb = False
        for o in orbs:
            d0 = math.hypot(o.x, o.y)
            if d0 <= cfg["orb_radius"]:
                m_clear = min((math.hypot(o.x - m.x, o.y - m.y) for m in monsters), default=99.0)
                if m_clear >= 1.6:
                    safe_orbs.append(o)
                    if o.kind in ("green", "red"):
                        high_val_orb = True

        if self.return_active:
            if (drift_mag < 0.75 and len(safe_orbs) < max(2, cfg["orb_trigger"] - 1)) or self.return_steps_left <= 0:
                self.return_active = False
                self.drift_x *= 0.25
                self.drift_y *= 0.25
            else:
                ret_vec = (-self.drift_x, -self.drift_y) if drift_mag >= 0.75 else None
                self.last_phase = "retornar_xp"
                return TacticalDecision(
                    phase="retornar_xp",
                    allow_stay=False,
                    hold_scale=0.92,
                    step_pause_s=0.0,
                    return_vector=ret_vec,
                    reason=f"RETORNAR XP ({len(safe_orbs)} orbs seguros, retorno {drift_mag:.1f} SQM)",
                )

        # 5. Opportunistic XP sweep when a rich cluster or green/red orb sits safely nearby
        if high_val_orb or len(safe_orbs) >= cfg["orb_trigger"]:
            self.last_phase = "coletar"
            return TacticalDecision(
                phase="coletar",
                allow_stay=False,
                hold_scale=0.92,
                step_pause_s=0.0,
                return_vector=None,
                reason=f"COLETAR XP ({len(safe_orbs)} orbs seguros)",
            )

        # 6. Anchor (Hold Position): calm screen, zero threats, no chest, no rich XP waiting -> stay still for max DPS!
        self.drift_x *= 0.85
        self.drift_y *= 0.85
        self.last_phase = "ancora"
        return TacticalDecision(
            phase="ancora",
            allow_stay=bool(cfg["allow_stay"]),
            hold_scale=0.0,
            step_pause_s=0.0,
            return_vector=None,
            reason=f"ÂNCORA ({mob_count}/{trig} mobs) — parado maximizando DPS",
        )

    def record_step(self, key: str | None, phase: str, hold_scale: float = 1.0):
        """Integrate character displacement vector so post-kite XP return knows where mobs died."""
        if not key or key not in _DIR_VECTORS:
            return
        dx, dy = _DIR_VECTORS[key]
        step_tiles = 0.85 * max(0.35, min(1.1, float(hold_scale)))
        self.drift_x = max(-10.0, min(10.0, self.drift_x + dx * step_tiles))
        self.drift_y = max(-10.0, min(10.0, self.drift_y + dy * step_tiles))
        if phase == "retornar_xp" and self.return_steps_left > 0:
            self.return_steps_left -= 1


class HuntTelemetryCollector:
    """Collects per-hunt combat metrics (phase ratios, mob peaks, XP/chest pickup, damage, outcome)
    to tune profiles objectively across maps and vocations."""

    def __init__(self, jsonl_path: Path, summary_path: Path):
        self.jsonl_path = Path(jsonl_path)
        self.summary_path = Path(summary_path)
        self.reset()

    def reset(self):
        self.active = False
        self.hunt = ""
        self.vocation = ""
        self.profile = ""
        self.mob_trigger = 0
        self.started_at = 0.0
        self.frames = 0
        self.phase_counts = Counter()
        self.mob_sum = 0
        self.mob_peak = 0
        self.orb_sum = 0
        self.orb_peak = 0
        self.chest_frames = 0
        self.chests_collected_est = 0
        self._prev_near_chest = False
        self.danger_frames = 0
        self.dashes = 0
        self.damage_events = 0
        self._prev_hp = None

    def start_hunt(self, hunt: str, vocation: str, profile: str, mob_trigger: int, now: float):
        self.reset()
        self.active = True
        self.hunt = str(hunt or "")
        self.vocation = str(vocation or "")
        self.profile = resolve_profile_key(profile)
        self.mob_trigger = int(mob_trigger)
        self.started_at = float(now)

    def observe(
        self,
        *,
        marks,
        phase: str,
        profile: str,
        mob_trigger: int,
        dashed: bool = False,
        hp_ratio: float | None = None,
    ):
        if not self.active:
            return
        self.profile = resolve_profile_key(profile)
        self.mob_trigger = int(mob_trigger)
        self.frames += 1
        self.phase_counts[phase or "equilibrado"] += 1

        counts = Counter(k for k, _, _ in marks)
        mobs = counts["enemy"]
        orbs = counts["blue"] + counts["green"] + counts["red"]
        chests = counts["chest"]
        dangers = counts["danger"]

        self.mob_sum += mobs
        if mobs > self.mob_peak:
            self.mob_peak = mobs
        self.orb_sum += orbs
        if orbs > self.orb_peak:
            self.orb_peak = orbs
        if chests > 0:
            self.chest_frames += 1
        if dangers > 0:
            self.danger_frames += 1
        if dashed:
            self.dashes += 1

        # Estimate chest/bag pickup: a chest was near the player and disappeared on the next frame
        player = next(((x, y) for k, x, y in marks if k == "player"), None)
        near_chest = False
        if player and chests > 0:
            px, py = player
            near_chest = any(math.hypot(x - px, y - py) <= 130 for k, x, y in marks if k == "chest")
        if self._prev_near_chest and chests == 0:
            self.chests_collected_est += 1
        self._prev_near_chest = near_chest

        if hp_ratio is not None:
            if self._prev_hp is not None and (self._prev_hp - hp_ratio) >= 0.14:
                self.damage_events += 1
            self._prev_hp = hp_ratio

    def flush(self, outcome: str, now: float, *, min_duration_s: float = 20.0) -> dict | None:
        if not self.active or self.frames < 10:
            self.reset()
            return None
        duration_s = max(0.0, float(now) - self.started_at)
        if duration_s < min_duration_s and outcome not in ("VITORIA", "MORTE"):
            self.reset()
            return None

        total = max(1, self.frames)
        phase_pct = {k: round(100.0 * v / total, 1) for k, v in self.phase_counts.items()}
        avg_mobs = round(self.mob_sum / total, 2)
        avg_orbs = round(self.orb_sum / total, 2)

        suggestion = _suggest_tuning(
            outcome=outcome,
            profile=self.profile,
            mob_trigger=self.mob_trigger,
            avg_mobs=avg_mobs,
            mob_peak=self.mob_peak,
            avg_orbs=avg_orbs,
            damage_events=self.damage_events,
            anchor_pct=phase_pct.get("ancora", 0.0),
        )

        record = {
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "hunt": self.hunt,
            "vocation": self.vocation,
            "profile": self.profile,
            "mob_trigger": self.mob_trigger,
            "outcome": outcome,
            "duration_s": round(duration_s, 1),
            "frames": self.frames,
            "phase_pct": phase_pct,
            "avg_mobs": avg_mobs,
            "mob_peak": self.mob_peak,
            "avg_orbs": avg_orbs,
            "orb_peak": self.orb_peak,
            "chest_frames": self.chest_frames,
            "chests_collected_est": self.chests_collected_est,
            "danger_frames": self.danger_frames,
            "dashes": self.dashes,
            "damage_events": self.damage_events,
            "suggestion": suggestion,
        }
        try:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            summarize_telemetry(self.jsonl_path, self.summary_path)
        except OSError:
            pass
        self.reset()
        return record


def _suggest_tuning(
    *,
    outcome: str,
    profile: str,
    mob_trigger: int,
    avg_mobs: float,
    mob_peak: int,
    avg_orbs: float,
    damage_events: int,
    anchor_pct: float,
) -> str:
    if outcome == "MORTE" or damage_events >= 5:
        lower = max(3, mob_trigger - 2)
        if profile == "ancora":
            return f"Dano alto/morte: testar Equilibrado ou baixar X para {lower} mobs."
        if profile == "equilibrado":
            return f"Dano alto/morte: testar Kite / Mago ou baixar X para {lower} mobs."
        return f"Dano alto/morte: baixar X para {lower} mobs e manter distancia."
    if avg_orbs >= 18.0 and anchor_pct >= 45.0:
        return "Muitos orbs acumulando parado: baixar X em -1 ou testar Equilibrado/Rush XP."
    if outcome == "VITORIA" and damage_events <= 1 and anchor_pct < 25.0 and mob_peak < mob_trigger + 4:
        higher = min(20, mob_trigger + 2)
        return f"Hunt muito segura ({damage_events} danos): pode subir X para {higher} mobs ou usar Ancora / Tanque."
    return "Perfil bem equilibrado para esta hunt."


def summarize_telemetry(jsonl_path: Path, summary_path: Path | None = None) -> dict:
    """Aggregate hunt_telemetry.jsonl by (hunt, profile) to compare efficiency across runs."""
    jsonl_path = Path(jsonl_path)
    records = []
    if jsonl_path.is_file():
        for line in jsonl_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except Exception:
                continue

    grouped = defaultdict(list)
    for r in records:
        grouped[(r.get("hunt") or "?", r.get("profile") or "equilibrado")].append(r)

    by_hunt_profile = {}
    for (hunt, prof), rows in sorted(grouped.items()):
        n = len(rows)
        wins = sum(1 for r in rows if r.get("outcome") == "VITORIA")
        deaths = sum(1 for r in rows if r.get("outcome") == "MORTE")
        avg_anchor = round(sum(r.get("phase_pct", {}).get("ancora", 0.0) for r in rows) / n, 1)
        avg_kite = round(sum(r.get("phase_pct", {}).get("kite_devagar", 0.0) for r in rows) / n, 1)
        avg_ret = round(sum(r.get("phase_pct", {}).get("retornar_xp", 0.0) for r in rows) / n, 1)
        avg_orbs = round(sum(float(r.get("avg_orbs", 0.0)) for r in rows) / n, 1)
        avg_mobs = round(sum(float(r.get("avg_mobs", 0.0)) for r in rows) / n, 1)
        avg_dmg = round(sum(int(r.get("damage_events", 0)) for r in rows) / n, 1)
        chests = sum(int(r.get("chests_collected_est", 0)) for r in rows)
        by_hunt_profile[f"{hunt} | {prof}"] = {
            "runs": n,
            "wins": wins,
            "deaths": deaths,
            "avg_anchor_pct": avg_anchor,
            "avg_kite_pct": avg_kite,
            "avg_return_xp_pct": avg_ret,
            "avg_mobs": avg_mobs,
            "avg_orbs": avg_orbs,
            "avg_damage_events": avg_dmg,
            "chests_collected_est": chests,
            "last_suggestion": rows[-1].get("suggestion", ""),
        }

    summary = {
        "total_runs": len(records),
        "by_hunt_profile": by_hunt_profile,
        "recent": records[-5:],
    }
    if summary_path is not None:
        summary_path = Path(summary_path)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary

"""Automatic combat study recorder: captures high-value frames (damage taken, boss bars,
danger telegraphs, crowds, new hunts) with strict cooldown and disk rotation."""
from collections import Counter
import datetime
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image


def detect_boss_bar(field):
    """Detect the wide horizontal boss HP bar near the top-center of the playfield."""
    h, w = field.shape[:2]
    if w < 400 or h < 300:
        return False
    roi = field[int(h * 0.04) : int(h * 0.12), int(w * 0.28) : int(w * 0.72)]
    if roi.size == 0:
        return False
    r, g, b = roi[:, :, 0].astype(np.int16), roi[:, :, 1].astype(np.int16), roi[:, :, 2].astype(np.int16)
    # Boss bar has a long horizontal reddish-crimson strip (>= 90px wide on a row)
    red_bar = (r >= 155) & (g <= 95) & (b <= 95) & ((r - g) >= 70)
    max_row = int(np.max(np.sum(red_bar, axis=1))) if red_bar.size else 0
    return max_row >= max(70, int(w * 0.10))


def estimate_player_hp(field, player):
    """Estimate player HP ratio (0.0..1.0) from the HP strip directly above the player sprite."""
    if not player:
        return None
    h, w = field.shape[:2]
    sx = w / 986.0
    sy = h / 724.0
    px, py = int(player[0]), int(player[1])
    x0 = max(0, round(px - 28 * sx))
    x1 = min(w, round(px + 28 * sx))
    y0 = max(0, round(py - 53 * sy))
    y1 = min(h, round(py - 45 * sy))
    if x1 - x0 < 12 or y1 - y0 < 2:
        return None
    strip = field[y0:y1, x0:x1].astype(np.int16)
    # Green, yellow, or red HP bar pixels
    hp_px = (
        ((strip[:, :, 1] > 100) & (strip[:, :, 0] < 35) & (strip[:, :, 2] < 35))
        | ((strip[:, :, 0] > 120) & (strip[:, :, 1] > 100) & (strip[:, :, 2] < 35))
        | ((strip[:, :, 0] > 140) & (strip[:, :, 1] < 35) & (strip[:, :, 2] < 35))
    )
    # Use the rightmost filled HP column so white cooldown/stack digits overlapping the middle
    # of the HP bar do not create false HP-drop triggers.
    filled_cols = np.flatnonzero(np.any(hp_px, axis=0))
    if filled_cols.size == 0:
        return 0.0
    right_edge = int(filled_cols[-1]) + 1
    bar_width = max(1, round(52 * sx))
    return round(min(1.0, right_edge / bar_width), 3)


class StudyRecorder:
    """Selectively records combat frames for offline sprite & performance analysis."""

    def __init__(self, directory, *, max_files=80, cooldown_s=20.0, periodic_s=65.0):
        self.directory = Path(directory)
        self.max_files = max(10, int(max_files))
        self.cooldown_s = max(2.0, float(cooldown_s))
        self.periodic_s = max(15.0, float(periodic_s))
        self._last_any = 0.0
        self._last_by_tag = {}
        self._last_hp = None
        self._seen_hunts = set()
        self.saved_count = 0

    def reset_hunt(self):
        self._last_hp = None

    def _pick_trigger(self, observation, hunt_name, now):
        result = observation.result()
        counts = result.get("counts", {})
        player = result.get("player")
        hp = estimate_player_hp(observation.field, player)
        hp_drop = 0.0
        if hp is not None and self._last_hp is not None and hp < self._last_hp - 0.10:
            hp_drop = round(self._last_hp - hp, 3)
        if hp is not None:
            self._last_hp = hp

        boss = detect_boss_bar(observation.field)
        dangers = counts.get("danger", 0)
        enemies = counts.get("enemy", 0)
        chests = counts.get("chest", 0)

        # Priority order: damage taken -> boss fight -> danger telegraph/projectile -> new hunt -> crowd -> chest -> periodic
        candidates = []
        if hp_drop >= 0.10:
            candidates.append(("dano_tomado", 6.0))
        if boss:
            candidates.append(("boss", self.cooldown_s))
        if dangers >= 1:
            candidates.append(("perigo", self.cooldown_s))
        if hunt_name and hunt_name not in self._seen_hunts:
            candidates.append(("mapa_novo", 0.0))
        if enemies >= 9:
            candidates.append(("horda", self.cooldown_s * 1.5))
        if chests >= 1:
            candidates.append(("bau_bag", self.cooldown_s * 2.0))
        if (now - self._last_any) >= self.periodic_s:
            candidates.append(("amostra", self.periodic_s))

        for tag, min_cd in candidates:
            # Damage events can bypass the global cooldown down to 6s so we never miss unknown hits.
            global_cd = 6.0 if tag == "dano_tomado" else (0.0 if tag == "mapa_novo" else min(10.0, self.cooldown_s * 0.5))
            if (now - self._last_any) < global_cd:
                continue
            if (now - self._last_by_tag.get(tag, 0.0)) < min_cd:
                continue
            return tag, hp, hp_drop, boss
        return None, hp, hp_drop, boss

    def maybe_record(self, observation, *, hunt_name="", capture_ms=None, processing_ms=None, now=None):
        """Record a playfield PNG + telemetry JSON if an interesting combat event occurred."""
        now = time.monotonic() if now is None else float(now)
        tag, hp, hp_drop, boss = self._pick_trigger(observation, hunt_name, now)
        if not tag:
            return None
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safe_hunt = "".join(ch if ch.isalnum() else "_" for ch in (hunt_name or "hunt")).strip("_")[:24] or "hunt"
        path = self.directory / f"Estudo_{stamp}_{safe_hunt}_{tag}.png"
        Image.fromarray(observation.field).save(path)
        meta = {
            "created_at": datetime.datetime.now().astimezone().isoformat(),
            "hunt": hunt_name,
            "trigger": tag,
            "boss_bar": boss,
            "hp_ratio": hp,
            "hp_drop": hp_drop,
            "capture_ms": capture_ms,
            "processing_ms": processing_ms,
            "result": observation.result(),
        }
        path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
        self._last_any = now
        self._last_by_tag[tag] = now
        if hunt_name:
            self._seen_hunts.add(hunt_name)
        self.saved_count += 1
        self._rotate()
        return path, tag, hp_drop

    def _rotate(self):
        pngs = sorted(self.directory.glob("Estudo_*.png"), key=lambda p: p.stat().st_mtime_ns)
        excess = len(pngs) - self.max_files
        for old in pngs[: max(0, excess)]:
            for p in (old, old.with_suffix(".json")):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass


def summarize_study(directory, report_path=None):
    """Aggregate telemetry across all recorded study frames for diagnostics and sprite calibration."""
    directory = Path(directory)
    triggers = Counter()
    hunts = Counter()
    damage_events = []
    caps, procs = [], []
    total = 0
    player_misses = 0
    if directory.exists():
        for jf in sorted(directory.glob("Estudo_*.json")):
            try:
                data = json.loads(jf.read_text(encoding="utf8"))
            except Exception:
                continue
            total += 1
            triggers[data.get("trigger", "unknown")] += 1
            hunts[data.get("hunt", "")] += 1
            if data.get("capture_ms") is not None:
                caps.append(float(data["capture_ms"]))
            if data.get("processing_ms") is not None:
                procs.append(float(data["processing_ms"]))
            res = data.get("result", {})
            if res.get("player") is None:
                player_misses += 1
            if data.get("trigger") == "dano_tomado":
                damage_events.append({
                    "file": jf.with_suffix(".png").name,
                    "hunt": data.get("hunt"),
                    "hp_ratio": data.get("hp_ratio"),
                    "hp_drop": data.get("hp_drop"),
                    "counts": res.get("counts", {}),
                    "direction": res.get("direction"),
                })
    caps.sort()
    procs.sort()
    summary = {
        "total_frames": total,
        "player_misses": player_misses,
        "by_trigger": dict(triggers.most_common()),
        "by_hunt": dict(hunts.most_common()),
        "capture_ms_p50": round(caps[len(caps) // 2], 1) if caps else None,
        "processing_ms_p50": round(procs[len(procs) // 2], 1) if procs else None,
        "recent_damage_events": damage_events[-10:],
    }
    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    return summary


def mask_chat_strip(image):
    """Return a copy of the viewport with the bottom-left chat box blacked out for privacy."""
    masked = np.array(image, copy=True)
    h, w = masked.shape[:2]
    if h >= 300 and w >= 400:
        masked[int(h * 0.84) :, : int(w * 0.82)] = 0
    return masked


class BossBurstRecorder:
    """HUD-agnostic 30s lossless burst recorder for Boss Arena sprite & telegraph calibration."""

    def __init__(self, root_dir, *, duration_s=30.0, interval_s=0.33, max_frames=95):
        self.root_dir = Path(root_dir)
        self.duration_s = max(1.0, float(duration_s))
        self.interval_s = max(0.05, float(interval_s))
        self.max_frames = max(1, int(max_frames))
        self.active = False
        self.session_dir = None
        self._started_at = 0.0
        self._until = 0.0
        self._last_saved = 0.0
        self._saved_hud = False
        self.frames = []

    def start(self, now=None):
        now = time.monotonic() if now is None else float(now)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = self.root_dir / f"boss_{stamp}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self._started_at = now
        self._until = now + self.duration_s
        self._last_saved = 0.0
        self._saved_hud = False
        self.frames = []
        self.active = True
        return self.session_dir

    def stop(self):
        if self.active and self.session_dir is not None:
            self._write_manifest()
        self.active = False

    def _write_manifest(self):
        if self.session_dir is None:
            return
        payload = {
            "schema": 1,
            "created_at": datetime.datetime.now().astimezone().isoformat(),
            "duration_s": self.duration_s,
            "interval_s": self.interval_s,
            "total_frames": len(self.frames),
            "frames": self.frames,
        }
        (self.session_dir / "session.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf8",
        )

    def record_frame(
        self,
        image,
        *,
        field_rect=None,
        state="",
        source="",
        observation=None,
        capture_ms=None,
        now=None,
    ):
        """Capture one lossless frame during an active boss burst.

        Returns None if skipped (inactive or interval not elapsed), or a tuple:
        `(finished: bool, session_dir: Path, saved_count: int)`.
        """
        if not self.active or self.session_dir is None:
            return None
        now = time.monotonic() if now is None else float(now)
        if self._last_saved and (now - self._last_saved) < self.interval_s:
            return None
        if now > self._until:
            self.stop()
            return (True, self.session_dir, len(self.frames))

        idx = len(self.frames) + 1
        field_file = None
        screen_file = None
        if field_rect is not None:
            x0, y0, x1, y1 = field_rect
            crop = image[y0:y1, x0:x1]
            if crop.size > 0:
                field_file = f"field_{idx:03d}.png"
                Image.fromarray(crop).save(self.session_dir / field_file)

        # Always capture the first full HUD frame (chat masked) and any frame without a detected playfield.
        if (not self._saved_hud) or (field_file is None):
            screen_file = f"screen_{idx:03d}.png"
            Image.fromarray(mask_chat_strip(image)).save(self.session_dir / screen_file)
            if field_file is not None:
                self._saved_hud = True

        res = observation.result() if observation is not None else {}
        self.frames.append({
            "index": idx,
            "t_rel_s": round(max(0.0, now - self._started_at), 3),
            "state": state,
            "source": source,
            "image_shape": list(image.shape[:2]),
            "field_rect": list(field_rect) if field_rect is not None else None,
            "field_file": field_file,
            "screen_file": screen_file,
            "capture_ms": round(float(capture_ms), 1) if capture_ms is not None else None,
            "player": res.get("player"),
            "counts": res.get("counts", {}),
        })
        self._last_saved = now
        self._write_manifest()

        finished = len(self.frames) >= self.max_frames or (now + self.interval_s) > self._until
        if finished:
            self.active = False
        return (finished, self.session_dir, len(self.frames))

"""Bestiary Tracker parsing (OCR or DOM) and 'Zerando Bestiário' hunt progression."""
from dataclasses import dataclass
import re
import cv2

_RATIO_RE = re.compile(r"(\d[\d.,-]*)\s*/\s*(\d[\d.,-]*)")
_BESTIARY_CROP = (0.87, 0.70, 1.00, 1.00)


def _parse_int(token):
    digits = re.sub(r"\D", "", token)
    return int(digits) if digits else None


@dataclass(frozen=True)
class BestiarySnapshot:
    entries: tuple
    completed: int
    total: int
    all_done: bool

    def summary(self):
        if self.total == 0:
            return "sem leitura"
        return f"{self.completed}/{self.total} completos"


def parse_bestiary_texts(texts):
    """Parse 'current/target' progress ratios from Bestiary Tracker lines."""
    entries = []
    for raw in texts:
        for cur_s, tgt_s in _RATIO_RE.findall(str(raw)):
            cur = _parse_int(cur_s)
            tgt = _parse_int(tgt_s)
            if cur is None or tgt is None or tgt <= 0:
                continue
            entries.append((cur, tgt))
    total = len(entries)
    completed = sum(1 for cur, tgt in entries if cur >= tgt)
    return BestiarySnapshot(
        entries=tuple(entries),
        completed=completed,
        total=total,
        all_done=total > 0 and completed == total,
    )


def read_bestiary_ocr(image, read_text):
    """Read the bottom-right Bestiary Tracker panel via 2x upscaled OCR."""
    h, w = image.shape[:2]
    x0 = int(w * _BESTIARY_CROP[0])
    y0 = int(h * _BESTIARY_CROP[1])
    x1 = int(w * _BESTIARY_CROP[2])
    y1 = int(h * _BESTIARY_CROP[3])
    if x1 <= x0 or y1 <= y0:
        return BestiarySnapshot((), 0, 0, False)
    crop = image[y0:y1, x0:x1]
    scaled = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    lines = read_text(scaled)
    return parse_bestiary_texts([line.text for line in lines])


class BestiaryCampaign:
    """Tracks Bestiary completion for the active hunt and advances through the hunt list."""

    def __init__(self, hunts, start_hunt, confirmations=2, min_hunt_seconds=0.0):
        self.hunts = list(hunts)
        self.confirmations = max(1, int(confirmations))
        self.min_hunt_seconds = max(0.0, float(min_hunt_seconds))
        self.index = self.hunts.index(start_hunt) if start_hunt in self.hunts else 0
        self.consecutive_done = 0
        self.max_seen_total = 0
        self.last_snapshot = BestiarySnapshot((), 0, 0, False)

    @property
    def current_hunt(self):
        return self.hunts[self.index] if self.index < len(self.hunts) else None

    def observe(self, snapshot, elapsed_s=None, victory=False):
        self.last_snapshot = snapshot
        if snapshot.total > self.max_seen_total:
            self.max_seen_total = snapshot.total
            self.consecutive_done = 0
        mature = (
            self.min_hunt_seconds <= 0.0
            or bool(victory)
            or (elapsed_s is not None and elapsed_s >= self.min_hunt_seconds)
        )
        if snapshot.all_done and snapshot.total >= self.max_seen_total and mature:
            self.consecutive_done += 1
        elif snapshot.total > 0 and not snapshot.all_done:
            self.consecutive_done = 0
        return self.hunt_complete()

    def hunt_complete(self):
        return self.consecutive_done >= self.confirmations

    def advance(self):
        self.consecutive_done = 0
        self.max_seen_total = 0
        self.last_snapshot = BestiarySnapshot((), 0, 0, False)
        self.index += 1
        return self.current_hunt

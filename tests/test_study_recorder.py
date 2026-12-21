import json
import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np
from diagnostics import ROOT, process_field, process_file
from study_recorder import (
    BossBurstRecorder,
    StudyRecorder,
    detect_boss_bar,
    estimate_player_hp,
    mask_chat_strip,
    summarize_study,
)


class StudyRecorderTests(unittest.TestCase):
    def test_detect_boss_bar_and_player_hp_on_real_captures(self):
        normal = process_file(ROOT / "capturas/Campo_20261220_014117_957416.png")
        self.assertFalse(detect_boss_bar(normal.field))
        hp = estimate_player_hp(normal.field, normal.result()["player"])
        self.assertIsNotNone(hp)
        self.assertGreater(hp, 0.8)

        # Synthetic boss bar at top center should trigger boss detector
        boss_field = normal.field.copy()
        boss_field[48:58, 350:550] = (200, 50, 50)
        self.assertTrue(detect_boss_bar(boss_field))

    def test_auto_recorder_triggers_on_new_hunt_hp_drop_and_rotates(self):
        normal = process_file(ROOT / "capturas/Campo_20261220_014117_957416.png")
        # Create a damaged-HP variant (half green HP bar blacked out)
        damaged_field = normal.field.copy()
        damaged_field[292:301, 470:502] = 0
        damaged = process_field(damaged_field)
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
            rec = StudyRecorder(tmp, max_files=10, cooldown_s=20.0, periodic_s=60.0)
            # First frame in a new hunt triggers immediately (mapa_novo)
            r1 = rec.maybe_record(normal, hunt_name="Orc Fortress", capture_ms=48.0, processing_ms=140.0, now=100.0)
            self.assertIsNotNone(r1)
            self.assertEqual(r1[1], "mapa_novo")
            # Immediate repeat 2s later is suppressed by cooldown
            self.assertIsNone(rec.maybe_record(normal, hunt_name="Orc Fortress", now=102.0))
            # HP drop 8s later bypasses regular cooldown and records dano_tomado!
            r2 = rec.maybe_record(damaged, hunt_name="Orc Fortress", capture_ms=52.0, processing_ms=150.0, now=108.0)
            self.assertIsNotNone(r2)
            self.assertEqual(r2[1], "dano_tomado")
            self.assertGreater(r2[2], 0.2)
            # Summary report aggregates triggers, hunts, and damage events
            rep = Path(tmp) / "summary.json"
            summary = summarize_study(tmp, rep)
            self.assertEqual(summary["total_frames"], 2)
            self.assertEqual(summary["by_trigger"]["dano_tomado"], 1)
            self.assertEqual(len(summary["recent_damage_events"]), 1)
            self.assertTrue(rep.exists())

    def test_boss_burst_recorder_saves_hud_agnostic_frames_and_masks_chat(self):
        viewport = np.full((600, 1000, 3), 120, dtype=np.uint8)
        masked = mask_chat_strip(viewport)
        # Bottom-left chat region is blacked out; playfield & right HUD stay intact
        self.assertEqual(int(masked[550, 200].sum()), 0)
        self.assertGreater(int(masked[300, 500].sum()), 0)
        self.assertGreater(int(masked[550, 900].sum()), 0)

        with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
            rec = BossBurstRecorder(tmp, duration_s=1.0, interval_s=0.3, max_frames=4)
            session = rec.start(now=10.0)
            # Frame 1: HUD unknown (no field_rect) -> saves masked screen PNG
            r1 = rec.record_frame(viewport, field_rect=None, state="DESCONHECIDO", source="visual", capture_ms=42.0, now=10.0)
            self.assertEqual(r1, (False, session, 1))
            self.assertTrue((session / "screen_001.png").exists())
            # Frame too soon -> skipped
            self.assertIsNone(rec.record_frame(viewport, field_rect=None, now=10.1))
            # Frame 2: playfield detected -> saves field PNG + first HUD PNG with field_rect
            r2 = rec.record_frame(viewport, field_rect=(200, 20, 800, 480), state="CACADA", source="visual", capture_ms=45.0, now=10.35)
            self.assertEqual(r2, (False, session, 2))
            self.assertTrue((session / "field_002.png").exists())
            self.assertTrue((session / "screen_002.png").exists())
            # Frame 3: playfield detected again -> only field PNG (HUD already saved)
            r3 = rec.record_frame(viewport, field_rect=(200, 20, 800, 480), state="CACADA", source="visual", capture_ms=44.0, now=10.75)
            self.assertEqual(r3, (True, session, 3))
            self.assertFalse(rec.active)
            self.assertTrue((session / "field_003.png").exists())
            self.assertFalse((session / "screen_003.png").exists())
            manifest = json.loads((session / "session.json").read_text(encoding="utf8"))
            self.assertEqual(manifest["total_frames"], 3)
            self.assertEqual(manifest["frames"][1]["field_rect"], [200, 20, 800, 480])


if __name__ == "__main__":
    unittest.main()

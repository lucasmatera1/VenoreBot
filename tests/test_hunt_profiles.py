import tempfile
import unittest
from pathlib import Path
import numpy as np

from core import Object, choose_move
from diagnostics import process_field
from hunt_profiles import (
    CombatTactics,
    HuntTelemetryCollector,
    get_profile,
    resolve_profile_key,
    summarize_telemetry,
)
from route import options


class HuntProfilesTests(unittest.TestCase):
    def test_resolve_profiles_and_mob_trigger_override(self):
        self.assertEqual(resolve_profile_key("Âncora / Tanque"), "ancora")
        self.assertEqual(resolve_profile_key("Kite / Mago"), "kite")
        self.assertEqual(resolve_profile_key("Rush XP / Baú"), "rush")
        cfg = get_profile("ancora", mob_trigger=11)
        self.assertEqual(cfg["mob_trigger"], 11)
        self.assertLess(cfg["hold_scale_kite"], 0.7)
        self.assertGreater(cfg["kite_pause_s"], 0.05)

    def test_anchor_stays_still_below_x_mobs_and_slow_kites_to_emptier_side_at_x(self):
        tactics = CombatTactics("ancora", mob_trigger=6)
        # Only 3 comfortable mobs (> 2.5 tiles), no chest, no danger, < 5 orbs -> MUST stay still!
        calm_objs = [
            Object("enemy", 4.0, 0.0),
            Object("enemy", -3.5, 2.0),
            Object("enemy", 0.0, 3.8),
            Object("blue", 2.5, 0.5),
        ]
        td = tactics.evaluate(calm_objs)
        self.assertEqual(td.phase, "ancora")
        self.assertTrue(td.allow_stay)

        field = np.full((724, 986, 3), (40, 120, 40), dtype=np.uint8)
        marks = [("player", 493, 362)]
        key, _, _ = options(field, marks, calm_objs, allow_diagonals=True, allow_stay=td.allow_stay)
        self.assertIsNone(key)

        # Now 6 mobs packed on the RIGHT (+x), left (-x) is empty -> MUST slow-kite LEFT!
        crowd_right = [
            Object("enemy", 2.5, -1.0),
            Object("enemy", 3.0, 0.0),
            Object("enemy", 2.8, 1.0),
            Object("enemy", 4.0, -0.5),
            Object("enemy", 4.2, 0.8),
            Object("enemy", 3.5, 1.8),
        ]
        td2 = tactics.evaluate(crowd_right)
        self.assertEqual(td2.phase, "kite_devagar")
        self.assertFalse(td2.allow_stay)
        self.assertLess(td2.hold_scale, 0.7)
        self.assertGreater(td2.step_pause_s, 0.05)
        k_kite, _ = choose_move(
            crowd_right,
            allow_diagonals=True,
            enemy_weight=0.72,
            prefer_emptier_side=True,
        )
        self.assertIn("a", k_kite)  # moves left toward emptier side

    def test_post_kite_return_phase_pulls_back_toward_dropped_xp(self):
        tactics = CombatTactics("ancora", mob_trigger=5)
        # Phase 1: enter kiting and drift LEFT (-x) by several steps
        crowd = [Object("enemy", 2.2 + i * 0.4, 0.0) for i in range(6)]
        td = tactics.evaluate(crowd)
        self.assertEqual(td.phase, "kite_devagar")
        for _ in range(4):
            tactics.record_step("a", td.phase, td.hold_scale)
        self.assertLess(tactics.drift_x, -1.5)

        # Phase 2: mobs die (only 1 distant mob left) + orbs visible to the right -> MUST return RIGHT!
        after_kill = [
            Object("enemy", -5.0, 0.0),
            Object("blue", 4.0, 0.0),
            Object("blue", 4.5, 0.5),
        ]
        td_ret = tactics.evaluate(after_kill)
        self.assertEqual(td_ret.phase, "retornar_xp")
        self.assertIsNotNone(td_ret.return_vector)
        self.assertGreater(td_ret.return_vector[0], 1.0)
        k_ret, _ = choose_move(
            after_kill,
            allow_diagonals=True,
            return_vector=td_ret.return_vector,
            return_weight=1.35,
        )
        self.assertIn("d", k_ret)  # returns right to vacuum XP

    def test_danger_and_chest_always_override_anchor_stay(self):
        tactics = CombatTactics("ancora", mob_trigger=10)
        # Even with 0 mobs, a Boss SQM/projectile wakes up ESQUIVA immediately
        td_d = tactics.evaluate([Object("danger", 1.2, 0.0)])
        self.assertEqual(td_d.phase, "esquiva")
        self.assertFalse(td_d.allow_stay)
        self.assertEqual(td_d.step_pause_s, 0.0)
        self.assertEqual(td_d.hold_scale, 1.0)

        # Even with 1 calm mob, a Chest/Pirate Bag wakes up COLETAR immediately
        td_c = tactics.evaluate([Object("enemy", 5.0, 0.0), Object("chest", 3.5, 0.0)])
        self.assertEqual(td_c.phase, "coletar")
        self.assertFalse(td_c.allow_stay)
        self.assertEqual(td_c.hold_scale, 1.0)

    def test_telemetry_collects_and_summarizes_per_hunt_tuning(self):
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "hunt_telemetry.jsonl"
            spath = Path(tmp) / "profile_tuning.json"
            col = HuntTelemetryCollector(jpath, spath)
            col.start_hunt("Calassa", "Master Sorcerer", "ancora", 8, now=100.0)
            for i in range(15):
                marks = [("player", 493, 362), ("enemy", 300, 300), ("blue", 400, 360)]
                if i == 5:
                    marks.append(("chest", 520, 362))
                col.observe(
                    marks=marks,
                    phase="ancora" if i < 10 else "kite_devagar",
                    profile="ancora",
                    mob_trigger=8,
                    hp_ratio=0.95 if i < 12 else 0.70,
                )
            rec = col.flush("VITORIA", now=260.0)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["hunt"], "Calassa")
            self.assertEqual(rec["chests_collected_est"], 1)
            self.assertEqual(rec["damage_events"], 1)
            self.assertGreater(rec["phase_pct"]["ancora"], 60.0)
            summary = summarize_telemetry(jpath, spath)
            self.assertEqual(summary["total_runs"], 1)
            self.assertIn("Calassa | ancora", summary["by_hunt_profile"])
            self.assertTrue(spath.is_file())


if __name__ == "__main__":
    unittest.main()

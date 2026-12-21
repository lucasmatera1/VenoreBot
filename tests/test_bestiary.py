import unittest
from bestiary import BestiaryCampaign, parse_bestiary_texts
from core import Controller, Line, Screen
from test_core import active, death, hunts, menu, scr, temple


class BestiaryTests(unittest.TestCase):
    def test_parse_real_ocr_bestiary_tracker_lines(self):
        ocr_lines = [
            "Cave Rat 1.771/2.5-00",
            "? Snake",
            "795/2.5-00",
            "E Wolf",
            "6.915/7.5-00",
            "Bug -",
            "1.390/3.7-50",
            "Rotworm 4.928/7.5-00,",
        ]
        snap = parse_bestiary_texts(ocr_lines)
        self.assertEqual(snap.total, 5)
        self.assertEqual(snap.completed, 0)
        self.assertFalse(snap.all_done)
        self.assertEqual(snap.entries, ((1771, 2500), (795, 2500), (6915, 7500), (1390, 3750), (4928, 7500)))

    def test_parse_completed_bestiary_tracker(self):
        lines = [
            "Cave Rat 2.500/2.500",
            "Snake 2.500/2.500",
            "Wolf 7.500/7.500",
            "Bug 3.750/3.750",
            "Rotworm 7.500/7.500",
        ]
        snap = parse_bestiary_texts(lines)
        self.assertEqual(snap.total, 5)
        self.assertEqual(snap.completed, 5)
        self.assertTrue(snap.all_done)

    def test_campaign_requires_two_confirmations_and_advances(self):
        camp = BestiaryCampaign(["Rookgaard", "Shadowthorn"], "Rookgaard", confirmations=2)
        incomplete = parse_bestiary_texts(["Cave Rat 1.771/2.500"])
        complete = parse_bestiary_texts(["Cave Rat 2.500/2.500", "Snake 2.500/2.500"])
        self.assertFalse(camp.observe(incomplete))
        self.assertFalse(camp.observe(complete))  # only 1 confirmation
        self.assertFalse(camp.observe(incomplete))  # reset by incomplete reading
        self.assertFalse(camp.observe(complete))  # 1st confirmation
        self.assertTrue(camp.observe(complete))  # 2nd confirmation
        self.assertEqual(camp.advance(), "Shadowthorn")
        self.assertFalse(camp.hunt_complete())
        self.assertIsNone(camp.advance())

    def test_controller_repeats_until_bestiary_done_then_advances_and_respects_death_limit(self):
        camp = BestiaryCampaign(["Rookgaard", "Shadowthorn"], "Rookgaard", confirmations=2)
        ctrl = Controller(max_runs=1, max_deaths=1, bestiary_campaign=camp)
        win = scr(("Caçada Concluída", 0.47, 0.10), ("OK", 0.65, 0.88))

        # Run 1 finishes with incomplete bestiary -> repeats Rookgaard (does not stop at max_runs=1)
        ctrl.decide(temple())
        ctrl.decide(hunts())
        ctrl.decide(active())
        camp.observe(parse_bestiary_texts(["Cave Rat 1.771/2.500"]))
        a1 = ctrl.decide(win)
        self.assertEqual(a1.kind, "click")
        self.assertEqual(ctrl.hunt, "Rookgaard")
        self.assertFalse(ctrl.protected)  # still requires temple re-check

        # Run 2 finishes with complete bestiary (2 confirmations) -> advances to Shadowthorn
        ctrl.decide(temple())
        ctrl.decide(hunts())
        ctrl.decide(active())
        done = parse_bestiary_texts(["Cave Rat 2.500/2.500", "Snake 2.500/2.500"])
        camp.observe(done)
        camp.observe(done)
        a2 = ctrl.decide(win)
        self.assertEqual(a2.kind, "click")
        self.assertEqual(ctrl.hunt, "Shadowthorn")

        # Death limit still stops immediately even in bestiary mode
        self.assertEqual(ctrl.decide(death()).kind, "stop")

    def test_victory_clicks_cacar_de_novo_when_repeating_same_hunt_but_never_on_death(self):
        camp = BestiaryCampaign(["Rookgaard", "Shadowthorn"], "Rookgaard", confirmations=2)
        ctrl = Controller(max_runs=1, max_deaths=2, bestiary_campaign=camp)
        win_with_again = scr(("Caçada Concluída", 0.47, 0.10), ("Cacar de Novo", 0.39, 0.93), ("OK", 0.62, 0.93))

        ctrl.decide(temple())
        ctrl.decide(hunts())
        ctrl.decide(active())
        camp.observe(parse_bestiary_texts(["Cave Rat 1.771/2.500"]))

        a1 = ctrl.decide(win_with_again)
        self.assertEqual(a1.kind, "click")
        self.assertEqual(a1.reason, "Cacar de Novo: Rookgaard")
        self.assertTrue(ctrl.protected)
        # Second frame still showing victory screen must wait, not double-click
        self.assertEqual(ctrl.decide(win_with_again).kind, "wait")
        # Immediately resumes movement when next hunt starts
        self.assertEqual(ctrl.decide(active()).kind, "move")

        # Death with Cacar de Novo present must NEVER click Cacar de Novo
        death_with_again = scr(("Você morreu", 0.47, 0.10), ("Cacar de Novo", 0.39, 0.93), ("OK", 0.62, 0.93))
        a2 = ctrl.decide(death_with_again)
        self.assertEqual(a2.kind, "click")
        self.assertNotIn("Cacar de Novo", a2.reason)
        self.assertFalse(ctrl.protected)

    def test_partial_early_tracker_cannot_falsely_complete_six_creature_hunt(self):
        camp = BestiaryCampaign(["Rookgaard", "Shadowthorn"], "Rookgaard", confirmations=2)
        six_incomplete = parse_bestiary_texts([
            "Rat 2.500/2.500", "Spider 2.500/2.500", "Cave Rat 1.000/2.500",
            "Snake 500/2.500", "Wolf 1.000/7.500", "Rotworm 1.000/7.500",
        ])
        two_complete = parse_bestiary_texts(["Rat 2.500/2.500", "Spider 2.500/2.500"])
        camp.observe(six_incomplete)
        self.assertEqual(camp.max_seen_total, 6)
        self.assertFalse(camp.observe(two_complete))
        self.assertFalse(camp.observe(two_complete))
        self.assertFalse(camp.hunt_complete())

    def test_immediate_level_up_after_cacar_de_novo_is_accepted(self):
        camp = BestiaryCampaign(["Shadowthorn"], "Shadowthorn", confirmations=2)
        ctrl = Controller(max_runs=1, max_deaths=1, bestiary_campaign=camp)
        win_with_again = scr(("Caçada Concluída", 0.47, 0.10), ("Cacar de Novo", 0.39, 0.93), ("OK", 0.62, 0.93))
        ctrl.decide(temple())
        ctrl.decide(hunts())
        ctrl.decide(active())
        camp.observe(parse_bestiary_texts(["Elf 100/2500"]))
        self.assertEqual(ctrl.decide(win_with_again).reason, "Cacar de Novo: Shadowthorn")
        # Immediate Level 2 modal before first HUNT frame must NOT stop
        lvl = scr(("Subiu de nível", 0.5, 0.24), ("Escolher por mim", 0.48, 0.5), ("auto livre", 0.44, 0.52))
        a = ctrl.decide(lvl)
        self.assertEqual(a.kind, "click")
        self.assertEqual(a.reason, "Marcar escolha automatica de habilidades")
        self.assertTrue(ctrl.in_run)

    def test_min_hunt_seconds_blocks_early_false_completion_until_mature_or_victory(self):
        camp = BestiaryCampaign(["Orc Fortress", "Formorgar Glacier"], "Orc Fortress", confirmations=2, min_hunt_seconds=360.0)
        early_done = parse_bestiary_texts(["Orc 2.500/2.500", "Orc Warrior 2.500/2.500", "Orc Spearman 2.500/2.500"])
        # At 2 minutes into a 15-min hunt, late-spawning creatures haven't appeared yet -> must NOT complete
        self.assertFalse(camp.observe(early_done, elapsed_s=120.0))
        self.assertFalse(camp.observe(early_done, elapsed_s=180.0))
        self.assertFalse(camp.hunt_complete())
        # Once past min_hunt_seconds (or on victory), 2 confirmations complete the hunt cleanly
        self.assertFalse(camp.observe(early_done, elapsed_s=370.0))
        self.assertTrue(camp.observe(early_done, elapsed_s=380.0))
        self.assertTrue(camp.hunt_complete())


if __name__ == "__main__":
    unittest.main()

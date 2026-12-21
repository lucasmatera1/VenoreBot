import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import numpy as np

from browser_backend import BrowserBackend
from core import Controller, Line, Object, State, choose_move
from diagnostics import ROOT, process_file
from painel import Frame
from party_nav import PartyBus
from profiles import DEFAULT_PROFILE, ProfilePaths
from vision import scan


class PartyNavigationTests(unittest.TestCase):
    def test_profile_paths_isolate_secondary_accounts_while_preserving_default(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
            root = Path(tmp)
            (root / "config.json").write_text('{"hunt": "Calassa", "party_role": "solo"}', encoding="utf8")

            p_def = ProfilePaths(DEFAULT_PROFILE, root).ensure_ready()
            p_c2 = ProfilePaths("conta2", root).ensure_ready()
            p_c3 = ProfilePaths("conta 3!", root).ensure_ready()

            self.assertTrue(p_def.is_default)
            self.assertEqual(p_def.chrome_profile, root / ".chrome_profile")
            self.assertEqual(p_c2.chrome_profile, root / "profiles" / "conta2" / "chrome_profile")
            self.assertEqual(p_c3.name, "conta_3")
            self.assertNotEqual(p_c2.cfg_path, p_def.cfg_path)
            self.assertNotEqual(p_c2.chrome_profile, p_c3.chrome_profile)
            # Secondary accounts default to independent Solo role in 2nd-plane mode (no login clash)
            self.assertEqual(p_c2.load_cfg().get("party_role"), "solo")
            self.assertTrue(p_c2.load_cfg().get("background"))
            # Lock prevents accidentally opening duplicate instances on the same Chrome profile
            self.assertTrue(p_c2.acquire_lock())
            p_c2.release_lock()
            self.assertIsNone(p_c2.active_pid())

    def test_party_bus_three_account_barrier_and_global_pause(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
            bus_file = Path(tmp) / "party_nav.json"
            b1 = PartyBus(bus_file, "padrao", stale_s=15.0)
            b2 = PartyBus(bus_file, "conta2", stale_s=15.0)
            b3 = PartyBus(bus_file, "conta3", stale_s=15.0)

            t0 = 1000.0
            b1.publish(role="leader", char_name="Multiply", state="MENU", protected=True, forge_done=True, ready_for_hunt=True, now=t0)
            b2.publish(role="member", char_name="KnightBot", state="MENU", protected=True, forge_done=True, ready_for_hunt=True, now=t0)
            # Only 2/3 online -> barrier must stay closed!
            res_2 = b1.evaluate_barrier(3, now=t0 + 1.0)
            self.assertFalse(res_2["ready"])
            self.assertEqual(res_2["online"], 2)

            # 3rd member online but still in TEMPLE (unprotected) -> barrier still closed!
            b3.publish(role="member", char_name="DruidBot", state="TEMPLO", protected=False, forge_done=True, ready_for_hunt=False, now=t0 + 1.0)
            res_unprot = b1.evaluate_barrier(3, now=t0 + 1.5)
            self.assertFalse(res_unprot["ready"])
            self.assertEqual(res_unprot["ready_count"], 2)

            # 3rd member finishes blessings + Forge -> ALL 3/3 READY!
            b3.publish(role="member", char_name="DruidBot", state="MENU", protected=True, forge_done=True, ready_for_hunt=True, now=t0 + 2.0)
            res_all = b1.evaluate_barrier(3, now=t0 + 2.5)
            self.assertTrue(res_all["ready"])
            self.assertEqual(res_all["ready_count"], 3)
            self.assertEqual(res_all["member_nicks"], ["KnightBot", "DruidBot"])

            # If member 2 dies/pauses -> barrier closes immediately!
            b2.publish(role="member", char_name="KnightBot", state="PAUSADO", protected=True, forge_done=True, ready_for_hunt=False, paused=True, now=t0 + 3.0)
            self.assertFalse(b1.evaluate_barrier(3, now=t0 + 3.5)["ready"])

            # Global pause signal propagates via timestamp
            b1.broadcast_pause_all(now=t0 + 4.0)
            self.assertEqual(b3.pause_all_timestamp(), t0 + 4.0)

    def test_leader_waits_for_party_barrier_and_member_enters_hunt_when_pulled(self):
        main = Frame(State.MAIN, [Line("Templo", 0.08, 0.35), Line("Entrar no Jogo", 0.82, 0.90)], "visual")
        hunt = Frame(State.HUNT, [], "visual")

        # Leader waits on MAIN until party_ready=True
        leader = Controller(hunt="Calassa", vocation="Qualquer (ativa)", party_role="leader")
        leader.protected = True
        self.assertEqual(leader.decide(main).kind, "party_wait")
        leader.party_ready = True
        act_go = leader.decide(main)
        self.assertEqual(act_go.kind, "click")
        self.assertIn("hunts", act_go.reason.lower())

        # Member verifies 5/5 blessings, waits on MAIN (never opens Hunts alone), and fights when pulled into HUNT!
        member = Controller(hunt="Calassa", vocation="Qualquer (ativa)", party_role="member")
        self.assertEqual(member.decide(main).kind, "click")  # Opens Temple first!
        member.protected = True
        self.assertEqual(member.decide(main).kind, "party_wait")
        # Leader pulls party straight into HUNT -> Member accepts HUNT cleanly because protected=True!
        self.assertEqual(member.decide(hunt).kind, "move")

    def test_multi_player_vision_locks_centered_player_and_marks_teammate_as_ally(self):
        ref = process_file(ROOT / "capturas/Campo_20261220_014117_957416.png").field.copy()
        # Copy the player's sprite + HP/Mana bar patch (centered at 470,345) onto a second location (220, 345) as a teammate!
        patch = ref[290:390, 425:515].copy()
        ref[290:390, 175:265] = patch
        player, marks = scan(ref)
        self.assertIsNotNone(player)
        # Must lock onto our own centered character (~470, 345), NOT fail with player=None!
        self.assertLess(abs(player[0] - 470), 20)
        allies = [m for m in marks if m[0] == "ally"]
        self.assertGreaterEqual(len(allies), 1)
        self.assertTrue(any(abs(ax - 220) < 25 for _, ax, _ in allies))

    def test_party_cohesion_pulls_toward_far_ally_but_never_overrides_danger(self):
        # Teammate drifted 6 tiles right -> gentle cohesion pulls right ('d')
        key, _ = choose_move([Object("ally", 6.0, 0.0)], allow_diagonals=True)
        self.assertIn("d", key)
        # Danger right in front of us on the right -> Tier 2 safety ALWAYS beats party cohesion!
        key_safe, scores_safe = choose_move([Object("ally", 6.0, 0.0), Object("danger", 1.0, 0.0)], allow_diagonals=True)
        self.assertNotIn("d", key_safe)
        self.assertNotIn("d", scores_safe)

    def test_party_dom_invite_and_accept_helpers(self):
        backend = BrowserBackend(ROOT / "work" / ".dummy_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page

        # Invite flow: panel empty -> click '+ Convidar um amigo' -> send invite
        fake_page.evaluate.side_effect = [
            {"members": ["Multiply"], "has_invite": False},
            True,
            True,
        ]
        res = backend.invite_party_member_dom("KnightBot")
        self.assertEqual(res["status"], "invited")

        # Accept flow: member clicks Aceitar inside Party panel
        fake_page.evaluate.side_effect = [True]
        self.assertTrue(backend.accept_party_invite_dom())

        # Auto-detect char name via DOM
        fake_page.evaluate.side_effect = ["Multiply"]
        self.assertEqual(backend.read_char_name_dom(), "Multiply")

    def test_existing_profiles_and_next_profile_name_generation(self):
        from profiles import existing_profiles, next_profile_name
        with tempfile.TemporaryDirectory(dir=ROOT / "work") as tmp:
            root = Path(tmp)
            (root / "config.json").write_text('{"hunt": "Calassa"}', encoding="utf8")
            self.assertEqual(existing_profiles(root), ["padrao"])
            self.assertEqual(next_profile_name(root), "perfil2")
            ProfilePaths("perfil2", root).ensure_ready()
            self.assertEqual(existing_profiles(root), ["padrao", "perfil2"])
            self.assertEqual(next_profile_name(root), "perfil3")


if __name__ == "__main__":
    unittest.main()

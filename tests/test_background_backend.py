import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np
from PIL import Image
import app
from browser_backend import BrowserBackend, decode_png_rgb, launch_args
from core import Controller, State
from diagnostics import ROOT, process_file


class BackgroundBackendTests(unittest.TestCase):
    def test_decode_png_rgb_preserves_exact_pixels(self):
        rgb = np.array([[[10, 20, 30], [200, 100, 50]], [[0, 255, 128], [48, 61, 218]]], dtype=np.uint8)
        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, format="PNG")
        decoded = decode_png_rgb(buf.getvalue())
        self.assertEqual(decoded.tolist(), rgb.tolist())

    def test_launch_args_anti_throttling_and_offscreen(self):
        off = launch_args((1920, 1080), offscreen=True)
        self.assertIn("--disable-background-timer-throttling", off)
        self.assertIn("--disable-backgrounding-occluded-windows", off)
        self.assertIn("--window-position=-2400,0", off)
        vis = launch_args((1920, 1080), offscreen=False)
        self.assertNotIn("--window-position=-2400,0", vis)
        self.assertIn("--start-maximized", vis)

    def test_hold_key_always_releases_on_interrupt(self):
        backend = BrowserBackend(ROOT / ".chrome_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page
        ok = backend.hold_key("w", 0.1, stop_check=lambda: False, wait_fn=lambda _: True)
        self.assertFalse(ok)
        fake_page.keyboard.down.assert_called_once_with("w")
        fake_page.keyboard.up.assert_called_once_with("w")

    def test_continuous_diagonal_hold_transitions_smoothly_and_releases_cleanly(self):
        backend = BrowserBackend(ROOT / ".chrome_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page
        self.assertTrue(backend.hold_key("wd", 0.01, keep_held=True))
        self.assertEqual(backend._held_keys, {"w", "d"})
        # Switch to 'w': only 'd' is released, 'w' stays smoothly held down
        self.assertTrue(backend.hold_key("w", 0.01, keep_held=True))
        self.assertEqual(backend._held_keys, {"w"})
        fake_page.keyboard.up.assert_called_once_with("d")
        # Final release clears remaining held key
        backend.release_keys()
        self.assertEqual(backend._held_keys, set())
        self.assertEqual(fake_page.keyboard.up.call_count, 2)

    def test_read_hunts_dom_returns_normalized_boxes(self):
        backend = BrowserBackend(ROOT / ".chrome_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        fake_page.evaluate.return_value = [["Orc Fortress", 0.25, 0.45, 0.12, 0.03]]
        backend._page = fake_page
        rows = backend.read_hunts_dom(["Orc Fortress"])
        self.assertEqual(rows, [["Orc Fortress", 0.25, 0.45, 0.12, 0.03]])

    def test_dismiss_patch_notes_calls_dom_check(self):
        backend = BrowserBackend(ROOT / ".chrome_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        fake_page.evaluate.return_value = True
        backend._page = fake_page
        self.assertTrue(backend.dismiss_patch_notes())
        fake_page.evaluate.assert_called_once()

    def test_background_loop_uses_browser_backend_without_desktop_focus_or_pyautogui(self):
        field = process_file(ROOT / "capturas/Campo_20261220_014117_957416.png").field
        fake_backend = Mock()
        fake_backend.__enter__ = Mock(return_value=fake_backend)
        fake_backend.__exit__ = Mock(return_value=False)
        fake_backend.is_open.return_value = True
        fake_backend.grab_rgb.return_value = field
        fake_backend.hold_key.return_value = True

        event = Mock()
        event.is_set.return_value = False
        event.wait.side_effect = [True]
        receiver = SimpleNamespace(stop=event, send=Mock())
        screen = SimpleNamespace(state=lambda: State.HUNT, source="visual", lines=[], hits=[])
        ctrl = Controller(vocation="Qualquer (ativa)")
        ctrl.protected = True
        ctrl.vocation_selected = True
        ctrl.in_run = True

        with patch("app.BrowserBackend", return_value=fake_backend), \
             patch("app.game_bounds", return_value=None) as gb, \
             patch("app.emergency", return_value=False), \
             patch("app.check_tesseract"), \
             patch("app.analyze", return_value=screen), \
             patch("app.campo", return_value=(0, 0, 986, 724)):
            app.App.loop(receiver, ctrl, True, True, background=True)

        gb.assert_not_called()
        fake_backend.grab_rgb.assert_called_once()
        fake_backend.hold_key.assert_called_once()
        self.assertEqual(fake_backend.hold_key.call_args.args[0], "w")

    def test_dash_toward_moves_virtual_mouse_and_presses_space(self):
        backend = BrowserBackend(ROOT / "work" / ".dummy_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page
        backend._last_size = (1000, 800)
        self.assertTrue(backend.dash_toward((0.25, 0.50)))
        fake_page.mouse.move.assert_called_once_with(250, 400)
        fake_page.keyboard.press.assert_called_once_with("Space")

    def test_run_forge_dust_limit_dom_clicks_until_disabled_and_closes(self):
        backend = BrowserBackend(ROOT / "work" / ".dummy_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page
        # Sequence: open Forge -> click Conversion -> click Aumentar (x2) -> disabled -> close modal
        fake_page.evaluate.side_effect = [
            True,
            True,
            {"status": "clicked", "card": "limite de dust 100 -> 101"},
            {"status": "clicked", "card": "limite de dust 101 -> 102"},
            {"status": "disabled", "card": "limite de dust 102"},
            True,
        ]
        res = backend.run_forge_dust_limit_dom(wait_fn=lambda _: False)
        self.assertEqual(res["status"], "done")
        self.assertEqual(res["clicks"], 2)
        self.assertEqual(fake_page.evaluate.call_count, 6)

    def test_read_hunts_footer_dom_and_close_any_modal_dom(self):
        backend = BrowserBackend(ROOT / "work" / ".dummy_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        backend._page = fake_page
        fake_page.evaluate.return_value = [
            ["Hero (Paladin)", 0.25, 0.85, 0.14, 0.03],
            ["Comecar Cacada", 0.62, 0.85, 0.12, 0.04],
        ]
        rows = backend.read_hunts_footer_dom()
        self.assertEqual(len(rows), 2)
        self.assertIn("(Paladin)", rows[0][0])

        # close_any_modal_dom clicks Fechar if found, else presses Escape
        fake_page.evaluate.return_value = False
        self.assertTrue(backend.close_any_modal_dom())
        fake_page.keyboard.press.assert_called_once_with("Escape")

        # select_hunts_vocation_dom clicks the matching Personagens card directly in DOM
        fake_page.evaluate.return_value = True
        self.assertTrue(backend.select_hunts_vocation_dom("Paladin"))

    def test_background_loop_pauses_instead_of_closing_chrome_on_stop(self):
        import threading
        from types import SimpleNamespace
        import app
        from core import Controller, State
        from painel import Frame

        stop_ev = threading.Event()
        paused_ev = threading.Event()
        events = []

        def on_send(kind, payload):
            events.append((kind, payload))
            if kind == "paused":
                stop_ev.set()

        receiver = SimpleNamespace(
            stop=stop_ev,
            paused=paused_ev,
            send=on_send,
            cfg=dict(app.CFG),
        )

        fake_backend = Mock()
        fake_backend.__enter__ = Mock(return_value=fake_backend)
        fake_backend.__exit__ = Mock(return_value=False)
        fake_backend.is_open.return_value = True
        fake_backend.grab_rgb.return_value = np.zeros((724, 986, 3), dtype=np.uint8)
        fake_backend.read_char_name_dom.return_value = ""
        fake_backend.read_hunts_dom.return_value = []
        fake_backend.read_hunts_footer_dom.return_value = []

        # Controller returns stop (self_heal=False) on unvalidated HUNTS -> 2nd-plane must PAUSE, not exit immediately
        ctrl = Controller("Rookgaard", 1, 1, self_heal=False)
        screen = Frame(State.HUNTS, [], "visual")

        with patch("app.BrowserBackend", return_value=fake_backend), \
             patch("app.emergency", return_value=False), \
             patch("app.check_tesseract"), \
             patch("app.analyze", return_value=screen):
            app.App.loop(receiver, ctrl, True, True, background=True)

        self.assertTrue(paused_ev.is_set())
        paused_msgs = [payload for kind, payload in events if kind == "paused"]
        self.assertTrue(any("navegador mantido aberto" in m for m in paused_msgs))

    def test_live_hot_reload_updates_hunt_and_mode_without_restart(self):
        import threading
        from types import SimpleNamespace
        import app
        from bestiary import BestiaryCampaign
        from core import Controller, State
        from painel import Frame

        stop_ev = threading.Event()
        events = []
        live_prefs = {
            "hunt": "Rookgaard",
            "vocation": "Qualquer (ativa)",
            "mode": "bestiario",
            "max_runs": 10,
            "max_deaths": 1,
            "resume_active": True,
            "auto_buy_blessings": True,
            "auto_forge_dust": True,
        }
        frame_count = {"n": 0}

        def grab_rgb():
            frame_count["n"] += 1
            if frame_count["n"] == 2:
                # Simulate user changing Hunt and Mode live while running!
                live_prefs["hunt"] = "Dragon Lair"
                live_prefs["mode"] = "cacada"
            elif frame_count["n"] >= 3:
                stop_ev.set()
            return np.zeros((724, 986, 3), dtype=np.uint8)

        receiver = SimpleNamespace(
            stop=stop_ev,
            paused=threading.Event(),
            send=lambda k, v: events.append((k, v)),
            cfg=dict(app.CFG),
            _read_live_prefs=lambda: dict(live_prefs),
        )
        fake_backend = Mock()
        fake_backend.__enter__ = Mock(return_value=fake_backend)
        fake_backend.__exit__ = Mock(return_value=False)
        fake_backend.is_open.return_value = True
        fake_backend.grab_rgb.side_effect = grab_rgb
        fake_backend.read_char_name_dom.return_value = ""
        fake_backend.dismiss_patch_notes.return_value = False
        fake_backend.close_any_modal_dom.return_value = False

        camp = BestiaryCampaign(app.HUNTS, "Rookgaard")
        ctrl = Controller("Rookgaard", 10, 1, bestiary_campaign=camp, self_heal=True)
        screen = Frame(State.UNKNOWN, [], "visual")

        with patch("app.BrowserBackend", return_value=fake_backend), \
             patch("app.emergency", return_value=False), \
             patch("app.check_tesseract"), \
             patch("app.save_cfg"), \
             patch("app.analyze", return_value=screen):
            app.App.loop(receiver, ctrl, True, True, background=True)

        self.assertEqual(ctrl.hunt, "Dragon Lair")
        self.assertIsNone(ctrl.bestiary_campaign)
        logs = [v for k, v in events if k == "log"]
        self.assertTrue(any("Hunt atualizada ao vivo para: Dragon Lair" in m for m in logs))
        self.assertTrue(any("Modo atualizado ao vivo para: Caçada Autônoma" in m for m in logs))

    def test_background_loop_recovers_from_transient_memory_error(self):
        import threading
        from types import SimpleNamespace
        import app
        from core import Controller, State
        from painel import Frame

        stop_ev = threading.Event()
        events = []
        calls = {"n": 0}

        def flaky_grab():
            calls["n"] += 1
            if calls["n"] == 1:
                raise MemoryError("Unable to allocate 4.88 MiB")
            stop_ev.set()
            return np.zeros((724, 986, 3), dtype=np.uint8)

        receiver = SimpleNamespace(
            stop=stop_ev,
            paused=threading.Event(),
            send=lambda k, v: events.append((k, v)),
            cfg=dict(app.CFG),
        )
        fake_backend = Mock()
        fake_backend.__enter__ = Mock(return_value=fake_backend)
        fake_backend.__exit__ = Mock(return_value=False)
        fake_backend.is_open.return_value = True
        fake_backend.grab_rgb.side_effect = flaky_grab
        fake_backend.read_char_name_dom.return_value = ""

        ctrl = Controller("Calassa", 1, 1, self_heal=True)
        with patch("app.BrowserBackend", return_value=fake_backend), \
             patch("app.emergency", return_value=False), \
             patch("app.check_tesseract"), \
             patch("app.analyze", return_value=Frame(State.UNKNOWN, [], "visual")):
            app.App.loop(receiver, ctrl, False, False, background=True)

        self.assertGreaterEqual(calls["n"], 2)
        logs = [v for k, v in events if k == "log"]
        self.assertTrue(any("MEMORIA |" in m for m in logs))
        self.assertFalse(any(m.startswith("Erro:") for m in logs))

    def test_far_lands_hunts_registered_with_direct_realm_tab_lookup(self):
        import app

        expected_far_lands = [
            "Buried Cathedral", "Forest of Life", "Oskayaat", "Salt Caves",
            "Iksupan", "Lower Roshamuul", "Court of Summer", "Court of Winter",
        ]
        for h in expected_far_lands:
            self.assertIn(h, app.HUNTS)
            self.assertEqual(app.HUNT_REALM.get(h), "The Far Lands")
        self.assertEqual(app.HUNT_REALM.get("Rookgaard"), "The Known World")

        backend = BrowserBackend(ROOT / "work" / ".dummy_profile")
        fake_page = Mock()
        fake_page.is_closed.return_value = False
        fake_page.evaluate.return_value = True
        backend._page = fake_page
        self.assertTrue(backend.scroll_hunt_into_view("Buried Cathedral", preferred_realm="The Far Lands"))
        self.assertEqual(fake_page.evaluate.call_args.args[1], ["Buried Cathedral", "The Far Lands"])


if __name__ == "__main__":
    unittest.main()

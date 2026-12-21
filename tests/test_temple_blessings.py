import unittest
from core import Controller, Line, Screen, State
from painel import Frame, is_temple_blessing_ocr_line
from safety import inspect_regular_blessings, regular_blessings_received
from teste_menus import plan


def _temple_base(extra_lines):
    base = [
        Line("Templo de Thais", 0.45, 0.18),
        Line("Bênçãos", 0.40, 0.22),
        Line("Master Sorcerer nivel", 0.36, 0.34),
        Line("Seu equipamento e sua backpack estao protegidos", 0.35, 0.36),
        Line("Sorcerer", 0.40, 0.30),
        Line("Fechar", 0.64, 0.80),
    ]
    return Frame(State.TEMPLE, base + list(extra_lines), "visual")


class TempleBlessingsTests(unittest.TestCase):
    def test_five_canonical_inline_english_confirmed(self):
        lines = [
            Line("The Wisdom of Solitude - Recebida", 0.35, 0.42),
            Line("The Spark of the Phoenix - Recebida", 0.35, 0.46),
            Line("The Fire of the Suns - Recebida", 0.35, 0.50),
            Line("The Spiritual Shielding - Recebida", 0.35, 0.54),
            Line("The Embrace of Tibia - Recebida", 0.35, 0.58),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertTrue(info["confirmed"])
        self.assertEqual(info["count"], 5)
        self.assertEqual(info["mode"], "canonical_lines")
        # painel.py OCR filter must allow singular "Protegido" badge while still blocking header spoofing
        self.assertTrue(is_temple_blessing_ocr_line("Protegido"))
        self.assertFalse(is_temple_blessing_ocr_line("Seu equipamento e sua backpack estão protegidos"))

        # Full controller flow with Paladin level 1 + Adventurer's Blessing ("Protegido" on all 5 rows) closes Temple immediately!
        paladin_temple = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.24),
            Line("Bênçãos", 0.36, 0.27),
            Line("Paladin nível 1: penalidade de morte reduzida em 40%.", 0.36, 0.38),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.36, 0.40),
            Line("Adventurer's Blessing", 0.36, 0.48), Line("Protegido", 0.62, 0.48),
            Line("Wisdom of Solitude - Regular", 0.36, 0.52), Line("Protegido", 0.62, 0.52),
            Line("Spark of the Phoenix - Regular", 0.36, 0.56), Line("Protegido", 0.62, 0.56),
            Line("Embrace of Tibia - Regular", 0.36, 0.60), Line("Protegido", 0.62, 0.60),
            Line("Spiritual Shielding - Regular", 0.36, 0.64), Line("Protegido", 0.62, 0.64),
            Line("Fire of the Suns - Regular", 0.36, 0.68), Line("Protegido", 0.62, 0.68),
            Line("Fechar", 0.63, 0.85),
        ], "visual")
        ctrl = Controller(vocation="Paladin", auto_buy_blessings=True)
        act = ctrl.decide(paladin_temple)
        self.assertEqual(act.kind, "click")
        self.assertIn("fechar templo", act.reason.lower())
        self.assertTrue(ctrl.protected)

    def test_five_canonical_split_columns_portuguese_confirmed(self):
        names = [
            ("Sabedoria da Solidão", 0.42),
            ("Centelha da Fênix", 0.46),
            ("Fogo dos Sóis", 0.50),
            ("Escudo Espiritual", 0.54),
            ("Abraço de Tibia", 0.58),
        ]
        lines = []
        for label, y in names:
            lines.append(Line(label, 0.30, y))
            lines.append(Line("Recebida", 0.68, y + 0.004))
        info = inspect_regular_blessings(Screen(lines))
        self.assertTrue(info["confirmed"])
        self.assertEqual(info["count"], 5)
        self.assertEqual(info["mode"], "canonical_lines")
        # painel.py OCR filter must allow singular "Protegido" badge while still blocking header spoofing
        self.assertTrue(is_temple_blessing_ocr_line("Protegido"))
        self.assertFalse(is_temple_blessing_ocr_line("Seu equipamento e sua backpack estão protegidos"))

        # Full controller flow with Paladin level 1 + Adventurer's Blessing ("Protegido" on all 5 rows) closes Temple immediately!
        paladin_temple = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.24),
            Line("Bênçãos", 0.36, 0.27),
            Line("Paladin nível 1: penalidade de morte reduzida em 40%.", 0.36, 0.38),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.36, 0.40),
            Line("Adventurer's Blessing", 0.36, 0.48), Line("Protegido", 0.62, 0.48),
            Line("Wisdom of Solitude - Regular", 0.36, 0.52), Line("Protegido", 0.62, 0.52),
            Line("Spark of the Phoenix - Regular", 0.36, 0.56), Line("Protegido", 0.62, 0.56),
            Line("Embrace of Tibia - Regular", 0.36, 0.60), Line("Protegido", 0.62, 0.60),
            Line("Spiritual Shielding - Regular", 0.36, 0.64), Line("Protegido", 0.62, 0.64),
            Line("Fire of the Suns - Regular", 0.36, 0.68), Line("Protegido", 0.62, 0.68),
            Line("Fechar", 0.63, 0.85),
        ], "visual")
        ctrl = Controller(vocation="Paladin", auto_buy_blessings=True)
        act = ctrl.decide(paladin_temple)
        self.assertEqual(act.kind, "click")
        self.assertIn("fechar templo", act.reason.lower())
        self.assertTrue(ctrl.protected)

    def test_five_section_rows_before_enhanced_boundary_confirmed(self):
        lines = [
            Line("Bênçãos Regulares", 0.35, 0.40),
            Line("Bênção I", 0.30, 0.44), Line("Recebida", 0.68, 0.44),
            Line("Bênção II", 0.30, 0.48), Line("Recebida", 0.68, 0.48),
            Line("Bênção III", 0.30, 0.52), Line("Recebida", 0.68, 0.52),
            Line("Bênção IV", 0.30, 0.56), Line("Recebida", 0.68, 0.56),
            Line("Bênção V", 0.30, 0.60), Line("Recebida", 0.68, 0.60),
            Line("Bênçãos Melhoradas", 0.35, 0.66),
            Line("Heart of the Mountain", 0.30, 0.70), Line("Comprar 10000", 0.68, 0.70),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertTrue(info["confirmed"])
        self.assertEqual(info["count"], 5)
        self.assertEqual(info["mode"], "regular_section_rows")

    def test_four_regular_and_one_missing_or_purchase_rejected(self):
        lines = [
            Line("The Wisdom of Solitude", 0.30, 0.42), Line("Recebida", 0.68, 0.42),
            Line("The Spark of the Phoenix", 0.30, 0.46), Line("Recebida", 0.68, 0.46),
            Line("The Fire of the Suns", 0.30, 0.50), Line("Recebida", 0.68, 0.50),
            Line("The Spiritual Shielding", 0.30, 0.54), Line("Recebida", 0.68, 0.54),
            Line("The Embrace of Tibia", 0.30, 0.58), Line("Comprar 2000", 0.68, 0.58),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertFalse(info["confirmed"])
        self.assertEqual(info["count"], 4)

    def test_three_regular_plus_two_enhanced_does_not_pass(self):
        lines = [
            Line("Bênçãos Regulares", 0.35, 0.40),
            Line("The Wisdom of Solitude", 0.30, 0.44), Line("Recebida", 0.68, 0.44),
            Line("The Spark of the Phoenix", 0.30, 0.48), Line("Recebida", 0.68, 0.48),
            Line("The Fire of the Suns", 0.30, 0.52), Line("Recebida", 0.68, 0.52),
            Line("The Spiritual Shielding", 0.30, 0.56), Line("Não recebida", 0.68, 0.56),
            Line("The Embrace of Tibia", 0.30, 0.60), Line("Comprar", 0.68, 0.60),
            Line("Bênçãos Melhoradas", 0.35, 0.65),
            Line("Heart of the Mountain", 0.30, 0.69), Line("Recebida", 0.68, 0.69),
            Line("Blood of the Mountain", 0.30, 0.73), Line("Recebida", 0.68, 0.73),
        ]
        self.assertFalse(regular_blessings_received(Screen(lines)))

    def test_duplicate_ocr_reads_cannot_inflate_count(self):
        lines = [
            Line("Bênçãos Regulares", 0.35, 0.40),
            Line("The Wisdom of Solitude Recebida", 0.35, 0.44),
            Line("The Wisdom of Solitude Recebida", 0.36, 0.445),
            Line("The Spark of the Phoenix Recebida", 0.35, 0.48),
            Line("The Spark of the Phoenix Recebida", 0.36, 0.484),
            Line("The Fire of the Suns Recebida", 0.35, 0.52),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertFalse(info["confirmed"])
        self.assertEqual(info["count"], 3)

    def test_unscoped_or_chat_recebida_lines_rejected(self):
        unscoped = [Line("Recebida", 0.68, 0.42 + i * 0.04) for i in range(5)]
        self.assertFalse(regular_blessings_received(Screen(unscoped)))

        chat = [
            Line("The Wisdom of Solitude Recebida", 0.08, 0.90),
            Line("The Spark of the Phoenix Recebida", 0.08, 0.91),
            Line("The Fire of the Suns Recebida", 0.08, 0.92),
            Line("The Spiritual Shielding Recebida", 0.08, 0.93),
            Line("The Embrace of Tibia Recebida", 0.08, 0.94),
        ]
        self.assertFalse(regular_blessings_received(Screen(chat)))

    def test_painel_ocr_filter_allows_blessings_and_blocks_control_spoofing(self):
        for allowed in (
            "Bênçãos Regulares",
            "The Wisdom of Solitude",
            "Sabedoria da Solidão",
            "Recebida",
            "Não recebida",
            "Comprar 2000 gold",
            "Bênçãos Melhoradas",
        ):
            self.assertTrue(is_temple_blessing_ocr_line(allowed), allowed)
        for blocked in (
            "Master Sorcerer nível 46",
            "Sorcerer",
            "Fechar",
            "Seu equipamento e sua backpack estão protegidos.",
            "Mensagem aleatória de chat",
        ):
            self.assertFalse(is_temple_blessing_ocr_line(blocked), blocked)

    def test_controller_and_menu_test_accept_five_individual_lines(self):
        five_lines = [
            Line("The Wisdom of Solitude", 0.30, 0.42), Line("Recebida", 0.68, 0.42),
            Line("The Spark of the Phoenix", 0.30, 0.46), Line("Recebida", 0.68, 0.46),
            Line("The Fire of the Suns", 0.30, 0.50), Line("Recebida", 0.68, 0.50),
            Line("The Spiritual Shielding", 0.30, 0.54), Line("Recebida", 0.68, 0.54),
            Line("The Embrace of Tibia", 0.30, 0.58), Line("Recebida", 0.68, 0.58),
        ]
        screen = _temple_base(five_lines)
        ctrl = Controller()
        action = ctrl.decide(screen)
        self.assertEqual(action.kind, "click")
        self.assertTrue(ctrl.protected)

        step = plan(1, screen, 1920, 1080)
        self.assertEqual(step.kind, "click")
        self.assertEqual(step.next_stage, 2)

    def test_menu_test_stops_when_fewer_than_five_blessings(self):
        four_lines = [
            Line("The Wisdom of Solitude", 0.30, 0.42), Line("Recebida", 0.68, 0.42),
            Line("The Spark of the Phoenix", 0.30, 0.46), Line("Recebida", 0.68, 0.46),
            Line("The Fire of the Suns", 0.30, 0.50), Line("Recebida", 0.68, 0.50),
            Line("The Spiritual Shielding", 0.30, 0.54), Line("Recebida", 0.68, 0.54),
        ]
        screen = _temple_base(four_lines)
        step = plan(1, screen, 1920, 1080)
        self.assertEqual(step.kind, "stop")
        self.assertIn("Cinco blessings regulares", step.message)

    def test_multi_vocation_auto_locks_verified_vocation_from_temple_to_hunts(self):
        five_lines = [
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Recebida", 0.62, 0.456),
            Line("Spark of the Phoenix - Regular", 0.36, 0.483), Line("Recebida", 0.62, 0.489),
            Line("Embrace of Tíbia - Regular", 0.36, 0.516), Line("Recebida", 0.62, 0.522),
            Line("Spiritual Shielding - Regular", 0.36, 0.549), Line("Recebida", 0.62, 0.556),
            Line("Fire of the Suns - Regular", 0.36, 0.582), Line("Recebida", 0.62, 0.589),
        ]
        temple_druid = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.18),
            Line("Bênçãos", 0.40, 0.22),
            Line("Elder Druid nível 35", 0.36, 0.34),
            Line("Seu equipamento e sua backpack estao protegidos", 0.35, 0.36),
            Line("Fechar", 0.64, 0.80),
        ] + five_lines, "visual")

        ctrl = Controller(vocation="Qualquer (ativa)")
        action = ctrl.decide(temple_druid)
        self.assertEqual(action.kind, "click")
        self.assertTrue(ctrl.protected)
        self.assertEqual(ctrl.verified_vocation, "elder druid")

        # Hunts screen with a DIFFERENT character in footer must NOT start the hunt
        hunts_wrong = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.40, 0.12),
            Line("Comecar Cacada", 0.67, 0.88),
            Line("Multiply (Assassin)", 0.30, 0.87),
            Line("Elder Druid", 0.25, 0.40),
            Line("Rookgaard", 0.61, 0.32),
        ], "visual")
        a_wrong = ctrl.decide(hunts_wrong)
        self.assertEqual(a_wrong.reason, "Selecionar Druid")
        self.assertFalse(ctrl.vocation_selected)

        # Hunts screen with matching Druid footer starts cleanly
        hunts_ok = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.40, 0.12),
            Line("Comecar Cacada", 0.67, 0.88),
            Line("Multiply (Druid)", 0.30, 0.87),
            Line("Rookgaard", 0.61, 0.32),
        ], "visual")
        a_ok = ctrl.decide(hunts_ok)
        self.assertEqual(a_ok.reason, "Iniciar hunt normal: Rookgaard")
        self.assertTrue(ctrl.vocation_selected)

    def test_specific_non_sorcerer_vocation_in_menu_plan(self):
        five_lines = [
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Recebida", 0.62, 0.456),
            Line("Spark of the Phoenix - Regular", 0.36, 0.483), Line("Recebida", 0.62, 0.489),
            Line("Embrace of Tíbia - Regular", 0.36, 0.516), Line("Recebida", 0.62, 0.522),
            Line("Spiritual Shielding - Regular", 0.36, 0.549), Line("Recebida", 0.62, 0.556),
            Line("Fire of the Suns - Regular", 0.36, 0.582), Line("Recebida", 0.62, 0.589),
        ]
        temple_pally = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.18),
            Line("Bênçãos", 0.40, 0.22),
            Line("Royal Paladin nível 50", 0.36, 0.34),
            Line("Seu equipamento e sua backpack estao protegidos", 0.35, 0.36),
            Line("Fechar", 0.64, 0.80),
        ] + five_lines, "visual")

        step = plan(1, temple_pally, 1920, 1080, vocation="auto")
        self.assertEqual(step.kind, "click")
        self.assertEqual(step.vocation, "royal paladin")

        hunts_pally = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.40, 0.12),
            Line("Comecar Cacada", 0.67, 0.88),
            Line("Multiply (Paladin)", 0.30, 0.87),
            Line("Rookgaard", 0.61, 0.32),
        ], "visual")
        self.assertEqual(plan(3, hunts_pally, 1920, 1080, vocation="royal paladin").kind, "success")
        self.assertEqual(plan(3, hunts_pally, 1920, 1080, vocation="elder druid").kind, "stop")

    def test_real_temple_ocr_sample_confirms_canonical_five(self):
        lines = [
            Line("Wisdom of Solitude - Regular", 0.3667, 0.4454, 0.0839, 0.0102),
            Line("Recebida", 0.6206, 0.4514, 0.0289, 0.0093),
            Line("Spark of the Phoenix + Regular", 0.3667, 0.4769, 0.088, 0.0139),
            Line("Recebida", 0.6206, 0.4847, 0.0289, 0.0093),
            Line("Embrace of Tíbia - Regular", 0.3669, 0.5102, 0.0758, 0.0144),
            Line("Recebida", 0.6206, 0.5181, 0.0289, 0.0093),
            Line("Spinitual Shielding - Regular", 0.3667, 0.5454, 0.0805, 0.0106),
            Line("Recebida", 0.6206, 0.5514, 0.0289, 0.0093),
            Line("Fire of the Suns - Regular", 0.3669, 0.5769, 0.0734, 0.0144),
            Line("Recebida", 0.6206, 0.5847, 0.0289, 0.0093),
            Line("Heart of the Mountain - Enhanced", 0.3669, 0.6088, 0.0966, 0.0153),
            Line("Blood of the Mountain - Enhanced", 0.3669, 0.6537, 0.0966, 0.0148),
            Line("[ comprar (10 Sun Coins) É)", 0.5672, 0.6565, 0.0917, 0.0338),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertTrue(info["confirmed"])
        self.assertEqual(info["count"], 5)
        self.assertEqual(info["mode"], "canonical_lines")
        # painel.py OCR filter must allow singular "Protegido" badge while still blocking header spoofing
        self.assertTrue(is_temple_blessing_ocr_line("Protegido"))
        self.assertFalse(is_temple_blessing_ocr_line("Seu equipamento e sua backpack estão protegidos"))

        # Full controller flow with Paladin level 1 + Adventurer's Blessing ("Protegido" on all 5 rows) closes Temple immediately!
        paladin_temple = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.24),
            Line("Bênçãos", 0.36, 0.27),
            Line("Paladin nível 1: penalidade de morte reduzida em 40%.", 0.36, 0.38),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.36, 0.40),
            Line("Adventurer's Blessing", 0.36, 0.48), Line("Protegido", 0.62, 0.48),
            Line("Wisdom of Solitude - Regular", 0.36, 0.52), Line("Protegido", 0.62, 0.52),
            Line("Spark of the Phoenix - Regular", 0.36, 0.56), Line("Protegido", 0.62, 0.56),
            Line("Embrace of Tibia - Regular", 0.36, 0.60), Line("Protegido", 0.62, 0.60),
            Line("Spiritual Shielding - Regular", 0.36, 0.64), Line("Protegido", 0.62, 0.64),
            Line("Fire of the Suns - Regular", 0.36, 0.68), Line("Protegido", 0.62, 0.68),
            Line("Fechar", 0.63, 0.85),
        ], "visual")
        ctrl = Controller(vocation="Paladin", auto_buy_blessings=True)
        act = ctrl.decide(paladin_temple)
        self.assertEqual(act.kind, "click")
        self.assertIn("fechar templo", act.reason.lower())
        self.assertTrue(ctrl.protected)

    def test_auto_buy_buys_only_regular_gold_blessing_and_never_sun_coins(self):
        from safety import find_regular_blessing_purchase
        unprotected = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.18),
            Line("Bênçãos", 0.40, 0.22),
            Line("Master Sorcerer nível 46", 0.36, 0.34),
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Comprar (2.000 ouro)", 0.62, 0.454),
            Line("Spark of the Phoenix - Regular", 0.36, 0.483), Line("Recebida", 0.62, 0.489),
            Line("Embrace of Tíbia - Regular", 0.36, 0.516), Line("Recebida", 0.62, 0.522),
            Line("Spiritual Shielding - Regular", 0.36, 0.549), Line("Recebida", 0.62, 0.556),
            Line("Fire of the Suns - Regular", 0.36, 0.582), Line("Recebida", 0.62, 0.589),
            Line("Heart of the Mountain - Enhanced", 0.36, 0.609), Line("Comprar (10 Sun Coins)", 0.62, 0.612),
            Line("Fechar", 0.64, 0.80),
        ], "visual")
        ctrl = Controller(vocation="Qualquer (ativa)", auto_buy_blessings=True)
        act = ctrl.decide(unprotected)
        self.assertEqual(act.kind, "click")
        self.assertIn("solitude", act.reason)
        self.assertFalse(ctrl.protected)

        # If ONLY Sun Coins / Enhanced buttons exist, NEVER click them!
        sun_only = Screen([
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Comprar (10 Sun Coins)", 0.62, 0.454),
            Line("Blood of the Mountain - Enhanced", 0.36, 0.654), Line("Comprar (10 Sun Coins)", 0.62, 0.656),
        ])
        btn, label = find_regular_blessing_purchase(sun_only)
        self.assertIsNone(btn)
        self.assertIsNone(label)

    def test_death_renews_blessings_and_pauses_without_closing_browser(self):
        ctrl = Controller(
            hunt="Calassa",
            max_runs=5,
            max_deaths=1,
            vocation="Qualquer (ativa)",
            auto_buy_blessings=True,
            renew_bless_and_pause_on_death=True,
        )
        ctrl.protected = True
        ctrl.vocation_selected = True
        ctrl.in_run = True

        death_screen = Frame(State.DEATH, [
            Line("Voce Morreu", 0.45, 0.20),
            Line("Cacar de Novo", 0.36, 0.85),
            Line("OK", 0.64, 0.85),
        ], "visual")
        # Step 1: On DEATH, click OK (never Cacar de Novo, never stop/close browser!)
        a1 = ctrl.decide(death_screen)
        self.assertEqual(a1.kind, "click")
        self.assertIn("renovar blessings", a1.reason)
        self.assertTrue(ctrl.pause_after_temple)
        self.assertFalse(ctrl.protected)

        # Step 2: Back on MAIN -> open Templo
        main_screen = Frame(State.MAIN, [Line("Templo", 0.08, 0.35), Line("Entrar no Jogo", 0.82, 0.90)], "visual")
        a2 = ctrl.decide(main_screen)
        self.assertEqual(a2.kind, "click")
        self.assertIn("templo", a2.reason.lower())

        # Step 3: Inside TEMPLE with 1 missing regular blessing -> buys gold blessing
        temple_missing = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.18),
            Line("Bênçãos", 0.40, 0.22),
            Line("Master Sorcerer nível 46", 0.36, 0.34),
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Comprar (2.000 ouro)", 0.62, 0.454),
            Line("Spark of the Phoenix - Regular", 0.36, 0.483), Line("Recebida", 0.62, 0.489),
            Line("Embrace of Tíbia - Regular", 0.36, 0.516), Line("Recebida", 0.62, 0.522),
            Line("Spiritual Shielding - Regular", 0.36, 0.549), Line("Recebida", 0.62, 0.556),
            Line("Fire of the Suns - Regular", 0.36, 0.582), Line("Recebida", 0.62, 0.589),
            Line("Fechar", 0.64, 0.80),
        ], "visual")
        a3 = ctrl.decide(temple_missing)
        self.assertEqual(a3.kind, "click")
        self.assertIn("solitude", a3.reason)

        # Step 4: Temple confirms 5/5 -> closes Temple
        temple_ok = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.18),
            Line("Bênçãos", 0.40, 0.22),
            Line("Master Sorcerer nível 46", 0.36, 0.34),
            Line("Seu equipamento e sua backpack estão protegidos", 0.36, 0.365),
            Line("Wisdom of Solitude - Regular", 0.36, 0.450), Line("Recebida", 0.62, 0.454),
            Line("Spark of the Phoenix - Regular", 0.36, 0.483), Line("Recebida", 0.62, 0.489),
            Line("Embrace of Tíbia - Regular", 0.36, 0.516), Line("Recebida", 0.62, 0.522),
            Line("Spiritual Shielding - Regular", 0.36, 0.549), Line("Recebida", 0.62, 0.556),
            Line("Fire of the Suns - Regular", 0.36, 0.582), Line("Recebida", 0.62, 0.589),
            Line("Fechar", 0.64, 0.80),
        ], "visual")
        a4 = ctrl.decide(temple_ok)
        self.assertEqual(a4.kind, "click")
        self.assertTrue(ctrl.protected)

        # Step 5: Back on MAIN with 5/5 confirmed -> emits PAUSE (browser stays open!)
        a5 = ctrl.decide(main_screen)
        self.assertEqual(a5.kind, "pause")
        self.assertFalse(ctrl.pause_after_temple)

    def test_victory_triggers_forge_dust_limit_on_main_then_continues(self):
        ctrl = Controller(
            hunt="Calassa",
            max_runs=5,
            max_deaths=1,
            vocation="Qualquer (ativa)",
            auto_forge_dust=True,
        )
        ctrl.protected = True
        ctrl.vocation_selected = True
        ctrl.in_run = True

        win_screen = Frame(State.WIN, [
            Line("Cacada Concluida", 0.45, 0.20),
            Line("Cacar de Novo", 0.36, 0.85),
            Line("OK", 0.64, 0.85),
        ], "visual")
        # With auto_forge_dust=True, WIN clicks OK even on tall modals where OK sits at y=0.975
        tall_win = Frame(State.WIN, [
            Line("Cacada Concluida", 0.45, 0.20),
            Line("Cacar de Novo", 0.36, 0.975),
            Line("OK", 0.64, 0.975),
        ], "visual")
        a1 = ctrl.decide(tall_win)
        self.assertEqual(a1.kind, "click")
        self.assertTrue(ctrl.forge_pending)

        # Re-verify temple first, then on MAIN with protected=True -> emits Action("forge")
        ctrl.protected = True
        main_screen = Frame(State.MAIN, [Line("Templo", 0.08, 0.35), Line("Entrar no Jogo", 0.82, 0.90)], "visual")
        a2 = ctrl.decide(main_screen)
        self.assertEqual(a2.kind, "forge")

        # After forge finishes, next MAIN cycle opens Hunts normally
        ctrl.forge_pending = False
        a3 = ctrl.decide(main_screen)
        self.assertEqual(a3.kind, "click")
        self.assertIn("hunts", a3.reason.lower())

    def test_adventurers_blessing_under_level_20_protegido_confirms_five_regular(self):
        # Level 1-19 chars show "Protegido" on all five canonical regular blessing rows (free Adventurer's Blessing).
        lines = [
            Line("Knight nível 1: penalidade de morte reduzida em 40%.", 0.36, 0.34),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.36, 0.365),
            Line("Adventurer's Blessing", 0.36, 0.42), Line("Protegido", 0.62, 0.42),
            Line("Wisdom of Solitude - Regular", 0.36, 0.45), Line("Protegido", 0.62, 0.45),
            Line("Spark of the Phoenix - Regular", 0.36, 0.48), Line("Protegido", 0.62, 0.48),
            Line("Embrace of Tibia - Regular", 0.36, 0.51), Line("Protegido", 0.62, 0.51),
            Line("Spiritual Shielding - Regular", 0.36, 0.54), Line("Protegido", 0.62, 0.54),
            Line("Fire of the Suns - Regular", 0.36, 0.57), Line("Protegido", 0.62, 0.57),
            Line("Heart of the Mountain - Enhanced", 0.36, 0.61), Line("Comprar (10 Sun Coins)", 0.62, 0.61),
        ]
        info = inspect_regular_blessings(Screen(lines))
        self.assertTrue(info["confirmed"])
        self.assertEqual(info["count"], 5)
        self.assertEqual(info["mode"], "canonical_lines")
        # painel.py OCR filter must allow singular "Protegido" badge while still blocking header spoofing
        self.assertTrue(is_temple_blessing_ocr_line("Protegido"))
        self.assertFalse(is_temple_blessing_ocr_line("Seu equipamento e sua backpack estão protegidos"))

        # Full controller flow with Paladin level 1 + Adventurer's Blessing ("Protegido" on all 5 rows) closes Temple immediately!
        paladin_temple = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.45, 0.24),
            Line("Bênçãos", 0.36, 0.27),
            Line("Paladin nível 1: penalidade de morte reduzida em 40%.", 0.36, 0.38),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.36, 0.40),
            Line("Adventurer's Blessing", 0.36, 0.48), Line("Protegido", 0.62, 0.48),
            Line("Wisdom of Solitude - Regular", 0.36, 0.52), Line("Protegido", 0.62, 0.52),
            Line("Spark of the Phoenix - Regular", 0.36, 0.56), Line("Protegido", 0.62, 0.56),
            Line("Embrace of Tibia - Regular", 0.36, 0.60), Line("Protegido", 0.62, 0.60),
            Line("Spiritual Shielding - Regular", 0.36, 0.64), Line("Protegido", 0.62, 0.64),
            Line("Fire of the Suns - Regular", 0.36, 0.68), Line("Protegido", 0.62, 0.68),
            Line("Fechar", 0.63, 0.85),
        ], "visual")
        ctrl = Controller(vocation="Paladin", auto_buy_blessings=True)
        act = ctrl.decide(paladin_temple)
        self.assertEqual(act.kind, "click")
        self.assertIn("fechar templo", act.reason.lower())
        self.assertTrue(ctrl.protected)

    def test_self_heal_recovers_from_unvalidated_hunts_and_unknown_modal(self):
        hunts_screen = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.50, 0.16),
            Line("Comecar Cacada", 0.65, 0.85),
        ], "visual")
        # Default strict mode still stops on unvalidated HUNTS
        strict_ctrl = Controller(vocation="Knight", self_heal=False)
        self.assertEqual(strict_ctrl.decide(hunts_screen).kind, "stop")

        # Self-heal mode (2nd plane) closes the wrong modal to return to MAIN -> Temple
        heal_ctrl = Controller(vocation="Knight", self_heal=True)
        act = heal_ctrl.decide(hunts_screen)
        self.assertEqual(act.kind, "recover_menu")
        self.assertIn("fechando modal", act.reason.lower())

        # Self-heal mode also recovers instead of stopping when an unexpected UNKNOWN modal pops up
        heal_ctrl.protected = True
        act_unk = heal_ctrl.decide(Frame(State.UNKNOWN, [], "visual"))
        self.assertEqual(act_unk.kind, "recover_menu")
        self.assertFalse(heal_ctrl.protected)

    def test_knight_temple_confirms_with_multiple_lines_and_tall_fechar(self):
        knight_temple = Frame(State.TEMPLE, [
            Line("Templo de Thais", 0.50, 0.22),
            Line("Bênçãos", 0.36, 0.26),
            Line("Sacerdote: Knight nivel texto ruido", 0.45, 0.30),
            Line("Knight nível 8: penalidade de morte reduzida em 40%.", 0.45, 0.37),
            Line("Seu equipamento e sua backpack estão protegidos.", 0.45, 0.39),
            Line("Wisdom of Solitude - Regular", 0.40, 0.52), Line("Protegido", 0.65, 0.52),
            Line("Spark of the Phoenix - Regular", 0.40, 0.56), Line("Protegido", 0.65, 0.56),
            Line("Embrace of Tibia - Regular", 0.40, 0.60), Line("Protegido", 0.65, 0.60),
            Line("Spiritual Shielding - Regular", 0.40, 0.64), Line("Protegido", 0.65, 0.64),
            Line("Fire of the Suns - Regular", 0.40, 0.68), Line("Protegido", 0.65, 0.68),
            Line("Fechar", 0.66, 0.97),
        ], "DOM")
        ctrl = Controller(vocation="Knight", auto_buy_blessings=True, self_heal=True)
        act = ctrl.decide(knight_temple)
        self.assertEqual(act.kind, "click")
        self.assertIn("fechar templo", act.reason.lower())
        self.assertTrue(ctrl.protected)

    def test_hunts_finds_druid_tab_with_level_suffix_and_lower_y(self):
        ctrl = Controller(hunt="Dragon Lair", vocation="Elder Druid", self_heal=True)
        ctrl.protected = True
        ctrl.verified_vocation = "elder druid"
        hunts_screen = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.50, 0.14),
            Line("Sorcerer Lv 50", 0.18, 0.25),
            Line("Elder Druid Lv 32", 0.18, 0.74),
            Line("Hero (Sorcerer)", 0.24, 0.87),
            Line("Dragon Lair", 0.32, 0.45),
            Line("Comecar Cacada", 0.65, 0.86),
        ], "DOM")
        act = ctrl.decide(hunts_screen)
        self.assertEqual(act.kind, "click")
        self.assertIn("selecionar druid", act.reason.lower())
        self.assertAlmostEqual(act.target[1], 0.74, places=2)

    def test_hunts_selects_paladin_card_not_knight_when_char_name_starts_with_paladin(self):
        ctrl = Controller(hunt="Rookgaard", vocation="Paladin", self_heal=True)
        ctrl.protected = True
        ctrl.verified_vocation = "paladin"
        hunts_screen = Frame(State.HUNTS, [
            Line("Porto de Venore", 0.50, 0.24),
            Line("Paladin Hero", 0.22, 0.25),  # char name starting with 'Paladin' must NOT fool vocation tab match!
            Line("Knight Nível 6", 0.23, 0.27),
            Line("Sorcerer Nível 1", 0.23, 0.31),
            Line("Paladin Nível 13", 0.23, 0.35),
            Line("Paladin Hero (Knight)", 0.32, 0.86),
            Line("Rookgaard", 0.32, 0.36),
            Line("Rookgaard", 0.53, 0.40),
            Line("Comecar Cacada", 0.65, 0.86),
        ], "DOM")
        act = ctrl.decide(hunts_screen)
        self.assertEqual(act.kind, "click")
        self.assertIn("selecionar paladin", act.reason.lower())
        self.assertAlmostEqual(act.target[1], 0.35, places=2)


if __name__ == "__main__":
    unittest.main()

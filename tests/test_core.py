import unittest
from core import *
def scr(*spec):
    return Screen([Line(t,x,y) for t,x,y in spec])
def menu(): return scr(("Templo",.02,.25),("Entrar no Jogo",.8,.95))
def temple(prot=True,sorc=True):
    return scr(("Templo de Thais",.45,.18),("Bênçãos",.4,.22),
        ("Master Sorcerer nível 46" if sorc else "Assassin nível 7",.36,.34),
        ("Seu equipamento e sua backpack estão protegidos." if prot else "Não protegido",.35,.36),
        ("5 bênçãos regulares recebidas",.35,.40),
        ("Sorcerer",.40,.30),("Fechar",.64,.8))
def hunts(sorc=True,detail=True):
    return scr(("Porto de Venore",.4,.12),("Começar Caçada",.67,.88),
        ("Master Sorcerer",.25,.4),("Multiply (Sorcerer)" if sorc else "Multiply (Assassin)",.3,.87),
        ("Rookgaard",.32,.3),("Rookgaard" if detail else "Shadowthorn",.61,.32))
def active(): return scr(("Hunt Analyser",.02,.12),("Impact Analyser",.02,.4),("Pausar",.97,.25))
def death(): return scr(("Você morreu",.47,.10),("OK",.65,.88))
class CoreTest(unittest.TestCase):
    def test_norm(self): self.assertEqual(norm("BÊNÇÃOS"),"bencaos")
    def test_main(self): self.assertEqual(menu().state(),State.MAIN)
    def test_death(self): self.assertEqual(death().state(),State.DEATH)
    def test_unknown(self): self.assertEqual(scr(("xyz",.5,.5)).state(),State.UNKNOWN)
    def test_unverified_hunt(self): self.assertEqual(Controller().decide(hunts()).kind,"stop")
    def test_wrong_vocation(self):
        c=Controller(); self.assertEqual(c.decide(temple(sorc=False)).kind,"click"); self.assertFalse(c.protected)
    def test_unprotected(self):
        c=Controller(); self.assertEqual(c.decide(temple(False)).kind,"stop"); self.assertFalse(c.protected)
    def test_full_flow(self):
        c=Controller(max_deaths=2); self.assertEqual(c.decide(menu()).kind,"click")
        self.assertEqual(c.decide(temple()).reason,"Protecao confirmada; fechar templo")
        self.assertTrue(c.protected)
        self.assertEqual(c.decide(menu()).reason,"Abrir hunts")
        self.assertEqual(c.decide(hunts()).reason,"Iniciar hunt normal: Rookgaard")
        self.assertEqual(c.decide(active()).kind,"move")
        self.assertEqual(c.decide(death()).kind,"click")
        self.assertFalse(c.protected); self.assertEqual(c.deaths,1)
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_death_limit(self):
        c=Controller(); self.assertEqual(c.decide(death()).kind,"stop")
    def test_repeat_death(self):
        c=Controller(max_deaths=3); c.decide(death()); c.decide(death()); self.assertEqual(c.deaths,1)
    def test_unverified_active(self): self.assertEqual(Controller().decide(active()).kind,"stop")
    def test_enemy_avoid(self):
        k,s=choose_move([Object("enemy",1,0),Object("blue",4,0)]); self.assertNotEqual(k,"d")
    def test_loot(self): self.assertEqual(choose_move([Object("green",4,0)])[0],"d")
    def test_blocked(self): self.assertIsNone(choose_move([],blocked=("w","a","s","d"))[0])
    def test_level_unverified(self):
        s=scr(("Subiu de nível",.5,.24),("Escolher por mim",.48,.5),("OK",.6,.55))
        self.assertEqual(Controller().decide(s).kind,"stop")
    def test_hunt_name(self):
        c=Controller(); c.protected=True; self.assertIn("Selecionar Rookgaard",c.decide(hunts(detail=False)).reason)

    def test_missing_hunt_row_does_not_lock_controller_forever(self):
        c=Controller(hunt="Orc Fortress"); c.decide(temple())
        # Frame 1: Orc Fortress not visible yet in list (needs scroll) -> waits without locking hunt_chosen
        no_row=hunts(detail=False)
        a1=c.decide(no_row)
        self.assertEqual(a1.kind,"wait")
        self.assertIn("nao localizada",a1.reason)
        self.assertEqual(c.phase,"")
        # Frame 2: after scrolling into view, Orc Fortress appears in list -> clicks it immediately
        with_row=scr(("Porto de Venore",.4,.12),("Começar Caçada",.67,.88),
                     ("Master Sorcerer",.25,.4),("Multiply (Sorcerer)",.3,.87),
                     ("Orc Fortress",.32,.5),("Shadowthorn",.61,.32))
        a2=c.decide(with_row)
        self.assertEqual(a2.kind,"click")
        self.assertEqual(a2.reason,"Selecionar Orc Fortress")
    def test_switch_hunt(self):
        c=Controller(); c.decide(temple())
        a=c.decide(hunts(False))
        self.assertEqual(a.reason,"Selecionar Sorcerer")
        self.assertFalse(c.sorcerer_selected)
        self.assertEqual(c.decide(hunts(False)).kind,"wait")
    def test_stale_protection(self):
        c=Controller(); c.decide(temple()); c.decide(temple(sorc=False))
        self.assertFalse(c.protected)
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_recheck_after_victory(self):
        c=Controller(); c.decide(temple()); c.decide(hunts()); c.decide(active())
        c.decide(scr(("Caçada Concluída",.47,.10),("OK",.65,.88)))
        self.assertFalse(c.protected)
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_wrong_footer_only(self):
        c=Controller(); c.decide(temple())
        s=scr(("Porto de Venore",.4,.12),("Começar Caçada",.67,.88),("Rookgaard",.55,.34),("Multiply (Assassin)",.35,.9))
        self.assertEqual(c.decide(s).kind,"wait")
    def test_unexpected_menu_requires_new_temple(self):
        c=Controller();c.decide(temple());c.decide(hunts());c.decide(active())
        self.assertEqual(c.decide(menu()).reason,"Abrir templo")
        self.assertFalse(c.protected)
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_cancelled_start_requires_new_temple(self):
        c=Controller();c.decide(temple());c.decide(hunts())
        self.assertEqual(c.decide(menu()).reason,"Abrir templo")
        self.assertFalse(c.protected)
    def test_unknown_invalidates_positive_proof(self):
        c=Controller();c.decide(temple())
        self.assertEqual(c.decide(scr(("imagem ambigua",.5,.5))).kind,"stop")
        self.assertFalse(c.protected)
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_unpromoted_sorcerer_does_not_confirm_master(self):
        s=temple()
        s=Screen([Line(l.text.replace("Master Sorcerer","Sorcerer"),l.x,l.y,l.w,l.h) for l in s.lines])
        c=Controller();c.decide(s)
        self.assertFalse(c.protected)
    def test_level_up_waits_transient_then_checks_box_and_confirms_ok(self):
        c=Controller(); c.decide(temple()); c.decide(hunts()); c.decide(active())
        # Transient frame without auto checkbox yet should wait, not stop
        transient=scr(("Subiu de nível",.5,.24),("Escolher por mim",.48,.5))
        self.assertEqual(c.decide(transient).kind,"wait")
        # Checkbox unchecked -> click checkbox
        unchecked=scr(("Subiu de nível",.5,.24),("Escolher por mim",.48,.5),("auto livre",.44,.52))
        a1=c.decide(unchecked)
        self.assertEqual(a1.kind,"click")
        self.assertEqual(a1.reason,"Marcar escolha automatica de habilidades")
        # Checkbox checked -> click OK
        checked=scr(("Subiu de nível",.5,.24),("Escolher por mim",.48,.5),("auto marcada",.44,.52),("OK",.59,.55))
        a2=c.decide(checked)
        self.assertEqual(a2.kind,"click")
        self.assertEqual(a2.reason,"Confirmar selecao nativa")
        # Back in hunt resets level state
        self.assertEqual(c.decide(active()).kind,"move")
        self.assertEqual(c.level_attempts,0)
    def test_resume_active_finishes_current_hunt_then_requires_temple(self):
        c=Controller(max_runs=3,resume_active=True)
        # Starts mid-hunt cleanly
        self.assertEqual(c.decide(active()).kind,"move")
        self.assertFalse(c.protected)
        # Handles level up during resumed hunt
        unchecked=scr(("Subiu de nível",.5,.24),("Escolher por mim",.48,.5),("auto livre",.44,.52))
        self.assertEqual(c.decide(unchecked).kind,"click")
        # Victory closes result and requires full temple check before next hunt
        self.assertEqual(c.decide(scr(("Caçada Concluída",.47,.10),("OK",.65,.88))).kind,"click")
        self.assertFalse(c.protected)
        self.assertEqual(c.decide(menu()).reason,"Abrir templo")
        self.assertEqual(c.decide(hunts()).kind,"stop")
    def test_patch_notes_notice_waits_countdown_then_closes(self):
        c=Controller()
        counting=scr(("Notas da Atualização",.50,.49),("Fechar (4)",.61,.82))
        self.assertEqual(c.decide(counting).kind,"wait")
        ready=scr(("Notas da Atualização",.50,.49),("Fechar",.61,.82))
        a=c.decide(ready)
        self.assertEqual(a.kind,"click")
        self.assertEqual(a.reason,"Fechar notas da atualizacao")
if __name__=="__main__": unittest.main()

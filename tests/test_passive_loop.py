import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
import numpy as np
import app
from core import Controller,State
from diagnostics import process_file,ROOT

class PassiveLoopTests(unittest.TestCase):
    def run_loop(self,focus=True,emergency=False):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field
        bgra=np.concatenate((field[:,:,::-1],np.full((*field.shape[:2],1),255,np.uint8)),axis=2)
        cap=Mock();cap.grab.return_value=bgra
        context=Mock();context.__enter__=Mock(return_value=cap);context.__exit__=Mock(return_value=False)
        event=Mock();event.is_set.return_value=False
        event.wait.side_effect=[False]*5+[True]
        receiver=SimpleNamespace(stop=event,send=Mock())
        bounds={'left':0,'top':0,'width':986,'height':724} if focus else None
        screen=SimpleNamespace(state=lambda:State.HUNT,source='visual',lines=[],hits=[])
        with patch('mss.mss',return_value=context),patch('app.game_bounds',return_value=bounds), \
             patch('app.emergency',return_value=emergency),patch('app.check_tesseract'), \
             patch('app.analyze',return_value=screen),patch('app.campo',return_value=(0,0,986,724)):
            app.App.loop(receiver,Controller(),False,False)
        return receiver,cap,field

    def test_loop_and_file_share_exact_result(self):
        receiver,cap,field=self.run_loop()
        observations=[call.args[1] for call in receiver.send.call_args_list if call.args[0]=='field']
        self.assertEqual(len(observations),1)
        reference=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png')
        self.assertEqual(observations[0].result(),reference.result())
        self.assertEqual(cap.grab.call_count,1)
        self.assertEqual(receiver.send.call_args.args[0],'done')

    def test_no_capture_outside_focused_game(self):
        receiver,cap,_=self.run_loop(focus=False)
        cap.grab.assert_not_called()
        self.assertEqual(receiver.send.call_args.args[0],'done')

    def test_f8_stops_before_capture(self):
        _,cap,_=self.run_loop(emergency=True)
        cap.grab.assert_not_called()

    def test_completion_cannot_be_overwritten_by_stale_status(self):
        receiver=SimpleNamespace(visual_lock=threading.Lock(),latest_visual={},q=queue.Queue())
        app.App.send(receiver,'status','Capturando')
        app.App.send(receiver,'done','Encerrado')
        self.assertNotIn('status',receiver.latest_visual)
        self.assertEqual(receiver.q.get_nowait(),('done','Encerrado'))

    def test_execution_gate_precedes_capture(self):
        import safety
        receiver=SimpleNamespace(send=Mock())
        with patch.object(safety,'EXECUTION_ALLOWED',False),patch('mss.mss') as capture:
            app.App.loop(receiver,Controller(),True,True)
            capture.assert_not_called()
        self.assertTrue(any('Execução bloqueada' in str(c) for c in receiver.send.call_args_list))

    def test_live_loop_moves_only_when_validated_and_releases_key(self):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field
        bgra=np.concatenate((field[:,:,::-1],np.full((*field.shape[:2],1),255,np.uint8)),axis=2)
        cap=Mock();cap.grab.return_value=bgra
        context=Mock();context.__enter__=Mock(return_value=cap);context.__exit__=Mock(return_value=False)
        event=Mock();event.is_set.return_value=False
        # 5 countdown waits + 1 key-hold slice wait + loop exit
        event.wait.side_effect=[False]*5+[False]*10+[True]
        receiver=SimpleNamespace(stop=event,send=Mock())
        bounds={'left':100,'top':50,'width':986,'height':724}
        screen=SimpleNamespace(state=lambda:State.HUNT,source='visual',lines=[],hits=[])
        ctrl=Controller(vocation="Qualquer (ativa)")
        ctrl.protected=True;ctrl.vocation_selected=True;ctrl.in_run=True
        fake_pag=Mock()
        with patch('mss.mss',return_value=context),patch('app.game_bounds',return_value=bounds), \
             patch('app.emergency',return_value=False),patch('app.check_tesseract'), \
             patch('app.analyze',return_value=screen),patch('app.campo',return_value=(0,0,986,724)), \
             patch.dict('sys.modules',{'pyautogui':fake_pag}):
            app.App.loop(receiver,ctrl,True,True)
        fake_pag.keyDown.assert_called_with('w')
        fake_pag.keyUp.assert_called_with('w')
        self.assertEqual(fake_pag.keyDown.call_count,fake_pag.keyUp.call_count)

    def test_live_loop_stops_without_input_on_unvalidated_hunt(self):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field
        bgra=np.concatenate((field[:,:,::-1],np.full((*field.shape[:2],1),255,np.uint8)),axis=2)
        cap=Mock();cap.grab.return_value=bgra
        context=Mock();context.__enter__=Mock(return_value=cap);context.__exit__=Mock(return_value=False)
        event=Mock();event.is_set.return_value=False
        event.wait.side_effect=[False]*5+[True]
        receiver=SimpleNamespace(stop=event,send=Mock())
        bounds={'left':0,'top':0,'width':986,'height':724}
        screen=SimpleNamespace(state=lambda:State.HUNT,source='visual',lines=[],hits=[])
        fake_pag=Mock()
        with patch('mss.mss',return_value=context),patch('app.game_bounds',return_value=bounds), \
             patch('app.emergency',return_value=False),patch('app.check_tesseract'), \
             patch('app.analyze',return_value=screen),patch('app.campo',return_value=(0,0,986,724)), \
             patch.dict('sys.modules',{'pyautogui':fake_pag}):
            app.App.loop(receiver,Controller(),True,True)
        fake_pag.click.assert_not_called()
        fake_pag.keyDown.assert_not_called()
        self.assertTrue(any('PAROU' in str(c) for c in receiver.send.call_args_list))

    def test_paused_loop_skips_capture_and_input_without_closing(self):
        cap=Mock()
        context=Mock();context.__enter__=Mock(return_value=cap);context.__exit__=Mock(return_value=False)
        event=Mock();event.is_set.return_value=False
        event.wait.side_effect=[False]*5+[False,True]
        paused=threading.Event();paused.set()
        receiver=SimpleNamespace(stop=event,paused=paused,send=Mock())
        with patch('mss.mss',return_value=context),patch('app.game_bounds',return_value={'left':0,'top':0,'width':986,'height':724}), \
             patch('app.emergency',return_value=False),patch('app.check_tesseract'):
            app.App.loop(receiver,Controller(),False,False)
        cap.grab.assert_not_called()
        self.assertTrue(any('PAUSADO' in str(c) for c in receiver.send.call_args_list))

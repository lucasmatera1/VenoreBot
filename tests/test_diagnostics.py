import unittest
import tempfile
from pathlib import Path
import numpy as np
import cv2
from diagnostics import process_file,process_field,rgb_from_mss,save_observation
from core import Controller,Screen,Line
from safety import require_execution_allowed,regular_blessings_received
from test_core import temple

ROOT=Path(__file__).resolve().parents[1]

class DiagnosticsTest(unittest.TestCase):
    def test_reference_frames(self):
        expected=[('Campo_20261220_012105_913016.png',12,16,0,'d'),
                  ('Campo_20261220_014117_957416.png',4,30,1,'w')]
        for name,enemies,blue,chests,key in expected:
            with self.subTest(name=name):
                r=process_file(ROOT/'capturas'/name).result()
                self.assertEqual(r['player'],[470,345])
                self.assertEqual(r['counts'].get('enemy',0),enemies)
                self.assertEqual(r['counts'].get('blue',0),blue)
                self.assertEqual(r['counts'].get('chest',0),chests)
                self.assertEqual(r['direction'],key)

    def test_mss_conversion(self):
        self.assertEqual(rgb_from_mss(np.array([[[1,2,3,255]]],dtype=np.uint8)).tolist(),[[[3,2,1]]])
        with self.assertRaises(ValueError): rgb_from_mss(np.zeros((2,2,3),np.uint8))

    def test_unknown_has_no_movement(self):
        r=process_field(np.zeros((724,986,3),np.uint8)).result()
        self.assertIsNone(r['player']); self.assertIsNone(r['direction'])

    def test_png_round_trip_and_stride(self):
        observation=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png')
        wide=np.zeros((800,1200,3),np.uint8)
        wide[:724,:986]=observation.field
        self.assertEqual(observation.result(),process_field(wide[:724,:986]).result())
        with tempfile.TemporaryDirectory(dir=ROOT/'work') as folder:
            saved=save_observation(observation,folder)
            self.assertEqual(observation.result(),process_file(saved).result())

    def test_equipment_message_is_not_five_blessings(self):
        s=temple(); s=Screen([l for l in s.lines if 'regulares' not in l.text])
        c=Controller(); self.assertEqual(c.decide(s).kind,'stop');self.assertFalse(c.protected)

    def test_negative_and_purchase_blessings_rejected(self):
        for text in ['5 bênçãos regulares não recebidas','Comprar 5 bênçãos regulares recebidas','4 bênçãos regulares recebidas']:
            self.assertFalse(regular_blessings_received(Screen([Line(text,.35,.4)])))

    def test_execution_block(self):
        from unittest.mock import patch
        import safety
        with patch.object(safety,'EXECUTION_ALLOWED',False):
            with self.assertRaises(RuntimeError): require_execution_allowed()

    def test_mana_patch_alone_is_not_player(self):
        field=np.zeros((724,986,3),np.uint8)
        field[302:308,443:493]=(60,75,240)
        self.assertIsNone(process_field(field).result()['player'])

    def test_missing_sprite_rejects_player(self):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field.copy()
        field[310:380,429:512]=0
        self.assertIsNone(process_field(field).result()['player'])

    def test_scaled_location_not_only_presence(self):
        source=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field
        for scale in [.67,.8,1.25,1.5,2]:
            with self.subTest(scale=scale):
                field=cv2.resize(source,None,fx=scale,fy=scale,interpolation=cv2.INTER_NEAREST)
                player=process_field(field).result()['player']
                self.assertIsNotNone(player)
                self.assertLess(abs(player[0]/scale-470),4)
                self.assertLess(abs(player[1]/scale-345),4)

    def test_player_with_yellow_glow_never_triggers_false_chest(self):
        field=process_file(ROOT/'capturas/Campo_20261220_012105_913016.png').field.copy()
        # Paint a dark neutral body + bright yellow ring right on top of the player sprite
        field[325:365,450:490]=(55,55,55)
        field[318:325,442:498]=(240,220,40)
        field[365:372,442:498]=(240,220,40)
        r=process_field(field).result()
        self.assertEqual(r['counts'].get('chest',0),0)

    def test_split_mana_bar_still_detects_player(self):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field.copy()
        # Simulate a white cooldown/stack digit splitting the blue mana bar in half
        field[300:310,468:474]=(255,255,255)
        r=process_field(field).result()
        self.assertEqual(r['player'],[470,345])

    def test_paralysis_blue_tint_still_detects_player(self):
        field=process_file(ROOT/'capturas/Campo_20261220_014117_957416.png').field.copy()
        # Simulate the paralysis rune's cool blue tint over mana (70,110,255) and HP (28,189,75)
        mana_mask=(field[:,:,2]>215)&(field[:,:,0]<75)&(field[:,:,1]<90)
        hp_mask=(field[:,:,1]>150)&(field[:,:,0]<20)&(field[:,:,2]<20)
        field[mana_mask]=(70,110,255)
        field[hp_mask]=(28,189,75)
        r=process_field(field).result()
        self.assertEqual(r['player'],[470,345])

    def test_scaled_956x701_preserves_enemies(self):
        # Dedicated 2nd-plane Chrome playfield is 956x701; bilinear resize must not drop enemy HP bars.
        src=process_file(ROOT/'capturas/Campo_20261220_012105_913016.png').field
        scaled=cv2.resize(src,(956,701),interpolation=cv2.INTER_AREA)
        r=process_field(scaled).result()
        self.assertIsNotNone(r['player'])
        self.assertGreaterEqual(r['counts'].get('enemy',0),10)

if __name__=='__main__': unittest.main()

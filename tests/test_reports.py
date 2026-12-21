import unittest
from compare_reports import compare

def report(identity,detected):
    return {'rows':[{'file':'same-name.png','result':{'frame_id':identity,'player':[1,2]},
        'synthetic_scale_checks':[{'scale':1.5,'interpolation':'nearest','player_detected':detected}]}]}

class ReportTests(unittest.TestCase):
    def test_changed_pixels_are_not_comparable(self):
        r=compare(report('old',True),report('new',True))
        self.assertEqual(r['shared_frames'],0)
        self.assertEqual(r['removed_frame_ids'],['old'])

    def test_loss_and_gain_are_directional(self):
        r=compare(report('same',True),report('same',False))
        self.assertEqual(r['rows'][0]['synthetic_losses'],[[1.5,'nearest']])
        self.assertEqual(r['rows'][0]['synthetic_gains'],[])
        self.assertFalse(r['accuracy_claim'])

import unittest
from evaluate_dataset import evaluate

class Observation:
    def __init__(self,identity='same',player=(470,345)):
        self.identity=identity;self.player=player
    def result(self):
        return {'frame_id':self.identity,'player':self.player,'shape':[724,986,3]}

def row(**kwargs):
    return dict({'file':'capturas/test.png','origin':'real-screenshot','player':[470,345]},**kwargs)

class DatasetTests(unittest.TestCase):
    def test_one_frame_repeated_100_times_does_not_pass(self):
        r=evaluate([row()]*100,lambda _:Observation())
        self.assertEqual(r['unique_positive_frames'],1)
        self.assertEqual(r['duplicate_frames_excluded'],99)
        self.assertFalse(r['numerical_target_met'])

    def test_wrong_location_is_failure_even_when_detected(self):
        r=evaluate([row()],lambda _:Observation(player=(550,450)))
        self.assertEqual(r['player_accuracy'],0)

    def test_synthetic_and_missing_annotations_cannot_pass(self):
        r=evaluate([row(origin='synthetic'),{'file':'capturas/test.png','origin':'real-screenshot'}])
        self.assertEqual(len(r['errors']),2)
        self.assertFalse(r['numerical_target_met'])

    def test_false_positive_reported_separately(self):
        r=evaluate([row(player=None)],lambda _:Observation())
        self.assertEqual(r['false_positives'],1)
        self.assertEqual(r['unique_positive_frames'],0)

    def test_conflicting_labels_are_errors(self):
        r=evaluate([row(),row(player=[480,345])],lambda _:Observation())
        self.assertEqual(len(r['errors']),1)

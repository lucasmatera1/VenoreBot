import unittest
from unittest.mock import patch
import numpy as np
from core import Object,choose_move
from route import options,Feedback,ProjectileTracker

class PlanningTests(unittest.TestCase):
    def test_orb_density_cannot_override_contact(self):
        objects=[Object('enemy',1,0)]+[Object('blue',3,0)]*1000
        key,scores=choose_move(objects)
        self.assertNotEqual(key,'d');self.assertNotIn('d',scores)

    def test_reward_density_cannot_override_danger(self):
        objects=[Object('danger',1,0)]+[Object('chest',3,0)]*1000
        key,scores=choose_move(objects)
        self.assertEqual(key,'a');self.assertNotIn('d',scores)

    def test_route_cannot_restore_rejected_danger(self):
        objects=[Object('danger',1,0)]+[Object('chest',1,0)]*1000
        field=np.zeros((724,986,3),np.uint8)
        with patch('route.obstacles',return_value=np.zeros((724,986),bool)):
            key,scores,_=options(field,[('player',470,345)],objects)
        self.assertEqual(key,'a');self.assertNotIn('d',scores)

    def test_surrounded_has_a_decision_when_escape_is_imperfect(self):
        objects=[Object('enemy',x,y) for x,y in [(1,0),(-1,0),(0,1),(0,-1)]]
        self.assertIn(choose_move(objects)[0],'wasd')

    def test_feedback_requires_command_and_blocks_repeated_stall(self):
        field=np.zeros((724,986,3),np.uint8);feedback=Feedback()
        for _ in range(5):feedback.observe(field)
        self.assertEqual(feedback.blocked,{})
        for _ in range(3):feedback.issued('d',field);feedback.observe(field)
        self.assertIn('d',feedback.blocked)

    def test_green_preferred_at_equal_distance(self):
        self.assertEqual(choose_move([Object('green',3,0),Object('blue',-3,0)])[0],'d')

    def test_safe_perimeter_orbs_preferred_over_monster_guarded_cluster(self):
        # 5 blue orbs guarded by monsters on the right vs 2 safe blue orbs on the left
        guarded=[Object('enemy',4,0),Object('enemy',4.5,0.5)]+[Object('blue',4.2,0.1)]*5
        safe=[Object('blue',-3.5,0),Object('blue',-4.0,0.2)]
        key,_=choose_move(guarded+safe)
        self.assertEqual(key,'a')

    def test_high_monster_pressure_scales_down_orb_pull(self):
        # Crowd of monsters closing in from the right + orbs on the right -> kiting left dominates
        crowd=[Object('enemy',2.6,y) for y in (-1.2,-0.6,0,0.6,1.2)]+[Object('blue',2.5,0)]*15
        key,_=choose_move(crowd)
        self.assertEqual(key,'a')

    def test_chest_beats_fifty_blue_orbs_on_opposite_side(self):
        objects=[Object('chest',-5,0)]+[Object('blue',3,0)]*50
        key,_=choose_move(objects)
        self.assertEqual(key,'a')

    def test_nearest_chest_wins_over_far_opposite_chest_and_blocked_main_axis(self):
        # Chest bottom-left (-1, 5) with 's' blocked + 50 blue orbs on the right -> must go 'a' around obstacle
        objects=[Object('chest',-1,5),Object('chest',9,0)]+[Object('blue',3,0)]*50
        key,_=choose_move(objects,blocked=('s',))
        self.assertEqual(key,'a')

    def test_far_edge_chest_indicator_still_pulls_decisively(self):
        objects=[Object('chest',-13,0)]+[Object('blue',3,0)]*30
        key,_=choose_move(objects)
        self.assertEqual(key,'a')

    def test_nearby_orbs_beat_distant_opposite_cluster(self):
        # 2 orbs right next to player on the right vs 5 distant orbs far on the left -> sweep nearby first
        nearby=[Object('blue',1.4,0),Object('blue',1.8,0.2)]
        distant=[Object('blue',-7.5,y) for y in (-1.0,-0.5,0,0.5,1.0)]
        key,_=choose_move(nearby+distant)
        self.assertEqual(key,'d')

    def test_red_orb_preferred_over_green_and_blue_at_equal_distance(self):
        objects=[Object('red',3,0),Object('green',-3,0),Object('blue',0,3)]
        key,_=choose_move(objects)
        self.assertEqual(key,'d')

    def test_boss_sqm_escape_exits_from_inside_aoe_block(self):
        # Player at (0,0) inside 4x4 danger SQM block x in [-1..2], y in [-1..2] -> must head 'w' or 'a' (closest exit)
        sqms=[Object('danger',float(x),float(y)) for x in range(-1,3) for y in range(-1,3)]
        key,_=choose_move(sqms)
        self.assertIn(key,('w','a'))

    def test_incoming_projectile_triggers_sidestep_dodge(self):
        # Projectile approaching from left (-1.5, 0) + orb straight right -> must NOT step into (-1,0)
        objects=[Object('danger',-1.5,0),Object('blue',-3,0)]
        key,scores=choose_move(objects)
        self.assertNotEqual(key,'a')
        self.assertNotIn('a',scores)

    def test_eight_way_diagonal_movement_and_axis_blocking(self):
        # Top-right chest at (4, -4) -> 8-way picks 'wd'
        key,_=choose_move([Object('chest',4,-4)],allow_diagonals=True)
        self.assertEqual(key,'wd')
        # Blocking 'w' must also block 'wd' and 'wa'
        key2,scores2=choose_move([Object('chest',4,-4)],blocked=('w',),allow_diagonals=True)
        self.assertNotIn('wd',scores2)
        self.assertNotIn('wa',scores2)
        self.assertEqual(key2,'d')

    def test_projectile_tracker_projects_flight_path_for_perpendicular_dodge(self):
        tracker=ProjectileTracker()
        # Frame 1: spear at (-4.0, 0.0)
        tracker.augment([Object('danger',-4.0,0.0)],now=1.0)
        # Frame 2: spear moved fast right to (-2.6, 0.0) heading straight at player (0, 0)
        aug=tracker.augment([Object('danger',-2.6,0.0),Object('blue',3.0,0.0)],now=1.2)
        projected=[o for o in aug if o.kind=='danger' and o.x>-2.0]
        self.assertTrue(len(projected)>=1)
        # With projected danger right in front of player along x-axis, bot sidesteps vertically (w/s/wd/sd)
        key,_=choose_move(aug,allow_diagonals=True)
        self.assertIn(key[0],('w','s'))

    def test_chest_pursued_despite_flanking_monster_at_three_tiles(self):
        # Chest/Pirate Bag left at (-4, 0) with 1 monster flanking at (-3.2, 1.8) -> commit toward chest!
        objects=[Object('chest',-4.0,0.0),Object('enemy',-3.2,1.8)]
        key,_=choose_move(objects,allow_diagonals=True)
        self.assertIn('a',key)

    def test_dense_xp_orbs_swept_despite_distant_monster_at_four_tiles(self):
        # 12 XP orbs right at (2.4, 0) with 1 distant monster at (4.2, 0.5) -> sweep right, do not flee!
        objects=[Object('blue',2.4+i*0.1,(i%3-1)*0.4) for i in range(12)]+[Object('enemy',4.2,0.5)]
        key,_=choose_move(objects,allow_diagonals=True)
        self.assertIn('d',key)

    def test_choose_dash_triggers_only_when_trapped_in_danger_and_aims_six_tiles_out(self):
        from route import choose_dash, obstacles
        open_field=np.full((724,986,3),(90,130,60),dtype=np.uint8)
        marks=[('player',493,362)]
        # Massive 4x4 Boss SQM cone centered on player -> walking 1 step still leaves player in danger!
        trapped=[Object('danger',dx,dy) for dx in (-1,0,1,2) for dy in (-1,0,1,2)]
        target=choose_dash(open_field,marks,trapped,key='a',dash_tiles=6.0)
        self.assertIsNotNone(target)
        # Landing spot must be roughly 6 tiles (~394px) away and clearly West/North-West outside the cone
        dist_tiles=((target[0]-493)**2+(target[1]-362)**2)**0.5/(986/15.0)
        self.assertGreaterEqual(dist_tiles,4.8)
        self.assertLess(target[0],493)
        # Single distant danger (walking 1 step already escapes) -> must NOT waste 8s Space cooldown!
        easy=[Object('danger',2.2,0.0)]
        self.assertIsNone(choose_dash(open_field,marks,easy,key='a',dash_tiles=6.0))
        # Gray stone floor (Calassa), white snow floor & pebbled cave floor (Dragon Lair) must NOT block movement!
        gray_floor=np.full((724,986,3),(110,112,115),dtype=np.uint8)
        snow_floor=np.full((724,986,3),(232,240,245),dtype=np.uint8)
        pebble_floor=np.full((724,986,3),(145,130,112),dtype=np.uint8)
        pebble_floor[::6,::6]=(218,204,182)
        pebble_floor[3::6,3::6]=(20,18,16)
        self.assertLess(float(obstacles(gray_floor).mean()),0.05)
        self.assertLess(float(obstacles(snow_floor).mean()),0.05)
        self.assertLess(float(obstacles(pebble_floor).mean()),0.05)

"""Проверки геометрии, анимаций, качества и времени жизни эффектов."""

import unittest
from math import pi
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from panda3d.core import (
    ClockObject, NodePath, Point3, load_prc_file_data, unload_prc_file,
)

from main import ObstacleRun
from src import settings
from src.character import Motion, Traveller
from src.effects import Effect, Effects, PARTICLE_QUALITY
from src.environment import island_foundation, route_palette
from src.platforms import DECK_DEPTH
from src.preferences import Quality
from src.screens import Screen


class SceneGeometryTests(unittest.TestCase):
    def test_islands_repeat_seed_and_differ_with_another_seed(self):
        root = NodePath("island-seed")
        self.addCleanup(root.remove_node)

        def vertices(seed):
            rng = Random(seed)
            mesh = island_foundation(root, 6, 5, route_palette(0), rng)
            return (mesh.node().get_geom(0).get_vertex_data().get_array(0)
                    .get_handle().get_data())

        self.assertEqual(vertices(15), vertices(15))
        self.assertNotEqual(vertices(15), vertices(16))
        self.assertEqual(len({route_palette(i) for i in range(47)}), 4)

    def test_six_character_states_and_separate_model_transform(self):
        root = NodePath("player-collision")
        self.addCleanup(root.remove_node)
        traveller = Traveller(root)
        pivots = [(traveller.torso, .59), (traveller.head, .46)]
        pivots.extend((elbow, -.172) for _, elbow in traveller.arms)
        pivots.extend((knee, -.231) for _, knee in traveller.legs)
        for expected, distance, grounded, speed, landed, win in (
            (Motion.IDLE, 0, True, 0, False, False),
            (Motion.RUN, .12, True, 0, False, False),
            (Motion.JUMP, .12, False, 7, False, False),
            (Motion.FALL, .12, False, -4, False, False),
            (Motion.LAND, .03, True, 0, True, False),
            (Motion.VICTORY, 0, True, 0, False, True),
        ):
            traveller.update(.035, distance, grounded, speed, landed, -33,
                             win=win)
            self.assertIs(traveller.state, expected)
            self.assertEqual(root.get_pos(), Point3())
            self.assertEqual(root.get_h(), 0)
            for joint, height in pivots:
                self.assertAlmostEqual(joint.get_z(), height, places=5)
        self.assertNotEqual(traveller.root.get_h(), 0)
        traveller.reset()
        self.assertIs(traveller.state, Motion.IDLE)
        self.assertEqual(traveller.root.get_h(), 0)

    def test_effects_share_one_node_expire_and_obey_all_caps(self):
        root = NodePath("effects-test")
        self.addCleanup(root.remove_node)
        camera = root.attach_new_node("camera")
        effects = Effects(root)
        for quality, (cap, _) in PARTICLE_QUALITY.items():
            with self.subTest(quality=quality):
                effects.set_quality(quality)
                for _ in range(24):
                    effects.emit(Effect.WIN, Point3())
                self.assertEqual(len(effects.particles), cap)
                effects.update(.15, camera)
                self.assertEqual(effects.geometry.get_num_geoms(), 1)
                self.assertEqual(root.get_num_children(), 2)
                effects.update(2, camera)
                self.assertEqual(effects.geometry.get_num_geoms(), 0)
                self.assertFalse(effects.particles)

    def test_running_phase_and_foot_plant_follow_ground_distance(self):
        root = NodePath("stride-test")
        self.addCleanup(root.remove_node)
        traveller = Traveller(root)
        dt = 1 / 120
        for speed in (3.0, settings.MOVE_SPEED,
                      settings.MOVE_SPEED * settings.BOOST_FACTOR):
            with self.subTest(speed=speed):
                traveller.reset()
                root.set_y(0)
                planted = None
                checked = 0
                for step in range(120):
                    root.set_y((step + 1) * speed * dt)
                    traveller.update(dt, speed * dt, True, 0, False, 0, win=False)
                    phase = (traveller.stride / (2 * pi)) % 1
                    if step > 24 and .04 < phase < .24:
                        position = traveller.feet[0].get_pos(root.get_parent())
                        if planted is not None:
                            self.assertAlmostEqual(position.y, planted, delta=.025)
                            checked += 1
                        planted = position.y
                    else:
                        planted = None
                self.assertGreater(checked, 5)
                self.assertAlmostEqual(traveller.stride, speed * pi / settings.STEP_LENGTH)
                before = traveller.stride
                traveller.update(dt, speed * dt, False, 6, False, 0, win=False)
                self.assertEqual(traveller.stride, before)


class ArtGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name)
        page = load_prc_file_data("art-test", "load-display p3tinydisplay")
        cls.addClassCleanup(unload_prc_file, page)
        cls.game = ObstacleRun(
            window_type="offscreen", record_path=path / "records.json",
            preferences_path=path / "settings.json",
        )
        cls.addClassCleanup(cls.game.destroy)
        cls.game.task_mgr.remove("igLoop")
        cls.game.clock.set_mode(ClockObject.M_non_real_time)
        cls.game.clock.set_dt(1 / 60)

    def setUp(self):
        self.game.app.play()

    def frames(self, count):
        for _ in range(count):
            self.game.task_mgr.step()

    def test_all_47_decks_remain_at_their_physical_surface(self):
        platforms = self.game.level.platforms
        self.assertEqual(len(platforms), 47)
        for platform, (x, y, w, length, z) in zip(platforms, self.game.level.course.platforms):
            box = platform.home_bounds
            self.assertEqual(box.minimum, (x - w / 2, y - length / 2,
                                           z - DECK_DEPTH))
            self.assertEqual(box.maximum, (x + w / 2, y + length / 2, z))
            lower, upper = platform.deck.get_tight_bounds(platform.root)
            for measured, expected in zip(lower, (-w / 2, -length / 2,
                                                   -DECK_DEPTH)):
                self.assertAlmostEqual(measured, expected, places=5)
            for measured, expected in zip(upper, (w / 2, length / 2, 0)):
                self.assertAlmostEqual(measured, expected, places=5)

    def test_quality_ranges_and_contact_shadow_fallback(self):
        game = self.game
        display = game.app.display
        display.apply_quality(Quality.LOW)
        self.frames(2)
        groups = game.level.environment.groups
        sparse = sum(not node.is_hidden() for node, _, _ in groups)
        self.assertFalse(game.lighting.sun.is_shadow_caster())
        self.assertFalse(game.lighting.contact.is_hidden())
        self.assertEqual(game.effects.limit, PARTICLE_QUALITY[Quality.LOW][0])
        before = game.camLens.get_far()
        display.apply_quality(Quality.HIGH)
        self.frames(2)
        rich = sum(not node.is_hidden() for node, _, _ in groups)
        self.assertGreater(rich, sparse)
        self.assertGreater(game.camLens.get_far(), before)
        self.assertEqual(game.effects.limit, PARTICLE_QUALITY[Quality.HIGH][0])
        gsg = game.win.get_gsg()
        if not gsg.get_supports_basic_shaders():
            self.assertFalse(game.lighting.sun.is_shadow_caster())
            self.assertFalse(game.lighting.contact.is_hidden())

    def test_pause_freezes_visuals_and_restart_clears_effects(self):
        game = self.game
        game.effects.emit(Effect.CHECKPOINT, game.player.position)
        self.frames(2)
        travellers_age = game.player.traveller.age
        scenery_time = game.level.environment.time
        ages = [particle.age for particle in game.effects.particles]
        game.messenger.send("escape")
        self.assertIs(game.app.current, Screen.PAUSE)
        self.frames(50)
        self.assertEqual(game.player.traveller.age, travellers_age)
        self.assertEqual(game.level.environment.time, scenery_time)
        self.assertEqual([p.age for p in game.effects.particles], ages)
        game.messenger.send("escape")
        self.frames(1)
        self.assertGreater(game.player.traveller.age, travellers_age)
        game.app.play()
        self.assertFalse(game.effects.particles)
        self.assertEqual(game.level.environment.time, 0)

    def test_finish_celebration_holds_time_and_records_once(self):
        game = self.game
        gate = game.level.finish
        x, y, z = gate.platform.origin
        game.player.respawn((x, y + gate.OFFSET, z), gate.platform)
        game.progress.started = True
        before = game.records.completions
        self.frames(2)
        self.assertIs(game.app.current, Screen.CELEBRATION)
        self.assertIsNone(game.menus.page)
        self.assertEqual(game.store.load().records[game.level.course.record_key].completions, before + 1)
        elapsed = game.progress.elapsed
        self.frames(13)
        self.assertEqual(game.progress.elapsed, elapsed)
        self.assertIs(game.player.traveller.state, Motion.VICTORY)
        self.assertGreater(len(game.effects.particles), 0)
        self.frames(int(settings.VICTORY_ANIMATION_TIME * 60) + 2)
        self.assertIs(game.app.current, Screen.VICTORY)
        self.assertFalse(game.effects.particles)
        self.assertEqual(game.store.load().records[game.level.course.record_key].completions, before + 1)

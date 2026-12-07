"""Проверки игрового цикла Panda3D с управляемой частотой кадров."""

import unittest
from math import ceil, isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject

from main import ObstacleRun
from src import settings
from src.physics import PLAYER_BOUNDS, Box


class StageTwoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name) / "records.json"
        cls.game = ObstacleRun(
            window_type="none", record_path=path,
            preferences_path=path.with_name("settings.json"),
        )
        cls.addClassCleanup(cls.game.destroy)
        cls.game.clock.set_mode(ClockObject.M_non_real_time)

    def setUp(self):
        self.keys = set()
        self.fps = 60
        self.game.clock.set_dt(1 / self.fps)
        self.game.app.play()

    def restart_with_key(self):
        self.game.messenger.send("r")
        self.game.app.accept_confirmation()
        self.keys.clear()

    def frame(self, keys="", *, jump=False):
        keys = set(keys)
        for key in self.keys - keys:
            self.game.messenger.send(f"{key}-up")
        for key in keys - self.keys:
            self.game.messenger.send(key)
        self.keys = keys
        if jump:
            self.game.messenger.send("space")
        self.game.task_mgr.step()

    def wait(self, seconds):
        for _ in range(ceil(seconds * self.fps)):
            self.frame()

    def stand_on(self, index, *, x=None, y=None):
        platform = self.game.level.platforms[index]
        bounds = platform.bounds
        mid_x = (bounds.minimum[0] + bounds.maximum[0]) / 2
        mid_y = (bounds.minimum[1] + bounds.maximum[1]) / 2
        position = (
            mid_x if x is None else x, mid_y if y is None else y,
            bounds.maximum[2],
        )
        self.game.player.respawn(position, platform)
        return platform

    def begin(self):
        self.frame("w")
        self.frame()

    def test_idle_jump_and_start_respawn(self):
        self.wait(0.25)
        self.assertEqual(self.game.progress.elapsed, 0)
        self.assertTrue(all(p.offset == 0 for p in
                            self.game.level.dynamic_platforms))
        self.frame(jump=True)
        speed = self.game.player.vertical_speed
        self.assertGreater(self.game.player.position.z, 0)
        self.frame(jump=True)
        self.assertLess(self.game.player.vertical_speed, speed)
        for _ in range(self.fps * 2):
            self.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assert_position(settings.SPAWN_POSITION)

    def test_moving_platforms_carry_and_detach(self):
        for fps in (30, 60, 144):
            for index in settings.PLATFORM_MOTIONS:
                with self.subTest(fps=fps, platform=index):
                    self.fps = fps
                    self.game.clock.set_dt(1 / fps)
                    self.restart_with_key()
                    self.begin()
                    platform = self.stand_on(index)
                    minimum, maximum = float("inf"), -float("inf")
                    for _ in range(ceil(platform.period * fps)):
                        self.frame()
                        axis = platform.motion_axis
                        self.assertIs(self.game.player.support, platform)
                        self.assertAlmostEqual(
                            self.game.player.position[axis],
                            platform.origin[axis] + platform.offset,
                            delta=2e-5,
                        )
                        minimum = min(minimum, platform.offset)
                        maximum = max(maximum, platform.offset)
                    self.assertLess(minimum, -platform.amplitude * 0.99)
                    self.assertGreater(maximum, platform.amplitude * 0.99)
                    self.frame(jump=True)
                    self.assertIsNone(self.game.player.support)
                    self.assertGreater(self.game.player.vertical_speed, 0)

    def test_moving_platform_pushes_from_side(self):
        self.begin()
        platform = self.game.level.platforms[6]
        bounds = platform.bounds
        x = bounds.maximum[0] + settings.PLAYER_RADIUS + 0.006
        self.game.player.respawn((x, 32.0, bounds.maximum[2] - 0.18), platform)
        self.game.player.support = None
        self.frame()
        self.assertGreater(self.game.player.position.x, x)
        body = self.game.player.bounds
        self.assertFalse(body.overlaps(platform.bounds, 1e-8))
        self.assertEqual(self.game.progress.hits, 0)

    def test_falling_platform_warning_release_and_recovery(self):
        self.begin()
        platform = self.stand_on(10)
        base_color = platform.deck.get_color()
        self.frame()
        self.assertEqual(platform.state, "warning")
        self.assertNotEqual(platform.deck.get_color(), base_color)
        self.wait(1.0)
        self.assertEqual(platform.state, "warning")
        self.assertEqual(platform.offset, 0.0)
        self.wait(0.4)
        self.assertEqual(platform.state, "falling")
        self.assertIs(self.game.player.support, platform)
        self.assertAlmostEqual(self.game.player.position.z,
                               platform.bounds.maximum[2], places=5)
        self.wait(1.0)
        self.assertIsNone(platform.bounds)
        self.assertTrue(platform.root.is_hidden())
        self.assertIsNone(self.game.player.support)
        self.wait(settings.PLATFORM_RECOVERY + 0.6)
        self.assertEqual(self.game.progress.falls, 1)
        self.assertEqual(platform.bounds, platform.home_bounds)
        self.assertFalse(platform.root.is_hidden())
        self.assertEqual(platform.state, "ready")

    def test_checkpoint_activation_hazards_and_respawn(self):
        self.begin()
        first, second = self.game.level.checkpoints[:2]
        before = first.lights[0].get_color()
        self.stand_on(5)
        self.frame()
        self.assertEqual(self.game.progress.checkpoints, {0})
        self.assertNotEqual(first.lights[0].get_color(), before)
        self.wait(settings.CHECKPOINT_NOTICE_TIME + 0.1)
        self.assertEqual(self.game.progress.notice_remaining, 0)

        elapsed = self.game.progress.elapsed
        self.stand_on(7)
        self.frame()
        self.assertEqual(self.game.progress.hits, 1)
        self.assertIs(self.game.player.support, first.platform)
        self.assertGreater(self.game.progress.elapsed, elapsed)
        self.assert_position(first.spawn)

        self.stand_on(9)
        self.frame()
        self.assertEqual(self.game.progress.checkpoints, {0, 1})
        self.stand_on(5)
        self.frame()
        self.assertEqual(self.game.progress.last_checkpoint, 1)
        pendulum = self.game.level.pendulums[0]
        bob = pendulum.weight.get_pos()
        self.stand_on(12, x=pendulum.platform.origin[0] + bob.x)
        self.frame()
        self.assertEqual(self.game.progress.hits, 2)
        self.assert_position(second.spawn)
        self.frame("a")
        for _ in range(self.fps * 2):
            self.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assert_position(second.spawn)

    def test_hazards_follow_visible_geometry(self):
        beam = self.game.level.beams[0]
        pendulum = self.game.level.pendulums[0]
        x, y, top = beam.platform.origin
        near_x = PLAYER_BOUNDS.translated((x + 1.8, y, top))
        near_y = PLAYER_BOUNDS.translated((x, y + 1.8, top))
        self.assertTrue(beam.hits(near_x))
        self.assertFalse(beam.hits(near_y))
        beam.update(90 / settings.BEAM_SPEED)
        self.assertFalse(beam.hits(near_x))
        self.assertTrue(beam.hits(near_y))
        self.assertFalse(beam.hits(near_y.translated((0, 0, 0.78))))

        x, y, z = pendulum.platform.origin
        pendulum.update(settings.PENDULUM_PERIOD / 4)
        moved = pendulum.weight.get_pos()
        at_weight = Box((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1)).translated(
            (x + moved.x, y + moved.y, z + moved.z),
        )
        self.assertTrue(pendulum.hits(at_weight))
        pendulum.reset()
        self.assertFalse(pendulum.hits(at_weight))

    def test_finish_and_full_restart(self):
        self.begin()
        for index in (5, 9, 10):
            self.stand_on(index)
            self.frame()
        self.stand_on(7)
        self.frame()
        for _ in range(self.fps * 2):
            self.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assertEqual(self.game.progress.hits, 1)
        gate = self.game.level.finish
        y = gate.platform.origin[1] + gate.OFFSET - 0.75
        self.stand_on(len(self.game.level.platforms) - 1, y=y)
        self.frame()
        self.assertFalse(self.game.progress.finished)
        for _ in range(30):
            self.frame("w")
            if self.game.progress.finished:
                break
        self.assertTrue(self.game.progress.finished)
        timer = self.game.progress.elapsed
        position = self.game.player.position
        self.frame("w", jump=True)
        for _ in range(ceil(0.2 * self.fps)):
            self.frame("w")
        self.assertEqual(self.game.progress.elapsed, timer)
        self.assertEqual(self.game.player.position, position)

        self.game.messenger.send("r")
        progress = self.game.progress
        totals = progress.elapsed, progress.falls, progress.hits
        self.assertEqual(totals, (0, 0, 0))
        self.assertFalse(progress.started or progress.finished)
        self.assertFalse(progress.checkpoints)
        self.assertIsNone(progress.last_checkpoint)
        self.assert_position(settings.SPAWN_POSITION)
        for platform in self.game.level.dynamic_platforms:
            self.assertEqual(platform.bounds, platform.home_bounds)
            self.assertEqual(platform.offset, 0.0)
        self.assertEqual(self.game.level.platforms[10].state, "ready")
        self.assertEqual(self.game.level.beams[0].angle, 0)
        self.assertEqual(self.game.level.pendulums[0].elapsed, 0)

    def test_opening_section_at_three_frame_rates(self):
        for fps in (30, 60, 144):
            with self.subTest(fps=fps):
                self.setUp()
                self.fps = fps
                self.game.clock.set_dt(1 / fps)
                self.play_opening()
                self.assertEqual(self.game.progress.checkpoints, {0, 1, 2})
                self.assertIs(self.game.player.support,
                              self.game.level.platforms[14])

    def play_opening(self):
        """Проходит первые 15 площадок событиями WASD и Space."""
        level = self.game.level
        for index, (x, y) in enumerate((
            (0.40, 6.65), (1.05, 11.70), (0.85, 16.75),
            (-1.35, 21.95), (-1.30, 27.15), (0.65, 32.00),
        ), start=1):
            self.walk_x(x)
            self.jump_to(index, y)

        # Обходим балку по правому краю широкой площадки.
        self.walk_x(1.0)
        self.jump_to(7, 34.88)
        self.walk_x(2.90)
        self.until(lambda: self.game.player.position.y >= 39.98, "w")
        self.walk_x(1.25)
        self.jump_to(8, 43.20)
        self.walk_x(0.55)
        self.jump_to(9, 48.80)

        self.walk_x(-0.2)
        self.jump_to(10, 54.45)
        self.walk_x(-0.65)
        self.jump_to(11, 59.65)
        self.jump_to(12, 63.26)
        self.until(lambda: self.game.player.position.y >= 64.25, "w")
        pendulum = level.pendulums[0]
        self.until(lambda: 0.36 <= pendulum.elapsed <= 0.47, "", seconds=4)
        self.until(lambda: self.game.player.position.y >= 66.0, "w")

        self.walk_x(0.25)
        self.jump_to(13, 70.90)
        self.jump_to(14, 76.50)

    def until(self, condition, keys, seconds=2):
        for _ in range(ceil(seconds * self.fps)):
            if condition():
                return
            self.frame(keys)
            self.assert_route_safe()
        self.fail(f"Route stopped at {self.game.player.position}")

    def walk_x(self, target):
        key = "d" if self.game.player.position.x < target else "a"
        direction = 1 if key == "d" else -1
        tolerance = settings.MOVE_SPEED / self.fps * 0.51
        self.until(
            lambda: (target - self.game.player.position.x) * direction
            <= tolerance,
            key,
        )

    def jump_to(self, index, target_y):
        player = self.game.player
        platforms = self.game.level.platforms
        previous = platforms[index - 1]
        self.assertIs(player.support, previous)
        self.until(lambda: player.position.y >= previous.bounds.maximum[1]
                   - 0.38, "w")
        self.frame("w", jump=True)
        for _ in range(self.fps):
            if player.grounded:
                break
            self.frame("w" if player.position.y < target_y else "")
        self.assertIs(player.support, platforms[index], f"Platform {index}")
        self.assert_route_safe()

    def assert_route_safe(self):
        progress = self.game.progress
        self.assertEqual((progress.falls, progress.hits), (0, 0))

    def assert_position(self, expected):
        self.assertTrue(all(isclose(actual, target, abs_tol=1e-5)
                            for actual, target in
                            zip(self.game.player.position, expected)))

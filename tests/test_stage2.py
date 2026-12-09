"""Проверки игрового цикла Panda3D с управляемой частотой кадров."""

import unittest
from math import ceil, isclose, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from panda3d.core import ClockObject

from main import ObstacleRun
from src import settings
from src.camera import CameraMode
from src.effects import Effect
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
        self.fixed_forward = True
        self.fps = 60
        self.game.clock.set_dt(1 / self.fps)
        self.game.app.play()

    def restart_with_key(self):
        self.game.messenger.send("r")
        self.game.app.accept_confirmation()
        self.keys.clear()

    def frame(self, keys="", *, jump=False):
        rig = self.game.camera_rig
        if getattr(self, "fixed_forward", False) and rig.mode is CameraMode.FOLLOW:
            # Сценарии физики 1-1 используют мировой курс для старых координат.
            rig.node.set_h(0)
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
        self.wait(settings.DEATH_TRANSITION_TIME)
        self.assert_position(settings.SPAWN_POSITION)

    def test_moving_platforms_carry_and_detach(self):
        for fps in (30, 60, 144):
            for index in self.game.level.course.moving:
                with self.subTest(fps=fps, platform=index):
                    self.fps = fps
                    self.game.clock.set_dt(1 / fps)
                    self.restart_with_key()
                    self.begin()
                    platform = self.stand_on(index)
                    self.frame()
                    heading = self.game.player.heading
                    route_heading = self.game.camera_rig.route_heading
                    minimum, maximum = float("inf"), -float("inf")
                    for _ in range(ceil(platform.period * fps)):
                        self.frame()
                        self.assertEqual(self.game.player.heading, heading)
                        self.assertEqual(self.game.camera_rig.route_heading, route_heading)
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
        platform = self.game.level.platforms[17]
        bounds = platform.bounds
        x = bounds.maximum[0] + settings.PLAYER_RADIUS + 0.006
        self.game.player.respawn(
            (x, platform.origin[1], bounds.maximum[2] - 0.18), platform,
        )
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
        self.wait(settings.DEATH_TRANSITION_TIME)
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
        self.wait(settings.DEATH_TRANSITION_TIME)
        self.assert_position(second.spawn)
        self.frame("a")
        for _ in range(self.fps * 2):
            self.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.wait(settings.DEATH_TRANSITION_TIME)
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
        self.wait(settings.DEATH_TRANSITION_TIME)
        for _ in range(self.fps * 2):
            self.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assertEqual(self.game.progress.hits, 1)
        self.wait(settings.DEATH_TRANSITION_TIME)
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

    def test_locked_death_pauses_resumes_and_cancels(self):
        game = self.game
        observer = patch.object(game.effects, "emit", wraps=game.effects.emit)
        emit = observer.start()
        self.addCleanup(observer.stop)
        self.begin()
        self.stand_on(5)
        self.frame()
        checkpoint = game.level.checkpoints[0]
        self.stand_on(7)
        self.frame()
        origin = game.player.position
        time = game.progress.elapsed
        self.frame("w", jump=True)
        self.assertEqual(game.player.position, origin)
        self.assertFalse(game.pressed_keys or game.jump_requested)
        self.assertEqual(game.progress.hits, 1)
        self.assertGreater(game.progress.elapsed, time)

        for _ in range(3):
            game._cycle_camera()
        game.app.escape()
        paused = game.death.elapsed, game.progress.elapsed
        self.wait(1)
        self.assertEqual((game.death.elapsed, game.progress.elapsed), paused)
        game.app.back()
        self.wait(settings.DEATH_VANISH_TIME + .03)
        self.assert_position(checkpoint.spawn)
        self.assertIsNotNone(game.death)
        self.frame("w", jump=True)
        self.assert_position(checkpoint.spawn)
        self.wait(settings.DEATH_TRANSITION_TIME - settings.DEATH_VANISH_TIME)
        self.assertIsNone(game.death)
        self.assertEqual(game.progress.hits, 1)
        codes = [call.args[0] for call in emit.call_args_list]
        self.assertEqual(codes.count(Effect.VANISH), 1)
        self.assertEqual(codes.count(Effect.RESPAWN), 1)
        game._cycle_camera()
        self.frame("w")
        self.assertGreater(game.player.position.y, checkpoint.spawn[1])

        self.stand_on(7)
        self.frame()
        self.assertIsNotNone(game.death)
        self.restart_with_key()
        self.wait(1)
        self.assertIsNone(game.death)
        self.assertEqual((game.progress.falls, game.progress.hits), (0, 0))
        self.assert_position(settings.SPAWN_POSITION)

    def test_distances_prevent_skipping_required_platforms(self):
        game = self.game
        for start, finish in ((5, 7), (7, 9), (28, 30), (29, 31)):
            for boost in (False, True):
                with self.subTest(start=start, finish=finish, boost=boost):
                    game.level.reset()
                    source = game.level.platforms[start]
                    target = game.level.platforms[finish]
                    if start == 29:
                        source._move_to(source.amplitude)
                        source.delta = 0.0
                    if finish == 30:
                        target._move_to(-target.amplitude)
                        target.delta = 0.0
                    # Прыжок с выступа у края и в самом выгодном положении.
                    y = source.bounds.maximum[1] + settings.PLAYER_RADIUS - .04
                    game.player.respawn((0, y, source.bounds.maximum[2]), source)
                    game.player.boost_remaining = settings.BOOST_DURATION if boost else 0
                    for step in range(250):
                        game.player.step(1 / 120, (0, 1), step == 0,
                                         (source, target))
                        self.assertIsNot(game.player.support, target)
                    self.assertLess(game.player.position.z, settings.FALL_LIMIT)

    def play_opening(self):
        """Проходит первые 15 площадок событиями WASD и Space."""
        level = self.game.level
        for index, (x, y) in enumerate((
            (0.40, 6.65), (1.05, 11.70), (0.85, 16.75),
            (-1.35, 21.95), (-.55, 27.55),
        ), start=1):
            self.walk_x(x)
            self.jump_to(index, y)

        self.dock_jump(6, -.65, board=True)
        # Обходим балку по правому краю широкой площадки.
        self.dock_jump(7, 1.0, leave=True, target_y=44.88)
        self.walk_x(2.90)
        self.until(lambda: self.game.player.position.y >= 49.98, "w")
        self.dock_jump(8, 1.25, board=True, target_y=53.20)
        self.dock_jump(9, 0.55, leave=True, target_y=57.25)

        self.walk_x(-0.2)
        self.jump_to(10, 64.45)
        self.walk_x(-0.65)
        self.jump_to(11, 69.65)
        self.jump_to(12, 73.26)
        self.until(lambda: self.game.player.position.y >= 74.25, "w")
        pendulum = level.pendulums[0]
        self.until(lambda: .106 <= pendulum.elapsed / pendulum.period <= .138, "", seconds=4)
        self.until(lambda: self.game.player.position.y >= 76.0, "w")

        self.walk_x(0.25)
        self.jump_to(13, 80.90)
        self.jump_to(14, 86.50)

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
        previous = self.game.level.platforms[index - 1]
        self.assertIs(player.support, previous)
        self.until(lambda: player.position.y >= previous.bounds.maximum[1]
                   - 0.38, "w")
        self.fly_to(index, target_y)

    def dock_jump(self, index, x, *, board=False, leave=False, target_y=None):
        player = self.game.player
        route = self.game.level.platforms
        previous, destination = route[index - 1:index + 1]
        self.assertIs(player.support, previous)
        self.walk_x(x)
        self.until(lambda: player.position.y >= previous.bounds.maximum[1]
                   - .38, "w")

        landing_y = target_y

        def ready():
            nonlocal landing_y
            if (leave and previous.motion_axis == 1
                    and previous.offset < previous.amplitude * .60):
                return False
            target_z = (destination.origin[2] - destination.amplitude
                        if board and destination.motion_axis == 2
                        else destination.origin[2])
            speed, gravity = settings.JUMP_SPEED, settings.GRAVITY
            discriminant = speed ** 2 + 2 * gravity * (player.position.z - target_z)
            if discriminant <= 0:
                return False
            flight = (speed + sqrt(discriminant)) / gravity
            if board:
                t = destination.elapsed + flight
                offset = destination.offset_at(t)
                if destination.motion_axis == 2:
                    return (offset < -.93 * destination.amplitude
                            and destination.offset_at(t - .10)
                            < -.84 * destination.amplitude)
                landing_y = (destination.origin[1] + offset
                             - destination.size[1] / 2 + .76)
            return (landing_y - player.position.y
                    <= settings.AIR_MOVE_SPEED * (flight - .07))

        self.until(ready, "", seconds=7)
        self.fly_to(index, landing_y)

    def fly_to(self, index, target_y):
        player = self.game.player
        self.frame("w", jump=True)
        for _ in range(ceil(1.4 * self.fps)):
            if player.grounded:
                break
            self.frame("w" if player.position.y < target_y else "")
        self.assertIs(player.support, self.game.level.platforms[index],
                      f"Platform {index}, position {player.position}")
        self.assert_route_safe()

    def assert_route_safe(self):
        progress = self.game.progress
        self.assertEqual((progress.falls, progress.hits), (0, 0))

    def assert_position(self, expected):
        self.assertTrue(all(isclose(actual, target, abs_tol=1e-5)
                            for actual, target in
                            zip(self.game.player.position, expected)))

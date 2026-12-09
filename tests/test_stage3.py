"""Проверки новых механик, рекордов и полного расширенного маршрута."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject, NodePath

import test_stage2
from main import ObstacleRun
from src import settings
from src.camera import CameraMode
from src.platforms import Platform
from src.player import Player
from src.progress import RunProgress
from src.results import Medal, Records, RecordStore, grade_run


def play_extension(driver, capture=None, *, detours=False):
    """Продолжает маршрут от третьей контрольной точки до ворот."""
    game = driver.game
    route = game.level.platforms
    player = game.player

    def cross(index, target_x, offset_y=0.25):
        driver.walk_x(target_x)
        driver.jump_to(index, route[index].origin[1] + offset_y)

    def spring(index, target_x):
        cross(index, target_x, -1.15)
        if capture:
            capture(f"spring-{index}")
        driver.until(lambda: player.vertical_speed > settings.JUMP_SPEED, "w")
        y = route[index + 1].origin[1] - 0.63
        driver.until(lambda: player.position.y >= y or player.grounded, "w")
        driver.until(lambda: player.grounded, "")
        driver.assertIs(player.support, route[index + 1])
        if detours:
            coin_y = route[index + 1].origin[1] + 0.53
            driver.until(lambda: player.position.y >= coin_y, "w")

    def beam(index, target_x, side):
        platform = route[index]
        cx, cy, _ = platform.origin
        cross(index, target_x, -platform.size[1] / 2 + 0.10)
        driver.walk_x(cx + side * 2.92)
        exit_y = cy + platform.size[1] / 2 - 0.23
        driver.until(lambda: player.position.y >= exit_y, "w")

    def pendulum(index, target_x, number):
        cy = route[index].origin[1]
        cross(index, target_x, -1.82)
        driver.until(lambda: player.position.y >= cy - 0.90, "w")
        swing = game.level.pendulums[number]
        driver.until(lambda: .106 <= swing.elapsed / swing.period <= .138, "", seconds=4)
        driver.until(lambda: player.position.y >= cy + 0.88, "w")

    def boost(index, target_x):
        cross(index, target_x, 0.22)
        driver.assertGreater(player.boost_remaining, 0)
        if capture:
            capture(f"boost-{index}")
        driver.jump_to(index + 1, route[index + 1].origin[1])

    spring(15, 0.65)
    cross(17, 1.65)
    beam(18, 1.55, -1)
    cross(19, -0.5)
    boost(20, -1.0)
    cross(22, -1.50)
    if detours:
        cross(23, route[23].origin[0] - 1.10, .62)
    else:
        cross(23, -1.60)
    cross(24, -0.75)
    pendulum(25, 0.80, 1)
    cross(26, 1.10)
    spring(27, 1.95)
    driver.dock_jump(29, 1.10, board=True)
    driver.dock_jump(30, -0.22, board=True, leave=True)
    floor = route[31]
    cx, cy, _ = floor.origin
    driver.dock_jump(31, -1.0, leave=True,
                     target_y=cy - floor.size[1] / 2 + .10)
    driver.walk_x(cx + 2.92)
    driver.until(lambda: player.position.y >= cy + floor.size[1] / 2 - .23, "w")
    cross(32, -0.72)
    cross(33, -0.50)
    cross(34, 0.75)
    boost(35, 0.70)
    pendulum(37, -0.65, 2)
    spring(38, -1.60)
    cross(40, -0.10)
    cross(41, 1.32)
    cross(42, 2.30)
    cross(43, 1.20)
    beam(44, 0.20, -1)
    cross(45, -1.47)
    cross(46, -2.0)
    driver.until(lambda: game.progress.finished, "w")
    if capture:
        capture("victory")


class StageThreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.path = Path(temporary.name) / "records.json"
        cls.game = ObstacleRun(
            window_type="none", record_path=cls.path,
            preferences_path=cls.path.with_name("settings.json"),
        )
        cls.addClassCleanup(cls.game.destroy)
        cls.game.clock.set_mode(ClockObject.M_non_real_time)

    def setUp(self):
        self.driver = test_stage2.StageTwoTests()
        self.driver.game = self.game
        self.driver.setUp()

    def test_collection_survives_respawn_and_resets_with_r(self):
        coin = self.game.level.coins[0]
        initial = coin.node.get_h(), coin.node.get_z()
        self.driver.wait(0.2)
        self.assertNotEqual(initial[0], coin.node.get_h())
        self.assertNotEqual(initial[1], coin.node.get_z())
        self.assertEqual(len(self.game.level.coins), 25)
        self.driver.begin()
        self.driver.stand_on(0, y=1.4)
        self.driver.wait(0.25)
        self.assertTrue(coin.collected and coin.node.is_hidden())
        self.assertEqual(self.game.progress.coins, 1)
        self.driver.stand_on(5, x=-1.2, y=26.3)
        self.driver.frame()
        for _ in range(120):
            self.driver.frame("a")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assertEqual(self.game.progress.coins, 1)
        self.assertTrue(coin.collected)
        self.driver.restart_with_key()
        self.assertEqual(self.game.progress.coins, 0)
        self.assertFalse(any(c.collected for c in self.game.level.coins))
        self.assertFalse(coin.node.is_hidden())

    def test_spring_launches_once_and_exceeds_normal_jump_height(self):
        self.driver.begin()
        platform = self.driver.stand_on(15)
        self.game.player.support = None
        self.driver.frame()
        player = self.game.player
        self.assertGreater(player.vertical_speed, settings.JUMP_SPEED)
        launch_speed = player.vertical_speed
        self.driver.frame(jump=True)
        self.assertLess(player.vertical_speed, launch_speed)
        for _ in range(60):
            if player.vertical_speed <= 0:
                break
            self.driver.frame()
        rise = player.position.z - platform.origin[2]
        normal_rise = settings.JUMP_SPEED ** 2 / (2 * settings.GRAVITY)
        self.assertGreater(rise, normal_rise)

    def test_boost_effect_duration_and_reset(self):
        self.driver.begin()
        self.driver.stand_on(20)
        self.driver.frame()
        player = self.game.player
        self.assertGreater(player.boost_remaining, 2)
        before = player.position.y
        self.driver.frame("w")
        boosted_distance = settings.MOVE_SPEED * settings.BOOST_FACTOR / 60
        self.assertAlmostEqual(player.position.y - before, boosted_distance,
                               places=5)
        self.driver.wait(settings.BOOST_DURATION + 0.15)
        self.assertEqual(player.boost_remaining, 0)
        before = player.position.y
        self.driver.frame("w")
        self.assertAlmostEqual(player.position.y - before,
                               settings.MOVE_SPEED / 60, places=5)
        self.driver.frame("s")
        self.driver.frame("s")
        self.driver.stand_on(20, y=self.game.level.platforms[20].origin[1] - 1.9)
        self.driver.frame()
        self.driver.frame("w")
        for _ in range(14):
            self.driver.frame("w")
            if player.boost_remaining > 0:
                break
        self.assertGreater(player.boost_remaining, 0)
        # Сохраняем эффект при установке игрока в зону балки.
        boost = player.boost_remaining
        self.driver.stand_on(7)
        player.boost_remaining = boost
        self.driver.frame()
        self.assertEqual(self.game.progress.hits, 1)
        self.assertEqual(player.boost_remaining, 0)
        player.boost_remaining = 1.0
        self.driver.restart_with_key()
        self.assertEqual(player.boost_remaining, 0)
        self.driver.begin()
        self.driver.stand_on(0, x=2.86)
        player.boost_remaining = settings.BOOST_DURATION
        for _ in range(120):
            self.driver.frame("d")
            if self.game.progress.falls:
                break
        self.assertEqual(self.game.progress.falls, 1)
        self.assertEqual(player.boost_remaining, 0)

    def test_boosted_motion_does_not_cross_solid_wall(self):
        scene = NodePath("test")
        deck = Platform(scene, 0, (0, 0, 0), (3, 3))
        wall = Platform(scene, 1, (2.16, 0, 0.40), (0.42, 3))
        player = Player(scene, deck)
        player.respawn((1.38, 0, 0), deck)
        player.boost_remaining = settings.BOOST_DURATION
        for _ in range(8):
            self.assertFalse(player.step(1 / 120, (1, 0), False, (deck, wall)))
        contact = player.bounds.maximum[0]
        self.assertAlmostEqual(contact, wall.bounds.minimum[0])
        self.assertIs(player.support, deck)

    def test_camera_cycle_and_relative_movement(self):
        self.driver.fixed_forward = False
        rig = self.game.camera_rig
        origins = [rig.node.get_pos()]
        for mode in (CameraMode.ORBIT, CameraMode.ISOMETRIC,
                     CameraMode.OVERVIEW, CameraMode.FOLLOW):
            self.game.messenger.send("c")
            self.assertEqual(rig.mode, mode)
            self.driver.wait(0.7)
            origins.append(rig.node.get_pos())
        self.assertGreater((origins[2] - origins[1]).length(), 5)
        self.assertGreater((origins[3] - origins[2]).length(), 20)
        self.game.messenger.send("c")
        self.assertTrue(self.game.orbit_mouse)
        rig.drag(0, 1000)
        self.assertEqual(rig.elevation, settings.CAMERA_ORBIT_LIMITS[1])
        rig.drag(0, -1000)
        self.assertEqual(rig.elevation, settings.CAMERA_ORBIT_LIMITS[0])
        rig.yaw = 90
        rig.snap_to(self.game.player.position)
        before = (rig.node.get_pos() - self.game.player.position).length()
        self.game.messenger.send("wheel_up")
        rig.snap_to(self.game.player.position)
        after = (rig.node.get_pos() - self.game.player.position).length()
        self.assertLess(after, before)
        origin = self.game.player.position
        self.driver.frame("w")
        pos = self.game.player.position
        self.assertAlmostEqual(pos.x - origin.x, settings.MOVE_SPEED / 60)
        self.assertAlmostEqual(pos.y, origin.y)
        self.game.messenger.send("c")
        rig.snap_to(self.game.player.position)
        forward = rig.node.get_quat().get_forward()
        self.assertAlmostEqual(abs(forward.x), abs(forward.y), places=5)
        self.assertAlmostEqual(abs(forward.y), abs(forward.z), places=5)
        origin = self.game.player.position
        self.driver.frame("d")
        self.assertGreater(self.game.player.position.x, origin.x)
        self.assertGreater(self.game.player.position.y, origin.y)
        self.game.messenger.send("c")
        time, pos = self.game.progress.elapsed, self.game.player.position
        self.driver.frame("w", jump=True)
        self.driver.wait(0.2)
        self.assertEqual(self.game.progress.elapsed, time)
        self.assertEqual(self.game.player.position, pos)
        self.driver.restart_with_key()
        self.assertEqual(rig.mode, CameraMode.FOLLOW)
        self.driver.assert_position(settings.SPAWN_POSITION)

    def test_full_route_at_three_frame_rates(self):
        for fps in (30, 60, 144):
            with self.subTest(fps=fps):
                self.setUp()
                self.driver.fps = fps
                self.game.clock.set_dt(1 / fps)
                self.driver.play_opening()
                play_extension(self.driver)
                self.assertTrue(self.game.progress.finished)
                self.assertEqual(len(self.game.progress.checkpoints), 6)
                total = len(self.game.level.coins)
                self.assertLess(self.game.progress.coins, total)
                self.assertEqual(self.game.records,
                                 self.game.store.load().records[self.game.level.course.record_key])
                self.assertTrue(self.game.result.saved)

    def test_gold_route_with_optional_coins(self):
        self.driver.play_opening()
        play_extension(self.driver, detours=True)
        run = self.game.progress
        self.assertEqual(self.game.result.medal, Medal.GOLD,
                         (run.elapsed, run.coins, run.falls, run.hits))


class RecordTests(unittest.TestCase):
    def test_medal_criteria(self):
        time, coins, falls, hits = settings.MEDAL_TARGETS["gold"]
        success = RunProgress(
            elapsed=time, coins=coins, falls=falls, hits=hits,
        )
        self.assertIs(grade_run(success), Medal.GOLD)
        for name in ("elapsed", "falls", "hits"):
            previous = getattr(success, name)
            setattr(success, name, previous + 1)
            self.assertIs(grade_run(success), Medal.SILVER)
            setattr(success, name, previous)
        success.coins -= 1
        self.assertIs(grade_run(success), Medal.SILVER)
        self.assertIs(grade_run(RunProgress(elapsed=180)), Medal.BRONZE)

    def test_record_write_reload_and_corruption(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "records.json"
            store = RecordStore(path)
            self.assertEqual(store.load(), Records())
            bad = b'{"version":1,"best_time":NaN}'
            path.write_bytes(bad)
            self.assertEqual(store.load(), Records())
            self.assertEqual(path.read_bytes(), bad)
            fastest = RunProgress(elapsed=66, coins=5)
            records, first = store.record(fastest, store.load())
            self.assertTrue(first.new_record and first.saved)
            thorough = RunProgress(elapsed=76, coins=22)
            reopened = RecordStore(path)
            records, next_result = reopened.record(thorough, reopened.load())
            self.assertFalse(next_result.new_record)
            self.assertTrue(next_result.saved)
            self.assertEqual(reopened.load(), Records(66, 22, Medal.GOLD, 2))
            self.assertEqual(set(path.parent.iterdir()), {path})
            self.assertEqual(records, reopened.load())
            missing_parent = RecordStore(path.parent / "missing" / path.name)
            _, failed = missing_parent.record(fastest, Records())
            self.assertFalse(failed.saved)

"""Кампания и сквозное прохождение новых маршрутов событиями WASD и Space."""

import json
import unittest
from math import ceil, copysign, hypot, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject

import test_stage2
from main import ObstacleRun
from src import settings
from src.camera import CameraMode
from src.campaign import CampaignProgress, CampaignStore, Catalog
from src.platforms import MovingPlatform
from src.progress import RunProgress
from src.results import Medal, RecordStore, Records
from src.screens import Screen


class RouteDriver:
    def __init__(self, case):
        self.case = case
        self.game = case.game
        self.stage = test_stage2.StageTwoTests()
        self.stage.game = self.game
        self.stage.keys = set()
        self.stage.fps = 60
        self.game.clock.set_dt(1 / self.stage.fps)
        self.level = self.game.level
        self.player = self.game.player
        self.hazards = {hazard.platform for hazard in self.level.hazards}

    def controls(self, x, y):
        px, py, _ = self.player.position
        dx, dy = x - px, y - py
        if hypot(dx, dy) <= settings.MOVE_SPEED / self.stage.fps * .72:
            return ""
        # Выбираем экранные клавиши по фактическому ракурсу на этом кадре.
        candidates = [("w", 0, 1), ("s", 0, -1), ("d", 1, 0), ("a", -1, 0),
                      ("wd", 1, 1), ("wa", -1, 1), ("sd", 1, -1), ("sa", -1, -1)]
        rig = self.game.camera_rig

        def alignment(candidate):
            _, x_key, y_key = candidate
            mx, my = rig.movement(x_key, y_key)
            return mx * dx + my * dy

        return max(candidates, key=alignment)[0]

    def frame(self, keys="", *, jump=False):
        self.stage.frame(keys, jump=jump)
        self.case.assertEqual(
            (self.game.progress.falls, self.game.progress.hits), (0, 0),
            f"Позиция {self.player.position}, опора {self.player.support and self.player.support.origin}",
        )

    def walk(self, x, y, *, stops=None):
        for _ in range(360):
            keys = self.controls(x, y)
            if not keys or (stops is not None and stops()):
                return
            self.frame(keys)
        self.case.fail(f"Не удалось дойти до {(x, y)} из {self.player.position}")

    @staticmethod
    def center(platform, after=0):
        xyz = list(platform.origin)
        if isinstance(platform, MovingPlatform):
            xyz[platform.motion_axis] += platform.offset_at(platform.elapsed + after)
        return xyz

    def departure(self, source, target):
        origin = self.center(source)
        destination = target.origin
        axis = max(range(2), key=lambda dim: abs(destination[dim] - origin[dim]))
        cross = 1 - axis
        sign = copysign(1, destination[axis] - origin[axis])
        px = list(self.player.position)
        edge = origin[axis] + sign * (source.size[axis] / 2 - .35)
        if source in self.hazards:
            side = copysign(1, destination[cross] - origin[cross])
            lane = origin[cross] + side * min(2.94, source.size[cross] / 2 - .23)
            cx, cy = px[:2]
            lateral = [cx, cy]
            lateral[cross] = lane
            self.walk(*lateral)
        else:
            half = source.size[cross] / 2 - .4
            lane = max(origin[cross] - half, min(origin[cross] + half, destination[cross]))
        # У подвижного старта координата причала вычисляется относительно текущей опоры.
        local_edge = edge - origin[axis]
        local_lane = lane - origin[cross]
        for _ in range(240):
            current = self.center(source)
            aim = [0.0, 0.0]
            aim[axis] = current[axis] + local_edge
            aim[cross] = current[cross] + local_lane
            keys = self.controls(*aim)
            if not keys:
                return axis, sign
            self.frame(keys)
            self.case.assertIs(self.player.support, source)
        self.case.fail(f"Край платформы {source.origin}: {self.player.position}, цель {aim}")

    def _landing(self, target, velocity, axis, sign):
        start = self.player.position
        gravity = settings.GRAVITY
        dt = settings.MAX_PHYSICS_STEP
        descending = max(1, ceil(velocity / gravity / dt))
        for steps in range(descending, 193):
            t = steps * dt
            center = self.center(target, t)
            altitude = start.z + velocity * t - .5 * gravity * t * (t + dt)
            was_above = start.z + velocity * (t - dt) - .5 * gravity * (t - dt) * t
            if altitude <= center[2] <= was_above + .10:
                cross = 1 - axis
                inset = .24 if target in self.hazards else .68
                aim = center[:2]
                aim[axis] -= sign * (target.size[axis] / 2 - inset)
                half = target.size[cross] / 2 - .44
                aim[cross] = max(center[cross] - half,
                                 min(center[cross] + half, start[cross]))
                dx, dy = abs(start.x - aim[0]), abs(start.y - aim[1])
                length = max(dx, dy) + (sqrt(2) - 1) * min(dx, dy)
                if length <= settings.AIR_MOVE_SPEED * (t - .03):
                    return aim
                break
        return None

    def hop(self, index):
        source = self.player.support
        target = self.level.platforms[index]
        pad = self.level.pads.get(source)
        if pad is not None and pad.kind.value == "spring":
            while self.player.grounded:
                self.frame(self.controls(source.origin[0], source.origin[1] + 1.2))
            aim = self._landing(target, self.player.vertical_speed, 1, 1)
            self.case.assertIsNotNone(aim, f"Трамплин {source.origin} → {index}")
        else:
            axis, sign = self.departure(source, target)
            for _ in range(400):
                safe = (not isinstance(target, MovingPlatform)
                        or target.motion_axis != 2 or not target.dwell
                        or target.offset <= -.85 * target.amplitude)
                aim = (self._landing(target, settings.JUMP_SPEED, axis, sign)
                       if safe else None)
                if aim is not None:
                    break
                self.frame()
            self.case.assertIsNotNone(aim, f"Прыжок с {source.origin} на {index}")
            self.frame(self.controls(*aim), jump=True)
        for _ in range(120):
            if self.player.grounded:
                break
            self.frame(self.controls(*aim))
        self.case.assertIs(self.player.support, target,
                           f"Цель {index} {target.origin}, позиция {self.player.position}")

    def finish(self):
        gate = self.level.finish.root.get_pos(self.level.root)
        self.walk(gate.x, gate.y, stops=lambda: self.game.progress.finished)
        self.case.assertTrue(self.game.progress.finished)


class CampaignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        path = Path(work.name)
        cls.game = ObstacleRun(window_type="none", audio_enabled=True,
                               record_path=path / "campaign.json",
                               preferences_path=path / "settings.json")
        cls.addClassCleanup(cls.game.destroy)
        cls.game.clock.set_mode(ClockObject.M_non_real_time)

    def setUp(self):
        self.game.profile = CampaignProgress()
        self.game.app._return_to_main()

    def play(self, level):
        self.game.load_level(level)
        self.game.app.play()
        return RouteDriver(self)

    def test_islands_2_full_route_with_both_branches(self):
        earned = []
        for branch in (0, 1):
            with self.subTest(branch=branch):
                driver = self.play("islands-2")
                links = driver.level.course.links
                index = 0
                while outgoing := [target for origin, target in links if origin == index]:
                    index = outgoing[branch] if len(outgoing) > 1 else outgoing[0]
                    driver.hop(index)
                driver.finish()
                self.assertGreaterEqual(len(self.game.progress.checkpoints), 5)
                self.assertTrue(72 <= self.game.progress.elapsed <= 150)
                earned.append(self.game.progress.coins)
        if len(earned) == 2:
            self.assertGreater(earned[1], earned[0])

    def test_islands_3_full_route_and_goals_in_reverse_order(self):
        driver = self.play("islands-3")
        progress = self.game.progress
        gate = driver.level.finish.root.get_pos(driver.level.root)
        driver.walk(gate.x, gate.y)
        self.assertIn("Финиш закрыт", progress.notice)
        self.assertFalse(progress.finished)
        driver.walk(0, 0)
        links = driver.level.course.links
        branches = [target for origin, target in links if origin == 0]
        for size, index in enumerate(reversed(branches), start=1):
            driver.hop(index)
            while outgoing := [target for origin, target in links if origin == index]:
                index = outgoing[0]
                driver.hop(index)
            goal = next(beacon for beacon in driver.level.goals
                        if beacon.platform is driver.player.support)
            x, y, _ = goal.root.get_pos(driver.level.root)
            driver.walk(x, y)
            self.assertEqual(len(progress.objectives), size)
            self.assertEqual(driver.level.finish.unlocked, size == 3)
            portal = next(portal for portal in driver.level.returns if portal.goal == goal.id)
            x, y, _ = portal.root.get_pos(driver.level.root)
            driver.walk(x, y, stops=lambda: driver.player.support is driver.level.start)
            self.assertIs(driver.player.support, driver.level.start)
            driver.frame()
        driver.finish()
        self.assertTrue(88 <= progress.elapsed <= 180)

    def test_level_switch_lifecycle_camera_and_restart(self):
        game = self.game
        task_names = sorted(task.get_name() for task in game.task_mgr.getTasks())
        events = set(game.get_all_accepting())
        self.assertIn("f", events)
        old_count = len(game.audio.emitters)
        for level in ("islands-2", "islands-3", "islands-1"):
            old_root = game.level.root
            emitters = tuple(game.audio.emitters)
            self.play(level)
            self.assertTrue(old_root.is_empty())
            self.assertEqual(game.render.find_all_matches("level").get_num_paths(), 1)
            self.assertEqual(task_names, sorted(task.get_name() for task in
                                                game.task_mgr.getTasks()))
            self.assertEqual(set(game.get_all_accepting()), events)
            self.assertTrue(all(source not in game.audio.emitters for source in emitters))
            for mode in CameraMode:
                self.assertEqual(game.camera_rig.mode, mode)
                game.camera_rig.update(game.player.position, .1, game.player.support)
                self.assertGreater((game.camera_rig.node.get_pos() - game.player.position).length(), 2)
                game._cycle_camera()
            platform = game.level.start
            game.app.request_restart()
            self.assertEqual(game.level_id, level)
            self.assertIs(game.player.support, platform)
        self.assertEqual(len(game.audio.emitters), old_count)

    def test_save_compatibility_and_progression(self):
        catalog = Catalog()
        with TemporaryDirectory() as work:
            folder = Path(work)
            old = folder / "route08.json"
            previous = Records(73.5, 23, Medal.GOLD, 2)
            RecordStore(old)._save(previous)
            before = old.read_bytes()
            path = folder / "campaign.json"
            store = CampaignStore(path, old)
            profile = store.load()
            self.assertEqual(profile.records, {"islands-1": previous})
            self.assertTrue(catalog.available("islands-2", profile.completed))
            self.assertFalse(catalog.available("islands-3", profile.completed))
            self.assertEqual(store.load(), profile)
            result = store.record(profile, catalog.courses["islands-2"],
                                  RunProgress(elapsed=180, coins=6))
            self.assertTrue(result.saved)
            self.assertIs(result.medal, Medal.BRONZE)
            latest = CampaignStore(path, old).load()
            self.assertEqual(latest.records["islands-1"], previous)
            self.assertEqual(latest.records[catalog.courses["islands-2"].record_key].completions, 1)
            self.assertTrue(catalog.available("islands-3", latest.completed))
            self.assertEqual(old.read_bytes(), before)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["completed"], ["islands-1", "islands-2"])

    def test_beacons_persist_after_respawn_and_reset_with_attempt(self):
        driver = self.play("islands-3")
        for beacon in (driver.level.goals[1], driver.level.goals[2]):
            pos = beacon.root.get_pos(driver.level.root)
            self.game.player.respawn(pos, beacon.platform)
            driver.frame()
        before = self.game.progress.objectives.copy()
        self.game._respawn()
        self.assertEqual(self.game.progress.objectives, before)
        self.assertFalse(driver.level.finish.unlocked)
        self.game.app.request_restart()
        self.game.app.accept_confirmation()
        self.assertEqual(self.game.level_id, "islands-3")
        self.assertFalse(self.game.progress.objectives)

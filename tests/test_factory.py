"""Фабричные механизмы и прохождение маршрутами игрового ввода."""

import unittest
from math import ceil, hypot, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject, NodePath

from main import ObstacleRun
from src import settings
from src.campaign import CampaignProgress
from src.factory import Barrier, Conveyor, OrbitalPlatform, Press
from src.physics import PLAYER_BOUNDS, Box
from src.platforms import MovingPlatform, Platform
from src.player import Player
from src.results import Medal
from test_ruins import RuinsDriver


class FactoryDriver(RuinsDriver):
    def use(self, name):
        x, y, _ = self.deck(name).origin
        self.walk(x, y)
        lever = self.game._nearby_lever()
        self.case.assertIsNotNone(lever)
        self.game.messenger.send("e")
        self.game.messenger.send("e")
        self.case.assertTrue(lever.active)
        self.game.messenger.send("e-up")
        self.frame()

    def _regions(self, axis, row, height):
        yield from super()._regions(axis, row, height)
        for kind, traps in (("press", self.mechanisms.presses),
                            ("barrier", self.mechanisms.barriers)):
            for trap in traps:
                box = trap.bounds
                if (abs(trap.center[2] - height) < .15
                        and box.minimum[1-axis] <= row <= box.maximum[1-axis]):
                    yield box.minimum[axis] - .43, box.maximum[axis] + .43, kind, trap

    def _clear(self, kind, hazard, duration, axis, sign):
        if kind == "press":
            return hazard.elapsed + duration < hazard.cycle[0] + hazard.cycle[1] - .02
        if kind == "barrier":
            return hazard.elapsed + duration < hazard.cycle[0]
        return super()._clear(kind, hazard, duration, axis, sign)

    def travel(self, name, offset=0):
        target = self.deck(name)
        x, y, height = self.player.position
        point = list(target.origin[:2])
        axis = int(abs(point[1] - y) > abs(point[0] - x))
        point[axis] += offset
        lane = [x, y]
        lane[1-axis] = point[1-axis]
        self.walk(*lane)
        start = self.player.position[axis]
        sign = 1 if point[axis] >= start else -1
        distance = (point[axis] - start) * sign
        regions = self._regions(axis, point[1-axis], height)
        for low, high, kind, hazard in sorted(
            regions, key=lambda zone: (zone[0 if sign > 0 else 1] - start) * sign,
        ):
            entry, exit = (low, high) if sign > 0 else (high, low)
            t0, t1 = (entry - start) * sign, (exit - start) * sign
            if t1 <= .03 or t0 >= distance - .03:
                continue
            approach = point[:]
            approach[axis] = entry if t0 > 0 else start
            self.walk(*approach)
            end = min(distance, t1)
            duration = (end - max(0, t0)) / (settings.MOVE_SPEED - 3.2) + .11
            for _ in range(430):
                if self._clear(kind, hazard, duration, axis, sign):
                    break
                self.frame(self.controls(*approach))
            else:
                self.case.fail(f"Нет окна для {kind} у {approach}")
            approach[axis] = start + end * sign
            self.walk(*approach)
        self.walk(*point)
        self.case.assertIs(self.player.support, target, f"Остановка {name}")

    @staticmethod
    def forecast(platform, time):
        if isinstance(platform, OrbitalPlatform):
            return platform.position_at(platform.elapsed + time)
        if isinstance(platform, MovingPlatform):
            position = list(platform.origin)
            if getattr(platform, "enabled", True):
                position[platform.motion_axis] += platform.offset_at(platform.elapsed + time)
            else:
                position[platform.motion_axis] += platform.offset
            return position
        return platform.origin

    def intercept(self, name, edge=None):
        source, target = self.player.support, self.deck(name)
        local = None
        if edge:
            axis, sign = edge
            point = list(source.origin[:2])
            point[axis] += sign * (source.size[axis] / 2 - .23)
            point[1-axis] = target.origin[1-axis] if not isinstance(
                target, OrbitalPlatform,
            ) else source.origin[1-axis]
            self.walk(*point)
        elif isinstance(source, (OrbitalPlatform, MovingPlatform)):
            a = source.center if isinstance(source, OrbitalPlatform) else source.origin
            b = target.center if isinstance(target, OrbitalPlatform) else target.origin
            dx, dy = b[0] - a[0], b[1] - a[1]
            local = (min(source.size[0] / 2 - .31, max(.0, abs(dx)) * .2)
                     * (1 if dx >= 0 else -1),
                     min(source.size[1] / 2 - .31, max(.0, abs(dy)) * .2)
                     * (1 if dy >= 0 else -1))
        for _ in range(1000):
            aim = self._interception(source, target)
            if aim is not None:
                break
            keys = ""
            if local is not None:
                x, y, _ = self.forecast(source, 0)
                keys = self.controls(x + local[0], y + local[1])
            self.frame(keys)
            self.case.assertIs(self.player.support, source,
                               f"{name}: {self.player.position}, местная опора "
                               f"{getattr(self.player.support, 'origin', None)}")
        else:
            self.case.fail(f"Нет стыковки {source.origin} → {name} {target.origin}")
        self.frame(self.controls(*aim), jump=True)
        for _ in range(105):
            if self.player.grounded:
                break
            self.frame(self.controls(*aim))
        self.case.assertIs(self.player.support, target,
                           f"Стыковка {name}: {self.player.position}, цель {aim}")

    def _interception(self, source, target):
        step = settings.MAX_PHYSICS_STEP
        speed = settings.JUMP_SPEED
        gravity = settings.GRAVITY
        current = self.forecast(source, 0)
        future = self.forecast(source, step)
        x, y, z = (p + b - a for p, a, b in zip(self.player.position, current, future))
        if isinstance(target, MovingPlatform) and target.motion_axis == 2:
            if target.offset > -target.amplitude + .27:
                return None
        if isinstance(source, MovingPlatform) and source.motion_axis == 2:
            if source.offset < source.amplitude - .16:
                return None
        for n in range(ceil(speed / gravity / step), 165):
            t = n * step
            tx, ty, top = self.forecast(target, t)
            altitude = z + speed * t - .5 * gravity * t * (t + step)
            prev_t = t - step
            prev_z = z + speed * prev_t - .5 * gravity * prev_t * t
            old_top = self.forecast(target, prev_t)[2]
            if altitude > top or prev_z < old_top - .008:
                continue
            wx, wy = target.size
            dx = x - tx
            dy = y - ty
            mx, my = wx / 2 - .34, wy / 2 - .34
            px = tx + min(mx, max(-mx, dx))
            py = ty + min(my, max(-my, dy))
            u, v = abs(px - x), abs(py - y)
            if max(u, v) + (sqrt(2) - 1) * min(u, v) < settings.AIR_MOVE_SPEED * (t - .033):
                return px, py
            return None
        return None


class FactoryComponents(unittest.TestCase):
    def test_both_characters_run_faster_without_extending_the_jump(self):
        from src.character import Character

        root = NodePath("table")
        floor = Platform(root, 0, (0, 0, 0), (20, 20))
        actor = Player(root, floor)
        dt = settings.MAX_PHYSICS_STEP
        for character in Character:
            with self.subTest(character=character):
                actor.set_character(character)
                actor.respawn((0, 0, 0), floor)
                actor.step(dt, (0, 1), False, (floor,))
                self.assertAlmostEqual(actor.position.y / dt, 7.125, places=5)
                start = actor.position.y
                actor.step(dt, (0, 1), True, (floor,))
                peak = actor.position.z
                while not actor.grounded:
                    actor.step(dt, (0, 1), False, (floor,))
                    peak = max(peak, actor.position.z)
                self.assertAlmostEqual(actor.position.y - start, 4.845, places=4)
                self.assertAlmostEqual(peak, 1.693, delta=.002)

    def test_belt_and_orbit_step_independently_of_frame_rate(self):
        for fps in (30, 60, 144):
            with self.subTest(fps=fps):
                root = NodePath("table")
                floor = Platform(root, 0, (0, 0, 0), (12, 12))
                belt = Conveyor((floor,), id="belt", platform=0, direction=(1, 0), speed=2)
                actor = Player(root, floor)
                actor.respawn((0, 0, 0), floor)
                count = ceil(1 / fps / settings.MAX_PHYSICS_STEP)
                step = 1 / fps / count
                for _ in range(fps * count):
                    belt.advance(step, False)
                    actor.step(step, (0, 0), False, (floor,), ground_velocity=belt.velocity)
                self.assertAlmostEqual(actor.position.x, 2, places=5)
                belt.advance(step, True)
                actor.step(step, (1, 0), False, (floor,), ground_velocity=belt.velocity)
                self.assertAlmostEqual(actor.position.x,
                                       2 + (settings.MOVE_SPEED - belt.speed) * step, places=5)
                x = actor.position.x
                for i in range(8):
                    actor.step(step, (0, 0), i == 0, (floor,), ground_velocity=belt.velocity)
                self.assertEqual(actor.position.x, x)
                orbit = OrbitalPlatform(root, 1, (4, 0, 3), (2, 2),
                                        {"center": (0, 0), "radius": 4, "speed": 45}, 0)
                actor.respawn((4.25, 0, 3), orbit)
                for _ in range(fps * count * 2):
                    orbit.update(step, actor.bounds)
                    actor.step(step, (0, 0), False, (orbit,))
                    self.assertIs(actor.support, orbit)
                self.assertAlmostEqual(actor.position.x, .25, places=5)
                self.assertAlmostEqual(actor.position.y, 4, places=5)

    def test_press_and_barrier_state_matches_visible_bounds(self):
        root = NodePath("hazards")
        press = Press(root, id="p", center=(0, 0, 0), size=(3, 1.2, 3.5),
                      cycle=(2, .5, .5, 1, .5))
        feet = PLAYER_BOUNDS.translated((0, 0, 0))
        for dt, state, hits in ((0, "raised", False), (2.12, "warning", False),
                                (.7, "lowering", True), (.34, "closed", True),
                                (1.13, "rising", True), (.42, "raised", False)):
            press.advance(dt, True)
            self.assertEqual(press.state, state)
            self.assertEqual(press.hits(feet), hits)
            self.assertAlmostEqual(press.bounds.minimum[2], press.head.get_z() - 1.75, places=6)
        barrier = Barrier(root, id="b", center=(0, 0, 0), size=(3, .7, 3.8),
                          cycle=(2, .6, 1))
        for dt, state, hits in ((0, "off", False), (2.22, "warning", False),
                                (.52, "active", True), (1.05, "off", False)):
            barrier.advance(dt, True)
            self.assertEqual(barrier.state, state)
            self.assertEqual(barrier.field.is_hidden(), not hits)
            self.assertEqual(barrier.hits(feet), hits)


class FactoryRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        path = Path(work.name)
        cls.game = ObstacleRun(window_type="none", record_path=path / "campaign.json",
                              preferences_path=path / "settings.json")
        cls.addClassCleanup(cls.game.destroy)
        cls.game.clock.set_mode(ClockObject.M_non_real_time)

    def play(self, level):
        completed = {"islands-1", "islands-2", "islands-3", "ruins-1", "ruins-2", "ruins-3"}
        self.game.profile = CampaignProgress(completed=completed)
        self.game.app._return_to_main()
        self.game.load_level(level)
        self.game.app.play()
        return FactoryDriver(self)

    def finish(self, d):
        d.finish()
        p = self.game.progress
        self.assertEqual(self.game.result.medal, Medal.GOLD)
        print(f"{d.level.course.number}: {p.elapsed:.2f} s, {p.coins} coins, "
              f"{len(p.checkpoints)} checkpoints")

    def test_machine_hall_full_route(self):
        d = self.play("machines-1")
        d.hops("AB1", "B")
        d.travel("C")
        d.hops("CD1", "CD2", "CD3", "D")
        d.travel("E")
        d.use("E")
        d.travel("EFbelt")
        d.hops("EFbridge", "EFrest")
        d.travel("F")
        d.travel("G")
        d.intercept("GH", (1, 1))
        d.intercept("H")
        d.travel("I")
        d.travel("IJrunout")
        d.hops("J")
        self.finish(d)
        self.assertTrue(self.game.catalog.available("machines-2", self.game.profile.completed))

    def west(self, d):
        d.travel("WestDock")
        d.intercept("WestOrbit", (0, -1))
        d.intercept("WestBank")
        d.travel("C")
        d.hops("CD1", "CD2", "CD3", "D")
        d.use("D")
        d.travel("DEpress")
        d.hops("DElanding", "DEfeed")
        d.travel("E")
        d.use("E")
        for name in ("WestReturn1", "WestReturn2", "I"):
            d.travel(name)

    def east(self, d):
        d.travel("EastDock")
        d.intercept("EastNear", (0, 1))
        d.intercept("EastFar")
        d.intercept("EastBank")
        d.travel("F")
        d.travel("G")
        d.travel("H")
        d.use("H")
        for name in ("EastReturn1", "EastReturn2", "I"):
            d.travel(name)

    def test_both_generator_orders_and_lift(self):
        for east_first in (False, True):
            with self.subTest(east_first=east_first):
                d = self.play("machines-2")
                d.hops("AB1", "AB2", "B")
                lift = d.deck("FinalLift")
                self.assertFalse(lift.enabled)
                self.assertIsNone(d.deck("WestReturn1").bounds)
                self.assertIsNone(d.deck("EastReturn1").bounds)
                first, second = (self.east, self.west) if east_first else (self.west, self.east)
                first(d)
                self.assertEqual(len(self.game.progress.objectives), 1)
                self.assertFalse(lift.enabled)
                d.travel("B")
                second(d)
                self.assertEqual(self.game.progress.objectives, {"west-power", "east-power"})
                self.assertTrue(lift.enabled)
                d.travel("IJapproach")
                d.intercept("FinalLift", (1, 1))
                d.intercept("J")
                self.finish(d)
                self.assertTrue(self.game.catalog.available("machines-3", self.game.profile.completed))

    def test_clock_tower_full_route(self):
        d = self.play("machines-3")
        d.travel("Southeast")
        d.hops("ABlanding")
        d.travel("B")
        d.intercept("LowerLift", (1, 1))
        d.intercept("C")
        d.travel("CDdock")
        d.intercept("TowerOrbit", (0, -1))
        d.intercept("CDbank")
        d.travel("D")
        d.use("D")
        d.travel("NorthWest")
        d.intercept("WestLift", (1, -1))
        d.intercept("E")
        d.travel("Bonus")
        d.travel("E")
        d.travel("SouthWest")
        d.travel("F")
        d.intercept("FerryHigh", (0, 1))
        d.intercept("UpperLift")
        d.intercept("G")
        d.travel("Gcorner")
        d.travel("GHdock")
        d.intercept("TopNear", (0, -1))
        d.intercept("TopFar")
        d.intercept("GHbank")
        d.travel("NorthHigh")
        d.travel("H")
        d.use("H")
        d.travel("HIend")
        d.hops("HIislet", "HIbottom")
        d.intercept("CrownLift", (1, -1))
        d.intercept("I")
        self.finish(d)

    def test_interlocks_persist_after_death_and_reset_on_restart(self):
        catalog = self.game.catalog
        prefix = {"islands-1", "islands-2", "islands-3", "ruins-1", "ruins-2"}
        self.assertFalse(catalog.available("machines-1", prefix))
        self.assertTrue(catalog.available("machines-1", prefix | {"ruins-3"}))
        d = self.play("machines-2")
        lift = d.deck("FinalLift")
        d.stage.stand_on(d.markers["I"])
        d.frame("s")
        checkpoint = self.game.progress.last_checkpoint
        d.stage.wait(.6)
        self.assertEqual(lift.elapsed, 0)
        d.stage.stand_on(d.markers["E"])
        d.use("E")
        self.assertEqual(self.game.progress.objectives, {"west-power"})
        self.assertFalse(lift.enabled)
        self.assertIsNotNone(d.deck("WestReturn1").bounds)
        self.assertIsNone(d.deck("EastReturn1").bounds)

        trap = d.mechanisms.barriers[0]
        trap.elapsed = sum(trap.cycle[:2]) + .02
        d.stage.stand_on(d.markers["GH2"], x=trap.center[0], y=trap.center[1])
        d.stage.frame()
        self.assertEqual(self.game.progress.hits, 1)
        d.stage.wait(1)
        self.assertEqual(self.game.progress.last_checkpoint, checkpoint)
        self.assertIs(d.player.support, d.deck("I"))
        self.assertEqual(self.game.progress.objectives, {"west-power"})
        self.assertTrue(d.mechanisms.levers[-2].active)
        self.assertIsNotNone(d.deck("WestReturn1").bounds)
        self.assertEqual(lift.elapsed, 0)

        d.stage.stand_on(d.markers["H"])
        self.game.messenger.send("e")
        self.game.messenger.send("e-up")
        d.stage.frame()
        self.assertTrue(lift.enabled)
        d.stage.wait(1.7)
        self.assertGreater(lift.offset, -lift.amplitude + .4)
        d.stage.restart_with_key()
        self.assertFalse(self.game.progress.objectives)
        self.assertFalse(lift.enabled)
        self.assertIsNone(d.deck("WestReturn1").bounds)
        self.assertIsNone(d.deck("EastReturn1").bounds)
        self.assertAlmostEqual(lift.offset, -lift.amplitude)
        root = d.level.root
        self.game.load_level("islands-1")
        self.assertTrue(root.is_empty())
        self.assertFalse(self.game.render.find("**/orbit-guide"))

    def _jump_attempt(self, d, start, x, y, target, frames=65):
        d.stage.stand_on(d.markers[start], x=x, y=y)
        visited = set()
        for i in range(frames):
            d.stage.frame(d.controls(*target), jump=i == 0)
            visited.add(d.player.support)
        return visited

    def test_no_direct_bypass_of_press_barrier_relay_or_lift(self):
        d = self.play("machines-1")
        press = d.mechanisms.presses[3]
        press.elapsed = sum(press.cycle[:3]) + .02
        x, y, _ = press.center
        edge = y + d.deck("FGbelt1").size[1] / 2 + settings.PLAYER_RADIUS - .04
        self._jump_attempt(d, "FGbelt1", x - 1.04, edge, (x + 4, edge))
        self.assertEqual(self.game.progress.hits, 1)
        d = self.play("machines-1")
        screen = d.mechanisms.barriers[0]
        screen.elapsed = sum(screen.cycle[:2]) + .02
        x, y, _ = screen.center
        edge = y + d.deck("HI").size[1] / 2 + settings.PLAYER_RADIUS - .04
        self._jump_attempt(d, "HI", x + .93, edge, (x - 4, edge))
        self.assertEqual(self.game.progress.hits, 1)

        d = self.play("machines-1")
        belt = d.deck("EFbelt")
        visited = self._jump_attempt(d, "EFbelt", belt.bounds.maximum[0] - .03,
                                     belt.origin[1], d.deck("EFrest").origin[:2])
        self.assertNotIn(d.deck("EFrest"), visited)
        self.assertIsNone(d.deck("EFbridge").bounds)
        d = self.play("machines-1")
        g, h = d.deck("G"), d.deck("H")
        visited = self._jump_attempt(d, "G", g.origin[0], g.bounds.maximum[1] - .03,
                                     h.origin[:2])
        self.assertNotIn(h, visited)

        d = self.play("machines-2")
        i = d.deck("I")
        visited = self._jump_attempt(d, "I", i.bounds.minimum[0] + .03, i.origin[1],
                                     d.deck("WestReturn2").origin[:2])
        self.assertNotIn(d.deck("WestReturn2"), visited)
        self.assertIsNone(d.deck("WestReturn2").bounds)
        self.assertFalse(self.game.progress.objectives)
        near, far, bank = (d.deck(name) for name in ("EastNear", "EastFar", "EastBank"))
        self.assertGreater(bank.bounds.minimum[0] - (near.center[0] + near.radius
                           + near.size[0] / 2), 5.37)
        self.assertGreater(far.center[0] - far.radius - far.size[0] / 2
                           - d.deck("EastDock").bounds.maximum[0], 5.37)

        d = self.play("machines-3")
        b, c = d.deck("B"), d.deck("C")
        visited = self._jump_attempt(d, "B", b.origin[0], b.bounds.maximum[1] - .03,
                                     c.origin[:2])
        self.assertNotIn(c, visited)
        for seat_name in ("TopNear", "TopFar"):
            seat = d.deck(seat_name)
            edge = seat.center[0] - seat.radius - seat.size[0] / 2
            for runway in ("HIsafe1", "HIbelt", "HIsafe2", "HIend",
                           "HIislet", "HIbottom"):
                self.assertGreater(edge - d.deck(runway).bounds.maximum[0], 5.37)

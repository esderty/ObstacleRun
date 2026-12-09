"""Испытания механизмов руин и прохождение с реальными событиями ввода."""

import unittest
from math import cos, hypot, radians, sin, tau
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject, NodePath

from main import ObstacleRun
from src import settings
from src.campaign import CampaignProgress, CampaignStore, Catalog
from src.mechanisms import Door, Launcher, Spikes
from src.physics import PLAYER_BOUNDS, Box
from src.platforms import MovingPlatform
from src.progress import RunProgress
from src.results import Medal, Records
from test_campaign import RouteDriver


class MechanismTests(unittest.TestCase):
    def test_fast_projectiles_sweep_between_low_frame_rate_samples(self):
        root = NodePath("swept-projectile")
        player = PLAYER_BOUNDS.translated((0, 0, 0))
        launcher = Launcher(root, origin=(-.9, 0, .8), direction=(1, 0, 0),
                            period=1.5882, speed=14.4, range=6.7, warning=.77)
        launcher.update(launcher.period, ())
        launcher.update(1 / 8, ())
        self.assertTrue(launcher.hits(player))
        self.assertGreater(launcher.shots[0].position.x, .7)
        for _ in range(90):
            launcher.update(1 / 8, ())
            self.assertLessEqual(len(launcher.shots), 4)
        launcher.reset()
        self.assertEqual(root.find_all_matches("**/magic-shot").get_num_paths(), 0)

    def test_door_waits_for_player_and_traps_respect_warning_and_walls(self):
        root = NodePath("mechanisms")
        doorway = Box.centered((0, 0, .8), (.6, .6, 1.4))
        outside = doorway.translated((0, -4, 0))
        door = Door(root, id="exit", center=(0, 0, 1.5), size=(4, .5, 3))
        door.update(.2, True, outside)
        self.assertAlmostEqual(door.lift, 1)
        door.update(1, True, outside)
        door.update(1, False, doorway)
        self.assertGreaterEqual(door.lift, 3)
        door.update(1, False, outside)
        self.assertEqual(door.bounds, door.home)

        spikes = Spikes(root, center=(0, 0, 0), size=(3, 3),
                        safe=1, warning=.5, active=.5)
        for time, state in ((.8, "safe"), (1.2, "warning"), (1.7, "active"),
                            (2.1, "safe")):
            spikes.update(time)
            self.assertEqual(spikes.state, state)
            self.assertEqual(spikes.hits(doorway), state == "active")

        launcher = Launcher(root, origin=(-3, 0, .8), direction=(1, 0, 0),
                            period=2, speed=12, range=6, warning=.4)
        launcher.update(2, ())
        launcher.update(.5, ())
        self.assertTrue(launcher.hits(doorway))
        self.assertFalse(launcher.shots)
        launcher.reset()
        launcher.update(2, ())
        wall = Box.centered((-1.5, 0, 1), (.5, 2, 2))
        launcher.update(.5, (wall,))
        self.assertFalse(launcher.hits(doorway))
        self.assertFalse(launcher.shots)

    def test_revision_keeps_previous_results_and_unlocks(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "campaign.json"
            store = CampaignStore(path)
            old = Records(48, 9, Medal.SILVER, 2)
            store.save(CampaignProgress({"ruins-1": old, "islands-1": old}))
            before = path.read_bytes()
            profile = store.load()
            self.assertEqual(path.read_bytes(), before)
            catalog = Catalog()
            self.assertTrue(catalog.available("ruins-2", profile.completed))
            course = catalog.courses["ruins-1"]
            self.assertNotIn(course.record_key, profile.records)
            store.record(profile, course, RunProgress(elapsed=110, coins=19))
            saved = store.load()
            self.assertEqual(saved.records["ruins-1"], old)
            self.assertEqual(saved.records["islands-1"], old)
            self.assertEqual(saved.records[course.record_key].best_time, 110)
            self.assertTrue(catalog.available("ruins-2", saved.completed))


class RuinsDriver(RouteDriver):
    def __init__(self, case):
        super().__init__(case)
        self.markers = self.level.course.landmarks
        self.mechanisms = self.level.mechanisms
        self.hazards.clear()

    def deck(self, name):
        return self.level.platforms[self.markers[name]]

    def wait(self, condition, frames=510):
        for _ in range(frames):
            if condition():
                return
            self.frame()
        self.case.fail(f"Не дождались состояния у {self.player.position}")

    def hops(self, *names):
        for name in names:
            source = self.player.support
            if isinstance(source, MovingPlatform) and source.motion_axis == 2:
                self.wait(lambda: source.offset >= source.amplitude - .025)
            self.hop(self.markers[name])

    def spring(self, pad, finish, *, jump=False):
        source, target = self.deck(pad), self.deck(finish)
        aim = source.origin[:2]
        if jump:
            axis, sign = self.departure(self.player.support, source)
            self.frame(self.controls(*aim), jump=True)
        else:
            axis = int(abs(target.origin[1] - source.origin[1]) >
                       abs(target.origin[0] - source.origin[0]))
            sign = 1 if target.origin[axis] > source.origin[axis] else -1
        for _ in range(135):
            if self.player.vertical_speed >= settings.SPRING_SPEED - .4:
                break
            self.frame(self.controls(*aim))
        landing = self._landing(target, self.player.vertical_speed, axis, sign)
        self.case.assertIsNotNone(landing, f"Трамплин {source.origin} → {target.origin}")
        for _ in range(95):
            if self.player.grounded:
                break
            self.frame(self.controls(*landing))
        self.case.assertIs(self.player.support, target)

    def travel(self, name, offset=0.0):
        target = self.deck(name)
        current = self.player.position
        point = list(target.origin[:2])
        axis = int(abs(point[1] - current.y) > abs(point[0] - current.x))
        point[axis] += offset
        lateral = [current.x, current.y]
        lateral[1 - axis] = point[1 - axis]
        self.walk(*lateral)
        start = self.player.position[axis]
        sign = 1 if point[axis] >= start else -1
        distance = (point[axis] - start) * sign
        row = point[1 - axis]
        height = self.player.position.z
        regions = self._regions(axis, row, height)
        for low, high, kind, hazard in sorted(
            regions, key=lambda zone: (zone[0 if sign > 0 else 1] - start) * sign,
        ):
            entry, exit = (low, high) if sign > 0 else (high, low)
            t0, t1 = (entry - start) * sign, (exit - start) * sign
            if t1 <= .03 or t0 >= distance - .03:
                continue
            address = point[:]
            address[axis] = entry if t0 > 0 else start
            self.walk(*address)
            limit = exit if t1 < distance else point[axis]
            length = (limit - address[axis]) * sign
            duration = max(.08, length / settings.MOVE_SPEED) + .08
            self.wait(lambda: self._clear(kind, hazard, duration, axis, sign))
            address[axis] = limit
            if kind == "beam":
                self.frame(self.controls(*address), jump=True)
            self.walk(*address)
        self.walk(*point)
        self.case.assertIs(self.player.support, target, f"Остановка {name}")

    def _regions(self, axis, row, height):
        def covers(box):
            return (box.minimum[1-axis] - .12 <= row <= box.maximum[1-axis] + .12
                    and box.maximum[2] > height and box.minimum[2] < height + 1.44)

        for trap in self.mechanisms.spikes:
            if covers(trap.box):
                yield trap.box.minimum[axis] - .39, trap.box.maximum[axis] + .39, "spike", trap
        for door in self.mechanisms.doors:
            if covers(door.home):
                yield door.home.minimum[axis] - .42, door.home.maximum[axis] + .42, "door", door
        for shot in self.mechanisms.launchers:
            reach = shot.origin[1-axis] + shot.direction[1-axis] * shot.range
            if (abs(shot.direction[axis]) < .02 and
                    min(reach, shot.origin[1-axis]) <= row <= max(reach, shot.origin[1-axis])
                    and height < shot.origin.z < height + 1.44):
                yield shot.origin[axis] - .67, shot.origin[axis] + .67, "shot", (shot, row)
        for hazard in (*self.level.beams, *self.level.pendulums):
            origin = hazard.platform.origin
            if abs(origin[1-axis] - row) < .15 and abs(origin[2] - height) < .15:
                beam = hazard in self.level.beams
                radius = .82
                if beam:
                    # Останавливаемся до досягаемости балки при любом её угле.
                    radius = (hypot(*hazard.half_size[:2]) + settings.PLAYER_RADIUS
                              + settings.MOVE_SPEED / self.stage.fps)
                yield origin[axis] - radius, origin[axis] + radius, (
                    "beam" if beam else "pendulum"), hazard

    def _clear(self, kind, hazard, duration, axis, sign):
        if kind == "spike":
            phase = (self.mechanisms.clock + hazard.phase) % hazard.period
            return phase + duration < hazard.safe
        if kind == "door":
            return hazard.lift > 1.8
        if kind == "shot":
            launcher, row = hazard
            flight = abs(row - launcher.origin[1-axis]) / launcher.speed
            arrival = launcher.cooldown + flight
            if arrival < duration + .20:
                return False
            for shot in launcher.shots:
                when = ((row - shot.position[1-axis]) *
                        launcher.direction[1-axis] / launcher.speed)
                if -.13 < when < duration + .18:
                    return False
            return True
        if kind == "pendulum":
            return all(abs(hazard.length * sin(radians(hazard.swing) *
                       sin(tau * (hazard.elapsed + t) / hazard.period))) > .94
                       for t in (0, duration / 2, duration))
        # У балки нужен прыжок: на взлёте и приземлении перекладина должна
        # быть поперёк настила. Середину дуги игрок проходит над балкой.
        return all(abs((cos if axis == 0 else sin)(
            radians(hazard.angle + hazard.speed * t))) < limit
                   for t, limit in ((.05, .72), (.79, .78)))


class RuinsRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.path = Path(work.name) / "campaign.json"
        cls.game = ObstacleRun(window_type="none", record_path=cls.path,
                              preferences_path=cls.path.with_name("settings.json"))
        cls.addClassCleanup(cls.game.destroy)
        cls.game.clock.set_mode(ClockObject.M_non_real_time)

    def play(self, level):
        self.game.profile = CampaignProgress(completed={"islands-1", "islands-2",
                                                         "islands-3"})
        self.game.app._return_to_main()
        self.game.load_level(level)
        self.game.app.play()
        return RuinsDriver(self)

    def _finish(self, driver):
        driver.finish()
        result = self.game.progress
        self.assertEqual(self.game.result.medal, Medal.GOLD)
        print(f"{driver.level.course.number}: {result.elapsed:.2f} s, "
              f"{result.coins} coins, {len(result.checkpoints)} checkpoints")

    def test_broken_bridge_from_spawn_to_finish(self):
        d = self.play("ruins-1")
        d.hops("AB1", "AB2", "B")
        d.travel("C")
        bridges = d.mechanisms.bridges
        d.frame()
        self.assertTrue(all(b.bounds is not None for b in bridges.values()))
        d.hops("CD1", "CD2", "CD3", "CD4", "D")
        for name in ("DE-bend1", "DE-bend2", "DE-bend3", "DE-bend4", "E"):
            d.travel(name)
        d.travel("EF-takeoff")
        d.hops("EF-islet", "EF-landing")
        d.travel("F")
        plate = d.mechanisms.plates[1]
        self.assertGreater(plate.remaining, .5)
        print(f"2-1 door: {plate.duration - plate.remaining:.2f} s")
        d.hops("FG", "G")
        d.travel("H")
        d.hops("HI1", "HI2", "HI3", "HI4", "I")
        d.travel("J")
        d.travel("JK-takeoff")
        d.hops("JK-islet", "JK-landing")
        d.travel("K")
        self._finish(d)
        self.assertTrue(self.game.catalog.available("ruins-2", self.game.profile.completed))
        self.assertIn("ruins-1", self.game.store.load().completed)

    def test_maze_keys_in_both_orders_and_exit(self):
        for right_first in (False, True):
            with self.subTest(right_first=right_first):
                d = self.play("ruins-2")
                d.hops("AB1", "AB2", "B")
                self.assertFalse(d.level.finish.unlocked)
                if right_first:
                    self._east_wing(d, reverse=False)
                    self.assertEqual(self.game.progress.objectives, {"amber"})
                    self._west_wing(d, reverse=True)
                else:
                    self._west_wing(d, reverse=False)
                    self.assertEqual(self.game.progress.objectives, {"moss"})
                    self._east_wing(d, reverse=True)
                self.assertEqual(self.game.progress.objectives, {"moss", "amber"})
                self.assertTrue(d.level.finish.unlocked)
                d.hops("BG1", "BG2", "G")
                d.travel("L", offset=-.75)
                self._finish(d)
                self.assertTrue(self.game.catalog.available("ruins-3", self.game.profile.completed))

    def _west_wing(self, d, *, reverse):
        if reverse:
            d.hops("FG2", "FG1", "F")
            d.travel("E")
            d.travel("D")
            d.hops("CD4", "CD3", "CD2", "CD1", "C")
            self._west_bonus(d)
            d.travel("B")
        else:
            d.travel("C")
            self._west_bonus(d)
            d.hops("CD1", "CD2", "CD3", "CD4", "D")
            d.travel("E")
            d.travel("F")
            d.hops("FG1", "FG2", "G")

    def _west_bonus(self, d):
        d.hops("CW1", "CW2", "CW3", "West")
        for dx in (0, -1, 1, 0):
            x, y = d.deck("West").origin[:2]
            d.walk(x + dx, y + 1)
        d.hops("CW3", "CW2", "CW1", "C")
        d.travel("C")

    def _east_wing(self, d, *, reverse):
        if reverse:
            d.hops("KG2", "KG1", "K")
            d.travel("East")
            d.travel("K")
            d.travel("J")
            d.travel("I")
            d.travel("H")
            d.travel("B")
        else:
            d.travel("H")
            d.travel("I")
            d.travel("J")
            d.travel("K")
            d.travel("East")
            d.travel("K")
            d.hops("KG1", "KG2", "G")

    def test_respawn_keeps_keys_and_reset_clears_timers_and_projectiles(self):
        catalog = self.game.catalog
        self.assertFalse(catalog.available("ruins-1", {"islands-1", "islands-2"}))
        self.assertFalse(catalog.available("ruins-2", {"islands-1", "islands-2",
                                                      "islands-3"}))
        d = self.play("ruins-2")
        key = d.level.goals[0]
        d.stage.stand_on(d.markers["E"])
        d.stage.frame("w")
        self.assertEqual(self.game.progress.objectives, {"moss"})
        self.assertTrue(key.root.is_hidden())
        checkpoint = self.game.progress.last_checkpoint
        spike = d.mechanisms.spikes[1]
        d.stage.stand_on(d.markers["DE"], x=spike.center[0], y=spike.center[1])
        for _ in range(310):
            d.stage.frame()
            if self.game.death is not None:
                break
        self.assertEqual(self.game.progress.hits, 1)
        d.stage.wait(1.0)
        self.assertIsNone(self.game.death)
        self.assertEqual(self.game.progress.last_checkpoint, checkpoint)
        self.assertIs(d.player.support, d.deck("E"))
        self.assertEqual(self.game.progress.objectives, {"moss"})
        self.assertTrue(key.root.is_hidden())
        launcher = d.mechanisms.launchers[0]
        launcher.update(launcher.cooldown, ())
        shot = launcher.shots[-1].node
        d.stage.restart_with_key()
        self.assertFalse(self.game.progress.objectives)
        self.assertFalse(key.root.is_hidden())
        self.assertTrue(shot.is_empty())

        d = self.play("ruins-3")
        m = d.mechanisms
        plate = m.plates[0]
        d.stage.stand_on(d.markers["E"])
        d.stage.frame("w")
        d.stage.wait(1)
        self.assertTrue(all(bridge.bounds for bridge in m.bridges.values()))
        d.stage.wait(7.5)
        self.assertLess(plate.remaining, 1.45)
        d.stage.wait(2)
        self.assertTrue(all(bridge.bounds is None for bridge in m.bridges.values()))
        x, y = d.deck("E").origin[:2]
        d.walk(x + 1.7, y)
        d.walk(x, y)
        d.frame()
        self.assertTrue(all(bridge.bounds for bridge in m.bridges.values()))
        launcher = m.launchers[-1]
        launcher.update(launcher.cooldown, ())
        shot = launcher.shots[-1].node
        old_level = d.level.root
        self.game.load_level("islands-1")
        self.assertTrue(old_level.is_empty())
        self.assertTrue(shot.is_empty())

    def test_wind_temple_from_spawn_to_summit(self):
        d = self.play("ruins-3")
        d.travel("SouthEast")
        d.hops("AB-north1", "AB-north2", "B", "LiftEast", "C")
        d.travel("NorthEast")
        d.travel("D")
        d.spring("SpringWest", "LandingWest")
        d.hops("DE-west1", "DE-west2", "NorthWest")
        d.travel("E")
        d.hops("EBonus1", "EBonus2", "Bonus")
        x, y = d.deck("Bonus").origin[:2]
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, 0)):
            d.walk(x + dx, y + dy)
        d.hops("EBonus2", "EBonus1", "E")
        d.travel("E")
        d.hops("EF-bridge1", "EF-bridge2", "EF-bridge3", "EF-bridge4",
               "SouthWest", "EF-east1", "EF-east2", "F")
        d.travel("EastBase")
        d.hops("LiftHigh", "G")
        d.travel("GH-start")
        d.hops("GH-jump", "GH-beam")
        d.travel("GH-beam", offset=4.8)
        d.hops("GH-rest")
        d.travel("UpperEast")
        d.hops("GH-west1", "GH-west2", "GH-west3", "H")
        d.travel("H")
        d.travel("HI-road", offset=-3.13)
        d.hops("HI-drop1", "HI-drop2")
        d.spring("SpringSummit", "I", jump=True)
        self._finish(d)
        self.assertIsNone(self.game.app.next_level())

    def _jump_attempt(self, d, name, x, y, target, frames=60):
        d.stage.stand_on(d.markers[name], x=x, y=y)
        height = d.player.position.z
        top = height
        touched = set()
        for i in range(frames):
            d.stage.frame(d.controls(*target), jump=i == 0)
            touched.add(d.player.support)
            top = max(top, d.player.position.z)
        return touched, top - height

    def test_blockades_resist_direct_jumps_and_edge_routes(self):
        for course in self.game.catalog.courses.values():
            if course.biome == "ruins":
                self._assert_routes_separated(course)
        d = self.play("ruins-1")
        # У активной полосы даже стопы на самом краю дорожки задевают шипы.
        trap = d.mechanisms.spikes[0]
        lane = d.deck("BC")
        x, y, z = trap.center
        fringe = y + lane.size[1] / 2 + settings.PLAYER_RADIUS - .04
        body = PLAYER_BOUNDS.translated((x, fringe, z))
        trap.update(trap.safe + trap.warning - trap.phase + .01)
        self.assertTrue(trap.hits(body))
        # Старт у самой кромки полосы, прыжок начинается до первого контакта.
        d.mechanisms.clock = trap.safe + trap.warning - trap.phase + .03
        self._jump_attempt(d, "BC", trap.box.maximum[0] + .36, fringe,
                           (trap.box.minimum[0] - 3, fringe))
        self.assertEqual(self.game.progress.hits, 1)

        d = self.play("ruins-1")
        doorway = d.mechanisms.doors[0]
        x = doorway.home.minimum[0] - settings.PLAYER_RADIUS - .03
        y = d.deck("EF-landing").origin[1] + .98
        self._jump_attempt(d, "EF-landing", x, y, (x + 7, y))
        self.assertLess(d.player.position.x, doorway.home.minimum[0])
        self.assertEqual(doorway.lift, 0)

        d = self.play("ruins-1")
        f, g = d.deck("F"), d.deck("G")
        # Паром у дальнего причала: разгон с выгодной кромки не заменяет переправу.
        ferry = d.deck("FG")
        ferry.elapsed = next(i / 120 for i in range(900)
                             if ferry.offset_at(i / 120) > ferry.amplitude - .02)
        touched, _ = self._jump_attempt(d, "F", f.origin[0], f.bounds.maximum[1] - .03,
                                        g.origin[:2])
        self.assertNotIn(g, touched)
        self.assertNotIn(ferry, touched)

        d = self.play("ruins-1")
        e, h = d.deck("E"), d.deck("H")
        touched, _ = self._jump_attempt(d, "E", e.origin[0], e.bounds.maximum[1] - .03,
                                        h.origin[:2])
        self.assertNotIn(h, touched)

        d = self.play("ruins-3")
        b, c = d.deck("B"), d.deck("C")
        lift = d.deck("LiftEast")
        lift.elapsed = next(i / 120 for i in range(900)
                            if lift.offset_at(i / 120) > lift.amplitude - .02)
        touched, rise = self._jump_attempt(d, "B", b.origin[0], b.bounds.maximum[1] - .03,
                                           c.origin[:2])
        self.assertNotIn(c, touched)
        self.assertNotIn(lift, touched)
        self.assertLess(rise, 1.71)

        d = self.play("ruins-2")
        # С бонусного острова у C нельзя срезать путь к западному ключу.
        west, key_room = d.deck("West"), d.deck("E")
        touched, _ = self._jump_attempt(d, "West", west.bounds.minimum[0] + .03,
                                        west.bounds.maximum[1] - .03, key_room.origin[:2])
        self.assertNotIn(key_room, touched)
        self.assertFalse(self.game.progress.objectives)

    def _assert_routes_separated(self, course):
        neighbors = [set() for _ in course.platforms]
        for a, b in course.links:
            neighbors[a].add(b)
            neighbors[b].add(a)
        limit = 4.812 + 2 * settings.PLAYER_RADIUS
        names = {index: name for name, index in course.landmarks.items()}
        for i, (x, y, w, length, z) in enumerate(course.platforms):
            close = {i}
            for _ in range(3):
                close |= set().union(*(neighbors[index] for index in close))
            for j in range(i + 1, len(course.platforms)):
                tx, ty, tw, tl, tz = course.platforms[j]
                if j in close or abs(z - tz) > .10:
                    continue
                gap = hypot(max(0, abs(x - tx) - (w + tw) / 2),
                            max(0, abs(y - ty) - (length + tl) / 2))
                self.assertGreater(gap, limit,
                                   f"{course.id}: {names[i]} → {names[j]}")

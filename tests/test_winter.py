"""Физика льда, контрольные маршруты и препятствия «Ледяных вершин»."""

import unittest
from math import ceil, hypot, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from panda3d.core import ClockObject, NodePath, PerspectiveLens, Point3

from main import ObstacleRun
from src import settings
from src.campaign import CampaignProgress, Catalog
from src.camera import CameraRig
from src.occlusion import CameraOcclusion
from src.physics import PLAYER_BOUNDS, Traction
from src.platforms import FallingPlatform, Platform
from src.player import Player
from src.winter import Icicle, WindZone
from test_factory import FactoryDriver


class WinterDriver(FactoryDriver):
    def controls(self, x, y):
        support = self.player.support
        surface = support.traction if support is not None else None
        if not (surface or self.player.icy_flight or any(self.player.wind_velocity)):
            return super().controls(x, y)
        px, py, _ = self.player.position
        dx, dy = x - px, y - py
        vx, vy = self.player.horizontal_velocity
        wx, wy = self.player.wind_velocity
        distance = hypot(dx, dy)
        if distance < .09 and hypot(vx + wx, vy + wy) < .66:
            return ""
        lookahead = .18 if surface and surface.kind == "ice" else .11
        if distance > 1:
            dx, dy = dx / distance, dy / distance
        steer = (dx - vx * lookahead * .53 - wx * .36,
                 dy - vy * lookahead * .53 - wy * .36)
        if distance > .09 and hypot(*steer) < .07:
            steer = tuple(value * 1.7 for value in steer)
        return super().controls(px + steer[0], py + steer[1])

    def walk(self, x, y, *, stops=None):
        for _ in range(520):
            if stops is not None and stops():
                return
            keys = self.controls(x, y)
            if not keys and hypot(x - self.player.position.x, y - self.player.position.y) < .14:
                return
            self.frame(keys)
        self.case.fail(f"Ходьба к {(x, y)} из {self.player.position}, "
                       f"опора {getattr(self.player.support, 'origin', None)}")

    def cross(self, *names):
        for name in names:
            destination = self.deck(name)
            self.walk(*destination.origin[:2])
            self.case.assertIs(self.player.support, destination, name)

    def landing(self, aim, target):
        for _ in range(125):
            if self.player.grounded:
                break
            self.frame(self.controls(*aim))
        self.case.assertIs(self.player.support, target,
                           f"Приземление {target.origin}, позиция {self.player.position}, "
                           f"цель {aim}")

    def ice_hop(self, name):
        source, target = self.player.support, self.deck(name)
        sx, sy, _ = source.origin
        tx, ty, tz = target.origin
        delta = (tx - sx, ty - sy)
        # Диагональ требует подхода к углу, а не только к одной кромке.
        maximum = max(abs(value) for value in delta)
        direction = tuple(value / maximum for value in delta)
        edge = tuple(origin + value * (width / 2 - .20)
                     for origin, value, width in zip((sx, sy), direction, source.size))
        tolerance = .38 if isinstance(source, FallingPlatform) else .24
        self.walk(*edge, stops=lambda: hypot(edge[0] - self.player.position.x,
                                             edge[1] - self.player.position.y) < tolerance)
        aim = tuple(origin - value * max(.08, width / 2 - .44)
                    for origin, value, width in zip((tx, ty), direction, target.size))
        self.case.assertIs(self.player.support, source, (name, self.player.position))
        if isinstance(source, FallingPlatform):
            self.case.assertEqual(source.state, "warning", (name, self.player.position))
        traps = [trap for trap in self.mechanisms.icicles
                 if abs(tz - trap.center[2]) < .02
                 and trap.footprint.minimum[0] <= tx <= trap.footprint.maximum[0]
                 and trap.footprint.minimum[1] <= ty <= trap.footprint.maximum[1]]
        if traps:
            self.wait(lambda: all(trap.elapsed < .53 for trap in traps))
        # Не начинаем подъём с нулевой скоростью на льду в миллиметрах от края.
        if source.traction and source.traction.kind == "ice" and (
                hypot(*self.player.horizontal_velocity) < 1.1):
            for _ in range(4):
                self.frame(self.controls(*aim))
        self.frame(self.controls(*aim), jump=True)
        self.landing(aim, target)

    def gate(self):
        plate = self.mechanisms.plates[0]
        self.walk(0, plate.root.get_y() + plate.platform.origin[1])
        self.case.assertTrue(plate.active)
        self.cross("G")

    def trap_cross(self, trap, axis, sign):
        x, y, _ = trap.center
        goal = [x, y]
        box = trap.footprint if isinstance(trap, Icicle) else trap.box
        near, far = (box.minimum, box.maximum) if sign > 0 else (box.maximum, box.minimum)
        goal[axis] = near[axis] - sign * .85
        self.walk(*goal)
        goal[axis] = far[axis] + sign * .65
        elapsed = (lambda: trap.elapsed) if isinstance(trap, Icicle) else (
            lambda: (self.mechanisms.clock + trap.phase) % trap.period)
        self.wait(lambda: elapsed() < .76)
        self.walk(*goal)


class WinterComponents(unittest.TestCase):
    def test_inertia_snow_air_wind_and_frame_rate(self):
        results = []
        for fps in (30, 60, 144):
            with self.subTest(fps=fps):
                root = NodePath("table")
                ice = Platform(root, 0, (0, 0, 0), (60, 20))
                snow = Platform(root, 1, (40, 0, 0), (20, 20))
                ice.traction = Traction("ice", 1, 24, 8.5)
                snow.traction = Traction("snow", .7, 42, 42)
                actor = Player(root, ice)
                camera = CameraRig(root.attach_new_node("camera"), Point3(), 60)
                camera.node.set_hpr(0, 0, 0)
                actor.respawn((0, 0, 0), ice)
                count = ceil(1 / fps / settings.MAX_PHYSICS_STEP)
                dt = 1 / fps / count

                def step(movement=(0, 0), wind=(0, 0), jump=False):
                    actor.step(dt, movement, jump, (ice, snow), wind=wind)

                step((1, 0))
                self.assertLessEqual(hypot(*actor.horizontal_velocity), .30)
                for _ in range(fps * count):
                    step(camera.movement(1, 0))
                camera.node.set_h(90)
                step(camera.movement(1, 0))
                self.assertGreater(actor.horizontal_velocity[0], 5.4)
                self.assertLess(abs(actor.horizontal_velocity[1]), .2)
                for _ in range(fps // 3 * count):
                    step((1, 0))
                start = actor.position
                # После отпускания ввода поворот камеры не меняет мировую скорость.
                camera.node.set_h(180)
                for _ in range(fps * count):
                    step(camera.movement(0, 0))
                braking = actor.position.x - start.x
                self.assertTrue(1.875 < braking < 3.125)
                self.assertAlmostEqual(actor.position.y, start.y)
                for _ in range(fps * count):
                    step((1, 0))
                start = actor.position.x
                step((1, 0), (0, 4.7), jump=True)
                while not actor.grounded:
                    step((1, 0), (0, 4.7))
                jump = actor.position.x - start
                drift = actor.position.y
                self.assertGreater(jump, 4.7)
                self.assertGreater(drift, .65)
                actor.respawn((29, 0, 0), ice)
                for _ in range(fps * count):
                    step((1, 0))
                self.assertIs(actor.support, snow)
                self.assertAlmostEqual(actor.horizontal_velocity[0], settings.MOVE_SPEED * .7, places=5)
                actor.respawn((40, 0, 0), snow)
                for _ in range(fps * count):
                    step((1, 0), (0, 4.7))
                self.assertAlmostEqual(actor.position.x - 40, 4.775, delta=.07)
                self.assertAlmostEqual(actor.wind_velocity[1], 1.49, delta=.02)
                self.assertGreater(actor.position.y, 1)
                start = actor.position.x
                step((1, 0), jump=True)
                while not actor.grounded:
                    step((1, 0))
                results.append((braking, jump, drift, actor.position.x - start))
        for measured in results[1:]:
            for actual, expected in zip(measured, results[0]):
                self.assertAlmostEqual(actual, expected, delta=.055)
        print(f"30/60/144 FPS, лёд торможение/прыжок/снос, снег прыжок: {results}")

    def test_weather_and_fragile_ice_phases(self):
        root = NodePath("weather")
        ground = PLAYER_BOUNDS
        wind = WindZone(root, center=(0, 0, 1), size=(4, 4, 4),
                        direction=(1, 0), strength=4, period=4, duration=1,
                        warning=.6, ground=False)
        self.assertEqual(wind.force(ground, True), (0, 0))
        self.assertEqual(wind.force(ground, False), (4, 0))
        self.assertEqual(wind.force(ground.translated((5, 0, 0)), False), (0, 0))
        wind.update(3.55)
        self.assertEqual(wind.state, "warning")
        self.assertEqual(wind.force(ground, False), (0, 0))
        icicle = Icicle(root, center=(0, 0, 0), size=(2, 2), safe=1, warning=.6)
        icicle.update(1.3)
        self.assertEqual(icicle.state, "warning")
        self.assertFalse(icicle.hits(ground))
        icicle.update(icicle.period - .03)
        self.assertTrue(icicle.hits(ground))
        icicle.update(icicle.period + .01)
        self.assertTrue(icicle.cluster.is_hidden())
        floe = FallingPlatform(root, 0, (0, 0, 0), (2, 2),
                                ice=True, break_after=1.1, recovery=2)
        self.assertTrue(floe.arm())
        self.assertFalse(floe.arm())
        floe.update(1.09, ground)
        self.assertEqual(floe.state, "warning")
        floe.update(.02, ground)
        self.assertEqual(floe.state, "falling")
        floe.update(2, ground)
        self.assertIsNone(floe.bounds)
        floe.update(2, ground.translated((0, 0, 3)))
        self.assertEqual(floe.bounds, floe.home_bounds)
        self.assertTrue(floe.cracks.is_hidden())

    def test_icicles_fade_without_warning_or_collision_changes(self):
        root = NodePath("table")
        camera = root.attach_new_node("camera")
        camera.set_z(.75)
        lens = PerspectiveLens()
        lens.set_fov(60)
        ice = Icicle(root, center=(0, 3, 0), size=(3, 1.8), safe=1, warning=.6)
        fade = CameraOcclusion(SimpleNamespace(root=root, platforms=()))
        self.addCleanup(fade.close)
        ice.update(ice.period - .03)
        bounds = ice.bounds
        for _ in range(32):
            fade.update(camera, lens, Point3(0, 6, 0), None, 1 / 120)
        self.assertAlmostEqual(ice.cluster.get_color_scale().w,
                               settings.OCCLUSION_ALPHA, delta=.002)
        self.assertEqual(ice.mark.get_color_scale().w, 1)
        self.assertEqual(ice.bounds, bounds)
        ice.update(ice.period + .01)
        for _ in range(75):
            fade.update(camera, lens, Point3(0, 6, 0), None, 1 / 120)
        self.assertEqual(ice.cluster.get_color_scale().w, 1)


class WinterRuns(unittest.TestCase):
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
        order = self.game.catalog.order
        self.game.profile = CampaignProgress(completed=set(order[:order.index(level)]))
        self.game.app._return_to_main()
        self.game.load_level(level)
        self.game.app.play()
        return WinterDriver(self)

    def results(self, d):
        d.finish()
        p = self.game.progress
        self.assertEqual(len(p.checkpoints), 4)
        self.assertTrue(self.game.result.saved)
        print(f"{d.level.course.number}: {p.elapsed:.2f} s, {p.coins} coins, "
              f"{len(p.checkpoints)} checkpoints, {self.game.result.medal}")

    def test_frost_trail_keyboard_route(self):
        d = self.play("ice-1")
        d.cross("ABice", "ABsnow", "B")
        for name in ("BC1", "BC2", "C"):
            d.ice_hop(name)
        d.cross("C")
        d.wait(lambda: abs(self.game.camera_rig.movement(0, 1)[0]) < .06)
        d.cross("CDnorth", "CDturn1", "CDwest", "CDturn2", "CDexit", "D")
        for name in ("DE1", "DE2", "DE3", "DE4", "E"):
            d.ice_hop(name)
        for trap in d.mechanisms.icicles[:3]:
            d.trap_cross(trap, 0, -1)
        d.cross("F")
        d.gate()
        d.cross("GH1", "GH2", "GH3", "GH4", "H")
        spikes = d.mechanisms.spikes
        for trap in (spikes[0], d.mechanisms.icicles[-1], spikes[1]):
            d.trap_cross(trap, 0, 1)
        d.cross("I", "IJrunway")
        d.ice_hop("J")
        self.results(d)
        self.assertTrue(self.game.catalog.available("ice-2", self.game.profile.completed))

    def test_two_keyboard_routes_through_each_field(self):
        paths = (
            ("B3 C2 D2 E2 E3", "A2 B2 C2 C3 D3 E4 F4", "A4 B4 C4 D3 E3 F4 G4"),
            ("B4 C3 D4 E3", "B4 B5 C5 D4 E4 F4", "B3 C2 D1 E2 F2 G3 G4"),
        )
        for choices in paths:
            with self.subTest(choices=choices):
                d = self.play("ice-2")
                for field, path in enumerate(choices, 1):
                    for cell in path.split():
                        try:
                            d.ice_hop(f"{field}{cell}")
                        except AssertionError as error:
                            self.fail(f"Поле {field}, цель {cell}. {error}")
                    if field < 3:
                        d.cross(f"Bank{field}", f"{field+1}A3")
                d.cross("FinalIce")
                d.ice_hop("FinalSnow")
                d.ice_hop("Goal")
                self.results(d)

    def test_summit_keyboard_route(self):
        d = self.play("ice-3")
        for name in ("AB1", "AB2", "AB3", "B"):
            d.ice_hop(name)
        d.cross("B", "BCwind", "BCrefuge")
        for name in ("BCshelf", "C"):
            d.ice_hop(name)
        d.cross("CDentry")
        launch = d.deck("Spring")
        for _ in range(120):
            if d.player.vertical_speed > settings.SPRING_SPEED - .4:
                break
            d.frame(d.controls(launch.origin[0] - 1, launch.origin[1]))
        d.landing((12.75, 28), d.deck("CDlanding"))
        d.cross("CDsnow", "D", "DEstart")
        for name in ("DE1", "DE2", "DE3", "DE4", "DE5", "E"):
            d.ice_hop(name)
        d.intercept("Ferry", (1, 1))
        d.intercept("Lift")
        d.intercept("FDock")
        d.cross("F")
        for name in ("FG1", "FG2", "FG3", "FG4", "G"):
            d.ice_hop(name)
        d.trap_cross(d.mechanisms.icicles[-1], 0, 1)
        d.cross("GHrefuge")
        d.trap_cross(d.mechanisms.spikes[0], 0, 1)
        for name in ("GHstep1", "H"):
            d.ice_hop(name)
        d.cross("HIbridge")
        for name in ("HI1", "HI2", "HIrest"):
            d.ice_hop(name)
        d.intercept("HIlift", (1, 1))
        d.intercept("I")
        self.results(d)

    def test_no_shortcuts_unlock_and_occluder_cleanup(self):
        catalog = Catalog()
        completed = set(catalog.order[:8])
        self.assertFalse(catalog.available("ice-1", completed))
        self.assertTrue(catalog.available("ice-1", completed | {"machines-3"}))
        d = self.play("ice-1")
        for a, b in zip(("D", "DE1", "DE2", "DE3"), ("DE2", "DE3", "DE4", "E")):
            self.assertGreater(d.deck(a).bounds.minimum[0] - d.deck(b).bounds.maximum[0], 5.37)
        door = d.mechanisms.doors[0]
        d.stage.stand_on(d.markers["FGpath"], x=.70, y=54.7)
        for frame in range(90):
            d.stage.frame(d.controls(.70, 59), jump=frame == 0)
        self.assertFalse(d.mechanisms.plates[0].active)
        self.assertLess(d.player.position.y, door.home.minimum[1])
        root = d.level.root
        for name in ("falling-icicles", "frozen-waterfall", "snow-fir", "snow-ledge"):
            self.assertTrue(root.find(f"**/{name}").has_tag("camera-fade"), name)
        d = self.play("ice-2")
        self.assertTrue(root.is_empty())
        tiles = [platform for name, platform in ((n, d.deck(n)) for n in d.markers)
                 if name[0].isdigit()]
        self.assertTrue(all(2 * 4.45 - deck.size[1] > 5.37 for deck in tiles))
        d = self.play("ice-3")
        e, lift, ferry, rest, summit = map(d.deck, ("E", "Lift", "Ferry", "HIrest", "I"))
        self.assertGreater(lift.bounds.minimum[1] - e.bounds.maximum[1], 5.37)
        self.assertGreater(d.deck("FDock").origin[2] - ferry.origin[2], 4.67)
        self.assertGreater(summit.origin[2] - rest.origin[2], 4.67)
        self.assertGreater(d.deck("CDlanding").origin[2] - d.deck("Spring").origin[2],
                           1.69)
        for start, finish in zip(("F", "FG1", "FG2", "FG3"),
                                 ("FG2", "FG3", "FG4", "G")):
            a, b = d.deck(start), d.deck(finish)
            drop = a.origin[2] - b.origin[2]
            reach = settings.AIR_MOVE_SPEED * (
                settings.JUMP_SPEED + sqrt(settings.JUMP_SPEED ** 2 + 2 * settings.GRAVITY * drop)
            ) / settings.GRAVITY
            self.assertGreater(b.bounds.minimum[0] - a.bounds.maximum[0],
                               reach + 2 * settings.PLAYER_RADIUS)

    def test_icicle_death_freezes_on_pause_and_restart_clears_weather(self):
        d = self.play("ice-1")
        trap = d.mechanisms.icicles[0]
        d.stage.begin()
        d.stage.stand_on(d.markers["EFpath"], x=trap.center[0], y=trap.center[1])
        d.mechanisms.clock = trap.period - trap.phase - .12
        d.stage.wait(.08)
        self.assertEqual(self.game.progress.hits, 1)
        self.assertIsNotNone(self.game.death)
        self.game.messenger.send("escape")
        before = d.mechanisms.clock
        d.stage.wait(.25)
        self.assertEqual(d.mechanisms.clock, before)
        self.game.messenger.send("escape")
        d.stage.wait(1)
        self.assertEqual(self.game.progress.hits, 1)
        self.assertIs(d.player.support, d.level.start)
        d.stage.restart_with_key()
        self.assertEqual(self.game.progress.hits, 0)
        self.assertIsNone(self.game.death)
        self.assertLess(d.mechanisms.clock, .06)

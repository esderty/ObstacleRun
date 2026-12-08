"""Проверки вулканических секций и сквозные маршруты с WASD, Space и E."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from panda3d.core import ClockObject, NodePath, PerspectiveLens, Point3

from main import ObstacleRun
from src import settings
from src.campaign import CampaignProgress, CampaignStore
from src.occlusion import CameraOcclusion
from src.physics import PLAYER_BOUNDS
from src.platforms import FallingPlatform, Platform
from src.results import Medal, Records
from src.screens import Screen
from src.volcano import EscapeSection, Geyser, HeatedDeck
from src.winter import Icicle
from test_factory import FactoryDriver


class VolcanoDriver(FactoryDriver):
    def _regions(self, axis, row, height):
        yield from super()._regions(axis, row, height)
        for kind, traps in (("geyser", self.mechanisms.geysers),
                            ("rock", self.mechanisms.rocks)):
            for trap in traps:
                box = trap.box if kind == "geyser" else trap.footprint
                if (abs(trap.center[2] - height) < .15 and
                        box.minimum[1-axis] - .28 <= row <= box.maximum[1-axis] + .28):
                    yield box.minimum[axis] - .46, box.maximum[axis] + .46, kind, trap

    def _clear(self, kind, hazard, duration, axis, sign):
        if kind in ("rock", "geyser"):
            return hazard.elapsed + duration < hazard.safe + hazard.warning - .04
        if kind == "spike":
            phase = (self.mechanisms.clock + hazard.phase) % hazard.period
            return phase + duration < hazard.safe + hazard.warning - .04
        return super()._clear(kind, hazard, duration, axis, sign)

    def travel(self, name, offset=0):
        target = self.deck(name)
        start = list(self.player.position)
        point = list(target.origin[:2])
        axis = int(abs(point[1] - start[1]) > abs(point[0] - start[0]))
        cross = 1 - axis
        point[axis] += offset
        lane = start[:2]
        lane[cross] = point[cross]
        self.walk(*lane)
        sign = 1 if point[axis] >= start[axis] else -1
        regions = self._regions(axis, point[cross], start[2])
        for low, high, kind, trap in sorted(regions, key=lambda zone: (
                zone[0] if sign > 0 else -zone[1])):
            entry, exit = (low, high) if sign > 0 else (high, low)
            if (exit - self.player.position[axis]) * sign <= .04 or (
                    (entry - point[axis]) * sign >= -.04):
                continue
            approach = point[:]
            approach[axis] = entry
            if (entry - self.player.position[axis]) * sign > 0:
                self.walk(*approach)
            end = min(exit, point[axis]) if sign > 0 else max(exit, point[axis])
            belt = self.mechanisms.conveyors.get(self.player.support)
            belt_speed = belt.velocity[axis] * sign if belt else 0
            duration = (abs(end - entry) + .13) / (settings.MOVE_SPEED + belt_speed) + .06
            for _ in range(400):
                if self._clear(kind, trap, duration, axis, sign):
                    break
                self.frame(self.controls(*approach))
            else:
                self.case.fail(f"Нет безопасного окна {kind} у {approach}")
            approach[axis] = end
            self.walk(*approach)
        self.walk(*point)
        self.case.assertIs(self.player.support, target, (name, self.player.position))


class VolcanoComponents(unittest.TestCase):
    def test_geyser_and_rock_warning_collision_and_reuse(self):
        root = NodePath("table")
        body = PLAYER_BOUNDS
        jet = Geyser(root, center=(0, 0, 0), size=(2, 1, 3.5),
                     cycle=(1, .6, .7, .3))
        for clock, state in ((0, "safe"), (1.1, "warning"), (1.7, "active"),
                             (2.4, "fade"), (2.7, "safe")):
            jet.update(clock)
            self.assertEqual(jet.state, state)
            self.assertEqual(jet.hits(body), state == "active")
        rock = Icicle(root, center=(0, 0, 0), size=(2, 2), safe=1, warning=.6, rock=True)
        rock.update(1.2)
        self.assertEqual(rock.state, "warning")
        self.assertFalse(rock.hits(body))
        rock.update(rock.period - .03)
        self.assertTrue(rock.hits(body))
        rock.update(rock.period + .01)
        self.assertTrue(rock.cluster.is_hidden())
        self.assertEqual(root.find_all_matches("**/falling-rock").get_num_paths(), 1)
        screen_jet = Geyser(root, center=(0, 3, 0), size=(2, 1, 3.5),
                            cycle=(1, .6, .7, .3))
        screen_jet.update(1.7)
        camera = root.attach_new_node("camera")
        camera.set_z(1)
        lens = PerspectiveLens()
        lens.set_fov(60)
        fade = CameraOcclusion(SimpleNamespace(root=root, platforms=()))
        self.addCleanup(fade.close)
        for _ in range(32):
            fade.update(camera, lens, Point3(0, 6, 0), None, 1 / 120)
        self.assertAlmostEqual(screen_jet.jet.get_color_scale().w,
                               settings.OCCLUSION_ALPHA, delta=.002)
        self.assertEqual(screen_jet.mark.get_color_scale().w, 1)
        self.assertTrue(screen_jet.hits(body.translated((0, 3, 0))))

    def test_heat_persists_through_hops_and_cools_off_deck(self):
        root = NodePath("table")
        platform = Platform(root, 0, (0, 0, 0), (2, 2))
        heated = HeatedDeck(platform, limit=1.5)
        heated.advance(1.1, platform, PLAYER_BOUNDS)
        self.assertEqual(heated.state, "warning")
        heated.advance(.82, None, PLAYER_BOUNDS.translated((0, 0, 1.24)))
        self.assertAlmostEqual(heated.heat, 1.1)
        heated.advance(.45, platform, PLAYER_BOUNDS)
        self.assertTrue(heated.hits(PLAYER_BOUNDS))
        self.assertEqual(platform.bounds, platform.home_bounds)
        heated.advance(.9, None, PLAYER_BOUNDS.translated((4, 0, 0)))
        self.assertGreater(heated.heat, 1)
        heated.advance(4, None, PLAYER_BOUNDS.translated((4, 0, 0)))
        self.assertEqual(heated.state, "safe")

    def test_section_timer_geometry_and_collapse_order(self):
        root = NodePath("table")
        anchor = Platform(root, 0, (0, 0, 1), (2, 2))
        floors = [FallingPlatform(root, i, (i * 3, 0, 1), (2, 2))
                  for i in (1, 2)]
        section = EscapeSection(root, [anchor, *floors], checkpoint=0, delay=1,
                                interval=.8, collapse=(1, 2),
                                lava=dict(center=(4, 0), size=(8, 4), initial=-2,
                                          maximum=1.5, speed=1, delay=.5))
        section.advance(2, anchor, {}, None)
        self.assertEqual(section.lava.height, -2)
        section.advance(1.1, floors[0], {}, None)
        self.assertAlmostEqual(section.lava.height, -1.4)
        self.assertEqual([deck.state for deck in floors], ["warning", "ready"])
        section.advance(.75, None, {}, None)
        self.assertEqual(floors[1].state, "warning")
        section.advance(3, None, {}, None)
        self.assertTrue(section.lava.hits(PLAYER_BOUNDS.translated((3, 0, 1))))
        self.assertFalse(section.lava.hits(PLAYER_BOUNDS.translated((3, 0, 1.6))))
        section.reset()
        self.assertEqual([deck.state for deck in floors], ["ready", "ready"])
        self.assertAlmostEqual(section.lava.bounds.maximum[2], -2)


class VolcanoRuns(unittest.TestCase):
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
        self.game.app.play(level)
        return VolcanoDriver(self)

    def finish(self, d, checkpoints):
        d.finish()
        self.assertEqual(len(self.game.progress.checkpoints), checkpoints)
        self.assertTrue(self.game.result.saved)
        print(f"{d.level.course.number}: {self.game.progress.elapsed:.2f} s, "
              f"{self.game.progress.coins} coins, {checkpoints} checkpoints, "
              f"sections {[round(s.elapsed, 2) for s in d.mechanisms.sections]}")

    def test_ash_valley_full_route(self):
        d = self.play("fire-1")
        d.travel("B")
        d.hops("BC1", "BC2", "BC3", "BC4", "C")
        d.travel("D")
        d.travel("DDock")
        d.intercept("Ferry", (0, -1))
        d.intercept("EDock")
        d.travel("E")
        d.travel("F")
        d.travel("G")
        d.hops("GH1", "GH2", "GHrest", "GH3", "GH4", "H")
        d.travel("I")
        d.travel("IJrun")
        d.hops("IJstep", "J")
        self.finish(d, 4)

    def test_crater_full_route(self):
        d = self.play("fire-2")
        d.hops("AB1", "AB2", "AB3", "B", "BC1", "BC2", "BC3", "C")
        d.travel("CDfire", -6)
        d.hops("CDstep", "D")
        d.travel("Ddock")
        d.intercept("DLift", (0, -1))
        d.intercept("Edeck")
        d.travel("E")
        d.travel("Edock")
        d.intercept("ELift", (1, 1))
        d.intercept("Fdock")
        d.travel("F")
        d.travel("FGrock", 1.51)
        d.hops("FG1", "FG2", "FG3", "G")
        d.travel("Gdock")
        d.intercept("GFerry", (0, 1))
        d.intercept("GLift")
        d.intercept("H")
        d.travel("Hfire", 3.85)
        d.spring("Spring", "Ilanding")
        d.travel("I")
        d.hops("IJ1", "IJ2", "IJ3", "IJ4", "IJ5", "J")
        d.travel("JKfire", -3.1)
        d.hops("JKdock")
        d.intercept("KLift", (0, -1))
        d.intercept("K")
        self.finish(d, 3)

    def test_escape_full_route_and_campaign_state(self):
        d = self.play("fire-3")
        self.game.profile.records["ruins-1"] = Records(95, 4, Medal.SILVER, 1)
        self.game.profile.records["ruins-1@2"] = Records(96, 7, Medal.BRONZE, 1)
        d.use("A")
        d.travel("GateRun", 1.69)
        d.hops("AB1", "AB2", "AB3", "AB4", "B")
        d.travel("BCfire2", 2.45)
        d.hops("BCledge", "C")
        d.travel("CDlow")
        d.hops("CDshelf", "CDrise")
        d.travel("CDcorner")
        d.travel("CDdock")
        d.intercept("Ferry1", (0, 1))
        d.intercept("Darrival")
        d.travel("D")
        d.travel("E")
        d.travel("EastDock")
        d.intercept("OrbitEast", (0, -1))
        d.intercept("OrbitWest")
        d.intercept("WestDock")
        d.travel("EFcorner")
        d.travel("F")
        d.travel("G")
        d.hops("GH1", "GH2", "GH3", "GH4", "GH5", "GHcorner")
        d.travel("GHlow")
        d.hops("GHmid", "GHhigh")
        d.travel("H")
        d.travel("HIledge", 6.6)
        d.hops("HIstep1")
        d.travel("HIstep1", 4.7)
        d.hops("HIstep2")
        d.travel("HIcorner")
        d.travel("I")
        d.travel("IDock")
        d.intercept("FerryFinal", (0, 1))
        d.intercept("LiftFinal")
        d.intercept("Jdock")
        d.travel("J")
        self.finish(d, 3)
        d.stage.wait(1.3)
        self.assertIs(self.game.app.current, Screen.CAMPAIGN_COMPLETE)
        profile = CampaignStore(self.game.store.path).load()
        self.assertTrue(profile.finished)
        count, medals, coins = profile.totals(self.game.catalog)
        self.assertEqual(count, 15)
        self.assertEqual(medals[Medal.SILVER], 1)
        self.assertEqual(sum(medals.values()), 2)
        self.assertEqual(coins, self.game.progress.coins + 7)
        self.game.app.level_select()
        self.assertTrue(self.game.profile.finished)
        self.assertIs(self.game.app.current, Screen.LEVELS)

    def test_sections_pause_respawn_reset_and_cleanup(self):
        d = self.play("fire-2")
        incomplete = set(self.game.catalog.order[:11])
        self.assertFalse(self.game.catalog.available("fire-1", incomplete))
        self.assertTrue(self.game.catalog.available("fire-1", incomplete | {"ice-3"}))
        self.assertGreater(d.deck("Ddock").bounds.minimum[0] -
                           d.deck("Edeck").bounds.maximum[0], 5.37)
        self.assertGreater(d.deck("H").origin[2] - d.deck("Gdock").origin[2], 1.69)
        self.assertGreater(d.deck("K").origin[2] - d.deck("JKdock").origin[2], 1.69)
        scene = CameraOcclusion(d.level)
        self.addCleanup(scene.close)
        visuals = {part.visual.get_name() for part in scene.parts.values()}
        self.assertTrue({"basalt-columns", "crater-rim", "lava-volume", "flame-jet",
                         "falling-rock"} <= visuals)
        for index, name in enumerate(("A", "E", "I")):
            section = d.mechanisms.sections[index]
            prior = d.mechanisms.sections[index - 1] if index else None
            d.stage.stand_on(d.markers[name])
            d.stage.frame("w")
            self.assertEqual(d.mechanisms.section, index)
            if prior is not None:
                prior.elapsed = 10
            section.started = True
            section.elapsed = 8
            d.stage.wait(.05)
            before = section.elapsed, section.lava.height
            self.game.messenger.send("escape")
            d.stage.wait(.22)
            self.assertEqual((section.elapsed, section.lava.height), before)
            self.game.messenger.send("escape")
            self.game._begin_death(falling=True)
            d.stage.wait(1)
            self.assertIs(d.player.support, d.deck(name))
            self.assertEqual(section.lava.height, section.lava.initial)
            self.assertFalse(section.lava.hits(d.player.bounds))
            self.assertTrue(all(deck.state == "ready" for deck in section.collapse))
            if prior is not None:
                self.assertEqual(prior.elapsed, 10)
        d.stage.restart_with_key()
        self.assertEqual(d.mechanisms.section, 0)
        self.assertTrue(all(not s.started for s in d.mechanisms.sections))
        root = d.level.root
        self.game.load_level("islands-1")
        self.assertTrue(root.is_empty())
        valley = self.play("fire-1")
        self.assertGreater(valley.deck("DDock").bounds.minimum[0] -
                           valley.deck("EDock").bounds.maximum[0], 5.37)
        escape = self.play("fire-3")
        first = escape.deck("OrbitEast")
        second = escape.deck("OrbitWest")
        self.assertGreater(escape.deck("EastDock").bounds.minimum[0] -
                           (second.center[0] + second.radius + second.size[0] / 2), 5.37)
        self.assertGreater(first.center[0] - first.radius - first.size[0] / 2 -
                           escape.deck("WestDock").bounds.maximum[0], 5.37)
        self.assertGreater(escape.deck("Jdock").origin[2] - escape.deck("IDock").origin[2],
                           4.67)

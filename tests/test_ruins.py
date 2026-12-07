"""Испытания механизмов руин и прохождение с реальными событиями ввода."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from panda3d.core import ClockObject, NodePath

from main import ObstacleRun
from src.campaign import CampaignProgress
from src.mechanisms import Door, Launcher, Spikes
from src.physics import Box
from test_campaign import RouteDriver


class MechanismTests(unittest.TestCase):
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
        return RouteDriver(self)

    def wait(self, driver, predicate, frames=360):
        for _ in range(frames):
            if predicate():
                return
            driver.frame()
        self.fail(f"Механизм не достиг нужного состояния у {driver.player.position}")

    def cross_spikes(self, driver, index, approach, exit):
        mechanisms = driver.level.mechanisms
        spikes = mechanisms.spikes[index]
        driver.walk(*approach)
        self.wait(driver, lambda: ((mechanisms.clock + spikes.phase)
                                  % spikes.period) < spikes.safe - .85)
        driver.walk(*exit)

    def test_broken_bridge_from_spawn_to_finish(self):
        driver = self.play("ruins-1")
        mechanisms = driver.level.mechanisms
        bridge = mechanisms.bridges["old-crossing"]
        self.assertIsNone(bridge.bounds)
        self.assertTrue(bridge.root.is_hidden())
        driver.hop(1)
        driver.walk(0, 12.8)
        driver.walk(0, 33.5)
        self.assertIs(driver.player.support, driver.level.platforms[3])
        driver.walk(3.9, 33.5)
        driver.hop(4)
        driver.walk(12.1, 38)
        driver.hop(5)
        driver.hop(6)
        driver.hop(7)
        self.cross_spikes(driver, 1, (36, 48.15), (36, 52.3))
        driver.hop(8)
        self.cross_spikes(driver, 2, (36, 59.6), (36, 62.7))
        for target in range(9, 20):
            driver.hop(target)
        self.cross_spikes(driver, 3, (56, 129.2), (56, 132.7))
        driver.hop(20)
        driver.finish()
        self.assertTrue(self.game.catalog.available("ruins-2", self.game.profile.completed))
        self.assertIn("ruins-1", self.game.store.load().completed)

    def test_maze_keys_in_both_orders_and_exit(self):
        for right_first in (False, True):
            with self.subTest(right_first=right_first):
                driver = self.play("ruins-2")
                driver.walk(0, 17)
                self.assertFalse(driver.level.finish.unlocked)
                if right_first:
                    driver.walk(12, 19.3)
                    driver.walk(23, 19.3)
                    driver.walk(23, 16)
                    driver.walk(32, 16)
                    driver.walk(32, 33.9)
                    self._amber(driver)
                    self.assertEqual(self.game.progress.objectives, {"amber"})
                    self._vault(driver)
                    driver.walk(0, 33.4)
                    driver.walk(-22, 33.4)
                    driver.walk(-22, 39)
                    driver.walk(-37, 39)
                else:
                    driver.walk(-14.9, 17)
                    driver.walk(-34, 17)
                    self.cross_spikes(driver, 0, (-34, 24.5), (-34, 28.1))
                driver.walk(-37, 35.5)
                driver.walk(-37, 39)
                driver.walk(-23, 39)
                driver.walk(-23, 33.2)
                driver.walk(0, 33.2)
                if not right_first:
                    self.assertEqual(self.game.progress.objectives, {"moss"})
                    driver.walk(32, 33.9)
                    self._amber(driver)
                    driver.walk(0, 33.5)
                self.assertEqual(self.game.progress.objectives, {"moss", "amber"})
                self.assertTrue(driver.level.finish.unlocked)
                driver.walk(0, 59)
                driver.finish()
                self.assertTrue(self.game.catalog.available("ruins-3", self.game.profile.completed))

    def _amber(self, driver):
        self.cross_spikes(driver, 1, (32, 34.6), (32, 38.6))
        self.cross_spikes(driver, 1, (32, 38.6), (32, 34.6))

    def _vault(self, driver):
        door = driver.level.mechanisms.doors[1]
        driver.walk(21.1, 37.3)
        driver.walk(21.1, 50)
        self.assertIs(driver.player.support, driver.level.platforms[14])
        driver.stage.wait(8)
        self.assertEqual(door.bounds, door.home)
        driver.walk(21.1, 47.4)
        self.wait(driver, lambda: door.lift > 2.0)
        driver.walk(21.1, 34)
        self.assertIs(driver.player.support, driver.level.platforms[10])

    def test_respawn_keeps_keys_and_reset_clears_timers_and_projectiles(self):
        catalog = self.game.catalog
        self.assertFalse(catalog.available("ruins-1", {"islands-1", "islands-2"}))
        self.assertFalse(catalog.available("ruins-2", {"islands-1", "islands-2",
                                                      "islands-3"}))
        driver = self.play("ruins-2")
        key = driver.level.goals[0]
        driver.stage.stand_on(4, x=-37, y=35.5)
        driver.stage.frame("w")
        self.assertEqual(self.game.progress.objectives, {"moss"})
        self.assertTrue(key.root.is_hidden())
        driver.stage.stand_on(6)
        driver.stage.frame()
        checkpoint = self.game.progress.last_checkpoint
        driver.stage.stand_on(4, x=-34, y=26.2)
        for _ in range(310):
            driver.stage.frame()
            if self.game.death is not None:
                break
        self.assertEqual(self.game.progress.hits, 1)
        driver.stage.wait(1.0)
        self.assertIsNone(self.game.death)
        self.assertEqual(self.game.progress.last_checkpoint, checkpoint)
        self.assertEqual(self.game.progress.objectives, {"moss"})
        self.assertTrue(key.root.is_hidden())
        launcher = driver.level.mechanisms.launchers[0]
        launcher.update(launcher.cooldown, ())
        shot = launcher.shots[-1].node
        driver.stage.restart_with_key()
        self.assertFalse(self.game.progress.objectives)
        self.assertFalse(key.root.is_hidden())
        self.assertTrue(shot.is_empty())

        driver = self.play("ruins-3")
        mechanisms = driver.level.mechanisms
        bridge = mechanisms.bridges["wind-bridge"]
        door = mechanisms.doors[0]
        driver.stage.stand_on(5, x=26.9, y=34)
        driver.stage.frame("w")
        driver.stage.wait(1)
        self.assertIsNotNone(bridge.bounds)
        self.assertGreater(door.lift, 3.3)
        driver.stage.wait(6)
        self.assertLess(mechanisms.plates[0].remaining, bridge.warning)
        self.assertFalse(bridge.root.is_hidden())
        driver.stage.wait(2)
        self.assertIsNone(bridge.bounds)
        self.assertTrue(bridge.root.is_hidden())
        self.assertEqual(door.bounds, door.home)
        driver.walk(25.1, 34)
        driver.walk(26.9, 34)
        driver.frame()
        self.assertIsNotNone(bridge.bounds)
        launcher = mechanisms.launchers[-1]
        launcher.update(launcher.cooldown, ())
        shot = launcher.shots[-1].node
        old_level = driver.level.root
        self.game.load_level("islands-1")
        self.assertTrue(old_level.is_empty())
        self.assertTrue(shot.is_empty())

    def test_wind_temple_from_spawn_to_summit(self):
        driver = self.play("ruins-3")
        for target in range(1, 6):
            driver.hop(target)
        driver.walk(26.9, 34)
        driver.walk(44.2, 34)
        self.cross_spikes(driver, 0, (44.2, 34), (55, 34))
        for target in range(8, 16):
            driver.hop(target)
        lift = driver.level.platforms[15]
        self.wait(driver, lambda: lift.offset >= lift.amplitude - .02)
        driver.hop(16)
        driver.hop(22)
        driver.walk(23.2, 34.8)
        driver.hop(16)
        driver.hop(17)
        driver.walk(-.35, 35.8)
        driver.hop(18)
        driver.walk(-15.9, 35.8)
        driver.hop(19)
        driver.hop(20)
        self.cross_spikes(driver, 1, (-17.8, 57.15), (-17.8, 60.8))
        driver.hop(21)
        driver.finish()
        self.assertIsNone(self.game.app.next_level())

"""Проверки экранов, паузы и сохранения параметров через Panda3D."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from panda3d.core import ClockObject, TextNode, load_prc_file_data
from panda3d.core import unload_prc_file

from main import ObstacleRun
from src.camera import CameraMode, SmartCameraSettings
from src.campaign import CampaignProgress
from src.character import Character
from src.display import Display, QUALITY_RANGES
from src.preferences import Preferences, PreferencesStore, Quality, VideoMode
from src.progress import RunProgress
from src.results import Medal, Records
from src.screens import Screen


LEGACY_RECORD = {
    "version": 1, "best_time": 75.57148836666697, "most_coins": 25,
    "best_medal": "silver", "completions": 1,
}


class SettingsStorageTests(unittest.TestCase):
    def test_roundtrip_missing_and_invalid_preferences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            store = PreferencesStore(path)
            defaults = Preferences()
            self.assertEqual(store.load(), defaults)
            path.write_bytes(b'{"resolution": [NaN]}')
            self.assertEqual(store.load(), defaults)
            self.assertEqual(path.read_bytes(), b'{"resolution": [NaN]}')
            options = Preferences(VideoMode((1920, 1080), True), False, 120,
                                  Quality.HIGH, 0.42, True, 1.2,
                                  CameraMode.ISOMETRIC)
            self.assertTrue(store.save(options))
            self.assertEqual(PreferencesStore(path).load(), options)
            self.assertEqual(list(path.parent.iterdir()), [path])
            invalid = json.loads(path.read_text(encoding="utf-8"))
            invalid["fps_limit"] = 9999
            path.write_text(json.dumps(invalid), encoding="utf-8")
            self.assertEqual(store.load(), defaults)

    def test_old_camera_mode_and_new_options_are_preserved_independently(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            store = PreferencesStore(path)
            old = replace(Preferences(), camera_mode=CameraMode.ORBIT,
                          camera_distance=1.2, quality=Quality.LOW)
            self.assertTrue(store.save(old))
            stored = json.loads(path.read_text(encoding="utf-8"))
            stored.pop("smart_camera")
            path.write_text(json.dumps(stored), encoding="utf-8")
            self.assertEqual(store.load(), old)
            stored["smart_camera"] = {"fov": 95, "height": True,
                                       "return_delay": -2, "auto_turn": False}
            path.write_text(json.dumps(stored), encoding="utf-8")
            upgraded = store.load()
            self.assertEqual(upgraded, replace(old, smart_camera=SmartCameraSettings(
                fov=95, auto_turn=False,
            )))
            self.assertTrue(store.save(upgraded))
            self.assertEqual(store.load(), upgraded)

    def test_bad_character_value_defaults_without_resetting_other_preferences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            store = PreferencesStore(path)
            other = replace(Preferences(), camera_mode=CameraMode.ORBIT, fps_limit=90)
            self.assertTrue(store.save(other))
            stored = json.loads(path.read_text(encoding="utf-8"))
            stored.pop("character")
            for value in (None, [], "UNKNOWN"):
                if value is not None:
                    stored["character"] = value
                path.write_text(json.dumps(stored), encoding="utf-8")
                self.assertEqual(store.load(), other)


class MenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        root = Path(temporary.name)
        cls.records_path = root / "records.json"
        cls.archive_path = root / "previous.json"
        archive = dict(LEGACY_RECORD, best_time=60.0)
        cls.archive_path.write_text(json.dumps(archive), encoding="utf-8")
        cls.options_path = root / "settings.json"
        config = load_prc_file_data("menu-test", "load-display p3tinydisplay")
        cls.addClassCleanup(unload_prc_file, config)
        cls.game = ObstacleRun(
            window_type="offscreen", record_path=cls.records_path,
            previous_record_path=cls.archive_path,
            preferences_path=cls.options_path,
        )
        cls.addClassCleanup(cls.game.destroy)
        cls.game.task_mgr.remove("igLoop")
        cls.game.clock.set_mode(ClockObject.M_non_real_time)
        cls.game.clock.set_dt(1 / 60)

    def setUp(self):
        self.app = self.game.app
        self.original_display = self.app.display
        self.addCleanup(self.restore_display)
        self.app.trial = None
        self.app.preferences = Preferences()
        self.app._apply_controls_and_rendering()
        self.app._return_to_main()
        self.options_path.unlink(missing_ok=True)
        course = self.game.level.course
        self.game.profile = CampaignProgress(
            {course.record_key: Records.from_json(LEGACY_RECORD)}, {course.id},
        )
        self.assertTrue(self.game.store.save(self.game.profile))

    def restore_display(self):
        self.app.display = self.original_display

    def click(self, title):
        self.game.menus.buttons[title].commandFunc(None)

    def start_game(self):
        self.click("Играть")
        self.assertIs(self.app.current, Screen.BIOMES)
        self.click("Выбрать")
        self.assertIs(self.app.current, Screen.LEVELS)
        self.click("Играть 1-1")

    def key(self, key):
        self.game.messenger.send(key)

    def frames(self, count):
        for _ in range(count):
            self.game.task_mgr.step()

    def active_tasks(self):
        return tuple(self.game.task_mgr.getTasksNamed("obstacle-run-update"))

    def test_character_selection_survives_reload_and_releases_the_preview(self):
        game = self.game
        picker = game.menus.character_picker
        self.assertEqual(picker.title.getText(), "Путешественник")
        self.assertEqual(picker.counter.getText(), "1 / 2")
        picker.left.commandFunc(None)
        self.assertEqual(picker.title.getText(), "Путешественница")
        self.assertEqual(picker.counter.getText(), "2 / 2")
        self.assertIs(game.player.character, Character.TRAVELLER)
        self.assertIs(self.app.store.load().character, Character.TRAVELWOMAN)
        self.app.preferences = self.app.store.load()
        buffer = picker.buffer
        self.start_game()
        self.assertIsNone(game.menus.character_picker)
        if buffer is not None:
            self.assertFalse(buffer.is_active())
            self.assertNotIn(buffer, game.graphics_engine.get_windows())
        self.assertIs(game.player.character, Character.TRAVELWOMAN)
        model = game.player.traveller
        game.progress.started = True
        game._begin_death(falling=True)
        self.frames(60)
        self.assertIsNone(game.death)
        self.assertIs(game.player.support, game.level.start)
        self.assertIs(game.player.traveller, model)
        game.reset_run()
        self.assertIs(game.player.traveller, model)
        self.app._return_to_main()
        self.assertIs(game.player.character, Character.TRAVELLER)
        picker = game.menus.character_picker
        self.assertEqual(picker.counter.getText(), "2 / 2")
        picker.right.commandFunc(None)
        self.assertIs(self.app.store.load().character, Character.TRAVELLER)

    def test_main_menu_buttons_demo_and_repeatable_start(self):
        app = self.app
        self.assertIs(app.current, Screen.MAIN)
        self.assertEqual(list(self.game.menus.buttons), [
            "Играть", "Рекорды", "Настройки", "Управление", "Об игре", "Выход",
        ])
        tasks = self.active_tasks()
        self.assertEqual(len(tasks), 1)
        before = self.game.camera.get_pos()
        self.key("w")
        self.frames(18)
        self.assertNotEqual(before, self.game.camera.get_pos())
        self.assertEqual(self.game.progress.elapsed, 0)
        self.assertTrue(self.game.hud.left.is_hidden())
        for page, title in ((Screen.ABOUT, "Об игре"),
                            (Screen.CONTROLS, "Управление")):
            self.click(title)
            self.assertIs(app.current, page)
            self.click("Назад")
            self.assertIs(app.current, Screen.MAIN)
        self.start_game()
        self.assertIs(app.current, Screen.PLAYING)
        self.assertIsNone(self.game.menus.page)
        self.assertFalse(self.game.hud.left.is_hidden())
        self.key("w")
        self.frames(8)
        self.assertTrue(self.game.progress.started)
        self.key("escape")
        self.click("В главное меню")
        self.assertIs(app.current, Screen.CONFIRM)
        self.click("Отмена")
        self.assertIs(app.current, Screen.PAUSE)
        self.assertTrue(self.game.progress.started)
        self.click("В главное меню")
        self.click("В главное меню")
        self.assertIs(app.current, Screen.MAIN)
        for _ in range(3):
            self.start_game()
            self.assertEqual(self.game.progress.elapsed, 0.0)
            self.key("escape")
            self.click("В главное меню")
        self.assertEqual(self.active_tasks(), tasks)

    def test_previous_route_records_survive_new_times_and_clear(self):
        game = self.game
        previous = Records.from_json(LEGACY_RECORD)
        game.profile.records[game.level_id] = previous
        archived = self.archive_path.read_bytes()
        result = game.store.record(game.profile, game.level.course,
                                   RunProgress(elapsed=70))
        self.assertTrue(result.new_record and result.saved)
        self.assertEqual(result.best_time, 70)
        self.click("Рекорды")
        self.assertIn("Предыдущая редакция трассы", self.texts())
        self.assertTrue(any("Редакция 0.9.7" in line for line in self.texts()))
        self.assertTrue(any("01:00.00" in line for line in self.texts()))
        self.click("Сбросить рекорды")
        self.click("Сбросить рекорды")
        self.assertEqual(game.records, Records())
        self.assertEqual(game.store.load().records[game.level_id], previous)
        self.assertEqual(self.archive_path.read_bytes(), archived)

    def test_campaign_menu_gates_and_advances(self):
        game = self.game
        game.profile = CampaignProgress()
        self.start_game()
        for expected, locked in (("islands-1", "islands-2"), ("islands-2", "islands-3")):
            self.assertEqual(game.level_id, expected)
            self.app.play(locked)
            self.assertEqual(game.level_id, expected)
            gate = game.level.finish
            center = gate.root.get_pos(game.level.root)
            game.player.respawn(center, gate.platform)
            game.progress.started = True
            self.frames(2)
            self.assertEqual(game.new_level, locked)
            self.frames(80)
            self.assertIs(self.app.current, Screen.VICTORY)
            self.click("Следующий уровень")
            self.assertIs(self.app.current, Screen.PLAYING)
            self.assertEqual(game.progress.elapsed, 0)
        self.key("r")
        self.assertEqual(game.level_id, "islands-3")

    def test_pause_subpages_freeze_every_gameplay_clock_and_input(self):
        game = self.game
        self.start_game()
        self.key("w")
        self.frames(3)
        self.key("w-up")
        floor = game.level.platforms[10]
        platform = game.level.dynamic_platforms[0]
        beam = game.level.beams[0]
        pendulum = game.level.pendulums[0]
        game.player.respawn(floor.origin, floor)
        game.player.boost_remaining = 0.9
        game.progress.activate(0)
        game.progress.coins = 3
        self.frames(6)
        self.assertEqual(floor.state, "warning")

        def gameplay():
            return (game.progress.elapsed, game.progress.notice_remaining,
                    game.progress.coins, game.player.position,
                    game.player.vertical_speed, game.player.boost_remaining,
                    floor.state, floor.elapsed, platform.offset,
                    beam.angle, pendulum.elapsed, game.level.coin_time,
                    game.camera_rig.mode)

        before = gameplay()
        self.key("escape")
        self.assertIs(self.app.current, Screen.PAUSE)
        self.frames(90)
        self.click("Настройки")
        self.key("w")
        self.key("space")
        self.key("c")
        self.key("r")
        self.frames(30)
        self.assertIs(self.app.current, Screen.SETTINGS)
        self.assertEqual(gameplay(), before)
        self.key("escape")
        self.assertIs(self.app.current, Screen.PAUSE)
        self.key("escape")
        self.assertIs(self.app.current, Screen.PLAYING)
        self.assertEqual(gameplay(), before)
        self.frames(6)
        self.assertGreater(game.progress.elapsed, before[0])
        self.assertEqual(game.progress.coins, before[2])
        self.assertGreater(floor.elapsed, before[7])
        self.assertLess(game.player.boost_remaining, before[5])

    def test_r_and_pause_restart_require_confirmation(self):
        self.start_game()
        self.key("w")
        self.frames(2)
        progress = self.game.progress
        self.key("r")
        self.assertIs(self.app.current, Screen.CONFIRM)
        self.key("escape")
        self.assertIs(self.game.progress, progress)
        self.key("escape")
        self.click("Начать заново")
        self.assertIs(self.app.current, Screen.CONFIRM)
        self.click("Начать заново")
        self.assertIs(self.app.current, Screen.PLAYING)
        self.assertEqual(self.game.progress.elapsed, 0)
        self.assertFalse(self.game.progress.started)

    def test_legacy_record_view_cancel_and_confirm_reset(self):
        original = self.records_path.read_bytes()
        self.click("Рекорды")
        self.assertIs(self.game.records.best_medal, Medal.SILVER)
        self.assertEqual(self.game.records.most_coins, 25)
        self.assertIn("01:15.57", self.texts())
        self.assertIn("Лучшая медаль · Серебро", self.texts())
        self.click("Сбросить рекорды")
        self.assertEqual(self.records_path.read_bytes(), original)
        self.click("Отмена")
        self.assertEqual(self.records_path.read_bytes(), original)
        self.click("Сбросить рекорды")
        self.click("Сбросить рекорды")
        self.assertIs(self.app.current, Screen.RECORDS)
        self.assertEqual(self.game.records, Records())
        key = self.game.level.course.record_key
        self.assertEqual(self.game.store.load().records.get(key, Records()), Records())

    def test_settings_apply_camera_quality_and_restore_defaults(self):
        self.click("Настройки")
        self.app.draft = replace(
            self.app.draft, quality=Quality.HIGH, sensitivity=0.42,
            invert_y=True, camera_distance=1.2, camera_mode=CameraMode.ORBIT,
        )
        self.assertFalse(self.options_path.exists())
        self.click("Применить")
        self.assertEqual(self.app.preferences, self.app.store.load())
        self.assertEqual(self.game.camLens.get_far(),
                         QUALITY_RANGES[Quality.HIGH][2])
        self.click("Назад")
        self.start_game()
        rig = self.game.camera_rig
        self.assertIs(rig.mode, CameraMode.ORBIT)
        self.assertEqual(rig.distance, 1.2)
        before = rig.elevation
        rig.drag(0, 10)
        self.assertAlmostEqual(rig.elevation, before - 4.2)
        self.key("escape")
        self.click("Настройки")
        self.click("Сбросить настройки")
        self.assertEqual(self.app.draft, Preferences())
        self.assertIs(self.app.store.load().quality, Quality.HIGH)
        self.click("Применить")
        self.assertEqual(self.app.store.load(), Preferences())

    def test_video_preview_rolls_back_until_explicitly_kept(self):
        fake = Mock(spec=Display)
        fake.native = True
        fake.window = Mock()
        original = VideoMode()
        selected = VideoMode((800, 600))
        fake.current_mode.return_value = original
        fake.resolutions.return_value = (original.size, selected.size)
        fake.rejected.return_value = False
        self.app.display = fake
        self.click("Настройки")
        self.app.draft = replace(self.app.draft, video=selected)
        self.click("Применить")
        self.assertIs(self.app.current, Screen.VIDEO)
        self.assertFalse(self.options_path.exists())
        self.app.keep_video()
        self.assertIs(self.app.current, Screen.VIDEO)
        fake.current_mode.return_value = selected
        self.app.tick(13.0)
        self.assertIs(self.app.current, Screen.SETTINGS)
        fake.request.assert_called_with(original)
        self.assertFalse(self.options_path.exists())
        fake.current_mode.return_value = original
        self.app.draft = replace(self.app.draft, video=selected)
        self.click("Применить")
        fake.current_mode.return_value = selected
        self.click("Сохранить")
        self.assertEqual(self.app.store.load().video, selected)

    def test_camera_tab_applies_during_attempt_and_resets_only_camera(self):
        self.start_game()
        self.key("escape")
        self.click("Настройки")
        self.click("Камера")
        self.assertIn("Автоповорот", self.texts())
        self.assertIn("Вид при старте", self.texts())
        change = SmartCameraSettings(height=1.30, fov=85, turn_speed=.75,
                                     return_delay=4., adaptive=False, auto_turn=False)
        self.app.draft = replace(self.app.draft, quality=Quality.HIGH, smart_camera=change)
        self.click("Применить")
        self.assertEqual(self.game.camera_rig.smart, change)
        self.assertAlmostEqual(self.game.camLens.get_hfov(), 85)
        self.assertEqual(self.app.store.load().smart_camera, change)
        self.click("Сбросить камеру")
        self.assertIs(self.app.draft.quality, Quality.HIGH)
        self.assertEqual(self.app.draft.smart_camera, SmartCameraSettings())
        self.assertEqual(self.app.store.load().smart_camera, change)
        self.click("Применить")
        self.assertAlmostEqual(self.game.camLens.get_hfov(), 76)
        self.click("Назад")
        self.key("escape")
        rig = self.game.camera_rig
        self.key("mouse3")
        rig.drag(180, 15)
        self.key("mouse3-up")
        self.frames(5)
        self.assertIsNotNone(rig._manual)
        self.game._begin_death(falling=True)
        self.frames(60)
        self.assertIsNone(self.game.death)
        self.assertIs(self.game.player.support, self.game.level.start)
        self.assertIsNone(rig._manual)
        self.assertIs(rig.mode, CameraMode.FOLLOW)

    def test_unavailable_saved_mode_preserves_camera_settings(self):
        fake = Mock(spec=Display)
        fake.native = True
        fake.window = Mock()
        original = VideoMode()
        fake.current_mode.return_value = original
        fake.resolutions.return_value = (original.size,)
        desired = replace(Preferences(), video=VideoMode((7680, 4320), True),
                          sensitivity=0.42)
        self.app.display = fake
        self.app.preferences = desired
        self.app.start()
        self.assertIs(self.app.current, Screen.MAIN)
        self.assertIsNone(self.app.trial)
        expected = replace(desired, video=original)
        self.assertEqual(self.app.store.load(), expected)

    def test_victory_medal_records_actions_and_resizing(self):
        self.start_game()
        gate = self.game.level.finish
        x, y, z = gate.platform.origin
        self.game.player.respawn((x, y + gate.OFFSET, z), gate.platform)
        progress = self.game.progress
        progress.started = True
        progress.elapsed = 75.57
        progress.coins = 25
        progress.falls = 2
        self.frames(2)
        self.assertIs(self.app.current, Screen.CELEBRATION)
        self.frames(75)
        self.assertIs(self.app.current, Screen.VICTORY)
        self.assertIs(self.game.result.medal, Medal.SILVER)
        self.assertIn("Уровень пройден!", self.texts())
        self.assertIn("Серебро", self.texts())
        self.assertIn("Условия получения медалей", self.texts())
        self.assertIn("До медали «Золото»", self.texts())
        self.assertIn("Бронза · Финиш достигнут", self.texts())
        self.assertTrue(any(line.startswith("Падения -") for line in self.texts()))
        self.assertTrue(self.game.hud.left.is_hidden())
        self.assertEqual(self.game.store.load().records[self.game.level.course.record_key].completions, 2)
        self.game.menus.resize(0.70)
        self.game.hud.resize(0.70)
        self.assertLess(self.game.menus.root.get_sx(), 0.60)
        self.assertLess(self.game.hud.bottom.get_sx(), 0.70)
        self.assertIn("Выбор уровня", self.game.menus.buttons)
        self.assertIn("Следующий уровень", self.game.menus.buttons)
        self.assertIs(self.app.current, Screen.VICTORY)
        self.assertEqual(self.game.store.load().records[self.game.level.course.record_key].completions, 2)
        self.key("r")
        self.assertIs(self.app.current, Screen.PLAYING)
        self.assertEqual(self.game.progress.elapsed, 0)
        self.game.menus.resize(16 / 9)
        self.game.hud.resize(16 / 9)

    def texts(self):
        return {node.node().get_text() for node in
                self.game.menus.page.find_all_matches("**/+TextNode")
                if isinstance(node.node(), TextNode)}

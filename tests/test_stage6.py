"""Проверки аудиоресурсов, микширования и игровых событий."""

import json
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from direct.gui.DirectGui import DirectSlider
from panda3d.core import AudioSound, load_prc_file_data, unload_prc_file

from main import ObstacleRun
from src import settings
from src.audio import EFFECTS, INTERFACE, MUSIC, SPATIAL
from src.camera import CameraMode
from src.preferences import AudioPreferences, Preferences, PreferencesStore
from src.preferences import Quality
from src.screens import Screen


class AudioResourceTests(unittest.TestCase):
    def test_wave_files(self):
        names = (*EFFECTS, *INTERFACE, *SPATIAL, "wind")
        for folder, tracks, channels in (("music", MUSIC, 2),
                                         ("sounds", names, 1)):
            for name in tracks:
                with self.subTest(asset=name), wave.open(str(
                    settings.ASSET_DIRECTORY / folder / f"{name}.wav"
                )) as sound:
                    self.assertEqual(sound.getframerate(), 22050)
                    self.assertEqual(sound.getnchannels(), channels)
                    self.assertEqual(sound.getsampwidth(), 2)
                    self.assertGreater(sound.getnframes(), 1000)

    def test_new_old_and_partial_audio_settings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            store = PreferencesStore(path)
            original = Preferences(camera_mode=CameraMode.ORBIT,
                                   quality=Quality.HIGH, sensitivity=.42)
            options = replace(original, audio=AudioPreferences(
                master=100, music=0, effects=42, ambience=24,
                interface=0, muted=True,
            ))
            self.assertTrue(store.save(options))
            self.assertEqual(store.load(), options)
            data = json.loads(path.read_text(encoding="utf-8"))
            del data["audio"]
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(store.load(), original)
            data["audio"] = {"music": 35, "master": 101, "effects": False,
                             "muted": "yes"}
            path.write_text(json.dumps(data), encoding="utf-8")
            fallback = replace(AudioPreferences(), music=35)
            self.assertEqual(store.load(), replace(original, audio=fallback))


class OpenALTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        root = Path(temporary.name)
        cls.game = ObstacleRun(
            window_type="none", audio_enabled=True,
            record_path=root / "records.json",
            preferences_path=root / "settings.json",
        )
        cls.addClassCleanup(cls.game.destroy)
        cls.audio = cls.game.audio
        if not cls.audio.available:
            raise unittest.SkipTest("OpenAL is unavailable")

    def setUp(self):
        self.game.app._return_to_main()
        self.audio.configure(AudioPreferences())
        self.tick(12)

    def tick(self, times):
        for _ in range(times):
            self.audio.update(.08)

    def test_load_and_music_transition_without_overlap(self):
        audio = self.audio
        self.assertFalse(audio.missing)
        self.assertEqual(set(audio.music), set(MUSIC))
        self.assertEqual(set(audio.effects), set(EFFECTS))
        self.assertEqual(set(audio.interface), set(INTERFACE))
        self.assertEqual({emitter.name for emitter in audio.emitters},
                         set(SPATIAL))
        self.assertTrue(audio.music["menu"].get_loop())
        self.assertTrue(audio.music["run"].get_loop())
        self.assertFalse(audio.music["victory"].get_loop())
        self.assertEqual(audio.music["menu"].status(), AudioSound.PLAYING)
        self.game.app.play()
        for _ in range(10):
            self.tick(1)
            playing = [sound for sound in audio.music.values()
                       if sound.status() == AudioSound.PLAYING]
            self.assertLessEqual(len(playing), 1)
        self.assertEqual(audio.music["run"].status(), AudioSound.PLAYING)

    def test_category_volumes_and_mute(self):
        self.game.app.play()
        self.tick(12)
        audio = self.audio
        audio.play("jump")
        audio.ui("ui_click")
        audio.configure(AudioPreferences(master=50, effects=20, music=40,
                                         interface=60, ambience=80))
        self.assertAlmostEqual(audio.music["run"].get_volume(), .16)
        self.assertAlmostEqual(audio.effects["jump"].get_volume(), .10)
        self.assertAlmostEqual(audio.interface["ui_click"].get_volume(), .195)
        self.assertAlmostEqual(audio._wind.get_volume(), .108)
        audio.configure(replace(audio.preferences, muted=True))
        self.assertEqual(audio.music["run"].get_volume(), 0)
        self.assertEqual(audio.effects["jump"].get_volume(), 0)
        self.assertEqual(audio.interface["ui_click"].get_volume(), 0)
        self.assertEqual(audio._wind.status(), AudioSound.READY)
        self.assertFalse(audio.nearby)

    def test_pause_resume_and_restart_keep_same_source_pool(self):
        game, audio = self.game, self.audio
        game.app.play()
        checkpoint = game.level.checkpoints[0]
        ferry = game.level.platforms[6]
        ferry._move_to(-ferry.amplitude)
        game.player.respawn(checkpoint.spawn, checkpoint.platform)
        self.tick(12)
        original = tuple(audio.emitters)
        self.assertTrue(audio.nearby)
        self.assertLessEqual(len(audio.nearby), settings.AUDIO_SPATIAL_LIMIT)
        source = tuple(audio.nearby)
        for _ in CameraMode:
            game._cycle_camera()
            self.tick(2)
            self.assertEqual(set(audio.nearby), set(source))
        normal = audio.music["run"].get_volume()
        audio.play("checkpoint")
        game.app.escape()
        self.tick(6)
        self.assertFalse(audio.nearby)
        self.assertFalse(audio.spatial.sound_dict)
        self.assertEqual(audio.effects["checkpoint"].status(), AudioSound.READY)
        self.assertAlmostEqual(audio.music["run"].get_volume(),
                               normal * settings.AUDIO_PAUSE_GAIN)
        audio.ui("ui_confirm")
        self.assertEqual(audio.interface["ui_confirm"].status(), AudioSound.PLAYING)
        game.app.back()
        self.tick(6)
        self.assertTrue(audio.nearby)
        for _ in range(3):
            game.app.play()
            self.assertFalse(audio.nearby)
            self.assertEqual(tuple(audio.emitters), original)
            self.assertEqual(len(game.task_mgr.getTasksNamed(
                "Audio3DManager-updateTask",
            )), 1)
            self.tick(4)
        game.app.to_main()
        self.assertFalse(audio.nearby)
        self.assertFalse(audio.spatial.sound_dict)

    def test_mechanics_emit_once_and_respawn(self):
        game, audio = self.game, self.audio
        game.app.play()

        def step(jump=False, dt=1 / 120):
            return game._step(dt, dt, (0, 0), jump)

        def land(index, offset=(0, 0)):
            deck = game.level.platforms[index]
            x, y, z = deck.origin
            game.player.respawn((x + offset[0], y + offset[1], z), deck)

        with patch.object(audio, "play", wraps=audio.play) as play:
            step(True)
            step(True)
            self.assertEqual(audio.effects["jump"].status(), AudioSound.PLAYING)
            for _ in range(120):
                step()
                game._animate_player(1 / 120)
            land(0, (0, 1.4))
            step()
            step()
            self.assertEqual(game.progress.coins, 1)
            land(5)
            step()
            step()
            land(10)
            for _ in range(160):
                step()
            land(15, (0, .35))
            step()
            step()
            land(20, (0, .35))
            step()
            step()
            game.player.respawn((10, 0, -.5), None)
            for _ in range(200):
                step()
                if game.progress.falls and game.death is None:
                    break
            for value, expected in zip(game.player.position,
                                       game.level.checkpoints[0].spawn):
                self.assertAlmostEqual(value, expected, places=5)
            called = [call.args[0] for call in play.call_args_list]
            self.assertEqual(called.count("coin"), game.progress.coins)
            for effect in ("jump", "land", "checkpoint", "spring",
                           "boost", "platform_warning", "platform_drop",
                           "fall", "respawn"):
                with self.subTest(effect=effect):
                    self.assertEqual(called.count(effect), 1)

    def test_footsteps_require_grounded_movement_and_crossing_phase(self):
        game, audio = self.game, self.audio
        game.app.play()
        with patch.object(audio, "play", wraps=audio.play) as play:
            for stride, grounded, moving, landed in (
                (3.2, False, True, False), (6.4, True, False, False),
                (9.5, True, True, True), (12.7, True, True, False),
                (13.0, True, True, False),
            ):
                audio.footsteps(stride, grounded, moving, landed)
            play.assert_called_once_with("step")

    def test_beam_and_pendulum_have_distinct_impact_signals(self):
        game, audio = self.game, self.audio
        game.app.play()
        with patch.object(audio, "play", wraps=audio.play) as play:
            for hazard in game.level.beams[0], game.level.pendulums[0]:
                hazard.reset()
                floor = hazard.platform
                game.player.respawn(floor.origin, floor)
                self.assertTrue(game._step(1 / 120, 1 / 120, (0, 0), False))
                for _ in range(110):
                    game._step(1 / 120, 1 / 120, (0, 0), False)
            self.assertEqual([call.args[0] for call in play.call_args_list],
                             ["beam_hit", "respawn", "pendulum_hit", "respawn"])

    def test_victory_signal_and_medal_once_on_finish(self):
        game, audio = self.game, self.audio
        game.app.play()
        self.tick(12)
        gate = game.level.finish
        x, y, z = gate.platform.origin
        game.player.respawn((x, y + gate.OFFSET, z), gate.platform)
        game.progress.elapsed = 90
        with patch.object(audio, "_play_effect", wraps=audio._play_effect) as play:
            game._step(1 / 120, 1 / 120, (0, 0), False)
            self.assertIs(game.app.current, Screen.CELEBRATION)
            audio.victory(True)
            self.tick(10)
            game.app.escape()
            game.app.open(Screen.RECORDS)
            self.tick(10)
            names = [call.args[0] for call in play.call_args_list]
            self.assertEqual(names, ["finish", "medal", "record"])
            self.assertEqual(audio.music["victory"].status(), AudioSound.PLAYING)
        game.app.play()
        self.assertFalse(audio._victory_queue)


class AudioMenuTests(unittest.TestCase):
    def test_sliders_preview_cancel_apply_and_shutdown_without_device(self):
        config = load_prc_file_data("audio-menu-test", "load-display p3tinydisplay")
        self.addCleanup(unload_prc_file, config)
        with TemporaryDirectory() as directory:
            path = Path(directory)
            game = ObstacleRun(window_type="offscreen",
                               record_path=path / "records.json",
                               preferences_path=path / "settings.json")
            audio = game.audio
            try:
                self.assertFalse(audio.available)
                self.assertIsNone(audio.spatial)
                game.app.open(Screen.SETTINGS)
                game.menus.buttons["Звук"].commandFunc(None)
                sliders = [widget for widget in DirectSlider.guiDict.values()
                           if isinstance(widget, DirectSlider)
                           and widget.get_parent() == game.menus.page]
                self.assertEqual(len(sliders), 5)
                sliders[0].setValue(17)
                sliders[0].commandFunc()
                self.assertEqual(audio.preferences.master, 17)
                game.menus.buttons["Без звука · Выкл."].commandFunc(None)
                self.assertTrue(audio.preferences.muted)
                game.app.back()
                self.assertEqual(audio.preferences, AudioPreferences())
                self.assertFalse((path / "settings.json").exists())
                game.app.open(Screen.SETTINGS)
                game.app.show_audio_settings(True)
                game.app.preview_audio(AudioPreferences(master=32))
                game.menus.buttons["Применить"].commandFunc(None)
                self.assertEqual(game.app.store.load().audio.master, 32)
                game.app.back()
                self.assertEqual(audio.preferences.master, 32)
            finally:
                game.destroy()
            self.assertTrue(audio._closed)

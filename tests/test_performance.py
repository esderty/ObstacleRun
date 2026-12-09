"""Подбор графики, необязательная диагностика и миграция настроек."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from src.calibration import Calibration
from src.display import Display
from src.hardware import Adapter, Graphics, Hardware, inspect_graphics, select_pipeline
from src.preferences import PerformancePreferences, Preferences, PreferencesStore, Quality


class PerformanceTests(unittest.TestCase):
    def test_graphics_uses_the_renderer_and_leaves_missing_data_empty(self):
        device = Mock()
        device.get_driver_renderer.return_value = "NVIDIA GeForce Test/PCIe/SSE2"
        device.get_driver_vendor.return_value = "NVIDIA Corporation"
        device.get_driver_version.return_value = "4.6.0"
        devices = (Adapter("AMD Test", 2**30), Adapter("NVIDIA GeForce Test", 4 * 2**30))
        diagnostic = inspect_graphics(device, devices)
        self.assertEqual(diagnostic.renderer, device.get_driver_renderer.return_value)
        self.assertEqual(diagnostic.dedicated_bytes, 4 * 2**30)
        self.assertIsNone(inspect_graphics(device, devices[:1]).dedicated_bytes)
        self.assertEqual(inspect_graphics(None, devices), Graphics("", "", "", "", (), None))
        self.assertEqual(select_pipeline(), "")
        self.assertEqual(select_pipeline("/Draw", safe=True), "")

    def test_calibration_measures_fallback_and_keys_results_by_configuration(self):
        system = Hardware("CPU", 4, 8, 8, 16 * 2**30, ())
        graphics = Graphics("GPU", "Provider", "OpenGL", "4.6",
                            ("depth textures", "MSAA"), 4 * 2**30)
        trial = Calibration(system, graphics, (1280, 720), 0)
        self.assertIs(trial.candidate, Quality.HIGH)
        for _ in range(34):
            self.assertIsNone(trial.sample(.023))
        self.assertIs(trial.candidate, Quality.MEDIUM)
        for _ in range(33):
            self.assertIsNone(trial.sample(.016))
        self.assertIs(trial.sample(.016), Quality.MEDIUM)
        self.assertNotEqual(trial.key, Calibration(system, graphics, (1920, 1080), 0).key)
        self.assertIs(Calibration(system, inspect_graphics(None, ()), (1280, 720), 0).candidate,
                      Quality.LOW)

    def test_preferences_roundtrip_with_independent_visual_choices(self):
        with TemporaryDirectory() as work:
            store = PreferencesStore(Path(work) / "settings.json")
            options = PerformancePreferences(True, "benchmark", True, Quality.LOW,
                                             Quality.HIGH, True)
            saved = replace(Preferences(), performance=options)
            self.assertTrue(store.save(saved))
            self.assertEqual(store.load(), saved)
            self.assertEqual(PerformancePreferences.from_json({
                "meter": "true", "shadows": [], "calibration": 2,
            }), PerformancePreferences())
        lighting, environment, effects = Mock(), Mock(), Mock()
        display = Display(None, None, None, None, Mock(), None, (lighting, environment, effects))
        display.render = Mock()
        display.apply_quality(saved.quality, options.shadows, options.particles)
        lighting.set_quality.assert_called_once_with(Quality.LOW)
        environment.set_quality.assert_called_once_with(saved.quality, shadows=Quality.LOW)
        effects.set_quality.assert_called_once_with(Quality.HIGH)

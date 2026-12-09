"""Оконная проверка упакованной версии с временным профилем."""

import json
from dataclasses import replace
from pathlib import Path
from time import monotonic

from panda3d.core import ClockObject, TextNode

from src import settings
from src.audio import EFFECTS, MUSIC
from src.character import Character
from src.effects import PARTICLE_QUALITY
from src.game import ObstacleRun
from src.preferences import Quality
from src.screens import Screen


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_packaged_game(directory: Path, *, safe_render=False) -> None:
    directory = directory.resolve()
    directory.mkdir(exist_ok=False)
    record_path = directory / "campaign.json"
    preference_path = directory / "preferences.json"
    game = ObstacleRun(record_path=record_path, preferences_path=preference_path,
                       safe_render=safe_render)
    try:
        deadline = monotonic() + 15
        while game.app._calibration_pending and monotonic() < deadline:
            game.task_mgr.step()
        calibrated = game.app.store.load()
        _check(calibrated.performance.automatic and bool(calibrated.performance.calibration),
               "Automatic graphics calibration did not save its result")
        _check(bool(game.graphics.renderer and game.graphics.version),
               "The active graphics adapter could not be identified")
        _check(bool(game.hardware.processor and game.hardware.available_processors),
               "CPU information is unavailable")
        _check(game.pipeline.is_default() and game.safe_render == safe_render,
               "Unexpected rendering pipeline")
        game.clock.set_mode(ClockObject.M_non_real_time)
        game.clock.set_dt(1 / 60)
        game.task_mgr.step()
        _check(game.app.current is Screen.MAIN, "Main menu did not open")
        _check(not game.menus.page.is_empty() and not game.menus.page.is_hidden(),
               "Main menu is invisible")
        picker = game.menus.character_picker
        _check(picker is not None and picker.buffer is not None,
               "Character preview did not open")
        character = Character.TRAVELLER if safe_render else Character.TRAVELWOMAN
        if character is Character.TRAVELWOMAN:
            picker.right.commandFunc(None)
        _check(picker.title.getText() == character.value
               and game.app.store.load().character is character,
               "Character choice did not persist")
        label = TextNode("release-font")
        label.set_font(game._font)
        _check(game._font.is_valid() and label.has_exact_character("Л"),
               "Noto Sans did not render Cyrillic")
        _check(game.audio.available, "OpenAL is unavailable")
        _check(set(MUSIC) <= game.audio.music.keys() and set(EFFECTS) <= game.audio.effects.keys(),
               "Audio resources are incomplete")
        _check(all(sound.length() > 0 for sound in
                   (*game.audio.music.values(), *game.audio.effects.values())),
               "Audio resources contain invalid samples")
        game.app.open(Screen.SETTINGS)
        game.app.show_settings_tab("diagnostics")
        labels = {path.node().get_text()
                  for path in game.menus.page.find_all_matches("**/+TextNode")}
        _check(game.graphics.renderer in labels, "The diagnostics panel shows the wrong GPU")
        game.app.back()
        loaded = []
        # Проверяем меню выбора и штатный доступ к последующим трассам.
        for key in game.catalog.order:
            course = game.catalog.courses[key]
            old_root = game.level.root
            game.app._return_to_main()
            game.app.open(Screen.BIOMES)
            game.app.choose_biome(course.biome)
            _check(game.app.current is Screen.LEVELS, f"Biome selection failed: {key}")
            game.app.play(key)
            _check(game.app.current is Screen.PLAYING and game.level_id == key,
                   f"Cannot enter level: {key}")
            _check(game.player.character is character and game.menus.character_picker is None,
                   f"Wrong character or active preview in level: {key}")
            if loaded:
                _check(old_root.is_empty(), f"Old level was not released: {key}")
            _check(len(game.level.platforms) == len(course.platforms),
                   f"Platform count differs from the configuration: {key}")
            game.task_mgr.step()
            _check(game.camLens.get_hfov() == settings.SMART_CAMERA_FOV,
                   f"Default smart camera FOV did not apply: {key}")
            loaded.append(key)
            game.progress.elapsed = 60.0
            _check(game.store.record(game.profile, course, game.progress).saved,
                   f"Cannot save campaign record: {key}")
        game.progress.started = True
        game._begin_death(falling=True)
        for _ in range(60):
            game.task_mgr.step()
        _check(game.progress.falls == 1 and game.death is None, "Respawn did not complete")
        _check(game.player.support is game.level.start, "Player did not return to spawn")
        _check(game.player.character is character, "Character changed after respawn")
        smart = replace(game.app.preferences.smart_camera, fov=85, return_delay=4.)
        performance = replace(game.app.preferences.performance, meter=True,
                              shadows=Quality.LOW, particles=Quality.LOW)
        changed = replace(game.app.preferences, fps_limit=60, smart_camera=smart,
                          performance=performance)
        game.app._commit(changed)
        _check(game.app.store.load() == changed, "Preferences did not round-trip")
        _check(game.camLens.get_hfov() == 85, "Smart camera settings did not apply")
        _check(game.lighting.shadow_size == 0 and
               game.effects.density == PARTICLE_QUALITY[Quality.LOW][1] and
               game._frame_meter is not None, "Independent visual settings did not apply")
        _check(game.store.load().completed == set(loaded), "Campaign did not round-trip")
        if game.profile.finished:
            game.app.victory()
            _check(game.app.current is Screen.CAMPAIGN_COMPLETE and
                   {"Выбор уровня", "Рекорды", "Главное меню"} <= game.menus.buttons.keys(),
                   "Campaign completion menu did not open")
        renderer = game.win.get_gsg().get_driver_renderer()
    finally:
        game.destroy()
    (directory / "report.json").write_text(json.dumps({
        "version": settings.VERSION,
        "levels": loaded,
        "renderer": renderer,
        "character": character.name,
        "pipeline": str(game.pipeline),
        "safe_render": safe_render,
        "processor": game.hardware.processor,
        "processors": game.hardware.available_processors,
        "adapters": [adapter.name for adapter in game.hardware.adapters],
        "opengl": game.graphics.version,
        "preset": calibrated.quality.name,
        "calibrated": True,
        "audio": "OpenAL",
        "font": "Noto Sans",
        "saves": True,
        "respawn": True,
    }, ensure_ascii=False), encoding="utf-8")

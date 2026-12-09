"""Навигация по экранам, диалоги и применение пользовательских настроек."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum, auto

from src.calibration import Calibration
from src.display import Display, VideoTrial
from src.campaign import CAMPAIGN_FINALE
from src.character import Character
from src.preferences import AudioPreferences, Preferences, PreferencesStore
from src.preferences import VideoMode


class Screen(Enum):
    MAIN = auto()
    BIOMES = auto()
    LEVELS = auto()
    PLAYING = auto()
    PAUSE = auto()
    SETTINGS = auto()
    RECORDS = auto()
    CONTROLS = auto()
    ABOUT = auto()
    CELEBRATION = auto()
    VICTORY = auto()
    CAMPAIGN_COMPLETE = auto()
    CONFIRM = auto()
    VIDEO = auto()


@dataclass(frozen=True)
class Confirmation:
    title: str
    message: str
    button: str
    action: Callable[[], None]


class Screens:
    def __init__(
        self, game, display: Display, store: PreferencesStore,
        preferences: Preferences, menu=None,
    ) -> None:
        self.game = game
        self.display = display
        self.store = store
        self.preferences = preferences
        self.startup_vsync = preferences.vsync
        self.startup_safe_render = preferences.performance.safe_render
        self.draft = preferences
        self.menu = menu
        self.stack = [Screen.MAIN]
        self.settings_tab = "graphics"
        self._shown = None
        self.confirmation: Confirmation | None = None
        self.trial: VideoTrial | None = None
        self.message = ""
        self._calibration = None
        self._calibration_pending = display.native and preferences.performance.automatic
        self.selected_biome = game.level.course.biome
        self.records_level = game.level_id
        self._apply_controls_and_rendering()

    @property
    def current(self) -> Screen:
        return self.stack[-1]

    @property
    def shows_demo(self) -> bool:
        return self.stack[0] is Screen.MAIN

    @property
    def can_keep_video(self) -> bool:
        return (self.trial is not None
                and self.display.current_mode() == self.trial.candidate.video)

    def start(self) -> None:
        self._show()
        current = self.display.current_mode()
        wanted = self.preferences.video
        if self.display.native and wanted != current:
            if wanted.size in self.display.resolutions(wanted.fullscreen):
                self.trial = VideoTrial(current, self.preferences, 2.5, True)
                self.display.request(wanted)
            else:
                self._restore_startup(current)

    def _show(self) -> None:
        if self.current is not Screen.MAIN and self._calibration is not None:
            self._calibration = None
            self.apply_preset()
        self.game.clear_input()
        playing = self.current is Screen.PLAYING
        base = self.stack[0]
        music = "menu" if self.shows_demo else (
            "run" if base is Screen.PLAYING else "victory"
        )
        audio = self.game.audio
        audio.scene(music, playing)
        if self._shown is not None and self.current is not self._shown:
            if self.current in (Screen.PAUSE, Screen.CONFIRM, Screen.VIDEO):
                audio.ui("ui_open")
            elif self.current not in (Screen.CELEBRATION, Screen.VICTORY):
                audio.ui("ui_change")
        self._shown = self.current
        self.game.sync_pointer()
        if self.game.hud is not None:
            self.game.hud.show(playing)
        if self.menu is not None:
            self.menu.show(self)

    def _switch(self, screen: Screen) -> None:
        self.stack = [screen]
        self.confirmation = None
        self.message = ""
        self._show()

    def open(self, screen: Screen) -> None:
        self.message = ""
        if screen is Screen.RECORDS:
            self.records_level = self.game.level_id
        if screen is Screen.SETTINGS:
            current = self.display.current_mode()
            w, h = current.size
            native_size = self.display.native and w >= 640 and h >= 480
            video = current if native_size else self.preferences.video
            self.draft = replace(self.preferences, video=video)
            self.settings_tab = "graphics"
        self.stack.append(screen)
        self._show()

    def back(self) -> None:
        if self.current is Screen.VIDEO:
            self.cancel_video()
        elif len(self.stack) > 1:
            if self.current is Screen.SETTINGS:
                self.game.audio.cancel_preview(self.preferences.audio)
            self.game.audio.ui("ui_cancel")
            self.stack.pop()
            self.confirmation = None
            self.message = ""
            self._show()

    def escape(self) -> None:
        if self.current is Screen.PLAYING:
            self.open(Screen.PAUSE)
        elif self.current is Screen.CELEBRATION:
            self.victory()
        elif self.current in (Screen.VICTORY, Screen.CAMPAIGN_COMPLETE):
            self.to_main()
        else:
            self.back()

    def choose_biome(self, key: str) -> None:
        biome = self.game.catalog.biomes[key]
        if biome.levels and self.game.catalog.available(
            biome.levels[0], self.game.profile.completed,
        ):
            self.selected_biome = key
            self.open(Screen.LEVELS)

    def play(self, level_id: str | None = None) -> None:
        if level_id is not None:
            if not self.game.catalog.available(level_id, self.game.profile.completed):
                return
            self.game.load_level(level_id)
        self.game.player.set_character(self.preferences.character)
        self.game.reset_run()
        self._switch(Screen.PLAYING)

    def select_character(self, character):
        if self.current is not Screen.MAIN:
            return False
        self.preferences = replace(self.preferences, character=character)
        self.draft = replace(self.draft, character=character)
        return self.store.save(self.preferences)

    def next_level(self) -> str | None:
        key = self.game.catalog.next(self.game.level_id)
        if key and self.game.catalog.available(key, self.game.profile.completed):
            return key
        return None

    def level_select(self) -> None:
        self.selected_biome = self.game.level.course.biome
        self._return_to_main()
        self.open(Screen.BIOMES)
        self.open(Screen.LEVELS)

    def victory(self) -> None:
        final = self.game.level_id == CAMPAIGN_FINALE and self.game.profile.finished
        self._switch(Screen.CAMPAIGN_COMPLETE if final else Screen.VICTORY)

    def celebrate(self) -> None:
        self._switch(Screen.CELEBRATION)

    def _confirm(self, title, message, button, action) -> None:
        self.confirmation = Confirmation(title, message, button, action)
        self.open(Screen.CONFIRM)

    def accept_confirmation(self) -> None:
        if self.current is Screen.CONFIRM and self.confirmation is not None:
            self.game.audio.ui("ui_confirm")
            action = self.confirmation.action
            self.confirmation = None
            action()

    def request_restart(self) -> None:
        if self.current in (Screen.CELEBRATION, Screen.VICTORY):
            self.play()
        elif self.current in (Screen.PLAYING, Screen.PAUSE):
            if self.game.progress.started:
                self._confirm("Начать заново?",
                              "Прогресс текущей попытки будет сброшен.",
                              "Начать заново", self.play)
            else:
                self.play()

    def to_main(self) -> None:
        active = self.current in (Screen.PAUSE, Screen.PLAYING)
        if active and self.game.progress.started:
            self._confirm("В главное меню?",
                          "Прогресс текущей попытки будет сброшен.",
                          "В главное меню", self._return_to_main)
        else:
            self._return_to_main()

    def _return_to_main(self) -> None:
        self.game.load_level(self.game.catalog.first)
        self.game.player.set_character(Character.TRAVELLER)
        self.game.reset_run()
        self.game.camera_rig.update_menu(0.0)
        self._switch(Screen.MAIN)

    def request_clear_records(self) -> None:
        key = self.game.catalog.courses[self.records_level].record_key
        if (self.current is Screen.RECORDS
                and self.game.profile.records.get(key)):
            message = "Рекорды выбранного уровня обнулятся."
            self._confirm("Сбросить рекорды?", message,
                          "Сбросить рекорды", self._clear_records)

    def _clear_records(self) -> None:
        self.stack.pop()
        if self.game.clear_records(self.records_level):
            self.message = "Рекорды сброшены"
        else:
            self.message = "Файл рекордов недоступен"
        self._show()

    def change_records(self, direction: int) -> None:
        levels = self.game.catalog.order
        index = levels.index(self.records_level)
        self.records_level = levels[(index + direction) % len(levels)]
        self.message = ""
        self._show()

    def apply_settings(self) -> None:
        if self.current is not Screen.SETTINGS or self.trial is not None:
            return
        mode = self.draft.video
        previous = self.display.current_mode()
        if self.display.native and mode != previous:
            if mode.size not in self.display.resolutions(mode.fullscreen):
                self.message = "Этот видеорежим недоступен"
                self._show()
                return
            self.trial = VideoTrial(previous, self.draft)
            self.display.request(mode)
            self.open(Screen.VIDEO)
        else:
            self._commit(self.draft)

    def show_settings_tab(self, tab: str) -> None:
        if tab != self.settings_tab:
            self.settings_tab = tab
            self.game.audio.ui("ui_change")
            self._show()

    def show_audio_settings(self, show: bool) -> None:
        self.show_settings_tab("audio" if show else "graphics")

    def request_calibration(self):
        self.draft = replace(self.draft, performance=replace(
            self.draft.performance, automatic=True, calibration="",
        ))
        self.apply_settings()
        if self.display.native and self.trial is None:
            self.message = "Автоподбор начнётся в главном меню"
            self._show()

    def reset_camera_settings(self) -> None:
        defaults = Preferences(character=self.preferences.character)
        self.draft = replace(
            self.draft, sensitivity=defaults.sensitivity, invert_y=defaults.invert_y,
            camera_distance=defaults.camera_distance, camera_mode=defaults.camera_mode,
            smart_camera=defaults.smart_camera,
        )
        self.message = ""
        self._show()

    def preview_audio(self, audio: AudioPreferences) -> None:
        if audio != self.draft.audio:
            self.draft = replace(self.draft, audio=audio)
            self.game.audio.configure(audio)

    def toggle_mute(self) -> None:
        audio = self.draft.audio
        self.preview_audio(replace(audio, muted=not audio.muted))
        self._show()

    def reset_settings(self) -> None:
        defaults = Preferences()
        options = self.display.resolutions(False)
        if defaults.video.size not in options:
            width, height = defaults.video.size
            size = min(options, key=lambda mode: abs(mode[0] - width)
                       + abs(mode[1] - height))
            defaults = replace(defaults, video=VideoMode(size))
        self.draft = defaults
        self.game.audio.configure(defaults.audio)
        self.message = ""
        self._show()

    def keep_video(self) -> None:
        if self.current is Screen.VIDEO and self.can_keep_video:
            candidate = self.trial.candidate
            self.trial = None
            self.stack.pop()
            self._commit(candidate)

    def cancel_video(self) -> None:
        if self.trial is None:
            return
        previous = self.trial.previous
        self.trial = None
        self.display.request(previous)
        self.stack.pop()
        self.draft = replace(self.preferences, video=previous)
        self.game.audio.cancel_preview(self.preferences.audio)
        self.game.audio.ui("ui_cancel")
        self.message = "Прежний видеорежим восстановлен"
        self._show()

    def tick(self, dt: float) -> None:
        trial = self.trial
        if trial is not None:
            trial.remaining -= dt
            if trial.startup and self.can_keep_video:
                self.trial = None
            elif trial.remaining <= 0 or self.display.rejected():
                if trial.startup:
                    self.display.request(trial.previous)
                    self._restore_startup(trial.previous)
                else:
                    self.cancel_video()
        if self.menu is not None:
            self.menu.update(dt, self)
        if self._calibration_pending and self.current is Screen.MAIN and self.trial is None:
            self._sample_calibration(dt)

    def _sample_calibration(self, dt):
        preferences = self.preferences
        if self._calibration is None:
            trial = Calibration(
                self.game.hardware, self.game.graphics, self.display.current_mode().size,
                preferences.fps_limit,
            )
            if trial.key == preferences.performance.calibration:
                self._calibration_pending = False
                return
            self._calibration = trial
            self.apply_preset(trial.candidate)
            return
        trial = self._calibration
        candidate = trial.candidate
        selected = trial.sample(dt)
        if selected is not None:
            performance = replace(preferences.performance, calibration=trial.key)
            self.preferences = self.draft = replace(
                preferences, quality=selected, performance=performance,
            )
            self._calibration = None
            self._calibration_pending = False
            self.apply_preset()
            self.store.save(self.preferences)
        elif trial.candidate is not candidate:
            self.apply_preset(trial.candidate)

    def _restore_startup(self, mode: VideoMode) -> None:
        self.trial = None
        self.preferences = replace(self.preferences, video=mode)
        self.draft = self.preferences
        self.store.save(self.preferences)
        self.message = "Восстановлен доступный оконный режим"
        self._show()

    def _commit(self, preferences: Preferences) -> None:
        self.preferences = self.draft = preferences
        self._calibration = None
        self._calibration_pending = self.display.native and preferences.performance.automatic
        self._apply_controls_and_rendering()
        self.game.audio.ui("ui_confirm")
        if not self.store.save(preferences):
            self.message = "Применено на время сеанса. Файл недоступен"
        elif (preferences.vsync != self.startup_vsync
              or preferences.performance.safe_render != self.startup_safe_render):
            self.message = "Настройки запуска вступят в силу после перезапуска"
        else:
            self.message = "Настройки сохранены"
        self._show()

    def _apply_controls_and_rendering(self) -> None:
        preferences = self.preferences
        self.game.audio.configure(preferences.audio)
        self.game.camera_rig.configure(
            preferences.camera_mode, preferences.sensitivity,
            preferences.invert_y, preferences.camera_distance,
            preferences.smart_camera,
        )
        self.apply_preset()
        self.display.apply_fps_limit(preferences.fps_limit)
        self.game.show_performance_meter(preferences.performance.meter)

    def apply_preset(self, quality=None):
        preferences = self.preferences
        self.display.apply_quality(quality or preferences.quality,
                                   preferences.performance.shadows,
                                   preferences.performance.particles)

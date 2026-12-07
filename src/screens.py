"""Навигация по экранам, диалоги и применение пользовательских настроек."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum, auto

from panda3d.core import WindowProperties

from src.display import Display, VideoTrial
from src.preferences import Preferences, PreferencesStore, VideoMode
from src.results import Records


class Screen(Enum):
    MAIN = auto()
    PLAYING = auto()
    PAUSE = auto()
    SETTINGS = auto()
    RECORDS = auto()
    CONTROLS = auto()
    ABOUT = auto()
    CELEBRATION = auto()
    VICTORY = auto()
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
        self.draft = preferences
        self.menu = menu
        self.stack = [Screen.MAIN]
        self.confirmation: Confirmation | None = None
        self.trial: VideoTrial | None = None
        self.message = ""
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
        self.game.clear_input()
        playing = self.current is Screen.PLAYING
        if self.display.native:
            window = WindowProperties()
            hidden = playing or self.current is Screen.CELEBRATION
            window.set_cursor_hidden(hidden)
            self.display.window.request_properties(window)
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
        if screen is Screen.SETTINGS:
            current = self.display.current_mode()
            w, h = current.size
            native_size = self.display.native and w >= 640 and h >= 480
            video = current if native_size else self.preferences.video
            self.draft = replace(self.preferences, video=video)
        self.stack.append(screen)
        self._show()

    def back(self) -> None:
        if self.current is Screen.VIDEO:
            self.cancel_video()
        elif len(self.stack) > 1:
            self.stack.pop()
            self.confirmation = None
            self.message = ""
            self._show()

    def escape(self) -> None:
        if self.current is Screen.PLAYING:
            self.open(Screen.PAUSE)
        elif self.current is Screen.CELEBRATION:
            self.victory()
        elif self.current is Screen.VICTORY:
            self.to_main()
        else:
            self.back()

    def play(self) -> None:
        self.game.reset_run()
        self._switch(Screen.PLAYING)

    def victory(self) -> None:
        self._switch(Screen.VICTORY)

    def celebrate(self) -> None:
        self._switch(Screen.CELEBRATION)

    def _confirm(self, title, message, button, action) -> None:
        self.confirmation = Confirmation(title, message, button, action)
        self.open(Screen.CONFIRM)

    def accept_confirmation(self) -> None:
        if self.current is Screen.CONFIRM and self.confirmation is not None:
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
        self.game.reset_run()
        self.game.camera_rig.update_menu(0.0)
        self._switch(Screen.MAIN)

    def request_clear_records(self) -> None:
        if self.current is Screen.RECORDS and self.game.records.completions:
            message = "Время, монеты, медаль и число прохождений обнулятся."
            self._confirm("Сбросить рекорды?", message,
                          "Сбросить рекорды", self._clear_records)

    def _clear_records(self) -> None:
        self.stack.pop()
        if self.game.store.clear():
            self.game.records = Records()
            self.message = "Рекорды сброшены"
        else:
            self.message = "Файл рекордов недоступен"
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

    def _restore_startup(self, mode: VideoMode) -> None:
        self.trial = None
        self.preferences = replace(self.preferences, video=mode)
        self.draft = self.preferences
        self.store.save(self.preferences)
        self.message = "Восстановлен доступный оконный режим"
        self._show()

    def _commit(self, preferences: Preferences) -> None:
        self.preferences = self.draft = preferences
        self._apply_controls_and_rendering()
        if not self.store.save(preferences):
            self.message = "Применено на время сеанса. Файл недоступен"
        elif preferences.vsync != self.startup_vsync:
            self.message = "Верт. синхронизация изменится после запуска"
        else:
            self.message = "Настройки сохранены"
        self._show()

    def _apply_controls_and_rendering(self) -> None:
        preferences = self.preferences
        self.game.camera_rig.configure(
            preferences.camera_mode, preferences.sensitivity,
            preferences.invert_y, preferences.camera_distance,
        )
        self.display.apply_quality(preferences.quality)
        self.display.apply_fps_limit(preferences.fps_limit)

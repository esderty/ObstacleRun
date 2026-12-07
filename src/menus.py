"""Экраны главного меню, паузы, рекордов и завершения игры."""

from math import ceil

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectFrame
from panda3d.core import TextNode

from src import settings
from src.gui import (
    CARD, GOLD, INK, LINE, MEDAL_COLORS, MUTED, TEAL, WARNING, Widgets,
    format_time, medal_badge, rectangle, shade,
)
from src.results import Medal
from src.screens import Screen
from src.settings_menu import build_settings


class Menus:
    def __init__(self, aspect_root, screen_root, font, sound=None) -> None:
        self.root = aspect_root.attach_new_node("menus")
        self.scenic_shade = shade(screen_root, 0.91, 0.00)
        self.modal_shade = shade(screen_root, 0.57, 0.45)
        self.widgets = Widgets(font, sound)
        self.aspect = 16 / 9
        self.page = None
        self.screen = None
        self.buttons = {}
        self.age = 0.0
        self.video_status = None
        self._video_text = None

    def destroy(self) -> None:
        if self.page is not None:
            self.page.destroy()
        self.root.remove_node()
        self.scenic_shade.remove_node()
        self.modal_shade.remove_node()

    def resize(self, aspect: float) -> None:
        self.aspect = aspect
        if self.page is None:
            return
        if self.screen is Screen.MAIN:
            self.root.set_x(-aspect + 0.15)
            width = 1.26
        else:
            self.root.set_x(0.0)
            width = (1.42 if self.screen in (Screen.PAUSE, Screen.CONFIRM,
                                             Screen.VIDEO) else 2.40)
        self.root.set_scale(min(1.0, max(0.3, (2 * aspect - 0.13) / width)))

    def show(self, app) -> None:
        if self.page is not None:
            self.page.destroy()
        self.page = None
        self.buttons = {}
        self.video_status = None
        self._video_text = None
        self.screen = app.current
        self.scenic_shade.hide()
        self.modal_shade.hide()
        if self.screen in (Screen.PLAYING, Screen.CELEBRATION):
            return
        if self.screen is Screen.MAIN:
            self.scenic_shade.show()
        else:
            self.modal_shade.show()
        self.page = DirectFrame(parent=self.root, relief=None)
        self.page.set_transparency(True)
        pages = {
            Screen.MAIN: self._main, Screen.PAUSE: self._pause,
            Screen.SETTINGS: self._settings, Screen.RECORDS: self._records,
            Screen.CONTROLS: self._controls, Screen.ABOUT: self._about,
            Screen.VICTORY: self._victory, Screen.CONFIRM: self._confirm,
            Screen.VIDEO: self._video,
        }
        pages[self.screen](app)
        self.resize(self.aspect)
        self.age = 0.0
        self.update(0.0, app)

    def update(self, dt: float, app) -> None:
        if self.page is None:
            return
        self.age = min(0.24, self.age + dt)
        amount = 1.0 - (1.0 - self.age / 0.24) ** 3
        self.page.set_z(-0.027 * (1.0 - amount))
        self.page.set_color_scale(1, 1, 1, 0.10 + 0.90 * amount)
        if self.video_status is not None and app.trial is not None:
            seconds = max(0, ceil(app.trial.remaining))
            keep = app.can_keep_video
            state = (seconds, keep)
            if self._video_text != state:
                self._video_text = state
                warning = (f"Возврат через {seconds} с" if keep
                           else f"Проверка видеорежима · {seconds} с")
                self.video_status.setText(warning)
                button = self.buttons["Сохранить"]
                button["state"] = DGG.NORMAL if keep else DGG.DISABLED

    def _label(self, text, x, z, size, **kwargs):
        return self.widgets.label(self.page, text, x, z, size, **kwargs)

    def _button(self, title, action, x, z, width, **kwargs):
        button = self.widgets.button(self.page, title, action, x, z, width,
                                     **kwargs)
        self.buttons[title] = button
        return button

    def _panel(self, title, *, half=1.20, low=-0.80, high=0.78):
        rectangle(self.page, (-half, half, low, high), INK)
        rectangle(self.page, (-half, -half + 0.012, high - 0.24, high), TEAL)
        self._label(title, -half + 0.12, high - 0.145, 0.089)

    def _main(self, app):
        self._label("OBSTACLE", 0, 0.68, 0.158)
        self._label("RUN", 0, 0.48, 0.195, color=TEAL)
        rectangle(self.page, (0.50, 1.14, 0.521, 0.537), TEAL)
        self._label("Полоса препятствий над облаками", 0.0, 0.355, 0.048,
                    color=MUTED)
        actions = (
            ("Играть", app.play),
            ("Рекорды", lambda: app.open(Screen.RECORDS)),
            ("Настройки", lambda: app.open(Screen.SETTINGS)),
            ("Управление", lambda: app.open(Screen.CONTROLS)),
            ("Об игре", lambda: app.open(Screen.ABOUT)),
            ("Выход", app.game.userExit),
        )
        for index, (title, action) in enumerate(actions):
            style = "primary" if index == 0 else "standard"
            self._button(title, action, 0, 0.21 - index * 0.145, 1.16,
                         style=style, align=TextNode.A_left, height=0.12,
                         size=0.054)
        version = f"Версия {settings.VERSION}"
        self._label(version, 0, -0.850, 0.045, color=MUTED)
        if app.message:
            self._label(app.message, 0, -0.737, 0.037, color=WARNING, wrap=32)

    def _pause(self, app):
        self._panel("Пауза", half=0.69, high=0.69, low=-0.68)
        progress = app.game.progress
        time = format_time(progress.elapsed)
        total = len(app.game.level.coins)
        summary = f"{time}   ·   Монеты {progress.coins}/{total}"
        self._label(summary, -0.57, 0.438, 0.048, color=MUTED)
        actions = (
            ("Продолжить", app.back),
            ("Начать заново", app.request_restart),
            ("Настройки", lambda: app.open(Screen.SETTINGS)),
            ("Управление", lambda: app.open(Screen.CONTROLS)),
            ("В главное меню", app.to_main),
            ("Выйти из игры", app.game.userExit),
        )
        for index, (title, action) in enumerate(actions):
            style = "primary" if index == 0 else "standard"
            self._button(title, action, -0.57, 0.31 - index * 0.144, 1.14,
                         style=style, align=TextNode.A_left, height=0.116)
        self._label("Esc   Продолжить", -0.57, -0.585, 0.036, color=MUTED)

    def _settings(self, app):
        self._panel("Настройки", high=0.80, low=-0.81)
        build_settings(self.page, self.widgets, app, self._button)

    def _records(self, app):
        self._panel("Личные рекорды")
        records = app.game.records
        previous = app.game.previous_records
        self._label("Трасса 0.8.0", -1.08, .50, .038, color=TEAL)
        coins = len(app.game.level.coins)
        metrics = (
            ("Лучшее время", format_time(records.best_time)),
            ("Максимум монет", f"{records.most_coins}/{coins}"),
            ("Успешные прохождения", str(records.completions)),
        )
        for index, (label, value) in enumerate(metrics):
            x = -1.08 + index * 0.74
            rectangle(self.page, (x, x + 0.68, 0.17, 0.45), CARD)
            self._label(label, x + 0.06, 0.345, 0.038, color=MUTED)
            self._label(value, x + 0.06, 0.228, 0.074, color=GOLD)
        if records.best_medal is None:
            message = "Медали появятся после первого финиша"
        else:
            message = f"Лучшая медаль · {records.best_medal.label}"
        self._label(message, -1.08, 0.035, 0.048, color=TEAL)
        for index, medal in enumerate(Medal):
            x = -0.78 + index * 0.76
            if medal is records.best_medal:
                rectangle(self.page, (x - 0.31, x + 0.31, -0.40, -0.032), CARD)
                rectangle(self.page, (x - 0.31, x + 0.31, -0.40, -0.389), TEAL)
            medal_badge(self.page, medal, x, -0.167, 0.145)
            self._label(medal.label, x, -0.344, 0.043,
                        color=MEDAL_COLORS[medal], align=TextNode.A_center)
        if previous.completions:
            self._label("Предыдущая редакция трассы", -1.08, -.462, .039,
                        color=TEAL)
            archive = (f"{format_time(previous.best_time)}  ·  "
                       f"Монеты {previous.most_coins}/{coins}  ·  "
                       f"{previous.best_medal.label}  ·  "
                       f"Прохождений {previous.completions}")
            self._label(archive, -1.08, -.519, .040, color=MUTED)
        if app.message:
            self._label(app.message, -1.08, -.585, .038, color=WARNING)
        self._button("Назад", app.back, -1.08, -0.675, 0.53)
        if records.completions:
            self._button("Сбросить рекорды", app.request_clear_records,
                         0.25, -0.675, 0.84, style="danger")

    def _controls(self, app):
        self._panel("Управление")
        navigation = (
            ("WASD", "Перемещение"), ("Пробел", "Прыжок"),
            ("C", "Смена вида камеры"), ("ПКМ", "Вращение орбитальной камеры"),
            ("Колесо", "Расстояние камеры"), ("R", "Перезапуск попытки"),
            ("Esc", "Пауза и возврат из меню"),
        )
        for index, (key, action) in enumerate(navigation):
            z = 0.43 - index * 0.124
            rectangle(self.page, (-1.08, -0.75, z - 0.040, z + 0.045), CARD)
            self._label(key, -0.915, z - 0.015, 0.042, align=TextNode.A_center)
            self._label(action, -0.68, z - 0.015, 0.041)
        items = (
            ("Бирюзовый", "Обычный настил", TEAL),
            ("Синий", "Движущиеся настилы\nи ускорители",
             (0.48, 0.72, 1, 1)),
            ("Янтарный", "Падающий настил", GOLD),
            ("Фиолетовый", "Трамплин подбрасывает", (0.82, 0.65, 1, 1)),
            ("Красный", "Балка и маятник опасны", WARNING),
        )
        rectangle(self.page, (0.23, 1.09, -0.45, 0.47), CARD)
        z = 0.365
        for color_name, description, color in items:
            self._label(color_name, 0.31, z, 0.037, color=color)
            self._label(description, 0.31, z - 0.051, 0.037, color=MUTED)
            z -= 0.153 if "\n" in description else 0.117
        hint = ("Маяк зеленеет и сохраняет точку возврата. "
                "Золотые монеты влияют на медаль.")
        self._label(hint, -1.08, -0.535, 0.039, color=MUTED)
        self._button("Назад", app.back, -1.08, -0.674, 0.53)

    def _about(self, app):
        self._panel("Об игре")
        self._label("Obstacle Run", -1.08, 0.45, 0.074, color=TEAL)
        self._label("Трёхмерный платформер с полосой препятствий", -1.08,
                    0.342, 0.053)
        description = ("Преодолевайте парящие острова, собирайте монеты "
                       "и улучшайте своё время.")
        self._label(description, -1.08, 0.247, 0.042, color=MUTED)
        self._label("Автор — Грудин Артём Андреевич", -1.08, 0.148, 0.050)
        self._label(
            "Проект разработан в рамках учебной технологической "
            "(проектно-технологической) практики Поволжского государственного "
            "университета телекоммуникаций и информатики (ПГУТИ).",
            -1.08, 0.049, 0.043, wrap=48,
            color=MUTED,
        )
        self._label("09.03.02 «Информационные системы и технологии»",
                    -1.08, -0.10, 0.047, color=MUTED)
        self._label("Python · Panda3D · процедурная низкополигональная сцена",
                    -1.08, -0.23, 0.046)
        self._label("Шрифт Noto Sans · лицензия SIL Open Font License 1.1",
                    -1.08, -0.32, 0.041, color=MUTED)
        self._label(f"Версия {settings.VERSION}", -1.08, -0.438, 0.046,
                    color=TEAL)
        self._button("Назад", app.back, -1.08, -0.67, 0.53)

    def _victory(self, app):
        self._panel("Уровень пройден!", high=0.76, low=-0.74)
        result = app.game.result
        progress = app.game.progress
        rectangle(self.page, (-1.08, -0.35, -0.36, 0.454), CARD)
        medal_badge(self.page, result.medal, -0.715, 0.04, 0.30)
        self._label(result.medal.label, -0.715, -0.29, 0.066,
                    align=TextNode.A_center, color=MEDAL_COLORS[result.medal])
        coins = len(app.game.level.coins)
        metrics = (
            ("Время", format_time(progress.elapsed)),
            ("Монеты", f"{progress.coins}/{coins}"),
            ("Падения", str(progress.falls)),
            ("Столкновения", str(progress.hits)),
        )
        for index, (label, value) in enumerate(metrics):
            x = -0.24 + index % 2 * 0.69
            z = 0.454 - index // 2 * 0.264
            rectangle(self.page, (x, x + 0.62, z - 0.225, z), CARD)
            self._label(label, x + 0.06, z - 0.072, 0.043, color=MUTED)
            self._label(value, x + 0.06, z - 0.166, 0.072)
        self._label(f"Лучшее время   {format_time(result.best_time)}", -0.24,
                    -0.174, 0.048, color=GOLD)
        if result.new_record:
            self._label("Новый личный рекорд!", -0.24, -0.267, 0.042,
                        color=TEAL)
        if not result.saved:
            self._label("Файл рекордов недоступен", -0.24, -0.354, 0.041,
                        color=WARNING)
        self._button("Играть снова", app.play, -1.08, -0.565, 0.68,
                     style="primary")
        self._button("Рекорды", lambda: app.open(Screen.RECORDS),
                     -0.32, -0.565, 0.61)
        self._button("В главное меню", app.to_main, 0.37, -0.565, 0.71)

    def _confirm(self, app):
        dialog = app.confirmation
        self._panel(dialog.title, half=0.71, high=0.38, low=-0.33)
        self._label(dialog.message, -0.59, 0.036, 0.048, color=MUTED, wrap=24)
        self._button("Отмена", app.back, -0.59, -0.205, 0.45)
        self._button(dialog.button, app.accept_confirmation, -0.06, -0.205,
                     0.65, style="danger", size=0.042)

    def _video(self, app):
        self._panel("Сохранить видеорежим?", half=0.71, high=0.38, low=-0.33)
        self.video_status = self._label("", -0.59, 0.018, 0.054, color=WARNING)
        self._button("Вернуть", app.cancel_video, -0.59, -0.19, 0.50)
        self._button("Сохранить", app.keep_video, 0.04, -0.19, 0.55,
                     style="primary")

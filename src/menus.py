"""Экраны главного меню, паузы, рекордов и завершения игры."""

from math import ceil

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectFrame
from panda3d.core import TextNode

from src import settings
from src.character_picker import CharacterPicker
from src.gui import (
    CARD, GOLD, INK, LINE, MEDAL_COLORS, MUTED, TEAL, WARNING, Widgets,
    format_time, medal_badge, rectangle, shade,
)
from src.results import Medal, Records, medal_checks
from src.screens import Screen
from src.settings_menu import build_settings


class Menus:
    def __init__(self, aspect_root, screen_root, font, sound=None) -> None:
        self.aspect_root = aspect_root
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
        self.character_picker = None

    def destroy(self) -> None:
        self._close_character_picker()
        if self.page is not None:
            self.page.destroy()
        self.root.remove_node()
        self.scenic_shade.remove_node()
        self.modal_shade.remove_node()

    def resize(self, aspect: float) -> None:
        self.aspect = aspect
        if self.character_picker is not None:
            self.character_picker.resize(aspect)
        if self.page is None:
            return
        if self.screen is Screen.MAIN:
            self.root.set_x(-aspect + 0.15)
            width = 1.26
        else:
            self.root.set_x(0.0)
            if self.screen is Screen.VICTORY:
                width = 2.76
            else:
                width = (1.42 if self.screen in (Screen.PAUSE, Screen.CONFIRM,
                                                 Screen.VIDEO) else 2.40)
        self.root.set_scale(min(1.0, max(0.3, (2 * aspect - 0.13) / width)))

    def show(self, app) -> None:
        self._close_character_picker()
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
            Screen.BIOMES: self._biomes, Screen.LEVELS: self._levels,
            Screen.SETTINGS: self._settings, Screen.RECORDS: self._records,
            Screen.CONTROLS: self._controls, Screen.ABOUT: self._about,
            Screen.VICTORY: self._victory, Screen.CONFIRM: self._confirm,
            Screen.CAMPAIGN_COMPLETE: self._campaign_complete,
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
        if self.character_picker is not None:
            self.character_picker.update(dt)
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

    def _close_character_picker(self):
        if self.character_picker is not None:
            self.character_picker.destroy()
            self.character_picker = None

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
            ("Играть", lambda: app.open(Screen.BIOMES)),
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
        if app.game.profile.finished:
            self._button("Итоги кампании", lambda: app.open(Screen.CAMPAIGN_COMPLETE),
                         0, -.686, 1.16, height=.10, size=.049)
        if app.message:
            self._label(app.message, 0, -0.737, 0.037, color=WARNING, wrap=32)
        self.character_picker = CharacterPicker(self.aspect_root, app, self.widgets)

    def _campaign_complete(self, app):
        self._panel("Кампания завершена!")
        catalog = app.game.catalog
        completed, medals, coins = app.game.profile.totals(catalog)
        self._label(f"Пройдено уровней {completed} из {len(catalog.order)}",
                    -1.05, .39, .061, color=TEAL)
        for index, medal in enumerate(reversed(tuple(Medal))):
            x = -.73 + index * .73
            medal_badge(self.page, medal, x, .135, .12)
            self._label(f"{medal.label} · {medals[medal]}", x, -.035, .043,
                        align=TextNode.A_center)
        self._label(f"Монеты по лучшим результатам · {coins}",
                    -1.05, -.22, .052, color=GOLD)
        self._button("Выбор уровня", app.level_select, 0, -.39, 1.75, style="primary")
        self._button("Рекорды", lambda: app.open(Screen.RECORDS), -.48, -.59, .87)
        self._button("Главное меню", app.to_main, .49, -.59, .92)
        if app.game.result is not None and not app.game.result.saved:
            self._label("Файл рекордов недоступен", -1.05, -.73, .037, color=WARNING)

    def _biomes(self, app):
        self._panel("Выбор биома")
        catalog = app.game.catalog
        completed = app.game.profile.completed
        for index, biome in enumerate(catalog.biomes.values()):
            z = .44 - index * .208
            rectangle(self.page, (-1.08, 1.08, z - .12, z + .064), CARD)
            self._label(biome.name, -.99, z - .010, .055)
            cleared = sum(key in completed for key in biome.levels)
            if biome.levels and catalog.available(biome.levels[0], completed):
                status = ("Биом завершён" if cleared == len(biome.levels)
                          else f"Пройдено {cleared}/{len(biome.levels)}")
                self._label(status,
                            -.99, z - .075, .039, color=TEAL)
                self._button("Выбрать", lambda key=biome.id: app.choose_biome(key),
                             .48, z - .025, .49, style="primary", height=.093)
            else:
                status = "Закрыт" if biome.levels else "В разработке"
                self._label(status, -.99, z - .075, .039, color=MUTED)
        self._button("Назад", app.back, -1.08, -.68, .53)

    def _levels(self, app):
        game = app.game
        biome = game.catalog.biomes[app.selected_biome]
        self._panel(biome.name)
        for index, key in enumerate(biome.levels):
            course = game.catalog.courses[key]
            record = game.profile.records.get(course.record_key, Records())
            available = game.catalog.available(key, game.profile.completed)
            z = .445 - index * .354
            rectangle(self.page, (-1.08, 1.08, z - .214, z + .057), CARD)
            self._label(f"{course.number}. {course.name}", -.99, z - .018, .055)
            medal = record.best_medal.label if record.best_medal else "Без медали"
            self._label(f"{medal}   ·   {format_time(record.best_time)}",
                        -.99, z - .096, .046, color=GOLD if record.best_medal else MUTED)
            self._label(f"Монеты {record.most_coins}/{len(course.coins)}",
                        -.99, z - .165, .042, color=MUTED)
            if available:
                self._button(f"Играть {course.number}", lambda level=key: app.play(level),
                             .52, z - .107, .45, style="primary", height=.094)
                self._label("Доступен", .52, z - .185, .031, color=TEAL)
            else:
                self._label("Закрыт", .52, z - .123, .040, color=MUTED)
        self._button("Назад", app.back, -1.08, -.68, .53)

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
        game = app.game
        course = game.catalog.courses[app.records_level]
        records = game.profile.records.get(course.record_key, Records())
        archives = []
        if course.id == game.catalog.first:
            archives.append(("Предыдущая редакция трассы", game.previous_records))
        for revision in range(course.revision - 1, 0, -1):
            key = course.id if revision == 1 else f"{course.id}@{revision}"
            old = game.profile.records.get(key)
            if old is not None:
                versions = ({1: "0.9.1", 2: "0.9.3"} if course.biome == "ruins"
                            else {1: "0.9.3"})
                version = "0.9.7" if revision == course.revision - 1 else versions.get(
                    revision, revision,
                )
                archives.append((f"Редакция {version}", old))
        self._label(f"{course.number}. {course.name}", -1.08, .50, .042, color=TEAL)
        self._button("‹", lambda: app.change_records(-1), .73, .517, .13, height=.069)
        self._button("›", lambda: app.change_records(1), .94, .517, .13, height=.069)
        coins = len(course.coins)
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
        populated = [(title, old) for title, old in archives if old.completions]
        for index, (title, old) in enumerate(populated[:3]):
            time = format_time(old.best_time)
            coin_count = str(old.most_coins)
            y = -.456 - .043 * index
            if title == "Предыдущая редакция трассы":
                self._label(title, -1.08, y, .039, color=TEAL)
                y -= .043
                coin_count += f"/{coins}"
            else:
                time = f"{title}  ·  {time}"
                if populated[0][0] == "Предыдущая редакция трассы":
                    y -= .043
            archive = (f"{time}  ·  Монеты {coin_count}  ·  {old.best_medal.label}  ·  "
                       f"Прохождений {old.completions}")
            self._label(archive, -1.08, y, .035, color=MUTED)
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
            ("C", "Смена вида камеры"), ("Мышь", "Поворот умной и свободной камер"),
            ("F", "Центрировать умную камеру"),
            ("Колесо", "Расстояние камеры"), ("R", "Перезапуск попытки"),
            ("Esc", "Пауза и возврат из меню"), ("E", "Активировать механизм"),
        )
        for index, (key, action) in enumerate(navigation):
            z = 0.43 - index * 0.108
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
        self._panel("Уровень пройден!", half=1.38, high=0.76, low=-0.74)
        result = app.game.result
        progress = app.game.progress
        course = app.game.level.course
        self._label(f"{course.number}. {course.name}", -1.26, .493, .046, color=TEAL)
        rectangle(self.page, (-1.26, -.78, -.354, .454), CARD)
        medal_badge(self.page, result.medal, -1.02, .087, .205)
        self._label(result.medal.label, -1.02, -.190, .054,
                    align=TextNode.A_center, color=MEDAL_COLORS[result.medal])
        coins = len(app.game.level.coins)
        metrics = (
            ("Время", format_time(progress.elapsed)),
            ("Монеты", f"{progress.coins}/{coins}"),
            ("Падения", str(progress.falls)),
            ("Столкновения", str(progress.hits)),
        )
        for index, (label, value) in enumerate(metrics):
            x = -.74 + index % 2 * .425
            z = .454 - index // 2 * .251
            rectangle(self.page, (x, x + .398, z - .213, z), CARD)
            self._label(label, x + .029, z - .069, .037, color=MUTED)
            self._label(value, x + .029, z - .156, .059)
        self._label(f"Лучшее время   {format_time(result.best_time)}", -.74,
                    -.098, .043, color=GOLD)
        if result.new_record:
            self._label("Новый личный рекорд!", -.74, -.200, .041,
                        color=TEAL)
        if not result.saved:
            self._label("Файл рекордов недоступен", -.74, -.302, .036,
                        color=WARNING)
        self._medal_requirements(course, progress, result.medal)
        next_level = app.next_level()
        if app.game.new_level:
            new = app.game.catalog.courses[app.game.new_level]
            self._label(f"Открыт уровень {new.number} · {new.name}", -1.08,
                        -.462, .042, color=TEAL)
        elif course.id == app.game.biome.levels[-1]:
            self._label(f"Биом «{app.game.biome.name}» завершён", -1.08,
                        -.462, .042, color=TEAL)
        x = -1.08
        if next_level:
            self._button("Следующий уровень", lambda: app.play(next_level),
                         x, -.595, .56, style="primary", size=.035)
            x += .60
        for label, action in (("Играть снова", app.play),
                              ("Выбор уровня", app.level_select),
                              ("Главное меню", app.to_main)):
            self._button(label, action, x, -.595, .49, size=.039)
            x += .53

    def _medal_requirements(self, course, progress, awarded):
        rectangle(self.page, (.14, 1.26, -.435, .454), CARD)
        self._label("Условия получения медалей", .20, .356, .044)
        labels = {"elapsed": "Время", "coins": "Монеты",
                  "falls": "Падения", "hits": "Столкновения"}
        checks = {}
        for medal, z in ((Medal.GOLD, .252), (Medal.SILVER, .026)):
            self._label(medal.label, .20, z, .043, color=MEDAL_COLORS[medal])
            checks[medal] = medal_checks(progress, medal, course.medals)
            for index, check in enumerate(checks[medal]):
                mark = "Да" if check.met else "Нет"
                sign = "от" if check.field == "coins" else "до"
                limit = format_time(check.limit) if check.field == "elapsed" else check.limit
                line = f"{mark} · {labels[check.field]} {sign} {limit}"
                self._label(line, .20 + index % 2 * .50, z - .064 - index // 2 * .060,
                            .034, color=TEAL if check.met else WARNING)
        self._label("Бронза · Финиш достигнут", .20, -.199, .036,
                    color=MEDAL_COLORS[Medal.BRONZE])
        if awarded < Medal.GOLD:
            next_medal = Medal(awarded + 1)
            self._label(f"До медали «{next_medal.label}»", .20, -.276, .035)
            missing = []
            for check in checks[next_medal]:
                if check.met:
                    continue
                positive = check.field == "coins"
                amount = (format_time(max(.01, check.remaining))
                          if check.field == "elapsed" else check.remaining)
                missing.append(f"{labels[check.field]} {'+' if positive else '-'}{amount}")
            for index, item in enumerate(missing):
                self._label(item, .20 + index % 2 * .50, -.334 - index // 2 * .058,
                            .034, color=WARNING)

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

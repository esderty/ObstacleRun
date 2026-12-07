"""Редактируемая форма параметров с переиспользуемыми переключателями."""

from dataclasses import replace

from panda3d.core import TextNode

from src import settings
from src.camera import CameraMode
from src.gui import MUTED, TEAL, WARNING, Widgets
from src.preferences import Preferences, Quality, VideoMode


def build_settings(parent, widgets: Widgets, screens, button) -> None:
    app = screens
    rows = []

    def row(label, field, x, z, choices, render_value=str):
        widgets.label(parent, label, x, z - 0.013, 0.043)
        value = widgets.label(parent, "", x + 0.775, z - 0.013, 0.043,
                              align=TextNode.A_center, color=TEAL)
        rows.append((field, value, render_value))

        def move(direction):
            items = tuple(choices())
            current = read(field)
            index = items.index(current) if current in items else 0
            update(field, items[(index + direction) % len(items)])
            refresh()

        widgets.button(parent, "‹", lambda: move(-1), x + 0.49, z, 0.095,
                       height=0.075, size=0.060)
        widgets.button(parent, "›", lambda: move(1), x + 0.966, z, 0.095,
                       height=0.075, size=0.060)

    def read(field):
        if field in ("size", "fullscreen"):
            return getattr(app.draft.video, field)
        return getattr(app.draft, field)

    def update(field, value):
        video = app.draft.video
        if field == "size":
            app.draft = replace(app.draft, video=replace(video, size=value))
        elif field == "fullscreen":
            available = app.display.resolutions(value)
            size = video.size if video.size in available else available[-1]
            app.draft = replace(app.draft, video=VideoMode(size, value))
        else:
            app.draft = replace(app.draft, **{field: value})

    def refresh():
        for field, value, render_value in rows:
            value.setText(render_value(read(field)))

    def reset_fields():
        defaults = Preferences()
        options = app.display.resolutions(False)
        if defaults.video.size not in options:
            width, height = defaults.video.size
            size = min(options, key=lambda mode: abs(mode[0] - width)
                       + abs(mode[1] - height))
            defaults = replace(defaults, video=VideoMode(size))
        app.draft = defaults
        refresh()

    def resolution_options():
        mode = app.draft.video
        options = app.display.resolutions(mode.fullscreen)
        if not mode.fullscreen:
            options = tuple(sorted({*options, mode.size}))
        return options

    left, right = -1.08, 0.085
    widgets.label(parent, "Графика", left, 0.42, 0.057, color=TEAL)
    widgets.label(parent, "Управление", right, 0.42, 0.057, color=TEAL)
    row("Режим окна", "fullscreen", left, 0.29, lambda: (False, True),
        lambda value: "Полный экран" if value else "Оконный")
    row("Разрешение", "size", left, 0.15, resolution_options,
        lambda size: f"{size[0]} × {size[1]}")
    row("Верт. синхр.", "vsync", left, 0.01, lambda: (False, True),
        lambda value: "Вкл." if value else "Выкл.")
    row("Предел кадров", "fps_limit", left, -0.13,
        lambda: settings.FPS_LIMITS,
        lambda limit: f"{limit} кадр/с" if limit else "Без лимита")
    row("Качество", "quality", left, -0.27, lambda: Quality,
        lambda value: value.value)
    row("Чувствит. мыши", "sensitivity", right, 0.29,
        lambda: settings.MOUSE_SENSITIVITIES, lambda value: f"{value:.2f}")
    row("Инверсия по Y", "invert_y", right, 0.15, lambda: (False, True),
        lambda value: "Вкл." if value else "Выкл.")
    row("Расстояние", "camera_distance", right, 0.01,
        lambda: settings.CAMERA_DISTANCES, lambda value: f"{value:.0%}")
    row("Вид при старте", "camera_mode", right, -0.13, lambda: CameraMode,
        lambda value: value.value)

    widgets.label(parent, "Верт. синхронизация действует после перезапуска.",
                  left, -0.43, 0.038, color=MUTED)
    note = "Качество меняет тени, детали, частицы и дальность вида."
    widgets.label(parent, note, left, -0.50, 0.038, color=MUTED)
    if app.message:
        widgets.label(parent, app.message, left, -0.58, 0.038, color=WARNING)
    button("Применить", app.apply_settings, left, -0.70, 0.55,
           style="primary")
    button("Сбросить настройки", reset_fields, -0.45, -0.70, 0.86)
    button("Назад", app.back, 0.58, -0.70, 0.53)
    refresh()

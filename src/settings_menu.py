"""Редактируемая форма параметров с переиспользуемыми переключателями."""

from dataclasses import replace

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectSlider
from panda3d.core import TextNode

from src import settings
from src.camera import CameraMode
from src.gui import LINE, MUTED, TEAL, WARNING, Widgets
from src.preferences import Quality, VideoMode


def build_settings(parent, widgets: Widgets, screens, button) -> None:
    app = screens
    left = -1.08
    button("Графика и управление", lambda: app.show_audio_settings(False),
           left, .441, .86,
           style="standard" if app.settings_audio else "primary", height=.094)
    button("Звук", lambda: app.show_audio_settings(True),
           -.16, .441, .35,
           style="primary" if app.settings_audio else "standard", height=.094)
    if app.settings_audio:
        _build_audio(parent, widgets, app, button)
    else:
        _build_graphics_and_controls(parent, widgets, app)
    if app.message:
        widgets.label(parent, app.message, left, -.601, .037, color=WARNING)
    button("Применить", app.apply_settings, left, -.70, .55, style="primary")
    button("Сбросить настройки", app.reset_settings, -.45, -.70, .86)
    button("Назад", app.back, .58, -.70, .53)


def _build_audio(parent, widgets, app, button):
    fields = (
        ("Общая громкость", "master"), ("Музыка", "music"),
        ("Игровые эффекты", "effects"), ("Окружение", "ambience"),
        ("Интерфейс", "interface"),
    )

    def volume_slider(title, field, z):
        widgets.label(parent, title, -1.08, z - .014, .048)
        amount = getattr(app.draft.audio, field)
        value = widgets.label(parent, f"{amount} %", 1.10, z - .014, .047,
                              align=TextNode.A_right, color=TEAL)
        slider = DirectSlider(
            parent=parent, range=(0, 100), value=amount, scrollSize=1,
            pageSize=10, pos=(.27, 0, z), frameSize=(-.55, .55, -.04, .04),
            relief=DGG.FLAT, frameColor=LINE, frameVisibleScale=(1, .30),
            thumb_relief=DGG.FLAT, thumb_frameColor=TEAL,
            thumb_frameSize=(-.034, .034, -.035, .035),
            thumb_clickSound=None, thumb_rolloverSound=None, sortOrder=2,
        )

        def update():
            amount = round(slider.getValue())
            value.setText(f"{amount} %")
            app.preview_audio(replace(app.draft.audio, **{field: amount}))

        slider["command"] = update

    for index, (title, field) in enumerate(fields):
        volume_slider(title, field, .255 - index * .13)

    muted = app.draft.audio.muted
    mute_title = "Без звука · Вкл." if muted else "Без звука · Выкл."
    button(mute_title, app.toggle_mute, -1.08, -.423, .71,
           style="primary" if muted else "standard", height=.094)
    button("Проверить эффекты", app.game.audio.preview_effect, .27, -.423,
           .84, height=.094)
    note = ("Изменения слышны сразу. «Применить» сохраняет их."
            if app.game.audio.available else "Аудиоустройство недоступно.")
    widgets.label(parent, note, -1.08, -.527, .039, color=MUTED)


def _build_graphics_and_controls(parent, widgets, screens):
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

    def resolution_options():
        mode = app.draft.video
        options = app.display.resolutions(mode.fullscreen)
        if not mode.fullscreen:
            options = tuple(sorted({*options, mode.size}))
        return options

    left, right = -1.08, 0.085
    widgets.label(parent, "Графика", left, 0.285, 0.057, color=TEAL)
    widgets.label(parent, "Управление", right, 0.285, 0.057, color=TEAL)
    row("Режим окна", "fullscreen", left, 0.174, lambda: (False, True),
        lambda value: "Полный экран" if value else "Оконный")
    row("Разрешение", "size", left, 0.043, resolution_options,
        lambda size: f"{size[0]} × {size[1]}")
    row("Верт. синхр.", "vsync", left, -0.088, lambda: (False, True),
        lambda value: "Вкл." if value else "Выкл.")
    row("Предел кадров", "fps_limit", left, -0.219,
        lambda: settings.FPS_LIMITS,
        lambda limit: f"{limit} кадр/с" if limit else "Без лимита")
    row("Качество", "quality", left, -0.350, lambda: Quality,
        lambda value: value.value)
    row("Чувствит. мыши", "sensitivity", right, 0.174,
        lambda: settings.MOUSE_SENSITIVITIES, lambda value: f"{value:.2f}")
    row("Инверсия по Y", "invert_y", right, 0.043, lambda: (False, True),
        lambda value: "Вкл." if value else "Выкл.")
    row("Расстояние", "camera_distance", right, -0.088,
        lambda: settings.CAMERA_DISTANCES, lambda value: f"{value:.0%}")
    row("Вид при старте", "camera_mode", right, -0.219, lambda: CameraMode,
        lambda value: value.value)

    widgets.label(parent, "Верт. синхронизация действует после перезапуска.",
                  left, -0.463, 0.038, color=MUTED)
    note = "Качество меняет тени, детали, частицы и дальность вида."
    widgets.label(parent, note, left, -0.523, 0.038, color=MUTED)
    refresh()

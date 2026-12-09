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
    for name, tab, x, width in (
        ("Графика", "graphics", left, .48),
        ("Камера", "camera", -.54, .48),
        ("Звук", "audio", 0., .35),
        ("Диагностика", "diagnostics", .40, .65),
    ):
        button(name, lambda tab=tab: app.show_settings_tab(tab), x, .441, width,
               style="primary" if app.settings_tab == tab else "standard", height=.094)
    if app.settings_tab == "audio":
        _build_audio(parent, widgets, app, button)
    elif app.settings_tab == "diagnostics":
        _build_diagnostics(parent, widgets, app)
    else:
        camera = app.settings_tab == "camera"
        _build_choices(parent, widgets, app, camera=camera)
        if camera:
            button("Сбросить камеру", app.reset_camera_settings, left, -.52, .78, height=.085)
    if app.message:
        widgets.label(parent, app.message, left, -.601, .037, color=WARNING)
    button("Применить", app.apply_settings, left, -.70, .55, style="primary")
    button("Сбросить настройки", app.reset_settings, -.45, -.70, .86)
    button("Назад", app.back, .58, -.70, .53)


def _build_diagnostics(parent, widgets, app):
    game = app.game
    gpu = game.graphics
    hardware = game.hardware
    preset = app.preferences.quality.value
    width, height = app.display.current_mode().size
    mode = str(game.pipeline) if not game.pipeline.is_default() else "Однопоточный"
    memory = f"{hardware.memory_bytes / 2**30:.1f} ГиБ" if hardware.memory_bytes else "—"
    vram = f"{gpu.dedicated_bytes / 2**30:.1f} ГиБ" if gpu.dedicated_bytes else "—"
    rows = (
        ("Активная видеокарта", gpu.renderer or "—"),
        ("Графический API", f"{gpu.api}  {gpu.version}".strip() or "—"),
        ("Процессор", hardware.processor),
        ("Доступные потоки CPU", str(hardware.available_processors or "—")),
        ("ОЗУ / выделенная VRAM", f"{memory} / {vram}"),
        ("Конвейер", mode),
        ("Пресет и разрешение", f"{preset} · {width} × {height}"),
    )
    for index, (label, value) in enumerate(rows):
        y = .275 - .105 * index
        widgets.label(parent, label, -1.08, y, .039, color=MUTED)
        widgets.label(parent, value, -.43, y, .040)
    detected = ", ".join(adapter.name for adapter in hardware.adapters) or "—"
    widgets.label(parent, "Обнаруженные адаптеры", -1.08, -.495, .039, color=MUTED)
    widgets.label(parent, detected, -.43, -.495, .036)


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


def _build_choices(parent, widgets, screens, *, camera):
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
        if hasattr(app.draft.smart_camera, field):
            return getattr(app.draft.smart_camera, field)
        if hasattr(app.draft.performance, field):
            return getattr(app.draft.performance, field)
        if field == "quality" and app.draft.performance.automatic:
            return None
        return getattr(app.draft, field)

    def update(field, value):
        video = app.draft.video
        if field == "size":
            app.draft = replace(app.draft, video=replace(video, size=value))
        elif field == "fullscreen":
            available = app.display.resolutions(value)
            size = video.size if video.size in available else available[-1]
            app.draft = replace(app.draft, video=VideoMode(size, value))
        elif hasattr(app.draft.smart_camera, field):
            smart = replace(app.draft.smart_camera, **{field: value})
            app.draft = replace(app.draft, smart_camera=smart)
        elif field == "quality":
            performance = replace(app.draft.performance, automatic=value is None,
                                  calibration="")
            app.draft = replace(app.draft, quality=value or app.draft.quality,
                                performance=performance)
        elif hasattr(app.draft.performance, field):
            performance = replace(app.draft.performance, **{field: value})
            app.draft = replace(app.draft, performance=performance)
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
    def enabled(value):
        return "Вкл." if value else "Выкл."

    def percent(value):
        return f"{value:.0%}"

    if camera:
        widgets.label(parent, "Управление видом", left, .285, .057, color=TEAL)
        widgets.label(parent, "Умная камера", right, .285, .057, color=TEAL)
        row("Вид при старте", "camera_mode", left, .174, lambda: CameraMode,
            lambda value: value.value)
        row("Чувствительность", "sensitivity", left, .043,
            lambda: settings.MOUSE_SENSITIVITIES, lambda value: f"{value:.2f}")
        row("Инверсия по Y", "invert_y", left, -.088, lambda: (False, True), enabled)
        row("Расстояние", "camera_distance", left, -.219, lambda: settings.CAMERA_DISTANCES, percent)
        row("Высота", "height", left, -.350, lambda: settings.CAMERA_HEIGHTS, percent)
        row("Поле зрения", "fov", right, .174, lambda: settings.CAMERA_FIELDS_OF_VIEW,
            lambda value: f"{value}°")
        row("Скорость поворота", "turn_speed", right, .043,
            lambda: settings.CAMERA_TURN_SPEEDS, percent)
        row("Возврат через", "return_delay", right, -.088,
            lambda: settings.CAMERA_RETURN_DELAYS, lambda value: f"{value:g} с")
        row("Автодистанция", "adaptive", right, -.219, lambda: (False, True), enabled)
        row("Автоповорот", "auto_turn", right, -.350, lambda: (False, True), enabled)
        widgets.label(parent, "Высота и поле зрения относятся к умной камере.",
                      left, -.446, .037, color=MUTED)
        refresh()
        return

    row("Режим окна", "fullscreen", left, 0.174, lambda: (False, True),
        lambda value: "Полный экран" if value else "Оконный")
    row("Разрешение", "size", left, 0.043, resolution_options,
        lambda size: f"{size[0]} × {size[1]}")
    row("Верт. синхр.", "vsync", left, -0.088, lambda: (False, True),
        lambda value: "Вкл." if value else "Выкл.")
    row("Предел кадров", "fps_limit", left, -0.219,
        lambda: settings.FPS_LIMITS,
        lambda limit: f"{limit} кадр/с" if limit else "Без лимита")
    row("Качество", "quality", left, -.350, lambda: (*Quality, None),
        lambda value: value.value if value else f"Авто · {app.preferences.quality.value}")

    def override(value):
        return value.value if value else "По пресету"

    row("Тени", "shadows", right, .174, lambda: (None, *Quality),
        lambda value: "Выкл." if value is Quality.LOW else override(value))
    row("Частицы", "particles", right, .043, lambda: (None, *Quality), override)
    row("Счётчик FPS", "meter", right, -.088, lambda: (False, True), enabled)
    row("Конвейер", "safe_render", right, -.219, lambda: (False, True),
        lambda value: "Безопасный" if value else "Авто")
    widgets.button(parent, "Повторить автоподбор", app.request_calibration,
                   right, -.350, .99, height=.085, size=.043)

    widgets.label(parent, "Синхронизация и конвейер применяются после перезапуска.",
                  left, -0.463, 0.038, color=MUTED)
    note = "Автоподбор выполняется в главном меню."
    widgets.label(parent, note, left, -0.523, 0.038, color=MUTED)
    refresh()

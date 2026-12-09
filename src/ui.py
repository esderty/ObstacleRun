"""Игровой HUD с разнесёнными показателями и короткими уведомлениями."""

from math import ceil, pi, sin

from panda3d.core import TextNode

from src import settings
from src.camera import CameraMode
from src.gui import GOLD, LINE, MUTED, TEAL, WARNING, Widgets
from src.gui import format_time, rectangle
from src.progress import RunProgress


class HUD:
    def __init__(
        self, top_left, top_center, top_right, bottom, font,
        checkpoints, coins, objectives=0, keys=frozenset(),
        generators=frozenset(), interaction=False,
    ) -> None:
        self.widgets = Widgets(font)
        self.total_checkpoints = checkpoints
        self.total_coins = coins
        self.total_objectives = objectives
        self.key_ids = keys
        self.generator_ids = generators
        self.left = self._anchor(top_left, 0.045, -0.047)
        self.center = self._anchor(top_center, 0, -0.047)
        self.right = self._anchor(top_right, -0.045, -0.047)
        self.bottom = self._anchor(bottom, 0, 0.12)
        self.anchors = (self.left, self.center, self.right, self.bottom)
        self._stats = {}
        self._last_coins = 0
        self._pulse = 0.0

        rectangle(self.left, (0, 0.61, -0.165, 0))
        rectangle(self.left, (0, 0.011, -0.165, 0), TEAL)
        self.widgets.label(self.left, "Время", 0.047, -0.050, 0.041,
                           color=MUTED)
        self.time = self.widgets.label(self.left, "", 0.047, -0.123, 0.068)
        rectangle(self.left, (0, 0.68, -0.321, -0.179))
        self.falls = self.widgets.label(self.left, "", 0.043, -0.234, 0.040,
                                        color=WARNING)
        self.hits = self.widgets.label(self.left, "", 0.043, -0.292, 0.040,
                                       color=MUTED)

        rectangle(self.right, (-0.58, 0, -0.165, 0))
        rectangle(self.right, (-0.014, 0, -0.165, 0), GOLD)
        self.widgets.label(self.right, "Монеты", -0.53, -0.050, 0.040,
                           color=MUTED)
        diamond = rectangle(self.right, (-0.025, 0.025, -0.025, 0.025), GOLD)
        diamond.set_pos(-0.49, 0, -0.110)
        diamond.set_r(45)
        self.coin_value = self._anchor(self.right, -0.419, -0.131)
        self.coins = self.widgets.label(self.coin_value, "", 0, 0, 0.068,
                                         color=GOLD)

        rectangle(self.center, (-0.38, 0.38, -0.131, 0))
        self.points = self._center(self.center, "", 0, -0.051, 0.040)
        if objectives or keys or generators:
            half = .36 if generators else .26
            rectangle(self.center, (-half, half, -.208, -.139))
            self.objectives = self._center(self.center, "", 0, -.184, .041,
                                           color=GOLD)
        spacing = min(.092, .70 / max(1, checkpoints))
        gap = .008
        self.markers = tuple(
            rectangle(self.center, (x, x + spacing - 2 * gap, -.104, -.084), LINE)
            for x in ((index - checkpoints / 2) * spacing + gap
                      for index in range(checkpoints))
        )
        self.boost = self._anchor(self.left, 0, -0.34)
        rectangle(self.boost, (0, 0.50, -0.071, 0))
        self.boost_text = self.widgets.label(self.boost, "", 0.045, -0.048,
                                              0.038, color=TEAL)

        rectangle(self.bottom, (-0.90, 0.90, -0.080, 0.051))
        controls = ("WASD  Движение   Пробел  Прыжок   C  Камера   "
                    "R  Заново   Esc  Пауза")
        self._center(self.bottom, controls, 0, 0.005, 0.040)
        self.camera_help = self._center(self.bottom, "", 0, -0.048, 0.036,
                                         color=TEAL)
        self.notice = self._anchor(self.bottom, 0, 0.137)
        rectangle(self.notice, (-0.78, 0.78, -0.045, 0.045))
        rectangle(self.notice, (-0.78, -0.77, -0.045, 0.045), TEAL)
        self.notice_text = self._center(self.notice, "", 0, -.013, .041, color=TEAL)
        self.interaction = None
        if interaction:
            self.interaction = self._center(self.bottom, "", 0, .224, .046, color=GOLD)

    @staticmethod
    def _anchor(parent, x, z):
        node = parent.attach_new_node("hud")
        node.set_pos(x, 0, z)
        return node

    def _center(self, parent, text, x, z, size, **kwargs):
        return self.widgets.label(parent, text, x, z, size,
                                  align=TextNode.A_center, **kwargs)

    def show(self, visible: bool) -> None:
        for anchor in self.anchors:
            if visible:
                anchor.show()
            else:
                anchor.hide()

    def resize(self, aspect: float) -> None:
        scale = min(1.0, aspect / 1.07)
        for anchor in self.anchors:
            anchor.set_scale(scale)

    def destroy(self) -> None:
        for anchor in self.anchors:
            anchor.remove_node()

    def update(
        self, progress: RunProgress, mode: CameraMode, boost: float, dt: float,
        interactive=False,
    ) -> None:
        time = format_time(progress.elapsed)
        points = frozenset(progress.checkpoints)
        boost_time = ceil(boost * 10) / 10
        self._set_text(self.time, time)
        self._set_text(self.coins, f"{progress.coins}/{self.total_coins}")
        self._set_text(self.falls, f"Падения  {progress.falls}")
        self._set_text(self.hits, f"Столкновения  {progress.hits}")
        extra = []
        if self.total_objectives:
            beacons = len(progress.objectives - self.key_ids - self.generator_ids)
            extra.append(f"Маяки: {beacons}/{self.total_objectives}")
        if self.key_ids:
            keys = len(progress.objectives & self.key_ids)
            extra.append(f"Ключи: {keys}/{len(self.key_ids)}")
        if self.generator_ids:
            generators = len(progress.objectives & self.generator_ids)
            extra.append(f"Генераторы: {generators}/{len(self.generator_ids)}")
        if extra:
            self._set_text(self.objectives, "   ".join(extra))
        if self._stats.get("points") != points:
            count = f"{len(points)}/{self.total_checkpoints}"
            self.points.setText(f"Контрольные точки  {count}")
            for index, marker in enumerate(self.markers):
                marker.set_color(*(TEAL if index in points else LINE))
            self._stats["points"] = points
        if self._stats.get("mode") is not mode:
            self._set_camera(mode)
            self._stats["mode"] = mode
        if boost > 0:
            self._set_text(self.boost_text, f"Ускорение  {boost_time:.1f} с")
            self.boost.show()
        else:
            self.boost.hide()
        self._animate_pickup(progress.coins, dt)
        self._set_text(self.notice_text, progress.notice)
        self._animate_notice(progress.notice_remaining)
        if self.interaction is not None:
            self._set_text(self.interaction, "E — активировать" if interactive else "")

    @staticmethod
    def _set_text(label, text):
        if label.getText() != text:
            label.setText(text)

    def _set_camera(self, mode: CameraMode) -> None:
        if mode is CameraMode.FOLLOW:
            helper = "Умная камера · ПКМ для вращения · F для центрирования"
        elif mode is CameraMode.ORBIT:
            helper = "Свободная камера · Мышь · Колесо"
        elif mode is CameraMode.OVERVIEW:
            helper = "Обзор · Прохождение приостановлено"
        else:
            helper = f"{mode.value} · Колесо для приближения"
        self.camera_help.setText(helper)

    def _animate_pickup(self, coins: int, dt: float) -> None:
        if coins > self._last_coins:
            self._pulse = 0.28
        elif coins < self._last_coins:
            self._pulse = 0.0
        self._last_coins = coins
        self._pulse = max(0.0, self._pulse - dt)
        self.coin_value.set_scale(1 + 0.24 * sin(pi * self._pulse / 0.28))

    def _animate_notice(self, remaining: float) -> None:
        if remaining <= 0:
            self.notice.hide()
            return
        self.notice.show()
        elapsed = settings.CHECKPOINT_NOTICE_TIME - remaining
        alpha = min(1.0, 0.20 + elapsed / 0.19, remaining / 0.30)
        self.notice.set_color_scale(1, 1, 1, alpha)
        self.notice.set_z(0.137 - 0.025 * (1.0 - alpha))

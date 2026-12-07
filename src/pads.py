"""Участки настилов, изменяющие вертикальный импульс или скорость."""

from enum import Enum
from math import sin, tau

from panda3d.core import Vec3

from src.geometry import ENAMEL, make_block, make_mesh
from src.platforms import Platform


class PadKind(Enum):
    SPRING = "spring"
    BOOST = "boost"


class ActionPad:
    def __init__(self, platform: Platform, kind: PadKind) -> None:
        self.platform = platform
        self.kind = kind
        self.half_width = platform.size[0] / 2 - 0.30
        self.half_length = 1.05
        self.center_y = 0.25
        spring = kind is PadKind.SPRING
        color = (.49, .30, .68, 1.0) if spring else (.13, .40, .65, 1.0)
        self.accent = (.84, .64, .99, 1) if spring else (.38, .84, .98, 1)
        self.pulse = 0.0
        self.rim = platform.root.attach_new_node("pad-light-strips")
        self.rows = []
        make_block(
            platform.root, kind.value, (0, self.center_y, .003),
            (2 * self.half_width, 2 * self.half_length, 0.036), color,
        ).set_material(ENAMEL)
        for side in (-1, 1):
            make_block(self.rim, "pad-inlay", (side * (self.half_width - .07),
                                               self.center_y, .026),
                       (.058, 1.96, .022), self.accent)
        for y in (self.center_y - .49, self.center_y + .27):
            row = platform.root.attach_new_node("animated-arrows")
            row.set_y(y)
            for x in (-.85, 0.0, .85):
                self._arrow(row, x, 0, .031, False)
            row.flatten_strong()
            self.rows.append((row, y))
        if spring:
            for x in (-self.half_width + 0.08, self.half_width - 0.08):
                make_block(
                    platform.root, "spring-sign-post", (x, 0.89, 0.40),
                    (0.12, 0.12, 0.80), color, top_scale=.76,
                )
                self._arrow(self.rim, x, 0.89, 1.04, True)
        self.rim.set_light_off()
        self.rim.flatten_strong()

    def flash(self):
        self.pulse = .46

    def animate(self, dt, elapsed):
        self.pulse = max(0, self.pulse - dt)
        flash = .88 + self.pulse * 1.6
        self.rim.set_color_scale(flash, flash, flash, 1)
        for index, (row, y) in enumerate(self.rows):
            phase = elapsed * 1.35 - index * .5
            intensity = .78 + .22 * sin(tau * phase) + self.pulse * .7
            if self.kind is PadKind.BOOST:
                row.set_y(y + .15 * (phase % 1))
            row.set_color_scale(intensity, intensity, intensity, 1)

    def reset(self):
        self.pulse = 0.0
        self.animate(0, 0)

    def _arrow(self, parent, x, y, z, vertical) -> None:
        # Два выпуклых элемента образуют стрелку на полу или на стойке.
        tip = [(-0.25, 0.01), (0.25, 0.01), (0, 0.29)]
        stem = [(-0.07, -0.22), (0.07, -0.22), (0.07, 0.02), (-0.07, 0.02)]
        color = (0.91, 1.0, 0.88, 1.0)
        for points in (tip, stem):
            vertices = [(u, 0, v) if vertical else (u, v, 0)
                        for u, v in points]
            node = make_mesh(
                parent, "pad-arrow", (x, y, z),
                [Vec3(*point) for point in vertices],
                [tuple(range(len(vertices)))], color,
            )
            node.set_two_sided(True)
            node.set_light_off()

    def contains(self, x: float, y: float) -> bool:
        origin_x, origin_y, _ = self.platform.origin
        return (abs(x - origin_x) <= self.half_width
                and abs(y - origin_y - self.center_y) <= self.half_length)

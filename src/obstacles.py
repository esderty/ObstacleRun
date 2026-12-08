"""Вращающаяся балка и маятник с коллайдерами опасных частей."""

from math import cos, radians, sin, tau

from panda3d.core import LineSegs, Point3

from src import settings
from src.geometry import ENAMEL, METAL, make_block, make_disc, make_faceted, occluding
from src.physics import Box
from src.platforms import Platform, ROCK


DANGER = (0.85, 0.23, 0.16, 1.0)
ACCENT = (1.0, 0.64, 0.32, 1.0)


def _warning_marks(root, radius, *, round_area):
    lines = LineSegs("warning-inlay")
    lines.set_color(.92, .63, .28, 1)
    lines.set_thickness(1.7)
    if round_area:
        for index in range(24):
            start = tau * index / 24
            end = start + tau * .64 / 24
            lines.move_to(radius * cos(start), radius * sin(start), .022)
            lines.draw_to(radius * cos(end), radius * sin(end), .022)
    else:
        for sign in (-1, 1):
            for index in range(-5, 6):
                x = index * radius / 5
                lines.move_to(x - .08, sign * .57, .025)
                lines.draw_to(x + .10, sign * .72, .025)
    root.attach_new_node(lines.create()).set_light_off()


class RotatingBeam:
    def __init__(self, platform: Platform, speed=settings.BEAM_SPEED) -> None:
        self.platform = platform
        self.speed = speed
        self.half_size = (2.24, 0.14, 0.11)
        self.height = 0.49
        self.angle = 0.0
        self.pivot = platform.root.attach_new_node("beam-pivot")
        self.pivot.set_z(self.height)
        _warning_marks(platform.root, 2.32, round_area=True)
        make_disc(platform.root, "sweeper-base", (0, 0, .085), .37, .17, ROCK)
        make_disc(platform.root, "sweeper-bearing", (0, 0, .214), .27, .15,
                  (.22, .30, .33, 1)).set_material(METAL)
        make_block(
            platform.root, "beam-post", (0, 0, 0.24), (0.36, 0.36, 0.48),
            ROCK, top_scale=0.80,
        )
        body = make_block(
            self.pivot, "sweeper", (0, 0, 0),
            tuple(2 * half for half in self.half_size), DANGER,
        )
        occluding(body, moving=True, box=True).set_material(ENAMEL)
        for side in (-1, 1):
            for offset in (1.61, 1.84, 2.07):
                make_block(self.pivot, "beam-inlay", (side * offset, 0, .109),
                           (.087, .245, .009), ACCENT).set_h(side * 24)
        make_disc(self.pivot, "pivot-cap", (0, 0, .145), .195, .076,
                  ACCENT).set_material(METAL)

    def update(self, dt: float) -> None:
        self.angle = (self.angle + self.speed * dt) % 360
        self.pivot.set_h(self.angle)

    def reset(self) -> None:
        self.angle = 0.0
        self.pivot.set_h(0)

    def hits(self, body: Box) -> bool:
        x, y, top = self.platform.origin
        center_z = top + self.height
        half_x, half_y, half_z = self.half_size
        if body.minimum[2] >= center_z + half_z:
            return False
        if body.maximum[2] <= center_z - half_z:
            return False

        # Проецируем оба прямоугольника на две оси мира и две оси балки.
        dx = (body.minimum[0] + body.maximum[0]) / 2 - x
        dy = (body.minimum[1] + body.maximum[1]) / 2 - y
        rx = (body.maximum[0] - body.minimum[0]) / 2
        ry = (body.maximum[1] - body.minimum[1]) / 2
        c, s = cos(radians(self.angle)), sin(radians(self.angle))
        abs_c, abs_s = abs(c), abs(s)
        return (
            abs(dx) < rx + half_x * abs_c + half_y * abs_s
            and abs(dy) < ry + half_x * abs_s + half_y * abs_c
            and abs(dx * c + dy * s) < half_x + rx * abs_c + ry * abs_s
            and abs(-dx * s + dy * c) < half_y + rx * abs_s + ry * abs_c
        )


class Pendulum:
    def __init__(self, platform: Platform, period=settings.PENDULUM_PERIOD,
                 swing=settings.PENDULUM_SWING, heading=0) -> None:
        self.platform = platform
        self.period, self.swing = period, swing
        self.root = platform.root.attach_new_node("pendulum")
        self.root.set_h(heading)
        self.length = 2.73
        self.pivot_height = 3.47
        self.elapsed = 0.0
        _warning_marks(self.root, 2.10, round_area=False)
        self.arm = self.root.attach_new_node("pendulum-arm")
        self.arm.set_z(self.pivot_height)
        size = (0.74, 0.68, 0.76)
        self.weight = self.root.attach_new_node("pendulum-weight")
        occluding(make_block(self.weight, "pendulum-body", (0, 0, 0), size, DANGER),
                  moving=True, box=True)
        self.weight.set_material(ENAMEL)
        for face in (-1, 1):
            inlay = make_block(self.weight, "weight-inlay",
                               (0, face * .344, 0),
                               (.25, .011, .25), ACCENT, top_scale=.76)
            inlay.set_r(45)
        make_block(self.weight, "weight-bottom", (0, 0, -.355),
                   (.72, .66, .037), (.39, .21, .19, 1))
        self.weight_bounds = Box(
            tuple(-length / 2 for length in size),
            tuple(length / 2 for length in size),
        )
        rod = make_block(
            self.arm, "pendulum-rod", (0, 0, -self.length / 2),
            (0.09, 0.11, self.length), ROCK,
        )
        occluding(rod, moving=True, box=True)
        for side in (-1, 1):
            make_block(self.root, "pendulum-foot", (side * 2.46, 0, .15),
                       (.43, .47, .30), ROCK, top_scale=.74)
            post = make_block(
                self.root, "pendulum-post", (side * 2.46, 0, 1.74),
                (0.19, 0.24, 3.48), ROCK, top_scale=.79,
            )
            occluding(post)
            for z in (.54, 2.81):
                make_block(self.root, "post-cuff", (side * 2.46, 0, z),
                           (.22, .26, .10), ACCENT)
        crossbar = make_block(
            self.root, "pendulum-crossbar", (0, 0, self.pivot_height),
            (5.0, 0.18, 0.14), ROCK,
        )
        occluding(crossbar, box=True)
        make_faceted(self.root, "pendulum-bearing",
                     (0, 0, self.pivot_height), (.38, .32, .32), ACCENT,
                     sides=6, bands=2)
        self._place()

    def _place(self) -> None:
        angle = self.swing * sin(tau * self.elapsed / self.period)
        self.arm.set_r(angle)
        # Груз сохраняет вертикальную ориентацию при движении подвеса.
        end = self.root.get_relative_point(
            self.arm, Point3(0, 0, -self.length),
        )
        self.weight.set_pos(end)

    def update(self, dt: float) -> None:
        self.elapsed = (self.elapsed + dt) % self.period
        self._place()

    def reset(self) -> None:
        self.elapsed = 0.0
        self._place()

    def hits(self, body: Box) -> bool:
        center = self.weight.get_pos(self.platform.root)
        world = tuple(a + b for a, b in zip(self.platform.origin, center))
        return self.weight_bounds.translated(world).overlaps(body)

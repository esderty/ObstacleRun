"""Ледяное окружение, ветер и падающие сосульки."""

from math import hypot, sin, sqrt, tau
from random import Random

from panda3d.core import LineSegs

from src import volcano
from src.geometry import make_block, make_faceted, occluding
from src.physics import Box


SNOW = (224 / 255, 239 / 255, 245 / 255, 1)
ICE = (121 / 255, 189 / 255, 218 / 255, 1)
DEEP_ICE = (57 / 255, 126 / 255, 172 / 255, 1)
ROCK = (100 / 255, 118 / 255, 130 / 255, 1)
FIR = (54 / 255, 95 / 255, 98 / 255, 1)
WARNING = (231 / 255, 169 / 255, 86 / 255, 1)


def frozen_fir(parent, x, y, height):
    tree = occluding(parent.attach_new_node("snow-fir"))
    tree.set_pos(x, y, 0)
    make_block(tree, "fir-trunk", (0, 0, height * .28),
               (height * .14, height * .15, height * .57), ROCK)
    for z, width in ((.42, .62), (.63, .49), (.85, .32)):
        size = width * height
        top = z * height
        make_block(tree, "fir-needles", (0, 0, top), (size, size, height * .43),
                   FIR, top_scale=.06).set_h(45)
        make_block(tree, "fir-snow", (0, 0, top + height * .13),
                   (size * .50, size * .50, height * .23), SNOW,
                   top_scale=.04).set_h(45)
    tree.flatten_strong()


def frozen_waterfall(parent, width):
    fall = occluding(parent.attach_new_node("frozen-waterfall"))
    fall.set_pos(width * .29, -width * .34, -.06)
    for x, depth, width_factor, color in ((0, .60, .12, DEEP_ICE),
                                          (-.05, .40, .044, ICE),
                                          (.05, .47, .039, SNOW)):
        length = width * depth
        make_block(fall, "frozen-column", (x * width, -.10, -length * .5),
                   (width * width_factor, .32, length), color, bottom_scale=.18)
    fall.flatten_strong()


def decorate_winter(platform, index):
    if min(platform.size) < 3.4:
        return
    width, length = platform.size
    rng = Random(40031 + index)
    scenery = occluding(platform.root.attach_new_node("snow-ledge"))
    for side in (-1, 1):
        x, y = side * width * .41, -side * length * .35
        make_faceted(scenery, "snow-drift", (x, y, .06), (.86, .98, .27), SNOW,
                     sides=6, bands=2)
        make_faceted(scenery, "snow-rock", (x, y, -.07), (.88, 1.04, .53), ROCK,
                     sides=6, bands=2)
        for offset in (-.20, .04, .24):
            height = rng.uniform(.26, .68)
            make_block(scenery, "ice-crystal", (x + offset, y, height * .45),
                       (.17, .18, height), ICE if offset < 0 else DEEP_ICE,
                       top_scale=.09).set_h(rng.uniform(0, 90))
    scenery.flatten_strong()


class WindZone:
    def __init__(self, parent, *, center, size, direction, strength, period=0,
                 duration=0, warning=0, phase=0, ground=True, air=True):
        self.box = Box.centered(center, size)
        length = hypot(*direction)
        self.direction = tuple(value / length for value in direction)
        self.acceleration = tuple(value * strength for value in self.direction)
        self.period, self.duration, self.warning = period, duration, warning
        self.phase, self.ground, self.air = phase, ground, air
        self.center = center
        self.root = parent.attach_new_node("winter-wind")
        self.root.set_light_off()
        self.particles = []
        rng = Random(6901)
        dx, dy = self.direction
        for index in range(12):
            flake = LineSegs("snow-streak")
            flake.set_thickness(1.7)
            flake.move_to(0, 0, 0)
            flake.draw_to(dx * .45, dy * .45, .05)
            particle = self.root.attach_new_node(flake.create())
            start = (rng.random(), rng.random(), rng.random())
            self.particles.append((particle, start, .40 + index * .035))
        self.reset()

    def reset(self):
        self.update(0)
        self.animate(0)

    def update(self, clock):
        phase = (clock + self.phase) % self.period if self.period else 0
        if not self.period or phase < self.duration:
            self.state = "active"
        elif self.warning and phase >= self.period - self.warning:
            self.state = "warning"
        else:
            self.state = "calm"

    def animate(self, clock):
        if self.state == "calm":
            self.root.hide()
            return
        self.root.show()
        self.root.set_color(*(WARNING if self.state == "warning" else SNOW))
        dx, dy = self.direction
        for particle, (x, y, z), speed in self.particles:
            age = clock * speed
            fractions = ((x + dx * age) % 1, (y + dy * age) % 1, z)
            particle.set_pos(*(lo + f * (hi - lo) for lo, hi, f in
                               zip(self.box.minimum, self.box.maximum, fractions)))

    def force(self, body, grounded):
        if (self.state == "active" and (self.ground if grounded else self.air)
                and self.box.overlaps(body)):
            return self.acceleration
        return (0, 0)


class Icicle:
    def __init__(self, parent, *, center, size, safe, warning, phase=0,
                 height=4.2, gravity=18.0, rock=False):
        self.center = center
        self.safe, self.warning, self.phase = safe, warning, phase
        self.height, self.gravity = height, gravity
        self.flight = sqrt(2 * height / gravity)
        self.period = safe + warning + self.flight
        self.elapsed = 0.0
        self.mark_color, self.flash_color = (
            (volcano.ASH, volcano.GLOW) if rock else (DEEP_ICE, WARNING)
        )
        depth = 1.20
        self.root = parent.attach_new_node("volcanic-impact" if rock else "icicle-trap")
        self.root.set_pos(*center)
        self.mark = make_block(self.root, "icicle-warning", (0, 0, .018),
                               (*size, .036), self.mark_color)
        self.cluster = occluding(
            self.root.attach_new_node("falling-rock" if rock else "falling-icicles"),
            moving=True,
        )
        if rock:
            for side, color in ((-1, volcano.ROCK), (1, volcano.ASH)):
                make_faceted(self.cluster, "volcanic-rock", (side * size[0] * .23, 0, .6),
                             (size[0] * .54, size[1], depth), color, sides=6, bands=2)
            self.mark.set_light_off()
        else:
            for x in (-.33, 0, .33):
                for y in (-.30, .30):
                    make_block(self.cluster, "icicle", (x * size[0], y * size[1], .60),
                               (.32 * size[0], .37 * size[1], depth), ICE,
                               bottom_scale=.04).set_h(9 if x else -12)
        self.cluster.flatten_strong()
        self.footprint = Box.centered((center[0], center[1], center[2] + .60),
                                      (*size, 1.20))
        self.reset()

    def reset(self):
        self.update(0)

    def update(self, clock):
        self.elapsed = (clock + self.phase) % self.period
        falling = self.elapsed - self.safe - self.warning
        if falling >= 0:
            self.state = "falling"
            z = max(0, self.height - .5 * self.gravity * falling ** 2)
        else:
            self.state = "warning" if self.elapsed >= self.safe else "safe"
            z = self.height
        self.bounds = self.footprint.translated((0, 0, z))
        self.cluster.set_z(z)
        if self.state == "safe":
            self.cluster.hide()
        else:
            self.cluster.show()
        flash = self.state == "falling" or (
            self.state == "warning" and sin(self.elapsed * tau * 4) > 0
        )
        self.mark.set_color(*(self.flash_color if flash else self.mark_color))

    def hits(self, body):
        return self.state == "falling" and self.bounds.overlaps(body)

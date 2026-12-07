"""Кристаллы контрольных точек, финишная арка и условия её активации."""

from math import cos, pi, sin

from panda3d.core import Vec3

from src.geometry import METAL, make_block, make_disc, make_faceted, make_mesh
from src.lighting import SHADOW_MASK
from src.platforms import Platform, ROCK


BEACON = (0.69, 0.50, 0.85, 1.0)
ACTIVE = (0.47, 0.90, 0.60, 1.0)
GOLD = (0.96, 0.72, 0.34, 1.0)
CREAM = (0.98, 0.91, 0.71, 1.0)


class Checkpoint:
    def __init__(self, platform: Platform) -> None:
        self.platform = platform
        x, y, top = platform.origin
        self.spawn = (x, y - 0.65, top)
        self.lights = []
        self.columns = []
        self.crystals = []
        self.active = False
        self.flash = 0.0
        for side in (-1, 1):
            x = side * (platform.size[0] / 2 - 0.38)
            plinth = make_disc(platform.root, "beacon-socket", (x, .5, .15),
                               .30, .30, ROCK)
            plinth.set_h(15)
            trim = make_disc(platform.root, "beacon-rim", (x, .5, .35),
                             .222, .105, GOLD)
            trim.set_material(METAL)
            crystal = make_faceted(platform.root, "beacon-crystal",
                                   (x, .5, .79), (.39, .39, .78), BEACON,
                                   sides=6, bands=2)
            crystal.set_material(METAL)
            self.crystals.append(crystal)
            self.lights.append(crystal)
            shaft = make_block(platform.root, "beacon-aura", (x, .5, 1.44),
                               (.28, .28, 1.75), BEACON,
                               top_scale=.06, bottom_scale=.52)
            shaft.set_transparency(True)
            shaft.set_depth_write(False)
            shaft.set_light_off()
            shaft.set_shader_off()
            shaft.hide(SHADOW_MASK)
            self.columns.append(shaft)
        inlay = make_block(
            platform.root, "checkpoint-inlay", (0, 0.50, 0.010),
            (platform.size[0] - 1.0, 0.15, 0.016), BEACON,
        )
        inlay.hide(SHADOW_MASK)
        self.lights.append(inlay)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        self.active = active
        self.flash = .80 if active else 0.0
        color = ACTIVE if active else BEACON
        for light in self.lights:
            light.set_color(*color)
        for column in self.columns:
            column.set_color(*color)
        self.animate(0, 0)

    def animate(self, dt, elapsed):
        self.flash = max(0, self.flash - dt)
        beacons = zip(self.crystals, self.columns)
        for side, (crystal, column) in enumerate(beacons):
            crystal.set_h(elapsed * (28 if side == 0 else -28))
            crystal.set_z(.79 + .050 * sin(elapsed * 2.4 + side))
            alpha = (.17 if self.active else .09) + self.flash * .36
            column.set_alpha_scale(alpha)
            column.set_sz(1 + .68 * self.flash)


class FinishGate:
    OFFSET = 1.10
    OPENING = 1.42

    def __init__(self, platform: Platform) -> None:
        self.platform = platform
        for side in (-1, 1):
            x = side * (self.OPENING + .22)
            make_block(
                platform.root, "gate-post", (x, self.OFFSET, .90),
                (.46, .62, 1.80), ROCK, top_scale=.80,
            )
            make_block(
                platform.root, "gate-foot", (x, self.OFFSET, 0.16),
                (.70, .83, .32), (.49, .49, .52, 1), top_scale=.83,
            )
            for height in (.38, 1.47):
                collar = make_block(platform.root, "gilded-collar",
                                    (x, self.OFFSET, height),
                                    (.50, .64, .092), GOLD)
                collar.set_material(METAL)
            make_faceted(platform.root, "gate-pylon", (side * 2.30, .83, .63),
                         (.39, .41, 1.26), (.59, .66, .64, 1), sides=6,
                         bands=2)
        self._arch(1.43, 1.86, .51, ROCK)
        self._arch(1.48, 1.60, .58, GOLD)
        self.glow = self._arch(1.364, 1.434, .22, (1.0, .87, .55, 1.0))
        self.glow.set_light_off()
        self.glow.hide(SHADOW_MASK)
        self.jewel = make_faceted(platform.root, "gate-keystone",
                                   (0, self.OFFSET - .13, 3.40),
                                   (.45, .38, .56), GOLD, sides=6, bands=2)
        self.jewel.set_material(METAL)
        for index in range(13):
            mark = make_block(
                platform.root, "finish-tile",
                ((index - 6) * 0.21, self.OFFSET, 0.01),
                (0.21, 0.48, 0.02), CREAM if index % 2 == 0 else ROCK,
            )
            mark.hide(SHADOW_MASK)

    def _arch(self, inner, outer, depth, color):
        corners = []
        for i in range(13):
            theta = i * pi / 12
            for y in (-depth / 2, depth / 2):
                for radius in (inner, outer):
                    corners.append(Vec3(radius * cos(theta), y,
                                        1.65 + radius * sin(theta)))
        faces = [(1, 0, 2, 3), (48, 49, 51, 50)]
        for i in range(12):
            a, b = 4 * i, 4 * (i + 1)
            faces.extend(((a, a + 1, b + 1, b), (a + 3, a + 2, b + 2, b + 3),
                          (a + 1, a + 3, b + 3, b + 1), (a + 2, a, b, b + 2)))
        mesh = make_mesh(self.platform.root, "portal-arch",
                         (0, self.OFFSET, 0), corners, faces, color)
        mesh.set_two_sided(True)
        mesh.set_material(METAL)
        return mesh

    def animate(self, elapsed):
        pulse = .9 + .16 * sin(elapsed * 3.0)
        self.glow.set_color_scale(pulse, pulse, pulse, 1)
        self.jewel.set_h(elapsed * 34)

    def reached(self, support: Platform | None, x: float, y: float) -> bool:
        gate_x, gate_y, _ = self.platform.origin
        return (
            support is self.platform
            and abs(x - gate_x) <= self.OPENING
            and abs(y - gate_y - self.OFFSET) <= 0.34
        )

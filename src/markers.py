"""Кристаллы контрольных точек, финишная арка и условия её активации."""

from math import cos, pi, sin

from panda3d.core import Point3, Vec3

from src.geometry import METAL, make_block, make_disc, make_faceted, make_mesh, occluding
from src.lighting import SHADOW_MASK
from src.platforms import Platform, ROCK


BEACON = (0.69, 0.50, 0.85, 1.0)
ACTIVE = (0.47, 0.90, 0.60, 1.0)
GOLD = (0.96, 0.72, 0.34, 1.0)
CREAM = (0.98, 0.91, 0.71, 1.0)


class Checkpoint:
    def __init__(self, platform: Platform, offset=(0, -.65)) -> None:
        self.platform = platform
        self.offset = offset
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

    @property
    def spawn(self):
        position = list(self.platform.origin)
        position[self.platform.motion_axis] += self.platform.offset
        x, y, z = position
        return x + self.offset[0], y + self.offset[1], z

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


class GoalBeacon:
    def __init__(self, platform, key, name, x, y):
        self.platform, self.id, self.name = platform, key, name
        self.root = platform.root.attach_new_node("objective-beacon")
        self.root.set_pos(x, y, 0)
        make_disc(self.root, "objective-ring", (0, 0, .05), .96, .09, ROCK)
        make_disc(self.root, "objective-inlay", (0, 0, .10), .73, .03, GOLD)
        self.crystal = make_faceted(
            self.root, "objective-crystal", (0, 0, 1.08), (.96, .96, 1.66),
            GOLD, sides=4, bands=2,
        )
        self.crystal.set_material(METAL)

    def set_active(self, active):
        self.crystal.set_color(*((.47, .95, 1.0, 1) if active else GOLD))

    def animate(self, elapsed):
        self.crystal.set_h(elapsed * 31)
        self.crystal.set_z(1.08 + .11 * sin(elapsed * 2.8))

    def reached(self, support, x, y):
        return _on_marker(self, support, x, y, .91)


class ReturnPortal:
    def __init__(self, platform, x, y, goal, destination, spawn):
        self.platform, self.goal = platform, goal
        self.destination, self.spawn = destination, spawn
        self.root = platform.root.attach_new_node("return-portal")
        self.root.set_pos(x, y, 0)
        make_disc(self.root, "return-ring", (0, 0, .05), .93, .10, ROCK)
        for side in (-1, 1):
            make_block(self.root, "return-post", (side * .77, 0, .57),
                       (.13, .20, 1.1), (.48, .86, 1., 1))
        mark = make_mesh(self.root, "return-rune", (0, 0, .125),
                         tuple(Vec3(*point) for point in
                               ((0, -.43, 0), (.44, 0, 0), (0, .43, 0), (-.44, 0, 0))),
                         ((0, 1, 2, 3),), (.48, .9, 1., 1))
        mark.set_light_off()
        self.show(False)

    def show(self, visible):
        if visible:
            self.root.show()
        else:
            self.root.hide()

    def reached(self, support, x, y):
        return _on_marker(self, support, x, y, .72)


def _on_marker(marker, support, x, y, radius):
    if support is not marker.platform:
        return False
    origin = marker.root.get_pos(marker.platform.root.get_parent())
    return (x - origin.x) ** 2 + (y - origin.y) ** 2 <= radius ** 2


class FinishGate:
    OFFSET = 1.10
    OPENING = 1.42

    def __init__(self, platform: Platform, offset=(0, OFFSET), heading=0) -> None:
        self.platform = platform
        self.root = platform.root.attach_new_node("finish-gate")
        self.root.set_pos(*offset, 0)
        self.root.set_h(heading)
        for side in (-1, 1):
            x = side * (self.OPENING + .22)
            post = make_block(
                self.root, "gate-post", (x, 0, .90),
                (.46, .62, 1.80), ROCK, top_scale=.80,
            )
            occluding(post)
            make_block(
                self.root, "gate-foot", (x, 0, 0.16),
                (.70, .83, .32), (.49, .49, .52, 1), top_scale=.83,
            )
            for height in (.38, 1.47):
                collar = make_block(self.root, "gilded-collar",
                                    (x, 0, height),
                                    (.50, .64, .092), GOLD)
                collar.set_material(METAL)
            make_faceted(self.root, "gate-pylon", (side * 2.30, -.27, .63),
                         (.39, .41, 1.26), (.59, .66, .64, 1), sides=6,
                         bands=2)
        occluding(self._arch(1.43, 1.86, .51, ROCK))
        occluding(self._arch(1.48, 1.60, .58, GOLD))
        self.glow = self._arch(1.364, 1.434, .22, (1.0, .87, .55, 1.0))
        self.glow.set_light_off()
        self.glow.hide(SHADOW_MASK)
        self.jewel = make_faceted(self.root, "gate-keystone",
                                   (0, -.13, 3.40),
                                   (.45, .38, .56), GOLD, sides=6, bands=2)
        self.jewel.set_material(METAL)
        for index in range(13):
            mark = make_block(
                self.root, "finish-tile",
                ((index - 6) * 0.21, 0, 0.01),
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
        mesh = make_mesh(self.root, "portal-arch",
                         (0, 0, 0), corners, faces, color)
        mesh.set_two_sided(True)
        mesh.set_material(METAL)
        return mesh

    def animate(self, elapsed):
        pulse = .9 + .16 * sin(elapsed * 3.0)
        self.glow.set_color_scale(pulse, pulse, pulse, 1)
        self.jewel.set_h(elapsed * 34)

    def set_unlocked(self, unlocked):
        self.unlocked = unlocked
        self.glow.set_color(*((1.0, .87, .55, 1) if unlocked else
                              (.51, .42, .65, 1)))

    def reached(self, support: Platform | None, x: float, y: float) -> bool:
        if support is not self.platform:
            return False
        point = self.root.get_relative_point(
            self.platform.root.get_parent(), Point3(x, y, 0),
        )
        return abs(point.x) <= self.OPENING and abs(point.y) <= .34

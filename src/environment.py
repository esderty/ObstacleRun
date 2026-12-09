"""Детерминированные острова, растительность и атмосферный фон."""

from dataclasses import dataclass
from math import cos, pi, sin, tau
from random import Random

from panda3d.core import (
    Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
    GeomVertexWriter, Point3, Vec3,
)

from src import settings
from src.geometry import MATTE, make_block, make_faceted, make_mesh, occluding
from src.preferences import Quality
from src.winter import DEEP_ICE, FIR, ICE, ROCK, SNOW, frozen_fir, frozen_waterfall
from src import volcano


SUN_VECTOR = Vec3(-0.49, 0.69, 0.54).normalized()
SUN_HORIZON = Vec3(SUN_VECTOR.x, SUN_VECTOR.y, .03).normalized()


@dataclass(frozen=True)
class Palette:
    grass: tuple[float, float, float, float]
    earth: tuple[float, float, float, float]
    stone: tuple[float, float, float, float]
    leaves: tuple[float, float, float, float]
    flower: tuple[float, float, float, float]


PALETTES = (
    Palette((0.23, 0.60, 0.40, 1), (0.50, 0.37, 0.27, 1),
            (0.41, 0.46, 0.53, 1), (0.23, 0.60, 0.44, 1),
            (0.99, 0.81, 0.40, 1)),
    Palette((0.27, 0.57, 0.49, 1), (0.43, 0.36, 0.34, 1),
            (0.46, 0.46, 0.56, 1), (0.29, 0.62, 0.52, 1),
            (0.91, 0.64, 0.52, 1)),
    Palette((0.31, 0.62, 0.59, 1), (0.51, 0.43, 0.36, 1),
            (0.47, 0.56, 0.64, 1), (0.43, 0.69, 0.64, 1),
            (0.93, 0.85, 0.67, 1)),
    Palette((0.42, 0.63, 0.39, 1), (0.56, 0.40, 0.27, 1),
            (0.52, 0.47, 0.56, 1), (0.44, 0.67, 0.39, 1),
            (1.0, 0.71, 0.36, 1)),
)
RUINS_PALETTE = Palette((.44, .52, .32, 1), (.34, .36, .34, 1),
                        (.52, .53, .48, 1), (.44, .52, .32, 1),
                        (.78, .72, .56, 1))
FACTORY_PALETTE = Palette((.25, .31, .33, 1), (.30, .29, .28, 1),
                          (.286, .329, .365, 1), (.32, .39, .36, 1),
                          (.68, .52, .30, 1))
WINTER_PALETTE = Palette(SNOW, DEEP_ICE, ROCK, FIR, ICE)
FIRE_PALETTE = Palette(volcano.STONE, volcano.BASALT, volcano.ROCK,
                       volcano.ASH, volcano.GLOW)


def route_palette(index: int) -> Palette:
    return PALETTES[sum(index >= boundary for boundary in (7, 14, 33))]


def tint(color, factor):
    return (*(min(1.0, channel * factor) for channel in color[:3]), color[3])


def _rim(width, length, decorative, rng):
    if decorative:
        return [(cos(tau * i / 12) * width * rng.uniform(.44, .53),
                 sin(tau * i / 12) * length * rng.uniform(.43, .52))
                for i in range(12)]
    # Верхние точки основания остаются под прямоугольным настилом.
    points = ((-1, -1), (-.36, -1), (.36, -1), (1, -1), (1, -.36),
              (1, .36), (1, 1), (.36, 1), (-.36, 1), (-1, 1),
              (-1, .36), (-1, -.36))
    return [(x * width / 2, y * length / 2) for x, y in points]


def island_foundation(
    parent, width, length, palette, rng, *, decorative=False,
):
    outline = _rim(width, length, decorative, rng)
    depth = min(width, length) * rng.uniform(0.55, 0.86)
    rings = ((0.98, 0.0), (0.96, -0.24), (0.79, -0.59),
             (0.63, -depth * .60), (0.31, -depth * .93))
    corners = []
    for band, (scale, height) in enumerate(rings):
        dx = 0 if band < 2 else rng.uniform(-0.10, 0.10) * width
        dy = 0 if band < 2 else rng.uniform(-0.09, 0.09) * length
        irregularity = (.98, 1.02) if band < 2 else (.78, 1.25)
        for x, y in outline:
            factor = scale * rng.uniform(*irregularity)
            variation = 0 if band == 0 else rng.uniform(-.11, .11)
            corners.append(Vec3(x * factor + dx, y * factor + dy,
                                height + variation))

    faces, colors = [], []
    count = len(outline)
    for band in range(len(rings) - 1):
        upper = band * count
        lower = upper + count
        base = palette.earth if band == 0 else palette.stone
        band_tint = (1.04, 1.13, 0.93, 0.76)[band]
        for i in range(count):
            j = (i + 1) % count
            faces.extend(((upper + i, lower + i, lower + j),
                          (upper + i, lower + j, upper + j)))
            for _ in range(2):
                colors.append(tint(base, band_tint * rng.uniform(.81, 1.19)))
    tip = len(corners)
    corners.append(Vec3(rng.uniform(-.15, .15) * width,
                        rng.uniform(-.12, .12) * length, -depth * 1.09))
    last = (len(rings) - 1) * count
    for i in range(count):
        faces.append((last + i, tip, last + (i + 1) % count))
        colors.append(tint(palette.stone, rng.uniform(.57, .81)))
    if decorative:
        center = len(corners)
        corners.append(Vec3(0, 0, 0.06))
        for i in range(count):
            faces.append((center, i, (i + 1) % count))
            colors.append(tint(palette.grass, rng.uniform(.83, 1.15)))
    position = (0, 0, 0 if decorative else -0.40)
    mesh = make_mesh(parent, "soil-and-faceted-stone", position, corners,
                     faces, palette.stone, face_colors=colors)
    mesh.set_material(MATTE)
    return mesh


def grass_surface(parent, width, length, color, rng):
    vertices = []
    for row in range(4):
        for column in range(4):
            x = (column / 3 - .5) * width
            y = (row / 3 - .5) * length
            if 0 < column < 3:
                x += rng.uniform(-0.075, 0.075) * width
            if 0 < row < 3:
                y += rng.uniform(-0.075, 0.075) * length
            vertices.append(Vec3(x, y, 0.002))
    faces = []
    for row in range(3):
        for column in range(3):
            i = row * 4 + column
            faces.extend(((i, i + 1, i + 5), (i, i + 5, i + 4)))
    colors = [tint(color, rng.uniform(.93, 1.09)) for _ in faces]
    mesh = make_mesh(parent, "grass-tiles", (0, 0, 0), vertices, faces, color,
                     face_colors=colors)
    mesh.set_material(MATTE)
    return mesh


def _plant(parent, x, y, height, palette, rng):
    grass = (0.38, 0.65, 0.37, 1)
    for blade in range(4):
        angle = rng.uniform(0, tau)
        dx, dy = cos(angle), sin(angle)
        corners = [Vec3(-.052 * dy, .052 * dx, 0),
                   Vec3(.052 * dy, -.052 * dx, 0),
                   Vec3(dx * .14, dy * .14, height * rng.uniform(.63, 1.0))]
        stem = make_mesh(parent, "grass-blade", (x, y, .012), corners,
                         [(0, 1, 2)], tint(grass, 0.82 + blade * .10))
        stem.set_two_sided(True)
    if rng.random() < 0.72:
        make_block(parent, "flower-stem", (x + .06, y, height * .42),
                   (.024, .023, height * .82), palette.leaves)
        make_faceted(parent, "wildflower", (x+.06, y, height),
                     (.15, .15, .08), palette.flower, sides=5, bands=1)


def platform_details(parent, size, palette, rng, *, rich):
    width, length = size
    basics = parent.attach_new_node("edge-vegetation")
    extras = parent.attach_new_node("extra-vegetation")
    # Растения и камни остаются низкими и стоят только на боковой кромке.
    for side in (-1, 1):
        x = side * (width / 2 - 0.22)
        for spot in range(4 if rich else 2):
            y = rng.choice((-1, 1)) * rng.uniform(.26, .43) * length
            group = basics if spot == 0 else extras
            if rng.random() < 0.55:
                _plant(group, x, y, rng.uniform(.13, .25), palette, rng)
            else:
                make_faceted(group, "rim-pebble", (x, y, .055),
                             (.27, .23, .17), tint(palette.stone, 1.24),
                             sides=5, bands=1)
        if rich:
            make_faceted(extras, "rim-shrub", (x, length * .35, .117),
                         (.31, .45, .29), palette.leaves, sides=5, bands=2)
    for group in (basics, extras):
        occluding(group)
        group.set_material(MATTE)
        group.flatten_strong()
    return basics, extras


def _tree(parent, x, y, height, palette, rng):
    parent = occluding(parent.attach_new_node("wild-tree"))
    make_block(parent, "tree-trunk", (x, y, height * .32),
               (.16 * height, .14 * height, height * .65),
               palette.earth, top_scale=.55).set_h(rng.uniform(-45, 45))
    for number, (dx, width, z) in enumerate(((-.16, .86, .73),
                                             (.19, .68, .87), (0, .66, 1.04))):
        make_faceted(parent, "tree-crown", (x + dx * height, y, z * height),
                     (width * height, width * height, .66 * height),
                     tint(palette.leaves, .87 + number * .13),
                     sides=6, bands=2, phase=rng.random())
    parent.flatten_strong()


class Environment:
    def __init__(self, parent, platforms, style, layout):
        self.root = parent.attach_new_node("floating-world")
        self.groups = []
        self.clouds = []
        self.streams = []
        self.platforms = platforms
        self.eye = Point3()
        self._scenery_dirty = True
        self.shadow_mask = None
        self.time = 0.0
        self.quality = Quality.MEDIUM
        self.ruins = style.get("terrain") == "ruins"
        self.factory = style.get("terrain") == "factory"
        self.winter = style.get("terrain") == "winter"
        self.fire = style.get("terrain") == "fire"
        rng = Random(style.get("scenery_seed", settings.SCENERY_SEED))
        if layout != "linear":
            self._outside_route(rng)
            if self.fire and layout == "crater":
                volcano.volcanic_crater(self.root, self.platforms)
            return
        islands = [(-12, 9.5, -4.7, 7.0), (12, 19, -5.3, 5.2),
                   (-26, 34, -9.5, 15.0), (22, 51, -5.2, 9.0)]
        for index, y in enumerate(range(28, 293, 13)):
            x = (-1) ** index * rng.uniform(12, 18)
            islands.append((x, y, rng.uniform(-7, -3), rng.uniform(4.5, 8.5)))
            if index % 3 == 0:
                islands.append((-x * 2.7, y + 19, -12, rng.uniform(12, 20)))
        for index, (x, y, z, width) in enumerate(islands):
            self._island(index, (x, y, z), width, rng)
        self._cloud((-10, 9.5, -3.1), 8.5, rng, True)
        self._cloud((11, 23, -4.7), 12.5, rng, False)
        self._cloud((5.5, 37, -8.3), 15, rng, False)
        for index, y in enumerate(range(-12, 310, 15)):
            side = (-1) ** index
            self._cloud((side * rng.uniform(13, 33), y, rng.uniform(-11, -5)),
                        rng.uniform(5.5, 13), rng, index % 4 == 0)
            if index % 3 == 0:
                self._cloud((-side * rng.uniform(28, 55), y + 26, -15),
                            rng.uniform(16, 25), rng, False)

    def _outside_route(self, rng):
        used = []
        for index, platform in enumerate(self.platforms[::3]):
            x, y, z = platform.origin
            angle = rng.uniform(0, tau)
            offset = rng.uniform(12, 21)
            center = x + offset * cos(angle), y + offset * sin(angle)
            if any((cx - center[0]) ** 2 + (cy - center[1]) ** 2 < 130
                   for cx, cy in used):
                continue
            used.append(center)
            self._island(index, (*center, z - rng.uniform(8, 14)),
                         rng.uniform(5, 11), rng)
            if index % 2 == 0:
                self._cloud((x - offset * cos(angle), y - offset * sin(angle),
                             z - 11), rng.uniform(9, 17), rng, True)

    def _island(self, index, position, width, rng):
        node = self.root.attach_new_node("wild-island")
        node.set_pos(*position)
        node.set_h(rng.uniform(-30, 30))
        palette = (FIRE_PALETTE if self.fire else WINTER_PALETTE if self.winter
                   else FACTORY_PALETTE if self.factory
                   else RUINS_PALETTE if self.ruins else
                   PALETTES[min(3, max(0, int(position[1] // 70)))])
        body = node.attach_new_node("island-rock")
        body.set_tag("camera-fade", "")
        island_foundation(body, width, width * .81, palette, rng,
                          decorative=True)
        extras = node.attach_new_node("island-details")
        scenery = extras.attach_new_node("island-scenery")
        scenery.set_tag("camera-fade", "")
        for x, y in ((-0.21, 0.09), (0.05, 0.18), (0.21, -0.14)):
            tree_height = rng.uniform(.19, .30) * width
            if self.fire:
                volcano.volcanic_columns(extras, x * width, y * width, tree_height)
            elif self.winter:
                frozen_fir(extras, x * width, y * width, tree_height)
            else:
                _tree(extras, x * width, y * width, tree_height, palette, rng)
        for side in (-1, 1):
            make_faceted(scenery, "ledge", (side * width * .48, .3, -.65),
                         (width * .22, width * .29, width * .20),
                         tint(palette.stone, .93), sides=6, bands=2)
            make_faceted(scenery, "floating-fragment",
                         (side * width * .65, .25, -width * .55),
                         (width * .11, width * .13, width * .19),
                         palette.stone, sides=5, bands=2)
        body.flatten_strong()
        scenery.flatten_strong()
        if index % 5 == 0 or index == 1:
            if self.fire:
                volcano.volcanic_fall(extras, width)
            elif self.winter:
                frozen_waterfall(extras, width)
            else:
                self._waterfall(extras, width)
        self.groups.append((node, extras, width >= 10 or index % 2 == 0))

    def _waterfall(self, parent, width):
        flow = parent.attach_new_node("waterfall")
        flow.set_pos(width * .29, -width * .34, -.06)
        flow.set_light_off()
        deep = (0.27, 0.67, 0.78, 1)
        bright = (0.68, 0.92, 0.96, 1)
        sheet = make_block(flow, "water-sheet", (0, 0, -width * .28),
                           (width * .09, .12, width * .57), deep, bottom_scale=.42)
        occluding(sheet)
        streak = make_block(flow, "water-streak", (0, -.078, 0),
                            (.13, .035, width * .14), bright, bottom_scale=.3)
        self.streams.append((streak, width, len(self.streams) * .17))

    def _cloud(self, position, size, rng, moves):
        node = occluding(self.root.attach_new_node("cloud-bank"), moving=moves)
        node.set_pos(*position)
        node.set_h(rng.uniform(-42, 42))
        for index in range(5):
            shade = rng.uniform(.91, 1.0)
            color = (.94 * shade, .977 * shade, 1.0 * shade, 1)
            width = size * rng.uniform(.34, .53)
            dimensions = (width, size * .38, size * .175)
            make_faceted(node, "cloud-lobe",
                         ((index - 2) * size * .19, rng.uniform(-.8, .8),
                          rng.uniform(-.4, .45)),
                         dimensions, color, sides=7, bands=2)
        node.set_light_off()
        node.flatten_strong()
        self.clouds.append((node, position, moves))

    def set_quality(self, quality, *, shadows=None):
        self.quality = quality
        self._scenery_dirty = True
        if self.shadow_mask is not None:
            for _, extras, _ in self.groups:
                # В среднем пресете основания островов сохраняют тени.
                if (shadows or quality) is Quality.HIGH:
                    extras.show(self.shadow_mask)
                else:
                    extras.hide(self.shadow_mask)
        self.update(0, self.eye)

    def reset_motion(self):
        self.time = 0.0
        self._scenery_dirty = True
        self.update(0, self.eye)

    def exclude_from_shadows(self, mask):
        self.shadow_mask = mask
        for node, _, _ in self.clouds:
            node.hide(mask)
        for streak, _, _ in self.streams:
            streak.get_parent().hide(mask)

    def update(self, dt, eye):
        refresh = self._scenery_dirty or (self.eye - eye).length_squared() >= 1
        if not refresh and not dt:
            return
        if refresh:
            self.eye = Point3(eye)
            self._scenery_dirty = False
        self.time += dt
        quality = self.quality
        reach, detail_reach, grass_reach = {
            Quality.LOW: (58, 0, 0),
            Quality.MEDIUM: (105, 63, 24),
            Quality.HIGH: (165, 140, 52),
        }[quality]
        for platform in self.platforms:
            if platform.vegetation is None:
                continue
            near = abs(self.eye.y - platform.root.get_y())
            basic, extra = platform.vegetation
            _visible(basic, near < (14 if quality is Quality.LOW else 39))
            _visible(extra, near < grass_reach)
        if refresh:
            for node, extras, prominent in self.groups:
                distance = (node.get_pos(self.root) - self.eye).length_squared()
                _visible(node, distance < reach ** 2
                         and (quality is not Quality.LOW or prominent))
                _visible(extras, distance < detail_reach ** 2)
            for index, (node, position, _) in enumerate(self.clouds):
                allowed = quality is not Quality.LOW or index % 2 == 0
                _visible(node, allowed and abs(position[1] - self.eye.y) < reach)
        # При появлении объекта фаза вычисляется по общему времени сцены.
        for index, (node, position, moves) in enumerate(self.clouds):
            if moves and not node.is_hidden():
                node.set_x(position[0] + sin(self.time * .18 + index) * 2.7)
        for streak, width, offset in self.streams:
            if not streak.is_hidden():
                phase = (self.time * .70 + offset) % 1
                streak.set_z(-width * (.14 + .34 * phase))


def _visible(node, visible):
    if visible and node.is_hidden():
        node.show()
    elif not visible and not node.is_hidden():
        node.hide()


class Sky:
    def __init__(self, parent, style=None):
        style = style or {}
        count, rings = 64, 24
        radius = 72.0
        fmt = GeomVertexFormat.get_v3c4()
        data = GeomVertexData("sky-gradient", fmt, Geom.UH_static)
        data.set_num_rows(count * (rings + 1))
        vertices = GeomVertexWriter(data, "vertex")
        colors = GeomVertexWriter(data, "color")
        for ring in range(rings + 1):
            latitude = (ring / rings - .5) * pi
            for i in range(count):
                angle = tau * i / count
                ray = Vec3(cos(latitude) * cos(angle),
                           cos(latitude) * sin(angle), sin(latitude))
                vertices.add_data3(ray * radius)
                colors.add_data4(*self._color(ray, style), 1.0)
        triangles = GeomTriangles(Geom.UH_static)
        for ring in range(rings):
            for i in range(count):
                a = ring * count + i
                b = ring * count + (i + 1) % count
                triangles.add_vertices(a, b, b + count)
                triangles.add_vertices(a, b + count, a + count)
        mesh = Geom(data)
        mesh.add_primitive(triangles)
        node = GeomNode("painted-sky")
        node.add_geom(mesh)
        self.root = parent.attach_new_node(node)
        self.root.set_two_sided(True)
        self.root.set_bin("background", 0)
        self.root.set_depth_test(False)
        self.root.set_depth_write(False)
        self.root.set_light_off()
        self.root.set_fog_off()
        self.root.set_shader_off()

    @staticmethod
    def _color(ray, style):
        horizon = style.get("horizon_color", (.74, .88, .91))
        zenith = (style.get("zenith_color", (.26, .58, .81)) if ray.z > 0
                  else style.get("below_sky_color", (.55, .74, .88)))
        weight = min(1.0, abs(ray.z) * 1.38) ** .68
        sky = tuple(a + (b - a) * weight for a, b in zip(horizon, zenith))
        facing = max(0.0, ray.dot(SUN_VECTOR))
        halo = .26 * max(0.0, ray.dot(SUN_HORIZON)) ** 9
        glow = min(.95, halo + .57 * facing ** 14 + .90 * facing ** 520)
        sun = (1.0, .95, .74)
        return tuple(a + (b - a) * glow for a, b in zip(sky, sun))

    def center(self, eye):
        self.root.set_pos(eye)

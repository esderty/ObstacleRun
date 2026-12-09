"""Солнечный свет, локальная карта теней и контактная тень."""

from math import cos, sin, tau

from panda3d.core import (
    AmbientLight, BitMask32, DirectionalLight, Fog, Geom, GeomNode,
    GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter,
    NodePath, Point3,
)

from src import settings
from src.environment import SUN_VECTOR
from src.preferences import Quality


SHADOW_MASK = BitMask32.bit(3)
SHADOW_PRESETS = {Quality.MEDIUM: (512, 22.0), Quality.HIGH: (1024, 34.0)}


class SceneLight:
    def __init__(self, render, window):
        self.render = render
        self.window = window
        self.ambient = AmbientLight("blue-sky-fill")
        self.ambient.set_color((.59, .63, .69, 1))
        render.set_light(render.attach_new_node(self.ambient))

        self.sun = DirectionalLight("warm-sun")
        self.sun.set_color((.72, .62, .48, 1))
        self.sun.set_camera_mask(SHADOW_MASK)
        self.sun.set_scene(render)
        self.sun_path = render.attach_new_node(self.sun)
        self.sun_path.set_pos(SUN_VECTOR * 52)
        self.sun_path.look_at(Point3())
        render.set_light(self.sun_path)
        self.fog = Fog("atmospheric-perspective")
        self.fog.set_color(*settings.SKY_COLOR[:3])
        render.set_fog(self.fog)

        self.contact = _contact_shadow(render)
        self.contact.hide()
        self.shadow_size = 0
        self.coverage = 0.0
        self.anchor = Point3()

    def set_style(self, style):
        self.ambient.set_color(tuple(style.get("ambient_color", (.59, .63, .69, 1))))
        self.sun.set_color(tuple(style.get("sun_color", (.72, .62, .48, 1))))
        self.fog.set_color(*style.get("sky_color", settings.SKY_COLOR)[:3])

    def close(self):
        # Убираем камеру и её ссылку на сцену до закрытия видеобуфера окна.
        self.render.clear_shader()
        self.render.clear_light(self.sun_path)
        self.sun.set_shadow_caster(False)
        self.sun.set_scene(NodePath())
        self.sun_path.remove_node()

    def set_quality(self, quality):
        requested = SHADOW_PRESETS.get(quality)
        gsg = self.window.get_gsg() if self.window else None
        supported = (gsg and gsg.get_supports_basic_shaders()
                     and gsg.get_supports_depth_texture())
        size, coverage = requested if requested and supported else (0, 0.0)
        if size == self.shadow_size:
            return
        self.shadow_size, self.coverage = size, coverage
        if size:
            self.sun.set_shadow_caster(True, size, size)
            lens = self.sun.get_lens()
            lens.set_film_size(coverage, coverage)
            lens.set_near_far(27, 77)
            self.render.set_shader_auto()
            self.contact.hide()
            self._place_sun(self.anchor)
        else:
            self.sun.set_shadow_caster(False)
            self.render.clear_shader()

    def _place_sun(self, anchor):
        # Сдвиг вдоль плоскости тени кратен одному текселю карты.
        rotation = self.sun_path.get_quat()
        quantum = self.coverage / self.shadow_size
        snapped = Point3(anchor)
        for axis in (rotation.get_right(), rotation.get_up()):
            projected = axis.dot(anchor)
            delta = round(projected / quantum) * quantum - projected
            snapped += axis * delta
        self.sun_path.set_pos(snapped + SUN_VECTOR * 52)

    def update(self, anchor, player, platforms):
        self.anchor = Point3(anchor)
        if self.shadow_size:
            self._place_sun(anchor)
        else:
            self._place_contact(player, platforms)

    def _place_contact(self, player, platforms):
        surface = None
        for platform in platforms:
            box = platform.bounds
            if box is None or not 0 <= player.z - box.maximum[2] + .01 <= 2.4:
                continue
            if (box.minimum[0] < player.x < box.maximum[0]
                    and box.minimum[1] < player.y < box.maximum[1]):
                if surface is None or box.maximum[2] > surface.maximum[2]:
                    surface = box
        if surface is None:
            self.contact.hide()
            return
        height = max(0, player.z - surface.maximum[2])
        radius = .43 + .15 * height
        sx = min(radius, player.x - surface.minimum[0],
                 surface.maximum[0] - player.x)
        sy = min(radius * .78, player.y - surface.minimum[1],
                 surface.maximum[1] - player.y)
        self.contact.set_pos(player.x, player.y, surface.maximum[2] + .020)
        self.contact.set_scale(sx, sy, 1)
        self.contact.set_alpha_scale(max(.20, 1 - height * .37))
        self.contact.show()
        self.contact.hide(SHADOW_MASK)


def _contact_shadow(parent):
    sides = 18
    name = "soft-contact-shadow"
    data = GeomVertexData(name, GeomVertexFormat.get_v3c4(), Geom.UH_static)
    vertices = GeomVertexWriter(data, "vertex")
    colors = GeomVertexWriter(data, "color")
    for radius, alpha in ((.0, .49), (.48, .34), (1.0, .0)):
        for i in range(sides):
            bearing = i * tau / sides
            vertices.add_data3(radius * cos(bearing), radius * sin(bearing), 0)
            colors.add_data4(.08, .16, .20, alpha)
    faces = GeomTriangles(Geom.UH_static)
    for ring in range(2):
        offset = ring * sides
        for i in range(sides):
            a, b = offset + i, offset + (i + 1) % sides
            faces.add_vertices(a, b + sides, b)
            faces.add_vertices(a, a + sides, b + sides)
    mesh = Geom(data)
    mesh.add_primitive(faces)
    node = GeomNode(name)
    node.add_geom(mesh)
    result = parent.attach_new_node(node)
    result.set_two_sided(True)
    result.set_transparency(True)
    result.set_depth_write(False)
    result.set_shader_off()
    result.set_light_off()
    result.hide(SHADOW_MASK)
    return result

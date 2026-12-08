"""Процедурная геометрия с плоскими нормалями для стиля Low Poly."""

from math import cos, pi, sin, tau

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    Material,
    NodePath,
    Vec3,
)


def occluding(node: NodePath, *, moving=False, box=False) -> NodePath:
    """Регистрирует корпус объекта при его создании."""
    node.set_tag("camera-fade", "")
    if moving:
        node.set_tag("occlusion-motion", "")
    if box:
        node.set_tag("occlusion-box", "")
    return node


def make_block(
    parent: NodePath,
    name: str,
    position: tuple[float, float, float],
    size: tuple[float, float, float],
    color: tuple[float, float, float, float],
    *,
    bottom_scale: float = 1.0,
    top_scale: float = 1.0,
) -> NodePath:
    """Создаёт прямоугольный блок или усечённую четырёхугольную пирамиду."""
    width, length, height = size
    corners = [
        Vec3(x * width * scale / 2, y * length * scale / 2, z)
        for z, scale in ((-height / 2, bottom_scale), (height / 2, top_scale))
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    faces = (
        (3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
    )
    return make_mesh(parent, name, position, corners, faces, color)


def make_disc(parent, name, position, radius, depth, color, *, sides=12) -> NodePath:
    """Строит объёмный диск с огранённым ободом вокруг локальной оси Z."""
    count = sides
    corners = [
        Vec3(radius * cos(tau * i / count), radius * sin(tau * i / count), z)
        for z in (-depth / 2, depth / 2)
        for i in range(count)
    ]
    faces = [tuple(reversed(range(count))), tuple(range(count, 2 * count))]
    for i in range(count):
        next_i = (i + 1) % count
        faces.append((i, next_i, next_i + count, i + count))
    return make_mesh(parent, name, position, corners, faces, color)


def make_mesh(
    parent, name, position, corners, faces, color, *, face_colors=None,
) -> NodePath:
    """Триангулирует выпуклые грани с отдельными плоскими нормалями."""
    vertex_format = (GeomVertexFormat.get_v3n3c4() if face_colors is not None
                     else GeomVertexFormat.get_v3n3())
    data = GeomVertexData(name, vertex_format, Geom.UH_static)
    data.set_num_rows(sum(len(face) for face in faces))
    vertices = GeomVertexWriter(data, "vertex")
    normals = GeomVertexWriter(data, "normal")
    colors = (GeomVertexWriter(data, "color")
              if face_colors is not None else None)
    triangles = GeomTriangles(Geom.UH_static)

    # У каждой грани свой набор вершин, поэтому рёбра остаются резкими.
    start = 0
    for face_index, face in enumerate(faces):
        a, b, c = (corners[index] for index in face[:3])
        normal = (b - a).cross(c - a)
        normal.normalize()
        for index in face:
            vertices.add_data3(corners[index])
            normals.add_data3(normal)
            if colors is not None:
                colors.add_data4(*face_colors[face_index])
        for offset in range(1, len(face) - 1):
            triangles.add_vertices(start, start + offset, start + offset + 1)
        start += len(face)

    geometry = Geom(data)
    geometry.add_primitive(triangles)
    node = GeomNode(name)
    node.add_geom(geometry)
    block = parent.attach_new_node(node)
    block.set_pos(*position)
    if colors is None:
        block.set_color(*color)
    return block


def make_faceted(
    parent, name, position, size, color, *, sides=7, bands=3, phase=0.0,
) -> NodePath:
    """Низкополигональный эллипсоид с полюсами и смещёнными кольцами."""
    rx, ry, rz = (length / 2 for length in size)
    corners = [Vec3(0, 0, -rz)]
    for band in range(1, bands + 1):
        latitude = -pi / 2 + pi * band / (bands + 1)
        for side in range(sides):
            angle = tau * (side + 0.5 * (band % 2)) / sides + phase
            corners.append(Vec3(rx * cos(angle) * cos(latitude),
                                ry * sin(angle) * cos(latitude),
                                rz * sin(latitude)))
    top = len(corners)
    corners.append(Vec3(0, 0, rz))
    faces = []
    for side in range(sides):
        following = (side + 1) % sides
        faces.extend(((0, following + 1, side + 1),
                      (top - sides + side, top - sides + following, top)))
        for band in range(bands - 1):
            first = 1 + sides * band
            a, b = first + side, first + following
            faces.extend(((a, b, b + sides), (a, b + sides, a + sides)))
    return make_mesh(parent, name, position, corners, faces, color)


def material(name: str, specular: float, gloss: float) -> Material:
    surface = Material(name)
    surface.set_specular((specular, specular, specular, 1))
    surface.set_shininess(gloss)
    return surface


MATTE = material("matte stone and fabric", 0.035, 8)
ENAMEL = material("colored enamel", 0.24, 28)
METAL = material("warm polished metal", 0.52, 48)

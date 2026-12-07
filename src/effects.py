"""Небольшие эффекты из общего меша плоских частиц."""

from dataclasses import dataclass
from enum import Enum, auto
from math import cos, sin, tau
from random import Random

from panda3d.core import (
    Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
    GeomVertexWriter, Point3, Vec3,
)

from src import settings
from src.lighting import SHADOW_MASK
from src.preferences import Quality


class Effect(Enum):
    DUST = auto()
    LAND = auto()
    COIN = auto()
    CHECKPOINT = auto()
    BOOST = auto()
    SPRING = auto()
    VANISH = auto()
    RESPAWN = auto()
    PORTAL = auto()
    WIN = auto()


@dataclass(frozen=True)
class Burst:
    count: int
    color: tuple[float, float, float]
    lifetime: float
    scatter: float
    lift: float
    size: float
    gravity: float


STYLES = {
    Effect.DUST: Burst(4, (.85, .75, .57), .40, .65, .47, .070, 1.1),
    Effect.LAND: Burst(10, (.88, .75, .56), .44, 1.80, .81, .085, 2.2),
    Effect.COIN: Burst(18, (1, .74, .22), .62, 1.85, 1.7, .081, 2.5),
    Effect.CHECKPOINT: Burst(27, (.46, .96, .59), .88, 1.14, 3.3, .083, 2.1),
    Effect.BOOST: Burst(17, (.31, .76, 1), .53, 2.1, 1.22, .095, 1.4),
    Effect.SPRING: Burst(23, (.77, .49, 1), .65, 1.70, 2.6, .091, 2.1),
    Effect.VANISH: Burst(16, (.49, .78, .92), .39, 1.54, .77, .079, 1.6),
    Effect.RESPAWN: Burst(20, (.47, .85, 1), .75, 1.28, 2.1, .092, 2.1),
    Effect.PORTAL: Burst(3, (1, .81, .48), .77, .21, 1.24, .056, .20),
    Effect.WIN: Burst(45, (1, .79, .37), 1.08, 3.3, 3.9, .111, 4.1),
}
PARTICLE_QUALITY = {
    Quality.LOW: (42, .34),
    Quality.MEDIUM: (104, .68),
    Quality.HIGH: (192, 1.0),
}


@dataclass
class Particle:
    origin: Point3
    velocity: Vec3
    lifetime: float
    size: float
    color: tuple[float, float, float]
    gravity: float
    age: float = 0.0


class Effects:
    def __init__(self, parent):
        self.geometry = GeomNode("particles")
        self.root = parent.attach_new_node(self.geometry)
        self.root.set_two_sided(True)
        self.root.set_light_off()
        self.root.set_shader_off()
        self.root.set_depth_write(False)
        self.root.set_transparency(True)
        self.root.hide(SHADOW_MASK)
        self.rng = Random(settings.SCENERY_SEED + 98)
        self.particles = []
        self.set_quality(Quality.MEDIUM)

    def set_quality(self, quality):
        self.limit, self.density = PARTICLE_QUALITY[quality]
        self.particles = self.particles[-self.limit:]

    def emit(self, effect, position):
        style = STYLES[effect]
        for index in range(max(1, round(style.count * self.density))):
            angle = self.rng.uniform(0, tau)
            speed = self.rng.uniform(.28, 1.0) * style.scatter
            velocity = Vec3(cos(angle) * speed, sin(angle) * speed,
                            self.rng.uniform(.42, 1.12) * style.lift)
            color = style.color
            if effect is Effect.WIN and index % 4:
                color = (.53, .89, .78) if index % 2 else (.95, .62, .44)
            origin = Point3(position) + Vec3(cos(angle) * .13,
                                             sin(angle) * .13, 0)
            self.particles.append(Particle(
                origin, velocity, style.lifetime * self.rng.uniform(.74, 1.0),
                style.size * self.rng.uniform(.74, 1.30), color, style.gravity,
            ))
        if len(self.particles) > self.limit:
            self.particles = self.particles[-self.limit:]

    def clear(self):
        self.particles.clear()
        self.geometry.remove_all_geoms()

    def update(self, dt, camera, *, draw=True):
        if not self.particles:
            return
        previous = self.particles
        self.particles = [particle for particle in previous
                          if particle.age + dt < particle.lifetime]
        self.geometry.remove_all_geoms()
        if not self.particles:
            return
        for particle in self.particles:
            particle.age += dt
        if not draw:
            return

        rotation = camera.get_quat()
        right, up = rotation.get_right(), rotation.get_up()
        visible = []
        eye = camera.get_pos()
        for particle in self.particles:
            age = particle.age
            center = particle.origin + particle.velocity * age
            center.z -= particle.gravity * age ** 2 / 2
            visible.append(((center - eye).length_squared(), center, particle))
        visible.sort(key=lambda item: item[0], reverse=True)
        data = GeomVertexData("sparks", GeomVertexFormat.get_v3c4(),
                              Geom.UH_stream)
        data.set_num_rows(4 * len(visible))
        vertices = GeomVertexWriter(data, "vertex")
        colors = GeomVertexWriter(data, "color")
        faces = GeomTriangles(Geom.UH_stream)
        for index, (_, center, particle) in enumerate(visible):
            step = particle.age / particle.lifetime
            radius = particle.size * (1 - .51 * step)
            for corner in (up, right, -up, -right):
                vertices.add_data3(center + corner * radius)
                colors.add_data4(*particle.color, .88 * (1.0 - step) ** .68)
            start = index * 4
            faces.add_vertices(start, start + 1, start + 2)
            faces.add_vertices(start, start + 2, start + 3)
        mesh = Geom(data)
        mesh.add_primitive(faces)
        self.geometry.add_geom(mesh)

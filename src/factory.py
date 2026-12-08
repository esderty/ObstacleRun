"""Подвижные механизмы фабрики и общий набор низкополигональных деталей."""

from math import ceil, cos, degrees, radians, sin, tau

from panda3d.core import LineSegs, Vec3

from src import settings
from src.geometry import make_block, make_disc, make_faceted, make_mesh, occluding
from src.lighting import SHADOW_MASK
from src.markers import _on_marker
from src.physics import Box
from src.platforms import MovingPlatform, Platform


STEEL = (.286, .329, .365, 1)
BRASS = (.678, .522, .298, 1)
COPPER = (.471, .341, .251, 1)
DARK = (.204, .231, .263, 1)
ENERGY = (.345, .780, .831, 1)
WARNING = (.875, .671, .286, 1)


class Conveyor:
    COLORS = {"forward": ENERGY, "reverse": WARNING, "cross": (.64, .62, .94, 1)}

    def __init__(self, platforms, *, id, platform, direction, speed, initial=1,
                 mode="reverse", kind="forward"):
        self.id = id
        self.platform = platforms[platform]
        self.direction = Vec3(*direction, 0).normalized()
        self.speed, self.initial, self.mode = speed, initial, mode
        self.kind = kind
        self.phase = 0.0
        self.axis = 0 if self.direction.x else 1
        self.length = self.platform.size[self.axis]
        root = self.platform.root.attach_new_node("conveyor-belt")
        root.set_light_off()
        root.hide(SHADOW_MASK)
        basis = Vec3(self.direction.y, -self.direction.x, 0)
        front = self.direction * .27
        rear = -front + self.direction * .05
        vertices = (front, rear + basis * .29, rear - basis * .29)
        count = max(1, ceil((self.length - .55) / .77))
        self.arrows = tuple(
            make_mesh(root, "belt-arrow", (0, 0, .026), vertices, ((0, 1, 2),), ENERGY)
            for _ in range(count)
        )
        for arrow in self.arrows:
            arrow.set_two_sided(True)
        self.reset()

    def reset(self):
        self.phase = 0.0
        self.advance(0.0, False)

    def advance(self, dt, powered):
        sign = self.initial
        if powered:
            sign = -sign if self.mode == "reverse" else 1
        self.velocity = (self.direction.x * self.speed * sign,
                         self.direction.y * self.speed * sign)
        usable = max(.26, self.length - .65)
        self.phase = (self.phase + self.speed * sign * dt) % usable
        color = self.COLORS[self.kind]
        if self.mode == "reverse" and powered and self.kind != "cross":
            color = ENERGY if self.kind == "reverse" else WARNING
        for i, arrow in enumerate(self.arrows):
            distance = (self.phase + i * usable / len(self.arrows)) % usable - usable / 2
            arrow.set_pos(self.direction.x * distance, self.direction.y * distance, .027)
            arrow.set_h(180 if sign < 0 else 0)
            arrow.set_color(*(color if sign else BRASS))


class Press:
    STATES = ("raised", "warning", "lowering", "closed", "rising")

    def __init__(self, parent, *, id, center, size, cycle, clearance=2.40, phase=0):
        self.id = id
        self.center, self.size = center, size
        self.cycle, self.clearance, self.phase = cycle, clearance, phase
        self.period = sum(cycle)
        self.root = parent.attach_new_node(f"press-{id}")
        self.root.set_pos(*center)
        self.head = self.root.attach_new_node("press-head")
        body = occluding(make_block(self.head, "press-body", (0, 0, 0), size, STEEL),
                         moving=True, box=True)
        for offset in (-.34, 0, .34):
            along_x = size[0] > size[1]
            x, y = ((size[0] * offset, 0) if along_x else (0, size[1] * offset))
            feet = (size[0] * .18, size[1] + .02, .10) if along_x else (
                size[0] + .02, size[1] * .18, .10,
            )
            make_block(body, "press-symbol", (x, y, -size[2] * .27), feet, BRASS)
        self.rod = occluding(make_disc(self.root, "press-piston", (0, 0, 0), .31,
                                      clearance + .35, BRASS, sides=8), moving=True)
        occluding(make_block(self.root, "press-crosshead", (0, 0, size[2] + clearance + .26),
                             (size[0] + .18, size[1] + .18, .37), DARK), box=True)
        self.lamp = make_block(self.root, "press-warning", (0, 0, .032),
                               (size[0] + .19, size[1] + .19, .035), DARK)
        self.lamp.set_light_off()
        self.reset()

    def reset(self):
        self.elapsed = self.phase % self.period
        self.advance(0.0, True)

    def advance(self, dt, powered):
        lift = self.clearance
        state = "raised"
        if powered:
            self.elapsed = (self.elapsed + dt) % self.period
            remaining = self.elapsed
            for state, length in zip(self.STATES, self.cycle):
                if remaining < length:
                    break
                remaining -= length
            if state == "lowering":
                lift *= 1 - remaining / length
            elif state == "closed":
                lift = 0.0
            elif state == "rising":
                lift *= remaining / length
        self.state = state
        cz = self.size[2] / 2 + lift
        self.head.set_z(cz)
        self.rod.set_z(lift + self.size[2] + (self.clearance - lift) / 2)
        self.rod.set_sz(max(.12, (self.clearance - lift + .28) / (self.clearance + .35)))
        self.bounds = Box.centered((self.center[0], self.center[1], self.center[2] + cz),
                                   self.size)
        flashing = (self.state in ("warning", "lowering", "closed")
                    or (self.state == "rising" and lift < settings.PLAYER_HEIGHT + .10))
        self.lamp.set_color(*(WARNING if flashing else DARK))

    def hits(self, body):
        return self.bounds.overlaps(body)


class Barrier:
    def __init__(self, parent, *, id, center, size, cycle, phase=0):
        self.id, self.center = id, center
        self.cycle, self.phase = cycle, phase
        self.period = sum(cycle)
        x, y, height = size
        self.bounds = Box.centered((center[0], center[1], center[2] + height / 2), size)
        self.root = parent.attach_new_node(f"barrier-{id}")
        self.root.set_pos(*center)
        self.field = occluding(make_block(self.root, "energy-field",
                                         (0, 0, height / 2), size, ENERGY), box=True)
        self.field.set_transparency(True)
        self.field.set_depth_write(False)
        self.field.set_light_off()
        self.field.hide(SHADOW_MASK)
        self.stripe = make_block(self.root, "energy-warning-band", (0, 0, .027),
                                 (x, y, .026), WARNING)
        self.stripe.set_light_off()
        self.emitters = []
        side_axis = 0 if x > y else 1
        for sign in (-1, 1):
            position = [0, 0, height / 2]
            position[side_axis] = sign * size[side_axis] / 2
            occluding(make_block(self.root, "barrier-pylon", position,
                                 (.34, .34, height), DARK), box=True)
            position[2] = .38
            light = make_block(self.root, "barrier-status", position, (.39, .39, .16), BRASS)
            light.set_light_off()
            self.emitters.append(light)
        self.reset()

    def reset(self):
        self.elapsed = self.phase % self.period
        self.advance(0.0, True)

    def advance(self, dt, powered):
        self.state = "off"
        if powered:
            self.elapsed = (self.elapsed + dt) % self.period
            safe, warning, _ = self.cycle
            if self.elapsed >= safe:
                self.state = "warning" if self.elapsed < safe + warning else "active"
        if self.state == "active":
            self.field.show()
            self.field.set_color(ENERGY[0], ENERGY[1], ENERGY[2], .56)
        else:
            self.field.hide()
        if self.state == "warning":
            self.stripe.show()
        else:
            self.stripe.hide()
        color = {"off": BRASS, "warning": WARNING, "active": ENERGY}[self.state]
        for light in self.emitters:
            light.set_color(*color)

    def hits(self, body):
        return self.state == "active" and self.bounds.overlaps(body)


class Lever:
    def __init__(self, platforms, *, platform, offset=(0, 0), targets=(),
                 latch=False, objective=None, hint="Механизм переключён"):
        self.platform = platforms[platform]
        self.targets = tuple(targets)
        self.latch, self.objective, self.hint = latch, objective, hint
        self.root = self.platform.root.attach_new_node("generator" if objective else "lever")
        self.root.set_pos(*offset, 0)
        occluding(make_block(self.root, "lever-base", (0, 0, .18), (.74, .57, .36), DARK),
                  box=True)
        self.handle = occluding(make_block(self.root, "lever-handle", (0, 0, .52),
                                           (.12, .17, .53), BRASS), moving=True, box=True)
        self.lamp = make_faceted(self.root, "lever-lamp", (.29, 0, .40),
                                 (.26, .26, .32), WARNING, sides=5, bands=2)
        self.lamp.set_light_off()
        self.cable = make_block(self.root, "generator-cable", (0, .66, .037),
                                (.09, 1.22, .04), COPPER)
        self.cable.set_light_off()
        if objective:
            occluding(make_disc(self.root, "generator-coil", (-.53, 0, .34),
                                .34, .68, COPPER, sides=8))
        self.reset()

    def reset(self):
        self.active = False
        self._display()

    def in_range(self, support, x, y):
        return (not self.latch or not self.active) and _on_marker(self, support, x, y, 1.02)

    def toggle(self):
        self.active = not self.active
        self._display()

    def _display(self):
        self.handle.set_p(33 if self.active else -33)
        self.lamp.set_color(*(ENERGY if self.active else WARNING))
        self.cable.set_color(*(ENERGY if self.active else COPPER))


class ControlledLift(MovingPlatform):
    """Паркуется у нижней остановки до подачи питания."""

    def offset_at(self, elapsed):
        if self.dwell:
            return self.direction * super().offset_at(elapsed - self.period / 4)
        return -self.amplitude * cos(tau * elapsed / self.period)

    def reset(self):
        super().reset()
        self.elapsed = 0.0
        self.enabled = False
        self._move_to(self.offset_at(0))
        self.delta = 0.0
        self.previous_bounds = self.bounds
        self.animate()

    def update(self, dt, player_bounds):
        if self.enabled:
            super().update(dt, player_bounds)
        else:
            self.delta = 0.0
            self.previous_bounds = self.bounds

    def animate(self):
        self.markers.set_color(*(ENERGY if self.enabled else WARNING))


class OrbitalPlatform(Platform):
    def __init__(self, parent, index, origin, size, orbit, phase, **style):
        super().__init__(parent, index, origin, size, STEEL, **style)
        self.center = orbit["center"]
        self.radius = orbit["radius"]
        self.period = 360 / orbit["speed"]
        self.direction = orbit.get("direction", 1)
        self.phase = radians(phase)
        self.elapsed = 0.0
        self.travel = ()
        self.collar = make_block(self.root, "seat-inlay", (0, 0, .018),
                                 (size[0] * .66, size[1] * .58, .02), BRASS)
        self.collar.set_light_off()
        self.reset()

    def position_at(self, elapsed):
        angle = self.phase + self.direction * tau * (elapsed % self.period) / self.period
        return (self.center[0] + self.radius * cos(angle),
                self.center[1] + self.radius * sin(angle), self.origin[2])

    @property
    def displacement(self):
        return self.travel

    def reset(self):
        super().reset()
        self.elapsed = 0.0
        self._place(self.position_at(0))
        self.previous_bounds = self.bounds
        self.travel = ()

    def update(self, dt, _player_bounds):
        self.elapsed = (self.elapsed + dt) % self.period
        self._place(self.position_at(self.elapsed))

    def _place(self, position):
        previous = self.root.get_pos()
        self.previous_bounds = self.bounds
        self.travel = tuple((axis, position[axis] - previous[axis])
                            for axis in (0, 1) if abs(position[axis] - previous[axis]) > 1e-8)
        self.bounds = self.home_bounds.translated(
            tuple(a - b for a, b in zip(position, self.origin)))
        self.root.set_pos(*position)

    def animate(self):
        glow = .73 + .24 * cos(tau * self.elapsed / self.period)
        self.collar.set_color_scale(glow, glow, glow, 1)


def _gear(parent, position, radius):
    group = parent.attach_new_node("decorative-gear")
    group.set_tag("camera-fade", "")
    gear = make_disc(group, "gear-body", position, radius, .19, BRASS, sides=10)
    gear.set_p(90)
    for i in range(10):
        angle = tau * i / 10
        tooth = make_block(gear, "gear-tooth",
                           (cos(angle) * radius, sin(angle) * radius, 0),
                           (.30 * radius, .40 * radius, .20), COPPER)
        tooth.set_h(degrees(angle))
    group.flatten_strong()


def decorate_factory(platforms, distinct, parent, orbits, tower=()):
    for i, platform in enumerate(platforms):
        if i in distinct:
            continue
        x, y = platform.size
        root = platform.shell.attach_new_node("factory-steelwork")
        axis = int(y > x)
        span = platform.size[axis]
        for n in range(1, ceil(span / 1.35)):
            edge = -span / 2 + n * 1.35
            pos = (edge, 0, .013) if axis == 0 else (0, edge, .013)
            size = (.04, y * .92, .014) if axis == 0 else (x * .92, .04, .014)
            make_block(root, "steel-seam", pos, size, DARK)
        for side in (-1, 1):
            make_block(root, "support-girder", (side * x * .37, 0, -.54),
                       (.13, y, .21), BRASS)
            if min(x, y) >= 4 and i % 2 == 0:
                _gear(platform.root, (side * x * .40, -y * .43, -.92), .68)
            if min(x, y) >= 4:
                pipe = make_disc(root, "factory-pipe", (side * x * .31, 0, -.90),
                                 .115, y * .88, COPPER, sides=8)
                pipe.set_p(90)
                for position in (-y * .27, y * .27):
                    collar = make_disc(root, "pipe-clamp", (side * x * .31, position, -.90),
                                       .17, .15, BRASS, sides=8)
                    collar.set_p(90)
        root.flatten_strong()
    for orbit in orbits:
        x, y = orbit["center"]
        radius = orbit["radius"]
        z = platforms[orbit["platforms"][0]].origin[2] - .8
        rail = LineSegs("orbit-guide")
        rail.set_color(*ENERGY)
        for i in range(48):
            angle, end = tau * i / 48, tau * (i + .58) / 48
            rail.move_to(x + radius * cos(angle), y + radius * sin(angle), z)
            rail.draw_to(x + radius * cos(end), y + radius * sin(end), z)
        guide = parent.attach_new_node(rail.create())
        guide.set_light_off()
        guide.hide(SHADOW_MASK)
        _gear(parent, (x, y, z - 1.35), .67)
    if tower:
        x, y, height = tower
        node = parent.attach_new_node("clockwork-tower")
        node.set_pos(x, y, height)
        for sx in (-1, 1):
            for sy in (-1, 1):
                column = node.attach_new_node("tower-column")
                column.set_tag("camera-fade", "")
                make_block(column, "tower-column-steel", (sx * 2.45, sy * 2.45, -height / 2),
                           (.67, .67, height), STEEL)
        for z in range(-int(height) + 2, 0, 5):
            ribs = node.attach_new_node("tower-ribs")
            ribs.set_tag("camera-fade", "")
            for side in (-1, 1):
                make_block(ribs, "tower-rib", (side * 2.45, 0, z),
                           (.37, 5.32, .44), COPPER)
                make_block(ribs, "tower-rib", (0, side * 2.45, z),
                           (5.32, .37, .44), BRASS)
            _gear(node, (0, 2.40, z - 1.12), .88)
            ribs.flatten_strong()

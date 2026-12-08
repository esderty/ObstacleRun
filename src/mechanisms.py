"""Плиты, двери, мосты и ловушки, заданные в конфигурации трассы."""

from dataclasses import dataclass
from math import ceil, sin, tau

from panda3d.core import LineSegs, NodePath, Point3, Vec3

from src.factory import Barrier, Conveyor, Lever, Press
from src.geometry import make_block, make_disc, make_faceted, occluding
from src.markers import GoalBeacon, _on_marker
from src.physics import Box
from src.platforms import Platform
from src.winter import Icicle, WindZone
from src.volcano import EscapeSection, Geyser, HeatedDeck


STONE = (.41, .43, .38, 1)
EDGE = (.78, .72, .56, 1)
MAGIC = (.35, .91, .86, 1)
ALERT = (1, .52, .18, 1)
DORMANT = (.58, .47, .76, 1)
MECHANISM = (.84, .65, .32, 1)
SHOT_RADIUS = .23
MAX_SHOTS = 4


class Plate:
    def __init__(self, platforms, *, platform, offset, targets, duration=None,
                 hint="Нажимная плита активирована"):
        self.platform = platforms[platform]
        self.targets = tuple(targets)
        self.duration = duration
        self.hint = hint
        self.root = self.platform.root.attach_new_node("pressure-plate")
        self.root.set_pos(*offset, 0)
        make_disc(self.root, "plate-socket", (0, 0, .04), .96, .08, STONE, sides=8)
        self.stone = make_disc(self.root, "plate-stone", (0, 0, .11), .79,
                               .10, MECHANISM, sides=8)
        self.rune = make_block(self.stone, "plate-rune", (0, 0, .065),
                               (.72, .72, .025), MAGIC)
        self.rune.set_h(45)
        self.rune.set_light_off()
        self.reset()

    def reset(self):
        self.occupied = self.latched = False
        self.remaining = 0.0
        self._display()

    @property
    def active(self):
        return self.latched or self.remaining > 0

    def update(self, dt):
        self.remaining = max(0.0, self.remaining - dt)
        self._display()

    def touch(self, support, x, y):
        inside = _on_marker(self, support, x, y, .83)
        entered = inside and not self.occupied
        self.occupied = inside
        if not entered or self.latched:
            return False
        if self.duration is None:
            self.latched = True
        else:
            self.remaining = self.duration
        self._display()
        return True

    def _display(self):
        self.stone.set_z(.085 if self.active else .11)
        self.rune.set_color(*(MAGIC if self.active else DORMANT))


class Door:
    def __init__(self, parent, *, id, center, size, requires=(), travel=None,
                 speed=5.0):
        self.id = id
        self.requires = frozenset(requires)
        self.home = Box.centered(center, size)
        self.travel = travel if travel is not None else size[2] + .55
        self.speed = speed
        self.root = parent.attach_new_node(f"door-{id}")
        self.root.set_pos(*center)
        self.slab = self.root.attach_new_node("door-slab")
        self.slab.set_tag("occlusion-motion", "")
        panel = self.slab.attach_new_node("door-panel")
        panel.set_tag("camera-fade", "")
        make_block(panel, "door-stone", (0, 0, 0), size, STONE)
        along_x = size[0] > size[1]
        for side in (-1, 1):
            x, y = ((side * size[0] / 2, 0) if along_x
                    else (0, side * size[1] / 2))
            occluding(make_block(self.root, "door-jamb", (x, y, .21),
                                 (.38, .38, size[2] + .42), EDGE), box=True)
        trim = (size[0] * .92, size[1] + .04, .09) if along_x else (
            size[0] + .04, size[1] * .92, .09,
        )
        for height in (-.68, .68):
            make_block(panel, "door-stone-course", (0, 0, height),
                       trim, MECHANISM)
        self.rune = make_block(self.slab, "door-rune", (0, 0, 0),
                               (.60, .60, .60), DORMANT)
        self.rune.set_h(45)
        self.rune.set_light_off()
        self.reset()

    def reset(self):
        self.lift = 0.0
        self.bounds = self.home
        self.slab.set_z(0)
        self.rune.set_color(*DORMANT)

    def update(self, dt, powered, player):
        # Занятый проём удерживает поднятую створку до выхода игрока.
        if powered or self.home.overlaps(player):
            target = self.travel if powered or self.lift else 0.0
        else:
            target = 0.0
        step = self.speed * dt
        self.lift += max(-step, min(step, target - self.lift))
        self.slab.set_z(self.lift)
        self.bounds = self.home.translated((0, 0, self.lift))
        self.rune.set_color(*(MAGIC if powered else DORMANT))


class Bridge(Platform):
    def __init__(self, parent, index, origin, size, warning=.9, **style):
        super().__init__(parent, index, origin, size, STONE, **style)
        self.warning = warning
        guide = LineSegs("bridge-outline")
        guide.set_thickness(3)
        guide.set_color(*MAGIC)
        x, y = (edge / 2 for edge in size)
        for px, py in ((-x, -y), (x, -y), (x, y), (-x, y)):
            guide.move_to(px * .75, py, .045)
            guide.draw_to(px, py, .045)
            guide.draw_to(px, py * .75, .045)
        self.guide = parent.attach_new_node(guide.create())
        self.guide.set_pos(*origin)
        self.guide.set_light_off()
        self.reset()

    def reset(self):
        super().reset()
        self.bounds = self.previous_bounds = None
        self.root.hide()
        self.guide.set_color_scale(1, 1, 1, 1)

    def update(self, remaining, clock, body):
        if remaining > 0 and (self.bounds is not None
                              or not self.home_bounds.overlaps(body, 1e-7)):
            self.bounds = self.previous_bounds = self.home_bounds
            self.root.show()
        else:
            self.bounds = self.previous_bounds = None
            self.root.hide()
        flashing = 0 < remaining <= self.warning
        self.deck.set_color(*(ALERT if flashing and sin(clock * tau * 4) > 0
                              else STONE))
        self.guide.set_color_scale(*((.95, .36, .12, 1) if flashing else (1, 1, 1, 1)))


class Spikes:
    def __init__(self, parent, *, center, size, safe, warning, active, phase=0):
        self.center = center
        self.safe, self.warning, self.active = safe, warning, active
        self.period = safe + warning + active
        self.phase = phase
        self.box = Box.centered((center[0], center[1], center[2] + .33),
                                (*size, .66))
        self.root = parent.attach_new_node("spikes")
        self.root.set_pos(*center)
        self.holes = make_block(self.root, "spike-sockets", (0, 0, .018),
                                (*size, .036), STONE)
        self.teeth = self.root.attach_new_node("spike-points")
        occluding(self.teeth)
        nx, ny = (max(1, ceil(length / .74)) for length in size)
        for x in range(nx):
            for y in range(ny):
                position = ((x + .5) * size[0] / nx - size[0] / 2,
                            (y + .5) * size[1] / ny - size[1] / 2, .34)
                make_block(self.teeth, "spike", position, (.34, .34, .68),
                           EDGE, top_scale=.06)
        self.teeth.flatten_strong()
        self.reset()

    def reset(self):
        self.update(0)

    def update(self, clock):
        phase = (clock + self.phase) % self.period
        if phase < self.safe:
            self.state = "safe"
        elif phase < self.safe + self.warning:
            self.state = "warning"
        else:
            self.state = "active"
        if self.state == "active":
            self.teeth.show()
        else:
            self.teeth.hide()
        glowing = self.state == "active" or (
            self.state == "warning" and sin(phase * tau * 4) > 0
        )
        self.holes.set_color(*(ALERT if glowing else STONE))

    def hits(self, body):
        return self.state == "active" and self.box.overlaps(body)


@dataclass
class Shot:
    node: NodePath
    position: Point3
    remaining: float


class Launcher:
    def __init__(self, parent, *, origin, direction, period, speed, range,
                 warning=.65, phase=0):
        self.origin = Point3(*origin)
        self.direction = Vec3(*direction).normalized()
        self.period, self.speed, self.range = period, speed, range
        self.warning, self.phase = warning, phase % period
        self.root = parent.attach_new_node("magic-launcher")
        base = self.origin - self.direction * .46
        occluding(make_block(self.root, "launcher-block", base - Vec3(0, 0, .41),
                             (1.0, .88, .85), STONE), box=True)
        self.gem = make_faceted(self.root, "launcher-gem", base,
                               (.60, .60, .82), DORMANT, sides=5, bands=2)
        self.gem.set_light_off()
        self.shots = []
        self.sweeps = []
        self.reset()

    def reset(self):
        for shot in self.shots:
            shot.node.remove_node()
        self.shots.clear()
        self.sweeps.clear()
        self.cooldown = self.period - self.phase
        self.gem.set_color(*DORMANT)

    def update(self, dt, obstacles):
        self.sweeps.clear()
        active = []
        for shot in self.shots:
            distance = min(shot.remaining, dt * self.speed)
            delta = self.direction * distance
            hit = min((entry for box in obstacles
                       if (entry := box.segment_entry(shot.position, delta,
                                                      SHOT_RADIUS)) is not None),
                      default=None)
            self.sweeps.append((shot.position, delta if hit is None else delta * hit))
            if hit is not None or distance >= shot.remaining:
                shot.node.remove_node()
                continue
            shot.position = shot.position + delta
            shot.node.set_pos(shot.position)
            shot.remaining -= distance
            active.append(shot)
        self.shots = active
        self.cooldown -= dt
        if self.cooldown <= 0:
            self.cooldown = self.cooldown % self.period or self.period
            if len(self.shots) < MAX_SHOTS:
                node = make_faceted(self.root, "magic-shot", self.origin,
                                    (.46, .46, .46), MAGIC, sides=6, bands=2)
                node.set_light_off()
                self.shots.append(Shot(node, Point3(self.origin), self.range))
                self.sweeps.append((self.origin, Vec3()))
        self.gem.set_color(*(ALERT if self.cooldown <= self.warning else DORMANT))

    def hits(self, body):
        return any(body.segment_entry(start, delta, SHOT_RADIUS) is not None
                   for start, delta in self.sweeps)


class Key(GoalBeacon):
    def __init__(self, platform, key, name, x, y, color=MAGIC):
        self.platform, self.id, self.name = platform, key, name
        self.root = platform.root.attach_new_node("ruins-key")
        self.root.set_pos(x, y, 0)
        make_disc(self.root, "key-base", (0, 0, .04), .57, .08, STONE, sides=6)
        self.crystal = self.root.attach_new_node("key-emblem")
        head = make_faceted(self.crystal, "key-head", (0, 0, .28),
                            (.56, .21, .53), color, sides=5, bands=2)
        head.set_light_off()
        for name, pos, size in (
            ("key-shaft", (0, 0, -.18), (.15, .16, .69)),
            ("key-bit", (.16, 0, -.43), (.31, .16, .18)),
        ):
            make_block(self.crystal, name, pos, size, color).set_light_off()
        self.animate(0)

    def set_active(self, active):
        if active:
            self.root.hide()
        else:
            self.root.show()


class Mechanisms:
    def __init__(self, parent, platforms, config):
        self.platforms = platforms
        self.bridges = {item["id"]: platforms[item["platform"]]
                        for item in config.get("bridges", ())}
        self.bridge_requirements = {item["id"]: frozenset(item.get("requires", ()))
                                    for item in config.get("bridges", ())}
        self.plates = tuple(Plate(platforms, **item) for item in config.get("plates", ()))
        self.doors = tuple(Door(parent, **item) for item in config.get("doors", ()))
        self.spikes = tuple(Spikes(parent, **item) for item in config.get("spikes", ()))
        self.launchers = tuple(Launcher(parent, **item)
                               for item in config.get("launchers", ()))
        self.levers = tuple(Lever(platforms, **item) for item in config.get("levers", ()))
        self.controls = (*self.plates, *self.levers)
        self.controlled = {target for control in self.controls for target in control.targets}
        self.conveyors = {platforms[item["platform"]]: Conveyor(platforms, **item)
                          for item in config.get("conveyors", ())}
        self.presses = tuple(Press(parent, **item) for item in config.get("presses", ()))
        self.barriers = tuple(Barrier(parent, **item) for item in config.get("barriers", ()))
        self.winds = tuple(WindZone(parent, **item) for item in config.get("winds", ()))
        self.icicles = tuple(Icicle(parent, **item) for item in config.get("icicles", ()))
        self.rocks = tuple(Icicle(parent, rock=True, **item) for item in config.get("rocks", ()))
        self.geysers = tuple(Geyser(parent, **item) for item in config.get("geysers", ()))
        self.heated = tuple(HeatedDeck(platforms[item["platform"]],
                                      **{key: value for key, value in item.items()
                                         if key != "platform"})
                            for item in config.get("heated", ()))
        self.sections = tuple(EscapeSection(parent, platforms, **item)
                              for item in config.get("sections", ()))
        self.cycles = (*self.presses, *self.barriers)
        self.drives = {item["id"]: (platforms[item["platform"]],
                                    frozenset(item.get("requires", ())))
                       for item in config.get("drives", ())}
        self.walls = tuple(Box.centered(center, size)
                           for center, size in config.get("walls", ()))
        for center, size in config.get("walls", ()):
            wall = parent.attach_new_node("wall-occluder")
            wall.set_tag("camera-fade", "")
            make_block(wall, "stone-wall", center, size, STONE)
            top = (center[0], center[1], center[2] + size[2] / 2)
            make_block(wall, "wall-cap", top, (size[0], size[1], .10), EDGE)
            along_x = size[0] > size[1]
            for side in (-1, 1):
                dx, dy = ((side * size[0] * .38, 0) if along_x
                          else (0, side * size[1] * .38))
                make_block(wall, "wall-buttress",
                           (center[0] + dx, center[1] + dy, center[2] - .12),
                           (.32, .32, size[2] * .87), EDGE)
        self.hints = {platforms[index]: message
                      for index, message in config.get("hints", ())}
        self.reset()

    @property
    def solids(self):
        return self.walls + tuple(door.bounds for door in self.doors)

    def reset(self):
        self.clock = 0.0
        self.section = 0
        self.shown_hints = set()
        for item in (*self.bridges.values(), *self.controls, *self.doors, *self.spikes,
                     *self.launchers, *self.conveyors.values(), *self.cycles,
                     *self.winds, *self.icicles, *self.rocks, *self.geysers,
                     *self.heated, *self.sections):
            item.reset()
        for trap in self.cycles:
            if trap.id in self.controlled:
                trap.advance(0.0, False)
        for lift, _ in self.drives.values():
            lift.reset()

    def nearby_lever(self, support, x, y):
        return next((lever for lever in self.levers if lever.in_range(support, x, y)), None)

    def advance(self, dt, body, keys, on_warning=None, support=None):
        self.clock += dt
        power = {}
        for plate in self.plates:
            plate.update(dt)
        for control in self.controls:
            if control.active:
                timed = isinstance(control, Plate) and not control.latched
                duration = control.remaining if timed else float("inf")
                for target in control.targets:
                    power[target] = max(power.get(target, 0.0), duration)
        for door in self.doors:
            powered = (door.id not in self.controlled or door.id in power)
            door.update(dt, powered and door.requires <= keys, body)
        for key, bridge in self.bridges.items():
            duration = power.get(key, 0.0) if key in self.controlled else float("inf")
            if not self.bridge_requirements[key] <= keys:
                duration = 0.0
            bridge.update(duration, self.clock, body)
        for conveyor in self.conveyors.values():
            conveyor.advance(dt, conveyor.id in power)
        for key, (lift, requires) in self.drives.items():
            lift.enabled = requires <= keys and (key not in self.controlled or key in power)
        for trap in self.cycles:
            old = trap.state
            trap.advance(dt, trap.id not in self.controlled or trap.id in power)
            if on_warning is not None and old != "warning" and trap.state == "warning":
                on_warning(trap.center)
        for trap in self.spikes:
            trap.update(self.clock)
        for weather in (*self.winds, *self.icicles, *self.rocks, *self.geysers):
            old = weather.state
            weather.update(self.clock)
            if on_warning is not None and old != "warning" and weather.state == "warning":
                on_warning(weather.center)
        if self.sections:
            self.sections[self.section].advance(dt, support, power, on_warning)
        if self.launchers:
            boxes = self.solids + tuple(platform.bounds for platform in self.platforms
                                        if platform.bounds is not None)
            for launcher in self.launchers:
                launcher.update(dt, boxes)

    def hit(self, body):
        return next((trap for trap in (*self.spikes, *self.launchers, *self.cycles,
                                      *self.icicles, *self.rocks, *self.geysers,
                                      *self.heated, *(s.lava for s in self.sections
                                                      if s.lava is not None))
                     if trap.hits(body)), None)

    def restore_section(self):
        if self.sections:
            section = self.sections[self.section]
            section.reset()
            for control in self.controls:
                if section.trigger in control.targets:
                    control.reset()
        for deck in self.heated:
            if deck.section == self.section:
                deck.reset()

    def wind_at(self, body, grounded):
        x = y = 0.0
        for wind in self.winds:
            dx, dy = wind.force(body, grounded)
            x += dx
            y += dy
        return x, y

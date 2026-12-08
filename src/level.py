"""Трасса, игровые объекты и низкополигональное окружение."""

from panda3d.core import NodePath, Vec3

from src.campaign import Biome, Course
from src.collectibles import Coin
from src.environment import (Environment, FACTORY_PALETTE, FIRE_PALETTE,
                             RUINS_PALETTE, WINTER_PALETTE)
from src.factory import ControlledLift, OrbitalPlatform, decorate_factory
from src.geometry import make_block, make_mesh
from src.lighting import SHADOW_MASK
from src.markers import Checkpoint, FinishGate, GoalBeacon, ReturnPortal
from src.mechanisms import Bridge, Key, Mechanisms
from src.obstacles import Pendulum, RotatingBeam
from src.pads import ActionPad, PadKind
from src.physics import Box, Traction
from src.platforms import TRIM, FallingPlatform, MovingPlatform
from src.platforms import Platform
from src.ruins import build_tower, decorate_ruins
from src.winter import ICE, SNOW, decorate_winter
from src.volcano import Ash, STONE, decorate_deck


class Level:
    def __init__(self, parent: NodePath, course: Course, biome: Biome) -> None:
        self.course = course
        self.root = parent.attach_new_node("level")
        self.ruins = biome.style.get("terrain") == "ruins"
        self.factory = biome.style.get("terrain") == "factory"
        self.winter = biome.style.get("terrain") == "winter"
        self.fire = biome.style.get("terrain") == "fire"
        self.scheduled = {index for section in course.mechanisms.get("sections", ())
                          for index in section.get("collapse", ())}
        self.orbits = course.mechanisms.get("orbits", ())
        self.orbital_decks = {
            index: (orbit, orbit.get("phase", 0) + slot * 360 / len(orbit["platforms"]))
            for orbit in self.orbits for slot, index in enumerate(orbit["platforms"])
        }
        self.driven = {item["platform"] for item in course.mechanisms.get("drives", ())}
        self.bridges = {item["platform"]: item for item in
                        course.mechanisms.get("bridges", ())}
        self.platforms = tuple(
            self._build_platform(index, x, y, width, length, top)
            for index, (x, y, width, length, top) in enumerate(course.platforms)
        )
        for index, surface in course.surfaces.items():
            platform = self.platforms[index]
            platform.traction = Traction(*surface)
            if index not in course.fragile:
                platform.deck.set_color(*(ICE if surface[0] == "ice" else SNOW))
        self.dynamic_platforms = tuple(
            platform for platform in self.platforms
            if isinstance(platform, (MovingPlatform, FallingPlatform, OrbitalPlatform))
        )
        self.contact_falling = {deck for index, deck in enumerate(self.platforms)
                                if isinstance(deck, FallingPlatform)
                                and index not in self.scheduled}
        for platform in self.dynamic_platforms:
            platform.root.set_tag("occlusion-motion", "")
        self.start = self.platforms[course.spawn["platform"]]
        self.spawn = self.position(course.spawn["platform"], course.spawn["offset"])
        self.checkpoints = tuple(
            Checkpoint(self.platforms[item] if isinstance(item, int)
                       else self.platforms[item[0]],
                       (0, -.65) if isinstance(item, int) else item[1:])
            for item in course.checkpoints
        )
        finish = course.finish
        self.finish = FinishGate(self.platforms[finish["platform"]],
                                 finish["offset"], finish.get("heading", 0))
        self.required = frozenset(finish.get("requires", ()))
        self.finish.set_unlocked(not self.required)
        self.beams = tuple(RotatingBeam(self.platforms[index], *options)
                           for index, *options in course.beams)
        self.pendulums = tuple(Pendulum(self.platforms[index], *options)
                               for index, *options in course.pendulums)
        self.hazards = (*self.beams, *self.pendulums)
        self.pads = {self.platforms[index]: ActionPad(self.platforms[index],
                                                    PadKind[kind.upper()])
                     for index, kind in course.pads.items()}
        self.coins = tuple(
            Coin(self.platforms[index], (x, y, z), number)
            for number, (index, x, y, z) in enumerate(course.coins)
        )
        self.goals = tuple(
            marker(self.platforms[index], key, name, x, y, *options)
            for marker, rows in ((GoalBeacon, course.goals), (Key, course.keys))
            for key, name, index, x, y, *options in rows
        )
        self.key_ids = frozenset(row[0] for row in course.keys)
        self.mechanisms = (Mechanisms(self.root, self.platforms, course.mechanisms)
                           if course.mechanisms else None)
        self.returns = tuple(
            ReturnPortal(self.platforms[index], x, y, goal, self.platforms[target],
                         self.position(target, (dx, dy)))
            for index, x, y, target, dx, dy, goal in course.returns
        )
        self.coin_time = 0.0
        if course.layout == "linear":
            self._mark_start()
        else:
            for index, target in course.links:
                self._mark_direction(self.platforms[index], self.platforms[target])
        self.environment = Environment(self.root, self.platforms, biome.style,
                                       course.layout)
        if self.ruins:
            decorate_ruins(self.platforms, self.bridges, course.moving)
        if self.factory:
            decorate_factory(self.platforms, set(self.bridges) | self.orbital_decks.keys(),
                             self.root, self.orbits, course.tower)
        elif course.tower:
            build_tower(self.root, *course.tower)
        if self.winter:
            landmarks = {course.spawn["platform"], course.finish["platform"],
                         *(point if isinstance(point, int) else point[0]
                           for point in course.checkpoints)}
            for index in landmarks:
                decorate_winter(self.platforms[index], index)
        self.ash = Ash(self.root, self.platforms) if self.fire else None
        if self.fire:
            for index, deck in enumerate(self.platforms):
                moving = isinstance(deck, (MovingPlatform, OrbitalPlatform))
                if not moving and not isinstance(deck, FallingPlatform):
                    deck.deck.set_color(*STONE)
                decorate_deck(deck, index, moving)

    def close(self) -> None:
        if self.mechanisms is not None:
            self.mechanisms.reset()
        self.root.remove_node()

    def position(self, index, offset) -> tuple[float, float, float]:
        x, y, z = self.platforms[index].origin
        return x + offset[0], y + offset[1], z

    @staticmethod
    def _mark_direction(platform, destination):
        dx, dy = (b - a for a, b in zip(platform.origin[:2], destination.origin[:2]))
        direction = Vec3(dx, dy, 0)
        if not direction.normalize():
            return
        side = Vec3(-direction.y, direction.x, 0)
        x, y = platform.size
        reach = min(x / (2 * max(abs(direction.x), .001)),
                    y / (2 * max(abs(direction.y), .001))) - .47
        tip = direction * .32
        back = -direction * .19
        vertices = (tip, back + side * .24, back - side * .24)
        pos = (direction.x * reach, direction.y * reach, .028)
        arrow = make_mesh(platform.root, "route-arrow", pos, vertices,
                          ((0, 1, 2),), (.93, .95, .63, 1))
        arrow.set_two_sided(True)
        arrow.set_light_off()
        arrow.hide(SHADOW_MASK)

    def update(self, dt: float, player_bounds: Box, on_drop=None) -> None:
        for platform in self.dynamic_platforms:
            warning = (on_drop is not None
                       and isinstance(platform, FallingPlatform)
                       and platform.state == "warning")
            platform.update(dt, player_bounds)
            if warning and platform.state == "falling":
                on_drop(platform)
        for hazard in self.hazards:
            hazard.update(dt)

    def hits_hazard(self, body: Box) -> bool:
        return self.hit_hazard(body) is not None

    def hit_hazard(self, body: Box):
        hazard = next((hazard for hazard in self.hazards if hazard.hits(body)), None)
        if hazard is None and self.mechanisms is not None:
            return self.mechanisms.hit(body)
        return hazard

    def animate_coins(self, dt: float) -> None:
        self.coin_time += dt
        for coin in self.coins:
            coin.animate(self.coin_time)

    def animate_details(self, dt: float) -> None:
        if self.ash is not None:
            self.ash.animate(self.coin_time)
        if self.mechanisms is not None:
            for wind in self.mechanisms.winds:
                wind.animate(self.mechanisms.clock)
        for platform in self.dynamic_platforms:
            platform.animate()
        for pad in self.pads.values():
            pad.animate(dt, self.coin_time)
        for checkpoint in self.checkpoints:
            checkpoint.animate(dt, self.coin_time)
        self.finish.animate(self.coin_time)
        for beacon in self.goals:
            beacon.animate(self.coin_time)

    def collect_coins(self, body: Box, on_pickup=None) -> int:
        count = 0
        for coin in self.coins:
            if coin.collect(body, self.root):
                count += 1
                if on_pickup is not None:
                    on_pickup(coin.node.get_pos(self.root))
        return count

    def reset(self) -> None:
        self.coin_time = 0.0
        if self.mechanisms is not None:
            self.mechanisms.reset()
        for coin in self.coins:
            coin.reset()
        for platform in self.dynamic_platforms:
            platform.reset()
        for hazard in self.hazards:
            hazard.reset()
        for checkpoint in self.checkpoints:
            checkpoint.set_active(False)
        for pad in self.pads.values():
            pad.reset()
        for beacon in self.goals:
            beacon.set_active(False)
        for portal in self.returns:
            portal.show(False)
        self.finish.set_unlocked(not self.required)
        self.finish.animate(0)
        self.environment.reset_motion()

    def _build_platform(
        self, index: int, x: float, y: float, width: float, length: float,
        top: float,
    ) -> Platform:
        position, size = (x, y, top), (width, length)
        palette = FACTORY_PALETTE if self.factory else RUINS_PALETTE if self.ruins else None
        style = {"palette": FIRE_PALETTE if self.fire else
                 WINTER_PALETTE if self.winter else palette,
                 "plants": not (self.factory or self.winter or self.fire)}
        if index in self.scheduled:
            return FallingPlatform(self.root, index, position, size, break_after=.72,
                                   recovery=float("inf"), **style)
        if index in self.course.fragile:
            warning, recovery = self.course.fragile[index]
            return FallingPlatform(self.root, index, position, size, ice=True,
                                   break_after=warning, recovery=recovery, **style)
        if index in self.bridges:
            return Bridge(self.root, index, position, size,
                          warning=self.bridges[index].get("warning", .9),
                          **style)
        if index in self.course.moving:
            builder = ControlledLift if index in self.driven else MovingPlatform
            return builder(
                self.root, index, position, size,
                self.course.moving[index], **style,
            )
        if index in self.orbital_decks:
            orbit, phase = self.orbital_decks[index]
            return OrbitalPlatform(self.root, index, position, size, orbit, phase, **style)
        if index in self.course.falling:
            return FallingPlatform(self.root, index, position, size, **style)
        return Platform(self.root, index, position, size, **style)

    def _mark_start(self) -> None:
        for x in (-0.42, 0.0, 0.42):
            mark = make_block(
                self.root, "start-mark", (x, 1.86, 0),
                (0.24, 0.60, 0.014), TRIM,
            )
            mark.hide(SHADOW_MASK)


"""Парящие площадки и их перемещение между подшагами физики."""

from math import cos, pi, sin, tau
from random import Random

from panda3d.core import LineSegs, NodePath, Vec3

from src import settings
from src.environment import grass_surface, island_foundation, platform_details
from src.environment import route_palette
from src.geometry import MATTE, make_block, make_mesh
from src.lighting import SHADOW_MASK
from src.winter import DEEP_ICE, WARNING as ICE_WARNING
from src.physics import Box


DECK = (0.32, 0.72, 0.63, 1.0)
ROCK = (0.37, 0.44, 0.53, 1.0)
TRIM = (0.76, 0.81, 0.59, 1.0)
BLUE = (0.25, 0.53, 0.83, 1.0)
AMBER = (0.86, 0.56, 0.24, 1.0)
WARNING = (0.99, 0.34, 0.16, 1.0)
DECK_DEPTH = 0.42


class Platform:
    motion_axis = 0
    traction = None

    def __init__(
        self, parent: NodePath, index: int,
        origin: tuple[float, float, float], size: tuple[float, float],
        color: tuple[float, float, float, float] = DECK,
        *, palette=None, plants=True,
    ) -> None:
        self.origin = origin
        self.size = size
        self.root = parent.attach_new_node(f"platform-{index}")
        self.root.set_pos(*origin)
        width, length = size
        stone_deck = palette is not None
        palette = palette or route_palette(index)
        rng = Random(settings.SCENERY_SEED + index * 149)
        natural = color == DECK
        self.shell = self.root.attach_new_node("platform-shell")
        self.shell.set_tag("camera-fade", str(index))
        self.deck = make_block(
            self.shell, "deck", (0, 0, -DECK_DEPTH / 2),
            (width, length, DECK_DEPTH),
            (palette.stone if stone_deck else palette.grass) if natural else color,
        )
        self.deck.set_material(MATTE)
        foundation = self.shell.attach_new_node("island-base")
        island_foundation(foundation, width, length, palette, rng)
        if natural and not stone_deck:
            grass_surface(foundation, width, length, palette.grass, rng).hide(
                SHADOW_MASK,
            )
        self._mark_edges(foundation, width, length, natural)
        # Основание объединено в пределах острова и исчезает вместе с настилом.
        foundation.flatten_strong()
        self.vegetation = (platform_details(
            self.root, size, palette, rng, rich=index < 7 or index >= 33,
        ) if plants and (not stone_deck or min(size) >= 4) else None)

        self.home_bounds = Box(
            (-width / 2, -length / 2, -DECK_DEPTH),
            (width / 2, length / 2, 0.0),
        ).translated(origin)
        self.bounds: Box | None = self.home_bounds
        self.previous_bounds = self.bounds
        self.offset = 0.0
        self.delta = 0.0

    @staticmethod
    def _mark_edges(root, width, length, natural):
        light_trim = (
            (0.73, 0.80, 0.55, 1.0) if natural else (0.85, 0.88, 0.72, 1.0)
        )
        for side in (-1, 1):
            x = side * (width / 2 - .095)
            stripe = make_block(
                root, "edge-inlay", (x, 0, 0.006),
                (0.043, length - 0.30, 0.015), light_trim,
            )
            stripe.hide(SHADOW_MASK)
            for end in (-1, 1):
                make_block(root, "corner-cap", (x, end * (length / 2 - .19),
                                                -0.02),
                           (0.18, 0.33, 0.09), light_trim, top_scale=.77)

    def _move_to(self, offset: float) -> None:
        self.previous_bounds = self.bounds
        self.delta = offset - self.offset
        self.offset = offset
        displacement = [0.0, 0.0, 0.0]
        displacement[self.motion_axis] = offset
        self.bounds = self.home_bounds.translated(displacement)
        self.root.set_pos(*(a + b for a, b in zip(self.origin, displacement)))

    @property
    def displacement(self):
        return ((self.motion_axis, self.delta),) if self.delta else ()

    def reset(self) -> None:
        self.offset = self.delta = 0.0
        self.bounds = self.previous_bounds = self.home_bounds
        self.root.set_pos(*self.origin)
        self.root.show()


class MovingPlatform(Platform):
    def __init__(self, parent, index, origin, size, motion, **style) -> None:
        super().__init__(parent, index, origin, size, BLUE, **style)
        axis, amplitude, period, *dock = motion
        self.motion_axis, self.amplitude, self.period = axis, amplitude, period
        self.dwell, self.direction = dock[:2] or (0, 1)
        self.phase = dock[2] % period if len(dock) > 2 else 0.0
        self.elapsed = self.phase
        self.markers = self.root.attach_new_node("motion-arrows")
        self.markers.set_light_off()
        self.markers.hide(SHADOW_MASK)
        for side in (-1, 1):
            self._make_arrow(side)
        self.markers.flatten_strong()
        if self.dwell:
            self._make_guide(parent)
        self._place_at_phase()

    def _place_at_phase(self):
        if self.phase:
            self._move_to(self.offset_at(self.phase))
            self.previous_bounds = self.bounds
            self.delta = 0.0

    def _make_guide(self, parent):
        rail = LineSegs("dock-guide")
        rail.set_thickness(2)
        rail.set_color(.38, .78, .91, 1)
        for segment in range(10):
            point = [self.size[0] * .58, 0, -.55]
            start = -self.amplitude + segment * self.amplitude / 5
            point[self.motion_axis] += start
            rail.move_to(*point)
            point[self.motion_axis] += self.amplitude * .12
            rail.draw_to(*point)
        guide = parent.attach_new_node(rail.create())
        guide.set_pos(*self.origin)
        guide.set_light_off()
        guide.hide(SHADOW_MASK)

    def _make_arrow(self, side):
        color = (.66, .90, .98, 1)
        width, length = self.size
        points = ((-.23, -.15), (.23, -.15), (0, .22))
        if self.motion_axis == 2:
            pos = (side * width * .32, -length / 2 - .008, -.21)
            vertices = [Vec3(a * .8, 0, b * .6) for a, b in points]
        else:
            x, y = ((side * width * .27, 0) if self.motion_axis == 0
                    else (0, side * length * .31))
            pos = (x, y, .017)
            coordinates = [(b * side, -a) if self.motion_axis == 0
                           else (a, b * side) for a, b in points]
            vertices = [Vec3(a, b, 0) for a, b in coordinates]
        mesh = make_mesh(self.markers, "movement-mark", pos, vertices,
                         [(0, 1, 2)], color)
        mesh.set_two_sided(True)

    def update(self, dt: float, _player_bounds: Box) -> None:
        self.elapsed = (self.elapsed + dt) % self.period
        self._move_to(self.offset_at(self.elapsed))

    def offset_at(self, elapsed: float) -> float:
        if not self.dwell:
            return self.amplitude * sin(tau * elapsed / self.period)
        # Косинус подходит к обоим причалам с нулевой скоростью.
        leg = (elapsed / self.period + .25) % 1 * 2
        travel = (leg % 1 - self.dwell) / (1 - 2 * self.dwell)
        travel = max(0.0, min(1.0, travel))
        direction = self.direction if leg >= 1 else -self.direction
        return direction * self.amplitude * cos(pi * travel)

    def animate(self):
        alpha = .60 + .35 * abs(sin(tau * self.elapsed / self.period))
        self.markers.set_color_scale(alpha, alpha, alpha, 1)

    def reset(self) -> None:
        super().reset()
        self.elapsed = self.phase
        self._place_at_phase()


class FallingPlatform(Platform):
    motion_axis = 2

    def __init__(self, parent, index, origin, size, *, break_after=settings.FALL_WARNING,
                 recovery=settings.PLATFORM_RECOVERY, ice=False, **style) -> None:
        self.break_after, self.recovery, self.ice = break_after, recovery, ice
        self.ready_color = (.44, .72, .85, 1) if ice else AMBER
        super().__init__(parent, index, origin, size, self.ready_color, **style)
        self.state = "ready"
        self.elapsed = 0.0
        self.cracks = self._mark_cracks()
        if ice:
            self.cracks.hide()

    def _mark_cracks(self):
        width, length = self.size
        cracks = LineSegs("fractured-tiles")
        cracks.set_thickness(1.7)
        cracks.set_color(*(DEEP_ICE if self.ice else (.34, .19, .13, 1)))
        for x in (-width * .20, width * .18):
            cracks.move_to(x, -length * .40, .012)
            for dx, y in ((.09, -.24), (-.13, -.09), (.13, .12),
                          (.03, .27), (-.09, .40)):
                cracks.draw_to(x + dx, y * length, .012)
                if y in (-.09, .12):
                    cracks.draw_to(x + dx - .38, (y + .09) * length, .012)
                    cracks.move_to(x + dx, y * length, .012)
        node = self.root.attach_new_node(cracks.create())
        node.set_light_off()
        return node

    def animate(self):
        glow = 1.0
        if self.state == "warning":
            glow += .85 * abs(sin(self.elapsed * tau * 3))
        if self.ice:
            strong = self.state != "warning" or self.elapsed >= self.break_after * .5
            self.cracks.set_color(*(ICE_WARNING if strong else DEEP_ICE))
            return
        self.cracks.set_color_scale(glow, glow * .89, glow * .67, 1)

    def arm(self) -> bool:
        if self.state == "ready":
            self.state = "warning"
            self.deck.set_color(*(self.ready_color if self.ice else WARNING))
            self.cracks.show()
            return True
        return False

    def update(self, dt: float, player_bounds: Box) -> None:
        self.delta = 0.0
        if self.state == "ready":
            return
        self.elapsed += dt
        if self.state == "warning":
            pulse = int(self.elapsed * 8) % 2 == 0
            strong = not self.ice or self.elapsed >= self.break_after * .5
            warning_color = ICE_WARNING if self.ice else WARNING
            self.deck.set_color(*(warning_color if pulse and strong else self.ready_color))
            if self.elapsed >= self.break_after:
                self.state = "falling"
                self.elapsed -= self.break_after
                self.deck.set_color(*warning_color)
        elif self.state == "falling":
            distance = settings.FALL_ACCELERATION * self.elapsed ** 2 / 2
            if distance < settings.FALL_DISTANCE:
                self._move_to(-distance)
            else:
                self.root.hide()
                self.bounds = None
                self.state = "hidden"
                self.elapsed = 0.0
        elif self.elapsed >= self.recovery:
            # Не восстанавливаем настил внутри пролетающего персонажа.
            if not self.home_bounds.overlaps(player_bounds):
                self.reset()

    def reset(self) -> None:
        super().reset()
        self.deck.set_color(*self.ready_color)
        if self.ice:
            self.cracks.hide()
        self.state = "ready"
        self.elapsed = 0.0

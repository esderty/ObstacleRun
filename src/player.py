"""Управление персонажем, прыжок и процедурная модель."""

from math import atan2, degrees, hypot

from panda3d.core import NodePath, Point3

from src import settings
from src.character import Traveller
from src.pads import ActionPad, PadKind
from src.physics import PLAYER_BOUNDS, Box, move_on_axis
from src.platforms import Platform


class Player:
    def __init__(self, parent: NodePath, start: Platform) -> None:
        self.root = parent.attach_new_node("player")
        self.traveller = Traveller(self.root)
        self.respawn(settings.SPAWN_POSITION, start)

    @property
    def position(self) -> Point3:
        return self.root.get_pos()

    @property
    def bounds(self) -> Box:
        return PLAYER_BOUNDS.translated(self._position)

    @property
    def grounded(self) -> bool:
        return self.support is not None

    def respawn(
        self, position: tuple[float, float, float], support: Platform,
    ) -> None:
        self._position = list(position)
        self.vertical_speed = 0.0
        self.support: Platform | None = support
        self.boost_remaining = 0.0
        self._pad_contact: ActionPad | None = None
        self.heading = 0.0
        self._visual_distance = 0.0
        self._landed = False
        self.jumped = False
        self.traveller.reset()
        self.root.set_pos(*self._position)

    def step(
        self, dt: float, movement: tuple[float, float], jump: bool,
        platforms: tuple[Platform, ...],
        solids: tuple[Box, ...] = (),
        ground_velocity: tuple[float, float] = (0.0, 0.0),
    ) -> bool:
        """Выполняет физический подшаг и сообщает о зажатии настилом."""
        self.jumped = False
        colliders = tuple(p.bounds for p in platforms if p.bounds is not None) + solids
        if self.support is not None and self.support.bounds is None:
            self.support = None
        was_grounded = self.grounded
        for platform in platforms:
            shifts = platform.displacement
            if shifts and self._follow_platform(platform, colliders, shifts):
                return True

        if self.grounded and not jump:
            for axis, velocity in enumerate(ground_velocity):
                if velocity:
                    move_on_axis(self._position, axis, velocity * dt, colliders)

        dx, dy = movement
        length = hypot(dx, dy)
        x_before, y_before, _ = self._position
        if length:
            boosted_time = min(dt, self.boost_remaining)
            travel_time = dt + boosted_time * (settings.BOOST_FACTOR - 1.0)
            distance = settings.MOVE_SPEED * travel_time / length
            move_on_axis(self._position, 0, dx * distance, colliders)
            move_on_axis(self._position, 1, dy * distance, colliders)
        self.boost_remaining = max(0.0, self.boost_remaining - dt)

        if jump and self.grounded:
            self.vertical_speed = settings.JUMP_SPEED
            self.jumped = True
        self.vertical_speed -= settings.GRAVITY * dt
        contact = move_on_axis(
            self._position, 2, self.vertical_speed * dt, colliders,
        )
        self.support = None
        if contact is not None:
            if self.vertical_speed < 0:
                self.support = next(
                    (p for p in platforms if p.bounds is contact), None,
                )
            self.vertical_speed = 0.0

        self.root.set_pos(*self._position)
        move_x = self._position[0] - x_before
        move_y = self._position[1] - y_before
        moved = hypot(move_x, move_y)
        if moved > 1e-6:
            self.heading = degrees(atan2(-move_x, move_y))
        if was_grounded and self.grounded:
            self._visual_distance += moved
        self._landed |= not was_grounded and self.grounded
        return False

    def apply_pad(self, pad: ActionPad | None) -> bool:
        if pad is self._pad_contact:
            return False
        self._pad_contact = pad
        if pad is None:
            return False
        if pad.kind is PadKind.SPRING:
            self.vertical_speed = settings.SPRING_SPEED
            self.support = None
        else:
            self.boost_remaining = settings.BOOST_DURATION
        return True

    def _follow_platform(
        self, platform: Platform, colliders: tuple[Box, ...], shifts,
    ) -> bool:
        previous, current = platform.previous_bounds, platform.bounds
        if previous is None or current is None:
            return False
        others = tuple(box for box in colliders if box is not current)
        for index, (axis, shift) in enumerate(shifts):
            # Для орбиты проверяем обе грани последовательно за один подшаг.
            offset = [0.0, 0.0, 0.0]
            offset[axis] = shift
            moved = current if index == len(shifts) - 1 else previous.translated(offset)
            if platform is not self.support:
                relative = self._position.copy()
                if move_on_axis(relative, axis, -shift, (previous,)) is None:
                    previous = moved
                    continue
                shift += relative[axis] - self._position[axis]
            move_on_axis(self._position, axis, shift, others)
            if self.bounds.overlaps(moved, tolerance=1e-8):
                return True
            previous = moved
        return False

    def animate(self, dt: float, *, win: bool = False) -> tuple[float, bool]:
        moved, landed = self._visual_distance, self._landed
        self.traveller.update(dt, moved, self.grounded, self.vertical_speed,
                              landed, self.heading, win=win)
        self._visual_distance = 0.0
        self._landed = False
        return moved, landed

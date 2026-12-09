"""Управление персонажем, прыжок и процедурная модель."""

from math import atan2, degrees, exp, hypot

from panda3d.core import NodePath, Point3

from src import settings
from src.character import Character
from src.pads import ActionPad, PadKind
from src.physics import PLAYER_BOUNDS, Box, approach_velocity, move_on_axis
from src.platforms import Platform


class Player:
    def __init__(self, parent: NodePath, start: Platform) -> None:
        self.root = parent.attach_new_node("player")
        self.character = Character.TRAVELLER
        self.traveller = self.character.create_model(self.root)
        self.respawn(settings.SPAWN_POSITION, start)

    def set_character(self, character: Character) -> None:
        if character is self.character:
            return
        model = character.create_model(self.root)
        model.root.set_h(self.traveller.root.get_h())
        self.traveller.root.remove_node()
        self.traveller = model
        self.character = character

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
        self.horizontal_velocity = (0.0, 0.0)
        self.wind_velocity = (0.0, 0.0)
        self.icy_flight = False
        self.traveller.reset()
        self.root.set_pos(*self._position)

    def step(
        self, dt: float, movement: tuple[float, float], jump: bool,
        platforms: tuple[Platform, ...],
        solids: tuple[Box, ...] = (),
        ground_velocity: tuple[float, float] = (0.0, 0.0),
        wind: tuple[float, float] = (0.0, 0.0),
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

        x_before, y_before, _ = self._position
        velocity = self._traction_velocity(dt, movement, jump)
        for axis, speed in enumerate(velocity):
            move_on_axis(self._position, axis, speed * dt, colliders)
        self.horizontal_velocity = ((self._position[0] - x_before) / dt,
                                    (self._position[1] - y_before) / dt)
        move_x = self._position[0] - x_before
        move_y = self._position[1] - y_before
        if any(wind) or any(self.wind_velocity):
            self._apply_wind(dt, wind, colliders)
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
        moved = hypot(move_x, move_y)
        if moved > 1e-6:
            self.heading = degrees(atan2(-move_x, move_y))
        if was_grounded and self.grounded:
            self._visual_distance += moved
        self._landed |= not was_grounded and self.grounded
        return False

    def _traction_velocity(self, dt, movement, jump):
        length = hypot(*movement)
        boost = min(dt, self.boost_remaining) / dt * (settings.BOOST_FACTOR - 1.0)
        running = self.grounded and not jump
        speed = (settings.MOVE_SPEED if running else settings.AIR_MOVE_SPEED) * (1 + boost)
        direction = tuple(value / length for value in movement) if length else (0., 0.)
        surface = self.support.traction if self.grounded else None
        if self.grounded:
            self.icy_flight = surface is not None and surface.kind == "ice"
        if running and surface is not None:
            target = tuple(value * speed * surface.speed for value in direction)
            rate = surface.acceleration if length else surface.braking
            return approach_velocity(self.horizontal_velocity, target,
                                     rate * settings.RUN_SPEED_SCALE * dt)
        target = tuple(value * speed for value in direction)
        if self.icy_flight:
            velocity = self.horizontal_velocity
            magnitude = hypot(*velocity)
            # В воздухе сохраняем прежний коридор скоростей и инерцию льда.
            if self.grounded:
                ratio = 1 / settings.RUN_SPEED_SCALE
                velocity = (velocity[0] * ratio, velocity[1] * ratio)
            elif magnitude > speed:
                ratio = speed / magnitude
                velocity = (velocity[0] * ratio, velocity[1] * ratio)
            return approach_velocity(velocity, target,
                                     settings.ICE_AIR_ACCELERATION * dt)
        return target

    def _apply_wind(self, dt, acceleration, colliders):
        drag = settings.WIND_DRAG if any(acceleration) else settings.WIND_RELEASE_DRAG
        decay = exp(-dt * drag)
        drift = [v * decay + a * (1 - decay) / drag
                 for v, a in zip(self.wind_velocity, acceleration)]
        factor = min(1.0, settings.WIND_SPEED_LIMIT / max(hypot(*drift), 1e-8))
        for axis, value in enumerate(drift):
            drift[axis] = value * factor if abs(value * factor) > .001 else 0.0
            if move_on_axis(self._position, axis, drift[axis] * dt, colliders):
                drift[axis] = 0.0
        self.wind_velocity = tuple(drift)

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
        others = None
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
            if others is None:
                others = tuple(box for box in colliders if box is not current)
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

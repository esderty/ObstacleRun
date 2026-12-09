"""Проверки столкновений игрока, настилов и опасных объектов."""

from dataclasses import dataclass
from math import hypot

from src import settings


@dataclass(frozen=True)
class Traction:
    kind: str
    speed: float
    acceleration: float
    braking: float


def approach_velocity(current, target, step):
    dx, dy = target[0] - current[0], target[1] - current[1]
    distance = hypot(dx, dy)
    if distance <= step:
        return target
    return current[0] + dx * step / distance, current[1] + dy * step / distance


@dataclass(frozen=True)
class Box:
    minimum: tuple[float, float, float]
    maximum: tuple[float, float, float]

    @classmethod
    def centered(cls, center, size):
        return cls(tuple(p - s / 2 for p, s in zip(center, size)),
                   tuple(p + s / 2 for p, s in zip(center, size)))

    def translated(self, offset: list[float] | tuple[float, ...]) -> "Box":
        return Box(
            tuple(edge + shift for edge, shift in zip(self.minimum, offset)),
            tuple(edge + shift for edge, shift in zip(self.maximum, offset)),
        )

    def overlaps(self, other: "Box", tolerance: float = 0.0) -> bool:
        return all(
            self.maximum[axis] > other.minimum[axis] + tolerance
            and self.minimum[axis] < other.maximum[axis] - tolerance
            for axis in range(3)
        )

    def segment_entry(self, start, delta, padding=0.0) -> float | None:
        """Первая точка отрезка внутри коробки, в долях его длины."""
        first, last = 0.0, 1.0
        for p, step, low, high in zip(start, delta, self.minimum, self.maximum):
            low, high = low - padding, high + padding
            if abs(step) < 1e-8:
                if not low <= p <= high:
                    return None
                continue
            enter, leave = sorted(((low - p) / step, (high - p) / step))
            first, last = max(first, enter), min(last, leave)
            if first > last:
                return None
        return first


PLAYER_BOUNDS = Box(
    (-settings.PLAYER_RADIUS, -settings.PLAYER_RADIUS, 0.0),
    (settings.PLAYER_RADIUS, settings.PLAYER_RADIUS, settings.PLAYER_HEIGHT),
)


def move_on_axis(
    position: list[float],
    axis: int,
    distance: float,
    obstacles: tuple[Box, ...],
) -> Box | None:
    """Сдвигает игрока до ближайшей грани и возвращает её коллайдер."""
    if distance == 0:
        return None

    body_min = [p + edge for p, edge in zip(position, PLAYER_BOUNDS.minimum)]
    body_max = [p + edge for p, edge in zip(position, PLAYER_BOUNDS.maximum)]
    side, height = ((1, 2), (0, 2), (0, 1))[axis]
    tolerance = 1e-8
    allowed = distance
    hit = None
    forward = distance > 0

    for obstacle in obstacles:
        # Отбрасываем далёкие грани до проверки перекрытия на двух осях.
        if forward:
            gap = obstacle.minimum[axis] - body_max[axis]
            if not -tolerance <= gap <= allowed:
                continue
        else:
            gap = obstacle.maximum[axis] - body_min[axis]
            if not allowed <= gap <= tolerance:
                continue
        low, high = obstacle.minimum, obstacle.maximum
        if (body_max[side] <= low[side] + tolerance
                or body_min[side] >= high[side] - tolerance
                or body_max[height] <= low[height] + tolerance
                or body_min[height] >= high[height] - tolerance):
            continue
        allowed = max(0.0, gap) if forward else min(0.0, gap)
        hit = obstacle

    position[axis] += allowed
    return hit

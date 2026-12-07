"""Проверки столкновений игрока, настилов и опасных объектов."""

from dataclasses import dataclass

from src import settings


@dataclass(frozen=True)
class Box:
    minimum: tuple[float, float, float]
    maximum: tuple[float, float, float]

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
    other_axes = tuple(index for index in range(3) if index != axis)
    tolerance = 1e-8
    allowed = distance
    hit = None

    for obstacle in obstacles:
        if any(
            body_max[index] <= obstacle.minimum[index] + tolerance
            or body_min[index] >= obstacle.maximum[index] - tolerance
            for index in other_axes
        ):
            continue

        # Проверяем весь путь между кадрами, включая точное касание грани.
        if distance > 0:
            gap = obstacle.minimum[axis] - body_max[axis]
            if -tolerance <= gap <= allowed:
                allowed = max(0.0, gap)
                hit = obstacle
        else:
            gap = obstacle.maximum[axis] - body_min[axis]
            if allowed <= gap <= tolerance:
                allowed = min(0.0, gap)
                hit = obstacle

    position[axis] += allowed
    return hit

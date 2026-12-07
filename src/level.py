"""Трасса, игровые объекты и низкополигональное окружение."""

from panda3d.core import NodePath

from src import settings
from src.collectibles import Coin
from src.environment import Environment
from src.geometry import make_block
from src.lighting import SHADOW_MASK
from src.markers import Checkpoint, FinishGate
from src.obstacles import Pendulum, RotatingBeam
from src.pads import ActionPad, PadKind
from src.physics import Box
from src.platforms import TRIM, FallingPlatform, MovingPlatform
from src.platforms import Platform


# X, Y, ширина, длина и высота поверхности каждой площадки.
_SECTIONS = (
    (0.0, 0.0, 6.0, 6.0, 0.0),
    (0.4, 6.3, 4.4, 3.8, 0.28),
    (2.0, 11.3, 3.8, 3.4, 0.74),
    (-0.4, 16.3, 4.0, 3.5, 0.34),
    (-2.2, 21.5, 3.8, 3.9, 0.86),
    (0.0, 27.0, 5.6, 4.8, 1.08),
    (0.0, 37.0, 3.8, 3.5, 1.12),
    (0.0, 37.5, 6.4, 5.8, 1.35),
    (1.1, 43.0, 4.0, 3.5, 3.15),
    (1.0, 48.55, 5.4, 4.8, 5.10),
    (-0.2, 54.0, 3.9, 3.6, 1.62),
    (-1.0, 59.2, 3.7, 3.7, 1.89),
    (-0.8, 65.15, 5.4, 5.4, 1.80),
    (0.7, 70.90, 4.0, 3.6, 1.95),
    (0.7, 76.30, 5.6, 4.8, 2.15),
    (0.7, 82.00, 4.6, 4.4, 2.16),
    (0.6, 88.40, 4.6, 4.1, 4.55),
    (2.1, 94.00, 4.2, 4.0, 4.40),
    (1.3, 100.00, 6.6, 5.8, 4.48),
    (-0.1, 105.90, 4.4, 4.0, 4.38),
    (-1.0, 111.40, 4.6, 4.5, 4.37),
    (-0.8, 121.95, 5.4, 4.6, 4.43),
    (-2.0, 128.00, 4.0, 4.0, 4.85),
    (-1.5, 133.70, 4.0, 4.2, 4.60),
    (-0.75, 139.50, 5.6, 5.0, 4.50),
    (0.65, 145.60, 5.5, 5.4, 4.75),
    (1.5, 151.60, 4.2, 4.0, 4.92),
    (2.2, 157.50, 4.2, 4.2, 4.50),
    (2.2, 163.90, 4.3, 4.1, 6.95),
    (0.7, 171.75, 4.4, 4.2, 6.72),
    (-1.0, 183.00, 4.4, 4.7, 6.55),
    (-1.2, 181.60, 6.4, 5.9, 6.62),
    (-1.6, 187.80, 5.8, 4.8, 6.44),
    (-0.5, 193.50, 4.5, 4.2, 6.45),
    (1.35, 199.30, 4.1, 4.1, 6.86),
    (0.7, 205.00, 4.4, 4.4, 6.60),
    (0.4, 215.80, 5.6, 5.0, 6.56),
    (-0.8, 222.00, 5.6, 5.6, 6.45),
    (-1.6, 228.00, 4.6, 4.1, 6.40),
    (-1.35, 234.50, 4.7, 4.2, 8.75),
    (0.15, 240.40, 5.2, 4.7, 8.52),
    (1.45, 246.20, 5.8, 4.8, 8.48),
    (2.40, 252.50, 4.8, 4.3, 8.64),
    (1.2, 258.20, 4.5, 4.2, 8.81),
    (-0.55, 264.00, 6.6, 5.8, 8.77),
    (-1.25, 270.10, 4.6, 4.2, 8.87),
    (-2.0, 275.72, 5.8, 5.0, 8.81),
)
# Продлеваем трассу в двух местах, сохраняя интервалы внутри остальных секций.
COURSE = tuple(
    (x, y + 10 * (index >= 7) + 10 * (index >= 31), w, length, z)
    for index, (x, y, w, length, z) in enumerate(_SECTIONS)
)
FALLING_PLATFORMS = (10, 11, 22, 23, 34, 43)
CHECKPOINT_PLATFORMS = (5, 9, 14, 24, 32, 41)
BEAM_PLATFORMS = (7, 18, 31, 44)
PENDULUM_PLATFORMS = (12, 25, 37)
SPRING_PLATFORMS = (15, 27, 38)
BOOST_PLATFORMS = (20, 35)

# Индекс настила и локальное положение центра монеты X, Y, Z.
COIN_LOCATIONS = (
    (0, 0.0, 1.4, 0.76), (1, 0.0, 0.4, 0.76), (2, 1.25, 0.6, 0.78),
    (4, 0.80, 0.50, 0.76), (5, 0.0, 0.60, 0.76), (6, -0.85, 0.52, 0.78),
    (8, 0.16, 0.38, 0.78), (10, 0.0, 0.48, 0.76), (11, -1.0, 0.35, 0.76),
    (13, -0.5, 0.65, 0.78), (15, 0.0, 1.12, 2.62), (16, 0.0, 0.52, 0.78),
    (18, 2.58, 0.05, 0.78), (19, -0.8, 0.15, 0.78), (20, 0.0, 0.38, 0.78),
    (21, -0.12, 0.34, 0.78), (23, -1.1, 0.62, 0.78), (24, 0.0, 0.56, 0.78),
    (26, -0.88, 0.38, 0.78), (28, 0.0, 0.45, 0.78), (30, 0.82, 0.12, 0.78),
    (34, -0.58, 0.28, 0.78), (36, 0.45, 0.38, 0.78),
    (39, -0.34, 0.25, 0.78), (45, -0.34, 0.50, 0.78),
)


class Level:
    def __init__(self, parent: NodePath) -> None:
        self.root = parent.attach_new_node("level")
        group_size = settings.TERRAIN_BATCH_SIZE
        foundations = tuple(
            self.root.attach_new_node(f"terrain-{start}")
            for start in range(0, len(COURSE), group_size)
        )
        self.platforms = tuple(
            self._build_platform(index, x, y, width, length, top,
                                 foundation_batch=foundations[index // group_size])
            for index, (x, y, width, length, top) in enumerate(COURSE)
        )
        # Небольшие группы сохраняют пространственное отсечение трассы.
        for foundation in foundations:
            foundation.flatten_strong()
        self.dynamic_platforms = tuple(
            platform for platform in self.platforms
            if isinstance(platform, (MovingPlatform, FallingPlatform))
        )
        self.start = self.platforms[0]
        self.checkpoints = tuple(
            Checkpoint(self.platforms[index]) for index in CHECKPOINT_PLATFORMS
        )
        self.finish = FinishGate(self.platforms[-1])
        self.beams = tuple(RotatingBeam(self.platforms[index])
                           for index in BEAM_PLATFORMS)
        self.pendulums = tuple(Pendulum(self.platforms[index])
                               for index in PENDULUM_PLATFORMS)
        self.hazards = (*self.beams, *self.pendulums)
        self.pads = {
            self.platforms[index]: ActionPad(self.platforms[index], kind)
            for kind, indices in ((PadKind.SPRING, SPRING_PLATFORMS),
                                  (PadKind.BOOST, BOOST_PLATFORMS))
            for index in indices
        }
        self.coins = tuple(
            Coin(self.platforms[index], (x, y, z), number)
            for number, (index, x, y, z) in enumerate(COIN_LOCATIONS)
        )
        self.coin_time = 0.0
        self._mark_start()
        self.environment = Environment(self.root, self.platforms)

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
        return next((hazard for hazard in self.hazards if hazard.hits(body)),
                    None)

    def animate_coins(self, dt: float) -> None:
        self.coin_time += dt
        for coin in self.coins:
            coin.animate(self.coin_time)

    def animate_details(self, dt: float) -> None:
        for platform in self.dynamic_platforms:
            platform.animate()
        for pad in self.pads.values():
            pad.animate(dt, self.coin_time)
        for checkpoint in self.checkpoints:
            checkpoint.animate(dt, self.coin_time)
        self.finish.animate(self.coin_time)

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
        self.finish.animate(0)
        self.environment.reset_motion()

    def _build_platform(
        self, index: int, x: float, y: float, width: float, length: float,
        top: float, *, foundation_batch: NodePath,
    ) -> Platform:
        position, size = (x, y, top), (width, length)
        if index in settings.PLATFORM_MOTIONS:
            return MovingPlatform(
                self.root, index, position, size,
                settings.PLATFORM_MOTIONS[index],
            )
        if index in FALLING_PLATFORMS:
            return FallingPlatform(self.root, index, position, size)
        return Platform(self.root, index, position, size,
                        foundation_batch=foundation_batch)

    def _mark_start(self) -> None:
        for x in (-0.42, 0.0, 0.42):
            mark = make_block(
                self.root, "start-mark", (x, 1.86, 0),
                (0.24, 0.60, 0.014), TRIM,
            )
            mark.hide(SHADOW_MASK)


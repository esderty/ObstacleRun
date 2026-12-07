"""Анимация и подбор объёмных монет."""

from math import cos, sin, tau

from panda3d.core import NodePath

from src import settings
from src.geometry import METAL, make_block, make_disc
from src.physics import Box
from src.platforms import Platform


class Coin:
    def __init__(
        self, platform: Platform, position: tuple[float, float, float],
        index: int,
    ) -> None:
        self.platform = platform
        self.origin = position
        self.index = index
        self.collected = False
        self.node = platform.root.attach_new_node(f"coin-{index}")
        self.node.set_material(METAL)
        face = self.node.attach_new_node("coin-face")
        face.set_p(90)
        radius = settings.COIN_RADIUS
        make_disc(face, "rim", (0, 0, 0), radius, 0.125,
                  (.88, .54, .16, 1.0))
        make_disc(face, "rim-bevel", (0, 0, 0), radius * .95, .15,
                  (1.0, .76, .32, 1.0))
        make_disc(face, "stamp", (0, 0, 0), radius * .78, .162,
                  (.88, .59, .22, 1.0))
        for side in (-1, 1):
            mark = make_block(face, "mark", (0, 0, side * 0.083),
                              (0.186, 0.186, 0.018), (1.0, .91, .54, 1.0))
            mark.set_h(45)
            make_block(face, "engraving", (0, 0, side * .094),
                       (.052, .052, .010), (.98, .64, .21, 1.0)).set_h(45)
            for index in range(6):
                angle = tau * index / 6
                x, y = cos(angle) * radius * .67, sin(angle) * radius * .67
                make_block(face, "mint-mark", (x, y, side * .085),
                           (.035, .035, .016), (1.0, .86, .48, 1)).set_h(45)
        face.flatten_strong()
        self.animate(0)

    def animate(self, elapsed: float) -> None:
        if self.collected:
            return
        x, y, z = self.origin
        phase = elapsed * tau / settings.COIN_BOB_PERIOD + self.index * 0.73
        self.node.set_pos(x, y, z + settings.COIN_BOB_HEIGHT * sin(phase))
        self.node.set_h((elapsed * settings.COIN_SPIN_SPEED
                         + self.index * 39) % 360)
        glint = 1.0 + .18 * max(0.0, sin(elapsed * 3.8 + self.index)) ** 7
        self.node.set_color_scale(glint, glint, 1, 1)

    def collect(self, body: Box, level_root: NodePath) -> bool:
        if self.collected or self.platform.bounds is None:
            return False
        center = self.node.get_pos(level_root)
        # Ближайшая к центру монеты точка коллайдера персонажа.
        distance_squared = 0.0
        for coord, low, high in zip(center, body.minimum, body.maximum):
            gap = max(low - coord, coord - high, 0.0)
            distance_squared += gap * gap
        if distance_squared > settings.COIN_RADIUS ** 2:
            return False
        self.collected = True
        self.node.hide()
        return True

    def reset(self) -> None:
        self.collected = False
        self.animate(0)
        self.node.show()

"""Переиспользуемые каменные детали парящих руин."""

from math import cos, pi, sin

from src.geometry import make_block, make_disc, make_faceted


STONE = (.43, .45, .43, 1)
CAP = (.62, .60, .51, 1)
MOSS = (.30, .43, .34, 1)
CRYSTALS = ((.41, .83, .77, 1), (.78, .68, .47, 1), (.69, .58, .86, 1))


def _column(parent, x, y, height, broken):
    make_disc(parent, "column-step", (x, y, .09), .49, .18, CAP, sides=8)
    make_faceted(parent, "column", (x, y, .18 + height / 2),
                 (.64, .64, height), STONE, sides=5, bands=2)
    if broken:
        stone = make_block(parent, "column-fragment", (x * .64, y, .15),
                           (.53, .43, .30), MOSS, top_scale=.73)
        stone.set_h(28)
    else:
        make_disc(parent, "capital", (x, y, height + .20),
                  .43, .20, CAP, sides=8)


def _arch(parent, x, y):
    for angle in range(0, 181, 30):
        phase = angle * pi / 180
        brick = make_block(parent, "arch-stone",
                           (x + .85 * cos(phase), y, 1.65 + .85 * sin(phase)),
                           (.57, .41, .38), CAP)
        brick.set_r(90 - angle)
    for side in (-1, 1):
        _column(parent, x + side * .85, y, 1.39, False)


def decorate_ruins(platforms, bridges):
    for index, platform in enumerate(platforms):
        width, depth = platform.size
        if index in bridges or min(width, depth) < 4.5:
            continue
        side = 1 if index % 2 else -1
        x, y = side * (width / 2 - .46), -depth / 2 + .69
        decor = platform.root.attach_new_node("ruins-stonework")
        _column(decor, x, y, 1.0 + index % 3 * .32, True)
        if index % 4 == 0 and width >= 8:
            _arch(decor, -side * (width / 2 - 1.45), depth / 2 - .82)
        for offset in (-.38, .25, .79):
            slab = make_block(decor, "moss", (x * .77, y + offset, .025),
                              (.77, .39, .05), MOSS, top_scale=.8)
            slab.set_h(22 * offset)
        color = CRYSTALS[index % len(CRYSTALS)]
        for offset, height in ((.93, .57), (1.25, .33)):
            crystal = make_faceted(decor, "ruins-crystal", (x, y + offset, height / 2),
                                   (.32, .36, height), color, sides=5, bands=2)
            crystal.set_light_off()
        decor.flatten_strong()

"""Переиспользуемые каменные детали парящих руин."""

from math import ceil, cos, pi, sin

from src.geometry import make_block, make_disc, make_faceted


STONE = (.52, .53, .48, 1)
CAP = (.78, .72, .56, 1)
MOSS = (.44, .52, .32, 1)
BASE = (.34, .36, .34, 1)
CRYSTALS = ((.41, .83, .77, 1), (.84, .65, .32, 1), (.58, .47, .76, 1))


def _column(parent, x, y, height, broken):
    parent = parent.attach_new_node("ruins-column")
    parent.set_tag("camera-fade", "")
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
    parent.flatten_strong()


def _arch(parent, x, y):
    arch = parent.attach_new_node("ruins-arch")
    arch.set_tag("camera-fade", "")
    for angle in range(0, 181, 30):
        phase = angle * pi / 180
        brick = make_block(arch, "arch-stone",
                           (x + .85 * cos(phase), y, 1.65 + .85 * sin(phase)),
                           (.57, .41, .38), CAP)
        brick.set_r(90 - angle)
    arch.flatten_strong()
    for side in (-1, 1):
        _column(parent, x + side * .85, y, 1.39, False)


def _paving(parent, width, depth, index):
    nx, ny = ceil(width / 1.23), ceil(depth / 1.32)
    dx, dy = width / nx, depth / ny
    tones = (STONE, (.55, .55, .49, 1), (.57, .56, .49, 1), (.48, .50, .46, 1))
    for row in range(ny):
        y = (row + .5) * dy - depth / 2
        for col in range(nx):
            x = (col + .5) * dx - width / 2
            tone = tones[(row + 3 * col + index) % len(tones)]
            make_block(parent, "paving-stone", (x, y, .008),
                       (dx - .033, dy - .062, .016), tone, top_scale=.987)


def _balustrade(parent, x, y):
    for offset, height in ((-.62, .23), (.06, .48), (.66, .32)):
        make_block(parent, "broken-balustrade", (x, y + offset, height / 2),
                   (.24, .45, height), CAP, top_scale=.82)


def decorate_ruins(platforms, bridges, moving):
    for index, platform in enumerate(platforms):
        width, depth = platform.size
        if index in bridges or index in moving:
            continue
        decor = platform.shell.attach_new_node("ruins-stonework")
        _paving(decor, width, depth, index)
        if min(width, depth) < 4.5:
            decor.flatten_strong()
            continue
        side = 1 if index % 2 else -1
        x, y = side * (width / 2 - .46), -depth / 2 + .69
        _column(platform.root, x, y, 1.0 + index % 3 * .32, True)
        _balustrade(decor, -side * (width / 2 - .27), -.14)
        if index % 4 == 0 and width >= 5:
            _arch(platform.root, -side * (width / 2 - 1.45), depth / 2 - .82)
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


def build_tower(parent, x, y, summit):
    tower = parent.attach_new_node("ancient-tower")
    tower.set_tag("camera-fade", "")
    tower.set_pos(x, y, summit)
    for floor in range(5):
        z = -2.35 - floor * 4.65
        radius = 2.72 + floor * .22
        make_disc(tower, "tower-wall", (0, 0, z), radius, 4.65, STONE, sides=8)
        make_disc(tower, "tower-cornice", (0, 0, z + 2.10),
                  radius + .17, .30, CAP, sides=8)
        for side in range(8):
            angle = pi * (side + .5) / 4
            cx, cy = cos(angle), sin(angle)
            alcove = make_block(tower, "tower-recess",
                                (cx * radius * .93, cy * radius * .93, z - .35),
                                (.81, .25, 2.45), BASE, top_scale=.77)
            alcove.set_h(angle * 180 / pi - 90)
            jewel = make_faceted(tower, "tower-seal",
                                 (cx * radius, cy * radius, z + .18),
                                 (.30, .30, .53), CRYSTALS[2], sides=4, bands=2)
            jewel.set_light_off()
    make_disc(tower, "tower-podium", (0, 0, -.26), 3.35, .50, CAP, sides=8)
    tower.flatten_strong()

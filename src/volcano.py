"""Опасности и процедурные детали вулканических островов."""

from math import cos, sin, tau
from random import Random

from panda3d.core import Vec3

from src.geometry import make_block, make_faceted, make_mesh, occluding
from src.physics import Box


BASALT = (.212, .188, .216, 1)
ROCK = (.384, .314, .294, 1)
LAVA = (1, .416, .145, 1)
GLOW = (1, .765, .302, 1)
ASH = (.608, .286, .251, 1)
STONE = (.851, .761, .639, 1)


def volcanic_fall(parent, width):
    fall = occluding(parent.attach_new_node("lava-waterfall"))
    fall.set_pos(width * .29, -width * .34, 0)
    for offset, length, color in ((0, .66, LAVA), (.036, .49, GLOW)):
        height = width * length
        sheet = make_block(fall, "lava-stream", (width * offset, -.1, -height / 2),
                           (width * .075, .26, height), color, bottom_scale=.34)
        sheet.set_light_off()
    fall.flatten_strong()


def volcanic_columns(parent, x, y, height):
    group = occluding(parent.attach_new_node("basalt-columns"))
    for dx, scale, color in ((0, 1, ROCK), (.27, .73, BASALT), (-.21, .53, BASALT)):
        size = height * scale
        make_faceted(group, "basalt", (x + dx * height, y, size * .32),
                     (height * .38, height * .38, size), color, sides=6, bands=2)
    group.flatten_strong()


def volcanic_crater(parent, platforms):
    """Грани чаши за игровым маршрутом повторяют подъём к северной кромке."""
    xs = [deck.origin[0] for deck in platforms]
    ys = [deck.origin[1] for deck in platforms]
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    radii = ((max(xs) - min(xs)) / 2 + 19, (max(ys) - min(ys)) / 2 + 23)
    rng = Random(26075)
    rim = []
    for index in range(14):
        angle = tau * index / 14
        x, y = radii[0] * cos(angle), radii[1] * sin(angle)
        height = 12 + 15 * (sin(angle) + 1) / 2 + rng.uniform(-3, 5)
        rim.append((Vec3(x * .80, y * .80, -13),
                    Vec3(x * .91, y * .91, height * .38),
                    Vec3(x, y, height),
                    Vec3(x * 1.18, y * 1.18, -15)))
    for index, edge in enumerate(rim):
        other = rim[(index + 1) % len(rim)]
        wall = occluding(parent.attach_new_node("crater-rim"))
        wall.set_pos(*center, 0)
        vertices = (*edge, *other)
        for face, color in (((0, 4, 5, 1), BASALT), ((1, 5, 6, 2), ROCK),
                            ((2, 6, 7, 3), BASALT)):
            part = make_mesh(wall, "crater-face", (0, 0, 0), vertices, (face,), color)
            part.set_two_sided(True)
        wall.flatten_strong()


def decorate_deck(platform, index, moving):
    width, length = platform.size
    trim = platform.root.attach_new_node("volcanic-deck-detail")
    if moving:
        for side in (-1, 1):
            for offset in (-.32, .06, .33):
                make_block(trim, "broken-metal-rib", (side * width * .43,
                                                      length * offset, .035),
                           (.13, length * .18, .07), ASH).set_h(side * 9)
    else:
        direction = 0 if width >= length else 1
        dimensions = (width, length)
        for side in (-1, 1):
            position = [0., 0., .014]
            position[1 - direction] = dimensions[1 - direction] * .44 * side
            crack = [(-.37, 0, 0), (-.08, .03, 0), (.02, -.09, 0),
                     (.38, -.01, 0), (.03, -.13, 0), (-.13, -.025, 0)]
            vertices = [Vec3(*(dimensions[i] * point[i if direction == 0 else 1 - i]
                               for i in range(2)), 0) for point in crack]
            line = make_mesh(trim, "glowing-fracture", position, vertices,
                             ((0, 1, 5), (1, 2, 4, 5), (2, 3, 4)), LAVA)
            line.set_two_sided(True)
            line.set_light_off()
    trim.flatten_strong()
    if min(width, length) >= 4:
        crystals = occluding(platform.root.attach_new_node("volcanic-crystals"))
        for side in (-1, 1):
            make_faceted(crystals, "ember-crystal", (side * width * .42,
                         side * length * .37, .25 + .08 * (index % 4)),
                         (.36, .44, .7), ASH, sides=5, bands=2)
        crystals.flatten_strong()


class Ash:
    def __init__(self, parent, platforms):
        rng = Random(43011)
        self.flakes = []
        for platform in platforms[::4]:
            origin = platform.origin
            for _ in range(3):
                x = origin[0] + rng.uniform(-5, 5)
                y = origin[1] + rng.uniform(-5, 5)
                node = make_block(parent, "ash", (x, y, origin[2]),
                                  (.045, .045, .065), GLOW)
                node.set_light_off()
                self.flakes.append((node, (x, y, origin[2]), rng.random()))

    def animate(self, clock):
        for node, (x, y, z), phase in self.flakes:
            age = (phase + clock * .19) % 1
            node.set_pos(x + age * 1.4, y, z - .9 + age * 4.5)


class Geyser:
    def __init__(self, parent, *, center, size, cycle, phase=0):
        self.center = center
        self.safe, self.warning, self.active, self.fade = cycle
        self.phase, self.period = phase, sum(cycle)
        root = parent.attach_new_node("geyser")
        root.set_pos(*center)
        width, length, height = size
        self.box = Box.centered((center[0], center[1], center[2] + height / 2), size)
        self.mark = make_block(root, "geyser-warning", (0, 0, .024),
                               (width, length, .044), ASH)
        self.mark.set_light_off()
        self.jet = occluding(root.attach_new_node("flame-jet"), moving=True, box=True)
        make_block(self.jet, "geyser-flame", (0, 0, height / 2), size, LAVA)
        for x in (-width * .28, 0, width * .28):
            make_block(self.jet, "geyser-core", (x, 0, height * .52),
                       (width * .14, length * .65, height * .77), GLOW,
                       top_scale=.14)
        self.jet.set_light_off()
        self.reset()

    def reset(self):
        self.update(0)

    def update(self, clock):
        self.elapsed = (clock + self.phase) % self.period
        phase = self.elapsed
        end_warning = self.safe + self.warning
        end_active = end_warning + self.active
        if phase < self.safe:
            self.state = "safe"
        elif phase < end_warning:
            self.state = "warning"
        elif phase < end_active:
            self.state = "active"
        else:
            self.state = "fade"
        if phase < end_warning:
            self.jet.hide()
        else:
            self.jet.set_sz(1 if phase < end_active else
                            max(.06, 1 - (phase - end_active) / self.fade))
            self.jet.show()
        bright = self.state == "active" or (
            self.state == "warning" and sin(phase * tau * 6) > 0
        )
        self.mark.set_color(*(GLOW if bright else ASH))

    def hits(self, body):
        return self.state == "active" and self.box.overlaps(body)


class HeatedDeck:
    def __init__(self, platform, *, limit, cooling=.44, section=0):
        self.platform = platform
        self.limit, self.cooling, self.section = limit, cooling, section
        width, length = platform.size
        self.mark = make_block(platform.root, "heated-deck", (0, 0, .01),
                               (width * .84, length * .84, .022), ASH)
        self.mark.set_light_off()
        self.reset()

    def reset(self):
        self.heat = 0.
        self.state = "safe"
        self.mark.set_color(*ASH)

    def advance(self, dt, support, body):
        if support is self.platform:
            self.heat = min(self.limit, self.heat + dt)
        elif support is not None or not self._above(body):
            self.heat = max(0., self.heat - dt * self.cooling)
        amount = self.heat / self.limit
        self.state = ("active" if amount >= 1 else "warning" if amount >= .70
                      else "heating" if amount > 0 else "safe")
        factor = amount if amount < .7 else max(.45, amount + .12 * sin(self.heat * 48))
        self.mark.set_color(*(a + (b - a) * factor for a, b in zip(ASH, GLOW)))

    def _above(self, body):
        deck = self.platform.bounds
        return (deck is not None and 0 <= body.minimum[2] - deck.maximum[2] <= 2.0
                and all(a < d and b > c for a, b, c, d in
                        zip(body.minimum[:2], body.maximum[:2],
                            deck.minimum[:2], deck.maximum[:2])))

    def hits(self, body):
        return self.state == "active" and self._above(body) and (
            body.minimum[2] <= self.platform.bounds.maximum[2] + .025)


class RisingLava:
    def __init__(self, parent, *, center, size, initial, maximum, speed=0, delay=0):
        self.initial, self.maximum = initial, maximum
        self.speed, self.delay = speed, delay
        self.center, self.size = center, size
        self.bottom = initial - 8
        self.root = parent.attach_new_node("lava-level")
        self.volume = occluding(self.root.attach_new_node("lava-volume"), moving=True, box=True)
        make_block(self.volume, "magma-body", (0, 0, -.5), (*size, 1), LAVA)
        self.volume.set_light_off()
        # Отдельная кромка остаётся видимой при затенении корпуса камерой.
        self.rim = self.root.attach_new_node("lava-edge")
        width, length = size
        for side in (-1, 1):
            make_block(self.rim, "lava-boundary", (side * width / 2, 0, 0),
                       (.13, length, .035), GLOW)
            make_block(self.rim, "lava-boundary", (0, side * length / 2, 0),
                       (width, .13, .035), GLOW)
        rng = Random(7191)
        for _ in range(15):
            x, y = rng.uniform(-.48, .48) * width, rng.uniform(-.48, .48) * length
            vein = make_block(self.rim, "lava-vein", (x, y, .012),
                              (min(2, width * .12), .065, .019), GLOW)
            vein.set_h(rng.uniform(0, 180))
        self.rim.set_light_off()
        self.rim.flatten_strong()
        self.reset()

    def reset(self):
        self.update(0)

    def update(self, elapsed):
        rise = self.speed * max(0, elapsed - self.delay)
        self.height = min(self.maximum, self.initial + rise)
        self.root.set_pos(*self.center, self.height)
        depth = self.height - self.bottom
        self.volume.set_sz(depth)
        self.bounds = Box.centered((*self.center, self.height - depth / 2),
                                   (*self.size, depth))

    def hits(self, body):
        return self.bounds.overlaps(body)


class EscapeSection:
    def __init__(self, parent, platforms, *, checkpoint, trigger="leave",
                 lava=None, collapse=(), delay=0, interval=1, restore=()):
        self.anchor = platforms[checkpoint]
        self.trigger = trigger
        self.lava = RisingLava(parent, **lava) if lava else None
        self.collapse = tuple(platforms[index] for index in collapse)
        self.restore = tuple(platforms[index] for index in restore)
        self.delay, self.interval = delay, interval
        self.reset()

    def reset(self):
        self.started = self.visited = False
        self.elapsed = 0.
        self.next_platform = 0
        if self.lava is not None:
            self.lava.reset()
        for deck in (*self.collapse, *self.restore):
            deck.reset()

    def advance(self, dt, support, power, on_warning):
        self.visited |= support is self.anchor
        if self.trigger == "leave":
            self.started |= self.visited and support is not self.anchor
        else:
            self.started |= self.trigger in power
        if not self.started:
            return
        self.elapsed += dt
        if self.lava is not None:
            self.lava.update(self.elapsed)
        while (self.next_platform < len(self.collapse) and
               self.elapsed >= self.delay + self.next_platform * self.interval):
            deck = self.collapse[self.next_platform]
            if deck.arm() and on_warning is not None:
                on_warning(deck.origin)
            self.next_platform += 1

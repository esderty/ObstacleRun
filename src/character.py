"""Модель путешественника и позы визуальной иерархии."""

from enum import Enum, auto
from math import exp, pi, sin

from src.geometry import ENAMEL, MATTE, make_block, make_faceted


JACKET = (.90, .34, .15, 1)
ORANGE = (.98, .51, .25, 1)
PANTS = (.17, .24, .33, 1)
PACK = (.12, .23, .29, 1)
HAT = (.88, .70, .44, 1)
SKIN = (.88, .60, .40, 1)
HAIR = (.31, .20, .15, 1)
GOLD = (.97, .78, .43, 1)
EYES = (.13, .17, .23, 1)


class Motion(Enum):
    IDLE = auto()
    RUN = auto()
    JUMP = auto()
    FALL = auto()
    LAND = auto()
    VICTORY = auto()


class Traveller:
    def __init__(self, parent):
        self.root = parent.attach_new_node("traveller-model")
        self.root.set_material(MATTE)
        self.body = self.root.attach_new_node("body-and-limbs")
        self.torso = self.body.attach_new_node("torso")
        self.torso.set_z(.59)
        self.head = self.torso.attach_new_node("head")
        self.head.set_z(.46)
        self._dress()
        self._face()
        self.arms, self.legs = self._limbs()
        self.reset()

    def _dress(self):
        torso = self.torso
        make_faceted(torso, "field-jacket", (0, 0, .115), (.51, .36, .51),
                     JACKET, sides=8, bands=3)
        make_block(torso, "belt", (0, .009, .004), (.39, .31, .064), HAIR,
                   top_scale=.92)
        make_block(torso, "belt-clasp", (0, .169, .007), (.078, .023, .056),
                   GOLD).set_material(ENAMEL)
        for side in (-1, 1):
            make_block(torso, "jacket-pocket", (side * .125, .160, .115),
                       (.109, .044, .086), ORANGE, top_scale=.8)
            strap = make_block(torso, "pack-strap", (side * .160, .144, .22),
                               (.045, .031, .209), PACK)
            strap.set_r(side * 15)
        make_faceted(torso, "bandana", (0, .015, .35), (.26, .27, .112),
                     GOLD, sides=7, bands=2)
        make_block(torso, "backpack", (0, -.205, .18), (.38, .20, .38),
                   PACK, top_scale=.79, bottom_scale=.86)
        make_block(torso, "pack-flap", (0, -.265, .271), (.32, .112, .128),
                   (.22, .37, .39, 1), top_scale=.83)
        clasp = make_block(torso, "pack-fastener", (0, -.326, .196),
                           (.078, .018, .080), GOLD, top_scale=.74)
        clasp.set_material(ENAMEL)
        roll = make_faceted(torso, "bedroll", (0, -.254, .366),
                            (.39, .155, .145), HAT, sides=8, bands=2)
        roll.set_h(6)
        for x in (-.10, .10):
            make_block(torso, "bedroll-strap", (x, -.257, .363),
                       (.026, .148, .154), PACK, top_scale=.94)

    def _face(self):
        head = self.head
        make_faceted(head, "face", (0, .026, .085), (.40, .37, .399), SKIN,
                     sides=10, bands=3)
        make_faceted(head, "hair", (0, -.062, .128), (.414, .286, .362),
                     HAIR, sides=8, bands=2)
        for side in (-1, 1):
            x = side * .077
            make_faceted(head, "ear", (side * .193, .013, .065),
                         (.076, .087, .108), SKIN, sides=6, bands=2)
            make_block(head, "eye", (x, .198, .115), (.038, .025, .049),
                       EYES, bottom_scale=.87)
            make_block(head, "eyebrow", (x, .198, .156), (.052, .019, .016),
                       HAIR).set_r(side * 10)
        make_faceted(head, "nose", (0, .207, .074), (.061, .080, .065),
                     (.92, .63, .42, 1), sides=6, bands=2)
        make_block(head, "mouth", (0, .192, .033), (.065, .018, .011), HAIR)
        make_faceted(head, "hat-brim", (0, .033, .235), (.53, .52, .073),
                     HAT, sides=10, bands=2)
        make_faceted(head, "hat-band", (0, -.013, .27), (.359, .35, .074),
                     PACK, sides=10, bands=2)
        make_faceted(head, "hat-crown", (0, -.017, .329), (.352, .344, .151),
                     HAT, sides=10, bands=2)
        make_block(head, "hat-pin", (0, .162, .275), (.053, .025, .037),
                   GOLD, top_scale=.68)

    def _limbs(self):
        arms, legs = [], []
        for side in (-1, 1):
            arm = self.torso.attach_new_node("shoulder")
            arm.set_pos(side * .237, 0, .248)
            make_faceted(arm, "sleeve", (0, 0, -.084), (.182, .19, .259),
                         ORANGE, sides=7, bands=2)
            elbow = arm.attach_new_node("elbow")
            elbow.set_z(-.172)
            make_faceted(elbow, "forearm", (0, 0, -.072), (.126, .143, .198),
                         JACKET, sides=7, bands=2)
            make_faceted(elbow, "glove", (0, .014, -.171), (.134, .143, .144),
                         PACK, sides=6, bands=2)
            arms.append((arm, elbow))

            hip = self.body.attach_new_node("hip")
            hip.set_pos(side * .113, 0, .54)
            make_faceted(hip, "trouser-leg", (0, 0, -.111),
                         (.194, .211, .288), PANTS, sides=7, bands=2)
            knee = hip.attach_new_node("knee")
            knee.set_z(-.231)
            make_faceted(knee, "shin", (0, 0, -.089), (.159, .167, .231),
                         PANTS, sides=7, bands=2)
            make_block(knee, "trail-boot", (0, .042, -.223),
                       (.207, .301, .159), PACK, top_scale=.80)
            make_block(knee, "boot-sole", (0, .050, -.291),
                       (.216, .317, .035), HAT, top_scale=.94)
            legs.append((hip, knee))
        return arms, legs

    def reset(self):
        self.state = Motion.IDLE
        self.stride = self.age = self.landing = self.cheer = 0.0
        self.root.set_h(0)
        self.body.set_z(0)
        self.torso.set_hpr(0, 0, 0)
        self.head.set_hpr(0, 0, 0)
        for pivot, joint in (*self.arms, *self.legs):
            pivot.set_hpr(0, 0, 0)
            joint.set_p(0)

    def update(self, dt, distance, grounded, speed, landed, heading, *, win):
        self.age += dt
        self.stride += distance * 6.4
        self.landing = .22 if landed else max(0.0, self.landing - dt)
        if win:
            self.cheer += dt
            self.state = Motion.VICTORY
        elif not grounded:
            self.state = Motion.JUMP if speed > .65 else Motion.FALL
        elif self.landing > 0:
            self.state = Motion.LAND
        else:
            self.state = Motion.RUN if distance > 0.0001 else Motion.IDLE

        blend = 1.0 - exp(-dt * 14)
        current = self.root.get_h()
        target = heading + (180 if win else 0)
        angle = (target - current + 180) % 360 - 180
        self.root.set_h(current + angle * blend)
        self._pose(blend)

    def _pose(self, blend):
        z, lean, rock, head = .013 * sin(self.age * 3.2), 0, 0, 0
        arms, roll, elbows = (0, 0), (0, 0), (-8, -8)
        hips, knees = (0, 0), (0, 0)
        state = self.state
        if state is Motion.RUN:
            step = sin(self.stride)
            z, lean, rock = .036 * abs(step), -8, step * 4.5
            arms, elbows = (step * 39, -step * 39), (-34, -34)
            hips = (-step * 37, step * 37)
            knees = (max(0, step) * 55, max(0, -step) * 55)
        elif state is Motion.JUMP:
            lean, head = -10, 4
            arms, roll, elbows = (-47, -58), (-17, 15), (-32, -40)
            hips, knees = (-41, 12), (62, 33)
        elif state is Motion.FALL:
            lean = 7
            arms, roll, elbows = (-29, 24), (-58, 61), (-20, -23)
            hips, knees = (-12, 16), (19, 40)
        elif state is Motion.LAND:
            compress = sin(pi * self.landing / .22)
            z, lean = -.13 * compress, -24 * compress
            hips = (-23 * compress,) * 2
            knees = (40 * compress,) * 2
            arms, roll = (18, 18), (-14, 14)
        elif state is Motion.VICTORY:
            up = max(0.0, sin(min(1.0, self.cheer / .83) * pi))
            z, lean, rock = up * .27, 4, sin(self.cheer * 11) * 5
            arms, roll, elbows = (-145, -130), (-22, 23), (-23, -29)
            hips, knees = (-14 * up, -21 * up), (33 * up, 37 * up)

        self.body.set_z(self.body.get_z() * (1 - blend) + z * blend)
        self._pitch(self.torso, lean, blend)
        self._pitch(self.head, head - lean * .35, blend)
        self.torso.set_r(self.torso.get_r() * (1 - blend) + rock * blend)
        for index, (arm, elbow) in enumerate(self.arms):
            self._pitch(arm, arms[index], blend)
            arm.set_r(arm.get_r() * (1 - blend) + roll[index] * blend)
            self._pitch(elbow, elbows[index], blend)
        for index, (hip, knee) in enumerate(self.legs):
            self._pitch(hip, hips[index], blend)
            self._pitch(knee, knees[index], blend)

    @staticmethod
    def _pitch(node, pitch, blend):
        node.set_p(node.get_p() * (1 - blend) + pitch * blend)

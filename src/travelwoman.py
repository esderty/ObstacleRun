"""Походная модель путешественницы на общих суставах."""

from src.character import HIP_HEIGHT, SHIN_LENGTH, THIGH_LENGTH, Traveller
from src.geometry import make_block, make_disc, make_faceted


TEAL = (.11, .46, .51, 1)
SEAM = (.20, .58, .60, 1)
SAND = (.88, .70, .42, 1)
CREAM = (.96, .82, .56, 1)
CLOTH = (.22, .22, .25, 1)
CUFF = (.16, .17, .20, 1)
LEATHER = (.38, .25, .16, 1)
STRAP = (.27, .18, .14, 1)
BAG = (.58, .40, .24, 1)
SKIN = (.87, .60, .43, 1)
HAIR = (.33, .18, .14, 1)
LOCK = (.45, .26, .20, 1)
EYES = (.16, .14, .16, 1)


class Travelwoman(Traveller):
    def _dress(self):
        torso = self.torso.attach_new_node("trail-clothes")
        make_faceted(torso, "teal-jacket", (0, 0, .13), (.43, .32, .51),
                     TEAL, sides=8, bands=3)
        make_block(torso, "undershirt", (0, .141, .115), (.10, .027, .30),
                   CREAM, top_scale=.83)
        make_block(torso, "waist-belt", (0, .006, -.010), (.36, .299, .056),
                   STRAP, top_scale=.97)
        make_block(torso, "belt-buckle", (0, .162, -.008), (.061, .024, .053), SAND)
        for side in (-1, 1):
            make_block(torso, "jacket-hem", (side * .111, .123, .037),
                       (.119, .051, .043), SEAM)
            strap = make_block(torso, "shoulder-strap", (side * .145, .113, .22),
                               (.036, .035, .24), STRAP)
            strap.set_r(side * 13)
        make_faceted(torso, "scarf-wrap", (0, .020, .365), (.292, .279, .137),
                     CREAM, sides=8, bands=2).set_r(-14)
        make_block(torso, "scarf-tail", (.067, .163, .267), (.162, .045, .211),
                   SAND, bottom_scale=.46).set_r(-31)
        make_faceted(torso, "rucksack", (0, -.207, .172), (.331, .229, .414),
                     LEATHER, sides=8, bands=3)
        make_block(torso, "rucksack-pocket", (0, -.303, .130), (.229, .060, .171),
                   BAG, top_scale=.86)
        roll = torso.attach_new_node("bedroll")
        roll.set_pos(0, -.231, .352)
        roll.set_r(90)
        make_disc(roll, "blanket", (0, 0, 0), .078, .370, SAND, sides=9)
        for side in (-1, 1):
            make_disc(roll, "rolled-edge", (0, 0, side * .187), .058, .009,
                      BAG, sides=9)
            make_disc(roll, "rolled-center", (0, 0, side * .193), .036, .009,
                      CREAM, sides=7)
        pocket = torso.attach_new_node("belt-pouch")
        pocket.set_pos(-.142, .142, -.063)
        pocket.set_r(12)
        make_block(pocket, "pouch-body", (0, 0, 0), (.122, .078, .141),
                   BAG, bottom_scale=.86)
        make_block(pocket, "pouch-flap", (0, .038, .040), (.129, .026, .067),
                   LEATHER, bottom_scale=.88)
        make_block(pocket, "pouch-button", (0, .053, .025), (.025, .009, .021), SAND)
        torso.flatten_strong()

    def _face(self):
        head = self.head.attach_new_node("chestnut-hair-and-face")
        make_faceted(head, "face", (0, .031, .092), (.331, .307, .357), SKIN,
                     sides=10, bands=4)
        make_faceted(head, "hair-cap", (0, -.074, .161), (.373, .286, .323),
                     HAIR, sides=9, bands=3)
        for side in (-1, 1):
            make_faceted(head, "ear", (side * .146, .017, .071), (.066, .068, .092),
                         SKIN, sides=6, bands=2)
            x = side * .069
            eye = make_block(head, "eye", (x, .174, .113), (.026, .021, .041), EYES)
            eye.set_h(-side * 10)
            make_block(head, "brow", (x, .173, .148), (.041, .016, .012),
                       HAIR).set_r(side * 9)
        make_faceted(head, "nose", (0, .178, .083), (.046, .075, .051),
                     (.91, .64, .48, 1), sides=6, bands=2)
        make_block(head, "mouth", (0, .166, .039), (.044, .014, .009),
                   (.48, .26, .22, 1))
        fringe = (
            (-.079, .092, .231, .199, -33),
            (.067, .079, .254, .180, 34),
            (-.132, .046, .177, .104, -25),
            (.143, .051, .189, .094, 31),
        )
        for x, y, z, width, tilt in fringe:
            lock = make_faceted(head, "swept-lock", (x, y, z), (width, .237, .155),
                                LOCK if x < .09 else HAIR, sides=7, bands=2)
            lock.set_r(tilt)
        tail = head.attach_new_node("ponytail")
        tail.set_pos(-.041, -.164, .196)
        tail.set_h(-16)
        make_faceted(tail, "tied-hair", (0, -.038, -.008), (.173, .168, .17),
                     LOCK, sides=7, bands=2)
        make_faceted(tail, "hair-tie", (0, -.083, -.059), (.123, .101, .064),
                     STRAP, sides=7, bands=2)
        make_faceted(tail, "ponytail-taper", (-.014, -.124, -.143), (.157, .125, .241),
                     HAIR, sides=7, bands=3).set_p(-22)
        head.flatten_strong()

    def _limbs(self):
        arms, legs, feet = [], [], []
        for side in (-1, 1):
            arm = self.torso.attach_new_node("shoulder")
            arm.set_pos(side * .237, 0, .248)
            sleeve = arm.attach_new_node("sleeve-geometry")
            make_faceted(sleeve, "jacket-sleeve", (-side * .011, 0, -.081),
                         (.156, .166, .231), TEAL, sides=7, bands=3)
            make_block(sleeve, "rolled-sleeve", (0, 0, -.158), (.132, .137, .063),
                       SEAM, bottom_scale=.92)
            sleeve.flatten_strong()
            elbow = arm.attach_new_node("elbow")
            elbow.set_z(-.172)
            forearm = elbow.attach_new_node("forearm-geometry")
            make_faceted(forearm, "forearm", (0, .006, -.062), (.101, .105, .173),
                         SKIN, sides=7, bands=2)
            make_faceted(forearm, "hand", (0, .019, -.175), (.106, .11, .126),
                         SKIN, sides=7, bands=2)
            make_block(forearm, "fingerless-glove", (0, .008, -.150), (.112, .117, .081),
                       CUFF, bottom_scale=.9)
            forearm.flatten_strong()
            arms.append((arm, elbow))

            hip = self.body.attach_new_node("hip")
            hip.set_pos(side * .113, 0, HIP_HEIGHT)
            make_faceted(hip, "cargo-trousers", (0, 0, -.111), (.184, .185, .286),
                         CLOTH, sides=7, bands=3)
            knee = hip.attach_new_node("knee")
            knee.set_z(-THIGH_LENGTH)
            shin = knee.attach_new_node("shin-geometry")
            make_faceted(shin, "shin", (0, 0, -.074), (.144, .154, .214),
                         CLOTH, sides=7, bands=3)
            make_block(shin, "trouser-cuff", (0, 0, -.156), (.111, .125, .049),
                       CUFF, bottom_scale=.89)
            shin.flatten_strong()
            foot = knee.attach_new_node("ankle")
            foot.set_z(-SHIN_LENGTH)
            boot = foot.attach_new_node("boot-geometry")
            make_block(boot, "hiking-boot", (0, .042, .047), (.177, .265, .149),
                       LEATHER, top_scale=.78)
            make_block(boot, "boot-sole", (0, .047, -.021), (.191, .277, .035),
                       STRAP, top_scale=.94)
            for y, z in ((.079, .115), (.112, .102)):
                make_block(boot, "laces", (0, y, z), (.093, .017, .012), SAND)
            boot.flatten_strong()
            legs.append((hip, knee))
            feet.append(foot)
        return arms, legs, feet

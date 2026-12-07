"""Экранные направления и повороты камеры по связям трассы."""

import unittest
from dataclasses import dataclass
from math import cos, radians, sin

from panda3d.core import NodePath, Point3, Vec3

from src.camera import CameraMode, CameraRig


@dataclass(eq=False)
class Deck:
    origin: tuple[float, float, float]


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.root = NodePath("world")
        self.camera = self.root.attach_new_node("view")
        self.rig = CameraRig(self.camera, Point3(), 60)

    def test_all_angles_and_diagonals_in_playable_modes(self):
        for mode in (CameraMode.FOLLOW, CameraMode.ORBIT, CameraMode.ISOMETRIC):
            self.rig.mode = mode
            for angle in range(0, 360, 45):
                for pitch in (-30, -89.999, -90):
                    with self.subTest(mode=mode, angle=angle, pitch=pitch):
                        self.camera.set_hpr(angle, pitch, 0)
                        c, s = cos(radians(angle)), sin(radians(angle))
                        for keys, expected in (((0, 1), (-s, c)), ((0, -1), (s, -c)),
                                               ((-1, 0), (-c, -s)), ((1, 0), (c, s))):
                            for actual, value in zip(self.rig.movement(*keys), expected):
                                self.assertAlmostEqual(actual, value, places=5)
                        for keys in ((1, 1), (-1, 1)):
                            self.assertAlmostEqual(
                                Vec3(*self.rig.movement(*keys), 0).length(), 1, places=6,
                            )
        self.rig.mode = CameraMode.OVERVIEW
        self.assertEqual(self.rig.movement(1, 1), (0, 0))

    def test_edges_turn_without_input_feedback_and_forks_keep_heading(self):
        decks = [Deck(point) for point in
                 ((0, 0, 0), (0, 6, 0), (6, 6, 0), (0, 12, 0), (6, 0, 0))]
        start, fork, east, north, end = decks
        self.rig.set_route(60, True, decks, ((0, 1), (1, 2), (1, 3), (2, 4)))
        self.rig.anchor_route(start)
        position = Point3(*fork.origin)
        self.rig.update(position, .1, fork)
        self.assertEqual(self.rig.route_heading, 0)
        self.rig.update(Point3(*east.origin), 1 / 60, east)
        self.assertEqual(self.rig.route_heading, 180)
        for _ in range(180):
            x, y = self.rig.movement(0, 1)
            view = self.camera.get_quat().get_forward()
            self.assertGreater(x * view.x + y * view.y, 0)
            self.rig.update(Point3(*east.origin), 1 / 60, east)
        self.assertAlmostEqual(self.rig.movement(0, 1)[1], -1, places=3)
        self.rig.update(position, .1, fork)
        self.assertEqual(self.rig.route_heading, 180)

    def test_short_turn_across_zero(self):
        self.rig.route_heading = 350
        self.rig.snap_to(Point3())
        self.rig.route_heading = 10
        self.rig.update(Point3(), .10)
        x, y = self.rig.movement(0, 1)
        self.assertGreater(y, .98)
        self.assertGreater(x, -sin(radians(10)))
        self.assertLess(x, sin(radians(10)))

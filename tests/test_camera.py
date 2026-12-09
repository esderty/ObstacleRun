"""Экранные направления и повороты камеры по связям трассы."""

import unittest
from dataclasses import dataclass, replace
from math import cos, radians, sin
from types import SimpleNamespace
from unittest.mock import patch

from panda3d.core import NodePath, PerspectiveLens, Point3, Vec3, WindowProperties

from src import settings
from src.camera import CameraMode, CameraRig, SmartCameraSettings
from src.game import ObstacleRun
from src.screens import Screen


@dataclass(eq=False)
class Deck:
    origin: tuple[float, float, float]
    size: tuple[float, float] = (5, 5)
    traction: object = None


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
        for _ in range(240):
            x, y = self.rig.movement(0, 1)
            view = self.camera.get_quat().get_forward()
            self.assertGreater(x * view.x + y * view.y, 0)
            self.rig.update(Point3(*east.origin), 1 / 60, east)
        self.assertAlmostEqual(self.rig.movement(0, 1)[1], -1, places=3)
        self.rig.update(position, .1, fork)
        self.assertAlmostEqual(abs(self.rig.route_heading), 180, delta=.2)

    def test_short_turn_across_zero(self):
        self.rig.route_heading = 350
        self.rig.snap_to(Point3())
        self.rig.route_heading = 10
        self.rig.update(Point3(), .10)
        x, y = self.rig.movement(0, 1)
        self.assertGreater(y, .98)
        self.assertGreater(x, -sin(radians(10)))
        self.assertLess(x, sin(radians(10)))

    def test_smart_framing_and_turn_match_at_three_frame_rates(self):
        a = Deck((0, 0, 0))
        b = Deck((0, 8, 1.2))
        c = Deck((8, 8, 3.2))
        results = []
        for fps in (30, 60, 144):
            lens = PerspectiveLens()
            lens.set_aspect_ratio(16 / 9)
            rig = CameraRig(self.root.attach_new_node(str(fps)), Point3(), 60, lens)
            rig.set_route(60, True, (a, b, c), ((0, 1), (1, 2)))
            rig.anchor_route(a)
            rig.snap_to(Point3())
            self.assertAlmostEqual(lens.get_hfov(), 76)
            rig.update(Point3(*b.origin), 1 / fps, b)
            self.assertGreater(rig.movement(0, 1)[1], .75)
            for _ in range(2 * fps - 1):
                rig.update(Point3(*b.origin), 1 / fps, b)
            self.assertEqual(rig._framing, 1.08)
            self.assertGreater(rig.movement(0, 1)[0], .96)
            results.append((rig.node.get_pos(), rig.movement(0, 1)))
            rig.cycle()
            self.assertAlmostEqual(lens.get_hfov(), 64)
        for position, direction in results[1:]:
            self.assertLess((position - results[0][0]).length(), .09)
            self.assertAlmostEqual(direction[0], results[0][1][0], delta=.002)

    def test_manual_priority_after_release_and_landing_then_center(self):
        start = Deck((0, 0, 0))
        narrow = Deck((4, 0, 0), (1.2, 4))
        moving = Deck((8, 0, 2))
        ice = Deck((12, 0, 2), traction=SimpleNamespace(kind="ice"))
        land = Deck((16, 0, 2))
        end = Deck((16, 6, 2))
        route = (start, narrow, moving, ice, land, end)
        rig = self.rig
        rig.set_route(60, True, route, tuple((i, i + 1) for i in range(5)), (moving,))
        rig.anchor_route(start)
        rig.snap_to(Point3())
        rig.set_dragging(True)
        rig.drag(-630, 45)
        for _ in range(180):
            rig.update(Point3(), 1 / 60, start)
        held = rig.movement(0, 1)
        self.assertLess(held[0], -.25)
        self.assertGreater(rig._view_angles()[1], 35)
        rig.set_dragging(False)
        for support in (narrow, moving, ice):
            rig.update(Point3(*support.origin), 1 / 60, support)
            self.assertIsNotNone(rig._manual)
        position = rig.node.get_pos()
        for _ in range(170):
            rig.update(Point3(15, 0, 3), 1 / 60, None)
        self.assertLess(abs(rig.movement(0, 1)[0] - held[0]), .02)
        self.assertGreater((rig.node.get_pos() - position).length(), .2)
        self.assertEqual(rig._manual_left, 0)
        rig.update(Point3(*land.origin), 1 / 60, land)
        self.assertIsNone(rig._manual)
        self.assertLess(rig.movement(0, 1)[0], -.15)
        for _ in range(180):
            rig.update(Point3(*land.origin), 1 / 60, land)
        self.assertGreater(rig.movement(0, 1)[1], .99)
        rig.configure(CameraMode.FOLLOW, .24, False, 1.,
                      replace(SmartCameraSettings(), auto_turn=False))
        rig.set_dragging(True)
        rig.drag(400, 0)
        rig.set_dragging(False)
        for _ in range(180):
            rig.update(Point3(*land.origin), 1 / 60, land)
        self.assertGreater(rig.movement(0, 1)[0], .98)
        rig.center()
        rig.update(Point3(*land.origin), 1 / 60, land)
        self.assertGreater(rig.movement(0, 1)[0], .90)
        for _ in range(150):
            rig.update(Point3(*land.origin), 1 / 60, land)
        self.assertGreater(rig.movement(0, 1)[1], .99)

    def test_known_exit_turns_with_bounded_speed_on_narrow_ice_and_moving_support(self):
        start = Deck((0, 0, 0))
        end = Deck((8, 6, 2))
        for deck, moving in (
            (Deck((0, 6, 0), (4.4, 1.8)), False),
            (Deck((0, 6, 0), traction=SimpleNamespace(kind="ice")), False),
            (Deck((0, 6, 0)), True),
        ):
            with self.subTest(deck=deck, moving=moving):
                rig = self.rig
                rig.set_route(60, True, (start, deck, end), ((0, 1), (1, 2)),
                              (deck,) if moving else ())
                rig.anchor_route(start)
                rig.snap_to(Point3())
                for _ in range(20):
                    rig.update(Point3(0, 3, 1), 1 / 60, None)
                    self.assertAlmostEqual(rig._view_angles()[0], 0, places=5)
                for frame in range(130):
                    before = rig._view_angles()[0]
                    # Инерция или перенос направлены поперёк нужного выхода.
                    rig.update(Point3(0, 6 - frame * .01, 0), 1 / 60, deck)
                    turn = before - rig._view_angles()[0]
                    self.assertGreaterEqual(turn, -.001)
                    self.assertLessEqual(turn, settings.SMART_CAMERA_MAX_YAW / 60 + .001)
                self.assertAlmostEqual(rig._view_angles()[0], -90, delta=3)

    def test_manual_rotation_matches_orbit_on_both_axes(self):
        def rotation(mode, invert, dx, dy):
            rig = self.rig
            rig.configure(mode, .24, invert, 1.)
            rig.reset(Point3())
            before = rig._view_angles()
            rig.set_dragging(mode is CameraMode.FOLLOW)
            rig.drag(dx, dy)
            for _ in range(30):
                rig.update(Point3(), 1 / 60)
            return tuple(after - start for after, start in zip(rig._view_angles(), before))

        for invert in (False, True):
            for dx, dy, axis in ((30, 0, 0), (0, 20, 1)):
                with self.subTest(invert=invert, axis=axis):
                    smart = rotation(CameraMode.FOLLOW, invert, dx, dy)[axis]
                    orbit = rotation(CameraMode.ORBIT, invert, dx, dy)[axis]
                    self.assertGreater(smart * orbit, 1.)

    def test_fork_requires_a_world_space_choice_and_does_not_change_its_mind(self):
        start, fork, east, north = (
            Deck((0, 0, 0)), Deck((0, 6, 0)), Deck((7, 6, 0)), Deck((0, 13, 0)),
        )
        rig = self.rig
        rig.set_route(60, True, (start, fork, east, north), ((0, 1), (1, 2), (1, 3)))
        rig.anchor_route(start)
        rig.snap_to(Point3())
        for i in range(30):
            rig.update(Point3((-1)**i * .17, 6, 0), 1 / 60, fork)
        self.assertIsNone(rig._target)
        self.assertAlmostEqual(rig.movement(0, 1)[0], 0, places=5)
        for i in range(26):
            rig.update(Point3(i * .085, 6, 0), 1 / 60, fork)
        self.assertIs(rig._target, east)
        for i in range(35):
            rig.update(Point3(0, 6 + i * .06, 0), 1 / 60, fork)
        self.assertIs(rig._target, east)
        before = rig.movement(0, 1)
        for _ in range(48):
            rig.update(Point3(2.8, 6, 1.6), 1 / 60, None)
            self.assertAlmostEqual(rig.movement(0, 1)[0], before[0], places=5)

    def test_focus_changes_and_mouse_repriming(self):
        class FakeWindow:
            def __init__(self):
                self.properties = WindowProperties()
                self.properties.set_size(1280, 720)
                self.properties.set_foreground(True)
                self.x = 800
                self.inside = True

            def get_properties(self):
                return self.properties

            def request_properties(self, request):
                self.properties.add_properties(request)

            def get_pointer(self, _index):
                return SimpleNamespace(get_x=lambda: self.x, get_y=lambda: 360,
                                       get_in_window=lambda: self.inside)

            def move_pointer(self, _index, x, _y):
                self.x = x
                return True

        win = FakeWindow()
        game = SimpleNamespace(win=win, app=SimpleNamespace(current=Screen.PLAYING), _can_move=True,
                               camera_rig=self.rig, _mouse_state=None, _pointer_center=None)
        with patch("src.game.GraphicsWindow", FakeWindow):
            ObstacleRun.sync_pointer(game)
            self.assertTrue(win.properties.get_cursor_hidden())
            self.assertEqual(win.properties.get_mouse_mode(), WindowProperties.M_confined)
            ObstacleRun._sample_pointer(game)
            self.assertIsNone(self.rig._manual)
            win.x = 900
            ObstacleRun._sample_pointer(game)
            self.assertIsNone(self.rig._manual)
            ObstacleRun._set_camera_drag(game, True)
            ObstacleRun._sample_pointer(game)
            self.assertIsNone(self.rig._manual)
            win.inside = False
            ObstacleRun._sample_pointer(game)
            self.assertEqual(game._pointer_center, (640, 360))
            win.inside = True
            win.x = 660
            ObstacleRun._sample_pointer(game)
            self.assertIsNotNone(self.rig._manual)
            before = self.rig._manual
            ObstacleRun._set_camera_drag(game, False)
            win.x = 850
            ObstacleRun._sample_pointer(game)
            self.assertEqual(self.rig._manual, before)
            win.properties.set_foreground(False)
            ObstacleRun.sync_pointer(game)
            self.assertFalse(win.properties.get_cursor_hidden())
            self.assertEqual(win.properties.get_mouse_mode(), WindowProperties.M_absolute)
            win.x = 900
            win.properties.set_foreground(True)
            ObstacleRun.sync_pointer(game)
            ObstacleRun._sample_pointer(game)
            self.assertEqual(self.rig._manual, before)
            for mode in (CameraMode.ISOMETRIC, CameraMode.OVERVIEW):
                self.rig.mode = mode
                ObstacleRun.sync_pointer(game)
                self.assertEqual(win.properties.get_mouse_mode(), WindowProperties.M_absolute)
            self.rig.mode = CameraMode.ORBIT
            ObstacleRun.sync_pointer(game)
            self.assertEqual(win.properties.get_mouse_mode(), WindowProperties.M_confined)
            for screen in (Screen.PAUSE, Screen.SETTINGS, Screen.CELEBRATION, Screen.VICTORY):
                game.app.current = screen
                ObstacleRun.sync_pointer(game)
                self.assertFalse(win.properties.get_cursor_hidden())

"""Проверки геометрии и восстановления визуального состояния."""

import unittest
from types import SimpleNamespace

from panda3d.core import NodePath, PerspectiveLens, Point3, TransparencyAttrib

from src import settings
from src.geometry import make_block
from src.factory import Press
from src.lighting import SHADOW_MASK
from src.occlusion import CameraOcclusion


class OcclusionTests(unittest.TestCase):
    def setUp(self):
        self.world = NodePath("world")
        self.camera = self.world.attach_new_node("camera")
        self.camera.set_z(1)
        self.lens = PerspectiveLens()
        self.lens.set_fov(60)
        self.player = Point3(0, 8, 0)
        self.support = object()

    def part(self, name, center, size, tag=""):
        render = self.world.attach_new_node(name)
        render.set_tag("camera-fade", tag)
        make_block(render, name, center, size, (.7, .6, .5, 1))
        return render

    def system(self):
        fade = CameraOcclusion(SimpleNamespace(root=self.world, platforms=(self.support,)))
        self.addCleanup(fade.close)
        return fade

    def tick(self, fade, n=1, support=None):
        for _ in range(n):
            fade.update(self.camera, self.lens, self.player, support, 1 / 120)

    def test_probes_resume_after_player_moves_behind_or_onto_camera(self):
        body = self.part("body", (0, 4, 1), (2, .4, 3))
        fade = self.system()
        self.player = Point3(0, -8, 0)
        self.tick(fade, 12)
        self.player = Point3(0, 0, self.camera.get_z() - .83)
        self.tick(fade, 12)
        self.player = Point3(0, 8, 0)
        self.tick(fade, 32)
        self.assertAlmostEqual(body.get_color_scale().w, settings.OCCLUSION_ALPHA,
                               delta=.002)

    def test_multiple_hits_and_exact_state_restoration(self):
        first = self.part("first", (0, 4, 1), (2, .4, 3))
        second = self.part("second", (0, 6, 1), (2, .4, 3))
        side = self.part("beside", (3, 5, 1), (2, 1, 3))
        arch = self.part("arch", (-1.6, 5, 1), (.5, .4, 3))
        make_block(arch, "other-post", (1.6, 5, 1), (.5, .4, 3), (1, 1, 1, 1))
        first.set_transparency(TransparencyAttrib.M_dual)
        first.set_color_scale(.6, .7, .8, .65)
        first.show_through(SHADOW_MASK)
        original = first.get_state()
        mask = first.node().get_draw_control_mask(), first.node().get_draw_show_mask()
        fade = self.system()
        self.tick(fade, 12)
        self.assertGreater(first.get_color_scale().w, .65 * settings.OCCLUSION_ALPHA)
        self.tick(fade, 25)
        self.assertAlmostEqual(first.get_color_scale().w, .65 * settings.OCCLUSION_ALPHA, delta=.002)
        self.assertAlmostEqual(second.get_color_scale().w, settings.OCCLUSION_ALPHA, delta=.002)
        self.assertEqual(side.get_color_scale().w, 1)
        self.assertEqual(arch.get_color_scale().w, 1)
        self.camera.set_x(11)
        self.player.x = 11
        self.tick(fade, 12)
        self.assertTrue(first.is_hidden(SHADOW_MASK))
        self.tick(fade, 70)
        self.assertEqual(first.get_state(), original)
        self.assertEqual((first.node().get_draw_control_mask(), first.node().get_draw_show_mask()), mask)
        self.assertFalse(fade.active)

    def test_near_lens_inside_moving_and_support_exclusion(self):
        surface = self.part("current-deck", (0, 3, 1), (2, .4, 3), "0")
        moving = self.part("large-object", (0, 0, 0), (1.3, 1.5, 1.6))
        moving.set_tag("occlusion-motion", "")
        moving.set_pos(-.85, 1.6, 1.35)
        fade = self.system()
        self.tick(fade, 32, self.support)
        self.assertEqual(surface.get_color_scale().w, 1)

        self.assertLess(moving.get_color_scale().w, .4)
        moving.set_pos(0, 0, 1)
        self.tick(fade, 32, self.support)
        self.assertLess(moving.get_color_scale().w, .4)
        fade.reset()
        self.assertEqual(moving.get_color_scale().w, 1)
        moving.set_pos(20, 0, 1)
        self.tick(fade, 32)
        self.assertEqual(moving.get_color_scale().w, 1)
        self.assertLess(surface.get_color_scale().w, .4)
        self.tick(fade, 1, self.support)
        self.assertEqual(surface.get_color_scale().w, 1)
        moving.set_pos(-.85, 1.6, 1.35)
        self.tick(fade, 32, self.support)
        self.assertAlmostEqual(moving.get_color_scale().w, settings.OCCLUSION_ALPHA,
                               delta=.002)

    def test_press_body_tracks_piston_and_preserves_warning(self):
        press = Press(self.world, id="p", center=(0, 3, 0), size=(3, 1.3, 3.55),
                      cycle=(2.6, .68, .39, .85, .46), clearance=2.44)
        body = press.head.find("**/press-body")
        press.elapsed = sum(press.cycle[:3]) + .12
        press.advance(0, True)
        bounds = press.bounds
        fade = self.system()
        self.tick(fade, 32)
        self.assertAlmostEqual(body.get_color_scale().w, settings.OCCLUSION_ALPHA, delta=.002)
        self.assertEqual(press.lamp.get_color_scale().w, 1)
        self.assertEqual(press.bounds, bounds)
        press.elapsed = 0
        press.advance(0, True)
        self.tick(fade, 75)
        self.assertEqual(body.get_color_scale().w, 1)
        press.elapsed = sum(press.cycle[:3]) + .12
        press.advance(0, True)
        self.camera.set_pos(0, 3, 1)
        self.player = Point3(0, 3.2, 0)
        self.tick(fade, 32)
        self.assertAlmostEqual(body.get_color_scale().w, settings.OCCLUSION_ALPHA, delta=.002)

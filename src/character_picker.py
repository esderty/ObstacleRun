"""Блок выбора персонажа со своей сценой предпросмотра."""

from math import cos, sin, tau
from random import Random

from direct.gui.DirectGui import DirectFrame
from panda3d.core import (
    AmbientLight, Camera, CardMaker, DirectionalLight, FrameBufferProperties,
    NodePath, OrthographicLens, TextNode, TransparencyAttrib, Vec3,
)

from src.character import Character
from src.environment import island_foundation, route_palette
from src.geometry import make_disc, make_faceted, make_mesh
from src.gui import CARD, INK, TEAL, WARNING, rectangle


def _island(parent):
    island_foundation(parent, 2.14, 1.53, route_palette(3), Random(97), decorative=True)
    for x, y, scale in ((-.64, -.19, .40), (.67, .21, .22), (-.36, .51, .12)):
        make_faceted(parent, "stone", (x, y, scale * .25),
                     (scale, scale * .74, scale * .98), (.39, .42, .48, 1),
                     sides=6, bands=2)
    for x, y, height in ((-.62, .28, .17), (.58, .38, .20), (.72, -.05, .13),
                         (-.53, .42, .12), (.48, .43, .14)):
        for side in (-1, 0, 1):
            make_mesh(parent, "grass-blade", (x, y, .039),
                      [Vec3(-.03, 0, 0), Vec3(.03, 0, 0), Vec3(side * .085, -.018, height)],
                      [(0, 1, 2)], (.48, .65, .25, 1)).set_two_sided(True)
    for x, y, z in ((-.54, .31, .116), (-.44, .44, .104), (-.65, .36, .14)):
        for index in range(5):
            angle = index * tau / 5
            make_faceted(parent, "petal", (x + .038 * cos(angle), y + .038 * sin(angle), z),
                         (.063, .057, .028), (1, .97, .86, 1), sides=5, bands=1)
        make_disc(parent, "pollen", (x, y, z + .009), .024, .022, (.98, .73, .24, 1))
    parent.flatten_strong()


class CharacterPicker:
    def __init__(self, parent, app, widgets):
        self.app = app
        self.engine = app.game.graphics_engine
        self.panel = DirectFrame(parent=parent, relief=None)
        self.scene = NodePath("character-preview")
        self.buffer = None
        self.model = None
        self.options = tuple(Character)
        rectangle(self.panel, (-.52, .52, -.58, -.37), INK)
        rectangle(self.panel, (-.37, .37, -.563, -.552), CARD)
        rectangle(self.panel, (-.31, -.096, -.531, -.526), TEAL)
        rectangle(self.panel, (.096, .31, -.531, -.526), TEAL)
        self.title = widgets.label(self.panel, "", 0, -.449, .057,
                                   align=TextNode.A_center)
        self.counter = widgets.label(self.panel, "", 0, -.542, .046,
                                     align=TextNode.A_center)
        self.notice = widgets.label(self.panel, "", 0, -.626, .037, color=WARNING,
                                    align=TextNode.A_center)
        self.left = widgets.button(self.panel, "‹", lambda: self._turn(-1),
                                   -.509, -.473, .137, height=.181, size=.088)
        self.right = widgets.button(self.panel, "›", lambda: self._turn(1),
                                    .372, -.473, .137, height=.181, size=.088)
        self._create_view(app.game.win)
        self._select(app.preferences.character)

    def _create_view(self, window):
        framebuffer = FrameBufferProperties()
        framebuffer.set_rgba_bits(8, 8, 8, 8)
        framebuffer.set_depth_bits(24)
        self.buffer = window.make_texture_buffer("character-preview", 512, 512,
                                                 fbp=framebuffer)
        if self.buffer is None:
            return
        self.buffer.set_sort(window.get_sort() - 1)
        self.buffer.set_clear_color((0, 0, 0, 0))
        self.buffer.set_clear_color_active(True)
        lens = OrthographicLens()
        lens.set_film_size(2.57)
        camera = self.scene.attach_new_node(Camera("picker-camera", lens))
        camera.node().set_scene(self.scene)
        camera.set_pos(-2.8, 4.7, 2.05)
        camera.look_at(0, 0, .28)
        self.buffer.make_display_region().set_camera(camera)
        ambient = AmbientLight("preview-fill")
        ambient.set_color((.59, .66, .72, 1))
        self.scene.set_light(self.scene.attach_new_node(ambient))
        sun = DirectionalLight("preview-sun")
        sun.set_color((.70, .62, .52, 1))
        light = self.scene.attach_new_node(sun)
        light.set_pos(-3, 5, 6)
        light.look_at(0, 0, 0)
        self.scene.set_light(light)
        _island(self.scene.attach_new_node("miniature-island"))
        shadow = make_disc(self.scene, "preview-contact", (0, 0, .068), .24, .002,
                           (.10, .15, .12, .26), sides=18)
        shadow.set_sy(.65)
        shadow.set_transparency(True)
        pedestal = self.scene.attach_new_node("model-pedestal")
        pedestal.set_z(.055)
        self.pedestal = pedestal
        maker = CardMaker("character-preview-card")
        maker.set_frame(-.54, .54, -.37, .71)
        card = self.panel.attach_new_node(maker.generate())
        card.set_texture(self.buffer.get_texture())
        card.set_transparency(TransparencyAttrib.M_alpha)
        card.set_bin("fixed", 0)

    def _select(self, character):
        if self.model is not None:
            self.model.root.remove_node()
        if self.buffer is not None:
            self.model = character.create_model(self.pedestal)
        self.title.setText(character.value)
        self.counter.setText(f"{self.options.index(character) + 1} / {len(self.options)}")

    def _turn(self, direction):
        index = self.options.index(self.app.preferences.character)
        character = self.options[(index + direction) % len(self.options)]
        saved = self.app.select_character(character)
        self._select(character)
        self.notice.setText("" if saved else "Выбор сохранён на время сеанса")

    def resize(self, aspect):
        self.panel.set_pos(aspect - .60, 0, -.30)

    def update(self, dt):
        if self.model is not None and dt > 0:
            self.model.update(dt, 0, True, 0, False, 0, win=False)

    def destroy(self):
        if self.buffer is not None:
            self.buffer.set_active(False)
            self.engine.remove_window(self.buffer)
            self.buffer = None
        if self.model is not None:
            self.model.root.remove_node()
            self.model = None
        self.scene.remove_node()
        self.panel.destroy()

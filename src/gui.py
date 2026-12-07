"""Палитра, шрифт и переиспользуемые компоненты DirectGUI."""

from math import cos, sin, tau

from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (
    CardMaker, Filename, FontPool, Geom, GeomNode, GeomTriangles,
    GeomVertexData, GeomVertexFormat, GeomVertexWriter, TextNode, Vec3,
    VirtualFileMountRamdisk, VirtualFileSystem,
)

from src import settings
from src.geometry import make_mesh
from src.results import Medal


INK = (0.033, 0.061, 0.101, 0.97)
CARD = (0.073, 0.126, 0.178, 1.0)
LINE = (0.16, 0.28, 0.36, 1.0)
TEXT = (0.94, 0.98, 1.0, 1.0)
MUTED = (0.70, 0.81, 0.88, 1.0)
TEAL = (0.38, 0.91, 0.81, 1.0)
GOLD = (1.0, 0.79, 0.38, 1.0)
WARNING = (1.0, 0.61, 0.44, 1.0)
MEDAL_COLORS = {
    Medal.BRONZE: (0.91, 0.56, 0.36, 1.0),
    Medal.SILVER: (0.80, 0.90, 0.98, 1.0),
    Medal.GOLD: GOLD,
}
BUTTON_COLORS = {
    "standard": (CARD, (0.11, 0.29, 0.34, 1), (0.13, 0.26, 0.33, 1), CARD),
    "primary": (TEAL, (0.25, 0.72, 0.64, 1), (0.64, 1, 0.91, 1), LINE),
    "danger": ((0.30, 0.15, 0.17, 1), (0.51, 0.22, 0.21, 1),
               (0.41, 0.19, 0.19, 1), CARD),
}


def load_ui_font():
    path = settings.ASSET_DIRECTORY / "fonts/NotoSans-Regular.ttf"
    data = path.read_bytes()
    vfs = VirtualFileSystem.get_global_ptr()
    mount = VirtualFileMountRamdisk()
    # Panda3D читает TTF из памяти независимо от пути проекта в Windows.
    directory = "/obstacle-run-ui"
    name = Filename(f"{directory}/{path.name}")
    name.set_binary()
    if not vfs.mount(mount, directory, 0):
        raise OSError("Не удалось подготовить загрузку шрифта интерфейса")
    try:
        if not vfs.write_file(name, data, False):
            raise OSError("Не удалось передать шрифт интерфейса в Panda3D")
        font = FontPool.load_font(name.get_fullpath())
        if font is None or not font.is_valid():
            raise OSError(f"Не удалось загрузить шрифт {path.name}")
        return font
    finally:
        vfs.unmount(mount)


def format_time(elapsed: float | None) -> str:
    if elapsed is None:
        return "—"
    ticks = int(elapsed * 100 + 1e-8)
    minutes, rest = divmod(ticks, 6000)
    seconds, fraction = divmod(rest, 100)
    return f"{minutes:02d}:{seconds:02d}.{fraction:02d}"


def rectangle(parent, bounds, color=INK):
    maker = CardMaker("panel")
    maker.set_frame(*bounds)
    node = parent.attach_new_node(maker.generate())
    node.set_color(*color)
    node.set_transparency(True)
    node.set_bin("fixed", 0)
    return node


class Widgets:
    def __init__(self, font, sound=None) -> None:
        self.font = font
        self.sound = sound

    def label(self, parent, value, x, z, size, *, color=TEXT,
              align=TextNode.A_left, wrap=None, layer=1):
        widget = OnscreenText(
            parent=parent, text=value, font=self.font, pos=(x, z),
            scale=size, fg=color, align=align, wordwrap=wrap, mayChange=True,
        )
        widget.set_bin("fixed", layer)
        return widget

    def button(self, parent, title, action, x, z, width, *, style="standard",
               align=TextNode.A_center, height=0.11, size=0.048):
        primary = style == "primary"
        fg = INK if primary else TEXT
        anchor = 0.10 if align == TextNode.A_left else width / 2
        def click():
            if self.sound is not None:
                self.sound("ui_click")
            action()

        button = DirectButton(
            parent=parent, text=title, text_font=self.font, text_scale=size,
            text_fg=fg, text_align=align, text_pos=(anchor, -size * 0.34),
            frameColor=BUTTON_COLORS[style], relief=DGG.FLAT,
            frameSize=(0, width, -height / 2, height / 2), pos=(x, 0, z),
            sortOrder=2, pressEffect=False, rolloverSound=None,
            clickSound=None, command=click,
        )
        if self.sound is not None:
            button.bind(DGG.ENTER, lambda _event: self.sound("ui_hover"))
        return button


def shade(parent, left_alpha: float, right_alpha: float):
    """Двухмерная подложка сохраняет видимой игровую сцену."""
    vertex_format = GeomVertexFormat.get_v3c4()
    data = GeomVertexData("menu-shade", vertex_format, Geom.UH_static)
    vertex = GeomVertexWriter(data, "vertex")
    color = GeomVertexWriter(data, "color")
    for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        vertex.add_data3(x, 0, z)
        alpha = left_alpha if x < 0 else right_alpha
        color.add_data4(*INK[:3], alpha)
    faces = GeomTriangles(Geom.UH_static)
    faces.add_vertices(0, 1, 2)
    faces.add_vertices(0, 2, 3)
    geom = Geom(data)
    geom.add_primitive(faces)
    node = GeomNode("menu-shade")
    node.add_geom(geom)
    result = parent.attach_new_node(node)
    result.set_transparency(True)
    result.set_bin("fixed", -5)
    return result


def medal_badge(parent, medal: Medal, x: float, z: float, size: float):
    root = parent.attach_new_node("medal")
    root.set_pos(x, 0, z)
    root.set_scale(size)
    metal = MEDAL_COLORS[medal]
    dark = (*[v * 0.62 for v in metal[:3]], 1.0)
    ribbon = (0.25, 0.65, 0.64, 1.0)
    for points in (
        [(-0.49, 0.98), (-0.07, 0.98), (-0.07, 0.14), (-0.36, 0.09)],
        [(0.07, 0.98), (0.49, 0.98), (0.36, 0.09), (0.07, 0.14)],
    ):
        _shape(root, points, ribbon, 1)
    for radius, fill, layer in ((0.61, dark, 2), (0.52, metal, 3),
                                (0.41, dark, 4), (0.38, metal, 5)):
        _shape(root, [(radius * cos(tau * i / 12), radius * sin(tau * i / 12))
                      for i in range(12)], fill, layer)
    points = [(0, 0.27), (0.22, 0), (0, -0.27), (-0.22, 0)]
    _shape(root, points, INK, 6)
    _shape(root, [(x * 0.57, z * 0.57) for x, z in points], metal, 7)
    return root


def _shape(parent, points, color, layer):
    vertices = [Vec3(x, 0, z) for x, z in points]
    faces = [tuple(range(len(vertices)))]
    node = make_mesh(parent, "icon", (0, 0, 0), vertices, faces, color)
    node.set_two_sided(True)
    node.set_bin("fixed", layer)

"""Параметры рендеринга Panda3D и обратимый выбор видеорежима."""

from dataclasses import dataclass

from panda3d.core import AntialiasAttrib, ClockObject, GraphicsWindow
from panda3d.core import WindowProperties

from src import settings
from src.preferences import Preferences, Quality, VideoMode


WINDOW_SIZES = (
    (800, 600), (960, 540), (1024, 768), (1280, 720), (1280, 800),
    (1366, 768), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160),
)
QUALITY_RANGES = {
    Quality.LOW: (24, 82, 105),
    Quality.MEDIUM: (38, 158, 225),
    Quality.HIGH: (54, 206, 270),
}


@dataclass
class VideoTrial:
    previous: VideoMode
    candidate: Preferences
    remaining: float = settings.VIDEO_PREVIEW_SECONDS
    startup: bool = False


class Display:
    def __init__(
        self, window, pipe, lens, render, fog, clock, visual_layers=(),
    ) -> None:
        self.window = window
        self.pipe = pipe
        self.lens = lens
        self.render = render
        self.fog = fog
        self.clock = clock
        self.visual_layers = visual_layers
        self.desktop_size = settings.WINDOW_SIZE
        if self.native:
            self.desktop_size = (pipe.get_display_width(),
                                 pipe.get_display_height())

    @property
    def native(self) -> bool:
        return isinstance(self.window, GraphicsWindow)

    def current_mode(self) -> VideoMode:
        if not self.native:
            return VideoMode()
        current = self.window.get_properties()
        return VideoMode(
            (current.get_x_size(), current.get_y_size()),
            current.get_fullscreen(),
        )

    def resolutions(self, fullscreen: bool) -> tuple[tuple[int, int], ...]:
        if not self.native:
            return WINDOW_SIZES
        desk_width, desk_height = self.desktop_size
        info = self.pipe.get_display_information()
        modes = set()
        if info is not None:
            for index in range(info.get_total_display_modes()):
                width = info.get_display_mode_width(index)
                height = info.get_display_mode_height(index)
                if width >= 640 and height >= 480:
                    modes.add((width, height))
        if min(self.desktop_size) > 0:
            modes.add(self.desktop_size)
        if not fullscreen:
            modes.update(WINDOW_SIZES)
            modes = {(w, h) for w, h in modes if w <= desk_width
                     and h <= desk_height} or set(WINDOW_SIZES)
        return tuple(sorted(modes)) or (self.current_mode().size,)

    def request(self, mode: VideoMode) -> None:
        self.window.clear_rejected_properties()
        properties = WindowProperties()
        properties.set_size(*mode.size)
        properties.set_fullscreen(mode.fullscreen)
        if not mode.fullscreen:
            properties.set_origin(-2, -2)
        self.window.request_properties(properties)

    def rejected(self) -> bool:
        props = self.window.get_rejected_properties()
        return props.has_size() or props.has_fullscreen()

    def apply_quality(self, quality: Quality, shadows=None, particles=None) -> None:
        near_fog, far_fog, far_clip = QUALITY_RANGES[quality]
        self.fog.set_linear_range(near_fog, far_fog)
        if self.lens is not None:
            self.lens.set_near_far(0.15, far_clip)
        samples = (self.window.get_fb_properties().get_multisamples()
                   if self.window else 0)
        antialias = AntialiasAttrib.M_none
        if quality is Quality.HIGH and samples > 0:
            antialias = AntialiasAttrib.M_multisample
        self.render.set_antialias(antialias)
        if self.visual_layers:
            lighting, environment, effects = self.visual_layers
            lighting.set_quality(shadows or quality)
            environment.set_quality(quality, shadows=shadows)
            effects.set_quality(particles or quality)

    def apply_fps_limit(self, cap: int) -> None:
        if self.native:
            if cap:
                self.clock.set_frame_rate(cap)
                self.clock.set_mode(ClockObject.M_limited)
            else:
                self.clock.set_mode(ClockObject.M_normal)

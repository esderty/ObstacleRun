"""Сборка приложения Panda3D и игровой цикл."""

from dataclasses import dataclass, replace
from math import ceil
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from direct.task.Task import Task
from panda3d.core import (
    ClockObject,
    GraphicsWindow,
    Point3,
    Vec3,
    WindowProperties,
    load_prc_file_data,
)

from src import settings
from src.audio import GameAudio
from src.campaign import CampaignStore, Catalog
from src.camera import CameraMode, CameraRig
from src.hardware import inspect_graphics, inspect_system, select_pipeline
from src.display import Display
from src.effects import Effect, Effects
from src.environment import Sky
from src.gui import load_ui_font
from src.level import Level
from src.lighting import SHADOW_MASK, SceneLight
from src.menus import Menus
from src.obstacles import Pendulum
from src.occlusion import CameraOcclusion
from src.pads import PadKind
from src.player import Player
from src.platforms import MovingPlatform
from src.preferences import PreferencesStore
from src.progress import RunProgress
from src.results import FinishResult, Records, RecordStore
from src.screens import Screen, Screens
from src.ui import HUD


@dataclass
class Death:
    falling: bool
    elapsed: float = 0.0


class ObstacleRun(ShowBase):
    def __init__(
        self, *, window_type: str | None = None,
        record_path: Path | None = None,
        previous_record_path: Path | None = None,
        route08_path: Path | None = None,
        preferences_path: Path | None = None,
        audio_enabled: bool | None = None,
        safe_render: bool = False,
        benchmark_pipeline: str | None = None,
    ) -> None:
        project = settings.PROJECT_DIRECTORY
        preference_store = PreferencesStore(
            preferences_path or project / "settings.json",
        )
        preferences = preference_store.load()
        width, height = settings.WINDOW_SIZE
        native = window_type not in ("none", "offscreen")
        if native and not preference_store.path.exists():
            preferences = replace(preferences, performance=replace(
                preferences.performance, automatic=True,
            ))
        self.hardware = inspect_system()
        self.safe_render = safe_render or preferences.performance.safe_render
        pipeline = select_pipeline(benchmark_pipeline, safe=self.safe_render)
        self._use_audio = native if audio_enabled is None else audio_enabled
        samples = 4 if native else 0
        load_prc_file_data(
            "Obstacle Run configuration",
            f"window-title {settings.WINDOW_TITLE}\n"
            f"win-size {width} {height}\n"
            f"sync-video {int(preferences.vsync)}\n"
            f"framebuffer-multisample {int(native)}\n"
            f"multisamples {samples}\n"
            f"threading-model {pipeline}\n"
            "audio-library-name p3openal_audio",
        )
        super().__init__(windowType=window_type)
        self.graphics = inspect_graphics(self.win.get_gsg() if self.win else None,
                                         self.hardware.adapters)
        self.pipeline = self.graphics_engine.get_threading_model()
        self._frame_meter = None
        self._meter_time = 0.0
        self._meter_frames = 0
        self.disable_mouse()
        self.catalog = Catalog()
        self.level_id = self.catalog.first
        course = self.catalog.courses[self.level_id]
        self.biome = self.catalog.biomes[course.biome]
        self.set_background_color(*self.biome.style.get("sky_color", settings.SKY_COLOR))
        self.lighting = SceneLight(self.render, self.win)
        self.lighting.set_style(self.biome.style)
        self.fog = self.lighting.fog
        self.level = Level(self.render, course, self.biome)
        self.level.environment.exclude_from_shadows(SHADOW_MASK)
        self.player = Player(self.render, self.level.start)
        self.player.respawn(self.level.spawn, self.level.start)
        self.audio = GameAudio(self, self.player.root, preferences.audio,
                               self._use_audio)
        self._register_audio_sources()
        self.effects = Effects(self.render)
        self.sky = Sky(self.render, self.biome.style) if self.camera is not None else None
        if self.sky is not None:
            self.sky.root.hide(SHADOW_MASK)
        self._dust_delay = self._portal_delay = self._victory_remaining = 0.0
        self._fall_cued = False
        self._at_gate = False
        self.death: Death | None = None
        self.progress = RunProgress()
        if record_path is None:
            record_path = project / "campaign-save.json"
            previous_record_path = previous_record_path or project / "records.json"
            route08_path = route08_path or project / "records-route-08.json"
        self.store = CampaignStore(record_path, route08_path)
        self.profile = self.store.load()
        self.previous_records = (RecordStore(previous_record_path).load()
                                 if previous_record_path is not None
                                 else Records())
        self.result: FinishResult | None = None
        self.new_level: str | None = None
        camera_node = self.camera or self.render.attach_new_node("camera-rig")
        finish_y = self.level.finish.platform.origin[1]
        self.camera_rig = CameraRig(
            camera_node, self.player.position, finish_y, self.camLens,
        )
        self.occlusion = None
        self.hud = None
        self.menus = None
        if self.camera is not None:
            self.camLens.set_fov(settings.CAMERA_FOV)
            self._font = load_ui_font()
            self._build_hud()
            self.menus = Menus(self.aspect2d, self.render2d, self._font, self.audio.ui)
            self.menus.resize(self.get_aspect_ratio())

        self.pressed_keys: set[str] = set()
        self.jump_requested = False
        self._interact_held = False
        self._mouse_state: bool | None = None
        self._pointer_center: tuple[int, int] | None = None
        self.clock = ClockObject.get_global_clock()
        display = Display(
            self.win, self.pipe, self.camLens, self.render, self.fog,
            self.clock,
            (self.lighting, self.level.environment, self.effects),
        )
        self.app = Screens(self, display, preference_store, preferences,
                           self.menus)
        self.camera_rig.update_menu(0.0)
        self.app.start()
        self._bind_controls()
        self.task_mgr.add(self._update, "obstacle-run-update")

    @property
    def records(self) -> Records:
        return self.profile.records.get(self.level.course.record_key, Records())

    def clear_records(self, level_id: str) -> bool:
        key = self.catalog.courses[level_id].record_key
        old = self.profile.records.pop(key, None)
        if self.store.save(self.profile):
            return True
        if old is not None:
            self.profile.records[key] = old
        return False

    def _build_hud(self) -> None:
        if self.hud is not None:
            self.hud.destroy()
        self.hud = HUD(
            self.a2dTopLeft, self.a2dTopCenter, self.a2dTopRight,
            self.a2dBottomCenter, self._font, len(self.level.checkpoints),
            len(self.level.coins), len(self.level.course.goals), self.level.key_ids,
            self.level.course.generator_ids,
            bool(self.level.mechanisms and self.level.mechanisms.levers),
        )
        self.hud.resize(self.get_aspect_ratio())

    def load_level(self, level_id: str) -> None:
        if level_id == self.level_id:
            return
        course = self.catalog.courses[level_id]
        biome = self.catalog.biomes[course.biome]
        level = Level(self.render, course, biome)
        level.environment.exclude_from_shadows(SHADOW_MASK)
        self.audio.clear_emitters()
        self.effects.clear()
        if self.occlusion is not None:
            self.occlusion.close()
            self.occlusion = None
        self.level.close()
        self.level, self.level_id = level, level_id
        if self.biome != biome:
            self.biome = biome
            self.lighting.set_style(biome.style)
            self.set_background_color(*biome.style.get("sky_color", settings.SKY_COLOR))
            if self.sky is not None:
                self.sky.root.remove_node()
                self.sky = Sky(self.render, biome.style)
                self.sky.root.hide(SHADOW_MASK)
        self.app.display.visual_layers = (self.lighting, level.environment, self.effects)
        self.app.apply_preset()
        self._register_audio_sources()
        if self.hud is not None:
            self._build_hud()

    def createBaseAudioManagers(self) -> None:
        # ShowBase вызывает этот метод при запуске. Фоновые тесты идут без звука.
        if self._use_audio:
            super().createBaseAudioManagers()

    def _register_audio_sources(self) -> None:
        if self.audio.spatial is None:
            return
        level = self.level
        for streak, width, _ in level.environment.streams:
            source = streak.get_parent().attach_new_node("waterfall-audio")
            source.set_z(-width * .20)
            self.audio.add_emitter("waterfall", source)
        for platform in level.dynamic_platforms:
            if isinstance(platform, MovingPlatform):
                self.audio.add_emitter("moving_platform", platform.root)
        for beam in level.beams:
            self.audio.add_emitter("beam_loop", beam.pivot)
        for pendulum in level.pendulums:
            self.audio.add_emitter("pendulum_loop", pendulum.weight)
        gate = level.finish.root.attach_new_node("arch-audio")
        gate.set_z(1.15)
        self.audio.add_emitter("portal_loop", gate)

    def _bind_controls(self) -> None:
        for key in settings.MOVEMENT_KEYS:
            self.accept(key, self._press_movement_key, [key])
            self.accept(f"{key}-up", self.pressed_keys.discard, [key])
        self.accept("space", self._request_jump)
        self.accept("e", self._interact)
        self.accept("e-up", self._release_interaction)
        self.accept("r", self.app.request_restart)
        self.accept("escape", self.app.escape)
        self.accept("c", self._cycle_camera)
        self.accept("f", self._center_camera)
        self.accept("mouse3", self._set_camera_drag, [True])
        self.accept("mouse3-up", self._set_camera_drag, [False])
        self.accept("wheel_up", self._zoom_camera, [1])
        self.accept("wheel_down", self._zoom_camera, [-1])

    @property
    def _can_move(self) -> bool:
        return (self.app.current is Screen.PLAYING
                and self.camera_rig.mode is not CameraMode.OVERVIEW
                and self.death is None)

    def _press_movement_key(self, key: str) -> None:
        if self._can_move:
            self.progress.started = True
            self.pressed_keys.add(key)

    def _request_jump(self) -> None:
        if self._can_move:
            self.progress.started = True
            self.jump_requested = True

    def clear_input(self) -> None:
        self.pressed_keys.clear()
        self.jump_requested = False
        self.camera_rig.set_dragging(False)
        self._pointer_center = None
        if self.occlusion is not None:
            self.occlusion.reset()

    def _nearby_lever(self):
        mechanisms = self.level.mechanisms
        if mechanisms is not None and self._can_move:
            x, y, _ = self.player.position
            return mechanisms.nearby_lever(self.player.support, x, y)
        return None

    def _interact(self) -> None:
        if self._interact_held:
            return
        self._interact_held = True
        lever = self._nearby_lever()
        if lever is None:
            return
        self.progress.started = True
        lever.toggle()
        if lever.objective:
            self.progress.objectives.add(lever.objective)
            self.level.finish.set_unlocked(self.level.required <= self.progress.objectives)
        self.progress.notify(lever.hint)
        self.audio.play("checkpoint")

    def _release_interaction(self) -> None:
        self._interact_held = False

    @property
    def orbit_mouse(self) -> bool:
        return (self.app.current is Screen.PLAYING
                and self.camera_rig.mode is CameraMode.ORBIT)

    def sync_pointer(self) -> None:
        if not isinstance(self.win, GraphicsWindow):
            return
        focused = self.win.get_properties().get_foreground()
        capture = (focused and self.app.current is Screen.PLAYING
                   and self.camera_rig.mode.uses_mouse)
        if self._mouse_state == capture:
            return
        self._mouse_state = capture
        self._pointer_center = None
        request = WindowProperties()
        request.set_cursor_hidden(capture)
        request.set_mouse_mode(WindowProperties.M_confined if capture
                               else WindowProperties.M_absolute)
        self.win.request_properties(request)

    def reset_run(self) -> None:
        self.audio.reset_run()
        self.death = None
        self.progress = RunProgress()
        self.result = None
        self.new_level = None
        self.clear_input()
        self.level.reset()
        self.effects.clear()
        self._dust_delay = self._portal_delay = self._victory_remaining = 0.0
        course = self.level.course
        platforms = self.level.platforms
        links = course.links or tuple((i, i + 1) for i in range(len(platforms) - 1))
        self.camera_rig.set_route(self.level.finish.platform.origin[1],
                                  course.layout != "linear", platforms, links,
                                  self.level.dynamic_platforms)
        self._respawn()
        self.camera_rig.reset(self.player.position)
        self.sync_pointer()
        self._refresh_hud(0.0)

    def _respawn(self) -> None:
        self._fall_cued = False
        self._at_gate = False
        last = self.progress.last_checkpoint
        if self.level.mechanisms is not None:
            self.level.mechanisms.restore_section()
        if last is None:
            self.player.respawn(self.level.spawn, self.level.start)
        else:
            checkpoint = self.level.checkpoints[last]
            self.player.respawn(checkpoint.spawn, checkpoint.platform)
        self._align_camera_at_spawn()

    def _align_camera_at_spawn(self) -> None:
        self.camera_rig.anchor_route(self.player.support)
        self.player.heading = self.camera_rig.route_heading
        self.player.traveller.root.set_h(self.player.heading)
        self.camera_rig.snap_to(self.player.position)

    def _cycle_camera(self) -> None:
        if self.app.current is not Screen.PLAYING:
            return
        self.camera_rig.set_dragging(False)
        self.camera_rig.cycle()
        self._pointer_center = None
        if self.occlusion is not None:
            self.occlusion.reset()
        self.sync_pointer()
        if self.camera_rig.mode is CameraMode.OVERVIEW:
            self.pressed_keys.clear()
            self.jump_requested = False

    def _zoom_camera(self, steps: int) -> None:
        if self.app.current is Screen.PLAYING:
            self.camera_rig.zoom(steps)

    def _center_camera(self) -> None:
        if self._can_move:
            self.camera_rig.center()

    def _set_camera_drag(self, held: bool) -> None:
        if self.camera_rig.mode is not CameraMode.FOLLOW or (held and not self._can_move):
            return
        self.camera_rig.set_dragging(held)
        self._pointer_center = None

    def _sample_pointer(self) -> None:
        if not self._mouse_state or not self.camera_rig.reads_pointer:
            return
        properties = self.win.get_properties()
        if (not properties.get_foreground()
                or properties.get_mouse_mode() != WindowProperties.M_confined):
            self._pointer_center = None
            return
        center = (properties.get_x_size() // 2, properties.get_y_size() // 2)
        pointer = self.win.get_pointer(0)
        if not pointer.get_in_window():
            # WGL может пометить указатель как внешний между переносом и событием мыши.
            if self._pointer_center != center and self.win.move_pointer(0, *center):
                self._pointer_center = center
            return
        dx, dy = pointer.get_x() - center[0], pointer.get_y() - center[1]
        if not (dx or dy):
            self._pointer_center = center
            return
        if self.win.move_pointer(0, *center):
            if self._pointer_center == center:
                self.camera_rig.drag(dx, dy)
            self._pointer_center = center
        else:
            self._pointer_center = None

    def windowEvent(self, window: GraphicsWindow) -> None:
        # Штатный обработчик Panda3D следит за закрытием и размером окна.
        super().windowEvent(window)
        if window != self.win or not window.get_properties().get_open():
            return
        if not window.get_properties().get_foreground():
            self.clear_input()
            self._release_interaction()
        self.sync_pointer()
        if self.hud is not None:
            aspect = self.get_aspect_ratio()
            self.hud.resize(aspect)
            self.menus.resize(aspect)

    def finalizeExit(self) -> None:
        self.audio.close()
        self.task_mgr.stop()

    def destroy(self) -> None:
        self.task_mgr.remove("obstacle-run-update")
        self.show_performance_meter(False)
        if hasattr(self, "audio"):
            self.audio.close()
        if self.hud is not None:
            self.hud.destroy()
            self.hud = None
        if self.occlusion is not None:
            self.occlusion.close()
        self.level.close()
        if self.lighting is not None:
            self.lighting.close()
            self.lighting = None
        if self.menus is not None:
            self.menus.destroy()
            self.menus = None
        super().destroy()

    def _update(self, task: Task) -> int:
        frame_time = self.clock.get_dt()
        if frame_time > 0:
            dt = min(frame_time, settings.MAX_FRAME_TIME)
            self.app.tick(frame_time)
            if self.app.current is Screen.PLAYING:
                self._advance_play(dt, frame_time)
            elif self.app.current is Screen.CELEBRATION:
                self._advance_victory(dt)
            elif self.app.shows_demo:
                self.camera_rig.update_menu(dt)
                self._render_art(dt, demo=True)
            elif self.app.current in (Screen.VICTORY, Screen.CAMPAIGN_COMPLETE):
                self._victory_remaining = 0.0
                if self.effects.particles:
                    self.effects.clear()
            self.audio.update(dt)
            if self._frame_meter is not None:
                self._meter_time += frame_time
                self._meter_frames += 1
                if self._meter_time >= .25:
                    fps = self._meter_frames / self._meter_time
                    self._frame_meter.setText(f"{fps:.0f} FPS  ·  {1000 / fps:.1f} мс")
                    self._meter_time = 0.0
                    self._meter_frames = 0
        return task.cont

    def show_performance_meter(self, enabled):
        if enabled and self.hud is not None and self._frame_meter is None:
            from direct.gui.OnscreenText import OnscreenText
            from panda3d.core import TextNode

            self._frame_meter = OnscreenText(
                parent=self.a2dTopRight, pos=(-.07, -.15), scale=.041,
                align=TextNode.A_right, font=self._font, fg=(1, 1, 1, 1),
                shadow=(0, 0, 0, 1), mayChange=True,
            )
        elif not enabled and self._frame_meter is not None:
            self._frame_meter.destroy()
            self._frame_meter = None
            self._meter_time = 0.0
            self._meter_frames = 0

    def _advance_play(self, dt: float, frame_time: float) -> None:
        self._sample_pointer()
        active = self.camera_rig.mode is not CameraMode.OVERVIEW or (
            self.death is not None
        )
        if active:
            self.level.animate_coins(dt)
            if self.progress.started:
                self._simulate(dt, frame_time)
            if self.death is None:
                self._animate_player(dt)
            self.level.animate_details(dt)
        self.camera_rig.update(self.player.position, dt, self.player.support)
        self._render_art(dt if active else 0.0)
        if (self.camLens is not None and self.death is None
                and self.camera_rig.mode is not CameraMode.OVERVIEW):
            if self.occlusion is None:
                self.occlusion = CameraOcclusion(self.level)
            self.occlusion.update(self.camera_rig.node, self.camLens,
                                  self.player.position, self.player.support, dt)
        self._refresh_hud(dt if active else 0.0)

    def _render_art(self, dt: float, *, demo: bool = False) -> None:
        camera = self.camera_rig.node
        if self.sky is not None:
            eye = camera.get_pos()
            self.sky.center(eye)
            self.level.environment.update(dt, eye)
            focus = Point3(0, 14, 1) if demo else self.player.position
            self.lighting.update(focus + Vec3(0, 2.8, 0), self.player.position,
                                 self.level.platforms)
        self.effects.update(dt, camera, draw=self.sky is not None)

    def _animate_player(self, dt: float) -> None:
        distance, landed = self.player.animate(dt)
        self.audio.footsteps(self.player.traveller.stride, self.player.grounded,
                             distance > .0001, landed)
        origin = self.player.position + Vec3(0, 0, .04)
        self._dust_delay -= dt
        if landed and self.player.grounded:
            self.effects.emit(Effect.LAND, origin)
            self.audio.play("land")
        elif (self.player.grounded and distance > .012
              and self._dust_delay <= 0):
            dust = Effect.BOOST if self.player.boost_remaining else Effect.DUST
            self.effects.emit(dust, origin)
            self._dust_delay = .098 if dust is Effect.BOOST else .125
        finish = self.level.finish
        gate = finish.root.get_pos(self.render)
        self._portal_delay -= dt
        if finish.unlocked and (origin - gate).length_squared() < 196 and self._portal_delay <= 0:
            self.effects.emit(Effect.PORTAL, gate)
            self._portal_delay = .20

    def _advance_victory(self, dt: float) -> None:
        self._victory_remaining = max(0, self._victory_remaining - dt)
        self.player.animate(dt, win=True)
        self.camera_rig.update_victory(self.player.position, dt)
        self._render_art(dt)
        if self._victory_remaining <= 1e-8:
            self._victory_remaining = 0.0
            self.effects.clear()
            self.app.victory()

    def _simulate(self, dt: float, frame_time: float) -> None:
        dx = dy = 0
        for key in self.pressed_keys:
            key_x, key_y = settings.MOVEMENT_KEYS[key]
            dx += key_x
            dy += key_y
        jump = self.jump_requested
        self.jump_requested = False

        # Настилы, игрок и препятствия используют одни физические подшаги.
        steps = ceil(dt / settings.MAX_PHYSICS_STEP)
        step_time, timer_step = dt / steps, frame_time / steps
        movement = self.camera_rig.movement(dx, dy)
        for index in range(steps):
            respawned = self._step(
                step_time, timer_step, movement, jump and index == 0,
            )
            if respawned:
                movement = 0, 0
            if self.progress.finished:
                break

    def _refresh_hud(self, dt: float) -> None:
        if self.hud is not None:
            self.hud.update(
                self.progress, self.camera_rig.mode,
                self.player.boost_remaining, dt, self._nearby_lever() is not None,
            )

    def _step(
        self, dt: float, timer_step: float, movement: tuple[float, float],
        jump: bool,
    ) -> bool:
        self.progress.elapsed += timer_step
        self.progress.notice_remaining = max(
            0.0, self.progress.notice_remaining - dt,
        )
        on_drop = self._platform_drop if self.audio.available else None
        self.level.update(dt, self.player.bounds, on_drop)
        mechanisms = self.level.mechanisms
        surface = (0.0, 0.0)
        if mechanisms is not None:
            mechanisms.advance(dt, self.player.bounds, self.progress.objectives,
                               self._mechanism_warning if self.audio.available else None,
                               self.player.support)
            belt = mechanisms.conveyors.get(self.player.support)
            if belt is not None:
                surface = belt.velocity
        if self.death is not None:
            self._advance_death(dt)
            return True
        solids = mechanisms.solids if mechanisms is not None else ()
        wind = (mechanisms.wind_at(self.player.bounds, self.player.grounded and not jump)
                if mechanisms is not None else (0, 0))
        blocked = self.player.step(dt, movement, jump, self.level.platforms,
                                   solids, surface, wind)
        if self.player.jumped:
            self.audio.play("jump")
        body = self.player.bounds
        if mechanisms is not None:
            for deck in mechanisms.heated:
                deck.advance(dt, self.player.support, body)
        hazard = None if blocked else self.level.hit_hazard(body)
        if blocked or hazard is not None:
            if blocked or hazard not in self.level.hazards:
                self.audio.play("impact")
            elif isinstance(hazard, Pendulum):
                self.audio.play("pendulum_hit")
            else:
                self.audio.play("beam_hit")
            self._begin_death(falling=False)
            return True
        if not self._fall_cued and body.minimum[2] < settings.AUDIO_FALL_HEIGHT:
            self._fall_cued = True
            self.audio.play("fall")
        if body.minimum[2] < settings.FALL_LIMIT:
            self._begin_death(falling=True)
            return True

        support = self.player.support
        if support in self.level.contact_falling and support.arm():
            self.audio.play("platform_warning")
        for index, checkpoint in enumerate(self.level.checkpoints):
            if support is not checkpoint.platform:
                continue
            if self.progress.activate(index):
                if mechanisms is not None and mechanisms.sections:
                    mechanisms.section = index
                checkpoint.set_active(True)
                self.effects.emit(Effect.CHECKPOINT, self.player.position)
                self.audio.play("checkpoint")

        x, y, _ = self.player.position
        pad = self.level.pads.get(support)
        if pad is not None and not pad.contains(x, y):
            pad = None
        if self.player.apply_pad(pad):
            pad.flash()
            spring = pad.kind is PadKind.SPRING
            effect = Effect.SPRING if spring else Effect.BOOST
            self.effects.emit(effect, self.player.position)
            self.audio.play("spring" if spring else "boost")
        self.progress.coins += self.level.collect_coins(
            body, self._play_coin,
        )
        if mechanisms is not None:
            if support in mechanisms.hints and support not in mechanisms.shown_hints:
                mechanisms.shown_hints.add(support)
                self.progress.notify(mechanisms.hints[support])
            for plate in mechanisms.plates:
                if plate.touch(support, x, y):
                    self.progress.notify(plate.hint)
                    self.audio.play("platform_warning")
        if self._course_objectives(support, x, y):
            return True
        finish = self.level.finish
        reached = finish.reached(support, x, y)
        if reached and not finish.unlocked and not self._at_gate:
            found = len(self.progress.objectives & self.level.required)
            total = len(self.level.required)
            if self.level.required <= self.level.course.generator_ids:
                label = "Генераторы"
            else:
                label = "Ключи" if self.level.required <= self.level.key_ids else "Маяки"
            self.progress.notify(f"Финиш закрыт · {label}: {found}/{total}")
        self._at_gate = reached
        if reached and finish.unlocked:
            self.progress.finished = True
            self.pressed_keys.clear()
            after = self.catalog.next(self.level_id)
            open_before = after and self.catalog.available(after, self.profile.completed)
            self.result = self.store.record(self.profile, self.level.course, self.progress)
            if after and not open_before and self.catalog.available(after, self.profile.completed):
                self.new_level = after
            self._victory_remaining = settings.VICTORY_ANIMATION_TIME
            for side in (-1, 1):
                origin = self.player.position + Vec3(side * .75, .48, 1.05)
                self.effects.emit(Effect.WIN, origin)
            self.app.celebrate()
            self.audio.victory(self.result.new_record)
        return False

    def _course_objectives(self, support, x, y) -> bool:
        if not self.level.goals:
            return False
        activated = self.progress.objectives
        for beacon in self.level.goals:
            if beacon.id not in activated and beacon.reached(support, x, y):
                activated.add(beacon.id)
                beacon.set_active(True)
                if beacon.id in self.level.key_ids:
                    self.progress.notify(f"Ключ получен · {beacon.name}")
                else:
                    self.progress.notify(f"{beacon.name} активирован")
                self.effects.emit(Effect.CHECKPOINT, self.player.position)
                self.audio.play("checkpoint")
                for portal in self.level.returns:
                    if portal.goal == beacon.id:
                        portal.show(True)
                self.level.finish.set_unlocked(self.level.required <= activated)
        for portal in self.level.returns:
            if portal.goal in activated and portal.reached(support, x, y):
                self.player.respawn(portal.spawn, portal.destination)
                for index, checkpoint in enumerate(self.level.checkpoints):
                    if portal.destination is checkpoint.platform:
                        self.progress.activate(index)
                        self.progress.last_checkpoint = index
                        break
                self.clear_input()
                self._align_camera_at_spawn()
                self.effects.emit(Effect.RESPAWN, self.player.position)
                self.audio.play("respawn")
                self.progress.notify("Возвращение на центральный остров")
                return True
        return False

    def _begin_death(self, *, falling: bool) -> None:
        if self.death is not None:
            return
        self.death = Death(falling)
        self.progress.started = True
        if falling:
            self.progress.falls += 1
        else:
            self.progress.hits += 1
        self.clear_input()
        self.player.support = None
        self.player.boost_remaining = 0.0
        self.player.traveller.fall_away(0.0, 0.0, falling=falling)

    def _advance_death(self, dt: float) -> None:
        death = self.death
        previous = death.elapsed
        death.elapsed += dt
        vanish = settings.DEATH_VANISH_TIME
        duration = settings.DEATH_TRANSITION_TIME
        traveller = self.player.traveller
        if death.elapsed < vanish:
            traveller.fall_away(dt, death.elapsed / vanish,
                                falling=death.falling)
            if previous < .26 <= death.elapsed:
                origin = traveller.root.get_pos(self.render) + Vec3(0, 0, .6)
                self.effects.emit(Effect.VANISH, origin)
            return
        if previous < vanish:
            self._respawn()
            self.effects.emit(Effect.RESPAWN, self.player.position)
            self.audio.play("respawn")
        appearance = min(1.0, (death.elapsed - vanish) / (duration - vanish))
        traveller.appear(appearance)
        if appearance == 1.0:
            self.death = None

    def _platform_drop(self, platform) -> None:
        if platform.root.get_distance(self.player.root) < 9:
            self.audio.play("platform_drop")

    def _mechanism_warning(self, position) -> None:
        if (self.player.position - Vec3(*position)).length_squared() < 100:
            self.audio.play("platform_warning")

    def _play_coin(self, center) -> None:
        self.effects.emit(Effect.COIN, center)
        self.audio.play("coin")

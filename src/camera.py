"""Режимы обзора и преобразование ввода в направление движения."""

from dataclasses import dataclass
from enum import Enum
from math import atan2, copysign, cos, degrees, exp, hypot, radians, sin, sqrt

from panda3d.core import NodePath, Point3, Vec3

from src import settings


class CameraMode(Enum):
    # Имена ключей сохраняются для профилей предыдущих версий.
    FOLLOW = "Умная камера"
    ORBIT = "Свободная камера"
    ISOMETRIC = "Изометрия"
    OVERVIEW = "Обзор"

    @property
    def uses_mouse(self) -> bool:
        return self in (CameraMode.FOLLOW, CameraMode.ORBIT)


@dataclass(frozen=True)
class SmartCameraSettings:
    height: float = 1.0
    fov: int = settings.SMART_CAMERA_FOV
    turn_speed: float = 1.0
    return_delay: float = settings.SMART_CAMERA_RETURN
    adaptive: bool = True
    auto_turn: bool = True


class CameraRig:
    def __init__(
        self, node: NodePath, position: Point3, finish_y: float, lens=None,
    ) -> None:
        self.node = node
        self.lens = lens
        self.finish_y = finish_y
        self.turning_route = False
        self.route_heading = 0.0
        self._outgoing = {}
        self._incoming = {}
        self._unstable = frozenset()
        self._support = None
        self._backtracking = False
        self._reset_branch()
        self.configure(CameraMode.FOLLOW, settings.CAMERA_MOUSE_SENSITIVITY,
                       False, 1.0)
        self.menu_time = 0.0
        self.reset(position)

    def configure(
        self, mode: CameraMode, sensitivity: float,
        invert: bool, distance: float, smart=SmartCameraSettings(),
    ) -> None:
        self.default_mode = mode
        self.sensitivity = sensitivity
        self.invert = invert
        self.distance = distance
        self.smart = smart
        if hasattr(self, "mode"):
            self._set_fov()
        if not smart.adaptive and hasattr(self, "_framing"):
            self._framing = self._framing_candidate = 1.0

    def reset(self, position: Point3) -> None:
        self.mode = self.default_mode
        self.yaw = settings.CAMERA_ORBIT_YAW
        self.elevation = settings.CAMERA_ORBIT_ELEVATION
        self._zoom = dict.fromkeys(CameraMode, 1.0)
        self.snap_to(position)

    def set_route(self, finish_y, turning, platforms, links, unstable=()):
        self.finish_y = finish_y
        self.turning_route = turning
        self._support = None
        self._backtracking = False
        self.route_heading = 0.0
        self._unstable = frozenset(unstable)
        self._outgoing = {platform: [] for platform in platforms}
        self._incoming = {platform: [] for platform in platforms}
        for source, target in links:
            a, b = platforms[source], platforms[target]
            self._outgoing[a].append(b)
            self._incoming[b].append(a)

    def anchor_route(self, support):
        """На старте и после переноса используем ориентир текущей площадки."""
        self._support = support
        self._backtracking = False
        self._reset_branch()
        targets = self._targets(support)
        if len(targets) == 1:
            self._aim_at(support, targets[0])
        elif self._incoming.get(support):
            self.route_heading = self._bearing(self._incoming[support][0], support)
        else:
            self.route_heading = 0.0

    def _reset_branch(self):
        self._target = None
        self._branch_candidate = None
        self._branch_time = 0.
        self._pace = Vec3()

    def _targets(self, support):
        links = self._incoming if self._backtracking else self._outgoing
        return [target for target in links.get(support, ())
                if getattr(target, "bounds", True) is not None]

    def _aim_at(self, support, target):
        self._target = target
        dx, dy = (b - a for a, b in zip(support.origin[:2], target.origin[:2]))
        if hypot(dx, dy) > .1:
            self.route_heading = self._bearing(support, target)

    @staticmethod
    def _bearing(source, target):
        x, y = source.origin[:2]
        tx, ty = target.origin[:2]
        return degrees(atan2(x - tx, ty - y))

    def _follow_route(self, support):
        if support is None or support is self._support:
            return
        previous, self._support = self._support, support
        if previous is None:
            self.anchor_route(support)
            return
        self._reset_branch()
        outgoing = self._outgoing.get(support, ())
        incoming = self._incoming.get(support, ())
        if previous in outgoing:
            self._backtracking = True
        elif previous in incoming:
            self._backtracking = False
        candidates = self._targets(support)
        if len(candidates) == 1:
            self._aim_at(support, candidates[0])
        elif self._manual is None:
            self.route_heading = self._view_angles()[0]

    def _select_branch(self, position, support, dt, *, moving_by_choice):
        if self._target is not None and getattr(self._target, "bounds", True) is not None:
            return
        self._target = None
        candidates = self._targets(support)
        if len(candidates) == 1:
            self._aim_at(support, candidates[0])
            return
        if not moving_by_choice or not candidates:
            return
        origin = Point3(*support.origin)
        offset = position - origin
        offset.z = 0
        pace = Vec3(self._pace.x, self._pace.y, 0)
        choice = None
        if offset.length() >= .85 and pace.length() >= .65:
            offset.normalize()
            pace.normalize()
            scores = []
            for candidate in candidates:
                direction = Point3(*candidate.origin) - origin
                direction.z = 0
                if direction.normalize():
                    scores.append((min(direction.dot(offset), direction.dot(pace)), candidate))
            scores.sort(key=lambda result: result[0], reverse=True)
            if (scores and scores[0][0] >= .77 and
                    (len(scores) == 1 or scores[0][0] - scores[1][0] >= .20)):
                choice = scores[0][1]
        # После явного выбора не пересчитываем направление по изменённому ракурсу.
        self._branch_time = self._branch_time + dt if choice is self._branch_candidate else 0.
        self._branch_candidate = choice
        if choice is not None and self._branch_time >= .16:
            self._aim_at(support, choice)

    @property
    def reads_pointer(self) -> bool:
        return (self.mode is CameraMode.ORBIT or
                (self.mode is CameraMode.FOLLOW and self._dragging))

    def set_dragging(self, held: bool) -> None:
        if self._dragging and not held and self._manual is not None:
            self._manual_left = self.smart.return_delay
        self._dragging = held

    def cycle(self) -> None:
        modes = tuple(CameraMode)
        self.mode = modes[(modes.index(self.mode) + 1) % len(modes)]
        if self.mode is CameraMode.FOLLOW:
            self.center()
        self._set_fov()

    def drag(self, dx: int, dy: int) -> None:
        if not self.reads_pointer or not (dx or dy):
            return
        direction = -1 if self.invert else 1
        if self.mode is CameraMode.ORBIT:
            sensitivity = self.sensitivity
            low, high = settings.CAMERA_ORBIT_LIMITS
            self.yaw = (self.yaw + dx * sensitivity) % 360
            target = self.elevation + dy * sensitivity * direction
            self.elevation = min(high, max(low, target))
        elif self.mode is CameraMode.FOLLOW:
            heading, pitch = self._manual or self._view_angles()
            # У свободной камеры yaw описывает орбиту, а heading — угол взгляда.
            heading = (heading - dx * self.sensitivity) % 360
            pitch += dy * self.sensitivity * direction
            self._manual = (heading, max(10., min(65., pitch)))
            self._centering = False

    def center(self):
        if self.mode is CameraMode.FOLLOW:
            self._manual = None
            self._manual_left = 0.
            self._centering = True

    def _view_angles(self):
        offset = self._eye - self._focus
        return (degrees(atan2(offset.x, -offset.y)),
                degrees(atan2(offset.z, hypot(offset.x, offset.y))))

    def zoom(self, steps: int) -> None:
        if self.mode is not CameraMode.OVERVIEW:
            low, high = settings.CAMERA_ZOOM_LIMITS
            distance = self._zoom[self.mode] * 0.90 ** steps
            self._zoom[self.mode] = min(high, max(low, distance))

    def movement(self, dx: int, dy: int) -> tuple[float, float]:
        if self.mode is CameraMode.OVERVIEW:
            return 0.0, 0.0
        orientation = self.node.get_quat(self.node.get_top())
        forward = orientation.get_forward()
        forward.z = 0
        if forward.length_squared() < 1e-6:
            # У вертикальной камеры азимут сохраняет экранный вектор вправо.
            right = orientation.get_right()
            forward = Vec3(-right.y, right.x, 0)
        forward.normalize()
        length = max(1.0, hypot(dx, dy))
        return ((forward.y * dx + forward.x * dy) / length,
                (-forward.x * dx + forward.y * dy) / length)

    def snap_to(self, position: Point3) -> None:
        self._dragging = False
        self._manual = None
        self._manual_left = 0.
        self._centering = False
        self._motion_origin = Point3(position)
        self._motion_support = None
        self._framing = self._framing_candidate = 1.
        self._framing_time = 0.
        self._eye, self._focus = self._pose(position)
        self._set_fov()
        self._place()

    def update(self, position: Point3, dt: float, support=None) -> None:
        self._follow_route(support)
        if self.mode is CameraMode.FOLLOW and dt > 0:
            self._update_smart(position, support, dt)
            return
        self._motion_origin = Point3(position)
        eye, focus = self._pose(position)
        self._blend(eye, focus, dt)

    def _ground_heading(self, support):
        if support is None or self._target is None or support in self._unstable:
            return self.route_heading
        width, depth = support.size
        if min(width, depth) >= settings.SMART_CAMERA_TIGHT_WIDTH:
            return self.route_heading
        dx, dy = (b - a for a, b in zip(support.origin[:2], self._target.origin[:2]))
        # Продолговатый мост задаёт ось, даже если следующий настил немного сбоку.
        if depth >= 1.65 * width and abs(dy) > .1 and abs(dy) >= 1.65 * abs(dx):
            return 0. if dy > 0 else 180.
        if width >= 1.65 * depth and abs(dx) > .1 and abs(dx) >= 1.65 * abs(dy):
            return -90. if dx > 0 else 90.
        return self.route_heading

    def _update_smart(self, position, support, dt):
        self._set_fov()
        grounded = support is not None or self._support is None
        same_ground = support is not None and support is self._motion_support
        surface = getattr(support, "traction", None)
        moving_by_choice = (same_ground and support not in self._unstable
                            and getattr(surface, "kind", None) != "ice")
        if moving_by_choice and self._target is None:
            velocity = (position - self._motion_origin) / dt
            self._pace += (velocity - self._pace) * (1 - exp(-8 * dt))
        else:
            self._pace = Vec3()
            self._branch_candidate = None
            self._branch_time = 0.
        if support is not None:
            self._select_branch(position, support, dt, moving_by_choice=moving_by_choice)
        self._motion_origin = Point3(position)
        self._motion_support = support

        if not self._dragging:
            self._manual_left = max(0., self._manual_left - dt)
        if self.smart.auto_turn and grounded and not self._dragging and self._manual_left == 0:
            self._manual = None
        heading, pitch = self._view_angles()
        turn_rate = settings.SMART_CAMERA_TURN_RATE
        yaw_limit = settings.SMART_CAMERA_MAX_YAW * self.smart.turn_speed
        if self._manual is not None:
            heading, pitch = self._manual
            turn_rate = settings.SMART_CAMERA_MOUSE_RATE
            yaw_limit = None
        elif self._centering or (self.smart.auto_turn and grounded and not self._dragging):
            heading, pitch = self._ground_heading(support), None
        else:
            # В прыжке продолжаем сопровождать позицию с прежним азимутом.
            pitch = None

        self._adapt_frame(support, dt)
        eye, focus = self._smart_pose(position, heading, pitch)
        self._blend(eye, focus, dt, turn_rate, yaw_limit)
        if self._centering:
            yaw, _ = self._view_angles()
            if abs((yaw - heading + 180) % 360 - 180) <= .6:
                self._centering = False

    def _adapt_frame(self, support, dt):
        if not self.smart.adaptive:
            self._framing = 1.
            return
        if support is None:
            return
        target = self._target
        factor = 1.
        if target is not None:
            dx, dy, rise = (b - a for a, b in zip(support.origin, target.origin))
            distance = hypot(dx, dy)
            if distance:
                widths = getattr(support, "size", (3., 3.))
                next_widths = getattr(target, "size", (3., 3.))
                spans = (abs(dx) * (widths[0] + next_widths[0]) +
                         abs(dy) * (widths[1] + next_widths[1])) / (2 * distance)
                if distance - spans > 1.1 or abs(rise) > 1.6 or target in self._unstable:
                    factor = 1.08
        if factor != self._framing_candidate:
            self._framing_candidate = factor
            self._framing_time = 0.
        else:
            self._framing_time += dt
            if self._framing_time >= settings.SMART_CAMERA_FRAME_DELAY:
                self._framing = factor

    def _blend(self, eye, focus, dt, turn_rate=settings.CAMERA_TURN_RATE, yaw_limit=None):
        # Экспоненциальная интерполяция сохраняет темп при разном FPS.
        blend = 1.0 - exp(-settings.CAMERA_FOLLOW_RATE * dt)
        old = self._eye - self._focus
        new = eye - focus
        old_yaw = atan2(old.y, old.x)
        new_yaw = atan2(new.y, new.x)
        turn = (new_yaw - old_yaw + radians(180)) % radians(360) - radians(180)
        step = turn * (1.0 - exp(-turn_rate * dt))
        if yaw_limit is not None:
            step = copysign(min(abs(step), radians(yaw_limit) * dt), step)
        yaw = old_yaw + step
        pitch = atan2(old.z, hypot(old.x, old.y))
        pitch += (atan2(new.z, hypot(new.x, new.y)) - pitch) * blend
        distance = old.length() + (new.length() - old.length()) * blend
        self._focus += (focus - self._focus) * blend
        planar = distance * cos(pitch)
        self._eye = self._focus + Vec3(planar * cos(yaw), planar * sin(yaw),
                                      distance * sin(pitch))
        self._place()

    def update_menu(self, dt: float) -> None:
        self.menu_time += dt
        phase = self.menu_time * 0.25
        self._eye = Point3(10 + 3 * sin(phase), -8 + 1.5 * cos(phase), 6.65)
        self._focus = Point3(-3.9, 15.0, 0.9)
        self._set_fov(demo=True)
        self._place()

    def update_victory(self, position, dt):
        self._set_fov(demo=True)
        focus = position + Vec3(0, .45, 1.12)
        self._blend(position + Vec3(3.0, -5.7, 2.45), focus, dt)

    def _pose(self, position: Point3) -> tuple[Point3, Point3]:
        if self.mode is CameraMode.FOLLOW:
            return self._smart_pose(position, self.route_heading, None)
        if self.mode is CameraMode.OVERVIEW:
            if self.turning_route:
                focus = position + Vec3(0, 0, .5)
                return focus + Vec3(44, -49, 67), focus
            route_y = min(self.finish_y - 32, max(33, position.y + 20))
            focus = Point3(0, route_y, position.z + 0.5)
            return focus + Vec3(47, -38, 70), focus

        zoom = self._zoom[self.mode] * self.distance
        if self.mode is CameraMode.ORBIT:
            radius = 8.6 * zoom
            elevation = radians(self.elevation)
            ground_distance = radius * cos(elevation)
            height = radius * sin(elevation)
            yaw = radians(self.yaw)
            focus = position + Vec3(0, 0, 1.0)
        else:
            yaw = radians(-45)
            ground_distance = 15.5 * zoom
            height = ground_distance / sqrt(2)
            focus = position + Vec3(0, 1.0, 0.2)
        offset = Vec3(-sin(yaw) * ground_distance,
                      -cos(yaw) * ground_distance, height)
        return focus + offset, focus

    def _smart_pose(self, position, heading, pitch):
        yaw = radians(heading)
        forward = Vec3(-sin(yaw), cos(yaw), 0)
        zoom = self._zoom[CameraMode.FOLLOW] * self.distance * self._framing
        target = self._target
        # Подъём цели ограничен относительно текущей высоты, в том числе на лифте.
        rise = 0.
        if target is not None and pitch is None:
            relative = Point3(*target.origin) - position
            if relative.dot(forward) >= -.35:
                rise = max(-.45, min(1.05, relative.z * .24))
        look_z = settings.SMART_CAMERA_LOOK_Z + rise
        lead = settings.SMART_CAMERA_LEAD
        back = settings.SMART_CAMERA_BACK * zoom
        height = settings.SMART_CAMERA_HEIGHT * zoom * self.smart.height + rise
        focus = position + forward * lead + Vec3(0, 0, look_z)
        horizontal, vertical = back + lead, height - look_z
        if pitch is not None:
            radius = hypot(horizontal, vertical)
            angle = radians(pitch)
            horizontal, vertical = radius * cos(angle), radius * sin(angle)
        return focus - forward * horizontal + Vec3(0, 0, vertical), focus

    def _set_fov(self, *, demo=False):
        if self.lens is not None:
            smart = self.mode is CameraMode.FOLLOW and not demo
            fov = self.smart.fov if smart else settings.CAMERA_FOV
            if abs(self.lens.get_hfov() - fov) > .01:
                self.lens.set_fov(fov)

    def _place(self) -> None:
        self.node.set_pos(self._eye)
        self.node.look_at(self._focus)

"""Режимы обзора и преобразование ввода в направление движения."""

from enum import Enum
from math import atan2, cos, degrees, exp, hypot, radians, sin, sqrt

from panda3d.core import NodePath, Point3, Vec3

from src import settings


class CameraMode(Enum):
    FOLLOW = "Следование"
    ORBIT = "Вращение"
    ISOMETRIC = "Изометрия"
    OVERVIEW = "Обзор"


class CameraRig:
    def __init__(
        self, node: NodePath, position: Point3, finish_y: float,
    ) -> None:
        self.node = node
        self.finish_y = finish_y
        self.turning_route = False
        self.route_heading = 0.0
        self._outgoing = {}
        self._incoming = {}
        self._support = None
        self._backtracking = False
        self.configure(CameraMode.FOLLOW, settings.CAMERA_MOUSE_SENSITIVITY,
                       False, 1.0)
        self.menu_time = 0.0
        self.reset(position)

    def configure(
        self, mode: CameraMode, sensitivity: float,
        invert: bool, distance: float,
    ) -> None:
        self.default_mode = mode
        self.sensitivity = sensitivity
        self.invert = invert
        self.distance = distance

    def reset(self, position: Point3) -> None:
        self.mode = self.default_mode
        self.yaw = settings.CAMERA_ORBIT_YAW
        self.elevation = settings.CAMERA_ORBIT_ELEVATION
        self._zoom = dict.fromkeys(CameraMode, 1.0)
        self.snap_to(position)

    def set_route(self, finish_y, turning, platforms, links):
        self.finish_y = finish_y
        self.turning_route = turning
        self._support = None
        self._backtracking = False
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
        targets = self._outgoing.get(support, ())
        if targets:
            self.route_heading = self._bearing(support, targets[0])
        elif self._incoming.get(support):
            self.route_heading = self._bearing(self._incoming[support][0], support)
        else:
            self.route_heading = 0.0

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
        outgoing = self._outgoing.get(support, ())
        incoming = self._incoming.get(support, ())
        if previous in outgoing:
            self._backtracking = True
        elif previous in incoming:
            self._backtracking = False
        candidates = incoming if self._backtracking else outgoing
        if len(candidates) == 1:
            self.route_heading = self._bearing(support, candidates[0])
        elif not candidates:
            self.route_heading = self._bearing(previous, support)
        # На развилке сохраняем ракурс, пока игрок выбирает ветку.

    def cycle(self) -> None:
        modes = tuple(CameraMode)
        self.mode = modes[(modes.index(self.mode) + 1) % len(modes)]

    def drag(self, dx: int, dy: int) -> None:
        if self.mode is CameraMode.ORBIT:
            sensitivity = self.sensitivity
            low, high = settings.CAMERA_ORBIT_LIMITS
            self.yaw = (self.yaw + dx * sensitivity) % 360
            direction = -1 if self.invert else 1
            target = self.elevation + dy * sensitivity * direction
            self.elevation = min(high, max(low, target))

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
        self._eye, self._focus = self._pose(position)
        self._place()

    def update(self, position: Point3, dt: float, support=None) -> None:
        self._follow_route(support)
        eye, focus = self._pose(position)
        self._blend(eye, focus, dt)

    def _blend(self, eye, focus, dt):
        # Экспоненциальная интерполяция сохраняет темп при разном FPS.
        blend = 1.0 - exp(-settings.CAMERA_FOLLOW_RATE * dt)
        old = self._eye - self._focus
        new = eye - focus
        old_yaw = atan2(old.y, old.x)
        new_yaw = atan2(new.y, new.x)
        turn = (new_yaw - old_yaw + radians(180)) % radians(360) - radians(180)
        yaw = old_yaw + turn * (1.0 - exp(-settings.CAMERA_TURN_RATE * dt))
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
        self._place()

    def update_victory(self, position, dt):
        focus = position + Vec3(0, .45, 1.12)
        self._blend(position + Vec3(3.0, -5.7, 2.45), focus, dt)

    def _pose(self, position: Point3) -> tuple[Point3, Point3]:
        zoom = self._zoom[self.mode] * self.distance
        if self.mode is CameraMode.FOLLOW:
            yaw = radians(self.route_heading)
            forward = Vec3(-sin(yaw), cos(yaw), 0)
            _, back, height = settings.CAMERA_OFFSET
            _, lead, look_height = settings.CAMERA_FOCUS
            return (position + (forward * back + Vec3(0, 0, height)) * zoom,
                    position + forward * lead + Vec3(0, 0, look_height))
        if self.mode is CameraMode.OVERVIEW:
            if self.turning_route:
                focus = position + Vec3(0, 0, .5)
                return focus + Vec3(44, -49, 67), focus
            route_y = min(self.finish_y - 32, max(33, position.y + 20))
            focus = Point3(0, route_y, position.z + 0.5)
            return focus + Vec3(47, -38, 70), focus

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

    def _place(self) -> None:
        self.node.set_pos(self._eye)
        self.node.look_at(self._focus)

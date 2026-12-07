"""Режимы обзора и преобразование ввода в направление движения."""

from enum import Enum
from math import cos, exp, radians, sin, sqrt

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

    def set_route(self, finish_y, turning, heading=0.0):
        self.finish_y = finish_y
        self.turning_route = turning
        self.route_heading = heading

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
        if self.mode is CameraMode.FOLLOW:
            return dx, dy
        # W следует горизонтальной проекции взгляда, D — вправо от неё.
        forward = self.node.get_quat().get_forward()
        forward.z = 0
        if not forward.normalize():
            return dx, dy
        return (forward.y * dx + forward.x * dy,
                -forward.x * dx + forward.y * dy)

    def snap_to(self, position: Point3) -> None:
        self._eye, self._focus = self._pose(position)
        self._place()

    def update(self, position: Point3, dt: float, heading=None) -> None:
        if self.turning_route and heading is not None:
            turn = (heading - self.route_heading + 180) % 360 - 180
            self.route_heading += turn * (1.0 - exp(-dt * 3.2))
        eye, focus = self._pose(position)
        self._blend(eye, focus, dt)

    def _blend(self, eye, focus, dt):
        # Экспоненциальная интерполяция сохраняет темп при разном FPS.
        blend = 1.0 - exp(-settings.CAMERA_FOLLOW_RATE * dt)
        self._eye += (eye - self._eye) * blend
        self._focus += (focus - self._focus) * blend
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
            yaw = radians(self.route_heading) if self.turning_route else 0
            c, s = cos(yaw), sin(yaw)
            def rotate(offset):
                x, y, z = offset
                return Vec3(c * x - s * y, s * x + c * y, z)
            return (position + rotate(settings.CAMERA_OFFSET) * zoom,
                    position + rotate(settings.CAMERA_FOCUS))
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

"""Типы настроек и отдельный файл профиля игры."""

import json
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

from src import settings
from src.camera import CameraMode, SmartCameraSettings
from src.character import Character
from src.storage import write_json


class Quality(Enum):
    LOW = "Низкое"
    MEDIUM = "Среднее"
    HIGH = "Высокое"


@dataclass(frozen=True)
class VideoMode:
    size: tuple[int, int] = settings.WINDOW_SIZE
    fullscreen: bool = False


@dataclass(frozen=True)
class AudioPreferences:
    master: int = 80
    music: int = 55
    effects: int = 80
    ambience: int = 55
    interface: int = 65
    muted: bool = False

    @classmethod
    def from_json(cls, data) -> "AudioPreferences":
        if not isinstance(data, dict):
            return cls()
        defaults = asdict(cls())
        for field in defaults:
            value = data.get(field)
            if field == "muted":
                if type(value) is bool:
                    defaults[field] = value
            elif type(value) is int and 0 <= value <= 100:
                defaults[field] = value
        return cls(**defaults)


@dataclass(frozen=True)
class PerformancePreferences:
    automatic: bool = False
    calibration: str = ""
    meter: bool = False
    shadows: Quality | None = None
    particles: Quality | None = None
    safe_render: bool = False

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict):
            return cls()
        flags = {name: data.get(name) is True for name in ("automatic", "meter", "safe_render")}
        calibration = data.get("calibration")
        flags["calibration"] = calibration if isinstance(calibration, str) else ""
        for name in ("shadows", "particles"):
            value = data.get(name)
            flags[name] = Quality.__members__.get(value) if isinstance(value, str) else None
        return cls(**flags)

    def to_json(self):
        data = asdict(self)
        for name in ("shadows", "particles"):
            quality = getattr(self, name)
            data[name] = quality.name if quality is not None else None
        return data


@dataclass(frozen=True)
class Preferences:
    video: VideoMode = VideoMode()
    vsync: bool = True
    fps_limit: int = 0
    quality: Quality = Quality.MEDIUM
    sensitivity: float = settings.CAMERA_MOUSE_SENSITIVITY
    invert_y: bool = False
    camera_distance: float = 1.0
    camera_mode: CameraMode = CameraMode.FOLLOW
    audio: AudioPreferences = AudioPreferences()
    smart_camera: SmartCameraSettings = SmartCameraSettings()
    performance: PerformancePreferences = PerformancePreferences()
    character: Character = Character.TRAVELLER


def _read_smart_camera(data) -> SmartCameraSettings:
    if not isinstance(data, dict):
        return SmartCameraSettings()
    fields = {
        "height": settings.CAMERA_HEIGHTS,
        "fov": settings.CAMERA_FIELDS_OF_VIEW,
        "turn_speed": settings.CAMERA_TURN_SPEEDS,
        "return_delay": settings.CAMERA_RETURN_DELAYS,
    }
    valid = {}
    for field, options in fields.items():
        value = data.get(field)
        if type(value) in (float, int) and value in options:
            valid[field] = options[options.index(value)]
    for field in ("adaptive", "auto_turn"):
        if type(data.get(field)) is bool:
            valid[field] = data[field]
    return SmartCameraSettings(**valid)


class PreferencesStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Preferences:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                return Preferences()
            width, height = data["resolution"]
            fullscreen, vsync, invert = (data[key] for key in (
                "fullscreen", "vsync", "invert_y",
            ))
            fps, sensitivity, distance = (data[key] for key in (
                "fps_limit", "sensitivity", "camera_distance",
            ))
            if (type(width) is not int or type(height) is not int
                    or not 640 <= width <= 16384 or not 480 <= height <= 8640
                    or any(type(flag) is not bool for flag in (
                        fullscreen, vsync, invert,
                    ))
                    or type(fps) is not int or fps not in settings.FPS_LIMITS
                    or type(sensitivity) not in (int, float)
                    or sensitivity not in settings.MOUSE_SENSITIVITIES
                    or type(distance) not in (int, float)
                    or distance not in settings.CAMERA_DISTANCES):
                return Preferences()
            character = data.get("character")
            return Preferences(
                VideoMode((width, height), fullscreen), vsync, fps,
                Quality[data["quality"]], sensitivity, invert, distance,
                CameraMode[data["camera_mode"]],
                AudioPreferences.from_json(data.get("audio")),
                _read_smart_camera(data.get("smart_camera")),
                PerformancePreferences.from_json(data.get("performance")),
                Character.__members__.get(character, Character.TRAVELLER)
                if isinstance(character, str) else Character.TRAVELLER,
            )
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            return Preferences()

    def save(self, preferences: Preferences) -> bool:
        return write_json(self.path, {
            "version": 1,
            "resolution": preferences.video.size,
            "fullscreen": preferences.video.fullscreen,
            "vsync": preferences.vsync,
            "fps_limit": preferences.fps_limit,
            "quality": preferences.quality.name,
            "sensitivity": preferences.sensitivity,
            "invert_y": preferences.invert_y,
            "camera_distance": preferences.camera_distance,
            "camera_mode": preferences.camera_mode.name,
            "audio": asdict(preferences.audio),
            "smart_camera": asdict(preferences.smart_camera),
            "performance": preferences.performance.to_json(),
            "character": preferences.character.name,
        })

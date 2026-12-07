"""Настраиваемые параметры первого уровня и управления."""

import sys
from pathlib import Path

WINDOW_TITLE = "Obstacle Run"
VERSION = "0.8.0"
ASSET_DIRECTORY = (
    Path(sys.executable).parent if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
) / "assets"
WINDOW_SIZE = (1280, 720)
SKY_COLOR = (0.66, 0.82, 0.89, 1.0)
SCENERY_SEED = 30905
TERRAIN_BATCH_SIZE = 4
VICTORY_ANIMATION_TIME = 1.20
VIDEO_PREVIEW_SECONDS = 12.0
FPS_LIMITS = (0, 30, 60, 90, 120, 144, 165, 240)
MOUSE_SENSITIVITIES = (0.12, 0.18, 0.24, 0.32, 0.42, 0.55)
CAMERA_DISTANCES = (0.75, 0.90, 1.0, 1.20, 1.40)

AUDIO_FADE_SECONDS = 0.32
AUDIO_SPATIAL_LIMIT = 4
AUDIO_EFFECT_LIMIT = 6
AUDIO_PAUSE_GAIN = 0.42
AUDIO_FALL_HEIGHT = -1.5

MOVE_SPEED = 5.7
STEP_LENGTH = 1.24
DEATH_VANISH_TIME = 0.56
DEATH_TRANSITION_TIME = 0.88
JUMP_SPEED = 8.1
GRAVITY = 19.0
PLAYER_RADIUS = 0.28
PLAYER_HEIGHT = 1.44
SPAWN_POSITION = (0.0, -0.75, 0.0)
FALL_LIMIT = -9.0
MAX_FRAME_TIME = 0.10
MAX_PHYSICS_STEP = 1.0 / 120.0

# Ось (0 — X, 1 — Y, 2 — Z), амплитуда и период в секундах.
# Для переправ добавлены доля остановки у причала и направление первого хода.
PLATFORM_MOTIONS = {
    6: (1, 5.0, 5.4, .11, -1), 8: (2, 2.15, 5.0, .12, -1),
    13: (1, 0.65, 4.0),
    17: (0, 0.72, 4.0), 26: (2, 0.62, 4.1),
    29: (1, 3.30, 5.6, .12, 1), 30: (1, 2.80, 5.6, .12, -1),
    40: (2, 0.54, 3.8), 42: (0, 0.84, 3.7),
}
FALL_WARNING = 1.25
FALL_ACCELERATION = 11.0
FALL_DISTANCE = 5.4
PLATFORM_RECOVERY = 2.8
BEAM_SPEED = 82.0
PENDULUM_PERIOD = 3.4
PENDULUM_SWING = 45.0
CHECKPOINT_NOTICE_TIME = 2.4
SPRING_SPEED = 13.4
BOOST_FACTOR = 1.55
BOOST_DURATION = 2.8
COIN_RADIUS = 0.33
COIN_SPIN_SPEED = 116.0
COIN_BOB_HEIGHT = 0.10
COIN_BOB_PERIOD = 1.8

CAMERA_OFFSET = (2.1, -8.0, 4.0)
CAMERA_FOCUS = (0.0, 2.1, 0.75)
CAMERA_FOLLOW_RATE = 6.5
CAMERA_FOV = 64
CAMERA_ORBIT_YAW = -16.0
CAMERA_ORBIT_ELEVATION = 25.0
CAMERA_ORBIT_LIMITS = (10.0, 67.0)
CAMERA_MOUSE_SENSITIVITY = 0.24
CAMERA_ZOOM_LIMITS = (0.65, 1.55)

# Время, минимум монет, предел падений и предел опасных столкновений.
MEDAL_TARGETS = {
    "gold": (82.0, 18, 1, 1),
    "silver": (115.0, 10, 4, 4),
}

MOVEMENT_KEYS = {"w": (0, 1), "s": (0, -1), "a": (-1, 0), "d": (1, 0)}

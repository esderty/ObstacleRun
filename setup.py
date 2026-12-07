
from setuptools import setup

setup(
    name="ObstacleRun",
    version="0.9.0.1",
    description="3D obstacle course platformer",
    author="Artem Grudin",
    packages=[],

    options={
        "build_apps": {
            "gui_apps": {
                "ObstacleRun": "main.py",
            },

            "platforms": ["win_amd64"],

            "include_patterns": [
                "assets/**",
                "assets/campaign/*.json",
            ],

            "exclude_patterns": [
                "**/__pycache__/**",
                "**/*.pyc",
                "records.json",
                "records-route-08.json",
                "campaign-save.json",
                "campaign-save.json",
                "settings.json",
            ],

            "plugins": [
                "pandagl",
                "p3openal_audio",
            ],

            "log_filename": "$USER_APPDATA/ObstacleRun/output.log",
            "log_append": False,

            "prefer_discrete_gpu": True,
        }
    }
)

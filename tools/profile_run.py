"""Оконный замер игрового кадра с повторяемым вводом и временным профилем."""

import argparse
import ctypes
import inspect
import json
import math
import os
import statistics
import sys
import time
from collections import defaultdict
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panda3d.core import (
    ClockObject, NodePath, PStatClient, PStatCollector, Point3, SceneGraphAnalyzer,
    load_prc_file_data,
)

from src.game import ObstacleRun
from src.occlusion import CameraOcclusion
from src.preferences import Preferences, PreferencesStore, Quality, VideoMode


SECTIONS = {
    "islands-1": 18, "ruins-2": 1, "machines-3": 3, "ice-2": 19,
    "ice-3": 4, "fire-2": 7, "fire-3": 6,
}


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "peak_rss", "rss", "peak_pool", "pool", "peak_nonpaged",
            "nonpaged", "commit", "peak_commit",
        )
    ]


class GpuCounterItem(ctypes.Structure):
    _fields_ = [
        ("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double),
    ]


class GpuLoad:
    def __init__(self):
        self.query = ctypes.c_void_p()
        self.counter = ctypes.c_void_p()
        if sys.platform == "win32":
            self.pdh = ctypes.WinDLL("pdh")
            if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)) == 0:
                status = self.pdh.PdhAddEnglishCounterW(
                    self.query, r"\GPU Engine(*)\Utilization Percentage", 0,
                    ctypes.byref(self.counter),
                )
                if status:
                    self.close()

    def start(self):
        if self.query:
            self.pdh.PdhCollectQueryData(self.query)

    def read(self):
        if not self.query or self.pdh.PdhCollectQueryData(self.query):
            return None
        size, count = wintypes.DWORD(), wintypes.DWORD()
        query = self.pdh.PdhGetFormattedCounterArrayW
        query(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if query(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), buffer):
            return None
        prefix = f"pid_{os.getpid()}_"
        engines = (GpuCounterItem * count.value).from_buffer(buffer)
        values = [entry.value for entry in engines if entry.status in (0, 1)
                  and entry.name and entry.name.startswith(prefix) and "engtype_3D" in entry.name]
        return sum(values) if values else None

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()


def memory_mib():
    if sys.platform != "win32":
        return None
    data = ProcessMemory()
    data.size = ctypes.sizeof(data)
    if ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(-1), ctypes.byref(data), data.size,
    ):
        return round(data.rss / 2**20, 2)
    return None


def percentile(ordered, rank):
    return ordered[math.ceil(rank * len(ordered)) - 1]


def measure(game, name, frames, breakdown, pstats, gpu_load):
    start = time.perf_counter()
    game.load_level(name)
    game.app.play()
    load_ms = (time.perf_counter() - start) * 1000
    platform = game.level.platforms[SECTIONS[name]]
    origin = platform.root.get_pos(game.render)
    game.player.respawn(origin, platform)
    game._align_camera_at_spawn()
    game.progress.started = True
    timings = defaultdict(float)

    def observe(target, method, label):
        original = getattr(target, method)
        collector = PStatCollector(f"App:Obstacle Run:{label}") if pstats else None

        def timed(*args, **kwargs):
            before = time.perf_counter()
            if collector is not None:
                collector.start()
            try:
                return original(*args, **kwargs)
            finally:
                if collector is not None:
                    collector.stop()
                timings[label] += time.perf_counter() - before

        setattr(target, method, timed)
        return target, method

    original_occlusion_update = CameraOcclusion.update
    hooks = []
    if breakdown:
        hooks = [
            observe(game, "_advance_play", "app_play"),
            observe(game, "_simulate", "simulate"),
            observe(game, "_render_art", "art"),
            observe(game, "_refresh_hud", "hud"),
            observe(game.level, "update", "level"),
            observe(game.player, "step", "player"),
            observe(game.audio, "update", "audio"),
            observe(game.effects, "update", "particles"),
            observe(game.level.environment, "update", "environment"),
            observe(game.lighting, "update", "lighting"),
            observe(CameraOcclusion, "update", "occlusion"),
        ]
    times = []
    distance = 0.0
    previous = Point3(game.player.position)
    key = None
    warmup = 48
    # Короткие перемещения с разворотом на той же площадке воспроизводят
    # бег, анимацию, пыль, смену кадра камеры и цикл ловушек.
    period = max(4, min(18, int(min(platform.size) * 3)))
    try:
        for frame in range(frames + warmup):
            incoming = "w" if frame % (period * 2) < period else "s"
            if incoming != key:
                if key:
                    game.messenger.send(f"{key}-up")
                game.messenger.send(incoming)
                key = incoming
            if frame == warmup:
                timings.clear()
                gpu_load.start()
                cpu = time.process_time()
            start = time.perf_counter()
            game.task_mgr.step()
            elapsed = time.perf_counter() - start
            if frame >= warmup:
                times.append(elapsed)
                step = (game.player.position - previous).length()
                if step < 1:
                    distance += step
            previous = Point3(game.player.position)
        cpu = time.process_time() - cpu
    finally:
        for target, method in hooks:
            if target is CameraOcclusion:
                setattr(target, method, original_occlusion_update)
            else:
                delattr(target, method)
        if key:
            game.messenger.send(f"{key}-up")

    ordered = sorted(times)
    worst = max(1, math.ceil(len(times) * .01))
    # В графе Cull учитываются отдельные Geom после отсечения основного вида.
    region = game.cam.node().get_display_region(0)
    visible = NodePath(region.make_cull_result_graph())
    visible_geometry = SceneGraphAnalyzer()
    visible_geometry.add_node(visible.node())
    level_geometry = SceneGraphAnalyzer()
    level_geometry.add_node(game.level.root.node())
    outcome = {
        "level": name, "fps": len(times) / sum(times),
        "low_1": worst / sum(ordered[-worst:]),
        "median_ms": statistics.median(times) * 1000,
        "p95_ms": percentile(ordered, .95) * 1000,
        "p99_ms": percentile(ordered, .99) * 1000,
        "cpu_cores": cpu / sum(times), "gpu_3d_percent": gpu_load.read(),
        "rss_mib": memory_mib(),
        "load_ms": load_ms, "movement": distance,
        "falls": game.progress.falls, "hits": game.progress.hits,
        "geoms": sum(path.node().get_num_geoms() for path in
                     visible.find_all_matches("**/+GeomNode")),
        "triangles": visible_geometry.get_num_tris(),
        "nodes": level_geometry.get_num_nodes(),
    }
    if breakdown:
        outcome["python_ms"] = {
            label: seconds * 1000 / frames for label, seconds in timings.items()
        }
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threading", default="")
    parser.add_argument("--frames", type=int, default=150)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--quality", choices=("LOW", "MEDIUM", "HIGH"), default="MEDIUM")
    parser.add_argument("--size", nargs=2, type=int, default=(1280, 720))
    parser.add_argument("--pstats", action="store_true")
    parser.add_argument("--pstats-port", type=int, default=5185)
    parser.add_argument("--breakdown", action="store_true")
    parser.add_argument("levels", metavar="LEVEL", nargs="*")
    options = parser.parse_args()
    if options.frames < 1 or options.repeat < 1:
        parser.error("--frames and --repeat must be positive")
    if set(options.levels) - SECTIONS.keys():
        parser.error(f"supported levels: {', '.join(SECTIONS)}")
    load_prc_file_data("benchmark", f"threading-model {options.threading}")
    if options.pstats:
        # Загрузка GPU измеряется PDH. Таймеры драйвера могут падать при закрытии WGL.
        load_prc_file_data("profiling", "pstats-gpu-timing false\npstats-tcp-ratio 1")
        if not PStatClient.connect("127.0.0.1", options.pstats_port):
            parser.error("PStats server is not available")
    destination = options.output.resolve()
    with TemporaryDirectory() as work:
        preferences = Path(work) / "settings.json"
        PreferencesStore(preferences).save(replace(
            Preferences(), video=VideoMode(tuple(options.size), False),
            quality=Quality[options.quality], vsync=False,
        ))
        benchmark = {}
        if "benchmark_pipeline" in inspect.signature(ObstacleRun).parameters:
            benchmark["benchmark_pipeline"] = options.threading
        game = ObstacleRun(preferences_path=preferences, record_path=Path(work) / "save.json",
                           **benchmark)
        game.clock.set_mode(ClockObject.M_non_real_time)
        game.clock.set_dt(1 / 60)
        gpu_load = GpuLoad()
        try:
            gsg = game.win.get_gsg()
            results = {
                "renderer": gsg.get_driver_renderer(),
                "pipeline": str(game.graphics_engine.get_threading_model()),
                "size": list(options.size), "quality": options.quality, "runs": [],
            }
            levels = options.levels or list(SECTIONS)
            for attempt in range(options.repeat):
                for name in (levels if attempt % 2 == 0 else reversed(levels)):
                    outcome = measure(game, name, options.frames, options.breakdown,
                                      options.pstats, gpu_load)
                    outcome["window"] = list(game.app.display.current_mode().size)
                    print(json.dumps(outcome), flush=True)
                    results["runs"].append(outcome)
                    if options.pstats:
                        client = PStatClient.get_global_pstats()
                        results["collectors"] = [
                            client.get_collector_fullname(index)
                            for index in range(client.get_num_collectors())
                        ]
                        results["threads"] = [client.get_thread_name(index)
                                              for index in range(client.get_num_threads())]
                    destination.write_text(json.dumps(results, indent=2), encoding="utf-8")
        finally:
            gpu_load.close()
            if options.pstats:
                PStatClient.disconnect()
            game.destroy()


if __name__ == "__main__":
    main()

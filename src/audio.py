"""Музыка, громкость категорий и позиционные источники Panda3D."""

from dataclasses import dataclass
from itertools import chain
from math import pi
from random import Random

from direct.showbase.Audio3DManager import Audio3DManager
from panda3d.core import (
    AudioManager, AudioSound, Filename, NodePath, VirtualFileMountRamdisk,
    VirtualFileSystem,
)

from src import settings
from src.preferences import AudioPreferences


MUSIC = ("menu", "run", "victory")
EFFECTS = (
    "step", "jump", "land", "fall", "respawn", "impact", "coin",
    "checkpoint", "spring", "boost", "platform_warning", "platform_drop",
    "beam_hit", "pendulum_hit", "finish", "medal", "record",
)
INTERFACE = (
    "ui_hover", "ui_click", "ui_open", "ui_confirm", "ui_cancel", "ui_change",
)
SPATIAL = {
    # Макс. расстояние до слушателя и относительная громкость.
    "waterfall": (17., .48), "moving_platform": (8., .38),
    "beam_loop": (9., .38), "pendulum_loop": (10., .41),
    "portal_loop": (12., .45),
}
EFFECT_GAINS = {"step": .42, "land": .67, "fall": .68, "coin": .78}
PRIORITY = {
    "step": 0, "jump": 1, "land": 1, "coin": 1,
    "respawn": 3, "finish": 4, "medal": 4, "record": 4,
}


@dataclass(eq=False)
class Emitter:
    name: str
    node: NodePath
    sound: AudioSound
    distance: float
    gain: float


class GameAudio:
    def __init__(self, base, player: NodePath, preferences: AudioPreferences,
                 enabled: bool) -> None:
        self.preferences = preferences
        self.music = {}
        self.effects = {}
        self.interface = {}
        self.missing = set()
        self.emitters = []
        self.nearby = set()
        self._voices = {}
        self._ui_voice = None
        self._ui_transition = None
        self._wind = None
        self.spatial = None
        self._victory_queue = []
        self._victory_cued = False
        self._victory_elapsed = 0.0
        self._track = None
        self._desired = "menu"
        self._envelope = 0.0
        self._duck = self._duck_target = 1.0
        self._playing = False
        self._stride = 0
        self._step_delay = 0.0
        self._nearby_delay = 0.0
        self._rng = Random(606)
        self._closed = False
        self._mount = None
        self._world = base.render
        manager = base.sfxManagerList[0] if base.sfxManagerList else None
        self.available = bool(enabled and manager and manager.is_valid())
        if not self.available:
            return

        self._manager = manager
        self._music_manager = base.musicManager
        self._vfs = VirtualFileSystem.get_global_ptr()
        if self._music_manager and self._music_manager.is_valid():
            self.music = self._load_group(self._music_manager, "music", MUSIC)
            for name, sound in self.music.items():
                sound.set_loop(name != "victory")
        self.effects = self._load_group(manager, "sounds", EFFECTS)
        self.interface = self._load_group(manager, "sounds", INTERFACE)
        self._wind = self._load(manager, "sounds", "wind")
        if self._wind is not None:
            self._wind.set_loop(True)

        listener = player.attach_new_node("audio-listener")
        listener.set_z(1.0)
        self.spatial = Audio3DManager(manager, listener, self._world)
        self.spatial.set_doppler_factor(0)
        self._listener = listener

    def _load(self, manager, folder, name, positional=False):
        relative = f"{folder}/{name}.wav"
        path = settings.ASSET_DIRECTORY / relative
        if path.is_file():
            filename = Filename.from_os_specific(str(path))
            if not self._vfs.exists(filename):
                filename = self._mount_asset(path)
            if filename is not None:
                sound = manager.get_sound(
                    filename, positional, AudioManager.SM_sample,
                )
                if sound.get_name() and sound.status() != AudioSound.BAD:
                    return sound
        self.missing.add(relative)
        return None

    def _mount_asset(self, path):
        # Упакованный Python и Panda3D могут по-разному видеть пути Windows.
        directory = "/obstacle-run-audio"
        if self._mount is None:
            mount = VirtualFileMountRamdisk()
            if not self._vfs.mount(mount, directory, 0):
                return None
            self._mount = mount
        name = Filename(f"{directory}/{path.name}")
        name.set_binary()
        if not self._vfs.exists(name):
            try:
                if not self._vfs.write_file(name, path.read_bytes(), False):
                    return None
            except OSError:
                return None
        return name

    def _load_group(self, manager, folder, names):
        return {
            name: sound for name in names
            if (sound := self._load(manager, folder, name)) is not None
        }

    def add_emitter(self, name: str, node: NodePath) -> None:
        if self.spatial is None:
            return
        sound = self._load(self._manager, "sounds", name, positional=True)
        if sound is not None:
            distance, gain = SPATIAL[name]
            sound.set_loop(True)
            self.spatial.set_sound_min_distance(sound, 2.5)
            self.spatial.set_sound_max_distance(sound, distance)
            self.emitters.append(Emitter(name, node, sound, distance, gain))

    def _gain(self, category):
        p = self.preferences
        return 0.0 if p.muted else p.master * getattr(p, category) / 10000

    def configure(self, preferences: AudioPreferences) -> None:
        self.preferences = preferences
        self._mix()
        if not self._gain("ambience"):
            self._stop_ambience()
        if not self._gain("interface"):
            self._ui_transition = None
        self._nearby_delay = 0.0

    def scene(self, music: str, playing: bool) -> None:
        self._desired = music
        self._duck_target = (settings.AUDIO_PAUSE_GAIN
                             if music == "run" and not playing else 1.0)
        if self._playing and not playing:
            self._stop_gameplay()
        if self._playing != playing:
            self._nearby_delay = 0.0
        self._playing = playing

    def play(self, name: str) -> None:
        if self._playing:
            self._play_effect(name)

    def _play_effect(self, name):
        sound = self.effects.get(name)
        gain = self._gain("effects")
        if sound is None or not gain or sound.status() == AudioSound.PLAYING:
            return
        self._voices = {
            key: value for key, value in self._voices.items()
            if self.effects[key].status() == AudioSound.PLAYING
        }
        if len(self._voices) >= settings.AUDIO_EFFECT_LIMIT:
            lowest = min(self._voices, key=lambda key: PRIORITY.get(key, 2))
            if PRIORITY.get(lowest, 2) >= PRIORITY.get(name, 2):
                return
            self.effects[lowest].stop()
            del self._voices[lowest]
        level = EFFECT_GAINS.get(name, 1.0)
        if name in ("step", "land"):
            level *= self._rng.uniform(.83, 1.0)
            sound.set_play_rate(self._rng.uniform(.92, 1.08))
        sound.set_volume(gain * level)
        sound.play()
        self._voices[name] = level

    def ui(self, name: str) -> None:
        sound = self.interface.get(name)
        gain = self._gain("interface") * .65
        if sound is None or not gain:
            return
        previous = self._ui_voice
        if previous is not None and previous.status() == AudioSound.PLAYING:
            if name in ("ui_open", "ui_change"):
                self._ui_transition = name
                return
            if name == "ui_hover":
                return
            previous.stop()
        self._ui_transition = None
        sound.set_volume(gain)
        sound.play()
        self._ui_voice = sound

    def footsteps(self, stride, grounded, moving, landed) -> None:
        if not self.available:
            return
        # Ноги меняют опору каждые полпериода анимации бегущего героя.
        half_cycle = int(stride / pi)
        if (grounded and moving and not landed and half_cycle != self._stride
                and self._step_delay <= 0):
            self.play("step")
            self._step_delay = .095
        self._stride = half_cycle

    def preview_effect(self) -> None:
        self._play_effect("coin")

    def cancel_preview(self, preferences: AudioPreferences) -> None:
        self._stop_gameplay()
        self.configure(preferences)

    def victory(self, new_record: bool) -> None:
        if self._victory_cued:
            return
        self._victory_cued = True
        self._play_effect("finish")
        self._victory_queue = [(0.62, "medal")]
        if new_record:
            self._victory_queue.append((1.22, "record"))

    def reset_run(self) -> None:
        self._stop_gameplay()
        self._victory_queue.clear()
        self._victory_cued = False
        self._victory_elapsed = 0.0
        self._step_delay = 0.0
        self._stride = 0
        self._nearby_delay = 0.0

    def clear_emitters(self) -> None:
        self._stop_ambience()
        self.emitters.clear()

    def update(self, dt: float) -> None:
        if not self.available or self._closed:
            return
        self._step_delay -= dt
        self._update_music(dt)
        if (self._ui_transition is not None
                and self._ui_voice.status() != AudioSound.PLAYING):
            self.ui(self._ui_transition)
        if self._victory_queue:
            self._victory_elapsed += dt
            time, name = self._victory_queue[0]
            if self._victory_elapsed >= time:
                self._victory_queue.pop(0)
                self._play_effect(name)
        ambience = self._gain("ambience")
        if self._playing and ambience:
            self._nearby_delay -= dt
            if self._nearby_delay <= 0:
                self._nearby_delay = .10
                if (self._wind is not None
                        and self._wind.status() != AudioSound.PLAYING):
                    self._wind.set_volume(ambience * .27)
                    self._wind.play()
                self._refresh_emitters(ambience)

    def _update_music(self, dt):
        if (self._track == self._desired and self._envelope == 1
                and self._duck == self._duck_target):
            return
        step = dt / settings.AUDIO_FADE_SECONDS
        if self._track != self._desired:
            self._envelope = max(0.0, self._envelope - step)
            if self._envelope == 0:
                old = self.music.get(self._track)
                if old is not None:
                    old.stop()
                self._track = self._desired
                current = self.music.get(self._track)
                if current is not None:
                    current.set_volume(0)
                    current.play()
        else:
            self._envelope = min(1.0, self._envelope + step)
        difference = self._duck_target - self._duck
        self._duck += max(-step, min(step, difference))
        self._mix_music()

    def _mix_music(self):
        track = self.music.get(self._track)
        if track is not None:
            level = .66 if self._track == "victory" else .80
            track.set_volume(self._gain("music") * self._envelope
                             * self._duck * level)

    def _mix(self):
        self._mix_music()
        gain = self._gain("effects")
        for name, level in self._voices.items():
            self.effects[name].set_volume(gain * level)
        if self._ui_voice is not None:
            self._ui_voice.set_volume(self._gain("interface") * .65)
        ambience = self._gain("ambience")
        if self._wind is not None:
            self._wind.set_volume(ambience * .27)
        for emitter in self.nearby:
            emitter.sound.set_volume(ambience * self._emitter_gain(emitter))

    def _emitter_gain(self, emitter):
        distance = emitter.node.get_distance(self._listener)
        fade = max(0.0, min(1.0, (emitter.distance - distance) / 2.5))
        return emitter.gain * fade

    def _refresh_emitters(self, ambience):
        if self.spatial is None:
            return
        options = []
        for emitter in self.emitters:
            distance = emitter.node.get_distance(self._listener)
            if distance < emitter.distance:
                # Удерживаем текущий источник при почти равных расстояниях.
                bias = 1.25 if emitter in self.nearby else 0
                options.append((distance - bias, emitter))
        options.sort(key=lambda item: item[0])
        selected = {emitter for _, emitter
                    in options[:settings.AUDIO_SPATIAL_LIMIT]}
        for emitter in self.nearby - selected:
            emitter.sound.stop()
            self.spatial.detach_sound(emitter.sound)
        for emitter in selected:
            emitter.sound.set_volume(ambience * self._emitter_gain(emitter))
            if emitter not in self.nearby:
                self.spatial.attach_sound_to_object(emitter.sound, emitter.node)
                point = emitter.node.get_pos(self._world)
                emitter.sound.set_3d_attributes(*point, 0, 0, 0)
                emitter.sound.play()
        self.nearby = selected

    def _stop_ambience(self):
        if self._wind is not None:
            self._wind.stop()
        for emitter in self.nearby:
            emitter.sound.stop()
            self.spatial.detach_sound(emitter.sound)
        self.nearby.clear()

    def _stop_gameplay(self):
        for name in self._voices:
            self.effects[name].stop()
        self._voices.clear()
        self._stop_ambience()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.reset_run()
        for sound in chain(self.music.values(), self.interface.values()):
            sound.stop()
        if self.spatial is not None:
            self.spatial.disable()
            self._listener.remove_node()
            self.spatial = None
        self.emitters.clear()
        self.music.clear()
        self.effects.clear()
        self.interface.clear()
        self._wind = self._ui_voice = None
        self._ui_transition = None
        if self._mount is not None:
            self._vfs.unmount(self._mount)
            self._mount = None
        self._manager = self._music_manager = None

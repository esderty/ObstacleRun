"""Создаёт оригинальные WAV для Obstacle Run средствами Python."""

import sys
import wave
from array import array
from math import exp, sin, sqrt, tau
from pathlib import Path
from random import Random


RATE = 22050
ASSETS = Path(__file__).resolve().parents[1] / "assets"


def write(folder, name, *channels):
    target = ASSETS / folder
    target.mkdir(parents=True, exist_ok=True)
    samples = array("h", (
        round(32767 * max(-1, min(1, value)))
        for frame in zip(*channels) for value in frame
    ))
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(target / f"{name}.wav"), "wb") as file:
        file.setparams((len(channels), 2, RATE, 0, "NONE", "not compressed"))
        file.writeframes(samples.tobytes())


def instrument(note, duration, kind):
    frequency = 440 * 2 ** ((note - 69) / 12)
    for i in range(round(duration * RATE)):
        t = i / RATE
        phase = tau * frequency * t
        if kind == "pad":
            envelope = min(1, t / .36, (duration - t) / .56)
            sample = .66 * sin(phase) + .29 * sin(phase * 1.003)
            sample += .07 * sin(2 * phase)
        elif kind == "flute":
            envelope = min(1, t / .065, (duration - t) / .14)
            phase += .12 * sin(tau * 5.2 * t)
            sample = .83 * sin(phase) + .13 * sin(2 * phase)
        else:
            envelope = min(1, t / .012, (duration - t) / .08)
            envelope *= exp(-3.2 * t / duration)
            sample = .79 * sin(phase) + .17 * sin(2 * phase)
            sample += .12 * sin(3.01 * phase) * exp(-12 * t)
        yield sample * envelope


def score(name, bpm, bars, loop=True):
    beat = 60 / bpm
    length = round((4 * len(bars) * beat + (0 if loop else .4)) * RATE)
    left, right = [0.0] * length, [0.0] * length

    def play(offset, note, duration, gain, pan, kind):
        start = round(offset * beat * RATE)
        l_gain, r_gain = gain * sqrt(1 - pan), gain * sqrt(pan)
        for i, sample in enumerate(instrument(note, duration * beat, kind)):
            index = start + i
            if loop:
                index %= length
            elif index >= length:
                break
            left[index] += sample * l_gain
            right[index] += sample * r_gain

    for index, (chord, melody) in enumerate(bars):
        base = index * 4
        for pos, pitch in enumerate(chord):
            play(base, pitch, 4.25 if loop else 3.92,
                 .047 if pos else .063, .31 + .19 * pos, "pad")
        for offset, pitch, duration in melody:
            play(base + offset, pitch, duration, .12, .55, "flute")
            play(base + offset + .17, pitch, min(.65, duration),
                 .043, .22, "pluck")
        rhythm = ((0, 0), (1.5, 1), (2, 2), (3, 1), (3.5, 2))
        if name != "run":
            rhythm = ((0, 1), (1.5, 2), (2.75, 0))
        for offset, pos in rhythm:
            play(base + offset, chord[pos] + 12, 1.15 if loop else .92,
                 .115 if offset == 0 else .085, .27 + .20 * pos, "pluck")
        if name == "run":
            for offset, note in ((0, 33), (1.5, 38), (2.5, 33), (3.5, 42)):
                play(base + offset, note, .25, .085, .47, "pluck")
    write("music", name, left, right)


MENU = (
    ((50, 57, 64), ((.5, 69, 1.2), (2, 73, .8), (3, 76, .9))),
    ((47, 54, 62), ((0, 74, 1.6), (2, 71, 1.5))),
    ((43, 55, 62), ((.5, 69, .9), (1.75, 67, 1.7))),
    ((45, 57, 64), ((0, 64, 1.2), (2, 69, .8), (3, 73, 1.0))),
    ((50, 54, 61), ((0, 76, 1.6), (2.5, 81, .9))),
    ((47, 54, 62), ((0, 78, 1.2), (1.75, 74, .8), (3, 71, .8))),
    ((43, 55, 62), ((.5, 69, .9), (2, 74, 1.5))),
    ((45, 52, 61), ((0, 73, 1.4), (2, 64, 1.4))),
)
RUN = (
    ((47, 54, 62), ((0, 71, .7), (1, 74, .6), (2, 78, 1.2))),
    ((43, 55, 62), ((.5, 76, .6), (1.5, 74, .55), (2.5, 71, .9))),
    ((50, 57, 66), ((0, 69, .8), (1.5, 74, .6), (2.5, 78, 1.1))),
    ((45, 57, 64), ((0, 76, .65), (1, 73, .65), (2, 69, 1.25))),
    ((47, 54, 62), ((0, 74, .65), (1, 78, .65), (2, 81, 1.3))),
    ((43, 55, 62), ((.5, 79, .55), (1.5, 74, .55), (2.5, 71, .95))),
    ((50, 57, 66), ((0, 74, .75), (1.25, 76, .55), (2.5, 78, 1.1))),
    ((45, 52, 61), ((0, 76, .6), (1, 73, .6), (2, 78, .65), (3, 69, .7))),
)
VICTORY = (
    ((43, 55, 62), ((0, 67, .5), (.75, 71, .55), (1.5, 74, .6),
                    (2.5, 79, 1.2))),
    ((50, 54, 69), ((0, 78, .55), (.75, 81, .55), (1.5, 86, 2.2))),
)

# Начальная и конечная частоты (Гц), доля шума, длительность (с).
SWEEPS = {
    "step": (115, 59, .64, .095), "jump": (225, 490, .21, .22),
    "land": (132, 47, .62, .19), "fall": (480, 115, .29, .45),
    "impact": (164, 64, .49, .24), "spring": (235, 805, .10, .34),
    "boost": (147, 465, .45, .34), "platform_drop": (120, 45, .69, .42),
    "beam_hit": (310, 113, .39, .31), "pendulum_hit": (104, 51, .28, .36),
    "ui_hover": (618, 570, .05, .072), "ui_click": (440, 290, .21, .092),
}
# Ноты MIDI и интервал между вступлениями. Каждый сигнал имеет свой рисунок.
CHIMES = {
    "respawn": ((57, 62, 66), .081), "coin": ((78, 85), .062),
    "checkpoint": ((62, 69, 74), .108), "platform_warning": ((62, 61), .14),
    "finish": ((62, 69, 74, 78), .075), "medal": ((74, 78, 81), .082),
    "record": ((66, 73, 78, 85), .086), "ui_open": ((62, 67), .064),
    "ui_confirm": ((69, 76), .070), "ui_cancel": ((67, 62), .078),
    "ui_change": ((64, 66), .046),
}
# Тон, доля шума и амплитуда непрерывной дорожки.
AMBIENCE = {
    "wind": (0, .66, .32), "waterfall": (0, .92, .42),
    "moving_platform": (57, .15, .16), "beam_loop": (83, .30, .17),
    "pendulum_loop": (37, .44, .17), "portal_loop": (147, .055, .15),
}


def effects():
    rng = Random(606)
    for name, (start, end, noise, duration) in SWEEPS.items():
        samples = []
        filtered = 0.0
        for i in range(round(duration * RATE)):
            t = i / RATE
            phase = tau * (start * t + (end - start) * t * t / (2 * duration))
            filtered += .21 * (rng.uniform(-1, 1) - filtered)
            tone = .77 * sin(phase) + .22 * sin(2.07 * phase)
            envelope = min(1, t / .014, (duration - t) / .055)
            envelope *= exp(-2.2 * t / duration)
            samples.append(.70 * envelope * (tone * (1 - noise)
                                             + filtered * 2 * noise))
        write("sounds", name, samples)

    for name, (notes, spacing) in CHIMES.items():
        tail = .16 if name.startswith("ui_") else .28
        samples = [0.0] * round((len(notes) * spacing + tail) * RATE)
        for index, note in enumerate(notes):
            start = round(index * spacing * RATE)
            for i, sample in enumerate(instrument(note, tail, "pluck")):
                samples[start + i] += sample * .53
        write("sounds", name, samples)

    for name, (pitch, noise, gain) in AMBIENCE.items():
        # Циклический прогон фильтра убирает скачок на стыке шума.
        duration = 4
        length = duration * RATE
        white = [rng.uniform(-1, 1) for _ in range(length)]
        filtered = 0.0
        speed = .16 if name == "waterfall" else .049
        samples = []
        for i, sample in enumerate(white + white):
            filtered += speed * (sample - filtered)
            if i < length:
                continue
            t = (i - length) / RATE
            phase = tau * pitch * t
            haze = .65 + .22 * sin(tau * t / duration)
            tone = .69 * sin(phase) + .21 * sin(phase * 2) + .08 * sin(
                phase * 3 + .8 * sin(tau * .75 * t)
            )
            samples.append(gain * haze * ((1 - noise) * tone
                                           + noise * filtered * 2))
        write("sounds", name, samples)


if __name__ == "__main__":
    score("menu", 74, MENU)
    score("run", 104, RUN)
    score("victory", 122, VICTORY, loop=False)
    effects()

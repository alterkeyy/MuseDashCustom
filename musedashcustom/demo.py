"""Synthesize a short original timing fixture. No downloaded assets."""

import wave
from pathlib import Path

import numpy as np


def synthesize(path):
    rate = 44100
    grid = rate // 4
    t = np.arange(grid) / rate
    audio = np.zeros(128 * grid)
    for i in range(128):
        if i < 32 and i % 2:
            continue
        pitch = [220, 330, 440, 554.365, 659.255, 554.365, 440, 330][(i // 2) % 8]
        tone = np.sin(2 * np.pi * pitch * t) * np.exp(-10 * t)
        kick = np.sin(2 * np.pi * (51 * t + 2 * (1 - np.exp(-40 * t)))) * np.exp(
            -21 * t
        )
        chime = (
            (np.sin(2 * np.pi * 1760 * t) + np.sin(2 * np.pi * 2640 * t))
            * 0.5
            * np.exp(-34 * t)
        )
        sound = 0.28 * tone + (0.66 * kick if i % 2 == 0 else 0.4 * chime)
        if i >= 96 and i % 4 == 3:
            sound += np.roll(chime, grid // 2) * 0.38
        audio[i * grid : (i + 1) * grid] = sound
    # Legato lines over short drum transients, with space for paired notes.
    for at, hz, length in [
        (4, 494, 1.6),
        (10, 784, 2.1),
        (18, 988, 1.7),
        (26, 587, 2.3),
    ]:
        u = np.arange(int(length * rate)) / rate
        envelope = np.clip(np.minimum(u, length - u) * 15, 0, 1)
        audio[at * rate : at * rate + len(u)] += (
            0.18 * np.sin(2 * np.pi * hz * u) * envelope
        )
    audio = np.clip(audio, -1, 1)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes((audio * 30000).astype("<i2").tobytes())


if __name__ == "__main__":
    synthesize(Path("Orbit.wav"))

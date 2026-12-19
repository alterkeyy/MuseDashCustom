"""Original 24-bar synthesis fixture with 128 → 152 → 128 BPM transitions."""

import wave

import numpy as np

BPM = 128
CHANGES = ((9, 152), (17, 128))


def synthesize(path):
    rate = 44100
    rng = np.random.default_rng(8623)
    bars = []
    # Descending bass roots and an answering arpeggio over the faster bridge.
    for bar in range(24):
        tempo = next(
            (speed for number, speed in reversed(CHANGES) if number <= bar + 1), BPM
        )
        beat = 60 / tempo
        length = round(4 * beat * rate)
        out = np.zeros(length)
        root = (45, 41, 48, 43, 45, 50, 41, 43)[bar % 8]
        steps = (0, 3, 7, 12, 15, 19) if root in (45, 50) else (0, 4, 7, 12, 16, 19)

        def play(pos, duration, midi, amplitude):
            index = round(pos * beat * rate)
            n = min(length - index, round(duration * beat * rate))
            t = np.arange(n) / rate
            freq = 440 * 2 ** ((midi - 69) / 12)
            phase = 2 * np.pi * freq * t
            wavelet = (
                np.sin(phase) + 0.22 * np.sin(phase * 2.004) + 0.07 * np.sin(phase * 3)
            )
            envelope = (
                np.minimum(1, t * 170)
                * np.clip((n / rate - t) * 25, 0, 1)
                * np.exp(-t * 2)
            )
            out[index : index + n] += amplitude * envelope * wavelet

        play(0, 3.9, root, 0.16)
        play(0, 3.9, root + 7, 0.065)
        for i in range(4):
            index = round(i * beat * rate)
            t = np.arange(min(length - index, rate // 4)) / rate
            kick = np.sin(2 * np.pi * (46 * t + 2.5 * (1 - np.exp(-55 * t)))) * np.exp(
                -22 * t
            )
            tap = rng.normal(0, 0.15, len(t)) * np.exp(-35 * t)
            out[index : index + len(t)] += 0.56 * kick + (tap if i % 2 else 0.15 * tap)
            if bar % 4 != 3:
                play(i + 0.5, 0.34, root + 12 + steps[(i + bar) % 5], 0.17)
        if bar % 4 == 3:
            play(0, 3.5, root + 24 + steps[bar % 3], 0.24)
        else:
            stride = 1 if 8 <= bar < 16 else 2
            melody = (3, 2, 1, 4, 5, 3, 2, 4)
            for k in range(0, 16, stride):
                play(
                    k / 4,
                    0.225 * stride,
                    root + 12 + steps[melody[(k + bar) % 8]],
                    0.115,
                )
        bars.append(out)
    audio = np.concatenate(bars)
    end = rate // 2
    audio[-end:] *= np.linspace(1, 0, end)
    with path.open("xb") as stream, wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(
            (audio * (29500 / np.max(np.abs(audio)))).astype("<i2").tobytes()
        )

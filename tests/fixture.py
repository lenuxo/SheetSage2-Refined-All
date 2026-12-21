"""Render a 16-second C–G–Am–F progression with a lead and click."""

import sys
import numpy as np
import soundfile as sf

rate = 44100
wave = np.zeros(16 * rate)
for i in range(32):
    root, third, fifth = [(48, 52, 55), (43, 47, 50), (45, 48, 52), (41, 45, 48)][
        i // 4 % 4
    ]
    t = np.arange(rate // 2) / rate
    chunk = wave[i * len(t) : (i + 1) * len(t)]
    for n in (root, third, fifth, [root, third, fifth, third][i % 4] + 24):
        chunk += (
            0.14 * np.sin(2 * np.pi * 440 * 2 ** ((n - 69) / 12) * t) * np.exp(-6 * t)
        )
    chunk += (
        (0.35 if i % 4 == 0 else 0.18) * np.sin(2 * np.pi * 95 * t) * np.exp(-30 * t)
    )
sf.write(sys.argv[1], np.stack((wave, np.roll(wave, 32)), 1), rate)

"""Measures what a game would hear. Close MemeBoard first, then run:

    .venv\\Scripts\\python check_audio.py

Listens to the real microphone and to CABLE Output at the same time and prints
levels, the delay MemeBoard adds and how well the two match. Saves no sound.
"""
import sys
import time

import numpy as np
import sounddevice as sd

from memeboard import config
from memeboard.core import RATE
from memeboard.engine import Engine, list_devices


def decibels(value):
    return 20 * np.log10(max(float(value), 1e-6))


def record(seconds, mic, cable_out):
    """Both microphones at once, each block stamped with the time it was heard."""
    heard = {"mic": [], "cable": []}

    def listener(name):
        def callback(data, frames, when, status):
            heard[name].append((when.inputBufferAdcTime, data.mean(axis=1)))
        return callback

    shared = sd.WasapiSettings(auto_convert=True)
    streams = [sd.InputStream(device=device, channels=2, samplerate=RATE, blocksize=480, dtype="float32",
                              latency="low", extra_settings=shared, callback=listener(name))
               for name, device in (("mic", mic), ("cable", cable_out))]
    for stream in streams:
        stream.start()
    time.sleep(seconds)
    for stream in streams:
        stream.close()
    start = max(blocks[0][0] for blocks in heard.values())
    result = {}
    for name, blocks in heard.items():
        sound = np.concatenate([block for _, block in blocks])
        result[name] = sound[max(0, round((start - blocks[0][0]) * RATE)):]
    length = min(map(len, result.values()))
    return result["mic"][:length], result["cable"][:length]


def compare(mic, cable):
    """Delay in milliseconds and similarity from 0 to 1."""
    size = 2 * len(mic)
    a, b = mic - mic.mean(), cable - cable.mean()
    match = np.fft.irfft(np.fft.rfft(b, size) * np.conj(np.fft.rfft(a, size)), size)
    window = match[: RATE // 2]
    best = int(np.argmax(np.abs(window)))
    strength = abs(window[best]) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12)
    return best / RATE * 1000, strength


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 12
    saved = config.load()
    engine = Engine()
    engine.voice_gain = 1.0
    engine.start(saved["mic"], saved["phones"])
    cable_out = next(i for i, d in enumerate(sd.query_devices())
                     if d["name"].startswith("CABLE Output") and d["max_input_channels"]
                     and "WASAPI" in sd.query_hostapis(d["hostapi"])["name"])
    time.sleep(1)
    mic, cable = record(seconds, list_devices()["mics"][engine.mic_name], cable_out)
    print(f"microphone: {engine.mic_name}")
    for name, sound in (("microphone", mic), ("game hears", cable)):
        print(f"{name:>11}: peak {decibels(np.max(np.abs(sound))):6.1f} dB, "
              f"average {decibels(np.sqrt(np.mean(sound ** 2))):6.1f} dB")
    delay, strength = compare(mic, cable)
    print(f"added delay {delay:.0f} ms, match {strength:.2f}")
    print(f"gaps {engine.buffer.gaps}, skips {engine.buffer.skips}")
    engine.close()


if __name__ == "__main__":
    main()

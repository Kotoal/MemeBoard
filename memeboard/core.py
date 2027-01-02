"""Sound processing without any devices: loading, mixing, limiting.

Everything inside works at 48 kHz in float32, where 1.0 is full scale.
"""
import math
import threading

import numpy as np
import soundfile as sf

RATE = 48000
FORMATS = ("mp3", "wav", "ogg", "flac")


def resample(data, rate):
    """Convert (samples, channels) from `rate` to RATE through the spectrum."""
    if rate == RATE:
        return data
    common = math.gcd(rate, RATE)
    up, down = RATE // common, rate // common
    # Padding keeps the ratio exact and the transform length easy to split.
    blocks = math.ceil(len(data) / (down * 1024)) * 1024
    length_in, length_out = blocks * down, blocks * up
    wanted = round(len(data) * up / down)
    out = np.empty((wanted, data.shape[1]), np.float32)
    for channel in range(data.shape[1]):
        spectrum = np.fft.rfft(data[:, channel], length_in)
        out[:, channel] = np.fft.irfft(spectrum, length_out)[:wanted] * (up / down)
    return out


def level_out(data, target=0.1, most=4.0):
    """Bring a sound to a common loudness, so no meme is ten times louder."""
    block = RATE // 20
    whole = data[: len(data) // block * block]
    if len(whole) == 0:
        whole = data
        power = np.array([np.mean(whole ** 2)]) if len(whole) else np.zeros(1)
    else:
        power = np.mean(whole.reshape(-1, block * data.shape[1]) ** 2, axis=1)
    loudest = power.max()
    if loudest <= 0:
        return data
    # Pauses must not count, otherwise a short shout would be boosted.
    loudness = math.sqrt(power[power > loudest * 0.01].mean())
    return (data * min(target / loudness, most)).astype(np.float32)


def load_sound(path):
    """Read a file into (samples, 2) at RATE with a common loudness."""
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    if len(data) == 0:
        raise ValueError("В файле нет звука")
    data = data[:, :2] if data.shape[1] >= 2 else np.repeat(data, 2, axis=1)
    return level_out(resample(data, rate))


class Clip:
    """A loaded sound that takes half the memory, because there may be many of them.

    A slice of it is the usual float32, so a player does not see the difference.
    """

    def __init__(self, data):
        self.scale = np.float32(max(float(np.max(np.abs(data), initial=0)), 1e-9) / 32767)
        self.samples = np.round(data / self.scale).astype(np.int16)

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, part):
        return self.samples[part] * self.scale


class MicBuffer:
    """Carries the voice between two devices whose clocks never match exactly.

    The reader goes very slightly faster or slower to keep `target` samples in
    store. Without it the delay would grow or the voice would click.
    """

    def __init__(self, target=1440, capacity=RATE):
        self.target = target
        self.capacity = capacity
        self.most = target + RATE // 10
        self.data = np.zeros(capacity, np.float32)
        self.lock = threading.Lock()
        self.gaps = 0
        self.skips = 0
        self._reset()

    def _reset(self):
        self.written = 0
        self.position = 0.0
        self.average = float(self.target)
        self.playing = False

    def reset(self):
        with self.lock:
            self._reset()

    def write(self, block):
        with self.lock:
            block = block[-self.capacity:]
            where = np.arange(self.written, self.written + len(block)) % self.capacity
            self.data[where] = block
            self.written += len(block)

    def read(self, count):
        with self.lock:
            stored = self.written - self.position
            if not self.playing:
                if stored < max(self.target, count + 2):
                    return np.zeros(count, np.float32)
                self.position = float(self.written - max(self.target, count + 2))
                self.average = stored = self.written - self.position
                self.playing = True
            elif stored > max(self.most, count * 3):
                self.position = float(self.written - max(self.target, count + 2))
                self.average = stored = self.written - self.position
                self.skips += 1
            self.average += 0.02 * (stored - self.average)
            drift = (self.average - self.target) / self.target
            speed = 1.0 + min(max(0.02 * drift, -0.005), 0.005)
            if stored < count * speed + 2:
                self.gaps += 1
                self.playing = False
                return np.zeros(count, np.float32)
            places = self.position + np.arange(count) * speed
            left = places.astype(np.int64)
            part = (places - left).astype(np.float32)
            first = self.data[left % self.capacity]
            second = self.data[(left + 1) % self.capacity]
            self.position += count * speed
            return first + (second - first) * part


class Player:
    """Plays sounds for one output. Pressing a key again starts it over."""

    FADE = RATE // 100

    def __init__(self):
        self.lock = threading.Lock()
        self.active = {}
        self.fading = []

    def play(self, key, data):
        with self.lock:
            self._fade(key)
            self.active[key] = [data, 0]

    def stop(self, key=None):
        """Without a key it stops everything."""
        with self.lock:
            for one in list(self.active) if key is None else [key]:
                self._fade(one)

    def _fade(self, key):
        old = self.active.pop(key, None)
        if old is None:
            return
        data, position = old
        tail = data[position: position + self.FADE]
        if len(tail):
            slope = np.linspace(1, 0, len(tail), dtype=np.float32)[:, None]
            self.fading.append([tail * slope, 0])

    def playing(self):
        with self.lock:
            return set(self.active)

    def progress(self):
        """How much of every playing sound is over, from 0 to 1."""
        with self.lock:
            return {key: position / len(data) for key, (data, position) in self.active.items()}

    def mix(self, count):
        out = np.zeros((count, 2), np.float32)
        with self.lock:
            for key in list(self.active):
                if not self._add(out, self.active[key]):
                    del self.active[key]
            self.fading = [item for item in self.fading if self._add(out, item)]
        return out

    @staticmethod
    def _add(out, item):
        data, position = item
        part = data[position: position + len(out)]
        out[: len(part)] += part
        item[1] = position + len(part)
        return item[1] < len(data)


class Limiter:
    """Turns loud moments down instead of letting them crackle."""

    ATTACK = 48

    def __init__(self, ceiling=0.89, release=0.3):
        self.ceiling = ceiling
        self.release = release
        self.gain = 1.0

    def process(self, block):
        if len(block) == 0:
            return block
        peak = float(np.max(np.abs(block)))
        wanted = self.ceiling / peak if peak > self.ceiling else 1.0
        count = len(block)
        if wanted < self.gain:
            steps = min(self.ATTACK, count)
            gains = np.full(count, wanted, np.float32)
            gains[:steps] = np.linspace(self.gain, wanted, steps, dtype=np.float32)
            self.gain = wanted
        else:
            end = min(wanted, self.gain + count / RATE / self.release)
            gains = np.linspace(self.gain, end, count, dtype=np.float32)
            self.gain = end
        return np.clip(block * gains[:, None], -self.ceiling, self.ceiling)

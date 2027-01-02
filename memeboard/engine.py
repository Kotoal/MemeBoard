"""Connects the microphone, the sounds and the virtual cable.

microphone ──► MicBuffer ──┐
                           ├─► Limiter ──► CABLE Input ──► (game: CABLE Output)
sounds ────► Player ───────┘
sounds ────► Player ─────────► Limiter ──► headphones

The settings of the real microphone are never touched: it is opened the same
way any voice chat opens it.
"""
import time

import numpy as np
import sounddevice as sd

from .core import RATE, Limiter, MicBuffer, Player

BLOCK = RATE // 100
CABLE_NAME = "CABLE Input"


class DeviceError(Exception):
    """A device is missing or cannot be opened. The text is for the user."""


def is_virtual(name):
    return "CABLE" in name or "Voicemeeter" in name or "VB-Audio" in name


def list_devices():
    """Names of microphones and outputs, and which ones Windows uses."""
    api_index, api = next(
        ((i, a) for i, a in enumerate(sd.query_hostapis()) if "WASAPI" in a["name"]),
        (None, None),
    )
    if api is None:
        raise DeviceError("Windows не отдаёт звуковые устройства")
    mics, outputs = {}, {}
    for index, device in enumerate(sd.query_devices()):
        if device["hostapi"] != api_index:
            continue
        if device["max_input_channels"] > 0:
            mics[device["name"]] = index
        if device["max_output_channels"] > 0:
            outputs[device["name"]] = index
    names = {index: name for name, index in {**mics, **outputs}.items()}
    return {
        "mics": {n: i for n, i in mics.items() if not is_virtual(n)},
        "phones": {n: i for n, i in outputs.items() if not is_virtual(n)},
        "cable": next((i for n, i in outputs.items() if n.startswith(CABLE_NAME)), None),
        "default_mic": names.get(api["default_input_device"]),
        "default_phones": names.get(api["default_output_device"]),
    }


def refresh_devices():
    """PortAudio remembers the device list until it is started again."""
    sd._terminate()
    sd._initialize()


class Engine:
    def __init__(self):
        self.voice_gain = 1.0
        self.sound_gain = 0.6
        self.phones_gain = 0.3
        self.phones_muted = False
        self.buffer = MicBuffer()
        self.to_cable = Player()
        self.to_phones = Player()
        self.voice_peak = 0.0
        self.mic_name = self.phones_name = None
        self._streams = []
        self._mic_time = 0.0
        self._phones_open = 1.0
        self._cable_limiter = Limiter()
        self._phones_limiter = Limiter()

    # Sound card callbacks: they run on their own threads and must stay short.

    def _on_mic(self, data, frames, when, status):
        voice = data.mean(axis=1) * self.voice_gain
        self.voice_peak = max(self.voice_peak, float(np.max(np.abs(voice), initial=0)))
        self._mic_time = time.monotonic()
        self.buffer.write(voice)

    def _on_cable(self, out, frames, when, status):
        mixed = self.to_cable.mix(frames) * self.sound_gain
        mixed += self.buffer.read(frames)[:, None]
        out[:] = self._cable_limiter.process(mixed)

    def _on_phones(self, out, frames, when, status):
        # The sound goes on silently, so friends still hear it to the end.
        wanted = 0.0 if self.phones_muted else 1.0
        slope = np.linspace(self._phones_open, wanted, frames, dtype=np.float32)[:, None]
        self._phones_open = wanted
        out[:] = self._phones_limiter.process(self.to_phones.mix(frames) * self.phones_gain * slope)

    def start(self, mic=None, phones=None):
        """Open everything. Missing or unknown names mean the Windows default."""
        self.close()
        devices = list_devices()
        if devices["cable"] is None:
            raise DeviceError("Не найден VB-CABLE. Установи его с vb-audio.com/Cable")
        mics, outputs = devices["mics"], devices["phones"]
        if not mics:
            raise DeviceError("Не найден микрофон")
        self.mic_name = next(n for n in (mic, devices["default_mic"], *mics) if n in mics)
        self.phones_name = next(
            (n for n in (phones, devices["default_phones"], *outputs) if n in outputs), None)
        shared = sd.WasapiSettings(auto_convert=True)
        common = dict(samplerate=RATE, blocksize=BLOCK, dtype="float32",
                      latency="low", extra_settings=shared)
        self.buffer.reset()
        try:
            channels = min(2, sd.query_devices(mics[self.mic_name])["max_input_channels"])
            self._streams.append(sd.InputStream(
                device=mics[self.mic_name], channels=channels, callback=self._on_mic, **common))
            self._streams.append(sd.OutputStream(
                device=devices["cable"], channels=2, callback=self._on_cable, **common))
            if self.phones_name:
                self._streams.append(sd.OutputStream(
                    device=outputs[self.phones_name], channels=2, callback=self._on_phones, **common))
            self._mic_time = time.monotonic()
            for stream in self._streams:
                stream.start()
        except sd.PortAudioError as error:
            self.close()
            raise DeviceError(f"Звуковое устройство не открылось: {error}") from error

    def close(self):
        streams, self._streams = self._streams, []
        for stream in streams:
            try:
                stream.close()
            except sd.PortAudioError:
                pass  # The device was unplugged, there is nothing left to close.

    def healthy(self):
        """False when a device was unplugged or Windows restarted its sound."""
        return (bool(self._streams)
                and all(stream.active for stream in self._streams)
                and time.monotonic() - self._mic_time < 1.5)

    def take_peak(self):
        peak, self.voice_peak = self.voice_peak, 0.0
        return peak

    def play(self, key, data):
        self.to_cable.play(key, data)
        self.to_phones.play(key, data)

    def stop(self, key=None):
        self.to_cable.stop(key)
        self.to_phones.stop(key)

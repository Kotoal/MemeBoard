"""Watches the numeric keypad while another window, such as a game, is active.

The keys are only read, never taken away, so the game still receives them.
"""
import ctypes
import threading
import time

user32 = ctypes.WinDLL("user32")
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.restype = ctypes.c_short

NUM_LOCK = 0x90
MUTE = 10  # Comes after the digits 0–9.
CODES = {**{digit: 0x60 + digit for digit in range(10)}, MUTE: 0x6E}


def num_lock_on():
    return bool(user32.GetKeyState(NUM_LOCK) & 1)


class Numpad(threading.Thread):
    """Calls `pressed(key)` once for every press of Num0–Num9 or the dot (MUTE)."""

    def __init__(self, pressed, is_down=None):
        super().__init__(daemon=True)
        self.pressed = pressed
        self.enabled = True
        self.is_down = is_down or (
            lambda key: bool(user32.GetAsyncKeyState(CODES[key]) & 0x8000))
        self._held = set()

    def check(self):
        down = {key for key in CODES if self.is_down(key)}
        fresh, self._held = down - self._held, down
        if self.enabled:
            for key in sorted(fresh):
                self.pressed(key)

    def run(self):
        while True:
            self.check()
            time.sleep(0.01)

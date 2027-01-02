"""Watches the chosen keys while another window, such as a game, is active.

The keys are only read, never taken away, so the game still receives them.
A binding is a tuple of Windows key codes: first Ctrl, Alt, Shift if they are
needed, then the key itself, for example (CTRL, 0x74) for Ctrl + F5.
"""
import ctypes
import threading
import time

user32 = ctypes.WinDLL("user32")
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.restype = ctypes.c_short

CTRL, ALT, SHIFT = 0x11, 0x12, 0x10
MODIFIERS = {CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift"}
ESCAPE, BACKSPACE, NUM_LOCK = 0x1B, 0x08, 0x90
NUMPAD_0, NUMPAD_DOT = 0x60, 0x6E
# Left and right mouse buttons, the Windows key, and left and right halves of the modifiers.
UNUSABLE = {1, 2, 3, *MODIFIERS, 0x5B, 0x5C, *range(0xA0, 0xA6), 0xE7}
KEYS = [code for code in range(4, 0xFF) if code not in UNUSABLE]

NAMES = {
    0x04: "Мышь 3", 0x05: "Мышь 4", 0x06: "Мышь 5", 0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter",
    0x13: "Pause", 0x14: "Caps Lock", 0x1B: "Esc", 0x20: "Пробел", 0x21: "Page Up", 0x22: "Page Down",
    0x23: "End", 0x24: "Home", 0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "Print Screen",
    0x2D: "Insert", 0x2E: "Delete", 0x5D: "Меню", 0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -",
    0x6E: "Num .", 0x6F: "Num /", 0x90: "Num Lock", 0x91: "Scroll Lock", 0xAD: "Без звука", 0xAE: "Тише",
    0xAF: "Громче", 0xB0: "Следующий", 0xB1: "Предыдущий", 0xB2: "Медиа стоп", 0xB3: "Плей",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\",
    0xDD: "]", 0xDE: "'", 0xE2: "\\",
    **{code: chr(code) for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
    **{NUMPAD_0 + digit: f"Num {digit}" for digit in range(10)},
    **{0x70 + number: f"F{number + 1}" for number in range(24)},
}


def key_name(binding):
    *modifiers, key = binding
    return " + ".join([*(MODIFIERS[code] for code in modifiers), NAMES.get(key, f"Клавиша {key}")])


def is_binding(value):
    """Settings may be edited by hand, so nothing in them is taken on trust."""
    return (isinstance(value, (list, tuple)) and len(value) > 0
            and all(type(code) is int for code in value)
            and value[-1] in KEYS and list(value[:-1]) == [code for code in MODIFIERS if code in value[:-1]])


def match(bindings, key, modifiers):
    """Ctrl + F5 wins over F5, but F5 still works while the player holds Shift to run."""
    fitting = [binding for binding in bindings if binding[-1] == key and set(binding[:-1]) <= set(modifiers)]
    return max(fitting, key=len, default=None)


def needs_num_lock(binding):
    return NUMPAD_0 <= binding[-1] <= NUMPAD_0 + 9 or binding[-1] == NUMPAD_DOT


def num_lock_on():
    return bool(user32.GetKeyState(NUM_LOCK) & 1)


class Hotkeys(threading.Thread):
    """Calls `pressed(target)` once for every press of a key from `bindings`."""

    def __init__(self, pressed, is_down=None):
        super().__init__(daemon=True)
        self.pressed = pressed
        self.bindings = {}
        self.enabled = True
        self.is_down = is_down or (lambda code: bool(user32.GetAsyncKeyState(code) & 0x8000))
        self._lock = threading.Lock()
        self._held = set()
        self._caught = None

    def _down(self, codes):
        return {code for code in codes if self.is_down(code)}

    def catch(self, caught):
        """Gives the next pressed key to `caught` instead of playing. None stops waiting."""
        with self._lock:
            self._held = self._down(KEYS)
            self._caught = caught

    def check(self):
        with self._lock:
            caught, bindings = self._caught, self.bindings
            down = self._down(KEYS if caught else {binding[-1] for binding in bindings})
            fresh = down - self._held
            # A key that was just chosen must be released before it can play.
            self._held = down | self._down(self._held)
            if caught and fresh:
                self._caught = None
        if not fresh:
            return
        modifiers = tuple(code for code in MODIFIERS if self.is_down(code))
        if caught:
            caught((*modifiers, min(fresh)))
        elif self.enabled:
            for key in sorted(fresh):
                binding = match(bindings, key, modifiers)
                if binding:
                    self.pressed(bindings[binding])

    def run(self):
        while True:
            self.check()
            time.sleep(0.01)

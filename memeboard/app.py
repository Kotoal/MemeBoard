"""The window."""
import ctypes
import queue
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import config as settings
from . import look
from .core import FORMATS, RATE, load_sound
from .engine import DeviceError, Engine, list_devices, refresh_devices
from .hotkeys import MUTE, Numpad, num_lock_on
from .look import BACK, BAD, BOLD, CARD, DIM, FIELD, FONT, GOOD, HOVER, LINE, TEXT, WARN
from .parts import SoundCard, VoiceWave, nice_name

MUTEX = "MemeBoard-single-copy"
APP_ID = "Kotoal.MemeBoard"  # The shortcut has the same one, so the taskbar joins them.
SIDE = 280  # Width of everything inside the right column.


class App:
    def __init__(self, root):
        self.root = root
        self.config = settings.load()
        self.engine = Engine()
        self.sounds = {}
        self.errors = {}
        self.loading = set()
        self.loaded = queue.Queue()
        self.problem = None
        self.meter_level = 0.0
        self.quiet_ticks = 0
        self.retry_in = 0
        self.save_job = None
        self.drawn = {}

        self._build()
        for key, path in self.config["keys"].items():
            self._load(key, path)
        self._apply_volumes()
        self._connect()

        self.numpad = Numpad(self._key)
        self.numpad.enabled = self.config["hotkeys"]
        self.numpad.start()
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.after(50, self._tick)

    # Window

    def _text(self, parent, text="", color=TEXT, size=13, font=FONT, **more):
        return ctk.CTkLabel(parent, text=text, text_color=color, font=(font, size), **more)

    def _panel(self, parent, title):
        panel = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=18, border_width=1, border_color=LINE)
        panel.pack(fill="x", pady=(0, 12))
        top = ctk.CTkFrame(panel, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(12, 4))
        self._text(top, title, size=14, font=BOLD, height=24).pack(side="left")
        return panel, top

    def _build(self):
        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.pack(fill="x", padx=27, pady=(20, 10))
        ctk.CTkLabel(header, text="", image=look.logo(44)).pack(side="left", padx=(0, 14))
        self._text(header, "MemeBoard", size=24, font=BOLD).pack(side="left")
        self.status = self._text(header, font=BOLD, corner_radius=16, height=32)
        self.status.pack(side="right")

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(padx=20, pady=(0, 10))
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.pack(side="left", fill="y")
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.pack(side="left", anchor="n", padx=(13, 7), pady=(7, 0))
        self._build_cards(left)
        self._build_side(right)

    def _build_cards(self, parent):
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack()
        self.cards = {}
        for row, keys in enumerate(("789", "456", "123")):
            for column, key in enumerate(keys):
                self.cards[key] = SoundCard(grid, key, self.root, self._press, self._pick, self._clear)
                self.cards[key].grid(row=row, column=column)
                self._show(key)
        line = ctk.CTkFrame(parent, fg_color="transparent")
        line.pack(side="bottom", fill="x", padx=7, pady=(0, 12))
        line.columnconfigure((0, 1), weight=1, uniform="half")
        self.mute = self._action(line, 1, self._mute)
        self._action(line, 0, self.engine.stop)(look.STOP, "Стоп", "Num 0", TEXT)

    def _action(self, parent, column, command):
        """A wide button: a sign, words and the key. Returns a function that changes them."""
        frame = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE,
                             height=52, cursor="hand2")
        frame.grid(row=0, column=column, sticky="ew", padx=(0, 7) if column == 0 else (7, 0))
        frame.pack_propagate(False)
        sign = self._text(frame, size=16, font=look.sign_font(self.root), width=24)
        sign.pack(side="left", padx=(18, 8))
        words = self._text(frame, size=14, font=BOLD)
        words.pack(side="left")
        key = self._text(frame, color=DIM, size=12, fg_color=FIELD, corner_radius=8, height=26)
        key.pack(side="right", padx=14)
        for widget in (frame, sign, words, key):
            widget.bind("<Button-1>", lambda event: command())
            widget.bind("<Enter>", lambda event: frame.configure(fg_color=HOVER))
            widget.bind("<Leave>", lambda event: frame.configure(fg_color=CARD))

        def change(sign_text, text, key_text, color):
            sign.configure(text=sign_text, text_color=color)
            words.configure(text=text, text_color=color)
            key.configure(text=key_text)
        return change

    def _build_side(self, parent):
        panel, _ = self._panel(parent, "Голос")
        self.wave = VoiceWave(panel, SIDE, 40, self.root)
        self.wave.pack(padx=18)
        self.hint = self._text(panel, color=DIM, size=12, anchor="nw", justify="left",
                               width=SIDE, height=34, wraplength=SIDE)
        self.hint.pack(padx=18, pady=(8, 12))

        panel, _ = self._panel(parent, "Громкость")
        self.volumes = {}
        for name, text in (("voice", "Мой голос"), ("sounds", "Мемы для друзей"), ("phones_volume", "Мемы у меня")):
            line = ctk.CTkFrame(panel, fg_color="transparent")
            line.pack(fill="x", padx=18)
            self._text(line, text, height=20).pack(side="left")
            value = self._text(line, f"{self.config[name]}%", DIM, height=20)
            value.pack(side="right")
            slider = ctk.CTkSlider(
                panel, from_=0, to=200, width=SIDE + 8, height=18, fg_color=FIELD, progress_color=look.ACCENT,
                button_color="#ffffff", button_hover_color="#ffffff",
                command=lambda number, name=name: self._volume(name, number))
            slider.set(self.config[name])
            slider.pack(padx=14, pady=(2, 8))
            self.volumes[name] = (slider, value)

        panel, top = self._panel(parent, "Устройства")
        self.keys_on = ctk.BooleanVar(value=self.config["hotkeys"])
        ctk.CTkSwitch(top, text="Клавиши", variable=self.keys_on, command=self._toggle, font=(FONT, 13),
                      text_color=TEXT, fg_color=FIELD, progress_color=look.ACCENT, button_color="#ffffff",
                      button_hover_color="#ffffff", width=0).pack(side="right")
        self.choices = {}
        for name, text in (("mic", "Микрофон"), ("phones", "Наушники")):
            self._text(panel, text, DIM, 12, height=18, anchor="w").pack(fill="x", padx=18)
            box = ctk.CTkOptionMenu(
                panel, values=[], width=SIDE, height=34, corner_radius=10, font=(FONT, 13), dropdown_font=(FONT, 13),
                fg_color=FIELD, button_color=FIELD, button_hover_color=LINE, text_color=TEXT,
                dropdown_fg_color=FIELD, dropdown_hover_color=LINE, dropdown_text_color=TEXT,
                dynamic_resizing=False, command=lambda choice, name=name: self._choose(name, choice))
            box.set("Не найдены" if name == "phones" else "Не найден")
            box.pack(padx=18, pady=(2, 10))
            self.choices[name] = box

    def _show(self, key):
        path, card = self.config["keys"].get(key), self.cards[key]
        if not path:
            card.show("empty", "")
        elif key in self.errors:
            card.show("ready", self.errors[key], BAD)
        elif key not in self.sounds:
            card.show("ready", "Загружаю…", DIM)
        else:
            card.show("ready", nice_name(Path(path).stem), seconds=len(self.sounds[key]) / RATE)

    # Sounds

    def _load(self, key, path):
        self.sounds.pop(key, None)
        self.errors.pop(key, None)
        self.loading.add(key)
        self._show(key)

        def work():
            try:
                self.loaded.put((key, path, load_sound(path), None))
            except Exception as error:  # Any broken file must end up on its card.
                missing = not Path(path).exists()
                self.loaded.put((key, path, None, "Файл не найден" if missing else f"Не открылся: {error}"))
        threading.Thread(target=work, daemon=True).start()

    def _take_loaded(self):
        while not self.loaded.empty():
            key, path, data, error = self.loaded.get()
            if self.config["keys"].get(key) != path:
                continue  # Another file was chosen while this one was loading.
            self.loading.discard(key)
            if error:
                self.errors[key] = error
            else:
                self.sounds[key] = data
            self._show(key)

    def _pick(self, key):
        path = filedialog.askopenfilename(
            parent=self.root, title=f"Звук для Num{key}",
            filetypes=[("Звуки", " ".join(f"*.{f}" for f in FORMATS))])
        if path:
            self.config["keys"][key] = path
            self._load(key, path)
            self._save()

    def _clear(self, key):
        self.config["keys"].pop(key, None)
        self.sounds.pop(key, None)
        self.errors.pop(key, None)
        self.loading.discard(key)
        self._show(key)
        self._save()

    def _press(self, key):
        if key in self.sounds:
            self.engine.play(key, self.sounds[key])
        elif key not in self.loading:
            self._pick(key)

    def _mute(self):
        self.engine.phones_muted = not self.engine.phones_muted

    def _key(self, digit):
        """Called from the keyboard thread, so it must not touch the window."""
        if digit == 0:
            self.engine.stop()
            return
        if digit == MUTE:
            self._mute()
            return
        data = self.sounds.get(str(digit))
        if data is not None:
            self.engine.play(str(digit), data)

    # Settings

    def _toggle(self):
        self.numpad.enabled = self.config["hotkeys"] = self.keys_on.get()
        self._save()

    def _volume(self, name, value):
        self.config[name] = round(value)
        self.volumes[name][1].configure(text=f"{self.config[name]}%")
        self._apply_volumes()
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self._save)

    def _apply_volumes(self):
        self.engine.voice_gain = self.config["voice"] / 100
        self.engine.sound_gain = self.config["sounds"] / 100
        self.engine.phones_gain = self.config["phones_volume"] / 100

    def _choose(self, name, choice):
        self.config[name] = choice
        self._save()
        self._connect()

    def _save(self):
        self.save_job = None
        try:
            settings.save(self.config)
        except OSError as error:
            messagebox.showerror("MemeBoard", f"Настройки не сохранились: {error}", parent=self.root)

    # Devices

    def _connect(self, refresh=False):
        self.engine.close()
        try:
            if refresh:
                refresh_devices()
            self.engine.start(self.config["mic"], self.config["phones"])
            self.problem = None
            devices = list_devices()
            self.choices["mic"].configure(values=list(devices["mics"]))
            self.choices["phones"].configure(values=list(devices["phones"]))
            self.choices["mic"].set(self.engine.mic_name)
            self.choices["phones"].set(self.engine.phones_name or "")
        except Exception as error:  # The window must survive any sound failure.
            self.problem = str(error) if isinstance(error, DeviceError) else f"Ошибка звука: {error}"
        self.retry_in = 40
        self.quiet_ticks = 0

    def _tick(self):
        self._take_loaded()
        self.retry_in -= 1
        if self.retry_in <= 0 and not self.engine.healthy():
            self._connect(refresh=True)

        peak = self.engine.take_peak()
        self.meter_level = max(peak, self.meter_level * 0.85)
        self.quiet_ticks = 0 if peak > 0.02 else self.quiet_ticks + 1
        self.root.after(50, self._tick)
        if self.root.state() == "iconic":
            return  # Nobody sees the window, leave the processor to the game.
        self.wave.add(self.meter_level)
        self._show_status()
        muted = self.engine.phones_muted
        self._once("mute", muted, lambda: self.mute(*(
            (look.SILENT, "У меня тихо", "Num .", WARN) if muted else (look.SOUND, "У меня слышно", "Num .", TEXT))))
        playing = self.engine.to_cable.progress()
        for key, card in self.cards.items():
            card.progress(playing.get(key))

    def _once(self, name, value, draw):
        """Draws only what changed: the window is refreshed twenty times a second."""
        if self.drawn.get(name) != value:
            self.drawn[name] = value
            draw()

    def _show_status(self):
        if self.problem:
            title, color, hint = "Нет звука", BAD, f"{self.problem}. Пробую подключиться снова."
        elif self.meter_level > 0.89:
            title, color, hint = "Слишком громко", WARN, "Убавь «Мой голос», иначе звук будет сжат."
        elif self.quiet_ticks < 60:
            title, color, hint = "Голос идёт", GOOD, "В игре и Discord выбери микрофон CABLE Output."
        else:
            title, color, hint = ("Голоса не слышно", DIM, "Скажи что-нибудь. Если волны нет, проверь кнопку "
                                  "на проводе и выбранный микрофон.")
        if not num_lock_on() and self.config["hotkeys"]:
            hint = "Включи Num Lock, иначе клавиши нумпада не сработают."
        self._once("status", title, lambda: self.status.configure(
            text=f"●  {title}", text_color=color, fg_color=look.blend(color, BACK, 0.14)))
        self._once("hint", hint, lambda: self.hint.configure(text=hint))

    def _close(self):
        if messagebox.askokcancel(
                "MemeBoard", "Если закрыть программу, через CABLE Output тебя не услышат.\n"
                "Чтобы говорить без неё, верни в игре обычный микрофон.\n\nЗакрыть?", parent=self.root):
            if self.save_job:
                self._save()
            self.engine.close()
            self.root.destroy()


def show_running():
    """Brings the window that is already open to the front."""
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = ctypes.c_void_p
    window = ctypes.c_void_p(user32.FindWindowW("TkTopLevel", "MemeBoard"))
    if window:
        if user32.IsIconic(window):
            user32.ShowWindow(window, 9)  # SW_RESTORE
        user32.SetForegroundWindow(window)


def main():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    lock = kernel32.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        show_running()
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    root = look.make_window("MemeBoard")
    App(root)
    look.center(root)
    root.mainloop()
    del lock

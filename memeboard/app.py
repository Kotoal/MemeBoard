"""The window."""
import ctypes
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import config as settings
from .core import FORMATS, load_sound
from .engine import DeviceError, Engine, list_devices, refresh_devices
from .hotkeys import MUTE, Numpad, num_lock_on

BACK, CARD, LIT = "#16181d", "#23262e", "#3a2f5c"
TEXT, DIM = "#eceef2", "#9aa0ac"
GOOD, WARN, BAD = "#4ade80", "#fbbf24", "#f87171"
FONT = "Segoe UI"
ICON = Path(__file__).with_name("icon.ico")
MUTEX = "MemeBoard-single-copy"
APP_ID = "Kotoal.MemeBoard"  # The shortcut has the same one, so the taskbar joins them.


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

        root.title("MemeBoard")
        root.iconbitmap(default=str(ICON))
        root.configure(bg=BACK, padx=16, pady=14)
        root.resizable(False, False)
        self._style()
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

    def _style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                        arrowcolor=TEXT, bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
        style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", TEXT)])
        for option, value in (("background", CARD), ("foreground", TEXT), ("selectBackground", LIT)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

    def _label(self, parent, text="", color=TEXT, size=10, bold=False, **kw):
        return tk.Label(parent, text=text, fg=color, bg=parent["bg"],
                        font=(FONT, size, "bold" if bold else "normal"), **kw)

    def _button(self, parent, text, command, **kw):
        return tk.Button(parent, text=text, command=command, bg=CARD, fg=TEXT, bd=0,
                         activebackground=LIT, activeforeground=TEXT, cursor="hand2",
                         font=(FONT, 10), padx=10, pady=5, **kw)

    def _build(self):
        self.status = self._label(self.root, size=12, bold=True, anchor="w")
        self.status.pack(fill="x")
        self.hint = self._label(self.root, color=DIM, anchor="w", justify="left", wraplength=560)
        self.hint.pack(fill="x", pady=(0, 8))
        self.meter = tk.Canvas(self.root, height=10, bg=CARD, highlightthickness=0)
        self.meter.pack(fill="x", pady=(0, 10))
        self.bar = self.meter.create_rectangle(0, 0, 0, 10, width=0, fill=GOOD)

        grid = tk.Frame(self.root, bg=BACK)
        grid.pack()
        self.cards = {}
        for row, keys in enumerate(("789", "456", "123")):
            for column, key in enumerate(keys):
                self._card(grid, key).grid(row=row, column=column, padx=4, pady=4)

        line = tk.Frame(self.root, bg=BACK)
        line.pack(fill="x", pady=(8, 10))
        self._button(line, "Num0 — стоп", self.engine.stop).pack(side="left")
        self.mute = self._button(line, "", self._mute, width=26)
        self.mute.pack(side="left", padx=8)
        self.keys_on = tk.BooleanVar(value=self.config["hotkeys"])
        tk.Checkbutton(line, text="Клавиши включены", variable=self.keys_on, command=self._toggle,
                       bg=BACK, fg=TEXT, selectcolor=CARD, activebackground=BACK,
                       activeforeground=TEXT, font=(FONT, 10)).pack(side="right")

        table = tk.Frame(self.root, bg=BACK)
        table.pack(fill="x")
        table.columnconfigure(1, weight=1)
        self.volumes = {}
        for row, (name, text) in enumerate((("voice", "Мой голос"), ("sounds", "Мемы для друзей"),
                                            ("phones_volume", "Мемы у меня"))):
            self._label(table, text, anchor="w").grid(row=row, column=0, sticky="w")
            scale = tk.Scale(table, from_=0, to=200, orient="horizontal", bg=BACK, fg=TEXT,
                             troughcolor=CARD, highlightthickness=0, bd=0, activebackground=LIT,
                             font=(FONT, 9))
            scale.set(self.config[name])
            scale.configure(command=lambda value, name=name: self._volume(name, value))
            scale.grid(row=row, column=1, sticky="ew", padx=(12, 0))
            self.volumes[name] = scale
        self.choices = {}
        for row, (name, text) in enumerate((("mic", "Микрофон"), ("phones", "Наушники")), 3):
            self._label(table, text, anchor="w").grid(row=row, column=0, sticky="w", pady=4)
            box = ttk.Combobox(table, state="readonly", font=(FONT, 10))
            box.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=4)
            box.bind("<<ComboboxSelected>>", lambda event, name=name: self._choose(name))
            self.choices[name] = box

    def _card(self, parent, key):
        card = tk.Frame(parent, bg=CARD, width=182, height=78)
        card.pack_propagate(False)
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x", padx=8, pady=(6, 0))
        number = self._label(top, f"Num{key}", color=DIM, size=9)
        number.pack(side="left")
        for text, command in (("✕", self._clear), ("…", self._pick)):
            tk.Button(top, text=text, command=lambda c=command: c(key), bg=CARD, fg=DIM, bd=0,
                      activebackground=LIT, activeforeground=TEXT, cursor="hand2",
                      font=(FONT, 9), padx=4, pady=0).pack(side="right")
        name = self._label(card, anchor="w", justify="left", wraplength=164, cursor="hand2")
        name.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        name.bind("<Button-1>", lambda event: self._press(key))
        self.cards[key] = (card, top, number, name)
        self._show(key)
        return card

    def _show(self, key):
        path = self.config["keys"].get(key)
        label = self.cards[key][3]
        if not path:
            label.configure(text="+ добавить звук", fg=DIM)
        elif key in self.errors:
            label.configure(text=self.errors[key], fg=BAD)
        elif key in self.loading:
            label.configure(text="загружаю…", fg=DIM)
        else:
            stem = Path(path).stem
            label.configure(text=stem if len(stem) <= 40 else stem[:39] + "…", fg=TEXT)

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
                self.loaded.put((key, path, None, "файл не найден" if missing else f"не открылся: {error}"))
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
        self.config[name] = int(float(value))
        self._apply_volumes()
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self._save)

    def _apply_volumes(self):
        self.engine.voice_gain = self.config["voice"] / 100
        self.engine.sound_gain = self.config["sounds"] / 100
        self.engine.phones_gain = self.config["phones_volume"] / 100

    def _choose(self, name):
        self.config[name] = self.choices[name].get()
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
        self._show_status()
        muted = self.engine.phones_muted
        self.mute.configure(text="Num .  — у меня тихо" if muted else "Num .  — у меня слышно",
                            fg=WARN if muted else TEXT)
        playing = self.engine.to_cable.playing()
        for key, widgets in self.cards.items():
            color = LIT if key in playing else CARD
            if widgets[0]["bg"] != color:
                for widget in (*widgets, *widgets[1].winfo_children()):
                    widget.configure(bg=color)
        self.root.after(50, self._tick)

    def _show_status(self):
        if self.problem:
            title, color, hint = self.problem, BAD, "Пробую подключиться снова каждые две секунды."
        elif self.meter_level > 0.89:
            title, color, hint = "Слишком громко", WARN, "Убавь «Мой голос», иначе звук будет сжат."
        elif self.quiet_ticks < 60:
            title, color, hint = "Голос идёт", GOOD, "В игре и Discord выбери микрофон CABLE Output."
        else:
            title, color, hint = ("Голоса не слышно", DIM, "Скажи что-нибудь. Если полоска стоит на месте, "
                                  "проверь кнопку на проводе и выбранный микрофон.")
        if not num_lock_on() and self.config["hotkeys"]:
            hint = "Включи Num Lock, иначе клавиши нумпада не сработают."
        self.status.configure(text=title, fg=color)
        self.hint.configure(text=hint)
        width = self.meter.winfo_width() * min(self.meter_level, 1.0) ** 0.5
        self.meter.coords(self.bar, 0, 0, width, 10)
        self.meter.itemconfigure(self.bar, fill=WARN if self.meter_level > 0.89 else GOOD)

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
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        pass
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    root = tk.Tk()
    App(root)
    root.mainloop()
    del lock

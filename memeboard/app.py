"""The window."""
import ctypes
import queue
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import config as settings
from . import look
from .core import FORMATS, RATE, Clip, load_sound
from .engine import DeviceError, Engine, list_devices, refresh_devices
from .hotkeys import BACKSPACE, ESCAPE, Hotkeys, key_name, needs_num_lock, num_lock_on
from .look import BACK, BAD, BOLD, CARD, DIM, FIELD, FONT, GOOD, LINE, TEXT, WARN
from .parts import ActionButton, AddCard, Card, ScrollArea, SoundCard, VoiceWave, nice_name

MUTEX = "MemeBoard-single-copy"
APP_ID = "Kotoal.MemeBoard"  # The shortcut has the same one, so the taskbar joins them.
SIDE = 280  # Width of everything inside the right column.
COLUMNS, ROWS = 3, 3  # How many cards are seen at once, the rest can be scrolled to.


class Sound:
    """One sound of the board: its file, its key and its card."""

    def __init__(self, path, key=None):
        self.path, self.key = path, tuple(key) if key else None
        self.data = self.error = self.card = None

    @property
    def name(self):
        return nice_name(Path(self.path).stem)


class Action:
    """A button that has a key of its own, like a sound does."""

    def __init__(self, setting, key, run):
        self.setting, self.key, self.run = setting, tuple(key) if key else None, run
        self.card = None


class App:
    def __init__(self, root):
        self.root = root
        self.config = settings.load()
        self.engine = Engine()
        self.board = [Sound(**item) for item in self.config["board"]]
        self.stop = Action("stop_key", self.config["stop_key"], self.engine.stop)
        self.mute = Action("mute_key", self.config["mute_key"], self._mute)
        self.to_load, self.loaded = queue.Queue(), queue.Queue()
        self.waiting = None  # The sound or action that is getting a new key.
        self.caught = queue.Queue()
        self.note, self.note_until = "", 0.0
        self.lit = set()
        self.problem = None
        self.meter_level = 0.0
        self.quiet_ticks = 0
        self.retry_in = 0
        self.save_job = None
        self.drawn = {}

        self.hotkeys = Hotkeys(self._pressed)
        self.hotkeys.enabled = self.config["hotkeys"]
        self._build()
        for sound in self.board:
            self._load(sound)
        for _ in range(2):
            threading.Thread(target=self._loader, daemon=True).start()
        self._apply_volumes()
        self._connect()

        self._bind_keys()
        self.hotkeys.start()
        root.bind("<Button-1>", lambda event: self._stop_waiting(), add="+")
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
        # The adding card is out of sight when there are many sounds, this button never is.
        ctk.CTkButton(header, text="+  Добавить звук", command=self._add, width=0, height=32, corner_radius=16,
                      font=(BOLD, 13), fg_color=FIELD, hover_color=LINE, text_color=TEXT).pack(side="right", padx=10)

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(padx=20, pady=(0, 10))
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.pack(side="left", fill="y")
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.pack(side="left", anchor="n", padx=(5, 7), pady=(7, 0))
        self._build_cards(left)
        self._build_side(right)

    def _build_cards(self, parent):
        self.area = ScrollArea(parent, COLUMNS * Card.WIDTH, ROWS * Card.HEIGHT, self.root)
        self.area.pack()
        self.add_card = AddCard(self.area.inside, self.root, self._add)
        for sound in self.board:
            self._make_card(sound)
        self._arrange()

        line = ctk.CTkFrame(parent, fg_color="transparent")
        line.pack(side="bottom", fill="x", padx=(7, 7 + ScrollArea.BAR), pady=(0, 12))
        line.columnconfigure((0, 1), weight=1, uniform="half")
        for column, action in enumerate((self.stop, self.mute)):
            action.card = ActionButton(line, self.root, action.run, lambda action=action: self._assign(action))
            action.card.grid(row=0, column=column, sticky="ew", padx=(0, 7) if column == 0 else (7, 0))
            self._show_key(action)
        self.stop.card.show(look.STOP, "Стоп")

    def _make_card(self, sound):
        sound.card = SoundCard(
            self.area.inside, self.root, play=lambda: self._play(sound), assign=lambda: self._assign(sound),
            pick=lambda: self._pick(sound), remove=lambda: self._remove(sound))
        self._show(sound)
        self._show_key(sound)

    def _arrange(self):
        """Puts the cards in rows, the adding card is always the last."""
        for place, card in enumerate([*(sound.card for sound in self.board), self.add_card]):
            card.grid(row=place // COLUMNS, column=place % COLUMNS)
            if card is not self.add_card:
                card.paint(look.gradient_color(place % 9 / 8))
        self.root.after_idle(self.area.fit)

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

    def _show(self, sound):
        if sound.error:
            sound.card.show(sound.error, BAD)
        elif sound.data is None:
            sound.card.show("Загружаю…", DIM)
        else:
            sound.card.show(sound.name, seconds=len(sound.data) / RATE)

    # Sounds

    def _load(self, sound):
        sound.data = sound.error = None
        self._show(sound)
        self.to_load.put((sound, sound.path))

    def _loader(self):
        """Works on its own thread, so it only passes the results on."""
        while True:
            sound, path = self.to_load.get()
            data = error = None
            try:
                data = Clip(load_sound(path))
            except Exception as problem:  # Any broken file must end up on its card.
                error = f"Не открылся: {problem}" if Path(path).exists() else "Файл не найден"
            self.loaded.put((sound, path, data, error))

    def _take_loaded(self):
        while not self.loaded.empty():
            sound, path, data, error = self.loaded.get()
            if sound in self.board and sound.path == path:  # It may be replaced or removed by now.
                sound.data, sound.error = data, error
                self._show(sound)

    FILES = [("Звуки", " ".join(f"*.{f}" for f in FORMATS))]

    def _add(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Новые звуки", filetypes=self.FILES)
        added = [Sound(path) for path in paths]
        for sound in added:
            self.board.append(sound)
            self._make_card(sound)
            self._load(sound)
        if added:
            self._arrange()
            self.area.to_end()
            self._save()
        if len(added) == 1:
            self._assign(added[0])

    def _pick(self, sound):
        path = filedialog.askopenfilename(parent=self.root, title=f"Вместо «{sound.name}»", filetypes=self.FILES)
        if path:
            sound.path = path
            self._load(sound)
            self._save()

    def _remove(self, sound):
        if self.waiting is sound:
            self._stop_waiting()
        self.board.remove(sound)
        self.engine.stop(sound)
        self.lit.discard(sound)
        sound.card.destroy()
        self._arrange()
        self._bind_keys()
        self._save()

    def _play(self, sound):
        if sound.data is not None:
            self.engine.play(sound, sound.data)
        elif sound.error:
            self._pick(sound)

    def _mute(self):
        self.engine.phones_muted = not self.engine.phones_muted

    # Keys

    def _pressed(self, target):
        """Called from the keyboard thread, so it must not touch the window."""
        if isinstance(target, Action):
            target.run()
        elif target.data is not None:
            self.engine.play(target, target.data)

    def _bind_keys(self):
        self.hotkeys.bindings = {
            target.key: target for target in (*self.board, self.stop, self.mute) if target.key}

    def _show_key(self, target):
        target.card.show_key(key_name(target.key) if target.key else None, waiting=target is self.waiting)

    def _assign(self, target):
        """Waits for a key. What was pressed arrives in `caught` from the keyboard thread."""
        self._stop_waiting()
        self.caught = queue.Queue()
        self.waiting = target
        self.hotkeys.catch(self.caught.put)
        self._show_key(target)

    def _stop_waiting(self):
        target, self.waiting = self.waiting, None
        if target:
            self.hotkeys.catch(None)
            self._show_key(target)

    def _take_caught(self):
        if not self.waiting:
            return
        if not self._in_front():
            self._stop_waiting()  # The next key is meant for another program.
        elif not self.caught.empty():
            key, target = self.caught.get(), self.waiting
            self._stop_waiting()
            if key != (ESCAPE,):
                self._set_key(target, None if key == (BACKSPACE,) else key)

    def _in_front(self):
        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = user32.GetParent.restype = ctypes.c_void_p
        return user32.GetForegroundWindow() == user32.GetParent(ctypes.c_void_p(self.root.winfo_id()))

    def _set_key(self, target, key):
        for other in (*self.board, self.stop, self.mute):
            if key and other.key == key and other is not target:
                other.key = None
                self._show_key(other)
                name = f"у «{other.name}»" if isinstance(other, Sound) else "у кнопки"
                self.note, self.note_until = f"{key_name(key)} раньше была {name}, теперь она здесь.", time.time() + 6
        target.key = key
        self._show_key(target)
        self._bind_keys()
        self._save()

    # Settings

    def _toggle(self):
        self.hotkeys.enabled = self.config["hotkeys"] = self.keys_on.get()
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
        self.config["board"] = [{"path": sound.path, "key": sound.key} for sound in self.board]
        for action in (self.stop, self.mute):
            self.config[action.setting] = action.key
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
        self._take_caught()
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
        self._once("mute", muted, lambda: self.mute.card.show(*(
            (look.SILENT, "У меня тихо", WARN) if muted else (look.SOUND, "У меня слышно"))))
        playing = self.engine.to_cable.progress()
        for sound in self.lit | playing.keys():
            if sound in self.board:
                sound.card.progress(playing.get(sound))
        self.lit = set(playing)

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
        if self.waiting:
            hint = "Нажми клавишу, кнопку мыши или сочетание. Esc — отмена, Backspace — убрать клавишу."
        elif time.time() < self.note_until:
            hint = self.note
        elif self.config["hotkeys"] and any(map(needs_num_lock, self.hotkeys.bindings)) and not num_lock_on():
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

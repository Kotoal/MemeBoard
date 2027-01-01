"""MemeBoard-Setup.exe: one button that installs everything and opens MemeBoard.

Setup and the program are the same file. Started from anywhere but its own
folder, it shows this window; the copy in the folder opens MemeBoard.
"""
import ctypes
import hashlib
import io
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

import customtkinter as ctk

from . import look, windows
from .app import APP_ID, MUTEX
from .engine import list_devices, refresh_devices
from .look import BACK, BAD, BOLD, CARD, DIM, FONT, GOOD, LINE, TEXT
from .parts import BigButton

# This exact file was checked by hand. Any other content is refused.
CABLE_URL = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
CABLE_SHA256 = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
CABLE_PAGE = "https://vb-audio.com/Cable/"


class SetupError(Exception):
    """The text is for the user. `page` opens in the browser if it is given."""

    def __init__(self, text, page=None):
        super().__init__(text)
        self.page = page


def program_path():
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MemeBoard" / "MemeBoard.exe"


def needed():
    return getattr(sys, "frozen", False) and Path(sys.executable).resolve() != program_path().resolve()


def is_running():
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel32.OpenMutexW(0x100000, False, MUTEX)
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


def copy_program(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = target.with_suffix(".new")
    shutil.copyfile(source, fresh)
    os.replace(fresh, target)


def download_cable(folder, url=CABLE_URL, sha256=CABLE_SHA256):
    try:
        with urllib.request.urlopen(url, timeout=30) as answer:
            data = answer.read()
    except OSError as error:
        raise SetupError("VB-CABLE не скачался. Проверь интернет и нажми ещё раз.") from error
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SetupError("На сайте VB-CABLE теперь другой файл, сам я его не запущу. Установи VB-CABLE "
                         "со страницы, которая открылась, и нажми ещё раз.", CABLE_PAGE)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(folder)
    return Path(folder) / "VBCABLE_Setup_x64.exe"


def cable_ready():
    refresh_devices()
    return list_devices()["cable"] is not None


def install_cable(say):
    before = windows.default_devices()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        say("Скачиваю VB-CABLE с сайта vb-audio.com…")
        setup = download_cable(folder)
        say("Windows спросит разрешение. Нажми «Да».")
        if windows.run_as_admin(setup, "-i -h") is None:
            raise SetupError("Без разрешения Windows виртуальный микрофон не поставить. "
                             "Нажми ещё раз и выбери «Да».")
    say("Жду, пока Windows увидит новый микрофон…")
    ready = False
    for _ in range(20):
        time.sleep(1)
        # The cable makes itself the main device. Put the user's own ones back.
        windows.restore_default_devices(before)
        if ready:
            return
        ready = cable_ready()
    if not ready:
        raise SetupError("Почти готово. Перезагрузи компьютер и открой MemeBoard с рабочего стола.")


def install(say):
    if is_running():
        raise SetupError("MemeBoard сейчас открыт. Закрой его и нажми ещё раз.")
    say("Копирую программу…")
    program = program_path()
    copy_program(sys.executable, program)
    for folder in (windows.DESKTOP, windows.START_MENU):
        windows.make_shortcut(Path(windows.user_folder(folder)) / "MemeBoard.lnk", program, APP_ID)
    if not cable_ready():
        install_cable(say)
    say("Открываю MemeBoard…")
    # Without this the new copy would use temporary files that setup deletes on exit.
    subprocess.Popen([program], cwd=program.parent,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


class Window:
    STEPS = (("Программа и ярлык", "Откроется с рабочего стола"),
             ("Виртуальный микрофон VB-CABLE", "Бесплатный, скачается с сайта VB-Audio"),
             ("Разрешение Windows", "Когда появится вопрос, нажми «Да»"))

    def __init__(self, root):
        self.root = root
        self.news = queue.Queue()
        body = ctk.CTkFrame(root, fg_color="transparent")
        body.pack(padx=32, pady=(28, 16))

        def text(parent, words, size=13, color=TEXT, font=FONT, **more):
            return ctk.CTkLabel(parent, text=words, text_color=color, font=(font, size), **more)

        ctk.CTkLabel(body, text="", image=look.logo(84)).pack()
        text(body, "MemeBoard", 28, font=BOLD).pack(pady=(10, 0))
        text(body, "Мемы на клавишах для игр и Discord", 14, DIM).pack(pady=(0, 18))
        panel = ctk.CTkFrame(body, fg_color=CARD, corner_radius=18, border_width=1, border_color=LINE)
        panel.pack(fill="x", pady=(0, 18))
        for number, (title, about) in enumerate(self.STEPS):
            line = ctk.CTkFrame(panel, fg_color="transparent")
            line.pack(fill="x", padx=18, pady=(14 if number == 0 else 0, 14))
            color = look.gradient_color(number / 2)
            text(line, str(number + 1), 14, color, BOLD, width=32, height=32, corner_radius=10,
                 fg_color=look.blend(color, CARD, 0.2)).pack(side="left", padx=(0, 14))
            text(line, title, 14, font=BOLD, height=18, anchor="w").pack(fill="x")
            text(line, about, 12, DIM, height=16, anchor="w").pack(fill="x")
        self.button = BigButton(body, "Установить и запустить", self.start, 380, 54, root, BACK)
        self.button.pack()
        self.status = text(body, "", 13, DIM, wraplength=380, height=54)
        self.status.pack(pady=(8, 0))

    def start(self):
        self.button.enable(False, "Устанавливаю…")
        threading.Thread(target=self._work, daemon=True).start()
        self._listen()

    def _work(self):
        try:
            install(lambda text: self.news.put((text, GOOD, None)))
            self.news.put(None)
        except SetupError as error:
            self.news.put((str(error), BAD, error.page))
        except Exception as error:  # Whatever happened, the user must see it.
            self.news.put((f"Не получилось: {error}", BAD, None))

    def _listen(self):
        while not self.news.empty():
            item = self.news.get()
            if item is None:
                self.root.destroy()
                return
            text, color, page = item
            self.status.configure(text=text, text_color=color)
            if page:
                webbrowser.open(page)
            if color == BAD:
                self.button.enable(True, "Попробовать ещё раз")
                return
        self.root.after(100, self._listen)


def main():
    root = look.make_window("Установка MemeBoard")
    Window(root)
    look.center(root)
    root.mainloop()

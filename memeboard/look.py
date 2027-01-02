"""Colours, fonts and drawn pictures shared by the program and setup windows."""
import ctypes
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from tkinter import font as fonts

import customtkinter as ctk
import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageTk

BACK, CARD, HOVER, LINE, FIELD = "#0e0f15", "#181a23", "#20232f", "#282b38", "#242734"
TEXT, DIM = "#f4f4f8", "#8d91a5"
GOOD, WARN, BAD = "#4ade80", "#fbbf24", "#fb7185"
ACCENT = "#a855f7"
GRADIENT = ((0.0, "#7a3cff"), (0.55, "#e0409f"), (1.0, "#ff8a4c"))
FONT, BOLD = "Segoe UI", "Segoe UI Semibold"
ICON = Path(__file__).with_name("icon.ico")
LOGO = Path(__file__).with_name("logo.png")

# Signs from the icon font that comes with Windows.
STOP, SOUND, SILENT, PLUS, EDIT, CLOSE = "\ue71a", "\ue767", "\ue74f", "\ue710", "\ue70f", "\ue711"


TALLEST = 640  # Height of the program window before scaling, it must fit on small screens.


def work_area():
    """The screen without the taskbar."""
    area = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # SPI_GETWORKAREA
    return area


def screen_scale():
    scale, area = ctypes.windll.user32.GetDpiForSystem() / 96, work_area()
    return min(scale, (area.bottom - area.top - 32 * scale) / TALLEST)


def center(root):
    root.update_idletasks()
    area, title_bar = work_area(), 32
    x = (area.left + area.right - root.winfo_reqwidth()) // 2
    y = (area.top + area.bottom - root.winfo_reqheight() - title_bar) // 2
    root.geometry(f"+{max(x, area.left)}+{max(y, area.top)}")


def make_window(title, scale=None):
    """A dark window. Everything in it is sized for the screen of this computer."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        pass
    ctk.deactivate_automatic_dpi_awareness()
    scale = scale or screen_scale()
    ctk.set_widget_scaling(scale)
    ctk.set_window_scaling(scale)
    ctk.set_appearance_mode("dark")
    root = ctk.CTk(fg_color=BACK)
    root.scale = scale
    root.title(title)
    root.iconbitmap(default=str(ICON))
    root.resizable(False, False)
    root.after(10, _paint_title_bar, root)
    return root


def _paint_title_bar(root):
    """Windows 11 can give it the colour of the window. Windows 10 ignores this."""
    user32 = ctypes.WinDLL("user32")
    user32.GetParent.restype = ctypes.c_void_p
    window = ctypes.c_void_p(user32.GetParent(ctypes.c_void_p(root.winfo_id())))
    red, green, blue = ImageColor.getrgb(BACK)
    color = ctypes.c_int(red | green << 8 | blue << 16)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(window, 35, ctypes.byref(color), 4)


def sign_font(root):
    """Windows 11 has a newer set of the same signs."""
    names = fonts.families(root)
    return "Segoe Fluent Icons" if "Segoe Fluent Icons" in names else "Segoe MDL2 Assets"


def blend(color, back, part):
    """`part` of the colour laid over the background."""
    pairs = zip(ImageColor.getrgb(color), ImageColor.getrgb(back))
    return "#%02x%02x%02x" % tuple(round(c * part + b * (1 - part)) for c, b in pairs)


def along_gradient(position):
    stops = [stop for stop, _ in GRADIENT]
    colors = np.array([ImageColor.getrgb(color) for _, color in GRADIENT], float)
    return np.stack([np.interp(position, stops, colors[:, i]) for i in range(3)], -1)


def gradient_color(position):
    return "#%02x%02x%02x" % tuple(int(value) for value in along_gradient(position))


def gradient(width, height):
    y, x = np.mgrid[0:height, 0:width]
    return Image.fromarray(along_gradient(0.75 * x / width + 0.25 * y / height).astype("uint8"))


def rounded_mask(size, box, radius):
    """Drawn four times larger and shrunk, so that the corners are smooth."""
    mask = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(mask).rounded_rectangle([round(side * 4) - (i > 1) for i, side in enumerate(box)],
                                           radius * 4, fill=255)
    return mask.resize(size, Image.LANCZOS)


def shape(size, box, radius, fill, border=None, width=1):
    picture = Image.new("RGBA", size)
    outer = rounded_mask(size, box, radius)
    if border:
        picture.paste(border, (0, 0), outer)
        box = [side + (width if i < 2 else -width) for i, side in enumerate(box)]
        inner = rounded_mask(size, box, radius - width)
        picture.paste(fill, (0, 0), inner)
        picture.putalpha(outer)
    else:
        picture.paste(fill, (0, 0), outer)
    return picture


@lru_cache(maxsize=None)
def card(width, height, margin, radius, kind, back):
    """Background of a sound card. `kind` is empty, ready, hover or playing."""
    size, box = (width, height), (margin, margin, width - margin, height - margin)
    picture = Image.new("RGB", size, back)
    if kind == "playing":
        colors = gradient(width, height)
        glow = rounded_mask(size, box, radius).filter(ImageFilter.GaussianBlur(margin * 0.8))
        picture.paste(colors, (0, 0), glow.point(lambda value: value * 0.55))
        picture.paste(colors, (0, 0), rounded_mask(size, box, radius))
    else:
        fill = {"empty": blend(CARD, back, 0.45), "ready": CARD, "hover": HOVER}[kind]
        layer = shape(size, box, radius, fill, blend("#ffffff", LINE, 0.12) if kind == "hover" else LINE)
        picture.paste(layer, (0, 0), layer)
    return ImageTk.PhotoImage(picture)


@lru_cache(maxsize=None)
def key_cap(width, height, kind, color):
    """A small keyboard key. `kind` is set, hover, empty, waiting or playing."""
    size, box, radius = (width, height), (0, 0, width, height), height * 0.3
    if kind == "waiting":
        picture = gradient(width, height).convert("RGBA")
        picture.putalpha(rounded_mask(size, box, radius))
    elif kind == "playing":
        picture = Image.new("RGBA", size, "#ffffff")
        picture.putalpha(rounded_mask(size, box, radius).point(lambda value: value * 0.25))
    elif kind == "empty":
        picture = shape(size, box, radius, FIELD, blend("#ffffff", FIELD, 0.1))
    else:
        light = 0.15 if kind == "hover" else 0
        picture = shape(size, box, radius, blend(color, CARD, 0.2 + light), blend(color, CARD, 0.45 + light))
    return ImageTk.PhotoImage(picture)


@lru_cache(maxsize=None)
def bar(width, height, color):
    return ImageTk.PhotoImage(shape((width, height), (0, 0, width, height), width / 2, color))


@lru_cache(maxsize=None)
def gradient_button(width, height, radius, kind, back):
    """`kind` is ready, hover or off."""
    mask = rounded_mask((width, height), (0, 0, width, height), radius)
    picture = Image.new("RGB", (width, height), back)
    colors = gradient(width, height) if kind != "off" else Image.new("RGB", (width, height), FIELD)
    if kind == "hover":
        colors = ImageChops.add(colors, Image.new("RGB", (width, height), "#1c1c1c"))
    picture.paste(colors, (0, 0), mask)
    return ImageTk.PhotoImage(picture)


def logo(size):
    return ctk.CTkImage(Image.open(LOGO), size=(size, size))

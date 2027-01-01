"""Drawn parts of the window: sound cards, the voice wave and the big button."""
import re
import tkinter as tk
from tkinter import font as fonts

from . import look


def nice_name(stem):
    """tum-tum_sahur -> tum tum sahur, but 0.27-0.49 and A - B stay."""
    return " ".join(re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])|_+", " ", stem).split())


def wrap(text, measure, width, lines=2):
    """Splits the text into at most `lines` lines and marks what did not fit with …"""
    rows, rest = [], text
    while rest and len(rows) < lines:
        end = len(rest)
        while end > 1 and measure(rest[:end]) > width:
            end -= 1
        if end < len(rest):
            space = rest.rfind(" ", 0, end + 1)
            end = space if space > 0 else end
        rows.append(rest[:end].strip())
        rest = rest[end:].strip()
    if rest:
        last = rows[-1]
        while last and measure(last + "…") > width:
            last = last[:-1]
        rows[-1] = last.rstrip() + "…"
    return "\n".join(rows)


def clock(seconds):
    seconds = max(1, int(seconds + 0.5))
    return f"{seconds // 60}:{seconds % 60:02}"


class SoundCard(tk.Canvas):
    """One key of the numpad."""

    WIDTH, HEIGHT, MARGIN = 196, 151, 7

    def __init__(self, parent, number, root, press, pick, clear):
        self.px = lambda value: round(value * root.scale)
        px = self.px
        super().__init__(parent, width=px(self.WIDTH), height=px(self.HEIGHT), bg=look.BACK,
                         highlightthickness=0, cursor="hand2")
        self.color = look.gradient_color((int(number) - 1) / 8)
        self.state = ("empty", "", look.DIM, None)
        self.fraction = None
        self.hover = False
        self.name_font = fonts.Font(root, family=look.BOLD, size=-px(15))
        left, right = px(self.MARGIN + 14), px(self.WIDTH - self.MARGIN - 14)
        bottom = px(self.HEIGHT - self.MARGIN - 16)
        self.left, self.right, self.track_y = left, right, px(self.HEIGHT - self.MARGIN - 9)
        signs = (look.sign_font(root), -px(13))

        self.back = self.create_image(0, 0, anchor="nw")
        self.cap = self.create_image(left, px(self.MARGIN + 13), anchor="nw",
                                     image=look.key_cap(px(28), self.color, look.CARD))
        self.number = self.create_text(left + px(14), px(self.MARGIN + 27), text=number,
                                       font=(look.BOLD, -px(14)), fill=self.color)
        self.plus = self.create_text(px(self.WIDTH / 2), px(70), text=look.PLUS,
                                     font=(signs[0], -px(20)), fill=look.DIM)
        self.name = self.create_text(left, px(self.MARGIN + 50), anchor="nw", font=self.name_font)
        self.time = self.create_text(right, bottom, anchor="e", font=(look.FONT, -px(12)), fill=look.DIM)
        self.track = self.create_line(0, 0, 0, 0, width=px(4), capstyle="round")
        self.done = self.create_line(0, 0, 0, 0, width=px(4), capstyle="round", fill="#ffffff")
        self.signs = {}
        for shift, text, command in ((0, look.CLOSE, clear), (26, look.EDIT, pick)):
            sign = self.create_text(right - px(6 + shift), px(self.MARGIN + 27), text=text, font=signs)
            self.tag_bind(sign, "<Enter>", lambda event, sign=sign: self.itemconfigure(sign, fill="#ffffff"))
            self.tag_bind(sign, "<Leave>", lambda event: self._draw())
            self.signs[sign] = command
        self.bind("<Button-1>", lambda event: self._click(press, number))
        self.bind("<Enter>", lambda event: self._point(True))
        self.bind("<Leave>", lambda event: self._point(False))
        self._draw()

    def _click(self, press, number):
        """A sign under the mouse takes the click, otherwise the whole card does."""
        under = self.find_withtag("current")
        command = self.signs.get(under[0], press) if under else press
        self.after_idle(command, number)

    def _point(self, hover):
        self.hover = hover
        self._draw()

    def show(self, kind, text, color=look.TEXT, seconds=None):
        """`kind` is empty or ready. `seconds` is the length of the sound."""
        self.state = (kind, text, color, seconds)
        self._draw()

    def progress(self, fraction):
        """How much has been played, or None when the sound is silent."""
        if fraction is None and self.fraction is None:
            return
        began = self.fraction is None or fraction is None
        self.fraction = fraction
        if began:
            self._draw()
        if fraction is not None:
            seconds = self.state[3] or 0
            self.itemconfigure(self.time, text=clock(seconds * (1 - fraction)))
            self.coords(self.done, self.left, self.track_y,
                        self.left + (self.right - self.left) * fraction, self.track_y)

    def _draw(self):
        kind, text, color, seconds = self.state
        playing = self.fraction is not None
        px, empty = self.px, kind == "empty"
        back = "playing" if playing else "hover" if self.hover else kind
        self.itemconfigure(self.back, image=look.card(
            px(self.WIDTH), px(self.HEIGHT), px(self.MARGIN), px(18), back, look.BACK))
        self.itemconfigure(self.number, fill="#ffffff" if playing else self.color)
        self.itemconfigure(self.cap, state="hidden" if playing else "normal")
        self.itemconfigure(self.plus, state="normal" if empty else "hidden",
                           fill=look.TEXT if self.hover else look.DIM)
        if empty:
            self.coords(self.name, px(self.WIDTH / 2), px(88))
            self.itemconfigure(self.name, text="Добавить звук", anchor="n", font=(look.FONT, -px(13)),
                               fill=look.TEXT if self.hover else look.DIM)
        else:
            self.coords(self.name, self.left, px(self.MARGIN + 50))
            self.itemconfigure(self.name, anchor="nw", font=self.name_font, fill="#ffffff" if playing else color,
                               text=wrap(text, self.name_font.measure, self.right - self.left))
        self.itemconfigure(self.time, text="" if seconds is None else clock(seconds),
                           fill="#ffffff" if playing else look.DIM)
        for sign in self.signs:
            self.itemconfigure(sign, state="hidden" if empty or not self.hover else "normal",
                               fill="#ffffff" if playing else look.DIM)
        for line in (self.track, self.done):
            self.itemconfigure(line, state="normal" if playing else "hidden")
        if playing:
            self.coords(self.track, self.left, self.track_y, self.right, self.track_y)
            self.itemconfigure(self.track, fill="#f3a5c4")
        self.coords(self.time, self.right, px(self.HEIGHT - self.MARGIN - (21 if playing else 16)))


class VoiceWave(tk.Canvas):
    """The last seconds of the voice, like a voice message."""

    STEP = 6

    def __init__(self, parent, width, height, root):
        self.px = lambda value: round(value * root.scale)
        super().__init__(parent, width=self.px(width), height=self.px(height), bg=look.CARD, highlightthickness=0)
        self.tall = self.px(height)
        self.bars = [self.create_image(self.px((i + 0.5) * self.STEP), self.tall // 2)
                     for i in range(width // self.STEP)]
        self.levels = [0.0] * len(self.bars)
        self.shown = [None] * len(self.bars)
        self.add(0.0)

    def add(self, level):
        """`level` is from 0 to 1. Louder bars are taller and warmer."""
        self.levels = self.levels[1:] + [min(level, 1.0) ** 0.5]
        thin = self.px(3)
        for i, value in enumerate(self.levels):
            part = round(value * 24) / 24
            if part == self.shown[i]:
                continue
            self.shown[i] = part
            tall = max(thin, round(self.tall * part))
            color = look.LINE if tall == thin else look.gradient_color(part)
            self.itemconfigure(self.bars[i], image=look.bar(thin, tall, color))


class BigButton(tk.Canvas):
    def __init__(self, parent, text, command, width, height, root, back):
        self.size = [round(side * root.scale) for side in (width, height, 14)]
        super().__init__(parent, width=self.size[0], height=self.size[1], bg=back, highlightthickness=0,
                         cursor="hand2", takefocus=True)
        self.back, self.command, self.on = back, command, True
        self.picture = self.create_image(0, 0, anchor="nw")
        self.label = self.create_text(self.size[0] // 2, self.size[1] // 2, text=text,
                                      font=(look.BOLD, -round(16 * root.scale)))
        for event, kind in (("<Enter>", "hover"), ("<Leave>", "ready"), ("<FocusIn>", "hover"), ("<FocusOut>", "ready")):
            self.bind(event, lambda event, kind=kind: self._draw(kind))
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.bind(event, lambda event: self.on and self.command())
        self._draw("ready")

    def _draw(self, kind):
        kind = kind if self.on else "off"
        self.itemconfigure(self.picture, image=look.gradient_button(*self.size, kind, self.back))
        self.itemconfigure(self.label, fill="#ffffff" if self.on else look.DIM)

    def enable(self, on, text=None):
        self.on = on
        self.configure(cursor="hand2" if on else "arrow")
        if text:
            self.itemconfigure(self.label, text=text)
        self._draw("ready")

"""Drawn parts of the window: sound cards, the voice wave and the big button."""
import re
import tkinter as tk
from tkinter import font as fonts

import customtkinter as ctk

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


class Card(tk.Canvas):
    """Common part of the cards: size, background and the mouse over it."""

    WIDTH, HEIGHT, MARGIN = 196, 151, 7

    def __init__(self, parent, root):
        self.px = px = lambda value: round(value * root.scale)
        super().__init__(parent, width=px(self.WIDTH), height=px(self.HEIGHT), bg=look.BACK,
                         highlightthickness=0, cursor="hand2")
        self.back = self.create_image(0, 0, anchor="nw")
        self.hover = False
        self.bind("<Enter>", lambda event: self._point(True))
        self.bind("<Leave>", lambda event: self._point(False))

    def _point(self, hover):
        self.hover = hover
        self._draw()

    def _paint(self, kind):
        px = self.px
        self.itemconfigure(self.back, image=look.card(
            px(self.WIDTH), px(self.HEIGHT), px(self.MARGIN), px(18), kind, look.BACK))


class AddCard(Card):
    """The last card, it adds new sounds."""

    def __init__(self, parent, root, add):
        super().__init__(parent, root)
        px = self.px
        self.texts = [
            self.create_text(px(self.WIDTH / 2), px(62), text=look.PLUS, font=(look.sign_font(root), -px(20))),
            self.create_text(px(self.WIDTH / 2), px(92), text="Добавить звук", font=(look.FONT, -px(13)))]
        self.bind("<Button-1>", lambda event: self.after_idle(add))
        self._draw()

    def _draw(self):
        self._paint("hover" if self.hover else "empty")
        for text in self.texts:
            self.itemconfigure(text, fill=look.TEXT if self.hover else look.DIM)


class SoundCard(Card):
    """One sound with its key."""

    def __init__(self, parent, root, play, assign, pick, remove):
        super().__init__(parent, root)
        px = self.px
        self.color = look.ACCENT
        self.key, self.waiting = None, False
        self.state = ("", look.DIM, None)
        self.fraction = None
        self.name_font = fonts.Font(root, family=look.BOLD, size=-px(15))
        self.key_fonts = [fonts.Font(root, family=look.BOLD, size=-px(size)) for size in (14, 12, 10)]
        self.left, self.right = px(self.MARGIN + 14), px(self.WIDTH - self.MARGIN - 14)
        self.track_y, signs = px(self.HEIGHT - self.MARGIN - 9), (look.sign_font(root), -px(13))

        middle = px(self.MARGIN + 27)
        self.cap = self.create_image(self.left, middle, anchor="w")
        self.key_text = self.create_text(0, middle)
        self.name = self.create_text(self.left, px(self.MARGIN + 50), anchor="nw", font=self.name_font)
        self.time = self.create_text(0, 0, anchor="e", font=(look.FONT, -px(12)))
        self.track = self.create_line(0, 0, 0, 0, width=px(4), capstyle="round", fill="#f3a5c4")
        self.done = self.create_line(0, 0, 0, 0, width=px(4), capstyle="round", fill="#ffffff")
        # What a click on a part of the card does. Anywhere else it plays the sound.
        self.commands = {self.cap: assign, self.key_text: assign}
        self.signs = []
        for shift, text, command in ((0, look.CLOSE, remove), (26, look.EDIT, pick)):
            sign = self.create_text(self.right - px(6 + shift), middle, text=text, font=signs)
            self.commands[sign] = command
            self.signs.append(sign)
        self.bind("<Button-1>", lambda event: self.after_idle(self._under_mouse() or play))
        self.bind("<Motion>", lambda event: self._light_up())
        self._draw()

    def _under_mouse(self):
        item = self.find_withtag("current")
        return self.commands.get(item[0]) if item else None

    def paint(self, color):
        self.color = color
        self._draw()

    def show(self, text, color=look.TEXT, seconds=None):
        """`seconds` is the length of the sound."""
        self.state = (text, color, seconds)
        self._draw()

    def show_key(self, key, waiting=False):
        """`key` is the name of the key or None."""
        self.key, self.waiting = key, waiting
        self._draw()

    def progress(self, fraction):
        """How much has been played, or None when the sound is silent."""
        if fraction is None and self.fraction is None:
            return
        changed = self.fraction is None or fraction is None
        self.fraction = fraction
        if changed:
            self._draw()
        if fraction is not None:
            self.itemconfigure(self.time, text=clock((self.state[2] or 0) * (1 - fraction)))
            self.coords(self.done, self.left, self.track_y,
                        self.left + (self.right - self.left) * fraction, self.track_y)

    def _light_up(self):
        """Shows that the key and the signs can be pressed on their own."""
        command, playing = self._under_mouse() if self.hover else None, self.fraction is not None
        for sign in self.signs:
            bright = playing or self.commands[sign] is command
            self.itemconfigure(sign, fill="#ffffff" if bright else look.DIM)
        over_key = command is not None and command is self.commands[self.cap]
        kind = ("waiting" if self.waiting else "playing" if playing
                else "hover" if over_key and self.key else "set" if self.key else "empty")
        self.itemconfigure(self.cap, image=look.key_cap(*self.cap_size, kind, self.color))
        self.itemconfigure(self.key_text, fill="#ffffff" if playing or self.waiting or over_key
                           else look.blend("#ffffff", self.color, 0.35) if self.key else look.DIM)

    def _draw(self):
        text, color, seconds = self.state
        playing, px = self.fraction is not None, self.px
        self._paint("playing" if playing else "hover" if self.hover else "ready")

        key = "Нажми клавишу…" if self.waiting else self.key or "Клавиша"
        signs = self.hover and not self.waiting
        room = self.right - self.left - px(52) * signs - px(18)
        font = next((font for font in self.key_fonts if font.measure(key) <= room), None)
        if not font:
            key, font = key.replace(" + ", "+"), self.key_fonts[-1]
        key = wrap(key, font.measure, room, lines=1)
        self.cap_size = (max(px(28), font.measure(key) + px(18)), px(28))
        self.coords(self.key_text, self.left + self.cap_size[0] // 2, px(self.MARGIN + 27))
        self.itemconfigure(self.key_text, text=key, font=font)

        self.itemconfigure(self.name, fill="#ffffff" if playing else color,
                           text=wrap(text, self.name_font.measure, self.right - self.left))
        self.coords(self.time, self.right, px(self.HEIGHT - self.MARGIN - (21 if playing else 16)))
        self.itemconfigure(self.time, text="" if seconds is None else clock(seconds),
                           fill="#ffffff" if playing else look.DIM)
        for sign in self.signs:
            self.itemconfigure(sign, state="normal" if signs else "hidden")
        for line in (self.track, self.done):
            self.itemconfigure(line, state="normal" if playing else "hidden")
        if playing:
            self.coords(self.track, self.left, self.track_y, self.right, self.track_y)
        self._light_up()


class ScrollArea(tk.Frame):
    """A list of any length. The bar on the right is there only when it is needed."""

    BAR = 8

    def __init__(self, parent, width, height, root):
        super().__init__(parent, bg=look.BACK)
        px = lambda value: round(value * root.scale)
        self.view = tk.Canvas(self, width=px(width), height=px(height), bg=look.BACK, highlightthickness=0,
                              yscrollincrement=1)
        self.view.pack(side="left")
        side = tk.Frame(self, width=px(self.BAR), height=px(height), bg=look.BACK)
        side.pack(side="left")
        side.pack_propagate(False)
        self.bar = ctk.CTkScrollbar(side, width=self.BAR, height=height, fg_color=look.BACK, border_spacing=0,
                                    button_color=look.LINE, button_hover_color=look.DIM, command=self.view.yview)
        self.view.configure(yscrollcommand=self.bar.set)
        self.inside = tk.Frame(self.view, bg=look.BACK)
        self.view.create_window(0, 0, anchor="nw", window=self.inside)
        self.tall, self.step = px(height), px(50)
        self.inside.bind("<Configure>", lambda event: self.fit())
        root.bind("<MouseWheel>", self._wheel, add="+")

    def fit(self):
        """Must also be called after removing: Tk does not resize a list that is scrolled past its new end."""
        needed = self.inside.winfo_reqheight()
        self.view.configure(scrollregion=(0, 0, self.inside.winfo_reqwidth(), max(needed, self.tall)))
        if needed > self.tall:
            self.bar.pack(fill="y")
        else:
            self.bar.pack_forget()
            self.view.yview_moveto(0)

    def _wheel(self, event):
        if str(event.widget).startswith(str(self)):
            self.view.yview_scroll(round(-event.delta / 120 * self.step), "units")

    def to_end(self):
        self.update_idletasks()
        self.fit()
        self.view.yview_moveto(1)


class ActionButton(ctk.CTkFrame):
    """A wide button: a sign, words and its key, which can be changed by a click on it."""

    def __init__(self, parent, root, command, assign):
        super().__init__(parent, fg_color=look.CARD, corner_radius=16, border_width=1, border_color=look.LINE,
                         height=52, cursor="hand2")
        self.pack_propagate(False)
        self.sign = ctk.CTkLabel(self, text="", font=(look.sign_font(root), 16), width=24)
        self.sign.pack(side="left", padx=(18, 8))
        self.words = ctk.CTkLabel(self, text="", font=(look.BOLD, 14))
        self.words.pack(side="left")
        self.key = ctk.CTkLabel(self, text="", font=(look.FONT, 12), corner_radius=8, height=26)
        self.key.pack(side="right", padx=14)
        for widget in (self, self.sign, self.words, self.key):
            action = assign if widget is self.key else command
            widget.bind("<Button-1>", lambda event, action=action: self.after_idle(action))
            widget.bind("<Enter>", lambda event: self.configure(fg_color=look.HOVER))
            widget.bind("<Leave>", lambda event: self.configure(fg_color=look.CARD))

    def show(self, sign, words, color=look.TEXT):
        self.sign.configure(text=sign, text_color=color)
        self.words.configure(text=words, text_color=color)

    def show_key(self, key, waiting=False):
        self.key.configure(text="Нажми клавишу…" if waiting else key or "Клавиша",
                           text_color="#ffffff" if waiting else look.DIM,
                           fg_color=look.ACCENT if waiting else look.FIELD)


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

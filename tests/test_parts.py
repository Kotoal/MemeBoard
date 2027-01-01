import numpy as np
import pytest

from memeboard.core import Player
from memeboard.parts import clock, nice_name, wrap


@pytest.mark.parametrize("stem, name", [
    ("tum-tum-tum-sahur", "tum tum tum sahur"),
    ("vine_boom__loud", "vine boom loud"),
    ("Песня 0.27-0.49", "Песня 0.27-0.49"),
    ("Автор - Название", "Автор - Название"),
])
def test_file_names_are_easy_to_read(stem, name):
    assert nice_name(stem) == name


@pytest.mark.parametrize("text, rows", [
    ("bruh", "bruh"),
    ("two words", "two words"),
    ("first line second", "first line\nsecond"),
    ("abcdefghijklmno", "abcdefghij\nklmno"),
    ("one two three four five six", "one two\nthree fou…"),
    ("", ""),
])
def test_long_names_fit_in_two_lines(text, rows):
    assert wrap(text, len, 10) == rows
    assert all(len(row) <= 10 for row in wrap(text, len, 10).split("\n"))


def test_length_of_a_sound():
    assert [clock(seconds) for seconds in (0.2, 9.6, 61, 219)] == ["0:01", "0:10", "1:01", "3:39"]


def test_progress_of_playing_sounds():
    player = Player()
    assert player.progress() == {}
    player.play("1", np.zeros((1000, 2), np.float32))
    player.mix(250)
    assert player.progress() == {"1": 0.25}
    player.mix(750)
    assert player.progress() == {}

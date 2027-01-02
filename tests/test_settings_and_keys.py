import json

import pytest

from memeboard import config
from memeboard.hotkeys import ALT, CTRL, KEYS, SHIFT, Hotkeys, is_binding, key_name, match, needs_num_lock

F5, NUM_1, NUM_2 = 0x74, 0x61, 0x62


@pytest.fixture
def path(tmp_path):
    return tmp_path / "config.json"


def test_settings_survive_saving(path):
    saved = config.load(path)
    saved["board"] = [{"path": f"D:/звуки/{n}.mp3", "key": [CTRL, F5] if n == 30 else None} for n in range(40)]
    saved["voice"], saved["stop_key"] = 80, None
    config.save(saved, path)
    assert config.load(path) == saved


def test_nine_sounds_of_the_old_version_keep_their_keys(path):
    path.write_text(json.dumps({"voice": 70, "keys": {"3": "c.mp3", "1": "a.mp3", "8": "h.mp3", "0": "x.mp3", "2": 5}}))
    loaded = config.load(path)
    assert loaded["voice"] == 70
    assert loaded["board"] == [{"path": "h.mp3", "key": [0x68]}, {"path": "a.mp3", "key": [0x61]},
                               {"path": "c.mp3", "key": [0x63]}]
    assert loaded["stop_key"] == [0x60] and loaded["mute_key"] == [0x6E]


def test_damaged_file_is_kept_and_defaults_are_used(path):
    path.write_text("{oops", encoding="utf-8")
    assert config.load(path) == config.DEFAULTS
    assert path.with_name("config.json.bad").exists()


def test_wrong_values_are_ignored(path):
    path.write_text(json.dumps({
        "voice": 9000, "sounds": "loud", "mic": 5, "stop_key": "Q", "mute_key": [1],
        "board": [{"path": 7}, "x", {"path": "a.mp3", "key": [F5, CTRL]}, {"path": "b.mp3", "key": [F5]}]}))
    loaded = config.load(path)
    assert loaded["voice"] == 200 and loaded["sounds"] == config.DEFAULTS["sounds"] and loaded["mic"] is None
    assert loaded["stop_key"] == [0x60] and loaded["mute_key"] == [0x6E]
    assert loaded["board"] == [{"path": "a.mp3", "key": None}, {"path": "b.mp3", "key": [F5]}]


def test_defaults_are_not_shared_between_loads(path):
    config.load(path)["board"].append({"path": "a.mp3", "key": None})
    assert config.load(path)["board"] == []


@pytest.mark.parametrize("binding, good", [
    ([F5], True), ((CTRL, ALT, SHIFT, F5), True), ([SHIFT, CTRL, F5], False), ([CTRL], False), ([], False),
    ([1], False), ([True], False), ([F5, F5], False), (None, False), ("F5", False)])
def test_what_can_be_a_key(binding, good):
    assert is_binding(binding) is good


def test_names_of_keys():
    assert key_name((CTRL, SHIFT, F5)) == "Ctrl + Shift + F5"
    assert [key_name((code,)) for code in (NUM_1, 0x6E, ord("Q"), 0x05, 0x20)] == [
        "Num 1", "Num .", "Q", "Мышь 4", "Пробел"]
    assert all(key_name((code,)) for code in KEYS)


def test_num_lock_matters_only_for_numpad_digits_and_dot():
    assert needs_num_lock((CTRL, NUM_1)) and needs_num_lock((0x6E,))
    assert not needs_num_lock((F5,)) and not needs_num_lock((0x6B,))


def test_longest_fitting_combination_wins():
    keys = [(F5,), (CTRL, F5), (ALT, NUM_1)]
    assert match(keys, F5, (CTRL,)) == (CTRL, F5)
    assert match(keys, F5, (CTRL, SHIFT)) == (CTRL, F5)
    assert match(keys, F5, (SHIFT,)) == (F5,)
    assert match(keys, NUM_1, ()) is None


@pytest.fixture
def keyboard():
    """Hotkeys with a made-up keyboard: `down` holds the pressed keys, `heard` what was played."""
    down, heard = set(), []
    keys = Hotkeys(heard.append, is_down=lambda code: code in down)
    keys.bindings = {(NUM_1,): "one", (CTRL, F5): "five"}

    def press(*codes):
        down.clear()
        keys.check()
        down.update(codes)
        keys.check()
        keys.check()
    return keys, press, heard, down


def test_holding_a_key_plays_once_and_switching_off_works(keyboard):
    keys, press, heard, _ = keyboard
    press(NUM_1)
    press(F5)
    press(CTRL, F5)
    press(NUM_1, SHIFT)
    assert heard == ["one", "five", "one"]
    keys.enabled = False
    press(NUM_1)
    keys.enabled = True
    keys.check()
    assert heard == ["one", "five", "one"]


def test_chosen_key_does_not_play_until_it_is_pressed_again(keyboard):
    keys, press, heard, down = keyboard
    caught = []
    down.add(NUM_1)  # Still held from before, it must not be taken.
    keys.catch(caught.append)
    keys.check()
    down.update({CTRL, SHIFT})
    keys.check()
    assert caught == []
    down.add(NUM_2)
    keys.check()
    keys.check()
    keys.bindings = {(CTRL, SHIFT, NUM_2): "two"}
    keys.check()
    assert caught == [(CTRL, SHIFT, NUM_2)] and heard == []
    press(CTRL, SHIFT, NUM_2)
    assert heard == ["two"]


def test_waiting_for_a_key_can_be_stopped(keyboard):
    keys, press, heard, _ = keyboard
    caught = []
    keys.catch(caught.append)
    keys.catch(None)
    press(NUM_1)
    assert caught == [] and heard == ["one"]

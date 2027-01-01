import json

from memeboard import config
from memeboard.hotkeys import CODES, MUTE, Numpad


def test_settings_survive_saving(tmp_path):
    path = tmp_path / "config.json"
    saved = config.load(path)
    saved["keys"]["3"] = "D:/звуки/мем.mp3"
    saved["voice"] = 80
    config.save(saved, path)
    assert config.load(path) == saved


def test_damaged_file_is_kept_and_defaults_are_used(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{oops", encoding="utf-8")
    assert config.load(path) == config.DEFAULTS
    assert (tmp_path / "config.json.bad").exists()


def test_wrong_values_are_ignored(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"voice": 9000, "sounds": "loud", "mic": 5,
                                "keys": {"0": "a.mp3", "x": "b.mp3", "1": 7, "2": "c.mp3"}}), encoding="utf-8")
    loaded = config.load(path)
    assert loaded["voice"] == 200 and loaded["sounds"] == config.DEFAULTS["sounds"]
    assert loaded["mic"] is None and loaded["keys"] == {"2": "c.mp3"}


def test_defaults_are_not_shared_between_loads(tmp_path):
    config.load(tmp_path / "no.json")["keys"]["1"] = "a.mp3"
    assert config.load(tmp_path / "no.json")["keys"] == {}


def test_numpad_dot_is_the_mute_key():
    heard = []
    numpad = Numpad(heard.append, is_down=lambda key: CODES[key] == 0x6E)
    numpad.check()
    numpad.check()
    assert heard == [MUTE]


def test_holding_a_key_plays_once_and_switching_off_works():
    down, heard = set(), []
    numpad = Numpad(heard.append, is_down=lambda digit: digit in down)
    down.add(1)
    numpad.check()
    numpad.check()
    assert heard == [1]
    down.clear()
    numpad.check()
    down.update({1, 0})
    numpad.check()
    assert heard == [1, 0, 1]
    numpad.enabled = False
    down.clear()
    numpad.check()
    down.add(5)
    numpad.check()
    numpad.enabled = True
    numpad.check()
    assert heard == [1, 0, 1]

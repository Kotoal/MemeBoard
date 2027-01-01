import numpy as np

from memeboard.engine import Engine


def hear(engine):
    phones, cable = (np.zeros((480, 2), np.float32) for _ in range(2))
    engine._on_phones(phones, 480, None, None)
    engine._on_cable(cable, 480, None, None)
    return phones, cable


def test_mute_silences_my_headphones_but_not_my_friends():
    engine = Engine()
    engine.play("1", np.full((48000, 2), 0.5, np.float32))
    phones, cable = hear(engine)
    assert phones[-1, 0] > 0.1 and cable[-1, 0] > 0.1

    engine.phones_muted = True
    phones, _ = hear(engine)
    assert np.max(np.abs(np.diff(phones[:, 0]))) < 0.01
    phones, cable = hear(engine)
    assert np.all(phones == 0) and cable[-1, 0] > 0.1

    engine.phones_muted = False
    hear(engine)
    phones, _ = hear(engine)
    assert phones[-1, 0] > 0.1


def test_stop_silences_everyone():
    engine = Engine()
    engine.play("1", np.full((48000, 2), 0.5, np.float32))
    hear(engine)
    engine.stop()
    hear(engine)
    phones, cable = hear(engine)
    assert np.all(phones == 0) and np.all(cable == 0)

import numpy as np
import pytest
import soundfile as sf

from memeboard.core import (RATE, Clip, Limiter, MicBuffer, Player, level_out,
                            load_sound, resample)


def tone(freq, seconds, rate=RATE, level=0.5):
    return (level * np.sin(2 * np.pi * freq * np.arange(int(rate * seconds)) / rate)).astype(np.float32)


def test_resample_keeps_pitch_length_and_level():
    data = tone(1000, 1, 44100)[:, None]
    out = resample(data, 44100)
    assert len(out) == RATE
    middle = out[4800:-4800, 0]
    spectrum = np.abs(np.fft.rfft(middle * np.hanning(len(middle))))
    assert abs(np.argmax(spectrum) * RATE / len(middle) - 1000) < 3
    assert np.max(np.abs(middle)) == pytest.approx(0.5, abs=0.01)


def test_loud_and_quiet_sounds_end_up_equally_loud():
    loud = level_out(np.repeat(tone(440, 1, level=0.9)[:, None], 2, 1))
    quiet = level_out(np.repeat(tone(440, 1, level=0.06)[:, None], 2, 1))
    assert np.sqrt(np.mean(loud ** 2)) == pytest.approx(0.1, rel=0.02)
    assert np.sqrt(np.mean(quiet ** 2)) == pytest.approx(0.1, rel=0.02)


def test_silence_and_very_short_sounds_do_not_break_levelling():
    assert np.all(level_out(np.zeros((1000, 2), np.float32)) == 0)
    assert np.isfinite(level_out(np.full((10, 2), 0.5, np.float32))).all()


@pytest.mark.parametrize("name,channels,rate", [("a.wav", 1, 22050), ("b.mp3", 2, 44100), ("звук ы.ogg", 2, 48000)])
def test_load_sound_gives_stereo_at_common_rate(tmp_path, name, channels, rate):
    path = tmp_path / name
    sf.write(path, np.repeat(tone(440, 1, rate)[:, None], channels, 1), rate)
    data = load_sound(str(path))
    assert data.shape[1] == 2 and data.dtype == np.float32
    assert len(data) == pytest.approx(RATE, rel=0.06)


def test_empty_file_is_refused(tmp_path):
    path = tmp_path / "empty.wav"
    sf.write(path, np.zeros((0, 1), np.float32), RATE)
    with pytest.raises(ValueError):
        load_sound(str(path))


def run_clocks(buffer, ratio, seconds):
    """Feed a tone with a clock that is `ratio` times faster than the reader."""
    signal = tone(300, seconds * ratio + 1)
    sent, out = 0, []
    for step in range(int(seconds * 100)):
        due = int((step + 1) * 480 * ratio)
        buffer.write(signal[sent:due])
        sent = due
        out.append(buffer.read(480))
    return np.concatenate(out)


@pytest.mark.parametrize("ratio", [1.0, 1.0005, 0.9995])
def test_voice_has_no_gaps_when_clocks_differ(ratio):
    buffer = MicBuffer()
    out = run_clocks(buffer, ratio, 60)
    assert buffer.gaps == 0 and buffer.skips == 0
    steady = out[RATE:]
    assert np.max(np.abs(np.diff(steady))) < 0.03
    assert buffer.written - buffer.position < buffer.target * 2


def test_voice_comes_back_after_the_microphone_pauses():
    buffer = MicBuffer()
    for _ in range(10):
        buffer.write(np.ones(480, np.float32))
        buffer.read(480)
    for _ in range(10):
        buffer.read(480)
    assert buffer.gaps == 1
    for _ in range(10):
        buffer.write(np.ones(480, np.float32))
        last = buffer.read(480)
    assert np.all(last == 1)


def test_old_voice_is_dropped_after_a_stall():
    buffer = MicBuffer()
    for _ in range(5):
        buffer.write(np.zeros(480, np.float32))
        buffer.read(480)
    buffer.write(np.zeros(RATE // 2, np.float32))
    buffer.read(480)
    assert buffer.skips == 1
    assert buffer.written - buffer.position < 1500


def test_player_mixes_restarts_and_ends():
    player = Player()
    player.play("1", np.full((1000, 2), 0.25, np.float32))
    player.play("2", np.full((1000, 2), 0.5, np.float32))
    assert np.all(player.mix(100) == 0.75)
    player.play("2", np.full((1000, 2), 0.5, np.float32))
    assert player.playing() == {"1", "2"}
    for _ in range(10):
        player.mix(100)
    assert player.playing() == set()
    assert np.all(player.mix(100) == 0)


def test_stop_fades_out_without_a_click():
    player = Player()
    player.play("1", np.full((RATE, 2), 0.5, np.float32))
    player.mix(480)
    player.stop()
    out = player.mix(960)
    assert player.playing() == set()
    assert np.max(np.abs(np.diff(out[:, 0]))) < 0.01
    assert np.all(out[480:] == 0)


def test_limiter_leaves_quiet_sound_alone_and_holds_the_ceiling():
    limiter = Limiter()
    quiet = np.full((480, 2), 0.3, np.float32)
    assert np.allclose(limiter.process(quiet), 0.3)
    loud = limiter.process(np.full((480, 2), 3.0, np.float32))
    assert np.max(np.abs(loud)) <= 0.8901
    for _ in range(100):
        out = limiter.process(quiet)
    assert np.allclose(out, 0.3)


def test_clip_sounds_the_same_and_takes_half_the_memory():
    data = (np.random.default_rng(1).normal(0, 0.4, (5000, 2))).astype(np.float32)  # Louder than 1.0 at times.
    clip = Clip(data)
    assert len(clip) == 5000 and clip.samples.nbytes * 2 == data.nbytes
    assert clip[10:20].dtype == np.float32
    assert np.max(np.abs(clip[0:5000] - data)) < 1e-4
    assert np.all(Clip(np.zeros((10, 2), np.float32))[0:10] == 0)

    plain, packed = Player(), Player()
    plain.play("a", data)
    packed.play("a", clip)
    for _ in range(3):
        assert np.allclose(plain.mix(480), packed.mix(480), atol=1e-4)
    plain.stop()
    packed.stop()
    assert np.allclose(plain.mix(480), packed.mix(480), atol=1e-4)


def test_one_sound_can_be_stopped_alone():
    player = Player()
    for key in ("a", "b"):
        player.play(key, np.ones((RATE, 2), np.float32))
    player.stop("a")
    player.stop("nothing like this")
    assert player.playing() == {"b"}
    player.stop()
    assert player.playing() == set()

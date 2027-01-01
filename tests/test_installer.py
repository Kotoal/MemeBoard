import hashlib
import sys
import zipfile

import pytest

from memeboard import installer, windows


@pytest.fixture
def package(tmp_path):
    path = tmp_path / "cable.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("VBCABLE_Setup_x64.exe", b"setup")
    return path


def test_expected_package_is_unpacked(package, tmp_path):
    good = hashlib.sha256(package.read_bytes()).hexdigest()
    setup = installer.download_cable(tmp_path / "out", package.as_uri(), good)
    assert setup.read_bytes() == b"setup"


def test_changed_package_is_refused(package, tmp_path):
    with pytest.raises(installer.SetupError) as error:
        installer.download_cable(tmp_path / "out", package.as_uri(), "0" * 64)
    assert error.value.page == installer.CABLE_PAGE
    assert not (tmp_path / "out").exists()


def test_no_internet_is_explained(tmp_path):
    with pytest.raises(installer.SetupError, match="интернет"):
        installer.download_cable(tmp_path, (tmp_path / "missing.zip").as_uri())


def test_program_replaces_the_old_version(tmp_path):
    source, target = tmp_path / "Setup.exe", tmp_path / "Programs" / "MemeBoard.exe"
    for version in (b"old", b"new"):
        source.write_bytes(version)
        installer.copy_program(source, target)
    assert target.read_bytes() == b"new"
    assert [file.name for file in target.parent.iterdir()] == ["MemeBoard.exe"]


def test_setup_window_is_only_for_the_downloaded_file(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert not installer.needed()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "MemeBoard-Setup.exe"))
    assert installer.needed()
    monkeypatch.setattr(sys, "executable", str(installer.program_path()))
    assert not installer.needed()


def steps(monkeypatch, tmp_path, cable, answer=0):
    """Runs the whole setup with every change to the computer replaced."""
    done = []
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "MemeBoard-Setup.exe"
    source.write_bytes(b"program")
    monkeypatch.setattr(sys, "executable", str(source))
    monkeypatch.setattr(installer, "is_running", lambda: False)
    monkeypatch.setattr(installer, "cable_ready", lambda: cable.pop(0))
    monkeypatch.setattr(installer, "download_cable", lambda folder: tmp_path / "cable.exe")
    monkeypatch.setattr(installer.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(installer.subprocess, "Popen", lambda command, **more: done.append("open"))
    monkeypatch.setattr(windows, "make_shortcut", lambda path, target, app_id: done.append("shortcut"))
    monkeypatch.setattr(windows, "default_devices", lambda: {(0, 0): "headphones"})
    monkeypatch.setattr(windows, "restore_default_devices", lambda wanted: done.append("restore"))

    def admin(program, arguments):
        done.append("cable")
        return answer
    monkeypatch.setattr(windows, "run_as_admin", admin)
    return done


def test_cable_is_left_alone_when_it_is_already_there(monkeypatch, tmp_path):
    done = steps(monkeypatch, tmp_path, [True])
    installer.install(lambda text: None)
    assert done == ["shortcut", "shortcut", "open"]
    assert installer.program_path().read_bytes() == b"program"


def test_new_cable_gives_the_main_devices_back(monkeypatch, tmp_path):
    done = steps(monkeypatch, tmp_path, [False, False, True])
    installer.install(lambda text: None)
    assert done == ["shortcut", "shortcut", "cable", "restore", "restore", "restore", "open"]


def test_refused_permission_is_explained(monkeypatch, tmp_path):
    done = steps(monkeypatch, tmp_path, [False], answer=None)
    with pytest.raises(installer.SetupError, match="«Да»"):
        installer.install(lambda text: None)
    assert "open" not in done


def test_cable_that_needs_a_restart_is_explained(monkeypatch, tmp_path):
    steps(monkeypatch, tmp_path, [False] * 30)
    with pytest.raises(installer.SetupError, match="Перезагрузи"):
        installer.install(lambda text: None)


def test_open_program_is_not_replaced(monkeypatch, tmp_path):
    done = steps(monkeypatch, tmp_path, [True])
    monkeypatch.setattr(installer, "is_running", lambda: True)
    with pytest.raises(installer.SetupError, match="Закрой"):
        installer.install(lambda text: None)
    assert done == [] and not installer.program_path().exists()


def test_shortcut_points_to_the_program(tmp_path):
    target = tmp_path / "MemeBoard.exe"
    target.write_bytes(b"")
    windows.make_shortcut(tmp_path / "MemeBoard.lnk", target, "Test.App")
    content = (tmp_path / "MemeBoard.lnk").read_bytes()
    assert "MemeBoard.exe".encode("utf-16-le") in content
    assert "Test.App".encode("utf-16-le") in content


def test_only_changed_devices_are_put_back(monkeypatch):
    wanted = {(0, 0): "headphones", (0, 2): "headphones", (1, 0): "headset"}
    monkeypatch.setattr(windows, "default_devices", lambda: {**wanted, (0, 0): "cable"})
    changed = []
    monkeypatch.setattr(windows, "set_default_device", lambda device, role: changed.append((device, role)))
    assert windows.restore_default_devices(wanted) == 1
    assert changed == [("headphones", 0)]

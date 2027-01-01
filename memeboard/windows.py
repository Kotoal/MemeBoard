"""The few things only Windows itself can do: shortcuts, default sound devices
and starting a program as administrator."""
import ctypes
from ctypes import POINTER, byref, c_int, c_ulong, c_void_p, c_wchar_p, wintypes
from uuid import UUID


class Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*UUID(text).bytes_le))


class Com:
    """A COM object. Methods are called by their number in the interface."""

    def __init__(self, pointer):
        self.pointer = pointer

    @classmethod
    def create(cls, class_id, interface):
        ctypes.windll.ole32.CoInitializeEx(None, 2)  # Needed once on every thread.
        pointer = c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(
            byref(Guid(class_id)), None, 1 | 4, byref(Guid(interface)), byref(pointer))
        return cls(pointer)

    def call(self, number, *args):
        table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p))).contents
        method = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *map(type, args))(table[number])
        method(self.pointer, *args)

    def cast(self, interface):
        pointer = c_void_p()
        self.call(0, ctypes.pointer(Guid(interface)), ctypes.pointer(pointer))
        return Com(pointer)

    def __del__(self):
        if self.pointer:
            table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(self.pointer)


# Shortcuts

DESKTOP, START_MENU = 0x10, 0x02


def user_folder(number):
    path = ctypes.create_unicode_buffer(260)
    ctypes.oledll.shell32.SHGetFolderPathW(None, number, None, 0, path)
    return path.value


class _PropertyKey(ctypes.Structure):
    _fields_ = [("group", Guid), ("number", c_ulong)]


class _TextValue(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ushort), ("unused", ctypes.c_ushort * 3),
                ("text", c_wchar_p), ("more", c_void_p)]


def make_shortcut(path, target, app_id):
    link = Com.create("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
    link.call(20, c_wchar_p(str(target)))
    link.call(9, c_wchar_p(str(target.parent)))
    link.call(17, c_wchar_p(str(target)), c_int(0))
    store = link.cast("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
    key = _PropertyKey(Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)
    store.call(6, ctypes.pointer(key), ctypes.pointer(_TextValue(kind=31, text=app_id)))
    store.call(7)
    link.cast("0000010b-0000-0000-C000-000000000046").call(6, c_wchar_p(str(path)), c_int(True))


# Default sound devices: (output or microphone, role) -> device

ROLES = [(flow, role) for flow in (0, 1) for role in (0, 1, 2)]


def default_devices():
    devices = Com.create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6")
    found = {}
    for flow, role in ROLES:
        pointer, text = c_void_p(), c_void_p()
        try:
            devices.call(4, c_int(flow), c_int(role), ctypes.pointer(pointer))
        except OSError:
            continue  # There is no such device on this computer.
        Com(pointer).call(5, ctypes.pointer(text))
        found[flow, role] = ctypes.wstring_at(text.value)
        ctypes.windll.ole32.CoTaskMemFree(text)
    return found


def set_default_device(device, role):
    policy = Com.create("870af99c-171d-4f9e-af0d-e63df40c2bc9", "f8679f50-850a-41cf-9c72-430f290290c8")
    policy.call(13, c_wchar_p(device), c_int(role))


def restore_default_devices(wanted):
    """Changes only what differs. Returns how many were put back."""
    now = default_devices()
    changed = [(device, role) for (flow, role), device in wanted.items() if now.get((flow, role)) != device]
    for device, role in changed:
        set_default_device(device, role)
    return len(changed)


# Programs

class _Execute(ctypes.Structure):
    _fields_ = [("size", c_ulong), ("mask", c_ulong), ("window", c_void_p), ("verb", c_wchar_p),
                ("file", c_wchar_p), ("parameters", c_wchar_p), ("folder", c_wchar_p), ("show", c_int),
                ("instance", c_void_p), ("ids", c_void_p), ("class_name", c_wchar_p), ("key", c_void_p),
                ("hotkey", c_ulong), ("icon", c_void_p), ("process", c_void_p)]


def run_as_admin(program, arguments):
    """Windows asks the user first. Returns the exit code, or None if the user said no."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    task = _Execute(mask=0x40, verb="runas", file=str(program), parameters=arguments,
                    folder=str(program.parent), show=1)
    task.size = ctypes.sizeof(task)
    if not shell32.ShellExecuteExW(byref(task)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            return None
        raise ctypes.WinError(error)
    process, code = c_void_p(task.process), wintypes.DWORD()
    kernel32.WaitForSingleObject(process, 0xFFFFFFFF)
    kernel32.GetExitCodeProcess(process, byref(code))
    kernel32.CloseHandle(process)
    return code.value

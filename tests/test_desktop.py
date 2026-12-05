from __future__ import annotations

import os
import plistlib
import struct
import sys
import zlib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import biodynamic_calendar_app.desktop as desktop


def _png_alpha_bbox(png: bytes) -> tuple[int, int, int, int] | None:
    width, height = struct.unpack(">II", png[16:24])
    offset = 8
    compressed = bytearray()
    while offset < len(png):
        length = struct.unpack(">I", png[offset : offset + 4])[0]
        if png[offset + 4 : offset + 8] == b"IDAT":
            compressed.extend(png[offset + 8 : offset + 8 + length])
        offset += length + 12

    encoded = zlib.decompress(compressed)
    stride = width * 4
    previous = bytearray(stride)
    alpha_points: list[tuple[int, int]] = []
    cursor = 0
    for y in range(height):
        filter_type = encoded[cursor]
        cursor += 1
        filtered = encoded[cursor : cursor + stride]
        cursor += stride
        row = bytearray(stride)
        for index, value in enumerate(filtered):
            left = row[index - 4] if index >= 4 else 0
            above = previous[index]
            upper_left = previous[index - 4] if index >= 4 else 0
            if filter_type == 0:
                predictor = 0
            elif filter_type == 1:
                predictor = left
            elif filter_type == 2:
                predictor = above
            elif filter_type == 3:
                predictor = (left + above) // 2
            else:
                base = left + above - upper_left
                distances = (
                    abs(base - left),
                    abs(base - above),
                    abs(base - upper_left),
                )
                predictor = (left, above, upper_left)[distances.index(min(distances))]
            row[index] = (value + predictor) & 0xFF
        for x in range(width):
            if row[x * 4 + 3]:
                alpha_points.append((x, y))
        previous = row
    if not alpha_points:
        return None
    xs, ys = zip(*alpha_points)
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


class FakeEvent:
    def __init__(self) -> None:
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class FakeProcess:
    def __init__(self) -> None:
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        self.returncode = self.returncode if self.returncode is not None else 0
        return self.returncode


def _fake_webview(calls: list) -> tuple[SimpleNamespace, SimpleNamespace]:
    window = SimpleNamespace(
        events=SimpleNamespace(shown=FakeEvent()),
        native=SimpleNamespace(Icon=None),
        expose=lambda *functions: None,
    )

    def create_window(*args, **kwargs):
        calls.append(("create", args, kwargs))
        return window

    webview = SimpleNamespace(
        create_window=create_window,
        FOLDER_DIALOG=20,
        start=lambda *args, **kwargs: calls.append(("start", args, kwargs)),
    )
    return webview, window


def test_desktop_icons_are_present() -> None:
    assert desktop.DESKTOP_ICON_PATH.is_file()
    assert desktop.WINDOWS_ICON_PATH.is_file()
    png = desktop.DESKTOP_ICON_PATH.read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png[25] == 6
    assert _png_alpha_bbox(png) == (0, 7, 500, 505)
    assert desktop.WINDOWS_ICON_PATH.read_bytes()[:4] == b"\x00\x00\x01\x00"
    icon_count = struct.unpack("<H", desktop.WINDOWS_ICON_PATH.read_bytes()[4:6])[0]
    assert icon_count >= 7


def test_default_window_is_1600_by_1000(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "BD_CALENDAR_GUI_WIDTH",
        "BD_CALENDAR_GUI_HEIGHT",
        "BD_CALENDAR_GUI_X",
        "BD_CALENDAR_GUI_Y",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: None)

    assert desktop._window_geometry() == {
        "width": 1600,
        "height": 1000,
        "x": None,
        "y": None,
    }


def test_geometry_overrides_are_clamped_to_display(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BD_CALENDAR_GUI_WIDTH", "1800")
    monkeypatch.setenv("BD_CALENDAR_GUI_HEIGHT", "1200")
    monkeypatch.setenv("BD_CALENDAR_GUI_X", "12")
    monkeypatch.setenv("BD_CALENDAR_GUI_Y", "40")
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: (1366, 768))

    assert desktop._window_geometry() == {
        "width": 1366,
        "height": 768,
        "x": 12,
        "y": 40,
    }


def test_start_server_uses_current_venv_and_lan_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setenv("BD_CALENDAR_HOST", "0.0.0.0")
    monkeypatch.setenv("BD_CALENDAR_PORT", "8877")
    monkeypatch.setattr(
        desktop.subprocess,
        "Popen",
        lambda args, **kwargs: calls.append((args, kwargs)) or FakeProcess(),
    )

    desktop._start_server()

    assert calls[0][0] == [
        sys.executable,
        "-m",
        "biodynamic_calendar_app",
        "--host",
        "0.0.0.0",
        "--port",
        "8877",
    ]
    assert calls[0][1]["cwd"] == desktop.PROJECT_ROOT
    assert calls[0][1]["env"]["PYTHONPATH"].split(desktop.os.pathsep)[0] == str(
        desktop.PROJECT_ROOT / "src"
    )


def test_health_probe_uses_direct_no_proxy_opener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    opener = SimpleNamespace(
        open=lambda url, timeout: (calls.append((url, timeout)), Response())[1]
    )
    monkeypatch.setattr(desktop, "_direct_opener", opener)

    assert desktop._is_healthy("http://127.0.0.1:8765/", timeout=2.5) is True
    assert calls == [("http://127.0.0.1:8765/healthz", 2.5)]


def test_macos_identity_bundle_and_relaunch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = []
    bundle_path = tmp_path / "Biodynamic Calendar.app"
    python_path = tmp_path / "venv" / "bin" / "python"
    launch_services_calls = []
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop.sys, "executable", str(python_path))
    monkeypatch.setattr(desktop.sys, "argv", ["launcher", "--example"])
    monkeypatch.setattr(desktop, "_macos_app_bundle_path", lambda: bundle_path)
    monkeypatch.delenv(desktop.MACOS_RELAUNCH_ENV, raising=False)
    monkeypatch.delenv(desktop.MACOS_HEADLESS_ENV, raising=False)
    monkeypatch.setattr(
        desktop.os,
        "execve",
        lambda executable, args, env: calls.append((executable, args, env)),
    )
    monkeypatch.setattr(
        desktop.subprocess,
        "run",
        lambda *args, **kwargs: launch_services_calls.append((args, kwargs)),
    )

    assert desktop.relaunch_with_macos_app_identity() is True

    contents_path = bundle_path / "Contents"
    executable_path = contents_path / "MacOS" / desktop.MACOS_APP_NAME
    with (contents_path / "Info.plist").open("rb") as file:
        assert plistlib.load(file) == {
            "CFBundleDisplayName": desktop.MACOS_APP_NAME,
            "CFBundleName": desktop.MACOS_APP_NAME,
            "CFBundleExecutable": desktop.MACOS_APP_NAME,
            "CFBundleIdentifier": desktop.MACOS_BUNDLE_ID,
            "CFBundleIconFile": desktop.MACOS_ICON_NAME,
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": desktop.MACOS_BUNDLE_SHORT_VERSION,
            "CFBundleVersion": desktop.MACOS_BUNDLE_VERSION,
            "NSHighResolutionCapable": True,
        }
    assert (contents_path / "Resources" / desktop.MACOS_ICON_NAME).read_bytes() == (
        desktop.MACOS_ICON_PATH.read_bytes()
    )
    assert executable_path.is_symlink()
    assert os.readlink(executable_path) == str(python_path)
    assert calls[0][0] == executable_path
    assert calls[0][1] == [
        str(executable_path),
        "-m",
        desktop.MACOS_DESKTOP_MODULE,
        "--example",
    ]
    assert calls[0][2][desktop.MACOS_RELAUNCH_ENV] == "1"
    assert calls[0][2]["PYTHONPATH"].split(os.pathsep)[0] == str(
        desktop.PYTHON_PACKAGE_ROOT
    )
    assert launch_services_calls[0][0][0] == (
        [
            str(desktop.MACOS_LSREGISTER_PATH),
            "-f",
            str(bundle_path),
        ]
    )
    assert bundle_path.stat().st_mtime_ns > contents_path.stat().st_mtime_ns


def test_macos_icon_contains_standard_representations() -> None:
    data = desktop.MACOS_ICON_PATH.read_bytes()
    assert data[:4] == b"icns"
    offset = 8
    sizes = set()
    while offset < len(data):
        chunk_length = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        payload = data[offset + 8 : offset + chunk_length]
        if payload.startswith(b"\x89PNG\r\n\x1a\n"):
            sizes.add(struct.unpack(">II", payload[16:24]))
        offset += chunk_length

    assert {(size, size) for size in (32, 64, 128, 256, 512, 1024)} <= sizes


def test_macos_relaunch_preserves_installed_module_search_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundle_path = tmp_path / "Biodynamic Calendar.app"
    installed_root = tmp_path / "venv" / "site-packages"
    calls = []
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setattr(desktop.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setattr(desktop, "PYTHON_PACKAGE_ROOT", installed_root)
    monkeypatch.setattr(desktop, "PROJECT_ROOT", tmp_path / "project-without-src")
    monkeypatch.setattr(desktop, "_macos_app_bundle_path", lambda: bundle_path)
    monkeypatch.delenv(desktop.MACOS_RELAUNCH_ENV, raising=False)
    monkeypatch.delenv(desktop.MACOS_HEADLESS_ENV, raising=False)
    monkeypatch.setenv("PYTHONPATH", "/existing/modules")
    monkeypatch.setattr(desktop.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        desktop.os,
        "execve",
        lambda executable, args, env: calls.append((executable, args, env)),
    )

    assert desktop.relaunch_with_macos_app_identity() is True
    assert calls[0][2]["PYTHONPATH"].split(os.pathsep) == [
        str(installed_root),
        "/existing/modules",
    ]


@pytest.mark.parametrize(
    ("platform", "environment", "frozen"),
    [
        ("linux", {}, False),
        ("darwin", {desktop.MACOS_RELAUNCH_ENV: "1"}, False),
        ("darwin", {desktop.MACOS_HEADLESS_ENV: "1"}, False),
        ("darwin", {}, True),
    ],
)
def test_macos_identity_relaunch_bypasses_unsupported_contexts(
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    environment: dict[str, str],
    frozen: bool,
) -> None:
    monkeypatch.setattr(desktop.sys, "platform", platform)
    monkeypatch.setattr(desktop, "_is_packaged_build", lambda: frozen)
    monkeypatch.delenv(desktop.MACOS_RELAUNCH_ENV, raising=False)
    monkeypatch.delenv(desktop.MACOS_HEADLESS_ENV, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        desktop,
        "_macos_app_bundle_path",
        lambda: pytest.fail("bypass must not create an app bundle"),
    )

    assert desktop.relaunch_with_macos_app_identity() is False


def test_macos_identity_relaunch_detects_existing_app_bundle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        desktop.sys,
        "executable",
        "/Applications/Biodynamic Calendar.app/Contents/MacOS/Biodynamic Calendar",
    )

    assert desktop._is_packaged_build() is True


def test_gui_starts_and_stops_only_server_it_owns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list = []
    fake_webview, _ = _fake_webview(calls)
    process = FakeProcess()
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setenv(desktop.MACOS_RELAUNCH_ENV, "1")
    monkeypatch.setattr(desktop, "_is_healthy", lambda _url: False)
    monkeypatch.setattr(desktop, "_wait_for_health", lambda _url, _process: True)
    monkeypatch.setattr(desktop, "_start_server", lambda: process)
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: None)
    monkeypatch.delenv("BD_CALENDAR_GUI_URL", raising=False)

    assert desktop.main() == 0
    assert process.terminated is True
    assert calls[0][0] == "create"
    assert calls[0][1] == ("Biodynamic Calendar", "http://127.0.0.1:8765/")
    assert calls[0][2]["width"] == 1600
    assert calls[0][2]["height"] == 1000
    assert calls[0][2]["min_size"] == (1100, 700)
    assert calls[1] == ("start", (), {})


def test_gui_attaches_without_stopping_existing_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list = []
    fake_webview, _ = _fake_webview(calls)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    monkeypatch.setenv(desktop.MACOS_RELAUNCH_ENV, "1")
    monkeypatch.setattr(desktop, "_is_healthy", lambda _url: True)
    monkeypatch.setattr(desktop, "_wait_for_health", lambda _url, process: process is None)
    monkeypatch.setattr(
        desktop,
        "_start_server",
        lambda: pytest.fail("an existing server must not be replaced"),
    )
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: None)

    assert desktop.main() == 0
    assert calls[-1] == ("start", (), {})


def test_linux_installs_matching_desktop_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    identity_calls = []
    fake_glib = SimpleNamespace(
        set_prgname=lambda value: identity_calls.append(("prgname", value)),
        set_application_name=lambda value: identity_calls.append(("name", value)),
    )
    fake_gi = ModuleType("gi")
    fake_gi.__path__ = []
    fake_repository = ModuleType("gi.repository")
    fake_repository.GLib = fake_glib
    monkeypatch.setitem(sys.modules, "gi", fake_gi)
    monkeypatch.setitem(sys.modules, "gi.repository", fake_repository)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    desktop_path = desktop.configure_linux_app_identity()

    assert identity_calls == [
        ("prgname", desktop.LINUX_APP_ID),
        ("name", "Biodynamic Calendar"),
    ]
    assert desktop_path == tmp_path / "applications" / f"{desktop.LINUX_APP_ID}.desktop"
    text = desktop_path.read_text(encoding="utf-8")
    assert "Name=Biodynamic Calendar\n" in text
    assert f"Icon={desktop.DESKTOP_ICON_PATH}\n" in text
    assert f"StartupWMClass={desktop.LINUX_APP_ID}\n" in text


def test_linux_launcher_passes_icon_to_gtk(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list = []
    fake_webview, _ = _fake_webview(calls)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(desktop, "configure_linux_app_identity", lambda: None)
    monkeypatch.setattr(desktop, "_is_healthy", lambda _url: True)
    monkeypatch.setattr(desktop, "_wait_for_health", lambda _url, _process: True)
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: None)

    assert desktop.main() == 0
    assert calls[-1] == (
        "start",
        (),
        {"gui": "gtk", "icon": str(desktop.DESKTOP_ICON_PATH)},
    )


def test_windows_launcher_applies_ico(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list = []
    fake_webview, window = _fake_webview(calls)
    icon_instances = []

    class FakeIcon:
        def __init__(self, path: str) -> None:
            icon_instances.append(path)

    drawing = ModuleType("System.Drawing")
    drawing.Icon = FakeIcon
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setitem(sys.modules, "System.Drawing", drawing)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop, "_is_healthy", lambda _url: True)
    monkeypatch.setattr(desktop, "_wait_for_health", lambda _url, _process: True)
    monkeypatch.setattr(desktop, "_available_screen_size", lambda: None)

    assert desktop.main() == 0
    window.events.shown.handlers[0]()
    assert icon_instances == [str(desktop.WINDOWS_ICON_PATH)]
    assert isinstance(window.native.Icon, FakeIcon)


def test_macos_icon_callback_sets_application_icon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    icon = object()

    class FakeNSImage:
        @classmethod
        def alloc(cls):
            return cls()

        def initWithContentsOfFile_(self, path: str):
            calls.append(("load", path))
            return icon

    fake_application = SimpleNamespace(
        setApplicationIconImage_=lambda value: calls.append(("set", value))
    )
    appkit = ModuleType("AppKit")
    appkit.NSApplication = SimpleNamespace(
        sharedApplication=lambda: fake_application
    )
    appkit.NSImage = FakeNSImage
    pyobjc_tools = ModuleType("PyObjCTools")
    pyobjc_tools.AppHelper = SimpleNamespace(callAfter=lambda callback: callback())
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "PyObjCTools", pyobjc_tools)

    desktop.set_macos_app_icon()

    assert calls == [("load", str(desktop.DESKTOP_ICON_PATH)), ("set", icon)]


def test_archive_folder_picker_only_exposes_loopback_and_checks_origin(tmp_path):
    base_url = "http://127.0.0.1:8765/"
    calls = []
    exposed = []

    def choose(dialog_type):
        calls.append(dialog_type)
        return (str(tmp_path),)

    window = SimpleNamespace(
        expose=exposed.append,
        get_current_url=lambda: base_url,
        create_file_dialog=choose,
    )
    desktop._archive_folder_picker(window, "http://calendar.example:8765/", 20)
    assert not exposed
    desktop._archive_folder_picker(window, base_url, 20)
    picker = exposed.pop()
    assert picker() == str(tmp_path)
    window.get_current_url = lambda: "http://127.0.0.1:8766/"
    assert picker() is None
    window.get_current_url = lambda: "https://example.com/"
    assert picker() is None
    assert calls == [20]

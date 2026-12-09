import os
import subprocess
from pathlib import Path

import pytest


def test_bash_install_scripts_write_install_log_with_required_context():
    helper = Path("scripts/install_logging.sh").read_text(encoding="utf-8")
    linux_script = Path("scripts/install_linux.sh").read_text(encoding="utf-8")
    macos_script = Path("scripts/install_macos.sh").read_text(encoding="utf-8")

    assert "install.log" in helper
    assert "Hostname:" in helper
    assert "User:" in helper
    assert "Working dir:" in helper
    assert "OS name/version:" in helper
    assert "Kernel:" in helper
    assert "Platform/arch:" in helper
    assert "Hardware model:" in helper
    assert "CPU:" in helper
    assert "Memory:" in helper
    assert "Free disk space:" in helper
    assert "Target PROJECT_DIR:" in helper
    assert "Git branch/revision/worktree state" in helper
    assert "Key tool versions" in helper
    assert "install_log_step" in linux_script
    assert "init_install_log" in linux_script
    assert "init_install_log" in macos_script


def test_windows_install_script_writes_install_log_with_required_context():
    script = Path("scripts/install_windows.ps1").read_text(encoding="utf-8")

    assert "install.log" in script
    assert "Start-Transcript" in script
    assert "Hostname:" in script
    assert "User:" in script
    assert "Working dir:" in script
    assert "OS name/version:" in script
    assert "Kernel:" in script
    assert "Platform/arch:" in script
    assert "Hardware model:" in script
    assert "CPU:" in script
    assert "Memory:" in script
    assert "Free disk space:" in script
    assert "Target PROJECT_DIR:" in script
    assert "Git branch/revision/worktree state" in script
    assert "Key tool versions" in script
    assert "Write-Step" in script


def test_installers_target_user_runtime_and_include_desktop_launcher():
    macos_script = Path("scripts/install_macos.sh").read_text(encoding="utf-8")
    linux_script = Path("scripts/install_linux.sh").read_text(encoding="utf-8")
    windows_script = Path("scripts/install_windows.ps1").read_text(encoding="utf-8")
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")

    for script in (macos_script, linux_script):
        assert '${HOME}/Ponoma' in script
        assert 'INSTALL_STATE_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/biodynamic-calendar"' in script
        assert 'INSTALL_STATE_FILE=' in script
        assert 'install_state_temp="${INSTALL_STATE_FILE}.tmp.$$"' in script
        assert 'run_bd_calendar_gui.sh' in script
        assert "import webview" in script

    assert 'Join-Path $env:USERPROFILE "Ponoma"' in windows_script
    assert 'System.Windows.Forms.FolderBrowserDialog' in windows_script
    assert '$InstallStateFile = Join-Path $InstallStateDir "install-location.txt"' in windows_script
    assert '$InstallDir = Join-Path $LocationDialog.SelectedPath "Ponoma"' in windows_script
    assert "run_bd_calendar_gui.cmd" in windows_script
    assert "import webview" in windows_script
    assert '"pywebview==5.4"' in pyproject
    assert 'biodynamic-calendar = "biodynamic_calendar_app.desktop:main"' in pyproject


@pytest.mark.parametrize(
    ("remembered_name", "selected_name", "initial_name", "app_name"),
    [
        (None, ".", ".", "Ponoma"),
        ("Installed Calendar", "Installed Calendar", "Installed Calendar", "Installed Calendar"),
        ("Missing Calendar", "Ponoma", "Ponoma", "Ponoma"),
        ("Missing Calendar", "Biodynamic_Calendar", "Ponoma", "Biodynamic_Calendar"),
        ("Installed Calendar", "New Parent", "Installed Calendar", "New Parent/Ponoma"),
        ("Installed Calendar", None, "Installed Calendar", None),
    ],
)
def test_macos_installer_prefills_native_folder_selection(tmp_path, remembered_name, selected_name, initial_name, app_name):
    script = Path("scripts/install_macos.sh").read_text(encoding="utf-8")
    # Run the folder selection phase without installing files or launching a native window.
    selection, separator, _ = script.partition('\nVENV_DIR=')
    assert separator
    selection = selection.replace(
        'DEFAULT_APP_DIR="${HOME}/Ponoma"', 'DEFAULT_APP_DIR="$BD_TEST_DEFAULT_APP_DIR"',
    )
    fixture_script = tmp_path / "select-install-folder.sh"
    fixture_script.write_text(selection + '\nprintf "%s\\n" "$APP_DIR"\n', encoding="utf-8")
    config_dir = tmp_path / "config"
    state_file = config_dir / "biodynamic-calendar" / "install-location"
    state_file.parent.mkdir(parents=True)
    if remembered_name:
        state_file.write_text(f"{tmp_path / remembered_name}\n", encoding="utf-8")
        (tmp_path / "Ponoma").mkdir()
    for folder in ("Installed Calendar", "Biodynamic_Calendar", "New Parent"):
        (tmp_path / folder).mkdir()
    picker = tmp_path / "osascript"
    picker.write_text(
        '#!/bin/sh\n'
        'test "$1" = - || exit 2\n'
        'printf "%s\\n" "$2" > "$BD_TEST_PICKER_LOG"\n'
        'if [ -z "$BD_TEST_SELECTED_DIR" ]; then exit 1; fi\n'
        'printf "%s/\\n" "$BD_TEST_SELECTED_DIR"\n',
        encoding="utf-8",
    )
    picker.chmod(0o755)
    result = subprocess.run(
        ["bash", str(fixture_script)], capture_output=True, text=True,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "XDG_CONFIG_HOME": str(config_dir),
            "BD_CALENDAR_INSTALL_DIR": "",
            "BD_TEST_DEFAULT_APP_DIR": str(tmp_path / "Ponoma"),
            "BD_TEST_PICKER_LOG": str(tmp_path / "picker-location"),
            "BD_TEST_SELECTED_DIR": str(tmp_path / selected_name) if selected_name else "",
        },
    )
    assert (tmp_path / "picker-location").read_text(encoding="utf-8").strip() == str(tmp_path / initial_name)
    if app_name is None:
        assert result.returncode == 1
        assert "installation was cancelled" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == str(tmp_path / app_name)


def test_linux_installer_prefers_native_folder_selection():
    script = Path("scripts/install_linux.sh").read_text(encoding="utf-8")

    assert "choose_install_parent()" in script
    assert "zenity --file-selection --directory" in script
    assert "kdialog --getexistingdirectory" in script
    assert "from tkinter import filedialog" in script


@pytest.mark.parametrize(
    ("remembered", "selected_parent", "explicit", "expected"),
    [
        (None, None, None, "Ponoma"),
        (None, ".", None, "Ponoma"),
        ("missing/Biodynamic_Calendar", None, None, "Ponoma"),
        ("Biodynamic_Calendar", ".", None, "Biodynamic_Calendar"),
        ("Biodynamic_Calendar", "other", None, "other/Ponoma"),
        ("Biodynamic_Calendar", None, "custom", "custom"),
    ],
)
def test_linux_installer_resolves_runtime_folder(tmp_path, remembered, selected_parent, explicit, expected):
    selection, separator, _ = Path("scripts/install_linux.sh").read_text().partition("\nSERVICE_NAME=")
    assert separator
    selection = selection.replace(
        'DEFAULT_APP_DIR="${HOME}/Ponoma"', 'DEFAULT_APP_DIR="$BD_TEST_DEFAULT_APP_DIR"',
    )
    config_dir = tmp_path / "config"
    state_file = config_dir / "biodynamic-calendar" / "install-location"
    state_file.parent.mkdir(parents=True)
    if remembered:
        state_file.write_text(f"{tmp_path / remembered}\n")
    (tmp_path / "Biodynamic_Calendar").mkdir()
    (tmp_path / "other").mkdir()
    picker = tmp_path / "zenity"
    picker.write_text('#!/bin/sh\nprintf "%s\\n" "$BD_TEST_SELECTED_PARENT"\n')
    picker.chmod(0o755)
    fixture_script = tmp_path / "select-install-folder.sh"
    fixture_script.write_text(selection + '\nprintf "%s\\n" "$APP_DIR"\n')
    result = subprocess.run(
        ["bash", str(fixture_script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "DISPLAY": ":test" if selected_parent else "",
            "WAYLAND_DISPLAY": "",
            "XDG_CONFIG_HOME": str(config_dir),
            "BD_CALENDAR_INSTALL_DIR": str(tmp_path / explicit) if explicit else "",
            "BD_TEST_DEFAULT_APP_DIR": str(tmp_path / "Ponoma"),
            "BD_TEST_SELECTED_PARENT": str(tmp_path / selected_parent) if selected_parent else "",
        },
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == str(tmp_path / expected)


def test_linux_desktop_install_uses_system_gtk_and_webkit():
    script = Path("scripts/install_linux.sh").read_text(encoding="utf-8")

    assert 'python3 -m venv --system-site-packages "$VENV_DIR"' in script
    assert 'gi.require_version("Gtk", "3.0")' in script
    assert 'gi.require_version("WebKit2", "4.1")' in script


def test_checkout_gui_launchers_can_use_installed_runtime():
    shell_launcher = Path("run_bd_calendar_gui.sh").read_text(encoding="utf-8")
    powershell_launcher = Path("run_bd_calendar_gui.ps1").read_text(encoding="utf-8")
    cmd_launcher = Path("run_bd_calendar_gui.cmd").read_text(encoding="utf-8")

    assert '${BD_CALENDAR_INSTALL_DIR:-${HOME}/Ponoma}' in shell_launcher
    assert "Using installed Biodynamic Calendar runtime" in shell_launcher
    assert 'Join-Path $env:USERPROFILE "Ponoma"' in powershell_launcher
    assert "Using installed Biodynamic Calendar runtime" in powershell_launcher
    assert "%USERPROFILE%\\Ponoma\\" in cmd_launcher
    assert "Using installed Biodynamic Calendar runtime" in cmd_launcher


def test_linux_install_can_offer_systemd_user_autostart():
    script = Path("scripts/install_linux.sh").read_text(encoding="utf-8")

    assert "Enable BD Calendar auto-start for this Linux user with systemd?" in script
    assert "systemctl --user show-environment" in script
    assert "biodynamic-calendar.service" in script
    assert "ExecStart=$APP_DIR/.venv/bin/biodynamic-calendar-server --host $SERVICE_HOST --port $SERVICE_PORT" in script
    assert "The service binds to $SERVICE_HOST on port $SERVICE_PORT." in script
    assert "stop_existing_systemd_user_service" in script
    assert "systemctl --user enable \"$SERVICE_NAME\"" in script
    assert "systemctl --user restart \"$SERVICE_NAME\"" in script


def test_linux_uninstall_removes_systemd_services_and_preserves_data_by_default():
    script = Path("scripts/uninstall_linux.sh").read_text(encoding="utf-8")

    assert "systemctl --user disable --now \"$SERVICE_NAME\"" in script
    assert "rm -f \"$SERVICE_PATH\"" in script
    assert "SYSTEM_SERVICE_PATH=\"/etc/systemd/system/$SERVICE_NAME\"" in script
    assert "sudo systemctl disable --now $SERVICE_NAME" in script
    assert "Preserved local data in $DATA_DIR." in script
    assert "--purge-data" in script

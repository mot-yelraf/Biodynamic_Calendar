#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_APP_DIR="${HOME}/Ponoma"
INSTALL_STATE_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/biodynamic-calendar"
INSTALL_STATE_FILE="${INSTALL_STATE_DIR}/install-location"

remembered_app_dir=""
if [[ -f "$INSTALL_STATE_FILE" ]]; then
  IFS= read -r remembered_app_dir < "$INSTALL_STATE_FILE" || true
fi
case "$remembered_app_dir" in
  ""|/) remembered_app_dir="$DEFAULT_APP_DIR" ;;
esac

choose_install_folder() {
  local initial_dir="$1"
  osascript - "$initial_dir" <<'APPLESCRIPT'
on run argv
  set initialFolder to POSIX file (item 1 of argv) as alias
  set chosenFolder to choose folder with prompt "Choose the existing installation folder to update it, or choose a parent folder to create Ponoma there." default location initialFolder
  return POSIX path of chosenFolder
end run
APPLESCRIPT
}

resolve_selected_install_dir() {
  local selected_dir="${1%/}"
  local folder_name
  folder_name="$(basename -- "$selected_dir")"
  if [[ "$selected_dir" -ef "$remembered_app_dir" || "$folder_name" == "Ponoma" || "$folder_name" == "Biodynamic_Calendar" ]]; then
    printf '%s\n' "$selected_dir"
  else
    printf '%s/Ponoma\n' "$selected_dir"
  fi
}

if [[ -n "${BD_CALENDAR_INSTALL_DIR:-}" ]]; then
  APP_DIR="$BD_CALENDAR_INSTALL_DIR"
else
  initial_dir="$remembered_app_dir"
  if [[ ! -d "$initial_dir" ]]; then
    if [[ -d "$DEFAULT_APP_DIR" ]]; then
      initial_dir="$DEFAULT_APP_DIR"
    else
      initial_dir="$(dirname -- "$remembered_app_dir")"
      if [[ ! -d "$initial_dir" ]]; then
        initial_dir="$HOME"
      fi
    fi
  fi
  selection_status=0
  selected_folder="$(choose_install_folder "$initial_dir")" || selection_status=$?
  if [[ "$selection_status" -ne 0 ]]; then
    printf 'Biodynamic Calendar installation was cancelled.\n' >&2
    exit 1
  fi
  APP_DIR="$(resolve_selected_install_dir "$selected_folder")"
fi
VENV_DIR="$APP_DIR/.venv"

case "$APP_DIR" in
  ""|/|"$HOME")
    printf 'BD_CALENDAR_INSTALL_DIR must name a dedicated application directory.\n' >&2
    exit 1
    ;;
esac

if [[ ! -x /usr/bin/say || ! -x /usr/bin/afplay ]]; then
  printf 'Biodynamic Calendar requires the built-in macOS say and afplay commands.\n' >&2
  exit 1
fi

mkdir -p "$APP_DIR" "$APP_DIR/src" "$APP_DIR/static" "$APP_DIR/templates" "$APP_DIR/scripts"
if [[ "$SOURCE_DIR" != "$APP_DIR" ]]; then
  cp "$SOURCE_DIR/Biodynamic_Calendar.py" "$APP_DIR/Biodynamic_Calendar.py"
  cp "$SOURCE_DIR/pyproject.toml" "$APP_DIR/pyproject.toml"
  cp "$SOURCE_DIR/README.md" "$APP_DIR/README.md"
  cp "$SOURCE_DIR/LICENSE" "$APP_DIR/LICENSE"
  cp "$SOURCE_DIR"/run_bd_calendar_* "$APP_DIR/"
  cp -R "$SOURCE_DIR/src/." "$APP_DIR/src/"
  cp -R "$SOURCE_DIR/static/." "$APP_DIR/static/"
  cp -R "$SOURCE_DIR/templates/." "$APP_DIR/templates/"
  cp -R "$SOURCE_DIR/scripts/." "$APP_DIR/scripts/"
fi

source "$APP_DIR/scripts/install_logging.sh"
init_install_log \
  "$APP_DIR" \
  "$VENV_DIR" \
  "pyproject.toml project dependencies plus .[dev]" \
  "none"

install_log_step "Changing to project directory: $APP_DIR"
cd "$APP_DIR"
install_log_step "Creating virtual environment: $VENV_DIR"
python3 -m venv "$VENV_DIR"
install_log_step "Activating virtual environment: $VENV_DIR"
source "$VENV_DIR/bin/activate"
install_log_step "Upgrading pip, setuptools, and wheel"
python -m pip install --upgrade pip setuptools wheel
install_log_step "Installing project dependencies into $VENV_DIR"
python -m pip install -e ".[dev]"
install_log_step "Verifying pywebview desktop runtime"
python -c 'import webview; from biodynamic_calendar_app.desktop import main'

chmod +x "$APP_DIR/run_bd_calendar_gui.sh"
chmod +x "$APP_DIR/run_bd_calendar_server.sh"
install_log_step "Creating Finder launch icon"
python -m biodynamic_calendar_app.launch_icons "$APP_DIR"
install_log_step "Remembering install location: $APP_DIR"
mkdir -p "$INSTALL_STATE_DIR"
install_state_temp="${INSTALL_STATE_FILE}.tmp.$$"
printf '%s\n' "$APP_DIR" > "$install_state_temp"
mv "$install_state_temp" "$INSTALL_STATE_FILE"

cat <<EOF
Ready.

Open ~/Applications/Ponoma.app in Finder, or run:
  $APP_DIR/run_bd_calendar_gui.sh

Start only the LAN server:
  $APP_DIR/run_bd_calendar_server.sh

Browse on this Mac:
  http://127.0.0.1:8765

Browse from another device on this network:
  open http://<this-Mac-IP>:8765
  find this Mac's IP with: ipconfig getifaddr en0
EOF

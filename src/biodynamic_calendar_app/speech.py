"""Synthesize speech locally and play scheduled audio on the calendar host."""

import asyncio
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from .localization import DisplayLocale


# Candidates are ordered female, then male, within each macOS voice locale.
APPLE_VOICES = {
    "ar": {"ar_001": ((), ("Majed", "Maged")), "ar_SA": ((), ("Majed", "Maged"))},
    "de": {"de_DE": (("Anna", "Petra", "Flo"), ("Markus", "Yannick", "Eddy"))},
    "en": {"en_US": (("Samantha", "Victoria"), ("Reed", "Eddy", "Alex", "Fred")),
           "en_GB": (("Serena", "Kate", "Flo"), ("Daniel", "Eddy"))},
    "es": {"es_MX": (("Paulina", "Flo"), ("Juan", "Eddy")),
           "es_ES": (("Mónica", "Monica", "Flo"), ("Jorge", "Eddy"))},
    "fr": {"fr_CA": (("Amélie", "Amelie", "Flo"), ("Nicolas", "Eddy")),
           "fr_FR": (("Audrey", "Aurélie", "Aurelie", "Flo"), ("Thomas", "Jacques", "Eddy"))},
    "hi": {"hi_IN": (("Lekha",), ())},
    "it": {"it_IT": (("Alice", "Flo"), ("Luca", "Eddy"))},
    "ja": {"ja_JP": (("Kyoko", "Flo"), ("Otoya", "Eddy"))},
    "nl": {"nl_NL": (("Claire",), ("Xander",)), "nl_BE": (("Ellen",), ())},
    "pl": {"pl_PL": (("Zosia",), ())},
    "pt": {"pt_BR": (("Luciana", "Flo"), ("Felipe", "Eddy")),
           "pt_PT": (("Joana",), ("Joaquim",))},
    "uk": {"uk_UA": (("Lesya",), ())},
    "zh": {"zh_CN": (("Tingting", "Flo"), ("Eddy", "Reed"))},
}

ESPEAK_LANGUAGES = {
    "en-US": "en-us", "es-419": "es-419", "pt-BR": "pt-br", "zh-Hans-CN": "cmn",
}
ESPEAK_REGIONS = {
    "en-GB": "en-gb", "es-ES": "es", "pt-PT": "pt-pt",
}


def _espeak_language(locale: DisplayLocale) -> str:
    return ESPEAK_REGIONS.get(
        locale.region, ESPEAK_LANGUAGES.get(locale.language, locale.language.split("-")[0]),
    )


def _run(command: list[str], *, source: bytes | None = None) -> str:
    result = subprocess.run(
        command, input=source, capture_output=True, timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip()[-300:])
    return result.stdout.decode("utf-8", errors="replace")


def _apple_voice(locale: DisplayLocale, voice: str) -> str:
    listing = _run(["/usr/bin/say", "-v", "?"])
    installed = {
        (region, name.partition(" (")[0]): name
        for name, region in re.findall(r"^(.+?)\s+([a-z]{2,3}_[A-Za-z0-9_]+)\s+#", listing, re.M)
    }
    regions = APPLE_VOICES[locale.language.split("-")[0]]
    region_parts = locale.region.split("-")
    preferred = f"{region_parts[0]}_{region_parts[-1]}"
    for region in sorted(regions, key=lambda tag: tag != preferred):
        for name in regions[region][voice == "male"]:
            if (region, name) in installed:
                return installed[region, name]
    raise RuntimeError("Download a matching voice in macOS System Settings to enable speech.")


def _espeak_executable() -> str | None:
    executable = shutil.which("espeak-ng")
    if executable or os.name != "nt":
        return executable
    for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if folder := os.environ.get(key):
            base = Path(folder) / ("Programs" if key == "LOCALAPPDATA" else "")
            path = base / "eSpeak NG" / "espeak-ng.exe"
            if path.is_file():
                return str(path)
    return None


def render_speech(text: str, locale: DisplayLocale, voice: str) -> bytes:
    if voice not in ("male", "female") or not text.strip():
        raise ValueError("Select a voice to enable speech.")
    # Both engines recognize inline directives delimited by square brackets.
    text = text.translate(str.maketrans("[]", "［］"))
    with tempfile.TemporaryDirectory(prefix="bd-calendar-speech-") as directory:
        output = Path(directory) / "speech.wav"
        if platform.system() == "Darwin":
            source = output.with_suffix(".txt")
            source.write_text(text, encoding="utf-8")
            _run([
                "/usr/bin/say", "-v", _apple_voice(locale, voice), "--file-format=WAVE",
                "--data-format=LEI16", "-o", str(output), "-f", str(source),
            ])
        else:
            executable = _espeak_executable()
            if executable is None:
                raise RuntimeError("Install eSpeak NG on the calendar host to enable speech.")
            language = _espeak_language(locale)
            variant = "m2" if voice == "male" else "f2"
            _run([executable, "-b", "1", "-v", f"{language}+{variant}", "-w", str(output), "--stdin"],
                 source=text.encode("utf-8"))
        with wave.open(str(output), "rb") as clip:
            if not clip.readframes(1):
                raise RuntimeError("The speech engine returned empty audio.")
        return output.read_bytes()


async def play_on_host(audio: bytes) -> None:
    system = platform.system()
    with tempfile.TemporaryDirectory(prefix="bd-calendar-play-") as directory:
        output = Path(directory) / "speech.wav"
        output.write_bytes(audio)
        if system == "Darwin":
            commands = [["/usr/bin/afplay", str(output)]]
        elif system == "Windows":
            commands = [[sys.executable, "-c",
                         "import sys, winsound; winsound.PlaySound(sys.argv[1], winsound.SND_FILENAME)",
                         str(output)]]
        else:
            commands = [[player, str(output)] for name in ("pw-play", "paplay", "aplay")
                        if (player := shutil.which(name))]
        with wave.open(str(output), "rb") as clip:
            timeout = clip.getnframes() / clip.getframerate() + 10
        for command in commands:
            try:
                process = await asyncio.create_subprocess_exec(
                    *command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            except OSError:
                continue
            try:
                if await asyncio.wait_for(process.wait(), timeout) == 0:
                    return
            except TimeoutError:
                pass
            finally:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
    raise RuntimeError("Scheduled audio could not play. Check the calendar host's audio output.")

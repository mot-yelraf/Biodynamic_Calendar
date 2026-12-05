"""Resolve the interface catalog and browser formatting locale for each viewer."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_LOCALE = "en-US"
LANGUAGE_MODES = ("system", "english")
CATALOG_PATH = Path(__file__).resolve().parents[2] / "static" / "locales"
CATALOGS = {
    "ar": "ar",
    "de": "de-DE",
    "es": "es-419",
    "fr": "fr-CA",
    "hi": "hi-IN",
    "it": "it-IT",
    "ja": "ja-JP",
    "nl": "nl-NL",
    "pl": "pl-PL",
    "pt": "pt-BR",
    "uk": "uk-UA",
    "zh": "zh-Hans-CN",
}
_PREFERENCE = re.compile(
    r"(?P<language>[a-z]{2,8})(?:-(?P<script>[a-z]{4}))?"
    r"(?:-(?P<region>[a-z]{2}|[0-9]{3}))?"
    r"(?:\s*;\s*q=(?P<quality>0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?",
    re.IGNORECASE | re.ASCII,
)


@lru_cache
def _catalog(language: str) -> dict[str, str]:
    if language == DEFAULT_LOCALE:
        return {}
    return json.loads((CATALOG_PATH / f"{language}.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class DisplayLocale:
    language: str = DEFAULT_LOCALE
    region: str = DEFAULT_LOCALE

    @property
    def direction(self) -> str:
        return "rtl" if self.language == "ar" else "ltr"

    def translate(self, message: str) -> str:
        return _catalog(self.language).get(message, message)

    def bootstrap(self) -> dict[str, object]:
        return {"region": self.region, "messages": _catalog(self.language)}

    def headers(self) -> dict[str, str]:
        return {"Content-Language": self.language, "Vary": "Accept-Language", "Cache-Control": "no-cache"}


def normalize_language_mode(value: object) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in LANGUAGE_MODES else "system"


def resolve_display_locale(mode: str, accept_language: str) -> DisplayLocale:
    if mode != "system":
        return DisplayLocale()
    preferences = []
    for item in accept_language.split(","):
        match = _PREFERENCE.fullmatch(item.strip())
        if match and (quality := float(match["quality"] or 1)) > 0:
            preferences.append((quality, match))
    if not preferences:
        return DisplayLocale()
    _, preference = max(preferences, key=lambda item: item[0])
    base = preference["language"].lower()
    script = (preference["script"] or "").title()
    region = (preference["region"] or "").upper()
    language = CATALOGS.get(base, DEFAULT_LOCALE)
    if base == "zh" and (script == "Hant" or (not script and region in {"HK", "MO", "TW"})):
        language = DEFAULT_LOCALE
    if region or script:
        return DisplayLocale(language, "-".join(part for part in (base, script, region) if part))
    return DisplayLocale(language, language)

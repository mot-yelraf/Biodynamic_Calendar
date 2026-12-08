"""Validate, compose, and schedule calendar announcements in location time."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import wave
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Annotated, Iterable, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from biodynamic_calendar import BiodynamicConfig, get_astro_payload
from biodynamic_calendar.core import _daily_summary_sections
from biodynamic_calendar.summary_messages import SummaryMessage, SummaryValue

from .localization import DEFAULT_LOCALE, DisplayLocale, resolve_display_locale
from .speech import play_on_host, render_speech
from .sun_info import local_sun_events


if TYPE_CHECKING:
    from .config_store import CalendarStore


LOGGER = logging.getLogger("uvicorn.error")
Voice = Literal["none", "female", "male"]
Action = Literal["moon_attributes", "planetary_aspects", "moon_phase", "moon_times", "summary"]
ACTIONS = {
    "moon_attributes": "Moon Attributes",
    "planetary_aspects": "Planetary Aspects",
    "moon_phase": "Moon Phase",
    "moon_times": "Moonrise and Moonset",
    "summary": "Summary",
}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MAX_ANNOUNCEMENTS = 24


class Announcement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=80)
    enabled: bool = False
    schedule: Literal["time", "sunrise", "sunset"] = "time"
    time: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")] | None = None
    weekdays: list[Annotated[int, Field(strict=True, ge=0, le=6)]] = Field(min_length=1, max_length=7)
    actions: list[Action] = Field(min_length=1, max_length=len(ACTIONS))

    @model_validator(mode="after")
    def require_fixed_time(self) -> Announcement:
        if self.schedule == "time" and self.time is None:
            raise ValueError("Time is required for a fixed-time announcement")
        return self

    @field_validator("weekdays", "actions")
    @classmethod
    def unique_selections(cls, selections):
        if len(set(selections)) != len(selections):
            raise ValueError("Duplicate selection")
        return selections


class AnnouncementList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    announcements: list[Announcement] = Field(max_length=MAX_ANNOUNCEMENTS)
    selected_date_enabled: bool | None = None

    @field_validator("announcements")
    @classmethod
    def unique_ids(cls, rules: list[Announcement]) -> list[Announcement]:
        if len({rule.id for rule in rules}) != len(rules):
            raise ValueError("Duplicate announcement ID")
        return rules


class VoiceSettings(BaseModel):
    voice: Voice = "none"
    locale: str = Field(default=DEFAULT_LOCALE, max_length=35)

    def display_locale(self, mode: str) -> DisplayLocale:
        return resolve_display_locale(mode, self.locale)


def _translate_summary_text(source: str, display: DisplayLocale) -> str:
    prefix, separator, message = source.partition(": ")
    if separator and prefix in (
        "Suggestion", "Caution", "Timing", "Observation", "Plant Condition", "Plant Plan", "Plant Attributes",
    ):
        return f"{display.translate(prefix)}: {display.translate(message)}"
    return display.translate(source)


def _speech_value(value, display: DisplayLocale) -> str:
    if isinstance(value, SummaryMessage):
        return _translate_summary_text(value.text, display).format_map({
            key: _speech_value(item, display) for key, item in value.values.items()
        })
    if isinstance(value, list):
        return ". ".join(_speech_value(item, display) for item in value)
    if isinstance(value, SummaryValue):
        text = str(value.value)
        if value.kind in ("label", "labels", "bodies"):
            return ", ".join(display.translate(part) for part in text.replace("–", ", ").split(", "))
        if value.kind == "timestamp":
            text = datetime.fromisoformat(text).strftime("%Y-%m-%d %H:%M") if text and text != "--" else text
        return text
    return _translate_summary_text(str(value), display)


def _moon_attributes(cosmic: dict) -> list:
    lines = []
    direction = cosmic.get("moon_direction_window") or {}
    if direction.get("direction"):
        lines.append(SummaryMessage("Moon Direction: {direction}", direction=SummaryValue("label", direction["direction"])))
    if direction.get("start") and direction.get("end"):
        lines.append(SummaryMessage(
            "Moon Direction Window: {start} to {end}",
            start=SummaryValue("timestamp", direction["start"]), end=SummaryValue("timestamp", direction["end"]),
        ))
    distance = cosmic.get("moon_distance") or {}
    if distance:
        lines.append(SummaryMessage(
            "Moon Distance / Declination: {distance} km, {trend}; declination {degrees}°",
            distance=distance["km"], trend=SummaryValue("label", distance["trend"]),
            degrees=distance["declination_deg"],
        ))
        for event in distance.get("events", []):
            lines.append(SummaryMessage(
                "{kind}: {time} ({distance} km)", kind=SummaryValue("label", event["kind"]),
                time=SummaryValue("timestamp", event["at"]), distance=event["distance_km"],
            ))
    eclipses = cosmic.get("eclipses") or []
    lines.extend(SummaryMessage(
        "{kind} at {time}", kind=SummaryValue("label", event["kind"]), time=SummaryValue("timestamp", event["at"]),
    ) for event in eclipses)
    if not eclipses:
        lines.append("No lunar eclipse in the next year.")
    return lines


def _planetary_aspects(cosmic: dict) -> list:
    aspects = [SummaryMessage(
        "{bodies} {aspect} ({orb}° orb)", bodies=SummaryValue("bodies", item["bodies"]),
        aspect=SummaryValue("label", item["aspect"]), orb=item["orb_deg"],
    ) for item in cosmic.get("planetary_aspects", [])]
    signs = [SummaryMessage(
        "{body} in {sign}", body=SummaryValue("label", item["body"]), sign=SummaryValue("label", item["sign"]),
    ) for item in cosmic.get("planet_zodiac", [])]
    return ["Current Major Aspects", *(aspects or ["No major aspect within 3°."]),
            "Planet Zodiac", *(signs or ["Planet zodiac information unavailable."])]


def compose_announcement(
    rule: Announcement, config: BiodynamicConfig, day: date, display: DisplayLocale,
) -> str:
    astro = get_astro_payload(config=config, target_date=day, include_graphs=False)
    cosmic = astro.get("cosmic_attributes") or {}
    lines = []
    for action in ACTIONS:
        if action not in rule.actions:
            continue
        if action == "summary":
            lines.append("Summary")
            for section in _daily_summary_sections(day, config=config, astral=astro):
                lines.extend(section)
        elif action == "moon_phase":
            lines.append(SummaryMessage(
                "Moon Phase: {phase} ({percent}% lit)",
                phase=SummaryValue("label", astro["moon_phase_label"]), percent=astro["moon_lit_pct"],
            ) if astro.get("moon_phase_label") else "Moon phase unavailable.")
        elif action == "moon_times":
            for field, message, missing in (
                ("moon_rise_today", "Moonrise: {time}", "No moonrise today."),
                ("moon_set_today", "Moonset: {time}", "No moonset today."),
            ):
                if value := astro.get(field):
                    lines.append(SummaryMessage(message, time=value))
                else:
                    lines.append(missing if astro.get("ok") else "Astral data unavailable.")
        elif action == "moon_attributes":
            lines.extend(["Moon Attributes", *_moon_attributes(cosmic)] if cosmic else ["Moon attributes unavailable."])
        elif action == "planetary_aspects":
            lines.extend(["Planetary Aspects", *_planetary_aspects(cosmic)] if cosmic else ["Planetary information unavailable."])
    return _spoken_summary(lines, display)


def _spoken_summary(lines: Iterable[str | SummaryMessage], display: DisplayLocale) -> str:
    phrases = (_speech_value(line, display).strip() for line in lines)
    return "\n".join(phrase if phrase.endswith((".", "。", "।", "!", "！", "?", "？", "؟")) else f"{phrase}."
                     for phrase in phrases if phrase)


def compose_selected_date(
    config: BiodynamicConfig, day: date, display: DisplayLocale,
    *, plantings: list[dict[str, object]] | None = None,
) -> str:
    guidance = _daily_summary_sections(day, config=config, plantings=plantings, guidance_only=True)
    date_message = SummaryMessage("Date: {date}", date=SummaryValue("date", day.isoformat()))
    return _spoken_summary([date_message, *guidance[0]], display)


def due_announcements(
    rules: list[Announcement], local: datetime, config: BiodynamicConfig | None = None,
) -> list[Announcement]:
    eligible = [rule for rule in rules if rule.enabled and local.weekday() in rule.weekdays]
    solar_due = set()
    if config is not None and any(rule.schedule != "time" for rule in eligible):
        utc_minute = local.astimezone(timezone.utc).replace(second=0, microsecond=0)
        solar_due = {
            name for name, event in local_sun_events(local.date(), config).items()
            if event is not None and event.astimezone(timezone.utc).replace(second=0, microsecond=0) == utc_minute
        }
    minute = local.strftime("%H:%M")
    return [
        rule for rule in eligible
        if (rule.time == minute if rule.schedule == "time" else rule.schedule in solar_due)
    ]


@dataclass(frozen=True)
class PlaybackRequest:
    rules: tuple[Announcement, ...]
    config: BiodynamicConfig
    day: date
    manual: bool = False


@dataclass(frozen=True)
class SelectedDatePlayback:
    config: BiodynamicConfig
    day: date


class AnnouncementPlayback:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[PlaybackRequest | SelectedDatePlayback] = asyncio.Queue(MAX_ANNOUNCEMENTS * 2)
        self.manual_pending = False

    def enqueue_manual(self, rules: list[Announcement], config: BiodynamicConfig) -> bool:
        if self.manual_pending:
            return False
        day = datetime.now(timezone.utc).astimezone(ZoneInfo(config.timezone_name)).date()
        self.queue.put_nowait(PlaybackRequest(tuple(rules), config, day, manual=True))
        self.manual_pending = True
        return True


def _announcement_enabled(store: CalendarStore, rule: Announcement | None, rules: list[Announcement]) -> bool:
    return store.load_selected_date_announcement() if rule is None else rule in rules


async def _play_announcement(
    store: CalendarStore, config: BiodynamicConfig, day: date, rule: Announcement | None = None,
) -> None:
    try:
        voice, rules = store.load_announcement_settings()
        if voice.voice == "none" or not _announcement_enabled(store, rule, rules) or config != store.load():
            return
        mode = store.load_language_mode()
        display = voice.display_locale(mode)
        if rule is None:
            plantings = await asyncio.to_thread(store.load_plantings)
            text = await asyncio.to_thread(compose_selected_date, config, day, display, plantings=plantings)
        else:
            text = await asyncio.to_thread(compose_announcement, rule, config, day, display)
        audio = await asyncio.to_thread(render_speech, text, display, voice.voice)
        current_voice, current_rules = store.load_announcement_settings()
        if (voice == current_voice and _announcement_enabled(store, rule, current_rules) and config == store.load()
                and mode == store.load_language_mode()):
            await play_on_host(audio)
    except (OSError, EOFError, OverflowError, RuntimeError, ValueError, subprocess.TimeoutExpired, wave.Error):
        LOGGER.exception("Calendar announcement failed: %s", rule.name if rule else day.isoformat())


async def _play_announcements(store: CalendarStore, playback: AnnouncementPlayback) -> None:
    while True:
        request = await playback.queue.get()
        try:
            if isinstance(request, SelectedDatePlayback):
                await _play_announcement(store, request.config, request.day)
            else:
                for rule in request.rules:
                    await _play_announcement(store, request.config, request.day, rule)
        finally:
            if isinstance(request, PlaybackRequest) and request.manual:
                playback.manual_pending = False
            playback.queue.task_done()


async def run_announcements(store: CalendarStore, playback: AnnouncementPlayback) -> None:
    """Queue each matching wall-clock occurrence and play in saved order."""
    player = asyncio.create_task(_play_announcements(store, playback))
    try:
        while True:
            try:
                voice, rules = store.load_announcement_settings()
                if voice.voice != "none" and any(rule.enabled for rule in rules) and (config := store.load()):
                    local = datetime.now(timezone.utc).astimezone(ZoneInfo(config.timezone_name))
                    for rule in due_announcements(rules, local, config):
                        if playback.queue.full():
                            LOGGER.warning("Announcement queue full. Skipped %s", rule.name)
                        elif store.claim_announcement(rule, local, config.timezone_name):
                            playback.queue.put_nowait(PlaybackRequest((rule,), config, local.date()))
            except (OSError, RuntimeError, ValueError):
                LOGGER.exception("Could not check calendar announcements")
            await asyncio.sleep(60 - datetime.now(timezone.utc).second)
    finally:
        player.cancel()
        await asyncio.gather(player, return_exceptions=True)

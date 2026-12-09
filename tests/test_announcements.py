import asyncio
from datetime import date, datetime, timedelta, timezone
from importlib import import_module
import json
import multiprocessing
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from biodynamic_calendar import BiodynamicConfig
from biodynamic_calendar_app import announcements
from biodynamic_calendar_app.announcements import (
    Announcement,
    AnnouncementList,
    AnnouncementPlayback,
    VoiceSettings,
    compose_announcement,
    due_announcements,
)
from biodynamic_calendar_app.config_store import ConfigStore, DetectedLocation
from biodynamic_calendar_app.localization import resolve_display_locale
from biodynamic_calendar_app.sun_info import local_sun_events


app_module = import_module("biodynamic_calendar_app.app")
CONFIG = BiodynamicConfig(latitude=39.73, longitude=-104.98, timezone_name="America/Denver")
RULE = {"name": "Morning calendar", "enabled": True, "time": "01:30", "weekdays": [6], "actions": ["moon_phase"]}


def test_announcement_settings_round_trip_and_preserve_location_changes(tmp_path, monkeypatch):
    store = ConfigStore(tmp_path)
    client = TestClient(app_module.create_app(store))
    assert client.post("/api/language", json={"language_mode": "system", "voice": "female"},
                       headers={"Accept-Language": "fr-CA"}).json()["voice"] == "female"
    evening = {key: value for key, value in RULE.items() if key != "enabled"}
    evening["name"] = "Evening"
    added = client.put("/api/announcements", json={"announcements": [RULE, evening]})
    assert added.status_code == 200
    first, second = added.json()["announcements"]
    assert first["id"] != second["id"]
    assert first["enabled"] is True
    assert second["enabled"] is False
    _, saved = store.load_announcement_settings()
    assert [rule.enabled for rule in saved] == [True, False]
    assert client.put("/api/announcements", json={"announcements": [{**first, "enabled": False}]}).status_code == 200

    store.save(CONFIG)
    store.save_detected_location(DetectedLocation(config=None, source="none"))
    voice, rules = ConfigStore(tmp_path).load_announcement_settings()
    assert voice.voice == "female"
    assert voice.display_locale("system").language == "fr-CA"
    assert [(str(rule.id), rule.enabled) for rule in rules] == [(first["id"], False)]
    assert first["id"] in client.get("/").text
    assert second["id"] not in client.get("/").text

    invalid = [{**first, "time": "24:00"}, {**first, "weekdays": []}, {**first, "actions": ["notes"]}]
    for rule in invalid:
        assert client.put("/api/announcements", json={"announcements": [rule]}).status_code == 422
    assert client.put("/api/announcements", json={"announcements": [first, first]}).status_code == 422
    assert store.load_announcement_settings()[1] == rules

    def render(text, display, voice):
        assert text == "Voici la voix du calendrier biodynamique."
        assert (display.region, voice) == ("fr-CA", "female")
        return b"RIFF"

    monkeypatch.setattr(app_module, "render_speech", render)
    preview = client.post("/api/announcements/preview", json={"language_mode": "system", "voice": "female"},
                          headers={"Accept-Language": "fr-CA"})
    assert preview.headers["content-type"] == "audio/wav"
    assert preview.content == b"RIFF"


def test_schedule_matches_local_weekday_and_only_claims_repeated_hour_once(tmp_path):
    store = ConfigStore(tmp_path)
    rule = Announcement(**RULE)
    disabled = rule.model_copy(update={"enabled": False})
    zone = ZoneInfo(CONFIG.timezone_name)
    first = datetime(2026, 11, 1, 1, 30, tzinfo=zone)
    repeated = first.replace(fold=1)
    assert due_announcements([rule, disabled], first) == [rule]
    assert due_announcements([rule], first.replace(minute=29)) == []
    assert due_announcements([rule], first.replace(day=2)) == []
    assert first.utcoffset() != repeated.utcoffset()
    assert store.claim_announcement(rule, first)
    assert not ConfigStore(tmp_path).claim_announcement(rule, repeated)
    assert store.claim_announcement(rule, first.replace(day=8))
    assert not store.claim_announcement(rule, first)


def test_claims_survive_schedule_and_timezone_changes_on_the_same_local_date(tmp_path):
    store = ConfigStore(tmp_path)
    rule = Announcement(**RULE)
    first = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo(CONFIG.timezone_name))
    store.config_path.write_text(json.dumps({
        "announcement_claims": {str(rule.id): "2026-11-01 01:30 America/Denver"},
    }), encoding="utf-8")

    sunrise = rule.model_copy(update={"schedule": "sunrise", "time": None})
    sunset = rule.model_copy(update={"schedule": "sunset", "time": None})
    morning = first.replace(hour=7, tzinfo=ZoneInfo("America/Los_Angeles"))
    evening = morning.replace(hour=17)
    assert not store.claim_announcement(sunrise, morning)
    assert not store.claim_announcement(sunset, evening)

    other = Announcement(**RULE)
    assert store.claim_announcement(other, evening)
    store.save(CONFIG)
    reopened = ConfigStore(tmp_path)
    assert not reopened.claim_announcement(other, morning)
    assert not reopened.claim_announcement(rule, evening)
    assert reopened.claim_announcement(sunrise, morning + timedelta(days=7))


def _claim_in_process(root, rule, local, barrier, results):
    store = ConfigStore(root)
    barrier.wait(timeout=15)
    results.put(store.claim_announcement(rule, local))


def test_only_one_process_can_claim_a_rule(tmp_path):
    context = multiprocessing.get_context("spawn")
    local = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo(CONFIG.timezone_name))
    results = context.Queue()
    args = (tmp_path, Announcement(**RULE), local, context.Barrier(2), results)
    processes = [context.Process(target=_claim_in_process, args=args) for _ in range(2)]
    try:
        for process in processes:
            process.start()
        assert sorted(results.get(timeout=20) for _ in processes) == [False, True]
        for process in processes:
            process.join(timeout=5)
            assert process.exitcode == 0
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join()
        results.close()


def test_solar_schedules_save_without_a_clock_time_and_legacy_rules_still_load(tmp_path):
    store = ConfigStore(tmp_path)
    store.config_path.write_text(json.dumps({"announcements": [RULE]}), encoding="utf-8")
    legacy = store.load_announcement_settings()[1][0]
    assert (legacy.schedule, legacy.time) == ("time", RULE["time"])

    client = TestClient(app_module.create_app(store))
    solar = {key: value for key, value in RULE.items() if key != "time"}
    result = client.put("/api/announcements", json={
        "announcements": [{**solar, "schedule": "sunrise"}, {**solar, "schedule": "sunset"}],
    })
    assert result.status_code == 200
    saved = ConfigStore(tmp_path).load_announcement_settings()[1]
    assert [(rule.schedule, rule.time) for rule in saved] == [("sunrise", None), ("sunset", None)]
    for schedule in ("time", "dawn"):
        assert client.put("/api/announcements", json={
            "announcements": [{**solar, "schedule": schedule}],
        }).status_code == 422


def test_solar_schedules_follow_date_location_and_weekdays_and_skip_missing_events():
    sunrise = Announcement(**{**RULE, "schedule": "sunrise", "time": None})
    sunset = Announcement(**{**RULE, "schedule": "sunset", "time": None})
    disabled = Announcement(**{**RULE, "schedule": "sunrise", "enabled": False})
    monday_only = Announcement(**{**RULE, "schedule": "sunrise", "weekdays": [0]})
    rules = [sunrise, sunset, disabled, monday_only]
    for local_day in (date(2026, 6, 21), date(2026, 11, 1)):
        events = local_sun_events(local_day, CONFIG)
        morning, evening = events["sunrise"], events["sunset"]
        assert due_announcements(rules, morning, CONFIG) == [sunrise]
        assert due_announcements(rules, evening, CONFIG) == [sunset]
        assert due_announcements(rules, morning - timedelta(minutes=1), CONFIG) == []
    assert due_announcements(rules, morning, BiodynamicConfig(39.73, -120, CONFIG.timezone_name)) == []
    tromso = BiodynamicConfig(69.65, 18.95, "Europe/Oslo")
    polar_noon = datetime(2026, 6, 21, 12, tzinfo=ZoneInfo(tromso.timezone_name))
    assert due_announcements(rules, polar_noon, tromso) == []


def test_compose_selected_calendar_artifacts_and_use_summary_without_user_data(monkeypatch):
    astro = {
        "ok": True, "moon_phase_label": "New Moon", "moon_lit_pct": 2, "moon_rise_today": "07:31",
        "cosmic_attributes": {
            "moon_direction_window": {"direction": "ascending"},
            "planetary_aspects": [{"bodies": "Mars–Venus", "aspect": "Trine", "orb_deg": 1.2}],
            "planet_zodiac": [{"body": "Mars", "sign": "Taurus"}],
        },
    }
    day = date(2026, 11, 1)

    def astronomy(*, config, target_date, include_graphs):
        assert (config, target_date, include_graphs) == (CONFIG, day, False)
        return astro

    def summary(day_to_summarize, *, config, astral):
        assert (day_to_summarize, config, astral) == (day, CONFIG, astro)
        return [["Biodynamic Hints", "Suggestion: prioritize actual plant health, irrigation status, weather, and disease pressure over calendar timing."]]

    monkeypatch.setattr(announcements, "get_astro_payload", astronomy)
    monkeypatch.setattr(announcements, "_daily_summary_sections", summary)

    display = resolve_display_locale("english", "")
    phase_only = compose_announcement(Announcement(**RULE), CONFIG, day, display)
    assert phase_only == "Moon Phase: New Moon (2% lit)."
    all_actions = Announcement(**{**RULE, "actions": list(announcements.ACTIONS)})
    spoken = compose_announcement(all_actions, CONFIG, day, display)
    for item in ("ascending", "Mars, Venus Trine", "Mars in Taurus", "Moonrise: 07:31",
                 "No moonset today", "Biodynamic Hints", "Suggestion: prioritize actual plant health"):
        assert item in spoken
    french = resolve_display_locale("system", "fr-CA")
    localized = compose_announcement(all_actions, CONFIG, day, french)
    assert "Conseils biodynamiques" in localized
    assert "Donnez la priorité" in localized
    assert "prioritize actual plant health" not in localized


@pytest.mark.parametrize("schedule", ["time", "sunrise", "sunset"])
def test_scheduler_plays_due_rule_through_host_player(tmp_path, monkeypatch, schedule):
    store = ConfigStore(tmp_path)
    store.save(CONFIG)
    store.save_language_mode("english", voice=VoiceSettings(voice="male"))
    scheduled_day = date(2026, 11, 1)
    local_now = (datetime(2026, 11, 1, 8, 30, tzinfo=timezone.utc) if schedule == "time"
                 else local_sun_events(scheduled_day, CONFIG)[schedule].astimezone(timezone.utc))
    matching = Announcement(**{**RULE, "schedule": schedule})
    disabled = Announcement(**{**RULE, "enabled": False})
    store.save_announcements(AnnouncementList(announcements=[disabled, matching]))

    class Clock:
        @staticmethod
        def now(tz):
            return local_now.astimezone(tz)

    def compose(rule, config, day, display):
        assert (rule, config, day, display.language) == (matching, CONFIG, scheduled_day, "en-US")
        return "Moon Phase: Full Moon."

    def render(text, display, voice):
        assert (text, display.language, voice) == ("Moon Phase: Full Moon.", "en-US", "male")
        return b"RIFF"

    async def run():
        played = asyncio.Event()

        async def play(audio):
            assert audio == b"RIFF"
            played.set()

        monkeypatch.setattr(announcements, "datetime", Clock)
        monkeypatch.setattr(announcements, "compose_announcement", compose)
        monkeypatch.setattr(announcements, "render_speech", render)
        monkeypatch.setattr(announcements, "play_on_host", play)
        task = asyncio.create_task(announcements.run_announcements(store, AnnouncementPlayback()))
        try:
            await asyncio.wait_for(played.wait(), timeout=2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    local = local_now.astimezone(ZoneInfo(CONFIG.timezone_name))
    assert not store.claim_announcement(matching, local)


def test_manual_playback_queues_enabled_rules_in_saved_order(tmp_path, monkeypatch):
    store = ConfigStore(tmp_path)
    store.save(CONFIG)
    app = app_module.create_app(store)
    first = Announcement(**RULE)
    disabled = Announcement(**{**RULE, "enabled": False})
    last = Announcement(**{**RULE, "name": "Later", "time": "23:00"})
    played = []
    release = asyncio.Event()

    class Clock:
        @staticmethod
        def now(tz):
            return datetime(2026, 12, 5, 12, tzinfo=timezone.utc).astimezone(tz)

    def compose(rule, config, day, display):
        assert (config, day) == (CONFIG, date(2026, 12, 5))
        return rule.name

    async def play(audio):
        played.append(audio.decode())
        await release.wait()

    monkeypatch.setattr(announcements, "datetime", Clock)
    monkeypatch.setattr(announcements, "compose_announcement", compose)
    monkeypatch.setattr(announcements, "render_speech", lambda text, *_: text.encode())
    monkeypatch.setattr(announcements, "play_on_host", play)

    with TestClient(app) as client:
        path = "/api/announcements/play"
        assert client.post(path).status_code == 415
        assert client.post(path, json={}).json()["error"] == "voice_off"
        store.save_language_mode("english", voice=VoiceSettings(voice="male"))
        assert client.post(path, json={}).json()["error"] == "no_enabled_announcements"
        store.save_announcements(AnnouncementList(announcements=[first, disabled, last]))
        response = client.post(path, json={})
        assert response.status_code == 202
        assert response.json() == {"queued": 2}
        assert client.post(path, json={}).status_code == 409
        client.portal.call(release.set)
        client.portal.call(app.state.announcement_playback.queue.join)
        assert played == [first.name, last.name]


@pytest.mark.parametrize("with_plantings", [False, True])
def test_selected_date_announcement_is_saved_and_reads_only_requested_guidance(tmp_path, monkeypatch, with_plantings):
    store = ConfigStore(tmp_path)
    store.save(CONFIG)
    store.save_language_mode("english", voice=VoiceSettings(voice="female"))
    if with_plantings:
        store.save_planting({"name": "Carrot", "start_date": "2026-12-12", "start_method": "seed"})
    app = app_module.create_app(store)
    spoken = []

    def calendar_payload(day, *, config):
        assert config == CONFIG
        assert day == date(2026, 12, 12)
        return {
            "ok": True,
            "calendar": [{"date": day.isoformat(), "dominant_plant_part": "Root"}],
        }

    def unexpected_astral_call(**kwargs):
        raise AssertionError("Selected-date speech should only calculate biodynamic guidance")

    async def play(audio):
        spoken.append(audio.decode())

    monkeypatch.setattr("biodynamic_calendar.core.get_biodynamic_payload", calendar_payload)
    monkeypatch.setattr("biodynamic_calendar.core.get_astro_payload", unexpected_astral_call)
    monkeypatch.setattr(announcements, "render_speech", lambda text, *_: text.encode())
    monkeypatch.setattr(announcements, "play_on_host", play)

    with TestClient(app) as client:
        path = "/api/announcements/selected-date"
        day = {"day": "2026-12-12"}
        assert client.post(path, json=day).status_code == 204
        settings = client.put("/api/announcements", json={"announcements": [], "selected_date_enabled": True})
        assert settings.json()["selected_date_enabled"] is True
        assert client.put("/api/announcements", json={"announcements": []}).json()["selected_date_enabled"] is True
        store.save_detected_location(DetectedLocation(config=None, source="none"))
        store.save(CONFIG)
        assert ConfigStore(tmp_path).load_selected_date_announcement() is True
        assert client.post(path, json={"day": "2026-12-32"}).status_code == 422
        assert client.post(path, json=day).status_code == 202
        client.portal.call(app.state.announcement_playback.queue.join)

        settings = client.put("/api/announcements", json={"announcements": [], "selected_date_enabled": False})
        assert settings.json()["selected_date_enabled"] is False
        assert client.post(path, json=day).status_code == 204

    assert len(spoken) == 1
    assert "Date: 2026-12-12" in spoken[0]
    assert "Check root crops for harvest readiness" in spoken[0]
    assert ("Plant Plan: Scheduled for this date: sow Carrot" in spoken[0]) is with_plantings
    assert ("Plant Plan:" in spoken[0]) is with_plantings
    assert "Astral" not in spoken[0]
    assert "Moonrise" not in spoken[0]

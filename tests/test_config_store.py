from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3

import pytest

from biodynamic_calendar import BiodynamicConfig
from biodynamic_calendar_app import config_store


def test_biodynamic_config_rejects_non_finite_and_out_of_range_coordinates():
    for latitude, longitude in ((float("nan"), 0), (float("inf"), 0), (91, 0), (0, -181)):
        with pytest.raises(ValueError):
            BiodynamicConfig(latitude=latitude, longitude=longitude, timezone_name="America/Denver")


def test_system_timezone_name_uses_localtime_symlink(monkeypatch, tmp_path):
    zoneinfo_root = tmp_path / "tz" / "zoneinfo"
    denver = zoneinfo_root / "America" / "Denver"
    denver.parent.mkdir(parents=True)
    denver.write_text("", encoding="utf-8")

    localtime = tmp_path / "etc" / "localtime"
    localtime.parent.mkdir(parents=True)
    localtime.symlink_to(denver)

    monkeypatch.setenv("TZ", "")
    monkeypatch.setattr(config_store, "datetime", type("FakeDateTime", (), {"now": staticmethod(lambda: __import__("datetime").datetime(2026, 3, 17))}))
    monkeypatch.setattr(config_store, "Path", lambda value: localtime if value == "/etc/localtime" else Path(value))

    assert config_store._system_timezone_name() == "America/Denver"


def test_detect_location_from_timezone_falls_back_to_city_lookup(monkeypatch):
    monkeypatch.setattr(config_store, "_system_timezone_name", lambda: "America/Denver")

    cfg = config_store._detect_location_from_timezone()

    assert cfg is not None
    assert cfg.timezone_name == "America/Denver"
    assert round(cfg.latitude, 3) == 39.733
    assert round(cfg.longitude, 3) == -104.983


def test_detect_location_prefers_sensorius_astral_settings(monkeypatch, tmp_path):
    root = tmp_path / "system_settings"
    host_dir = root / "test-host.local"
    host_dir.mkdir(parents=True)
    (host_dir / "settings.toml").write_text(
        """
[Time]
TZ = "America/Denver"

[Astral]
AUTO_IP = true
LATITUDE = "32.790000"
LONGITUDE = "-108.274900"
TIMEZONE = "America/Denver"
ALTITUDE = "1783.00"
SOURCE = "ip"
PROVIDER = "ip-api.com"
""".strip()
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("SENSORIUS_SETTINGS_DIR", str(root))
    monkeypatch.setattr(config_store.socket, "gethostname", lambda: "test-host.local")

    detected = config_store._detect_location_from_sensorius_settings()

    assert detected is not None
    assert detected.source == "ip_cached"
    assert detected.provider == "ip-api.com"
    assert detected.altitude == 1783.0
    assert detected.config.timezone_name == "America/Denver"
    assert detected.config.latitude == 32.79
    assert detected.config.longitude == -108.2749


def test_detect_location_from_ip_uses_ipapi_payload(monkeypatch):
    monkeypatch.setattr(
        config_store,
        "probe_ip_geolocation_providers",
        lambda timeout_sec=2.5: [
            {
                "provider": "ipapi.co",
                "lat": 32.79,
                "lon": -108.2749,
                "tz": "America/Denver",
                "error": "",
            }
        ],
    )

    detected = config_store._detect_location_from_ip()

    assert detected.source == "ip"
    assert detected.provider == "ipapi.co"
    assert detected.config.latitude == 32.79
    assert detected.config.longitude == -108.2749


def test_detect_location_from_ip_falls_back_to_ip_api(monkeypatch):
    monkeypatch.setattr(
        config_store,
        "probe_ip_geolocation_providers",
        lambda timeout_sec=2.5: [
            {
                "provider": "ipapi.co",
                "lat": None,
                "lon": None,
                "tz": "",
                "error": "HTTP 429",
            },
            {
                "provider": "ip-api.com",
                "lat": 32.79,
                "lon": -108.2749,
                "tz": "America/Denver",
                "error": "",
            },
            {
                "provider": "ipwho.is",
                "lat": 39.73,
                "lon": -104.98,
                "tz": "America/Denver",
                "error": "",
            },
        ],
    )

    detected = config_store._detect_location_from_ip()

    assert detected.source == "ip"
    assert detected.provider == "ip-api.com"
    assert detected.config.latitude == 32.79
    assert detected.config.longitude == -108.2749


def test_saved_ip_location_does_not_call_providers_on_normal_load(monkeypatch, tmp_path):
    def fail_probe(timeout_sec=2.5):
        raise AssertionError("provider lookup should not run")

    monkeypatch.setattr(config_store, "probe_ip_geolocation_providers", fail_probe)
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "latitude": 32.79,
                "longitude": -108.2749,
                "timezone_name": "America/Denver",
                "location_source": "ip",
                "location_provider": "ip-api.com",
                "altitude": 1783,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    store = config_store.ConfigStore(root=tmp_path)
    detected = store.load_location()

    assert detected is not None
    assert detected.source == "ip_cached"
    assert detected.provider == "ip-api.com"
    assert detected.altitude == 1783
    assert detected.config.latitude == 32.79


def test_startup_detects_an_unset_location_and_preserves_a_manual_override(monkeypatch, tmp_path):
    store = config_store.ConfigStore(tmp_path)
    store.save_language_mode("english")
    automatic = BiodynamicConfig(32.79, -108.2749, "America/Denver")
    manual = BiodynamicConfig(0, 10, "UTC")
    calls = []

    def detect(**kwargs):
        calls.append(kwargs)
        return config_store.DetectedLocation(automatic, source="ip", provider="ipapi.co")

    monkeypatch.setattr(config_store, "_detect_location_from_ip", detect)
    assert store.bootstrap_auto_location().config == automatic
    assert store.load() == automatic
    assert store.load_language_mode() == "english"
    store.save(manual)
    assert config_store.ConfigStore(tmp_path).bootstrap_auto_location().config == manual
    assert len(calls) == 1


def test_startup_detection_cannot_overwrite_a_manual_save_made_during_lookup(monkeypatch, tmp_path):
    store = config_store.ConfigStore(tmp_path)
    manual = BiodynamicConfig(0, 10, "UTC")

    def detect(**_kwargs):
        config_store.ConfigStore(tmp_path).save(manual)
        return config_store.DetectedLocation(BiodynamicConfig(32.79, -108.2749, "America/Denver"), source="ip")

    monkeypatch.setattr(config_store, "_detect_location_from_ip", detect)
    assert store.bootstrap_auto_location().config == manual
    assert store.load() == manual


def test_failed_location_reset_keeps_saved_coordinates(monkeypatch, tmp_path):
    store = config_store.ConfigStore(tmp_path)
    manual = BiodynamicConfig(0, 10, "UTC")
    store.save(manual)
    monkeypatch.setattr(config_store, "_detect_location_from_ip",
                        lambda **_kwargs: config_store.DetectedLocation(config=None, source="none"))
    monkeypatch.setattr(config_store, "_detect_location_from_sensorius_settings", lambda: None)
    assert not store.reset_location().ok
    assert store.load() == manual


def test_reset_location_saves_detected_config(monkeypatch, tmp_path):
    monkeypatch.setattr(
        config_store,
        "probe_ip_geolocation_providers",
        lambda timeout_sec=2.5: [
            {
                "provider": "ip-api.com",
                "lat": 32.79,
                "lon": -108.2749,
                "tz": "America/Denver",
                "error": "",
            }
        ],
    )

    store = config_store.ConfigStore(root=tmp_path)
    detected = store.reset_location()

    assert detected.ok
    assert detected.provider == "ip-api.com"
    raw = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert raw["latitude"] == 32.79
    assert raw["longitude"] == -108.2749
    assert raw["timezone_name"] == "America/Denver"
    assert raw["location_source"] == "ip"
    assert raw["location_provider"] == "ip-api.com"


def test_auto_ip_disabled_without_manual_coordinates_is_unavailable(tmp_path):
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "latitude": "",
                "longitude": "",
                "timezone_name": "America/Denver",
                "auto_ip": False,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    store = config_store.ConfigStore(root=tmp_path)
    detected = store.resolve_location(persist_if_auto=True)

    assert detected.config is None
    assert detected.source == "none"
    assert detected.error == "Astral.AUTO_IP is disabled"


def test_calendar_cache_round_trips_and_clears_on_location_change(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)
    cfg = BiodynamicConfig(latitude=32.79, longitude=-108.2749, timezone_name="America/Denver")
    moved_cfg = BiodynamicConfig(latitude=39.7392, longitude=-104.9903, timezone_name="America/Denver")
    payload = {"ok": True, "calendar": [{"date": "2026-06-14"}], "astro": {"ok": True}}

    store.save(cfg)
    store.save_calendar_cache_entry(cfg, "calendar:2026-06:2026-06-14", payload)

    assert store.calendar_cache_path.exists()
    assert store.load_calendar_cache_entry(cfg, "calendar:2026-06:2026-06-14") == payload
    assert store.load_calendar_cache_entry(moved_cfg, "calendar:2026-06:2026-06-14") is None

    store.save(cfg)
    assert store.calendar_cache_path.exists()

    store.save(moved_cfg)
    assert not store.calendar_cache_path.exists()


def test_calendar_cache_invalidates_old_calculation_version(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)
    cfg = BiodynamicConfig(latitude=32.79, longitude=-108.2749, timezone_name="America/Denver")
    cache_key = "calendar:2026-06:2026-06-14"
    old_payload = {"ok": True, "calendar": [{"date": "stale"}]}
    store.calendar_cache_path.write_text(
        json.dumps(
            {
                "version": config_store._CALENDAR_CACHE_VERSION,
                "calculation_version": config_store.CALCULATION_IMPLEMENTATION_VERSION - 1,
                "location": config_store._calendar_cache_location(cfg),
                "entries": {cache_key: {"created_at": "2026-01-01T00:00:00Z", "payload": old_payload}},
            }
        ),
        encoding="utf-8",
    )

    assert store.load_calendar_cache_entry(cfg, cache_key) is None

    current_payload = {"ok": True, "calendar": [{"date": "current"}]}
    store.save_calendar_cache_entry(cfg, cache_key, current_payload)
    assert store.load_calendar_cache_entry(cfg, cache_key) == current_payload
    raw = json.loads(store.calendar_cache_path.read_text(encoding="utf-8"))
    assert raw["calculation_version"] == config_store.CALCULATION_IMPLEMENTATION_VERSION


def test_concurrent_json_cache_writes_preserve_all_entries(tmp_path):
    cfg = BiodynamicConfig(latitude=32.79, longitude=-108.2749, timezone_name="America/Denver")
    stores = [config_store.ConfigStore(root=tmp_path) for _ in range(12)]

    def save_entry(index: int) -> None:
        stores[index].save_calendar_cache_entry(cfg, f"key-{index}", {"ok": True, "index": index})

    with ThreadPoolExecutor(max_workers=len(stores)) as executor:
        list(executor.map(save_entry, range(len(stores))))

    loaded = config_store.ConfigStore(root=tmp_path)
    assert [loaded.load_calendar_cache_entry(cfg, f"key-{idx}")["index"] for idx in range(len(stores))] == list(range(len(stores)))
    assert not list(tmp_path.glob(".calendar_cache.json.*.tmp"))


def test_note_storage_validates_date_and_length(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)

    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        store.save_note("not-a-date", "hello")
    with pytest.raises(ValueError, match="4000"):
        store.save_note("2026-06-14", "x" * (config_store.MAX_NOTE_LENGTH + 1))

    store.save_note("2026-06-14", "  Inspect beds.  ")
    assert store.load_notes() == {"2026-06-14": "Inspect beds."}


def test_json_note_write_failure_raises_storage_error(monkeypatch, tmp_path):
    store = config_store.ConfigStore(root=tmp_path)

    def fail_write(*_args, **_kwargs):
        raise OSError("injected write failure")

    monkeypatch.setattr(config_store, "_write_json_atomic", fail_write)

    with pytest.raises(config_store.StorageWriteError, match="save note"):
        store.save_note("2026-06-14", "Inspect beds.")


def test_json_corruption_is_not_treated_as_empty_state(tmp_path):
    (tmp_path / "notes.json").write_text("not json", encoding="utf-8")
    store = config_store.ConfigStore(root=tmp_path)

    with pytest.raises(config_store.StorageReadError, match="read saved notes"):
        store.load_notes()
    with pytest.raises(config_store.StorageReadError, match="read saved notes"):
        store.save_note("2026-06-14", "Must not overwrite the damaged file")

    assert (tmp_path / "notes.json").read_text(encoding="utf-8") == "not json"


def test_plantings_are_normalized_and_persisted(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)

    planting = store.save_planting(
        {
            "name": "Tomato",
            "variety": "Brandywine",
            "plant_part": "fruit",
            "start_method": "seed",
            "start_date": "2026-03-01",
            "days_to_maturity": "80",
            "location": "Greenhouse bench",
            "attributes": "Needs trellis after transplant.",
        }
    )

    assert planting["id"]
    assert planting["plant_part"] == "Fruit"
    assert planting["start_method"] == "seed"
    assert planting["expected_harvest_date"] == "2026-05-20"
    assert planting["harvest_window_days"] == 3

    loaded = store.load_plantings()
    assert loaded == [planting]

    updated = dict(planting)
    updated["expected_harvest_date"] = "2026-05-25"
    updated["days_to_maturity"] = ""
    saved = store.save_planting(updated)
    assert saved["days_to_maturity"] == 85
    assert len(store.load_plantings()) == 1

    assert store.delete_planting(str(planting["id"])) is True
    assert store.load_plantings() == []


def test_sensorius_sqlite_store_round_trips_calendar_state(tmp_path):
    json_root = tmp_path / "json"
    json_store = config_store.ConfigStore(root=json_root)
    json_store.save_note("2026-06-14", "Seed tray check")
    json_planting = json_store.save_planting(
        {
            "name": "Tomato",
            "variety": "Brandywine",
            "plant_part": "fruit",
            "start_date": "2026-06-01",
            "days_to_maturity": 80,
            "location": "Bed 1",
        }
    )

    store = config_store.SensoriusSQLiteStore(tmp_path / "sensorius_data.db", root=json_root)
    cfg = BiodynamicConfig(latitude=32.79, longitude=-108.2749, timezone_name="America/Denver")
    payload = {"ok": True, "calendar": [{"date": "2026-06-14"}], "astro": {"ok": True}}

    assert store.load_notes() == {"2026-06-14": "Seed tray check"}
    assert store.load_plantings() == [json_planting]

    store.save_note("2026-06-14", "")
    assert store.load_notes() == {}

    saved = store.save_planting(
        {
            "id": "lettuce",
            "name": "Lettuce",
            "plant_part": "leaf",
            "start_method": "transplant",
            "start_date": "2026-06-10",
            "expected_harvest_date": "2026-07-10",
        }
    )
    assert saved["plant_part"] == "Leaf"
    assert len(store.load_plantings()) == 2

    assert store.delete_planting("lettuce") is True
    assert [row["id"] for row in store.load_plantings()] == [json_planting["id"]]

    store.save_calendar_cache_entry(cfg, "calendar:2026-06:2026-06-14", payload)
    assert store.load_calendar_cache_entry(cfg, "calendar:2026-06:2026-06-14") == payload
    assert store.load_calendar_cache_entry(
        BiodynamicConfig(latitude=39.7392, longitude=-104.9903, timezone_name="America/Denver"),
        "calendar:2026-06:2026-06-14",
    ) is None

    store.save_daily_summary("2026-06-14", "Biodynamic Hints\nSuggestion: test")
    assert store.load_daily_summary("2026-06-14").startswith("Biodynamic Hints")

    store.clear_calendar_cache()
    assert store.load_calendar_cache_entry(cfg, "calendar:2026-06:2026-06-14") is None


def test_sqlite_mutation_failures_raise_storage_errors(monkeypatch, tmp_path):
    store = config_store.SensoriusSQLiteStore(
        tmp_path / "sensorius_data.db",
        root=tmp_path / "json",
        import_local_json=False,
    )

    def fail_open():
        raise sqlite3.OperationalError("injected database failure")

    monkeypatch.setattr(store, "_open_conn", fail_open)

    with pytest.raises(config_store.StorageWriteError, match="save note"):
        store.save_note("2026-06-14", "Inspect beds.")
    with pytest.raises(config_store.StorageWriteError, match="save planting"):
        store.save_planting({"name": "Lettuce", "start_date": "2026-06-14"})
    with pytest.raises(config_store.StorageWriteError, match="delete planting"):
        store.delete_planting("lettuce")


def test_create_store_uses_sensorius_sqlite_when_db_path_is_configured(monkeypatch, tmp_path):
    db_path = tmp_path / "sensorius_data.db"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SENSORIUS_DB_PATH", str(db_path))
    monkeypatch.delenv("BD_CALENDAR_STORE", raising=False)
    monkeypatch.delenv("BIODYNAMIC_CALENDAR_STORE", raising=False)

    store = config_store.create_store()

    assert isinstance(store, config_store.SensoriusSQLiteStore)
    assert store.db_path == db_path.resolve()


def test_appearance_theme_round_trips_and_survives_location_save(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)
    cfg = BiodynamicConfig(latitude=32.79, longitude=-108.2749, timezone_name="America/Denver")

    assert store.load_appearance_theme() == "auto"
    assert store.save_appearance_theme("autumn") == "autumn"
    assert store.load_appearance_theme() == "autumn"

    store.save(cfg, source="manual")

    assert store.load_appearance_theme() == "autumn"
    assert json.loads(store.config_path.read_text(encoding="utf-8"))["appearance_theme"] == "autumn"


def test_appearance_theme_normalizes_unknown_values(tmp_path):
    store = config_store.ConfigStore(root=tmp_path)

    assert store.save_appearance_theme("monsoon") == "auto"
    assert store.load_appearance_theme() == "auto"

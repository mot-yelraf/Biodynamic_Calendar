from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import subprocess
import wave
import tomllib
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field

from biodynamic_calendar import (
    BiodynamicConfig,
    get_astro_payload,
    get_biodynamic_calendar_range,
    get_biodynamic_payload,
)
from biodynamic_calendar.core import _daily_summary_sections
from biodynamic_calendar.summary_messages import render_summary

from .announcements import (
    ACTIONS,
    MAX_ANNOUNCEMENTS,
    WEEKDAYS,
    AnnouncementList,
    AnnouncementPlayback,
    SelectedDatePlayback,
    Voice,
    VoiceSettings,
    run_announcements,
)
from .app_icons import apple_touch_icon_png
from .archives import ArchiveService, ArchiveSettings
from .config_store import (
    APPEARANCE_THEMES,
    MAX_NOTE_LENGTH,
    CalendarStore,
    DetectedLocation,
    StorageError,
    create_store,
)
from .localization import resolve_display_locale
from .speech import render_speech
from .sun_info import selected_day_sun
from .theme_manager import MAX_UPLOAD_BYTES, ThemeManager, ThemeValidationError


BASE_DIR = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger("uvicorn.error")
FAVICON_SVG = (BASE_DIR / "static" / "bd-calendar-icon-512.svg").read_text(
    encoding="utf-8"
)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
store = create_store()


class ConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: Any = None
    longitude: Any = None
    timezone_name: Any = ""


class AppearanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str = Field(default="auto", max_length=80)


class LanguageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_mode: Literal["system", "english"]
    voice: Voice | None = None


class SelectedDateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date


class NoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date = Field(alias="date")
    note: str | None = Field(default="", max_length=MAX_NOTE_LENGTH)


class PlantingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Any = None
    name: Any = None
    plant: Any = None
    crop: Any = None
    variety: Any = None
    plant_type: Any = None
    type: Any = None
    plant_part: Any = None
    biodynamic_part: Any = None
    part: Any = None
    start_method: Any = None
    method: Any = None
    start_date: Any = None
    started_on: Any = None
    date: Any = None
    expected_harvest_date: Any = None
    harvest_date: Any = None
    days_to_maturity: Any = None
    harvest_window_days: Any = None
    location: Any = None
    bed: Any = None
    attributes: Any = None
    notes: Any = None


def _project_version() -> str:
    try:
        data = tomllib.loads((BASE_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    except Exception:
        data = {}
    project = data.get("project") if isinstance(data, dict) else {}
    version = project.get("version") if isinstance(project, dict) else ""
    if version:
        return str(version).strip()
    try:
        installed_version = metadata.version("biodynamic-calendar")
    except metadata.PackageNotFoundError:
        return ""
    return installed_version if installed_version.startswith("v") else f"v{installed_version}"


def _config_payload(config: BiodynamicConfig, location: DetectedLocation | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "latitude": float(config.latitude),
        "longitude": float(config.longitude),
        "timezone_name": str(config.timezone_name),
    }
    if location is not None:
        payload.update(
            {
                "source": location.source,
                "provider": location.provider,
                "error": location.error,
                "altitude": location.altitude,
            }
        )
    return payload


def _location_payload(location: DetectedLocation | None) -> dict[str, object]:
    if location is not None:
        return location.as_payload()
    return {
        "ok": False,
        "source": "none",
        "provider": "",
        "error": "location unavailable",
        "altitude": None,
        "latitude": None,
        "longitude": None,
        "timezone_name": "",
        "lat": None,
        "lon": None,
        "tz": "",
    }


def _sensorius_launch(request: Request) -> bool:
    params = request.query_params
    candidates = (
        params.get("source", ""),
        params.get("from", ""),
        params.get("embed", ""),
        params.get("launch", ""),
        params.get("sensorius", ""),
    )
    return any(str(value or "").strip().lower() in {"1", "true", "yes", "sensorius"} for value in candidates)


def _load_location(store_backend: CalendarStore = store) -> DetectedLocation | None:
    if hasattr(store_backend, "load_location"):
        return store_backend.load_location()
    config = store_backend.load()
    return DetectedLocation(config=config, source="manual") if config is not None else None


def _load_plantings(store_backend: CalendarStore = store) -> list[dict[str, object]]:
    if hasattr(store_backend, "load_plantings"):
        return store_backend.load_plantings()
    return []


def _appearance_theme(
    theme_manager: ThemeManager | None = None,
    store_backend: CalendarStore = store,
) -> str:
    loader = getattr(store_backend, "load_appearance_theme", None)
    selected = str(loader() if callable(loader) else "auto")
    return theme_manager.normalize_selection(selected) if theme_manager is not None else selected


def _season_for_month(month: int) -> str:
    if month in {3, 4, 5}:
        return "spring"
    if month in {6, 7, 8}:
        return "summer"
    if month in {9, 10, 11}:
        return "autumn"
    return "winter"


def _local_date(config: BiodynamicConfig):
    return datetime.now(ZoneInfo(config.timezone_name)).date()


def _config_task_key(config: BiodynamicConfig) -> str:
    return ":".join(
        (
            str(round(float(config.latitude), 4)),
            str(round(float(config.longitude), 4)),
            str(config.timezone_name),
        )
    )


def _cache_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _daily_summary_cache_key(
    summary_date,
    *,
    crop_stage: str,
    plantings: list[dict[str, object]],
) -> str:
    inputs = {
        "crop_stage": str(crop_stage or ""),
        "plantings": plantings,
    }
    return f"daily-summary:v3:{summary_date.isoformat()}:{_cache_digest(inputs)}"


def _cached_calendar_payload(
    cache_key: str,
    config: BiodynamicConfig,
    build_payload,
    refresh_cached: Callable[[dict[str, object]], dict[str, object]] | None = None,
    store_backend: CalendarStore = store,
) -> dict[str, object]:
    load_entry = getattr(store_backend, "load_calendar_cache_entry", None)
    if callable(load_entry):
        try:
            cached = load_entry(config, cache_key)
        except Exception:
            LOGGER.warning("Calendar cache read failed; rebuilding payload", exc_info=True)
            cached = None
        if isinstance(cached, dict):
            if callable(refresh_cached):
                try:
                    return refresh_cached(cached)
                except Exception:
                    LOGGER.warning("Calendar cache refresh failed; rebuilding payload", exc_info=True)
            else:
                return cached

    payload = build_payload()
    if isinstance(payload, dict) and payload.get("ok"):
        save_entry = getattr(store_backend, "save_calendar_cache_entry", None)
        if callable(save_entry):
            try:
                save_entry(config, cache_key, payload)
            except Exception:
                LOGGER.warning("Calendar cache write failed; returning computed payload", exc_info=True)
    return payload


def _stable_calendar_range_cache_key(anchor, month_count: int) -> str:
    return f"calendar-range-stable:v1:{anchor.strftime('%Y-%m')}:{int(month_count)}"


def _refresh_cached_range_payload(payload: dict[str, object], config: BiodynamicConfig) -> dict[str, object]:
    refreshed = dict(payload)
    today_iso = _local_date(config).isoformat()
    refreshed_months: list[dict[str, object]] = []
    for month_payload in list(payload.get("months") or []):
        if not isinstance(month_payload, dict):
            continue
        month_copy = dict(month_payload)
        refreshed_rows: list[dict[str, object]] = []
        for row in list(month_payload.get("calendar") or []):
            if not isinstance(row, dict):
                continue
            row_copy = dict(row)
            row_copy["is_today"] = str(row_copy.get("date") or "") == today_iso
            refreshed_rows.append(row_copy)
        month_copy["calendar"] = refreshed_rows
        refreshed_months.append(month_copy)
    refreshed["months"] = refreshed_months
    refreshed["generated_at"] = datetime.now(timezone.utc).isoformat()
    return refreshed


async def _run_single_flight(
    task_key: str,
    tasks: dict[str, asyncio.Task],
    build_value: Callable[[], object],
) -> object:
    task = tasks.get(task_key)
    if task is None or task.done():
        task = asyncio.create_task(asyncio.to_thread(build_value))
        tasks[task_key] = task

        def _discard(done_task: asyncio.Task, *, key: str = task_key) -> None:
            if tasks.get(key) is done_task:
                tasks.pop(key, None)
            try:
                if not done_task.cancelled():
                    done_task.exception()
            except Exception:
                pass

        task.add_done_callback(_discard)
    return await task


async def _cached_calendar_payload_async(
    cache_key: str,
    config: BiodynamicConfig,
    build_payload: Callable[[], dict[str, object]],
    tasks: dict[str, asyncio.Task],
    refresh_cached: Callable[[dict[str, object]], dict[str, object]] | None = None,
    store_backend: CalendarStore = store,
) -> dict[str, object]:
    task_key = f"{_config_task_key(config)}:{cache_key}"
    payload = await _run_single_flight(
        task_key,
        tasks,
        lambda: _cached_calendar_payload(
            cache_key,
            config,
            build_payload,
            refresh_cached,
            store_backend,
        ),
    )
    return dict(payload) if isinstance(payload, dict) else {}


def _valid_manual_config(body: dict[str, object]) -> tuple[BiodynamicConfig | None, str]:
    lat_raw = str(body.get("latitude") or "").strip()
    lon_raw = str(body.get("longitude") or "").strip()
    tz_name = str(body.get("timezone_name") or "").strip()
    if not lat_raw and not lon_raw:
        return None, "auto"
    if not lat_raw or not lon_raw:
        return None, "Latitude and longitude must both be filled, or both left blank."
    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
    except Exception:
        return None, "Latitude and longitude must be numeric values."
    if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
        return None, "Latitude must be between -90 and 90."
    if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
        return None, "Longitude must be between -180 and 180."
    try:
        ZoneInfo(tz_name)
    except Exception:
        return None, "Timezone must be a valid IANA timezone."
    return BiodynamicConfig(latitude=lat, longitude=lon, timezone_name=tz_name), ""


async def _bootstrap_astral_location(
    *,
    attempts: int = 1,
    initial_delay_sec: float = 0.0,
    delay_sec: float = 30.0,
    store_backend: CalendarStore = store,
) -> DetectedLocation | None:
    if not hasattr(store_backend, "bootstrap_auto_location"):
        return None
    if initial_delay_sec > 0:
        await asyncio.sleep(initial_delay_sec)
    last: DetectedLocation | None = None
    for attempt in range(1, max(1, attempts) + 1):
        try:
            last = await asyncio.to_thread(store_backend.bootstrap_auto_location, timeout_sec=5.0)
            if last is not None and last.config is not None:
                return last
        except Exception as exc:
            last = DetectedLocation(config=None, source="none", error=str(exc))
        if attempt < attempts:
            await asyncio.sleep(delay_sec)
    return last


@asynccontextmanager
async def _lifespan(app: FastAPI, *, store_backend: CalendarStore = store):
    LOGGER.info("BD Calendar app version: %s", _project_version() or "unknown")
    detected = await _bootstrap_astral_location(attempts=1, store_backend=store_backend)
    retry_task: asyncio.Task | None = None
    if detected is None or detected.config is None:
        retry_task = asyncio.create_task(
            _bootstrap_astral_location(
                attempts=6,
                initial_delay_sec=5.0,
                delay_sec=30.0,
                store_backend=store_backend,
            )
        )
    announcement_task: asyncio.Task | None = None
    if hasattr(store_backend, "load_announcement_settings"):
        playback = AnnouncementPlayback()
        announcement_task = asyncio.create_task(run_announcements(store_backend, playback))
        app.state.announcement_playback = playback
    try:
        yield
    finally:
        if announcement_task is not None:
            app.state.announcement_playback = None
            announcement_task.cancel()
            await asyncio.gather(announcement_task, return_exceptions=True)
        if retry_task is not None and not retry_task.done():
            retry_task.cancel()
            try:
                await retry_task
            except asyncio.CancelledError:
                pass


def create_app(
    store: CalendarStore | None = None,
    theme_manager: ThemeManager | None = None,
) -> FastAPI:
    app_store = store if store is not None else globals()["store"]

    @asynccontextmanager
    async def app_lifespan(app: FastAPI):
        async with _lifespan(app, store_backend=app_store):
            archive_task = asyncio.create_task(archives.run())
            try:
                yield
            finally:
                archive_task.cancel()
                await asyncio.gather(archive_task, return_exceptions=True)

    app = FastAPI(title="Biodynamic Calendar", lifespan=app_lifespan)
    archives = ArchiveService(app_store, getattr(app_store, "root", Path.home() / ".biodynamic_calendar"))
    active_theme_manager = theme_manager or ThemeManager(
        getattr(app_store, "root", Path.home() / ".biodynamic_calendar")
    )
    app.state.store = app_store
    app.state.theme_manager = active_theme_manager
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.mount(
        "/theme-assets",
        StaticFiles(directory=str(active_theme_manager.assets_dir), check_dir=False),
        name="theme-assets",
    )
    calendar_payload_tasks: dict[str, asyncio.Task] = {}
    summary_tasks: dict[str, asyncio.Task] = {}

    @app.exception_handler(StorageError)
    async def storage_error_handler(_request: Request, exc: StorageError):
        LOGGER.error(
            "Persistent storage operation failed: %s",
            exc,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        return JSONResponse(
            {"ok": False, "error": "storage_unavailable"},
            status_code=503,
        )

    @app.api_route("/favicon.svg", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route(
        "/bd-calendar-favicon.svg", methods=["GET", "HEAD"], include_in_schema=False
    )
    async def favicon_svg(request: Request) -> Response:
        """Serve the canonical BD Calendar SVG at cache-distinct favicon URLs."""
        return Response(
            content="" if request.method == "HEAD" else FAVICON_SVG,
            media_type="image/svg+xml",
        )

    @app.api_route("/apple-touch-icon.png", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route(
        "/apple-touch-icon-precomposed.png", methods=["GET", "HEAD"], include_in_schema=False
    )
    def apple_touch_icon(request: Request) -> Response:
        """Support Safari's root-level Home Screen icon discovery."""
        icon = apple_touch_icon_png()
        return Response(
            content=b"" if request.method == "HEAD" else icon,
            media_type="image/png",
            headers={"Cache-Control": "no-cache", "Content-Length": str(len(icon))},
        )

    @app.get("/healthz", response_class=PlainTextResponse)
    async def healthz():
        return "ok"

    @app.get("/api/health", response_class=JSONResponse)
    async def api_health():
        return JSONResponse({"ok": True, "store": app_store.__class__.__name__})

    def language_mode() -> str:
        loader = getattr(app_store, "load_language_mode", None)
        return loader() if callable(loader) else "system"

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        mode = language_mode()
        display = resolve_display_locale(mode, request.headers.get("accept-language", ""))
        loader = getattr(app_store, "load_announcement_settings", None)
        voice, announcements = loader() if callable(loader) else (VoiceSettings(), [])
        selected_date_loader = getattr(app_store, "load_selected_date_announcement", None)
        config = app_store.load()
        appearance_theme = _appearance_theme(active_theme_manager, app_store)
        try:
            local_month = datetime.now(ZoneInfo(config.timezone_name)).month if config else datetime.now().month
        except Exception:
            local_month = datetime.now().month
        automatic_theme = _season_for_month(local_month)
        appearance_style_values = active_theme_manager.style_values(appearance_theme)
        resolved_theme = (
            "custom"
            if appearance_style_values
            else automatic_theme if appearance_theme == "auto" else appearance_theme
        )
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "display": display,
                "language_mode": mode,
                "voice": voice.voice,
                "announcements": [rule.model_dump(mode="json") for rule in announcements],
                "announcement_actions": ACTIONS,
                "announcement_weekdays": WEEKDAYS,
                "max_announcements": MAX_ANNOUNCEMENTS,
                "selected_date_enabled": selected_date_loader() if callable(selected_date_loader) else False,
                "config": config,
                "notes": app_store.load_notes(),
                "plantings": _load_plantings(app_store),
                "app_version": _project_version(),
                "sensorius_launch": _sensorius_launch(request),
                "appearance_theme": appearance_theme,
                "resolved_theme": resolved_theme,
                "automatic_theme": automatic_theme,
                "appearance_style": active_theme_manager.style_attribute(appearance_style_values),
                "custom_themes": active_theme_manager.list_themes(),
                "theme_palettes": active_theme_manager.palettes(),
            },
            headers=display.headers(),
        )

    @app.get("/report", response_class=HTMLResponse)
    async def print_report(request: Request):
        display = resolve_display_locale(language_mode(), request.headers.get("accept-language", ""))
        return templates.TemplateResponse(
            request,
            "print_report.html",
            {"app_version": _project_version(), "display": display},
            headers=display.headers(),
        )

    @app.get("/api/calendar", response_class=JSONResponse)
    async def api_calendar(month: str = ""):
        location = _load_location(app_store)
        config = location.config if location is not None else None
        if config is None:
            return JSONResponse(
                {
                    "ok": False,
                    "reason": "config_missing",
                    "calendar": [],
                    "notes": app_store.load_notes(),
                    "plantings": _load_plantings(app_store),
                    "location": _location_payload(location),
                },
                status_code=200,
            )
        try:
            if month:
                anchor = datetime.strptime(month, "%Y-%m").date().replace(day=1)
            else:
                anchor = _local_date(config).replace(day=1)
        except Exception:
            return JSONResponse({"error": "invalid_month"}, status_code=400)
        cache_key = f"calendar:{anchor.strftime('%Y-%m')}:{_local_date(config).isoformat()}"
        payload = await _cached_calendar_payload_async(
            cache_key,
            config,
            lambda: {
                **get_biodynamic_payload(anchor, config=config),
                "astro": get_astro_payload(config=config),
            },
            calendar_payload_tasks,
            store_backend=app_store,
        )
        payload["notes"] = app_store.load_notes()
        payload["plantings"] = _load_plantings(app_store)
        payload["location"] = _location_payload(location)
        return JSONResponse(payload)

    @app.get("/api/calendar-range", response_class=JSONResponse)
    async def api_calendar_range(start: str = "", months: int = 13):
        location = _load_location(app_store)
        config = location.config if location is not None else None
        if config is None:
            return JSONResponse(
                {
                    "ok": False,
                    "reason": "config_missing",
                    "months": [],
                    "notes": app_store.load_notes(),
                    "plantings": _load_plantings(app_store),
                    "location": _location_payload(location),
                },
                status_code=200,
            )
        try:
            if start:
                anchor = datetime.strptime(start, "%Y-%m").date().replace(day=1)
            else:
                anchor = _local_date(config).replace(day=1)
            month_count = max(1, min(int(months or 13), 36))
        except Exception:
            return JSONResponse({"error": "invalid_range"}, status_code=400)
        cache_key = _stable_calendar_range_cache_key(anchor, month_count)
        payload = await _cached_calendar_payload_async(
            cache_key,
            config,
            lambda: get_biodynamic_calendar_range(anchor, months=month_count, config=config),
            calendar_payload_tasks,
            lambda cached: _refresh_cached_range_payload(cached, config),
            app_store,
        )
        payload["notes"] = app_store.load_notes()
        payload["plantings"] = _load_plantings(app_store)
        payload["location"] = _location_payload(location)
        return JSONResponse(payload)

    @app.get("/api/daily-summary", response_class=JSONResponse)
    async def api_daily_summary(day: str = "", crop_stage: str = ""):
        location = _load_location(app_store)
        config = location.config if location is not None else None
        if config is None:
            return JSONResponse({"ok": False, "reason": "config_missing", "summary": "", "location": _location_payload(location)}, status_code=200)
        try:
            summary_date = datetime.strptime(day, "%Y-%m-%d").date()
        except Exception:
            return JSONResponse({"error": "invalid_day"}, status_code=400)
        plantings = _load_plantings(app_store)
        cache_key = _daily_summary_cache_key(summary_date, crop_stage=crop_stage or "", plantings=plantings)

        def build_summary():
            sections = _daily_summary_sections(
                summary_date, config=config, crop_stage=crop_stage or None, plantings=plantings,
            )
            return {
                "ok": True,
                "date": summary_date.isoformat(),
                "sun": selected_day_sun(summary_date, config),
                "summary": render_summary(sections),
                "summary_sections": jsonable_encoder(sections),
            }

        payload = await _cached_calendar_payload_async(
            cache_key,
            config,
            build_summary,
            summary_tasks,
            store_backend=app_store,
        )
        return JSONResponse(
            {
                "ok": True,
                "date": summary_date.isoformat(),
                "summary": str(payload.get("summary") or ""),
                "summary_sections": payload.get("summary_sections", []),
                "sun": payload.get("sun"),
            }
        )

    @app.post("/api/config", response_class=JSONResponse)
    async def api_config(body: ConfigRequest):
        config, error = _valid_manual_config(body.model_dump())
        if error == "auto":
            detected = await asyncio.to_thread(app_store.reset_location)
            if detected is None or detected.config is None:
                return JSONResponse(
                    {"ok": False, "reason": "location_detection_failed", "location": _location_payload(detected)},
                    status_code=503,
                )
            archives.notify_data_changed()
            return JSONResponse({"ok": True, "config": _config_payload(detected.config, detected), "location": _location_payload(detected)})
        if config is None:
            return JSONResponse({"error": "invalid_config", "reason": error}, status_code=400)
        app_store.save(config, source="manual")
        archives.notify_data_changed()
        location = DetectedLocation(config=config, source="manual")
        return JSONResponse({"ok": True, "config": _config_payload(config, location), "location": _location_payload(location)})

    @app.post("/api/config/reset", response_class=JSONResponse)
    async def api_config_reset():
        detected = await asyncio.to_thread(app_store.reset_location)
        archives.notify_data_changed()
        if detected is None or detected.config is None:
            return JSONResponse(
                {"ok": False, "reason": "location_detection_failed", "location": _location_payload(detected)},
                status_code=503,
            )
        return JSONResponse(
            {
                "ok": True,
                "source": detected.source,
                "provider": detected.provider,
                "error": detected.error,
                "config": _config_payload(detected.config, detected),
                "location": _location_payload(detected),
            }
        )

    @app.get("/api/archives")
    async def api_archive_status():
        return JSONResponse(await asyncio.to_thread(archives.status), headers={"Cache-Control": "no-store"})

    @app.put("/api/archives/settings")
    async def api_archive_settings(request: Request, body: ArchiveSettings):
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse({"error": "invalid_content_type"}, status_code=415)
        try:
            await asyncio.to_thread(archives.save_settings, body)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        archives.notify_settings_changed()
        return await asyncio.to_thread(archives.status)

    @app.post("/api/archives/backup")
    async def api_backup_now(request: Request):
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse({"error": "invalid_content_type"}, status_code=415)
        filename = await asyncio.to_thread(archives.backup_now)
        if filename is None:
            return JSONResponse({"error": "location_missing"}, status_code=422)
        return {"backup": filename, **(await asyncio.to_thread(archives.status))}

    @app.get("/api/archives/files/{name}")
    async def api_download_archive(name: str):
        path = archives.file_for_download(name)
        if path is None:
            return JSONResponse({"error": "backup_not_found"}, status_code=404)
        return FileResponse(path, filename=path.name, headers={"Cache-Control": "no-store"})

    @app.post("/api/language", response_class=JSONResponse)
    async def api_language(request: Request, body: LanguageRequest):
        saver = getattr(app_store, "save_language_mode", None)
        if not callable(saver):
            return JSONResponse({"ok": False, "error": "language_unavailable"}, status_code=503)
        if body.voice is None:
            return JSONResponse({"ok": True, "language_mode": saver(body.language_mode)})
        display = resolve_display_locale("system", request.headers.get("accept-language", ""))
        voice = VoiceSettings(voice=body.voice, locale=display.region)
        mode = saver(body.language_mode, voice=voice)
        return JSONResponse({"ok": True, "language_mode": mode, "voice": voice.voice})

    @app.put("/api/announcements", response_class=JSONResponse)
    async def api_announcements(body: AnnouncementList):
        saver = getattr(app_store, "save_announcements", None)
        if not callable(saver):
            return JSONResponse({"ok": False, "error": "announcements_unavailable"}, status_code=503)
        selected_date_enabled = saver(body)
        payload = body.model_dump(mode="json")
        return JSONResponse({"ok": True, **payload, "selected_date_enabled": selected_date_enabled})

    @app.post("/api/announcements/play", status_code=202)
    async def api_play_announcements(request: Request):
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse({"error": "invalid_content_type"}, status_code=415)
        playback = getattr(app.state, "announcement_playback", None)
        if playback is None:
            return JSONResponse({"error": "playback_unavailable"}, status_code=503)
        voice, rules = app_store.load_announcement_settings()
        if voice.voice == "none":
            return JSONResponse({"error": "voice_off"}, status_code=422)
        enabled = [rule for rule in rules if rule.enabled]
        if not enabled:
            return JSONResponse({"error": "no_enabled_announcements"}, status_code=422)
        config = app_store.load()
        if config is None:
            return JSONResponse({"error": "location_missing"}, status_code=422)
        try:
            if not playback.enqueue_manual(enabled, config):
                return JSONResponse({"error": "playback_pending"}, status_code=409)
        except asyncio.QueueFull:
            return JSONResponse({"error": "playback_unavailable"}, status_code=503)
        return {"queued": len(enabled)}

    @app.post("/api/announcements/selected-date", status_code=202)
    async def api_announce_selected_date(request: Request, body: SelectedDateRequest):
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse({"error": "invalid_content_type"}, status_code=415)
        playback = getattr(app.state, "announcement_playback", None)
        if playback is None:
            return JSONResponse({"error": "playback_unavailable"}, status_code=503)
        if not app_store.load_selected_date_announcement():
            return Response(status_code=204)
        voice, _ = app_store.load_announcement_settings()
        config = app_store.load() if voice.voice != "none" else None
        if config is None:
            return Response(status_code=204)
        try:
            playback.queue.put_nowait(SelectedDatePlayback(config, body.day))
        except asyncio.QueueFull:
            return JSONResponse({"error": "playback_unavailable"}, status_code=503)
        return {"queued": 1}

    @app.post("/api/announcements/preview")
    async def api_voice_preview(request: Request, body: LanguageRequest):
        display = resolve_display_locale(body.language_mode, request.headers.get("accept-language", ""))
        if body.voice in (None, "none"):
            return JSONResponse({"error": "Select a voice to enable speech."}, status_code=400)
        try:
            audio = await asyncio.to_thread(
                render_speech, display.translate("This is the Biodynamic Calendar voice."), display, body.voice,
            )
        except (OSError, EOFError, RuntimeError, ValueError, subprocess.TimeoutExpired, wave.Error):
            LOGGER.exception("Could not preview the calendar voice")
            return JSONResponse({"error": "Voice unavailable. Check the speech settings on the calendar host."},
                                status_code=503)
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


    @app.post("/api/appearance", response_class=JSONResponse)
    async def api_appearance(body: AppearanceRequest):
        saver = getattr(app_store, "save_appearance_theme", None)
        if not callable(saver):
            return JSONResponse({"error": "appearance_unavailable"}, status_code=503)
        requested = str(body.theme or "").strip().lower()
        if requested not in APPEARANCE_THEMES and active_theme_manager.resolve(requested) is None:
            return JSONResponse({"error": "invalid_theme"}, status_code=422)
        normalized = saver(requested)
        config = app_store.load()
        try:
            local_month = datetime.now(ZoneInfo(config.timezone_name)).month if config else datetime.now().month
        except Exception:
            local_month = datetime.now().month
        style_values = active_theme_manager.style_values(normalized)
        resolved = "custom" if style_values else _season_for_month(local_month) if normalized == "auto" else normalized
        return JSONResponse(
            {
                "ok": True,
                "theme": normalized,
                "resolved_theme": resolved,
                "style": style_values,
            }
        )

    @app.get("/api/themes", response_class=JSONResponse)
    async def api_themes():
        return JSONResponse(
            {
                "ok": True,
                "themes": active_theme_manager.list_themes(),
                "palettes": active_theme_manager.palettes(),
            }
        )

    @app.post("/api/themes", response_class=JSONResponse)
    async def api_create_theme(request: Request):
        try:
            form = await request.form()
            uploads = list(form.getlist("images"))
            image_names = [str(value or "") for value in form.getlist("image_names")]
            palettes = [str(value or "") for value in form.getlist("palettes")]
            if len(uploads) != len(image_names) or len(uploads) != len(palettes):
                raise ThemeValidationError("Every image requires a name and palette.")
            image_inputs = []
            for index, upload in enumerate(uploads):
                if not callable(getattr(upload, "read", None)):
                    raise ThemeValidationError("Choose a valid image file.")
                content = await upload.read(MAX_UPLOAD_BYTES + 1)
                image_inputs.append(
                    {
                        "name": image_names[index],
                        "palette": palettes[index],
                        "content": content,
                    }
                )
            created = await asyncio.to_thread(
                active_theme_manager.create_theme,
                name=form.get("name"),
                images=image_inputs,
            )
            return JSONResponse({"ok": True, "theme": created})
        except ThemeValidationError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except Exception:
            LOGGER.exception("Custom theme creation failed")
            return JSONResponse(
                {"ok": False, "error": "Could not create the custom theme."},
                status_code=500,
            )

    @app.delete("/api/themes/{theme_id}", response_class=JSONResponse)
    async def api_delete_theme(theme_id: str):
        try:
            deleted = await asyncio.to_thread(active_theme_manager.delete_theme, theme_id)
            if not deleted:
                return JSONResponse(
                    {"ok": False, "error": "Custom theme was not found."},
                    status_code=404,
                )
            selected = _appearance_theme(store_backend=app_store)
            if selected.startswith(f"custom:{theme_id}:"):
                app_store.save_appearance_theme("auto")
            return JSONResponse({"ok": True, "theme": "auto" if selected.startswith(f"custom:{theme_id}:") else selected})
        except ThemeValidationError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    @app.post("/api/note", response_class=JSONResponse)
    async def api_note(body: NoteRequest):
        try:
            app_store.save_note(body.day.isoformat(), body.note or "")
        except ValueError as exc:
            return JSONResponse({"error": "invalid_note", "reason": str(exc)}, status_code=400)
        archives.notify_data_changed()
        return JSONResponse({"ok": True})

    @app.get("/api/plantings", response_class=JSONResponse)
    async def api_plantings():
        return JSONResponse({"ok": True, "plantings": _load_plantings(app_store)})

    @app.post("/api/planting", response_class=JSONResponse)
    async def api_save_planting(body: PlantingRequest):
        try:
            planting = app_store.save_planting(body.model_dump(exclude_none=True))
        except ValueError as exc:
            return JSONResponse({"error": "invalid_planting", "reason": str(exc)}, status_code=400)
        archives.notify_data_changed()
        return JSONResponse({"ok": True, "planting": planting, "plantings": _load_plantings(app_store)})

    @app.delete("/api/planting/{planting_id}", response_class=JSONResponse)
    async def api_delete_planting(planting_id: str):
        deleted = app_store.delete_planting(planting_id)
        if deleted:
            archives.notify_data_changed()
        return JSONResponse({"ok": True, "deleted": deleted, "plantings": _load_plantings(app_store)})

    return app


app = create_app()

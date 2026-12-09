# Architecture

## Components

- `biodynamic_calendar.core`
  - config dataclass
  - ephemeris bootstrap
  - moon-sign segmentation
  - off-period overlays
  - month payload generation
- `biodynamic_calendar_app`
  - local config store
  - FastAPI routes
  - standalone browser UI
  - native pywebview desktop launcher

## Runtime Model

1. The desktop launcher attaches to a healthy server or starts one in the same
   private virtual environment, binding to `0.0.0.0:8765` by default.
2. Pywebview opens the loopback URL in a native 1600 × 1000 window; browser
   clients on the trusted LAN can use the same server.
3. The local config file stores coordinates, timezone, seasonal appearance, language and voice preferences, and scheduled announcements.
4. The web app requests `/api/calendar?month=YYYY-MM`.
5. The app serves a matching same-day calendar/astral cache entry when one exists.
6. On a cache miss, the library produces the requested month or range payload and the app stores it on disk.
7. The app attaches local notes and planting plans to the payload.
8. The frontend renders the month grid, 24-hour gradients, selected-day summary, planting plan, notes, and Sun/Moon position graphics. The live Moon uses observer-local bright-limb and lunar-north rotations over the detailed lunar surface texture.

The default installed runtime is `~/Ponoma`, including its
`.venv`. Application data remains separate under `~/.biodynamic_calendar/`.

Runtime is local-first after setup. Internet access is needed to install Python
dependencies and, on a fresh machine, to download Skyfield's `de421.bsp`
ephemeris unless it is already cached or supplied with `BIODYNAMIC_SKYFIELD_DIR`.
Astral runs locally once installed.

## Display localization

The dashboard and report resolve a catalog language and formatting locale from
the viewer’s `Accept-Language` header in System mode. English mode selects
`en-US` for both. The HTML supplies the catalog to Jinja and JavaScript, and
the browser formats Gregorian dates, times, and numbers using `Intl`.
Timestamps use the calendar’s configured timezone.

The daily summary API returns English text and structured source messages.
Both come from the same locale-independent cached calculation. The browser
translates the structured messages at display time, including in reports.
The twelve translation catalogs live under `static/locales/` alongside the built-in
English source text. The dashboard, report, and announcement generator use the
bundled catalogs with locally calculated calendar and astronomy data.

## Announcements

The FastAPI server checks saved schedules in the calendar location’s time zone. It records each queued occurrence in the local config file to avoid duplicate playback after a restart or during the repeated hour when daylight saving time ends. Speech is generated locally from calendar data using macOS Say or eSpeak NG. A playback worker sends scheduled audio to the server’s audio output.

## Data archives

The server writes JSON snapshots of the location-local date’s Summary and the
saved planning data. Auto-Archive refreshes the current day’s snapshot after
data changes and rolls up completed weeks into ZIP files. It removes daily
source files only after publishing and validating the ZIP. Optional destinations
copy the completed ZIP to a host folder or use SFTP. A folder copy is verified
before it is published under the weekly filename. Archive settings and copy
receipts are stored beside the daily and weekly folders.

## Storage

- `~/.biodynamic_calendar/config.json`
- `~/.biodynamic_calendar/notes.json`
- `~/.biodynamic_calendar/plantings.json`
- `~/.biodynamic_calendar/calendar_cache.json`
- `~/.biodynamic_calendar/announcement_claims.json` records the latest scheduled
  playback date claimed per announcement. Server processes coordinate through
  `announcement_claims.lock` in the same directory.
- Skyfield ephemeris cache:
  - Linux/rPi: `${XDG_CACHE_HOME:-~/.cache}/biodynamic_calendar/skyfield/`
  - macOS: `~/Library/Caches/biodynamic_calendar/skyfield/`
  - Windows: `%LOCALAPPDATA%\biodynamic_calendar\skyfield\`

The cache is keyed to rounded latitude, longitude, timezone, requested month or
range, and local date. Changing the saved location clears the cache so calendar
and astral data are regenerated for the new coordinates.

The calculation library also keeps a short-lived, bounded in-memory cache. It
returns defensive copies so callers cannot modify later results. Persistent
storage failures are logged and exposed by mutation APIs as HTTP 503 responses;
disk-cache failures remain best-effort when a fresh result can still be served.

`create_app(store=..., theme_manager=...)` accepts explicit dependencies for
isolated tests and embedded app instances. The default application continues to
use the automatically selected JSON or Sensorius SQLite store.

Skyfield data lookup checks `BIODYNAMIC_SKYFIELD_DIR` first, then the user
cache. Missing ephemeris data is downloaded into the user cache rather than the
package directory.

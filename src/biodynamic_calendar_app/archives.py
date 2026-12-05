"""Daily calendar snapshots, weekly ZIP archives, and optional SFTP copies."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from biodynamic_calendar import BiodynamicConfig, get_daily_summary

from .config_store import CalendarStore, StorageReadError, _store_lock, _write_json_atomic


LOGGER = logging.getLogger("uvicorn.error")
DAILY_NAME = re.compile(r"Biodynamic-Calendar-Backup-(\d{4}-\d{2}-\d{2})\.json", re.ASCII)
WEEKLY_NAME = re.compile(r"Biodynamic-Calendar-Archive-(\d{4}-\d{2}-\d{2})-to-(\d{4}-\d{2}-\d{2})\.zip", re.ASCII)
HOST_NAME = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", re.ASCII | re.IGNORECASE)
USER_NAME = re.compile(r"[a-z0-9_][a-z0-9_.-]*", re.ASCII | re.IGNORECASE)


@dataclass(frozen=True)
class SftpDestination:
    target: str
    port: int
    directory: str


def parse_sftp_destination(value: str) -> SftpDestination:
    try:
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError
        url = urlsplit(value)
        host = url.hostname or ""
        user = unquote(url.username or "", errors="strict")
        directory = unquote(url.path, errors="strict")
        port = url.port if url.port is not None else 22
        if (url.scheme != "sftp" or url.password is not None or url.query or url.fragment
                or not directory.startswith("/") or not 1 <= port <= 65535):
            raise ValueError
        if any(ord(char) < 32 or ord(char) == 127 for char in directory):
            raise ValueError
        if user and not USER_NAME.fullmatch(user):
            raise ValueError
        if ":" in host:
            if "%" in host:
                raise ValueError
            host = f"[{ipaddress.IPv6Address(host)}]"
        elif not HOST_NAME.fullmatch(host):
            raise ValueError
    except ValueError as exc:
        raise ValueError("Enter an SFTP URL such as sftp://user@host/path without a password.") from exc
    target = f"{user}@{host}" if user else host
    return SftpDestination(target, port, directory)


class ArchiveSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    auto_archive: bool = False
    sftp_enabled: bool = False
    sftp_url: str = Field(default="", max_length=512)

    @field_validator("sftp_url")
    @classmethod
    def valid_sftp_url(cls, value: str) -> str:
        if value:
            parse_sftp_destination(value)
        return value

    @model_validator(mode="after")
    def destination_required(self) -> ArchiveSettings:
        if self.sftp_enabled and not self.sftp_url:
            raise ValueError("Enter an SFTP URL such as sftp://user@host/path without a password.")
        return self


def _batch_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _copy_archive(path: Path, destination: SftpDestination) -> None:
    executable = shutil.which("sftp")
    if executable is None:
        raise RuntimeError("OpenSSH sftp is unavailable")
    remote = path.name
    pending = f".{remote}.upload"
    commands = (
        f"cd {_batch_quote(destination.directory)}\n"
        f"put {_batch_quote(path.as_posix())} {_batch_quote(pending)}\n"
        f"rename {_batch_quote(pending)} {_batch_quote(remote)}\n"
    )
    subprocess.run(
        [executable, "-b", "-", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
         "-o", "ConnectTimeout=10", "-o", "ClearAllForwardings=yes",
         "-P", str(destination.port), "--", destination.target],
        input=commands.encode("utf-8"), capture_output=True, timeout=90, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _archive_name(monday: date) -> str:
    return f"Biodynamic-Calendar-Archive-{monday}-to-{monday + timedelta(days=6)}.zip"


def _backup_date(name: str) -> date | None:
    if match := DAILY_NAME.fullmatch(name):
        try:
            return date.fromisoformat(match[1])
        except ValueError:
            pass
    return None


class ArchiveService:
    def __init__(self, store: CalendarStore, root: Path):
        self.store = store
        self.root = root / "archives"
        self.daily = self.root / "daily"
        self.weekly = self.root / "weekly"
        self.settings_path = self.root / "settings.json"
        self.transfers_path = self.root / "transfers.json"
        self._lock = _store_lock(self.root)
        self._local_wake = asyncio.Event()
        self._upload_wake = asyncio.Event()
        self._upload_failed = False

    def load_settings(self) -> ArchiveSettings:
        try:
            return ArchiveSettings.model_validate_json(self.settings_path.read_bytes())
        except FileNotFoundError:
            return ArchiveSettings()
        except (OSError, ValueError) as exc:
            raise StorageReadError("Could not read archive settings.") from exc

    def save_settings(self, settings: ArchiveSettings) -> None:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(self.settings_path, settings.model_dump(mode="json"))

    def notify_settings_changed(self) -> None:
        self._upload_failed = False
        self.notify_data_changed()
        self._upload_wake.set()

    def notify_data_changed(self) -> None:
        self._local_wake.set()

    def _weekly_files(self) -> list[Path]:
        return sorted(
            (path for path in self.weekly.glob("*.zip")
             if WEEKLY_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()),
            reverse=True,
        )

    def _daily_files(self) -> list[Path]:
        return sorted(
            (path for path in self.daily.glob("*.json")
             if _backup_date(path.name) and path.is_file() and not path.is_symlink()),
            reverse=True,
        )

    def file_for_download(self, name: str) -> Path | None:
        if WEEKLY_NAME.fullmatch(name):
            path = self.weekly / name
        elif _backup_date(name):
            path = self.daily / name
        else:
            return None
        return path if path.is_file() and not path.is_symlink() else None

    def _transfers(self) -> dict:
        try:
            data = json.loads(self.transfers_path.read_bytes())
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}

    def _receipt(self, archive: Path, url: str) -> list[str | int]:
        stat = archive.stat()
        return [url, stat.st_size, stat.st_mtime_ns]

    def status(self) -> dict:
        with self._lock:
            settings = self.load_settings()
            transfers = self._transfers() if settings.sftp_enabled else {}
            archives = [
                {"name": path.name, "copied": transfers.get(path.name) == self._receipt(path, settings.sftp_url)}
                for path in self._weekly_files()
            ]
            return {
                "settings": settings.model_dump(mode="json"),
                "daily": [path.name for path in self._daily_files()],
                "weekly": archives,
                "sftp_available": shutil.which("sftp") is not None,
                "upload_failed": self._upload_failed,
            }

    def _write_backup(self, config: BiodynamicConfig, now: datetime, *, force: bool = False) -> Path:
        day = now.astimezone(ZoneInfo(config.timezone_name)).date()
        path = self.daily / f"Biodynamic-Calendar-Backup-{day}.json"
        source = {
            "date": day.isoformat(),
            "location": asdict(config),
            "plantings": self.store.load_plantings(),
            "notes": self.store.load_notes(),
        }
        self.daily.mkdir(parents=True, exist_ok=True)
        if not force and path.is_file():
            try:
                earlier = json.loads(path.read_bytes())
                if isinstance(earlier, dict) and all(earlier.get(key) == value for key, value in source.items()):
                    return path
            except (UnicodeError, ValueError):
                pass
        payload = {
            "format_version": 1,
            "created_at": now.isoformat(),
            **source,
            "summary": get_daily_summary(day, config=config, plantings=source["plantings"]),
        }
        _write_json_atomic(path, payload)
        return path

    def backup_now(self, now: datetime | None = None) -> str | None:
        with self._lock:
            config = self.store.load()
            if config is None:
                return None
            return self._write_backup(config, now or datetime.now(timezone.utc), force=True).name

    def _archive_week(self, monday: date, backups: list[Path]) -> None:
        self.weekly.mkdir(parents=True, exist_ok=True)
        archive = self.weekly / _archive_name(monday)
        names = {backup.name for backup in backups}
        with tempfile.NamedTemporaryFile(dir=self.weekly, prefix=".weekly-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as output:
                if archive.exists():
                    with ZipFile(archive) as previous:
                        for name in previous.namelist():
                            day = _backup_date(name)
                            if day is None or _week_start(day) != monday:
                                raise BadZipFile("Unexpected member in an existing calendar archive")
                            if name not in names:
                                output.writestr(name, previous.read(name))
                for backup in sorted(backups):
                    output.write(backup, backup.name)
            with ZipFile(temporary) as check:
                if check.testzip() is not None:
                    raise BadZipFile("Calendar archive failed its integrity check")
            with temporary.open("rb+") as handle:
                os.fsync(handle.fileno())
            os.replace(temporary, archive)
        finally:
            temporary.unlink(missing_ok=True)

        for backup in backups:
            backup.unlink(missing_ok=True)

    def maintain_local(self, now: datetime) -> bool:
        """Refresh today's snapshot and roll up all completed calendar weeks."""
        with self._lock:
            if not self.load_settings().auto_archive:
                return False
            config = self.store.load()
            if config is None:
                return False
            today = now.astimezone(ZoneInfo(config.timezone_name)).date()
            current_week = _week_start(today)
            weeks: dict[date, list[Path]] = defaultdict(list)
            for path in self._daily_files():
                backup_day = _backup_date(path.name)
                if backup_day is not None:
                    week = _week_start(backup_day)
                    if week < current_week:
                        weeks[week].append(path)
            for week, backups in sorted(weeks.items()):
                self._archive_week(week, backups)
            self._write_backup(config, now)
            return bool(weeks)

    def copy_pending(self) -> None:
        with self._lock:
            settings = self.load_settings()
            if not settings.sftp_enabled:
                return
            transfers = self._transfers()
            pending = [(archive, self._receipt(archive, settings.sftp_url)) for archive in reversed(self._weekly_files())]
        destination = parse_sftp_destination(settings.sftp_url)
        for archive, receipt in pending:
            if transfers.get(archive.name) == receipt:
                continue
            if self.load_settings() != settings:
                return
            _copy_archive(archive, destination)
            with self._lock:
                transfers[archive.name] = receipt
                _write_json_atomic(self.transfers_path, transfers)

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._maintain_local())
            group.create_task(self._copy_pending())

    async def _maintain_local(self) -> None:
        while True:
            self._local_wake.clear()
            try:
                if await asyncio.to_thread(self.maintain_local, datetime.now(timezone.utc)):
                    self._upload_wake.set()
            except (OSError, RuntimeError, ValueError, BadZipFile):
                LOGGER.exception("Could not maintain calendar archives")
            now = datetime.now(timezone.utc)
            try:
                await asyncio.wait_for(self._local_wake.wait(), 60 - now.second - now.microsecond / 1_000_000)
            except TimeoutError:
                pass

    async def _copy_pending(self) -> None:
        while True:
            self._upload_wake.clear()
            try:
                await asyncio.to_thread(self.copy_pending)
                self._upload_failed = False
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                self._upload_failed = True
                LOGGER.exception("Could not copy weekly calendar archives by SFTP")
            try:
                await asyncio.wait_for(self._upload_wake.wait(), 300)
            except TimeoutError:
                pass

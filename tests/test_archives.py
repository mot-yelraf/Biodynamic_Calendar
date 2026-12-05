from datetime import datetime, timezone
from importlib import import_module
import json
import subprocess
from zoneinfo import ZoneInfo
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from biodynamic_calendar import BiodynamicConfig
from biodynamic_calendar_app import archives
from biodynamic_calendar_app.archives import ArchiveService, ArchiveSettings, SftpDestination
from biodynamic_calendar_app.config_store import ConfigStore


CONFIG = BiodynamicConfig(latitude=39.73, longitude=-104.98, timezone_name="America/Denver")
ZONE = ZoneInfo(CONFIG.timezone_name)
MONDAY = datetime(2026, 12, 7, 0, tzinfo=ZONE).astimezone(timezone.utc)


@pytest.fixture
def archive_service(tmp_path, monkeypatch):
    store = ConfigStore(tmp_path)
    store.save(CONFIG)
    monkeypatch.setattr(archives, "get_daily_summary", lambda day, **kwargs: f"Summary for {day}")
    return ArchiveService(store, tmp_path)


def test_daily_backups_include_changes_and_roll_up_after_sunday(archive_service):
    service = archive_service
    store = service.store
    sunday = MONDAY.replace(hour=6)
    saturday = sunday.replace(day=6)
    assert not service.maintain_local(saturday)
    assert service.status()["daily"] == []
    service.save_settings(ArchiveSettings(auto_archive=True))
    store.save_planting({"name": "Garlic", "start_date": "2026-12-01"})
    service.maintain_local(saturday)
    service.maintain_local(sunday)
    store.save_note("2026-12-05", "Mulched the bed")
    service.maintain_local(sunday)
    assert service.status()["weekly"] == []
    assert len(service.status()["daily"]) == 2

    restarted = ArchiveService(store, store.root)
    assert restarted.maintain_local(MONDAY)
    assert restarted.status()["daily"] == ["Biodynamic-Calendar-Backup-2026-12-07.json"]
    name = "Biodynamic-Calendar-Archive-2026-11-30-to-2026-12-06.zip"
    archive = restarted.file_for_download(name)
    with ZipFile(archive) as file:
        assert file.testzip() is None
        assert file.namelist() == ["Biodynamic-Calendar-Backup-2026-12-05.json", "Biodynamic-Calendar-Backup-2026-12-06.json"]
        previous, latest = [json.loads(file.read(member)) for member in file.namelist()]
    assert previous["summary"] == "Summary for 2026-12-05"
    assert previous["notes"] == {}
    assert latest["summary"] == "Summary for 2026-12-06"
    assert latest["notes"] == {"2026-12-05": "Mulched the bed"}
    assert latest["plantings"][0]["name"] == "Garlic"
    assert not restarted.maintain_local(MONDAY)


def test_failed_zip_preserves_daily_files_and_retries(archive_service, monkeypatch):
    service = archive_service
    service.save_settings(ArchiveSettings(auto_archive=True))
    service.maintain_local(MONDAY.replace(hour=6))
    original_replace = archives.os.replace

    def fail_zip(source, destination):
        if destination.suffix == ".zip":
            raise OSError("simulated archive failure")
        original_replace(source, destination)

    with monkeypatch.context() as context:
        context.setattr(archives.os, "replace", fail_zip)
        with pytest.raises(OSError, match="simulated archive failure"):
            service.maintain_local(MONDAY)
    assert service.status()["daily"] == ["Biodynamic-Calendar-Backup-2026-12-06.json"]
    assert service.status()["weekly"] == []
    assert not list(service.weekly.glob("*.tmp"))
    assert service.maintain_local(MONDAY)
    assert service.file_for_download("Biodynamic-Calendar-Backup-2026-12-06.json") is None


def test_sftp_retries_without_removing_or_recopied_archives(archive_service, monkeypatch):
    service = archive_service
    service.save_settings(ArchiveSettings(auto_archive=True))
    service.maintain_local(MONDAY.replace(hour=6))
    service.maintain_local(MONDAY)
    calls = []

    def copy(path, destination):
        assert path.is_file() and path.suffix == ".zip"
        assert destination == SftpDestination("garden@backup.example", 2222, "/calendar archives")
        calls.append(path)
        if len(calls) == 1:
            raise subprocess.CalledProcessError(1, "sftp")

    monkeypatch.setattr(archives, "_copy_archive", copy)
    service.copy_pending()
    assert calls == []
    service.save_settings(ArchiveSettings(sftp_enabled=True, sftp_url="sftp://garden@backup.example:2222/calendar%20archives"))
    with pytest.raises(subprocess.CalledProcessError):
        service.copy_pending()
    assert service.status()["weekly"][0]["copied"] is False
    service.copy_pending()
    assert len(calls) == 2 and calls[0] == calls[1] and calls[0].exists()
    restarted = ArchiveService(service.store, service.store.root)
    restarted.copy_pending()
    assert len(calls) == 2
    assert restarted.status()["weekly"][0]["copied"] is True
    assert len(restarted.status()["daily"]) == 1


@pytest.mark.parametrize("url", [
    "", "https://example.com/folder", "sftp://example.com", "sftp://-i/path",
    "sftp://user:password@example.com/folder", "sftp://example.com:70000/folder",
    "sftp://example.com/path%0Aput%20local%20remote", "sftp://user%0A@example.com/folder",
])
def test_sftp_requires_a_credential_free_destination(url):
    with pytest.raises(ValidationError):
        ArchiveSettings(sftp_enabled=True, sftp_url=url)


def test_openssh_command_checks_host_and_uploads_via_temporary_name(tmp_path, monkeypatch):
    file = tmp_path / "Biodynamic-Calendar-Archive-2026-11-30-to-2026-12-06.zip"
    monkeypatch.setattr(archives.shutil, "which", lambda _: "/usr/bin/sftp")

    def run(command, **kwargs):
        assert command[0] == "/usr/bin/sftp"
        assert command[-4:] == ["-P", "2222", "--", "garden@example.com"]
        assert "StrictHostKeyChecking=yes" in command
        assert "BatchMode=yes" in command
        assert kwargs["check"] is True
        assert kwargs["input"].decode().splitlines() == [
            'cd "/calendar archives"',
            f'put "{file.as_posix()}" ".{file.name}.upload"',
            f'rename ".{file.name}.upload" "{file.name}"',
        ]

    monkeypatch.setattr(archives.subprocess, "run", run)
    archives._copy_archive(file, SftpDestination("garden@example.com", 2222, "/calendar archives"))


def test_archive_api_manual_backup_and_download(archive_service):
    app = import_module("biodynamic_calendar_app.app").create_app(archive_service.store)
    client = TestClient(app)
    assert client.get("/api/archives").json()["settings"]["auto_archive"] is False
    assert client.post("/api/archives/backup").status_code == 415
    response = client.post("/api/archives/backup", json={})
    assert response.status_code == 200
    filename = response.json()["backup"]
    download = client.get(f"/api/archives/files/{filename}")
    assert download.status_code == 200
    assert filename in download.headers["Content-Disposition"]
    assert download.json()["summary"].startswith("Summary for ")
    assert client.get("/api/archives/files/settings.json").status_code == 404
    response = client.put("/api/archives/settings", json={"auto_archive": True})
    assert response.json()["settings"]["auto_archive"] is True
    assert ArchiveService(archive_service.store, archive_service.store.root).load_settings().auto_archive is True


def test_legacy_sftp_settings_are_migrated_and_receipt_remains_valid(archive_service, monkeypatch):
    service = archive_service
    service.save_settings(ArchiveSettings(auto_archive=True))
    service.maintain_local(MONDAY.replace(hour=6))
    service.maintain_local(MONDAY)
    service.settings_path.write_text(json.dumps({
        "auto_archive": True, "sftp_enabled": True, "sftp_url": "sftp://backup.example/archives",
    }))

    monkeypatch.setattr(archives, "_copy_archive", lambda *_: None)
    assert service.load_settings().destination == "sftp"
    service.copy_pending()
    assert service.status()["weekly"][0]["copied"] is True
    assert service.status()["settings"]["sftp_enabled"] is True


def test_synced_folder_retries_missing_directory_and_preserves_local_archives(archive_service, tmp_path):
    service = archive_service
    service.save_settings(ArchiveSettings(auto_archive=True))
    service.maintain_local(MONDAY.replace(hour=6))
    service.maintain_local(MONDAY)
    local = service.file_for_download("Biodynamic-Calendar-Archive-2026-11-30-to-2026-12-06.zip")
    folder = tmp_path / "Cloud Drive" / "Calendar Archives"
    service.save_settings(ArchiveSettings(destination="folder", synced_folder=str(folder)))

    with pytest.raises(FileNotFoundError):
        service.copy_pending()
    assert not folder.exists()
    assert local.is_file()
    assert not service.status()["weekly"][0]["copied"]

    folder.mkdir(parents=True)
    service.copy_pending()
    copy = folder / local.name
    assert copy.read_bytes() == local.read_bytes()
    assert list(folder.iterdir()) == [copy]
    assert service.status()["weekly"][0]["copied"] is True
    stamp = copy.stat().st_mtime_ns
    restarted = ArchiveService(service.store, service.store.root)
    restarted.transfers_path.unlink()
    restarted.copy_pending()
    assert copy.stat().st_mtime_ns == stamp
    assert restarted.status()["weekly"][0]["copied"] is True
    assert restarted.status()["daily"] == ["Biodynamic-Calendar-Backup-2026-12-07.json"]


def test_synced_folder_preserves_conflicting_archive_and_copies_other_weeks(archive_service, tmp_path):
    service = archive_service
    service.weekly.mkdir(parents=True)
    older = service.weekly / "Biodynamic-Calendar-Archive-2026-11-23-to-2026-11-29.zip"
    newer = service.weekly / "Biodynamic-Calendar-Archive-2026-11-30-to-2026-12-06.zip"
    older.write_bytes(b"older archive")
    newer.write_bytes(b"newer archive")
    folder = tmp_path / "Cloud Drive"
    folder.mkdir()
    conflict = folder / older.name
    conflict.write_bytes(b"already copied by another calendar")
    service.save_settings(ArchiveSettings(destination="folder", synced_folder=str(folder)))
    with pytest.raises(archives.FolderCopyConflict):
        service.copy_pending()
    assert conflict.read_bytes() == b"already copied by another calendar"
    assert older.read_bytes() == b"older archive"
    assert (folder / newer.name).read_bytes() == newer.read_bytes()
    assert service.status()["weekly"] == [
        {"name": newer.name, "copied": True}, {"name": older.name, "copied": False},
    ]


def test_synced_folder_discards_unverified_copy(tmp_path, monkeypatch):
    archive = tmp_path / "source.zip"
    archive.write_bytes(b"expected bytes")
    folder = tmp_path / "destination"
    folder.mkdir()

    def damaged_copy(source, stage):
        stage.write(b"wrong bytes")

    monkeypatch.setattr(archives.shutil, "copyfileobj", damaged_copy)
    with pytest.raises(OSError, match="did not match"):
        archives._copy_to_folder(archive, folder)
    assert not list(folder.iterdir())
    assert archive.read_bytes() == b"expected bytes"


def test_archive_api_checks_synced_folder_and_retains_sftp_settings(archive_service, tmp_path):
    app = import_module("biodynamic_calendar_app.app").create_app(archive_service.store)
    client = TestClient(app)
    endpoint = "/api/archives/settings"
    assert client.put(endpoint, json={"destination": "folder", "synced_folder": "relative"}).status_code == 422
    assert client.put(endpoint, json={
        "destination": "folder", "synced_folder": str(archive_service.weekly),
    }).status_code == 422
    settings = {
        "destination": "folder",
        "synced_folder": str(tmp_path / "Synced Backup"),
        "sftp_url": "sftp://backup.example/calendar",
    }
    response = client.put(endpoint, json=settings)
    assert response.status_code == 200
    assert response.json()["settings"] == {"auto_archive": False, "sftp_enabled": False, **settings}

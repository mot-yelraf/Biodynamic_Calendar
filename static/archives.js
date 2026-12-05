import { t } from "./localization.js";

const form = document.getElementById("archiveForm");
const save = form.querySelector('[type="submit"]');
const backup = document.getElementById("archiveBackupNow");
const status = document.getElementById("status");
const sftpStatus = document.getElementById("archiveSftpStatus");

function renderFiles(id, files) {
  const list = document.getElementById(id);
  list.replaceChildren();
  if (!files.length) {
    const empty = document.createElement("li");
    empty.textContent = t("No files yet.");
    list.append(empty);
    return;
  }
  for (const file of files) {
    const row = document.createElement("li");
    const link = document.createElement("a");
    link.href = `/api/archives/files/${encodeURIComponent(file.name)}`;
    link.textContent = file.name;
    link.dir = "ltr";
    row.append(link);
    if (file.copied) {
      const copied = document.createElement("small");
      copied.textContent = t("Copied to SFTP");
      row.append(copied);
    }
    list.append(row);
  }
}

function setBusy(busy) {
  for (const control of form.elements) control.disabled = busy;
  if (!busy) updateSftpInput();
}

function updateSftpInput() {
  form.elements.sftp_url.required = form.elements.sftp_enabled.checked;
}

function render(payload) {
  form.elements.auto_archive.checked = payload.settings.auto_archive;
  form.elements.sftp_enabled.checked = payload.settings.sftp_enabled;
  form.elements.sftp_url.value = payload.settings.sftp_url;
  updateSftpInput();
  renderFiles("archiveWeeklyList", payload.weekly);
  renderFiles("archiveDailyList", payload.daily.map((name) => ({ name })));
  sftpStatus.textContent = "";
  if (payload.settings.sftp_enabled) {
    if (!payload.sftp_available) {
      sftpStatus.textContent = t("Install the OpenSSH client on the calendar computer to copy archives.");
    } else if (payload.upload_failed) {
      sftpStatus.textContent = t("SFTP copy failed. The calendar will retry.");
    } else if (payload.weekly.some((file) => !file.copied)) {
      sftpStatus.textContent = t("Weekly archives are waiting to be copied.");
    }
  }
}

async function request(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const payload = await response.json();
    throw new Error(payload.detail?.[0]?.msg?.replace(/^Value error, /, "") || payload.error || "");
  }
  return response.json();
}

function jsonRequest(method, data) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

document.querySelector('[data-settings-pane="data"]').addEventListener("click", async () => {
  if (form.dataset.busy === "true") return;
  form.dataset.busy = "true";
  setBusy(true);
  try {
    render(await request("/api/archives"));
    form.dataset.loaded = "true";
  } catch {
    status.textContent = t("Could not load archive settings.");
  } finally {
    setBusy(form.dataset.loaded !== "true");
    form.dataset.busy = "false";
  }
});

form.elements.sftp_enabled.addEventListener("change", updateSftpInput);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const settings = {
    auto_archive: form.elements.auto_archive.checked,
    sftp_enabled: form.elements.sftp_enabled.checked,
    sftp_url: form.elements.sftp_url.value.trim(),
  };
  setBusy(true);
  form.dataset.busy = "true";
  try {
    render(await request("/api/archives/settings", jsonRequest("PUT", settings)));
    status.textContent = t("Data settings saved.");
  } catch (error) {
    const invalidDestination = "Enter an SFTP URL such as sftp://user@host/path without a password.";
    status.textContent = t(error.message === invalidDestination ? invalidDestination : "Could not save data settings.");
  } finally {
    setBusy(false);
    form.dataset.busy = "false";
  }
});

backup.addEventListener("click", async () => {
  save.disabled = true;
  backup.disabled = true;
  form.dataset.busy = "true";
  try {
    const payload = await request("/api/archives/backup", jsonRequest("POST", {}));
    renderFiles("archiveDailyList", payload.daily.map((name) => ({ name })));
    renderFiles("archiveWeeklyList", payload.weekly);
    status.textContent = t("Backup saved.");
  } catch (error) {
    status.textContent = t(error.message === "location_missing" ? "Set a calendar location before backing up." : "Could not create a backup.");
  } finally {
    save.disabled = false;
    backup.disabled = false;
    form.dataset.busy = "false";
  }
});

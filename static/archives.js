import { t } from "./localization.js";

const form = document.getElementById("archiveForm");
const save = form.querySelector('[type="submit"]');
const backup = document.getElementById("archiveBackupNow");
const chooseFolder = document.getElementById("archiveChooseFolder");
const status = document.getElementById("status");
const copyStatus = document.getElementById("archiveCopyStatus");
const archivePane = form.closest("[data-pane]");
let savedSettings;

function renderFiles(id, files, destination) {
  const list = document.getElementById(id);
  const contents = JSON.stringify([destination, files]);
  if (list.dataset.contents === contents) return;
  list.dataset.contents = contents;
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
      copied.textContent = t(destination === "folder" ? "Copied to folder" : "Copied to SFTP");
      row.append(copied);
    }
    list.append(row);
  }
}

function updateDestinationFields() {
  const destination = form.elements.destination.value;
  const folder = destination === "folder";
  const sftp = destination === "sftp";
  const busy = form.dataset.busy === "true";
  document.getElementById("archiveFolderOptions").hidden = !folder;
  document.getElementById("archiveSftpOptions").hidden = !sftp;
  document.getElementById("archiveDestinationPrivacy").hidden = !folder && !sftp;
  form.elements.synced_folder.required = folder;
  form.elements.synced_folder.disabled = !folder || busy;
  form.elements.sftp_url.required = sftp;
  form.elements.sftp_url.disabled = !sftp || busy;
  chooseFolder.hidden = typeof window.pywebview?.api?.choose_archive_folder !== "function";
  chooseFolder.disabled = !folder || busy;
}

function setBusy(busy) {
  form.dataset.busy = String(busy);
  for (const control of form.elements) control.disabled = busy;
  updateDestinationFields();
}

function renderResults(payload) {
  const destination = payload.settings.destination;
  renderFiles("archiveWeeklyList", payload.weekly, destination);
  renderFiles("archiveDailyList", payload.daily.map((name) => ({ name })));
  copyStatus.textContent = "";
  if (destination === "local") return;
  if (destination === "sftp" && !payload.sftp_available) {
    copyStatus.textContent = t("Install the OpenSSH client on the calendar computer to copy archives.");
  } else if (destination === "folder" && payload.folder_conflict) {
    copyStatus.textContent = t("A different file in the synced folder has the same name as a weekly archive.");
  } else if (payload.upload_failed) {
    copyStatus.textContent = t(destination === "folder"
      ? "Folder copy failed. The calendar will retry."
      : "SFTP copy failed. The calendar will retry.");
  } else if (payload.weekly.some((file) => !file.copied)) {
    copyStatus.textContent = t("Weekly archives are waiting to be copied.");
  }
}

function render(payload) {
  savedSettings = payload.settings;
  form.elements.auto_archive.checked = savedSettings.auto_archive;
  form.elements.destination.value = savedSettings.destination;
  form.elements.synced_folder.value = savedSettings.synced_folder;
  form.elements.sftp_url.value = savedSettings.sftp_url;
  updateDestinationFields();
  renderResults(payload);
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
  setBusy(true);
  try {
    render(await request("/api/archives"));
  } catch {
    status.textContent = t("Could not load archive settings.");
  } finally {
    setBusy(!savedSettings);
    if (!savedSettings) form.dataset.busy = "false";
  }
});

form.elements.destination.addEventListener("change", updateDestinationFields);
window.addEventListener("pywebviewready", () => {
  if (savedSettings) updateDestinationFields();
});
chooseFolder.addEventListener("click", async () => {
  try {
    const folder = await window.pywebview.api.choose_archive_folder();
    if (folder && form.elements.destination.value === "folder") form.elements.synced_folder.value = folder;
  } catch {
    status.textContent = t("Could not open the folder picker.");
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const destination = form.elements.destination.value;
  const settings = {
    auto_archive: form.elements.auto_archive.checked,
    destination,
    synced_folder: destination === "folder" ? form.elements.synced_folder.value : savedSettings.synced_folder,
    sftp_url: destination === "sftp" ? form.elements.sftp_url.value.trim() : savedSettings.sftp_url,
  };
  setBusy(true);
  try {
    render(await request("/api/archives/settings", jsonRequest("PUT", settings)));
    status.textContent = t("Data settings saved.");
  } catch (error) {
    const validationMessages = [
      "Enter an SFTP URL such as sftp://user@host/path without a password.",
      "Enter an absolute folder path on the calendar computer.",
      "Choose a folder outside the calendar’s local archive directory.",
    ];
    status.textContent = t(validationMessages.includes(error.message) ? error.message : "Could not save data settings.");
  } finally {
    setBusy(false);
  }
});

backup.addEventListener("click", async () => {
  setBusy(true);
  try {
    renderResults(await request("/api/archives/backup", jsonRequest("POST", {})));
    status.textContent = t("Backup saved.");
  } catch (error) {
    status.textContent = t(error.message === "location_missing" ? "Set a calendar location before backing up." : "Could not create a backup.");
  } finally {
    setBusy(false);
  }
});

window.setInterval(async () => {
  if (archivePane.hidden || !savedSettings || form.dataset.busy === "true") return;
  const requestedSettings = savedSettings;
  try {
    const payload = await request("/api/archives");
    if (savedSettings === requestedSettings && form.dataset.busy !== "true") renderResults(payload);
  } catch {
    // Keep the last displayed archive status until the next refresh.
  }
}, 10000);

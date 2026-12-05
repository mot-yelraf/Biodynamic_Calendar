import { t } from "./localization.js";

const params = new URLSearchParams(window.location.search);
const key = params.get("key") || "";
const target = document.getElementById("stagedPrintReport");
const printButton = document.getElementById("printWindowBtn");
let reportLoaded = false;

if (key) {
  try {
    const stored = window.localStorage.getItem(key);
    window.localStorage.removeItem(key);
    const report = stored ? JSON.parse(stored) : null;
    if (report && typeof report.html === "string") {
      target.innerHTML = report.html;
      document.title = String(report.title || t("Biodynamic Calendar Report"));
      if (typeof report.language === "string") document.documentElement.lang = report.language;
      if (report.direction === "rtl" || report.direction === "ltr") document.documentElement.dir = report.direction;
      reportLoaded = true;
    }
  } catch (err) {
    reportLoaded = false;
  }
}

if (!reportLoaded) {
  const message = document.createElement("p");
  message.className = "print-report-error";
  message.textContent = t("This report is no longer available. Return to the calendar and select Report again.");
  target.replaceChildren(message);
}

function printReport() {
  if (reportLoaded) window.print();
}

printButton.addEventListener("click", printReport);
window.addEventListener("load", () => {
  if (reportLoaded) window.setTimeout(printReport, 0);
}, { once: true });

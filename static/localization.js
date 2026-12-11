const { region = "en-US", messages = {} } = JSON.parse(
  document.getElementById("bd-display-locale")?.textContent || "{}",
);
let displayRegion = "en-US";
try {
  displayRegion = Intl.DateTimeFormat.supportedLocalesOf(region)[0] || displayRegion;
} catch (error) {
  // The browser has no formatting data for this preference.
}

export function t(message, values) {
  const text = Object.hasOwn(messages, message) ? messages[message] : message;
  return values ? text.replace(/\{(\w+)\}/g, (token, key) => (
    Object.hasOwn(values, key) ? String(values[key]) : token
  )) : text;
}

const dateFormats = new Map();
const numberFormats = new Map();

function dateFormatter(options) {
  const key = JSON.stringify(options);
  if (!dateFormats.has(key)) {
    dateFormats.set(key, new Intl.DateTimeFormat(displayRegion, { calendar: "gregory", ...options }));
  }
  return dateFormats.get(key);
}

export function dateTime(date, options) {
  return dateFormatter(options).format(date);
}

function dateParts(date, options) {
  return Object.fromEntries(dateFormatter(options).formatToParts(date).map(({ type, value }) => [type, value]));
}

function compactTime(date, timeZone, hour = "numeric") {
  const parts = dateParts(date, { timeZone, hour, minute: "2-digit", hourCycle: "h12" });
  return `${parts.hour}:${parts.minute}${parts.dayPeriod.toLocaleUpperCase(displayRegion)}`;
}

export function dashboardDateTime(date, timeZone) {
  const { weekday, month, day, year } = dateParts(date, {
    timeZone, weekday: "long", month: "long", day: "numeric", year: "numeric",
  });
  return `${weekday}, ${month} ${day}, ${year} * ${compactTime(date, timeZone, "2-digit")}`;
}

export function number(value, options = {}) {
  const key = JSON.stringify(options);
  if (!numberFormats.has(key)) numberFormats.set(key, new Intl.NumberFormat(displayRegion, options));
  return numberFormats.get(key).format(value);
}

export function dateLabel(value, options) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return "--";
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? "--" : dateTime(date, { ...options, timeZone: "UTC" });
}

export function clock(value, { compact = false } = {}) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value || "");
  if (!match) return "--";
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  // The payload can use 24:00 to represent the following midnight.
  if (hour > 24 || minute > 59 || (hour === 24 && minute !== 0)) return "--";
  const date = new Date(Date.UTC(2000, 0, 1, hour, minute));
  if (compact) return compactTime(date, "UTC");
  return dateTime(date, {
    timeZone: "UTC", hour: "numeric", minute: "2-digit",
  });
}

export function monthLabel(month, fallback = "--") {
  return month ? dateLabel(`${month}-01`, { month: "long", year: "numeric" }) : fallback;
}

export function weekdayLabels(width = "short") {
  // The API calendar starts on Sunday. Keep these headings aligned with its cells.
  return Array.from({ length: 7 }, (_, index) => dateTime(
    new Date(Date.UTC(2024, 0, 7 + index)), { weekday: width, timeZone: "UTC" },
  ));
}

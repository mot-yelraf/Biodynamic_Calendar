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

export function dateTime(date, options) {
  const key = JSON.stringify(options);
  if (!dateFormats.has(key)) {
    dateFormats.set(key, new Intl.DateTimeFormat(displayRegion, { calendar: "gregory", ...options }));
  }
  return dateFormats.get(key).format(date);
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

export function clock(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value || "");
  if (!match) return "--";
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  // A segment can explicitly end at the following midnight.
  if (hour === 24 && minute === 0) {
    return `${number(24)}:${number(0, { minimumIntegerDigits: 2 })}`;
  }
  return dateTime(new Date(Date.UTC(2000, 0, 1, hour, minute)), {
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

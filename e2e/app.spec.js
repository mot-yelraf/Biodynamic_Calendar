// @ts-check
import { test, expect } from '@playwright/test';

test.use({ timezoneId: 'UTC' });

function successfulMonth(monthKey = '2026-09') {
  const [year, month] = monthKey.split('-').map(Number);
  const monthStart = new Date(Date.UTC(year, month - 1, 1));
  const gridStart = new Date(monthStart);
  gridStart.setUTCDate(1 - monthStart.getUTCDay());
  const calendar = Array.from({ length: 42 }, (_, offset) => {
    const current = new Date(gridStart);
    current.setUTCDate(gridStart.getUTCDate() + offset);
    const date = current.toISOString().slice(0, 10);
    return {
      date,
      day: current.getUTCDate(),
      in_month: current.getUTCMonth() === month - 1,
      is_today: date === `${monthKey}-15`,
      dominant_sign: 'Taurus',
      dominant_sign_abbr: 'Tau',
      dominant_element: 'Earth',
      dominant_plant_part: 'Root',
      dominant_color: '#e5b172',
      dominant_accent: '#644817',
      moon_direction: 'ascending',
      segments: [{ start: '00:00', end: '24:00', sign: 'Taurus', plant_part: 'Root' }],
      lunar_events: [],
    };
  });
  return {
    ok: true,
    month_label: monthStart.toLocaleString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }),
    weekday_labels: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
    current: { sign: 'Taurus', element: 'Earth', plant_part: 'Root', window_start_hm: '00:00', window_end_hm: '24:00' },
    calendar,
    notes: {},
    plantings: [],
    astro: {
      ok: true,
      sunrise: '06:00', sun_noon: '12:00', sunset: '18:00',
      moon_rise_today: '03:00', moon_set_today: '14:00',
      sun_points: [{ m: 0, e: -30 }, { m: 360, e: 0 }, { m: 720, e: 50 }, { m: 1080, e: 0 }, { m: 1440, e: -30 }],
      moon_points: [{ m: 0, e: 20 }, { m: 360, e: -20 }, { m: 720, e: -10 }, { m: 1080, e: 35 }, { m: 1440, e: 10 }],
    },
    location: { ok: true, latitude: 39.7392, longitude: -104.9903, timezone_name: 'America/Denver' },
  };
}

test('shows observer-local dates and midnight-to-midnight time ranges', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-09-16T04:08:00Z') });
  const payload = successfulMonth();
  payload.astro.date = '2026-09-15';
  payload.astro.moon_set_today = '';
  payload.astro.moon_set = '05:00';
  payload.astro.timeline_moonrise = '04:00';
  payload.astro.timeline_moonset = '05:00';
  await page.route('**/api/calendar', (route) => route.fulfill({ json: payload }));
  await page.route('**/api/calendar-range?**', (route) => route.fulfill({ json: { ok: true, months: [] } }));
  await page.route('**/api/daily-summary?**', (route) => route.fulfill({ json: { ok: true } }));
  await page.goto('/');
  await expect(page.locator('#headerDate')).toHaveText('Tuesday, September 15, 2026 * 10:08PM');
  await expect(page.locator('#summaryLine')).toContainText('12:00AM to 12:00AM');
  await expect(page.locator('#selectedFacts .segment-list')).toContainText('12:00AM to 12:00AM');
  for (const title of ['Sun/Moon Positions', 'Moon Attributes', 'Planetary Aspects']) {
    await expect(page.getByRole('heading', { name: `${title} - September 15`, exact: true })).toBeVisible();
  }
  const date = page.locator('#lunarCalendarDate');
  await expect(date).toHaveText('September 15');
  await expect(date).toHaveAttribute('datetime', '2026-09-15');
  await expect(page.locator('.lunar-event-bounds span')).toHaveText(['12:00AM', '12:00AM']);
  await expect(page.locator('#moonRiseStat')).toHaveText('3:00AM');
  await expect(page.locator('#lunarMoonriseMarker')).toHaveCSS('--timeline-left', '12.50%');
  await expect(page.locator('#lunarMoonsetMarker')).toBeHidden();
  await expect(page.locator('#moonAxisSetStat')).toHaveText('--');
  const title = page.getByRole('heading', { name: 'Lunar Calendar', exact: true });
  const selector = page.getByRole('group', { name: 'Lunar Calendar view mode' });
  for (const width of [1280, 981, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const [headBox, dateBox, titleBox, selectorBox] = await Promise.all(
      [page.locator('.lunar-cycle-head'), date, title, selector].map((element) => element.boundingBox()),
    );
    expect(Math.abs((dateBox.x + dateBox.width / 2) - (headBox.x + headBox.width / 2))).toBeLessThan(1);
    expect(selectorBox.x).toBeGreaterThanOrEqual(titleBox.x + titleBox.width);
    expect(Math.abs(selectorBox.x + selectorBox.width - (headBox.x + headBox.width))).toBeLessThan(1);
    if (width > 700) {
      expect(dateBox.x).toBeGreaterThanOrEqual(titleBox.x + titleBox.width);
      expect(selectorBox.x).toBeGreaterThanOrEqual(dateBox.x + dateBox.width);
    }
  }
  await selector.getByRole('button', { name: 'Ref' }).click();
  await expect(selector.getByRole('button', { name: 'Ref' })).toHaveAttribute('aria-pressed', 'true');
});

test('fills Settings after startup location detection and preserves manual edits', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-09-15T16:00:00Z') });
  let ready = false;
  let calendarRequests = 0;
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/calendar') {
      calendarRequests += 1;
      await route.fulfill({ json: ready ? successfulMonth() : { ok: false, reason: 'config_missing' } });
    } else if (url.pathname === '/api/calendar-range') {
      await route.fulfill({ json: { ok: true, months: [] } });
    } else if (url.pathname === '/api/daily-summary') {
      await route.fulfill({ json: { ok: true, date: url.searchParams.get('day'), summary: 'Suggestion: Tend roots.' } });
    } else {
      await route.continue();
    }
  });
  await page.goto('/');
  await expect(page.getByText('Set latitude, longitude, and timezone to load the calendar.')).toBeVisible();
  await page.getByRole('button', { name: 'Open Settings' }).click();
  await page.getByRole('tab', { name: 'Location' }).click();
  const latitude = page.getByLabel('Latitude');
  await expect(latitude).toHaveValue('');
  ready = true;
  await page.clock.runFor(60_000);
  await expect(latitude).toHaveValue('39.73920');
  await expect(page.getByLabel('Longitude')).toHaveValue('-104.99030');
  await expect(page.getByLabel('Timezone', { exact: true })).toHaveValue('America/Denver');
  await expect(page.locator('#dailySummary')).toContainText('Tend roots.');
  const fields = page.locator('#configForm .location-grid input');
  for (const width of [1280, 320]) {
    await page.setViewportSize({ width, height: 844 });
    const [timezone, lat, lon] = await fields.evaluateAll((inputs) => inputs.map((input) => {
      const { x, y, height } = input.getBoundingClientRect();
      return { name: input.getAttribute('name'), x, y, height };
    }));
    expect([timezone.name, lat.name, lon.name]).toEqual(['timezone_name', 'latitude', 'longitude']);
    expect([timezone.height, lat.height, lon.height]).toEqual([24, 24, 24]);
    if (width === 1280) {
      expect(timezone.y).toBe(lat.y);
      expect(lat.y).toBe(lon.y);
      expect(timezone.x).toBeLessThan(lat.x);
      expect(lat.x).toBeLessThan(lon.x);
    } else {
      expect(timezone.y).toBeLessThan(lat.y);
      expect(lat.y).toBeLessThan(lon.y);
    }
  }
  await latitude.fill('0');
  const requestsBeforeRefresh = calendarRequests;
  await page.clock.runFor(60_000);
  await expect.poll(() => calendarRequests).toBeGreaterThan(requestsBeforeRefresh);
  await expect(latitude).toHaveValue('0');
});

test('Selected Day sun information follows selection, caches, and handles unavailable events', async ({ page }, testInfo) => {
  let releaseOldRequest;
  const oldRequest = new Promise((resolve) => { releaseOldRequest = resolve; });
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/calendar') {
      await route.fulfill({ json: successfulMonth() });
    } else if (url.pathname === '/api/calendar-range') {
      await route.fulfill({ json: { ok: true, months: [] } });
    } else if (url.pathname === '/api/daily-summary') {
      const day = url.searchParams.get('day');
      if (day === '2026-09-19') await oldRequest;
      if (day === '2026-09-18') {
        await route.abort();
        return;
      }
      const sun = day === '2026-09-17'
        ? { sunrise: '', sunset: '', daylight_minutes: null }
        : day === '2026-09-15'
          ? { sunrise: '07:24', sunset: '18:29', daylight_minutes: 664 }
          : { sunrise: '07:25', sunset: '18:27', daylight_minutes: 662 };
      await route.fulfill({ json: { ok: true, date: day, summary: 'Suggestion: tend roots.', sun } });
    } else {
      await route.continue();
    }
  });
  await page.goto('/');
  const select = async (day) => page.locator(`#calendar [data-date="2026-09-${day}"]`).click();
  await select('15');
  await expect(page.locator('#selectedSunrise')).toHaveText('7:24 AM');
  await expect(page.locator('#selectedSunset')).toHaveText('6:29 PM');
  await expect(page.locator('#selectedDaylight')).toHaveText('11 Hrs 4 Mins');
  for (const width of [1440, 1280, 981, 700, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const header = page.locator('.inspector-head');
    expect(await header.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy();
    const dateBox = await page.locator('#selectedDate').boundingBox();
    const sunBox = await page.locator('.selected-sun').boundingBox();
    if (width <= 700) expect(sunBox.y).toBeGreaterThanOrEqual(dateBox.y + dateBox.height);
    if (width === 1440) expect(sunBox.x).toBeGreaterThan(dateBox.x + dateBox.width);
    await header.screenshot({ path: testInfo.outputPath(`selected-day-${width}.png`) });
  }
  await select('16');
  await expect(page.locator('#selectedDaylight')).toHaveText('11 Hrs 2 Mins');
  await select('15');
  await expect(page.locator('#selectedSunrise')).toHaveText('7:24 AM');
  await select('17');
  await expect(page.locator('#selectedDaylight')).toHaveText('--');
  await expect(page.locator('#selectedSunrise')).toHaveText('--');
  await select('18');
  await expect(page.locator('#selectedSunset')).toHaveText('--');
  await select('19');
  await select('15');
  const lateResponse = page.waitForResponse((response) => response.url().includes('/api/daily-summary?day=2026-09-19'));
  releaseOldRequest();
  await (await lateResponse).finished();
  await expect(page.locator('#selectedSunrise')).toHaveText('7:24 AM');
});

for (const scenario of [
  { name: 'midnight', before: '2026-10-24', after: '2026-10-25', resume: false },
  { name: 'year boundary', before: '2026-12-31', after: '2027-01-01', resume: false },
  { name: 'return after sleep', before: '2026-10-24', after: '2026-11-02', resume: true },
]) {
  test(`Selected Day follows today at ${scenario.name} in the configured timezone`, async ({ page }) => {
    // The browser is in UTC; the calendar reaches midnight six hours later.
    await page.clock.install({ time: new Date(`${scenario.before}T23:58:00${scenario.before.startsWith('2026-12') ? '-07:00' : '-06:00'}`) });
    let today = scenario.before;
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === '/api/calendar') {
        const payload = successfulMonth(url.searchParams.get('month') || today.slice(0, 7));
        payload.astro.tz = 'America/Denver';
        payload.calendar.forEach((day) => { day.is_today = day.date === today; });
        await route.fulfill({ json: payload });
      } else if (url.pathname === '/api/calendar-range') {
        await route.fulfill({ json: { ok: true, months: [] } });
      } else if (url.pathname === '/api/daily-summary') {
        const day = url.searchParams.get('day');
        await route.fulfill({ json: {
          ok: true, date: day, summary: `Suggestion: Guidance for ${day}`,
          sun: { sunrise: day === scenario.after ? '07:25' : '07:24', sunset: '18:29', daylight_minutes: 664 },
        } });
      } else {
        await route.continue();
      }
    });
    await page.goto('/');
    const manualDate = `${scenario.before.slice(0, 7)}-10`;
    await page.locator(`#calendar [data-date="${manualDate}"]`).click();
    await expect(page.locator('#dailySummary')).toContainText(manualDate);
    await page.locator('.inspector-section').filter({ hasText: 'Note' }).locator('summary').click();
    await page.locator('#noteInput').fill('Draft for the manually selected day');
    // Routine same-day refresh must retain a manual selection and its active draft.
    await page.clock.runFor(60_000);
    await expect(page.locator('#calendar .selected')).toHaveAttribute('data-date', manualDate);
    await expect(page.locator('#noteInput')).toHaveValue('Draft for the manually selected day');
    today = scenario.after;
    if (scenario.resume) {
      // Browsers suspend timers during sleep; visibility must catch up immediately.
      await page.clock.setSystemTime(new Date(`${scenario.after}T09:00:00-07:00`));
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    } else {
      await page.clock.runFor(60_000);
    }
    await expect(page.locator('#calendar .selected')).toHaveAttribute('data-date', scenario.after);
    await expect(page.locator('#calendar .today')).toHaveAttribute('data-date', scenario.after);
    await expect(page.locator('#lunarCalendarDate')).toHaveAttribute('datetime', scenario.after);
    if (!scenario.resume) await expect(page.locator('#headerDate')).toContainText('* 12:00AM');
    await expect(page.locator('#dailySummary')).toContainText(scenario.after);
    await expect(page.locator('#selectedSunrise')).toHaveText('7:25 AM');
    await expect(page.locator('#noteInput')).toHaveAttribute('data-date', scenario.after);
    await expect(page.locator('#noteInput')).toHaveValue('');
    await expect(page.locator('#monthLabel')).toHaveText(successfulMonth(scenario.after.slice(0, 7)).month_label);
  });
}

test('loads the local app shell and opens Settings without browser errors', async ({ page }, testInfo) => {
  const browserErrors = [];
  page.on('console', (message) => {
    if (message.type() === 'error') browserErrors.push(message.text());
  });
  page.on('pageerror', (error) => browserErrors.push(error.message));

  // The Python test suite covers calendar calculations and API payloads. Keep
  // this host-side browser check deterministic by isolating it from ephemeris
  // downloads while still loading the real FastAPI page, CSS, and JavaScript.
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/calendar') {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ ok: false, reason: 'Playwright smoke fixture', calendar: [], plantings: [] }),
      });
      return;
    }
    if (url.pathname === '/api/calendar-range') {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({ ok: false, reason: 'Playwright smoke fixture', months: [] }),
      });
      return;
    }
    await route.continue();
  });

  const response = await page.goto('/');
  expect(response?.ok()).toBeTruthy();
  await expect(page).toHaveTitle('Ponoma');
  const manifestHref = await page.locator('link[rel="manifest"]').getAttribute('href');
  const manifestResponse = await page.request.get(manifestHref);
  expect(manifestResponse.ok()).toBeTruthy();
  const manifest = await manifestResponse.json();
  expect(manifest.name).toBe('Ponoma');
  expect(manifest.short_name).toBe('Ponoma');
  await expect(page.locator('meta[name="apple-mobile-web-app-title"]')).toHaveAttribute('content', 'Ponoma');
  const iconSize = await page.evaluate(async (src) => {
    const icon = new Image();
    icon.src = src;
    await icon.decode();
    return [icon.naturalWidth, icon.naturalHeight];
  }, manifest.icons[0].src);
  expect(iconSize).toEqual([512, 512]);
  const appleIconHref = await page.locator('link[rel="apple-touch-icon"]').getAttribute('href');
  expect(appleIconHref).toMatch(/^\/apple-touch-icon\.png\?v=v0\./);
  const appleIconSize = await page.evaluate(async (src) => {
    const icon = new Image();
    icon.src = src;
    await icon.decode();
    return [icon.naturalWidth, icon.naturalHeight];
  }, appleIconHref);
  expect(appleIconSize).toEqual([180, 180]);
  const dashboardIcon = page.locator('.hero-calendar-mark');
  await expect(dashboardIcon.locator('img')).toHaveAttribute('src', /bd-calendar-icon-512\.png\?v=/);
  await dashboardIcon.locator('img').evaluate((image) => image.decode());
  const originalBodyClass = await page.locator('body').getAttribute('class');
  for (const theme of ['spring', 'summer', 'autumn', 'winter', 'custom']) {
    await page.locator('body').evaluate((body, theme) => { body.className = `theme-${theme}`; }, theme);
    await expect(dashboardIcon).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    await dashboardIcon.hover();
    await expect(dashboardIcon).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    await page.mouse.down();
    try {
      await expect(dashboardIcon).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
    } finally {
      await page.mouse.move(0, 0);
      await page.mouse.up();
    }
  }
  await page.locator('body').evaluate((body, className) => { body.className = className || ''; }, originalBodyClass);
  await expect(page).toHaveTitle(/Ponoma/);
  await expect(page.getByRole('heading', { name: /Ponoma/ })).toBeVisible();
  const header = page.locator('.standalone-app-header');
  await expect(header.locator('h1')).toHaveText('Ponoma');
  await expect(header.locator('h1 span')).toHaveAttribute(
    'title', 'Pomona was the Roman goddess of fruit trees, orchards, and gardens.',
  );
  await expect(header.getByRole('button', { name: 'Ponoma', exact: true })).toHaveCount(0);
  await expect(page.locator('[data-refresh-dashboard]')).toHaveCount(1);
  await expect(dashboardIcon).toHaveAttribute('data-refresh-dashboard', '');
  await expect(header.locator('#headerLocation')).toHaveCount(0);
  const actions = header.locator('.header-action');
  expect(await actions.evaluateAll((controls) => controls.map((control) => control.getAttribute('aria-label'))))
    .toEqual(['Open Settings', 'Play all enabled announcements', 'View seasonal scenery', 'Open monthly report for printing']);
  expect((await actions.allTextContents()).map((text) => text.trim())).toEqual(['', '', '', '']);
  await expect(header.locator('.settings-trigger')).toHaveAttribute('title', 'Open Settings');
  await expect(header.locator('.scenery-trigger')).toHaveAttribute('title', 'View seasonal scenery');
  await expect(header.locator('#printBtn')).toHaveAttribute('title', 'Open monthly report for printing');
  for (const width of [1280, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    const dateBox = await header.locator('#headerDate').boundingBox();
    const actionBoxes = await Promise.all(
      ['.settings-trigger', '#playAnnouncements', '.scenery-trigger', '#printBtn'].map((selector) => header.locator(selector).boundingBox()),
    );
    for (const [index, box] of actionBoxes.entries()) {
      if (index) expect(box.x).toBeGreaterThan(actionBoxes[index - 1].x + actionBoxes[index - 1].width);
      expect(box.width).toBe(46);
      expect(box.height).toBe(34);
      expect(box.y).toBeGreaterThanOrEqual(dateBox.y + dateBox.height);
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      expect(Math.abs(box.y + box.height / 2 - (actionBoxes[0].y + actionBoxes[0].height / 2))).toBeLessThan(2);
    }
    await header.screenshot({ path: testInfo.outputPath(`header-${width}.png`) });
  }
  await page.getByRole('button', { name: 'Open Settings' }).click();
  const settingsBrand = page.locator('.settings-eyebrow');
  await expect(settingsBrand.locator('.settings-version')).toHaveText(/^v0\./);
  const brandBox = await settingsBrand.locator('span').first().boundingBox();
  const versionBox = await settingsBrand.locator('.settings-version').boundingBox();
  expect(versionBox.x).toBeGreaterThanOrEqual(brandBox.x + brandBox.width);
  await page.locator('.settings-modal-header').screenshot({ path: testInfo.outputPath('settings-header-mobile.png') });
  await page.locator('#settingsDialog [data-close-settings]').click();
  await page.setViewportSize({ width: 1280, height: 844 });
  await expect(page.getByRole('heading', { name: 'Lunar Calendar' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Lunar Calendar view mode' })).toBeVisible();
  await expect(page.locator('#lunarCalendarDate')).toBeVisible();
  await expect(page.getByRole('group', { name: 'Sun / Moon' })).toBeVisible();

  for (const width of [981, 1280, 1440, 320, 390, 700, 980]) {
    await page.setViewportSize({ width, height: 900 });
    const [lunar, positions, calendar, summary] = await Promise.all(
      ['#sunMoonPositionPanel', '#moonPhasePanel', '.calendar-panel', '.day-inspector']
        .map((selector) => page.locator(selector).boundingBox()),
    );
    for (const [upper, lower] of [[lunar, calendar], [positions, summary]]) {
      expect(Math.abs(upper.x - lower.x)).toBeLessThan(1);
      expect(Math.abs(upper.width - lower.width)).toBeLessThan(1);
    }
    if (width <= 980) {
      expect(summary.y).toBeGreaterThanOrEqual(calendar.y + calendar.height);
      const tiles = await Promise.all([
        '.standalone-app-header', '.calendar-panel', '.day-inspector',
        '.moon-attributes-panel', '.planetary-panel', '#sunMoonPositionPanel',
        '#moonPhasePanel', '.range-panel', '.hero-calendar-mark',
      ].map((selector) => page.locator(selector).boundingBox()));
      for (let index = 1; index < tiles.length; index += 1) {
        expect(tiles[index].y).toBeGreaterThanOrEqual(tiles[index - 1].y + tiles[index - 1].height);
      }
    } else {
      expect(summary.x).toBeGreaterThan(calendar.x + calendar.width);
    }
  }
  await page.setViewportSize({ width: 1280, height: 844 });

  await page.getByRole('button', { name: 'Open Settings' }).click();
  await expect(page.getByRole('dialog', { name: 'Settings' })).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Appearance' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('[data-pane="appearance"]')).toBeVisible();
  const dialog = page.getByRole('dialog', { name: 'Settings' });
  const tabs = dialog.getByRole('tab');
  expect(await tabs.allTextContents()).toEqual(['Appearance', 'Data', 'Language & Voice', 'Location']);
  const languageTab = dialog.getByRole('tab', { name: 'Language & Voice' });
  for (const width of [1280, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    expect(await languageTab.evaluate((tab) => {
      const label = document.createRange();
      label.selectNodeContents(tab);
      return label.getClientRects().length === 1 && tab.scrollWidth <= tab.clientWidth;
    })).toBeTruthy();
  }
  await page.setViewportSize({ width: 1280, height: 844 });
  await expect(dialog.locator('footer')).toHaveCount(0);
  await expect(dialog.locator('[data-close-settings]')).toHaveCount(1);
  await expect(dialog).toHaveCSS('border-radius', '18px');
  const logo = dialog.getByRole('img', { name: 'Peace Hill Studios' });
  await expect(logo).toBeVisible();
  expect(await logo.evaluate((image) => image.complete && image.naturalWidth > 0)).toBeTruthy();
  await expect(dialog.locator('#status')).toBeVisible();
  for (const theme of ['spring', 'summer', 'autumn', 'winter']) {
    await page.evaluate((theme) => {
      document.body.className = `theme-${theme}`;
    }, theme);
    const [buttonColor, panelColor] = await page.locator('body').evaluate((body) => {
      const probe = document.createElement('span');
      body.append(probe);
      const colors = ['--theme-button', '--theme-panel-soft'].map((property) => {
        probe.style.backgroundColor = `var(${property})`;
        return getComputedStyle(probe).backgroundColor;
      });
      probe.remove();
      return colors;
    });
    for (const control of await actions.all()) {
      await expect(control).toHaveCSS('background-color', buttonColor);
      await expect(control).toHaveCSS('border-radius', '999px');
    }
    await expect(dialog.locator('.settings-modal-header')).toHaveCSS('background-color', panelColor);
  }
  await page.getByRole('tab', { name: 'Appearance', exact: true }).click();
  const appearancePane = dialog.locator('[data-pane="appearance"]');
  for (const viewport of [{ width: 1280, height: 900 }, { width: 1440, height: 1080 }]) {
    await page.setViewportSize(viewport);
    await expect(appearancePane).toBeVisible();
    expect(await appearancePane.evaluate((pane) => pane.scrollHeight <= pane.clientHeight)).toBeTruthy();
    await expect(dialog.getByRole('button', { name: 'Save Appearance', exact: true })).toBeInViewport();
    const bottomGap = await appearancePane.evaluate((pane) => {
      const actions = pane.querySelector('.settings-pane-actions');
      return pane.getBoundingClientRect().bottom - actions.getBoundingClientRect().bottom;
    });
    expect(bottomGap).toBeGreaterThanOrEqual(20);
    expect(bottomGap).toBeLessThanOrEqual(56);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(logo).toBeInViewport();
  await page.getByRole('tab', { name: 'Appearance', exact: true }).click();
  await expect(dialog.locator('[data-pane="appearance"]')).toBeVisible();
  expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy();
  await page.getByRole('button', { name: 'Close Settings' }).click();
  await expect(page.getByRole('dialog', { name: 'Settings' })).not.toBeVisible();

  for (const selector of ['#printBtn', '.settings-trigger', '.scenery-trigger']) {
    const control = header.locator(selector);
    await control.hover();
    await expect(control).toHaveCSS('background-color', 'rgb(248, 252, 255)');
    await page.mouse.down();
    await expect(control).toHaveCSS('background-color', 'rgb(248, 252, 255)');
    await page.mouse.move(0, 0);
    await page.mouse.up();
  }

  expect(browserErrors).toEqual([]);
});

test('renders a successful month and exercises navigation, notes, plantings, and dashboard refresh', async ({ page }, testInfo) => {
  const noteWrites = [];
  const plantingWrites = [];
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === '/api/calendar') {
      const month = url.searchParams.get('month') || '2026-09';
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(successfulMonth(month)) });
      return;
    }
    if (url.pathname === '/api/calendar-range') {
      const start = url.searchParams.get('start') || '2026-09';
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, months: [successfulMonth(start)] }) });
      return;
    }
    if (url.pathname === '/api/daily-summary') {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, summary: 'Biodynamic Hints\nSuggestion: tend roots.' }) });
      return;
    }
    if (url.pathname === '/api/note' && request.method() === 'POST') {
      noteWrites.push(request.postDataJSON());
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true }) });
      return;
    }
    if (url.pathname === '/api/planting' && request.method() === 'POST') {
      const planting = { id: 'lettuce', ...request.postDataJSON() };
      plantingWrites.push(planting);
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, planting, plantings: [planting] }) });
      return;
    }
    await route.continue();
  });

  await page.goto('/');
  await expect(page.locator('#calendar .bio-day')).toHaveCount(42);
  const month = page.locator('#monthLabel');
  const subtitle = page.getByText('A Maria Thun Biodynamic Calendar', { exact: true });
  await expect(month).toHaveText('September 2026');
  await expect(subtitle).toBeVisible();
  for (const width of [1280, 390, 320]) {
    await page.setViewportSize({ width, height: 1000 });
    const monthBox = await month.boundingBox();
    const subtitleBox = await subtitle.boundingBox();
    expect(subtitleBox.y + subtitleBox.height).toBeLessThanOrEqual(monthBox.y);
    expect(subtitleBox.x).toBeGreaterThanOrEqual(0);
    expect(subtitleBox.x + subtitleBox.width).toBeLessThanOrEqual(width);
    expect(await subtitle.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(Math.ceil(subtitleBox.width));
    expect(await subtitle.evaluate((element) => parseFloat(getComputedStyle(element).fontSize)))
      .toBeLessThan(await month.evaluate((element) => parseFloat(getComputedStyle(element).fontSize)));
    const day = page.locator('#calendar .bio-day').first();
    await expect(day).toHaveCSS('min-height', width === 1280 ? '78px' : '81px');
    const cell = await day.boundingBox();
    const icon = await day.locator('.day-part-icon').boundingBox();
    expect(icon.width).toBeGreaterThanOrEqual(width === 1280 ? 45 : width === 390 ? 30 : 24);
    expect(Math.abs(icon.width - icon.height)).toBeLessThan(1);
    expect(icon.x).toBeGreaterThanOrEqual(cell.x);
    expect(icon.x + icon.width).toBeLessThanOrEqual(cell.x + cell.width);
    expect(icon.y + icon.height).toBeLessThanOrEqual(cell.y + cell.height);
    expect(Math.abs(icon.y + icon.height / 2 - (cell.y + cell.height / 2))).toBeLessThan(1);
    const positionTile = page.locator('#moonPhasePanel');
    const graph = positionTile.locator('#sunGraph');
    await expect(graph).toHaveCSS('height', '152px');
    const tileBox = await positionTile.boundingBox();
    const graphBox = await graph.boundingBox();
    const sunAxis = await positionTile.locator('.sun-position-axis').boundingBox();
    const moonAxis = await positionTile.locator('.moon-position-axis').boundingBox();
    expect(sunAxis.y + sunAxis.height).toBeLessThanOrEqual(graphBox.y);
    expect(moonAxis.y).toBeGreaterThanOrEqual(graphBox.y + graphBox.height);
    expect(moonAxis.y + moonAxis.height).toBeLessThanOrEqual(tileBox.y + tileBox.height);
    expect(await graph.evaluate((canvas) => canvas.height)).toBe(Math.round(graphBox.height * await page.evaluate(() => devicePixelRatio)));
    await positionTile.screenshot({ path: testInfo.outputPath(`sun-moon-positions-${width}.png`) });
    await page.locator('#calendar').screenshot({ path: testInfo.outputPath(`calendar-${width}.png`) });
  }
  await page.setViewportSize({ width: 1280, height: 844 });
  await page.locator('#calendar [data-date="2026-09-15"]').click();
  await expect(page.locator('#dailySummary')).toContainText('tend roots');

  await page.locator('.inspector-section').filter({ hasText: 'Note' }).locator('summary').click();
  await page.locator('#noteInput').fill('Watered the root bed.');
  await page.getByRole('button', { name: 'Save Note' }).click();
  await expect.poll(() => noteWrites.length).toBe(1);
  expect(noteWrites[0]).toEqual({ date: '2026-09-15', note: 'Watered the root bed.' });

  await page.locator('.planting-panel > summary').click();
  await page.locator('#plantingEditor > summary').click();
  await page.locator('#plantingForm [name="name"]').fill('Lettuce');
  await page.locator('#plantingForm [name="start_date"]').fill('2026-09-15');
  await page.getByRole('button', { name: 'Save Planting' }).click();
  await expect.poll(() => plantingWrites.length).toBe(1);
  expect(plantingWrites[0].name).toBe('Lettuce');

  await page.getByRole('button', { name: 'Next month' }).click();
  await expect(page.locator('#monthLabel')).toHaveText('October 2026');

  const refreshIcon = page.getByRole('button', { name: 'Refresh dashboard' });
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await Promise.all([page.waitForEvent('load'), refreshIcon.click()]);
    await expect(page.locator('#monthLabel')).toHaveText('September 2026');
    await expect(page.locator('#calendar .bio-day')).toHaveCount(42);
    await page.getByRole('button', { name: 'Next month' }).click();
    await expect(page.locator('#monthLabel')).toHaveText('October 2026');
  }
  await refreshIcon.focus();
  await Promise.all([page.waitForEvent('load'), page.keyboard.press('Space')]);
  await expect(page.locator('#monthLabel')).toHaveText('September 2026');
});

test('localizes live calendar text and saves language in Language & Voice', async ({ browser, baseURL }) => {
  const french = await browser.newContext({ locale: 'fr-FR', timezoneId: 'UTC' });
  const spanish = await browser.newContext({ locale: 'es-MX', timezoneId: 'UTC' });
  const arabic = await browser.newContext({ locale: 'ar-EG', timezoneId: 'UTC' });
  for (const context of [french, arabic]) await context.addInitScript(() => { window.print = () => {}; });
  const frPage = await french.newPage();
  const esPage = await spanish.newPage();
  const arPage = await arabic.newPage();
  const url = baseURL || 'http://127.0.0.1:8766';
  const initialPage = await french.request.get(url);
  const initialMode = (await initialPage.text()).match(/data-language-mode="(system|english)"/)?.[1] || 'system';
  const setLanguageMode = (mode) => french.request.post(url + '/api/language', { data: { language_mode: mode } });
  try {
    if (initialMode === 'english') await setLanguageMode('system');
    for (const page of [frPage, esPage, arPage]) {
      await page.route('**/api/calendar', (route) => route.fulfill({ json: successfulMonth() }));
      await page.route('**/api/calendar-range?**', (route) => route.fulfill({ json: { ok: true, months: [] } }));
      await page.route('**/api/daily-summary?**', (route) => route.fulfill({ json: {
        ok: true,
        summary: 'Biodynamic Hints\nSuggestion: prioritize actual plant health, irrigation status, weather, and disease pressure over calendar timing.',
        summary_sections: [[
          'Biodynamic Hints',
          'Suggestion: prioritize actual plant health, irrigation status, weather, and disease pressure over calendar timing.',
          {
            text: 'Plant Plan: {plant} reaches its expected harvest date on the selected day. {alignment}',
            values: { plant: 'My Brandywine', alignment: {
              text: 'Use the configured crop timing as the practical anchor.', values: {},
            } },
          },
        ]],
        sun: { sunrise: '07:24', sunset: '18:29', daylight_minutes: 664 },
      } }));
    }

    await Promise.all([frPage.goto(url), esPage.goto(url), arPage.goto(url)]);
    await expect(frPage.locator('html')).toHaveAttribute('lang', 'fr-CA');
    await expect(esPage.locator('html')).toHaveAttribute('lang', 'es-419');
    await expect(frPage.locator('#monthLabel')).toHaveText('septembre 2026');
    await expect(esPage.locator('#monthLabel')).toHaveText('septiembre de 2026');
    await expect(frPage.locator('#selectedSunrise')).toHaveText('7:24');
    await expect(frPage.locator('#selectedSunset')).toHaveText('18:29');
    await expect(frPage.locator('#dailySummary')).toContainText('Donnez la priorité');
    await expect(frPage.locator('#dailySummary')).toContainText('My Brandywine');

    const [report] = await Promise.all([
      frPage.waitForEvent('popup'),
      frPage.getByRole('link', { name: 'Ouvrir le rapport mensuel pour l’imprimer' }).click(),
    ]);
    await expect(report.locator('html')).toHaveAttribute('lang', 'fr-CA');
    await expect(report.getByRole('heading', { name: 'Calendrier biodynamique — septembre 2026' })).toBeVisible();
    await expect(report.getByRole('button', { name: 'Imprimer le rapport' })).toBeVisible();
    await report.close();

    await expect(arPage.locator('html')).toHaveAttribute('lang', 'ar');
    await expect(arPage.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(arPage.locator('#monthLabel')).toContainText('سبتمبر');
    await expect(arPage.locator('#selectedSunrise')).toContainText('٧:٢٤');
    await expect(arPage.locator('.lunar-event-timeline')).toHaveCSS('direction', 'ltr');
    const [arabicReport] = await Promise.all([
      arPage.waitForEvent('popup'),
      arPage.locator('#printBtn').click(),
    ]);
    await expect(arabicReport.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(arabicReport.getByRole('heading', { name: /التقويم البيوديناميكي لشهر سبتمبر/ })).toBeVisible();
    await arabicReport.close();
    await arPage.setViewportSize({ width: 320, height: 900 });
    expect(await arPage.locator('html').evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy();
    await arPage.locator('.settings-trigger').click();
    expect(await arPage.getByRole('tab').allTextContents()).toEqual(['البيانات', 'اللغة والصوت', 'المظهر', 'الموقع']);
    await expect(arPage.getByRole('tab', { name: 'البيانات' })).toHaveAttribute('aria-selected', 'true');
    await expect(arPage.locator('[data-pane="data"]')).toBeVisible();
    await arPage.getByRole('tab', { name: 'اللغة والصوت' }).click();
    const arabicPane = arPage.locator('[data-pane="language-voice"]');
    await arabicPane.getByRole('button', { name: 'إضافة إعلان صوتي' }).click();
    await expect(arabicPane.getByLabel('الاسم', { exact: true })).toBeVisible();
    expect(await arabicPane.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy();

    for (const width of [1440, 390, 320]) {
      await frPage.setViewportSize({ width, height: 900 });
      await expect(frPage.locator('.day-inspector')).toBeVisible();
      expect(await frPage.locator('.inspector-head').evaluate((header) => (
        header.scrollWidth <= header.clientWidth
      ))).toBeTruthy();
    }
    await frPage.getByRole('button', { name: 'Ouvrir les paramètres' }).click();
    await frPage.getByRole('tab', { name: 'Langue et voix' }).click();
    const languagePane = frPage.locator('[data-pane="language-voice"]');
    const language = languagePane.getByLabel('Langue et région');
    await expect(language).toHaveValue('system');
    expect(await languagePane.evaluate((pane) => pane.scrollWidth <= pane.clientWidth)).toBeTruthy();
    await language.selectOption('english');
    await languagePane.getByRole('button', { name: 'Enregistrer la langue et la voix' }).click();
    await expect(frPage.locator('html')).toHaveAttribute('lang', 'en-US');
    await expect(frPage.locator('#selectedSunrise')).toHaveText('7:24 AM');
    await esPage.reload();
    await expect(esPage.locator('html')).toHaveAttribute('lang', 'en-US');
  } finally {
    await setLanguageMode(initialMode);
    await Promise.all([french.close(), spanish.close(), arabic.close()]);
  }
});

test('creates and edits announcements in Language & Voice on mobile', async ({ page }) => {
  let rules = [];
  let playRequests = 0;
  const selectedDates = [];
  await page.route('**/api/announcements/play', async (route) => {
    expect(route.request().method()).toBe('POST');
    playRequests += 1;
    await route.fulfill({ status: 202, json: { queued: 1 } });
  });
  await page.route('**/api/announcements/selected-date', async (route) => {
    selectedDates.push(route.request().postDataJSON().day);
    await route.fulfill({ status: 202, json: { queued: 1 } });
  });
  await page.route('**/api/language', async (route) => {
    await route.fulfill({ json: { ok: true, ...route.request().postDataJSON() } });
  });
  await page.route('**/api/calendar**', (route) => route.fulfill({ json: successfulMonth() }));
  await page.route('**/api/calendar-range?**', (route) => route.fulfill({
    json: { ok: true, months: [successfulMonth(), successfulMonth('2026-10')] },
  }));
  await page.route('**/api/announcements', async (route) => {
    const { announcements, selected_date_enabled } = route.request().postDataJSON();
    rules = announcements.map((rule, index) => ({ id: String(index), ...rule }));
    await route.fulfill({ json: { ok: true, announcements: rules, selected_date_enabled } });
  });
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto('/');
  const megaphone = page.locator('#playAnnouncements');
  await expect(megaphone).toBeDisabled();
  await expect(megaphone).toHaveAttribute('title', 'No enabled announcements.');
  await megaphone.evaluate((button) => button.click());
  expect(playRequests).toBe(0);
  await page.getByRole('button', { name: 'Open Settings' }).click();
  await expect(page.locator('[data-pane="location"]').getByLabel('Language & Region')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Language & Voice' }).click();
  const pane = page.locator('[data-pane="language-voice"]');
  const language = await pane.getByRole('combobox', { name: 'Language & Region' }).boundingBox();
  const voice = await pane.getByRole('combobox', { name: 'Voice', exact: true }).boundingBox();
  expect(language.y).toBe(voice.y);
  expect(language.x + language.width).toBeLessThan(voice.x);
  await pane.getByRole('button', { name: 'Add Announcement' }).click();
  const first = pane.locator('#announcementList .announcement-card').first();
  const firstEnabled = first.getByLabel('Enabled');
  const save = pane.getByRole('button', { name: 'Save Announcements' });
  const permanent = pane.getByRole('region', { name: 'Announce Selected Date' });
  const dateEnabled = permanent.getByRole('checkbox');
  await expect(dateEnabled).not.toBeChecked();
  await expect(permanent.getByRole('button', { name: 'Remove Announcement' })).toHaveCount(0);
  await expect(firstEnabled).not.toBeChecked();
  await first.getByLabel('Name').fill('Morning moon');
  const schedule = first.getByLabel('Schedule');
  const clockTime = first.getByLabel('Time', { exact: true });
  await expect(schedule).toHaveValue('time');
  await clockTime.fill('06:45');
  await page.setViewportSize({ width: 1280, height: 800 });
  const [nameLabel, scheduleLabel, timeLabel] = await first.locator('.announcement-schedule-grid > label').evaluateAll(
    (labels) => labels.map((label) => ({ x: label.offsetLeft, y: label.offsetTop })),
  );
  expect(nameLabel.y).toBe(scheduleLabel.y);
  expect(scheduleLabel.y).toBe(timeLabel.y);
  expect(nameLabel.x).toBeLessThan(scheduleLabel.x);
  expect(scheduleLabel.x).toBeLessThan(timeLabel.x);
  const [nameHeight, scheduleHeight, timeHeight] = await first.locator('.announcement-schedule-grid :is(input, select)').evaluateAll(
    (controls) => controls.map((control) => control.getBoundingClientRect().height),
  );
  expect(nameHeight).toBe(24);
  expect(scheduleHeight).toBe(24);
  expect(timeHeight).toBe(24);
  await page.setViewportSize({ width: 320, height: 800 });
  await schedule.selectOption('sunrise');
  await expect(clockTime).toBeHidden();
  await expect(first.locator('.announcement-toggle')).toContainText('Sunrise');
  await schedule.selectOption('time');
  await expect(clockTime).toHaveValue('06:45');
  await first.getByLabel('Sunday').uncheck();
  await first.getByLabel('Moon Phase', { exact: true }).check();
  await expect(first.getByLabel('Plantings')).toHaveCount(0);
  await expect(first.getByLabel('Notes')).toHaveCount(0);
  expect(await pane.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy();
  await firstEnabled.check();
  await expect(megaphone).toBeDisabled();
  await save.click();
  await expect(page.locator('#status')).toHaveText('Announcements saved.');
  await expect(megaphone).toBeEnabled();
  await expect(firstEnabled).toBeChecked();
  expect(rules).toHaveLength(1);
  expect(rules[0]).toMatchObject({
    enabled: true, schedule: 'time', time: '06:45', weekdays: [0, 1, 2, 3, 4, 5], actions: ['moon_phase'],
  });
  await page.getByRole('button', { name: 'Close Settings' }).click();
  const played = page.waitForResponse((response) => response.url().endsWith('/api/announcements/play'));
  await megaphone.click();
  expect((await played).status()).toBe(202);
  await expect(megaphone).toBeEnabled();
  await expect(megaphone).toHaveAttribute('title', 'Play all enabled announcements');
  await expect(page.locator('.header-actions').getByRole('status')).toHaveCount(0);
  expect(playRequests).toBe(1);
  await page.getByRole('button', { name: 'Open Settings' }).click();
  await page.getByRole('tab', { name: 'Language & Voice' }).click();
  await firstEnabled.uncheck();
  await pane.getByRole('button', { name: 'Add Announcement' }).click();
  const second = pane.locator('#announcementList .announcement-card').nth(1);
  await second.getByLabel('Name').fill('Daily summary');
  await second.getByLabel('Schedule').selectOption('sunset');
  await expect(second.getByLabel('Time', { exact: true })).toBeHidden();
  await second.getByLabel('Summary', { exact: true }).check();
  await expect(second.getByLabel('Enabled')).not.toBeChecked();
  await save.click();
  await expect(megaphone).toBeDisabled();
  expect(rules).toMatchObject([
    { enabled: false, name: 'Morning moon', schedule: 'time' },
    { enabled: false, name: 'Daily summary', schedule: 'sunset' },
  ]);
  await second.getByRole('button', { name: 'Remove Announcement' }).click();
  await save.click();
  await expect.poll(() => rules).toMatchObject([{ id: '0', enabled: false, name: 'Morning moon' }]);

  await pane.getByRole('combobox', { name: 'Voice', exact: true }).selectOption('female');
  await pane.getByRole('button', { name: 'Save Language & Voice' }).click();
  await expect(page.locator('#status')).toHaveText('Language and voice saved.');
  expect(selectedDates).toEqual([]);
  await dateEnabled.check();
  await save.click();
  await expect(page.locator('#status')).toHaveText('Announcements saved.');
  await page.getByRole('button', { name: 'Close Settings' }).click();
  await page.locator('#calendar [data-date="2026-09-17"]').click();
  await expect.poll(() => selectedDates).toEqual(['2026-09-17']);
  await page.locator('#calendar [data-date="2026-09-17"]').click();
  await page.locator('#calendar [data-date="2026-09-19"]').press('Enter');
  await expect.poll(() => selectedDates).toEqual(['2026-09-17', '2026-09-19']);
  await page.getByText('Twelve-Month Overview', { exact: true }).click();
  await page.locator('#rangeCalendar [data-date="2026-10-10"]').click();
  await expect(page.locator('#calendar [data-date="2026-10-10"]')).toHaveClass(/\bselected\b/);
  await expect.poll(() => selectedDates).toEqual(['2026-09-17', '2026-09-19', '2026-10-10']);

  await page.getByRole('button', { name: 'Open Settings' }).click();
  await page.getByRole('tab', { name: 'Language & Voice' }).click();
  await dateEnabled.uncheck();
  await save.click();
  await expect(save).toBeEnabled();
  await page.getByRole('button', { name: 'Close Settings' }).click();
  await page.locator('#calendar [data-date="2026-10-11"]').click();
  expect(selectedDates).toEqual(['2026-09-17', '2026-09-19', '2026-10-10']);
});

test('configures calendar archives in a responsive Data pane', async ({ page }) => {
  let settings = { auto_archive: false, destination: 'local', synced_folder: '', sftp_url: '' };
  const filename = 'Biodynamic-Calendar-Backup-2026-12-05.json';
  const contents = { daily: [], weekly: [], sftp_available: true, upload_failed: false };
  await page.route('**/api/calendar**', (route) => route.fulfill({ json: successfulMonth() }));
  await page.route('**/api/archives', (route) => route.fulfill({ json: { settings, ...contents } }));
  await page.route('**/api/archives/settings', (route) => {
    settings = route.request().postDataJSON();
    return route.fulfill({ json: { settings, ...contents } });
  });
  await page.route('**/api/archives/backup', (route) => {
    contents.daily = [filename];
    return route.fulfill({ json: { settings, ...contents } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Open Settings' }).click();
  await page.getByRole('tab', { name: 'Data' }).click();
  const form = page.locator('#archiveForm');
  const grid = form.locator('.data-columns');
  const autoArchive = form.getByRole('checkbox', { name: 'Auto-Archive' });
  await expect(autoArchive).toBeEnabled();
  await expect(autoArchive).not.toBeChecked();
  expect(await grid.evaluate((el) => getComputedStyle(el).gridTemplateColumns.split(' ').length)).toBe(2);
  await autoArchive.check();
  const destination = form.getByRole('combobox', { name: 'Destination' });
  await expect(destination).toHaveValue('local');
  await destination.selectOption('sftp');
  await form.getByLabel('SFTP server and directory').fill('sftp://garden@backup.example/calendar');
  await form.getByRole('button', { name: 'Save Data Settings' }).click();
  await expect(page.locator('#status')).toHaveText('Data settings saved.');
  expect(settings).toEqual({
    auto_archive: true, destination: 'sftp', synced_folder: '', sftp_url: 'sftp://garden@backup.example/calendar',
  });
  await destination.selectOption('folder');
  const folder = form.getByLabel('Folder path on the calendar computer');
  await expect(folder).toBeVisible();
  await expect(form.getByRole('button', { name: 'Choose Folder' })).toBeHidden();
  await folder.fill('/calendar-host/manual folder');
  await page.evaluate(() => {
    Object.defineProperty(window, 'pywebview', {
      value: { api: { choose_archive_folder: async () => '/calendar-host/Cloud Drive/Backups' } },
    });
    window.dispatchEvent(new Event('pywebviewready'));
  });
  await form.getByRole('button', { name: 'Choose Folder' }).click();
  await expect(folder).toHaveValue('/calendar-host/Cloud Drive/Backups');
  const weeklyName = 'Biodynamic-Calendar-Archive-2026-11-23-to-2026-11-29.zip';
  contents.weekly = [{ name: weeklyName, copied: true }];
  await form.getByRole('button', { name: 'Save Data Settings' }).click();
  await expect(form.getByText('Copied to folder')).toBeVisible();
  expect(settings).toEqual({
    auto_archive: true, destination: 'folder', synced_folder: '/calendar-host/Cloud Drive/Backups',
    sftp_url: 'sftp://garden@backup.example/calendar',
  });
  await form.getByRole('button', { name: 'Back Up Now' }).click();
  await expect(form.getByRole('link', { name: filename })).toHaveAttribute('href', `/api/archives/files/${filename}`);
  await page.setViewportSize({ width: 320, height: 850 });
  expect(await grid.evaluate((el) => getComputedStyle(el).gridTemplateColumns.split(' ').length)).toBe(1);
  expect(await form.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBeTruthy();
});

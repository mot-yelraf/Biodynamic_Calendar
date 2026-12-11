<p align="center">
  <img src="screenshots/user-guide/dashboard-overview.jpg" alt="Ponoma dashboard with selected-day sunrise, sunset, and daylight duration" width="1200">
</p>

# Ponoma User Guide

Ponoma is a local-first planning dashboard that combines a Maria Thun-style biodynamic calendar, observer-local Sun and Moon information, planetary context, planting records, daily notes, and printable monthly reports.

This guide is for day-to-day users. You do not need to understand Python, FastAPI, Skyfield, or Astral to use the dashboard.

The dashboard overview shows December 11, 2026, using the example location (32.790, -108.275) and automatic seasonal appearance. The Settings screenshots use the same location. Other screenshots from September 2026 show earlier layouts. Your dates, coordinates, astronomical events, season, plantings, and guidance will differ.

> Biodynamic indications are planning aids, not guarantees. Plant health, weather, soil conditions, irrigation, disease pressure, and local growing advice should take priority.

## Open Ponoma

Start Ponoma with the launcher created by the installer. The desktop launcher opens the app in its own resizable window. You can also use a browser:

- On the computer running Ponoma: `http://127.0.0.1:8765`
- From another device on the same trusted network: `http://<calendar-computer-LAN-IP>:8765`

The usual installed launchers are:

- macOS: `~/Applications/Ponoma.app` (double-click in Finder or add to the Dock)
- Linux: Ponoma in the application menu
- Windows: Ponoma on the Desktop or in the Start menu
- macOS or Linux: `~/Ponoma/run_bd_calendar_gui.sh`
- Windows: `C:\Users\<name>\Ponoma\run_bd_calendar_gui.cmd`

The browser tab is titled **Ponoma**. The header shows **Ponoma**, the local date and time, then a row with a settings gear, megaphone, scenery image, and printer, in that order. Open **Settings** to see the application version beside the Ponoma name and the active coordinates under **Location**. The displayed time and all calendar boundaries use the configured timezone, which may differ from the timezone of the device viewing the page.

## Quickstart

1. Open **Settings**.
2. In **Location**, verify the latitude, longitude, and timezone filled in by automatic detection. To choose a different location or enter values when detection is unavailable, edit the fields and select **Save Location**.
3. Confirm the saved location in Settings, then close it and check the displayed date and current month.
4. Select a calendar day to see its biodynamic summary, time segments, and daily guidance.
5. Expand **Plantings** to add a crop plan, or expand **Note** to record observations for that day.

The first calculation can take longer if the Skyfield ephemeris has not yet been cached. Initial setup and the first ephemeris download require internet access; routine calculations are local after the required data is present.

## Dashboard Overview

The desktop dashboard has an astronomy area across the top, the month calendar below it, and a selected-day inspector on the right. Narrow screens stack these areas vertically without removing any functions.

### Header Controls

The header shows the current date and time at the configured location, for example `Friday, December 11, 2026 * 09:05AM`.

Each header icon sits in a separate oval colored by the active theme. Hover over an icon to see what it does.

- <img src="screenshots/user-guide/icons/settings.svg" alt="" width="18" height="18"> The **settings gear** opens the first Settings section in alphabetical order. In English, the order is Appearance, Data, Language & Voice, and Location.
- <img src="screenshots/user-guide/icons/megaphone.svg" alt="" width="18" height="18"> The **megaphone** plays all enabled announcements through the calendar host.
- <img src="screenshots/user-guide/icons/scenery.svg" alt="" width="18" height="18"> The **scenery image** displays the current seasonal valley background.
- <img src="screenshots/user-guide/icons/printer.svg" alt="" width="18" height="18"> The **printer** opens a print-friendly report for the displayed month.

### Moon Now and Lunar Cycle

The wide **Lunar Calendar** panel shows the current phase in the center, the four previous phase milestones to its left, and the four upcoming phase milestones to its right. Each milestone includes its observer-local date, and full moons use their traditional monthly name. The center summary includes illuminated percentage, lunar day, observer-local orientation, and Moon altitude.

The date is centered at the top, with the **Local** and **Ref** controls on the right. The two timelines along the bottom cover that local date from 12:00AM to 12:00AM. Each event is placed at its local time on the shared scale.

- **Local** draws the Moon as oriented for the configured observer, including bright-limb direction and surface rotation. An altitude below zero means the Moon is below that observer's horizon.
- **Ref** changes the disks to a conventional phase-diagram orientation. It does not change any calendar calculation.

Moonrise or Moonset may be unavailable on a particular local date at high latitudes. A dash means no usable value was calculated for that item.

Select the lunar-cycle panel to open the 29-day Sun/Moon graphic.

### Sun/Moon Positions

The **Sun/Moon Positions** panel plots approximate altitude from midnight to midnight on the local date shown in its title. Yellow represents the Sun and blue represents the Moon. Labels mark sunrise, solar noon, sunset, Moonrise, and Moonset when those events occur that day.

The curve is a day overview, not a compass bearing. Select the panel to open the same 29-day position and phase view available from the Moon panel.

### Moon Attributes

The Moon Attributes and Planetary Aspects titles include the local date of the readings.

The **Moon Attributes** panel provides additional planning context:

- **Moon Direction Window** shows whether the Moon is currently ascending or descending and the time span of that window.
- **Moon Distance / Declination** shows the current Earth-Moon distance, whether the Moon is approaching or receding, declination, and nearby apogee/perigee events.
- **Eclipses** lists upcoming lunar eclipse information when available.

Ascending and descending Moon describe the Moon's changing declination, not waxing and waning. They are separate cycles.

### Planetary Aspects

The **Planetary Aspects** panel lists major aspects currently within the dashboard's displayed orb and the zodiac positions of Mercury, Venus, Mars, Jupiter, and Saturn. An orb is the angular distance from an exact aspect. If no qualifying aspect is present, the panel says so.

Planetary information is contextual. It does not replace the Moon-sign, plant-part, or off-period indications in the month calendar.

## Month Calendar

The monthly calendar shows “A Maria Thun Biodynamic Calendar” above the month name, with previous and next arrows on either side. The summary beneath the month name shows the Moon sign, element, plant part, and active time window at the moment represented by the current payload.

Each day cell uses color and an icon to show its dominant plant-part emphasis:

- **Root**: Earth signs; root and below-ground development.
- **Leaf**: Water signs; leaf and vegetative development.
- **Flower**: Air signs; flowers and blooming plants.
- **Fruit**: Fire signs; fruits, seeds, and fruiting crops.
- **Rest**: a node or perigee off-period dominates the day or segment.
- **Transition**: more than one influence occurs during the local day; the cell is divided by time.

The dominant label is only a summary. Select the day and read its time segments before scheduling work, especially when a cell contains multiple colors.

Additional marks identify saved information:

- A note marker means the day has a saved note.
- Planting start and harvest outlines mark dates from saved planting plans.
- The currently selected date has a stronger selection outline.
- Days outside the displayed month are muted but remain selectable.

Use the previous and next arrows to move one month at a time. Selecting an adjacent-month day or a day in the twelve-month overview moves the main calendar to that month and selects the date.

## Selected Day Inspector

![Selected-day summary, plantings, and note](screenshots/user-guide/day-details.jpg)

The inspector updates whenever you select a day. Its header shows sunrise, sunset, and hours of daylight for that date at your configured location, using the location's time zone. Unavailable sun events (such as during polar day or night) appear as `--`.

At midnight in the configured timezone, the next automatic refresh (within one minute while the page is active) returns the calendar and Selected Day to today, even after a manual selection. The summary, sun information, plantings, and note update for the new date. If the page was left in the background or the device was asleep, it checks for a new day when you return.

### Summary

The top facts show the dominant zodiac Moon, element and plant part, ascending or descending Moon direction, flags, and lunar events. The segment list gives exact local start and end times for each Moon-sign or off-period segment.

Daily guidance is grouped into:

- **Cautions** show the local times of traditional node and perigee Rest periods.
- **Recommended activities** pairs practical checks with the day's calendar focus. When the focus changes, the summary lists the local time window for each activity.
- **Plant guidance** lists scheduled sowing, transplanting, and expected harvest dates alongside matching calendar windows. Check crop readiness and growing conditions before acting on a schedule.
- **Astral details**: expandable technical detail behind the summary.

Guidance is generated from the selected date and your saved plantings. It can change when a planting is added, edited, or deleted.

### Plantings

Expand **Plantings** to see crops active on the selected date and all saved planting plans. A planting is active from its start date through its expected harvest date; when no harvest date is set, it remains relevant after its start.

- **Edit** loads that planting into the editor.
- **Delete** removes it immediately from the saved list.
- **Add planting** opens a blank editor.

![Planting editor](screenshots/user-guide/planting-editor.jpg)

The planting fields are:

- **Plant**: required crop name.
- **Variety**: cultivar or variety name.
- **Focus**: Root, Leaf, Flower, Fruit, or Auto. Auto allows the app to infer a focus from the other crop information when possible.
- **Start**: Seed or Transplant.
- **Start Date**: required sowing or transplant date.
- **Harvest**: optional expected harvest date.
- **Days to Maturity**: optional value from 1 to 730 days.
- **Location**: bed, row, container, greenhouse, or other garden location.
- **Plant Type**: a descriptive category such as root vegetable or fruiting vegetable.
- **Attributes**: spacing, succession, hardening, trellis, harvest-window, or other planning details.

Select **Save Planting** to add or update the record. Select **Clear** to close the editor and discard the form's current contents. Calendar markers and daily guidance refresh after a successful save or delete.

### Notes

Expand **Note**, enter an observation or plan for the selected date, and select **Save Note**. Saving an empty note removes the note for that date. Notes are plain text and belong to one calendar date.

## Twelve-Month Overview

![Twelve-month planning overview](screenshots/user-guide/twelve-month-overview.jpg)

Expand **Twelve-Month Overview** beneath the main calendar to see the twelve months following the displayed month. The compact calendars use the same plant-part colors, transition bands, planting start markers, and harvest markers as the main calendar.

Select any mini-calendar date to make its month active in the main calendar and open that date in the inspector. The overview is intended for long-range scanning; use the main calendar and inspector for exact time segments and guidance.

The range is cached locally for faster repeat use. Changing location clears incompatible calendar cache entries, and adding or changing a planting refreshes its planning markers.

## 29-Day Sun/Moon Dialog

![Twenty-nine-day Sun, Moon, and lunar-phase graphic](screenshots/user-guide/sun-moon-29-day.jpg)

Select either the **Lunar Calendar** panel (containing **Moon Now · Live**) or **Sun/Moon Positions** to open the **29 Day Sun/Moon Position/Phase** overlay.

- Yellow and blue curves show the daily Sun and Moon altitude cycles.
- The light and dark halves of the chart separate positions above and below the horizon.
- The lower row shows the Moon phase for each date.
- The date range appears in the upper-right corner.

Close the overlay by selecting the graphic or its surrounding shaded area, or press Escape. The overlay does not change the selected calendar day.

## Settings

Select **Settings** in the header. Each pane saves independently. A save in one pane does not submit unsaved edits in another pane. Settings buttons have rounded corners. The dialog fits the built-in theme choices and action buttons with a small bottom margin on larger screens; smaller screens and added custom themes can still scroll. The rounded dialog header follows the selected appearance palette, and the menu pane shows save feedback above the Peace Hill Studios graphic. Close the dialog with the top-right X, Escape, or the shaded area outside the dialog.

### Location

![Location settings](screenshots/user-guide/settings-location.jpg)

- **Latitude** accepts -90 through 90.
- **Longitude** accepts -180 through 180.
- **Timezone** must be a valid IANA timezone such as `America/Denver`, `Europe/London`, or `Australia/Sydney`.
- **Detect Location** discards manual location values after successful detection, fills the form, saves the detected location, and reloads the calendar.
- **Save Location** validates and saves the values currently in the form.

Latitude, longitude, and timezone must describe the same place. An incorrect timezone can shift day boundaries, event times, month selection, and the meaning of "today" even when the coordinates are correct.

At startup, the server uses IP geolocation when there is no manually saved location. If detection succeeds after the page opens, Settings fills in the fields automatically while preserving any edits in progress. IP-based results are approximate. A manually saved location takes precedence on future starts.

### Language & Voice

![Language and Voice settings with language, voice, and announcement controls](screenshots/user-guide/settings-language-voice.jpg)

In **Settings → Language & Voice**, choose **System** or **English (US)**, then select **Save Language & Voice**. System is the default and follows the viewing browser or desktop webview. English (US) uses US English and US date, time, and number formats. The saved mode applies to the installation. In System mode, two viewers can see different languages at the same time.

Ponoma includes US English, Modern Standard Arabic, Brazilian Portuguese, Canadian French, Dutch, German, Hindi, Italian, Japanese, Latin American Spanish, Polish, Simplified Chinese, and Ukrainian. Arabic uses a right-to-left interface. For example, a French preference from France uses the French catalog with France’s regional formats. Unsupported language preferences, including Traditional Chinese, use English text. The browser can still apply the requested regional formats.

The dashboard and monthly report use the selected formatting conventions. The configured calendar timezone determines the time of local events. Dates follow the Gregorian calendar, and planting names and notes display as entered.

Choose **Female** or **Male** and select **Test Voice** to hear a sample on the device viewing Settings. Select **Save Language & Voice** to apply the choice. In System mode, scheduled speech uses the browser language of the person who last saved Language & Voice. On macOS, available voices depend on installed system voices for that language. Choose **Off** to pause all scheduled speech.

#### Announcements

1. In **Language & Voice**, select **Add Announcement**.
2. Name the announcement and choose **Time**, **Sunrise**, or **Sunset** under **Schedule**. Enter a clock time if you chose **Time**, then choose the days of the week.
3. Choose what to announce. You can select Moon Attributes, Planetary Aspects, Moon Phase, Moonrise and Moonset, and the day’s Summary. The spoken summary omits saved plantings and notes.
4. New announcements start disabled. Check **Enabled** on an announcement’s title row, then select **Save Announcements** to activate it. Clear **Enabled** to pause it or select **Remove Announcement** to delete it, then save.

Select the dashboard’s **megaphone** to play every enabled announcement immediately in saved order. The megaphone becomes available when at least one enabled announcement is saved. Scheduled announcements use the calendar location’s time zone and the computer running the calendar’s audio output. The calendar server needs to be running at the scheduled time. Its browser window can be closed.

Each enabled rule plays automatically at most once per local calendar date. Restarting the server or changing the rule’s schedule later that day does not repeat it. Sunrise and sunset schedules follow the event at the configured location. If the event does not occur on that day, the announcement is skipped.

**Announce Selected Date** is a permanent option in the Announcements list. Enable it and select **Save Announcements**. With a voice selected, choosing a different date in the monthly calendar or **Twelve-Month Overview** automatically reads that day’s biodynamic guidance through the calendar host, including **Plant guidance** when you have saved plantings. The spoken guidance leaves out the Summary’s **Astral details**.

### Data

![Data settings with archive options and backup controls](screenshots/user-guide/settings-data.jpg)

Open **Settings → Data** and select **Back Up Now** to save a snapshot of today’s Summary and all saved plantings and notes. Each date has one JSON backup, which reflects the most recent saved state for that day. Select a filename to download it.

Turn on **Auto-Archive** and select **Save Data Settings** to capture a daily backup and refresh it when saved data changes. At the end of Sunday in the calendar’s time zone, the app puts the completed Monday–Sunday week’s backups into a dated ZIP. It removes the individual daily files after the ZIP is verified and saved. If the app is stopped at the end of the week, it archives the available backups the next time it runs.

Under **Weekly Archive Destination**, choose **Local only**, **Synced folder**, or **SFTP**. For a synced folder, use **Choose Folder** in the desktop app or enter an absolute folder path on the computer running the calendar. Choose a folder managed by your cloud storage app to let that app upload the copies. If you use SFTP, enter a destination such as `sftp://garden@backup.example/calendar`. Select **Save Data Settings** to apply the choice.

All weekly ZIPs stay available locally. The **Data** pane shows which archives Ponoma has copied to the selected destination. For a synced folder, your cloud storage app shows whether the upload is complete.

### Appearance

![Appearance settings](screenshots/user-guide/settings-appearance.jpg)

Choose one seasonal valley:

- **Automatic** follows the configured location's current calendar season.
- **Spring**, **Summer**, **Autumn**, and **Winter** keep a fixed valley background.

### Custom Themes

![Create Custom Theme dialog](screenshots/user-guide/custom-theme.jpg)

The five shipped appearance choices are read-only. Select **Custom Theme** to add a separate named collection containing one to five images. For each image, choose a WebP, JPEG, or PNG file, give it a display name, and select a palette for the calendar panels. Images must be at least 320 × 180 pixels and no larger than 5 MB. The app center-crops them to 16:9 and stores local WebP copies.

Use **Add Image** for another image row and **Remove Image** to discard a row. Select **Create Theme** to save the collection, or **Cancel** to close without creating it.

Added images appear beneath the built-in choices. Select one and use **Save Appearance** to make it active. **Delete** is available only on added collections; deleting the active collection returns Appearance to **Automatic**. Automatic rotation always uses the built-in seasonal themes and never substitutes a custom image.

Selecting an option previews it immediately behind the dialog. **Preview Scenery** opens the full-screen Scenery view with the selected option. **Save Appearance** makes the choice persistent. Closing Settings without saving restores the previously saved appearance.

## Scenery View

![Seasonal valley scenery view](screenshots/user-guide/scenery-view.jpg)

Select **Scenery** to hide the dashboard and view the seasonal valley without panels. Choose **Automatic**, **Spring**, **Summer**, **Autumn**, or **Winter** to preview another scene. These preview controls do not change the saved Appearance setting.

Select **Return to Calendar**, select the scenery outside the controls, or press Escape to return. The saved theme is restored when you leave the view.

## Monthly Report

Select **Report** to stage the currently displayed month and open its print view. The report contains:

- the current month's color calendar;
- biodynamic hints for each in-month day;
- planting plans that overlap the month; and
- saved notes for dates in the month.

The report window opens the browser's print dialog automatically. Choose a printer or **Save as PDF** using the normal system print controls. If printing is blocked, select **Print Report** in the report window.

The report is a temporary browser handoff. If it says the report is no longer available, return to the calendar and select **Report** again. Unsaved text currently visible in the selected day's Note box can appear in the staged report; select **Save Note** if you want it retained after the page is closed or reloaded.

## Mobile Operations

Use your phone as another view of the same running calendar. Connect it to the same trusted network as the calendar computer, then open that computer's address in the phone's browser, for example `http://samhain.local:8765`. Replace `samhain.local` with your own computer's network name or LAN IP address. Leave the calendar computer and app running while you use the phone.

These images show the dashboard in iPhone Safari and the current Location pane at a phone-sized viewport. Browser controls and the phone status bar can vary by device. Android browsers use the same responsive calendar interface.

<table class="mobile-screenshots">
  <thead><tr><th>Dashboard</th><th>Settings: Location</th></tr></thead>
  <tbody><tr>
    <td><img src="screenshots/BD_Cal_dashboard_mobile.png" alt="iPhone dashboard with the date, Report, Settings, and Scenery above the stacked Lunar Calendar panel" width="250"></td>
    <td><img src="screenshots/BD_Cal_settings_mobile.png" alt="Mobile Location settings showing timezone, latitude, and longitude fields below the Settings tabs" width="250"></td>
  </tr></tbody>
</table>

### Read and Navigate the Dashboard

The title and date stay above the dashboard icons. Tap an icon to open its control. The version number is inside Settings, beside **Ponoma**.

- **Scroll vertically** to move through the stacked astronomy panels, month calendar, and selected-day details. A phone shows less at once, so controls and information may be farther down the page.
- In **Lunar Calendar**, tap **Local** or **Ref** to change the Moon drawing's orientation. The screenshot shows Moon Now above the previous and upcoming phase rows. Tap elsewhere in the lunar panel to open the 29-day Sun/Moon view; use that dialog's close button to return.
- At the month calendar, tap the **previous or next arrow** to change months. Tap a **day cell**, then scroll to the selected-day inspector to read its time segments and guidance. Expand **Plantings** or **Note** to work with that date.
- Tap a text field to use the phone keyboard. Use **Save Note** or **Save Planting** to retain changes. Dismiss the keyboard and scroll if it covers an action button.

### Set the Calendar's Location

Tap **Settings**, then **Location**. As the right-hand screenshot shows, timezone, latitude, and longitude are stacked one above another. Swipe within the settings content to reach the controls below the visible fields on a smaller screen.

Enter the location you want the calendar to describe, then tap **Save Location** and check the save feedback. **Detect Location** uses the calendar server's location detection, not the phone's GPS; verify its result before relying on the times. Opening the app on a phone does not automatically change the calendar's location or timezone.

Tap the **X** at the upper right to close Settings and return to the dashboard. Location changes affect the shared calendar, including other devices viewing this server.

### Choose an Appearance

Tap **Settings**, then **Appearance**. The seasonal valley choices appear in a vertical list. Swipe upward within that list to reach the remaining seasons and the action buttons.

Tap a seasonal card to preview it. **Automatic** follows the configured location's calendar season; a named season keeps that scene selected. Scroll to **Save Appearance** to keep the choice. Closing Settings without saving restores the saved appearance. Each settings section saves separately, so saving Location does not save an Appearance preview.

### Scenery, Reports, and a Home Screen Shortcut

- Tap **Scenery** for the background-only view. Use **Return to Calendar** to resume work. Seasonal previews in Scenery do not replace your saved Appearance choice.
- Tap **Report** to open the displayed month's print view in another browser tab. Printing and PDF options depend on the phone's browser and system print controls. Return to the calendar tab when finished; if the report has expired, open it again from **Report**.
- On iPhone, use Safari's **Share > Add to Home Screen**. On Android, use the browser menu's **Add to Home screen** or **Install app**, when offered. A plain HTTP LAN address may provide a browser shortcut rather than a full installation. The shortcut still needs the calendar server to be reachable; it is not an offline copy.

If an existing iPhone shortcut shows a letter instead of the calendar icon, update the running app, remove the old shortcut, reload the calendar in Safari, and add it again. See **Settings** for the running version. You can check whether the icon is reachable by opening `/apple-touch-icon.png` on the same server address.

## Routine Operation

- Verify coordinates in **Settings > Location** and the timezone-sensitive header clock after moving the installation or detecting a new location.
- Read split-day time segments before planning work around a transition.
- Keep practical garden conditions ahead of calendar timing.
- Save notes before changing pages or closing the app.
- Leave the server running when other devices on the trusted LAN need access.
- Back up `~/.biodynamic_calendar/` if your settings, notes, and planting plans matter.

The standalone app normally stores state in:

- `~/.biodynamic_calendar/config.json`
- `~/.biodynamic_calendar/notes.json`
- `~/.biodynamic_calendar/plantings.json`
- `~/.biodynamic_calendar/calendar_cache.json`

An integrated Sensorius launch may use its configured SQLite store for notes, plantings, and cached summaries while retaining compatible local configuration behavior.

## Troubleshooting

### The Dashboard Does Not Open

Confirm that the launcher or server is still running, then open `http://127.0.0.1:8765` on the host computer. From another device, use the calendar computer's LAN address and confirm that both devices are on the same trusted network. A host firewall may need to allow inbound TCP port 8765.

Open `http://127.0.0.1:8765/healthz` on the host. A running app returns `ok`.

### The Calendar Is Empty or Says to Set a Location

Open **Settings > Location** and save valid latitude, longitude, and IANA timezone values. If automatic detection fails, enter the values manually. Verify that the timezone contains a region and city, not only a UTC offset.

### Dates or Astronomy Times Look Wrong

Verify latitude, longitude, and timezone together. The header time should match the civil time at the configured location. After saving a corrected location, allow the calendar and astronomy panels to reload.

Polar and near-polar locations can legitimately have missing sunrise, sunset, Moonrise, or Moonset events on some dates.

### Astronomy or Calendar Loading Is Slow

The first calculation may download and cache the Skyfield `de421.bsp` ephemeris. Confirm internet access and leave the app running until the first load completes. Later month and twelve-month requests use local cache entries where possible.

If the ephemeris cannot be downloaded, rerun the installer with internet access or provide a valid Skyfield data directory through the installation's documented configuration.

### A Planting Is Missing From the Selected Day

The **Selected Day** planting list includes records whose start date is on or before the selected date and whose harvest date is on or after it. Check both dates in **All Saved Plantings**. A record without a harvest date remains active after its start date.

### A Note or Planting Did Not Save

Wait for the status message after saving. Plant names and start dates are required; days to maturity must be 1 through 730. Notes and other text fields have safety limits, so unusually long content may be rejected. Confirm that the local app-data directory is writable and has free space.

### The Report Says It Is No Longer Available

Return to the calendar and select **Report** again. The report is staged temporarily in the browser and is removed from that temporary handoff after the report page reads it.

## Privacy and Network Safety

Ponoma is intended for a trusted private computer or LAN and does not provide its own login screen. Do not expose port 8765 directly to the public internet.

Most calendar, astronomy, note, planting, and report work is local. External access can occur when:

- the app detects a location from the server's public IP address; or
- Skyfield downloads the ephemeris during initial setup or first use.

Manual coordinates avoid IP-geolocation requests. Coordinates, notes, plantings, and cache files remain on the host unless you copy, back up, or expose them through another service.

# Biodynamic summary hints in Sensorius

The Biodynamic Calendar daily summary now uses local calendar segments to time
recommendations, keeps crop guidance with the planting that generated it, and
labels the activity group **Recommended activities**. This guide describes the
behavior to port into Sensorius and the cases to check for parity.

## Calendar inputs

Pass the row for the selected date in the calendar location’s timezone.

| Input | Use |
| --- | --- |
| `date` | ISO local date (`YYYY-MM-DD`) for comparing planting milestones. |
| `segments` | Ordered visible calendar intervals with `start`, `end`, `kind`, and `plant_part`. A Rest segment uses `kind: "off"`, `plant_part: "Rest"`, and an `off_kind` such as `perigee`. |
| `lunar_events` | Local event intervals with `type`, `start`, and `end`. Use these to describe the original event window when a Rest overlay is split across segments. |
| `dominant_plant_part`, `dominant_sign` | Day-level focus and sign, including fallback guidance for callers with no segment data. |
| `lunar_node`, `perigee`, `moon_direction` | Boolean flags support untimed cautions. Moon direction adds traditional context. |

Times are wall-clock values already clipped to the selected local date.
`24:00` marks the end of that date. Format the times for the viewer while
preserving the calendar location’s clock. The port consumes existing calendar
calculations and Rest overlays.

## Guidance rules

1. **Show Cautions first.** For each lunar node or perigee, use its interval
   from `lunar_events`, then fall back to matching Rest segments, then to a
   generic caution if only a flag is available. Advise deferring optional
   sowing during that traditional Rest period. Keep apogee in the astronomical
   details when available.
2. **Use the available focus windows.** On a day with multiple focuses or a
   mix of Rest and active segments, show each active window with an activity:
   Root checks harvest readiness and soil condition, Leaf checks moisture and
   leaf damage, Flower checks blooms and pollinator activity, and Fruit checks
   ripeness and seed maturity. A single-focus day gets one general suggestion.
   A full Rest day gets no focus activity or Moon-direction activity.
3. **Attribute Moon-direction advice to biodynamic tradition.** The ascending
   Moon cue mentions grafting and picking fruit. The descending Moon cue
   mentions transplanting and compost work. Keep the reminder to prioritize
   plant health, irrigation, weather, and disease pressure.
4. **Keep crop stage with its own planting.** Use the explicitly selected
   crop focus when available. Otherwise infer it from words in the planting’s
   identity fields, excluding free-text notes and attributes. Keep inferred
   stages in that planting’s guidance and label them as estimates. An explicit
   `crop_stage` supplied by a caller can still select stage-specific advice.
5. **Prioritize scheduled work.** Put sowing, transplanting, and expected
   harvests due on the selected date ahead of upcoming reminders. If both a
   start and an expected harvest are due for the same record, show both.
   Describe the start as scheduled and check ripeness before harvesting.
   Where alignment is shown, list every matching active interval for that
   crop, even if another focus dominates the day. If no interval matches,
   say so. For older rows without segments, use the dominant focus comparison.

## Rendering, translation, and cache

The summary retains an English text form and a structured form. Transfer the
behavior to Sensorius’s existing message and rendering APIs. If reusing the
standalone contract, preserve the routing prefixes:

| Prefix | Display group |
| --- | --- |
| `Caution`, `Plant Condition` | Cautions |
| `Suggestion`, `Timing`, `Observation` | Recommended activities |
| `Plant Plan`, `Plant Attributes` | Plant guidance |

Translate the heading and message templates, including nested activity and
time-window messages. Pass crop names as user text, focus and event names as
translatable labels, and clocks as typed values. Preserve placeholder names in
every catalog. The standalone browser and printable report render the same
structured hints, and the announcement composer uses the shared guidance.

Invalidate previously cached summaries when deploying the port. The standalone
app advanced its locale-independent summary cache from `daily-summary:v3` to
`daily-summary:v4` and still keys by date, explicit crop stage, and plantings.

## Parity checks

| Case | Expected result |
| --- | --- |
| Perigee Rest from 00:00 to 13:37, followed by Flower | The timed caution appears first and the Flower recommendation starts at 13:37. |
| Leaf until 15:00, then Fruit, with a tomato harvest due | The tomato row shows the Fruit interval despite Leaf being dominant. |
| Full-day Rest with a tomato start scheduled | The schedule stays visible, there is no Fruit window, and the summary shows no focus or Moon-direction activity. |
| Sow cherry tomato today, expected harvest in ten days, with the note “Next to basil” | Today’s sowing appears and the crop focus stays Fruit. |
| Lettuce harvest due on a Root day | The lettuce keeps its scheduled harvest. Its stage does not select the Root activity. |
| Start and expected harvest due on the same date | Both milestones appear. |
| English and another supported locale | The group heading, timed cautions, nested guidance, and clock formatting render with all placeholders resolved. |

## Reference implementation

- [Hint generation](../src/biodynamic_calendar/hints.py) and [calendar segments](../src/biodynamic_calendar/core.py)
- [Structured messages](../src/biodynamic_calendar/summary_messages.py), [summary API](../src/biodynamic_calendar_app/app.py), and [dashboard and print rendering](../static/app.js)
- [Translation catalogs](../static/locales/) and [announcement rendering](../src/biodynamic_calendar_app/announcements.py)
- [Parity tests](../tests/test_sensorius_parity.py) and [localization tests](../tests/test_localization.py)

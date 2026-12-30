# Calendar — wire digest

The frame's **Calendar**: events on the frame's own Skylight calendar plus the
connected Google sources, the source calendars themselves, and the categories
(family-member profiles) events are assigned to. Spec operations:
`listCalendarEvents`, `createCalendarEvent`, `updateCalendarEvent`,
`updateCalendarEventPatch`, `deleteCalendarEvent`, `listSourceCalendars`,
`listCategories` (`openapi.yaml`, tag `calendar`). The Google-sync probing
behind this page is the vault `skylight` skill's
`references/calendar-api-exploration.md` and `references/repeating-events.md`.

Status: `listCalendarEvents`, `deleteCalendarEvent`, `listSourceCalendars` and
`listCategories` are **verified-live on 2026-12-15** (categories again
2026-12-28); `createCalendarEvent` and `updateCalendarEvent` are **captured
from the web app on 2026-12-15** (create also exercised live through the
integration, and 2026-12-28 by skylight-cli's audit probe); 
`updateCalendarEventPatch` was settled **verified-live on 2026-12-28**
(PATCH lands with a window re-GET proof; see the traps for the
listing-index lag). Facts from the
June 2026 exploration are marked by their month and listed under Open
questions where they disagree with the spec.

## What the server does

- The window read returns the merged calendar **already expanded**: a
  repeating event arrives as one row per occurrence, each under its own
  composite id `<master>-<epoch>` (e.g. `7777777-1799247600`), every row
  carrying `recurring: true`, the series' `rrule` and `master_event_id: null`.
  A 74-day window on the probe household held 38 series as 185 rows; a daily
  series is 11 rows for 11 days (verified 2026-12-15). The client never expands.
- An edit or delete addressed at ANY occurrence's composite id is resolved to
  the master and applied to the WHOLE series. Wire-proven 2026-12-15 on a
  three-occurrence probe series: a PUT on one row's id with a new summary
  changed all three rows; a DELETE on that id removed the series. No API shape
  for a single-occurrence exception is known — a client meaning one must refuse.
- Source calendars (`listSourceCalendars`): the frame's own calendar plus each
  connected Google calendar. Rows carry `label`, `source_id`, `kind` (the
  provider), `role`, `editable`, `default_for_new_events`; an `included`
  block of `calendar_account` rows carries the account email (verified
  2026-12-15; included-block shape from the integration's coordinator, undated
  in source). An event's `calendar_id` equals its source calendar's `source_id`
  — the join key (integration coordinator, undated in source).
- Categories (`listCategories`): member-email rows always; named-profile rows
  with `include_profiles=true` — type `category_detail`, display name
  `attributes.label`, `emoji_icon`, `linked_to_profile` (verified 2026-12-15
  and 2026-12-28; the profile row's full shape captured June 2026).
- A Skylight-side edit of a Google-synced event mirrors to Google. A
  Skylight-side delete did NOT reach Google's Trash — the mirror died, not the
  source (verified once 2026-12-15). Stop and report when that happens;
  recovery is the vault skill's procedure (`scripts/build_restore_ics.py`).

- Calendar ACCOUNTS (`listCalendarAccounts`, `GET /calendars`): rows carry
  `attributes.email`, `provider` and `active_calendars` ({id, name, role,
  editable}) — not the source-calendars' label/kind shape (re-read
  2026-12-30, skylight-cli).
- Event SEARCH (`searchCalendarEvents`) is **disputed 2026-12-30**: the
  documented `?q=` is refused 422 ("Search query is required.") along with
  every variant tried (query/search/term/text/Q, a JSON body; POST is 404).
  pyskylight verified `?q` on 2026-08-07 — the two claims stand until a web
  app HAR or bundle grep settles it.

## Request shapes

Window read — `date_min` / `date_max` required dates; `timezone` an IANA name (verified 2026-12-15):

    GET /api/frames/9999999/calendar_events?date_min=2027-01-06&date_max=2027-01-07&timezone=America/Chicago

Timed create — flat body; `timezone` and `kind: "standard"` always sent
(captured from the web app 2026-12-15). Omit `calendar_account_id` /
`calendar_id` to land on the frame's own calendar; `category_ids` names the
assignees; a repeat adds `"rrule": ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE"]`, an
array of iCal lines (spec schema; captured 2026-12-15):

    {"summary": "PROBE: dentist", "starts_at": "2027-01-06T09:00:00-06:00",
     "ends_at": "2027-01-06T10:00:00-06:00", "all_day": false,
     "timezone": "America/Chicago", "kind": "standard",
     "description": null, "location": null, "category_ids": ["1234567"]}

All-day create, two days (Jan 6 and 7) — the end is EXCLUSIVE: the midnight
after the last day (captured 2026-12-15). Bare dates are accepted too and
normalised to those timestamps in the frame's offset (captured June 2026):

    {"summary": "PROBE: camp", "starts_at": "2027-01-06T00:00:00-06:00",
     "ends_at": "2027-01-08T00:00:00-06:00", "all_day": true,
     "timezone": "America/Chicago", "kind": "standard"}

Targeting a connected source — both keys, resolved from `listSourceCalendars`:
`"calendar_account_id": "555002", "calendar_id": "555001"` — `calendar_id` is
the source row's `source_id` (an email-shaped string for a primary Google
calendar, a collection URL for caldav/webcal feeds; integration coordinator,
undated in source), shown here as synthetic tokens. Whether this lands on the
Google calendar is unsettled — see the traps.

Edit — flat PUT, only the keys sent change (captured 2026-12-15); delete —
no body, the integration sends none (verified 2026-12-15); categories —
`GET /api/frames/9999999/categories?include_profiles=true` (2026-12-15):

    PUT /api/frames/9999999/calendar_events/7777777-1799247600
    {"summary": "PROBE: dentist moved"}
    DELETE /api/frames/9999999/calendar_events/7777777-1799247600

## Response shapes

Event row (verified 2026-12-15 unless noted): `id` is the composite token for
an occurrence, a bare id for a one-off; `attributes` carry `summary`,
`starts_at`, `ends_at`, `all_day`, `description`, `location`, `timezone`,
`rrule` (a list of iCal lines or null), `recurring`, `recurring_config`
(bool), `editable` (false for rows mirrored from a read-only source),
`category_ids`, `master_event_id` (null), `uid`, `source` (`skylight` for a
native event) and `calendar_id` (`source`/`uid` captured June 2026). Rule
forms seen: `FREQ=WEEKLY` ± `BYDAY`, `WKST=SU`, `INTERVAL=2;BYDAY=TU`,
`UNTIL=…Z`, `FREQ=MONTHLY`, `FREQ=YEARLY` (captured June 2026).

Source calendars: `{data: [{id, type, attributes: {label, source_id, kind,
role, editable, default_for_new_events}, relationships: {calendar_account:
{data: {id: "555002", type: "calendar_account"}}}}], included: [{id,
type: "calendar_account", attributes: {email, …}}]}` (verified 2026-12-15;
included block from the integration's coordinator, undated in source).

Categories: `{data: [{id: "1234567", type: "category_detail", attributes:
{label, color, emoji_icon, position, linked_to_profile, selected_for_chore_chart,
profile_picture_urls}, relationships: {family_member, source_calendars,
avatar}}]}`; the member-email rows carry `email` instead of the profile keys
(captured June 2026; label/emoji_icon/email verified 2026-12-15, 2026-12-28).

## Traps that fail silently

| Field / Rule | Failure if broken |
|---|---|
| `date_min == date_max` | zero rows — the end is exclusive; send `date_max` = last day + 1 (captured June 2026) |
| occurrence ids are unique per row | grouping by id "proves" one row per series; a client-side expander built on that double-counted (518 rows for a 4-week view where the wire had 67) (verified 2026-12-15) |
| PUT / DELETE on an occurrence id | the WHOLE series changes or vanishes — 200, no warning (verified 2026-12-15) |
| a window read seconds after a create | the new event is missing — the listing index settles in ~10-15 s; re-GET after a pause or the write looks like a silent failure (verified 2026-12-28, skylight-cli audit probes) |
| all-day `ends_at` | exclusive — adding a day on read or write double-counts; `ends_at == starts_at` is accepted as a zero-length event the frame clamps to one day while the API sees end == start (captured 2026-12-15, June 2026) |
| `timezone` omitted on create | the event reads back in the frame's offset, not the sender's (captured June 2026) |
| `Skylight-Api-Version` header omitted | category and calendar routing fields are silently ignored (undated in source, api-usage.md) |
| `category_ids` on a native create | 200 and the event lands in Uncategorized — every shape tried (`category_ids` as ints or strings, `category_id`, `categories`, a JSON:API relationship) answered 200 with empty categories (captured June 2026); the spec says it assigns — disputed, see below |
| routing keys `calendar_id`, `owner_email`, `calendar_account_id` | 200 and the event lands on the NATIVE calendar, not the synced one (captured June 2026) |
| `editable: false` | not enforced — a PUT on such a row works and syncs to Google (captured June 2026) |
| Google-synced sources | rows the token cannot read are simply missing from the feed (spec); a DELETE on a synced event answers 200 while Google's source stays — the mirror is what died (verified 2026-12-15) |
| a JSON:API envelope on PUT | 200 and nothing changes (spec rule, verified 2026-12-15 on sibling routes) |
| `source_calendar_id` on create | 422 "Unable to create events on this synced calendar" (captured June 2026) — loud; listed so nobody hunts for it |

## Behaviour

- Row count scales with the window; a series with one occurrence inside it is
  one row (verified 2026-12-15).
- Edit of a synced event mirrors to Google (verified 2026-12-15; the title
  change persisted on re-fetch, captured June 2026). Delete: see the trap.
- Delete answers 200 with an empty body; a gone id may answer 404 (spec) or
  2xx (captured June 2026) — treat both as done.
- An id of the shape `<digits>-<digits>` is only ever an occurrence of a
  repeating event; a one-off carries a bare id (verified 2026-12-15).
- `listSourceCalendars` and `listCategories` are revalidated with
  `If-None-Match` by the web app; caching is safe there (verified 2026-12-15).

## Testing this domain

1. Reads first — list a window, note the before-state, and group rows by
   `uid` or `(summary, rrule)`, never by id.
2. Create a `PROBE:` event far enough out that the family does not see it;
   read back the RAW `starts_at` / `ends_at` — for all-day, end must be the
   midnight after the last day.
3. The series probe, only on a series created for it: create three daily
   occurrences with an `UNTIL`, confirm three rows with distinct composite
   ids, PUT one and watch all three change, DELETE one and watch all three
   go. Never run this on a real row — a refusal test is a write attempt.
4. Synced sources last: create on the native calendar first; then try the
   routing keys and read back `source` and `calendar_id` to see where it
   landed. After any delete on a synced event, check the SOURCE calendar and
   its Trash (30 days) before concluding anything.
5. Net-zero: delete every probe by its id; sweep stranded `PROBE:` rows by
   listing the window first. Headers on every route: `Skylight-Api-Version:
   2026-05-01`, a browser-grade `User-Agent`, `Accept: application/json`
   (spec) — a missing version drops routing without an error.

## Open questions

- `updateCalendarEventPatch`: **settled 2026-12-28** — PATCH `{summary}` on a
  native timed event answered 200 with the patched echo and a window re-GET
  carried the change; the PUT control matched. skylight-cli keeps PATCH.
- `category_ids` on create: the spec says it assigns; the June 2026 capture
  says every shape was silently ignored on native creates. Probe: create with
  `category_ids`, re-GET, inspect the categories relationship.
- Creation on a Google-synced calendar: June 2026 found no key that routed a
  create to Google (one 422, the rest silently native); the later vault CLI
  routes with `calendar_account_id` + `calendar_id` from `listSourceCalendars`
  (undated in source, api-usage.md). The spec's "creation limits" are not
  characterised anywhere — what is limited, and for which accounts.
- DELETE body `{"apply_to": "all"}` for a recurring event (captured June 2026)
  against the body-less DELETE that removed a series (verified 2026-12-15);
  repeat-DELETE status 2xx (June 2026) vs 404 (spec); whether a delete on a
  synced event EVER reaches Google — observed not once.
- `source_calendar_categorizations` (calendar → profile category) seen in the
  source-calendars response (captured June 2026) is not in the spec schema.

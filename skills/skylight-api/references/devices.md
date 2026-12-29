# Devices — wire digest

The account's **frames** and the **devices** (the screens) attached to them:
display settings, the sleep schedule, sleep-now / wake-now and Buddy alarms.
Spec operations: `listFrames`, `getFrame`, `getPlusAccess`, `listColors`,
`listAvatars` (tag `frames`); `listDevices`, `getDevice`, `updateDevice`,
`startSleep`, `endSleep`, `listAlarms`, `updateAlarm` (tag `devices`).

Status: every operation here is **verified-live** — the reads and the flat
PATCH 2026-12-15, the single-device document 2026-12-26 (skylight-cli
`devices show`), the sleep-now flag 2026-12-15 and its effect on a Calendar
frame 2026-12-24 — unless a line says otherwise; screen-level facts come from
a production frame, dated where the source dates them.

## What the server does

Settings live on the **device**, not the frame. `GET /api/frames/{fid}` embeds
its devices' attributes for convenience, but the writable resource is
`/api/frames/{fid}/devices/{did}` (verified 2026-12-15). The devices **list**
carries only a subset of the settings; the single-device **GET** carries the
full document — `sleeps_at` / `wakes_at`, nightlight, captions, hearts, blur,
slideshow style, `current_album_id` (verified 2026-12-26); read there, write to
the sub-route. `attributes.role` distinguishes a Calendar frame from a Buddy
and gates which settings exist; the device reports its own IANA `timezone` and
reads every schedule time as local to it (verified 2026-12-15).

**The Plus gate is per attribute.** The device payload carries Plus-only keys
on EVERY frame (`side_by_side`, …), so key presence cannot gate a setting: a
free account gets `403 "Feature is not enabled for this user"` on a Plus-only
key and `200` on others (`show_caption` is accepted; the frame ignores it;
verified 2026-12-15). Never generalise one attribute's 403 to its siblings.
Plus status is read from `GET /api/frames` (`plus`, `trialing`,
trial_expires_at`, `plus_trial_offers`), never from `/api/plus_access`, which
answers an EMPTY list to an integration's token even on a Plus household.

**Two sleep flags, one screen — and neither flag is the screen.**
`sleep_mode_on` is the schedule flag. `currently_sleeping` follows ONLY the
`start_sleep` / `end_sleep` action, never a schedule edge, and stays false
through a schedule sleep. The screen state is `in_window(now, sleeps_at,
wakes_at)` with `sleep_mode_on`, evaluated on the DEVICE's clock; equal times
are not a window (verified 2026-12-24; the clock and equal-times details
undated in source). **The frame acts at schedule edges**: the screen goes off
when the `sleeps_at` minute passes and on when the `wakes_at` minute passes; a
time set BACK is inert — a moved-back bedtime does not wake it. A new time
must be seen before its minute passes; about a minute of lead was enough
every time (verified 2026-12-24).

**Sleep now / wake now is a Buddy control.** `POST …/start_sleep` and
`POST …/end_sleep` take no body, flip `currently_sleeping` within seconds and
change nothing else (verified 2026-12-15: the flag flips on the very next
read, no other attribute changes across a sleep → wake cycle, `end_sleep` on
an awake frame is a harmless no-op). On a Calendar frame the screen ignores
the flag inside AND outside the schedule window — observed 2026-12-24:
`currently_sleeping` true for 27 minutes, display lit, while a brightness
write in the same window dimmed the frame at once, so writes reach it and the
firmware ignores the flag. In the app the route is called only from Buddy
screens (gated by Buddy Plus); the Calendar app UI has no sleep-now and the
website has no such control (captured from the Android app bundle 2.36.0,
2026-12-14). Widening the window to cover "now" and then using the flag adds
nothing the schedule alone does not — the widened window sleeps the screen,
and `end_sleep` inside it leaves it dark (verified 2026-12-24).

**No API for the currently-displayed image.** Every `current_photo`-shaped
route 404s (probed 2026-12-27). `attributes.name` on a frame is a generated
slug; the app displays `household_name` (verified 2026-12-15). The web app
revalidates frames, devices, colours and avatars with `If-None-Match` (304
observed), so caching is safe on those reads (verified 2026-12-15).

## Request shapes

PATCH device settings — flat JSON, only the keys sent change (verified
2026-12-15); Plus-only keys such as `side_by_side` go in the same flat shape
and answer 403 on a free account:

    PATCH /api/frames/9999999/devices/7654321
    {"brightness": 120, "slideshow_speed": 3, "sleep_mode_on": true,
     "sleeps_at": "22:15", "wakes_at": "07:00"}

Sleep now / wake now — a POST with no body (verified 2026-12-15):

    POST /api/frames/9999999/devices/7654321/start_sleep
    POST /api/frames/9999999/devices/7654321/end_sleep

PATCH an alarm — flat; `enabled`, `time` "HH:MM", `label`, `volume`, `rrule`
(verified 2026-12-15):

    PATCH /api/frames/9999999/devices/7654321/alarms/555001
    {"enabled": true, "time": "07:15", "label": "PROBE alarm", "rrule": "FREQ=DAILY"}

The app's own device-settings save is a `PUT` of the FULL attribute set; the
flat PATCH works too and is the one the spec models (captured 2026-12-14).

## Response shapes

Lists put an **array** under `data` (devices, alarms, frames, colours,
avatars); the single-device GET and the PATCH echo put a **single object**
there — the fresh device document. The spec models the sleep actions' answer
as the device document; the 2026-12-15 probe saw `{"success": true}` instead —
see Open questions; re-GET for the flag.

Device attributes the clients read (the server sends more; the spec's list is
partial by construction): `role`, `timezone`, `brightness` (0–255),
`slideshow_speed` (number or string), `sleep_mode_on`, `currently_sleeping`,
`sleeps_at`, `wakes_at`, `side_by_side`, `feature_bundle`. The app's complete
camel→snake attribute map (captured 2026-12-14): brightness, sleep_mode_on,
show_heart, blur_effect, start_sound, slideshow_speed, slideshow_style,
timezone, side_by_side, sleeps_at, wakes_at, currently_sleeping, sleep_mode,
sleep_sound, sleep_sound_volume, nightlight, nightlight_brightness,
nightlight_color, notify_on_new_photos. A name absent from that map is NOT a
device attribute the API accepts — the only volume is `sleep_sound_volume`.
`sleep_mode_behaviour` reads `screen_off` (undated in source).

Alarm rows carry `enabled`, `time` "HH:MM", `label`, `volume`, `rrule`;
only the collection route exists, `GET …/alarms/{id}` is 404 (verified
2026-12-15). Frame rows: `name` (slug), `household_name`, `plus`, `trialing`,
`trial_expires_at`, `plus_trial_offers`. `/api/plus_access` → `{"data": []}`
(observed empty on a Plus household, 2026-12-15). `/api/colors` (20 palette
rows on the probe household) and `/api/avatars` nest their values inside
`attributes` (verified 2026-12-15).

## Traps that fail silently

| Field / rule | Failure if broken |
|---|---|
| `currently_sleeping` shown as the screen state | True while the display is lit (observed 2026-12-24); false through every schedule sleep — wrong either way |
| `sleep_mode_on` read as "off now" | It is the schedule flag, on all day; the screen is off only inside the window |
| `sleeps_at` / `wakes_at` evaluated in the client's zone | A bedtime lands hours off on a device in another zone (the local-time rule verified 2026-12-26; the consequence inferred) |
| A schedule time set back to force an edge | Inert — the frame never wakes on a moved-back bedtime (verified 2026-12-24) |
| `brightness: 0` | Accepted on the wire, refused by the firmware: reads 0, display keeps its level for hours (observed 2026-12-24) |
| Plus-only key on a free account | 403 `Feature is not enabled for this user` — per attribute; key presence on the payload is no gate (verified 2026-12-15) |
| JSON:API envelope or a `device` wrapper on the PATCH | The spec's rule for flat routes: read as blank fields — 200 changing nothing (the flat body verified 2026-12-15) |
| `{"alarm": {...}}` wrapper on the alarm PATCH | 500 (verified 2026-12-15) |
| `GET …/alarms/{id}` | 404 — only the collection route exists (verified 2026-12-15) |
| A Plus sensor or pre-check on `/api/plus_access` | Empty on a Plus household: the sensor reads off, the pre-check refuses legitimate writes (verified 2026-12-15) |
| `attributes.name` shown to a user; a top-level `name` guard on avatar rows | A generated slug the user will not recognise (display `household_name`); every avatar row skipped (verified 2026-12-15) |
| A 200 on the PATCH taken as proof | Proves nothing on screen; read the attribute back on both ends |

## Behaviour

- Client-side feature gating reads `feature_bundle[f].enabled` and
  `unsupported_hardware !== true`; the SERVER's gate for a given attribute is
  not derivable from the client (captured 2026-12-14).
- Buddy-level "Ok to Wake" schedules are a separate `/sleep_schedule_blocks`
  resource — per-profile wake/sleep blocks, distinct from the device-level
  `sleeps_at` / `wakes_at` (captured 2026-12-14; not in the spec).

## Testing this domain

1. Reads first: GET the devices list and the single device; note the
   before-value of every attribute you will touch (keys and value classes
   only in any artifact). Write → re-GET → compare; the 200 is not the verdict.
2. A screen-level claim is never verified from a 200 plus a read-back: the
   frame can refuse a value (brightness 0) or ignore a flag (`start_sleep`).
   Record "unobserved" unless a person looked at the screen.
3. When a person must observe: ONE action per turn — act, report the
   timestamp, end the turn. Leave a state that persists and self-restores;
   say what changed and how to restore it. Never ask them to look within a
   time window.
4. Schedule writes and sleep/wake actions are family-visible: restore the
   previous `sleeps_at` / `wakes_at` as soon as the observation is in and say
   so; never fire a sleep action as a casual probe (skylight-cli `writing.md`,
   undated in source).
5. Every ending of a time-based behaviour on its own path — the user's action,
   its natural expiry, a client restart — driving the expiry one through the
   path the live code registers, not a re-entry point (undated in source).

## Open questions

- The sleep actions' response body: the spec models the device document; the
  2026-12-15 probe saw `{"success": true}` and the flag on the NEXT read.
- Whether a manual `start_sleep` auto-wakes at `wakes_at` or persists until
  `end_sleep` (unverified since 2026-12-15).
- The brightness floor below which the firmware refuses (0 is refused;
  1 / 5 / 10 untested, 2026-12-24).
- Which settings each `role` gates is not enumerated, and which bundle key the
  server consults for a Plus gate is unknown (captured 2026-12-14).
- `slideshow_speed` arrives as number or string (the schema allows both);
  which the server echoes is not pinned.
- The app's device-settings `PUT` (full attribute set) is not modelled; only
  the flat PATCH is verified.

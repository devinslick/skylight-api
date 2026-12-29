# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.1] - 2026-12-29

### Fixed
- `get_reward_points` reads the bare JSON array the wire answers — one plain
  object per family member — instead of raising on it. 0.3.0 narrowed it to a
  document and so raised on every real reply; through the Home Assistant
  integration that silently dropped the star balances. Found by the
  integration's upgrade-path run on 2026-12-29; the spec now carries
  `RewardPointBalance`.
- `create_task_box_item` sends the flat body the wire accepts
  (`{summary, emoji_icon, routine, reward_points}`); the JSON:API envelope it
  modelled was refused 422 "Summary can't be blank" — verified live
  2026-12-29 (skylight-cli audit) and again through this library, which also
  found `reward_points: 0` refused ("must be greater than 0") — send `null`
  for no stars.
- `str(SkylightAPIError)` no longer repeats the status when the message
  already carries it ("… → 422: … (HTTP 422)").

### Added
- `data_rows` is public — the collection reader behind every list call;
  `_data_rows` remains as the old name for pinned consumers.

## [0.3.0] - 2026-12-29

### Changed

- **Breaking:** `get_messages`, `get_message` and `delete_message` now
  address the app's **Messages** feature (wire `nudges`) — text that
  renders full-screen on a frame. The photo feed they used to address (wire
  `/messages`, the app's Photos tab) moved to `get_photos`, `get_photo` and
  `delete_photo`; the library's nouns follow the app's labels, not the wire
  slugs. There is no single-message GET on the wire, so `get_message` has no
  Messages counterpart — read a message from `get_messages`.

### Added

- Messages: `get_messages` (windowed list, both bounds required),
  `create_message` (person/device targeting, scheduling, recurrence,
  read-aloud mode), `update_message`, `delete_message`, and
  `get_message_deliveries` (the ledger of what actually rendered), plus the
  `message_row` flattening helper and the `MESSAGE_VOICE_*` constants.
  Wire contract verified against the production API on 2026-12-28.
- Every Messages route carries the delivery gate (`User-Agent:
  SkylightMobile (web)`, `Skylight-Api-Version: 2026-12-14`, the web app's
  `Origin`/`Referer`); the same payload without them is accepted and never
  renders. Other endpoints keep their existing headers.
- A create/edit echo (one object under `data`) is decoded separately from
  the list (an array). Where the wire fails silently the library refuses
  locally: `category_ids` as integers, `device_ids` as strings, both
  targeting flags always present, an offset-aware `deliver_at` (a `datetime`
  is accepted too), `voice_kind` in `{kirk_voice, parent_voice, silent}`,
  and explicit nulls preserved on edit (clearing a repeat sends both nulls).

## [0.2.0] - 2026-12-23

Synced with the upstream integration (MegaTheLEGEND/skylight_calendar) through
v3.5.1: every wire-shape correction and hardening fix learned from live probes
since the 0.1.0 extraction is carried here.

### Added

- Password sign-in without a browser (`skylight_api.password_login`): the
  hosted sign-in form is posted to Skylight's own host only (origin pin with
  total parse-failure refusal), redirects are followed by hand (a 307/308
  carrying a body is followed only same-origin), and accounts with email
  verification raise `SkylightMfaRequired` carrying the challenge form —
  answered with `async_answer_mfa_challenge` on the same session. New
  exceptions: `SkylightLoginError`, `SkylightInvalidCredentials`,
  `SkylightInvalidMfaCode`.
- `set_device_sleeping` (the app's Sleep now / wake — `start_sleep` /
  `end_sleep` action posts), `adjust_reward_points` (signed star delta),
  `get_message` (the only place a photo caption lives), `delete_message`,
  `frame_plus` (Calendar Plus status from the frames payload), and
  `auth_error_message`.
- Undated chores: `create_chores(start=None)` (wire-verified 2026-12-22).
- `complete_chore` gained `instance_time` (timed occurrences answer
  `422 instance_time can't be blank` without it) and `category_id` (credit
  an explicitly selected member); `uncomplete_chore` gained
  `instance_time`.
- `get_frames` rows carry each frame's Calendar Plus status
  (`plus` / `trialing` / `trial_expires_at` / `plus_trial_offers`).

### Changed

- **Breaking:** `create_list` now requires `kind` and `color`, and both
  list writes send FLAT bodies. The JSON:API envelope the library shipped
  was wire-proven wrong (2026-12-15): the server reads it as blank fields
  on create (422) and answers 200 while changing nothing on update. The
  colour is a palette hex from `get_colors()`.
- Request-path hardening: every record id passes `_id()` (letters, digits,
  `-`, `_` only — `None`/bool refused) and every finished path is
  full-matched against `/api/` plus id-safe segments before a request
  exists, so an id like `../chores/1` can never turn a list delete into a
  chore delete (yarl resolves `..` in path strings).
- Response hardening: a non-JSON 200 (captive portal, maintenance page, WAF
  interstitial) raises `SkylightAPIError` describing the body by length and
  shape instead of a raw `ValueError`; collection getters parse rows
  defensively (non-object rows dropped, wrong shapes raise); every body
  read uses `errors="replace"` so a mis-declared charset cannot crash the
  read itself; the ETag cache is filled only after a successful parse, so
  an HTML 200 can no longer poison a later 304 replay.
- OAuth hardening: the refresh is single-flight (concurrent 401s share one
  refresh, with a stale-token check so the loser skips it);
  present-but-null refresh tokens keep the stored one; non-string tokens
  are refused before storage; a 200 that does not parse is described by
  length/character class and NEVER quoted (it can hold live tokens) on the
  refresh, code-exchange and refresh-exchange paths; transport failures
  during refresh map to `SkylightAPIError`, not auth errors.
- `upload_media` validates the credentials document (bucket/region must be
  plain host labels; keys non-empty strings; a malformed 200 names the call
  instead of leaking a KeyError), signs off the event loop, and uses a
  300 s upload timeout.
- Transport failures anywhere in the request boundary map to
  `SkylightAPIError` instead of surfacing raw aiohttp exceptions.

## [0.1.0] - 2026-10-06

### Added

- Initial release: async Skylight Calendar API client extracted from the
  `skylight` Home Assistant integration.
- OAuth2 authorization code + PKCE helpers (`pkce_pair`, `authorize_url`,
  `extract_code`) and token exchanges (`exchange_authorization_code`,
  `exchange_refresh_token`).
- `SkylightAPI` client: frames, devices (incl. Skylight Buddy alarms),
  calendar events CRUD, source calendars, categories, lists & list items,
  chores (fan-out create, complete/uncomplete, delete), meals & recipes,
  rewards, task box, photo feeds.
- Automatic 401 → refresh-token → retry cascade with a
  `token_update_cb` persistence callback.
- Opt-in ETag caching on the GETs the Skylight web app validates
  (frames, categories, devices, source calendars, avatars, colors).
- `upload_media`: short-lived S3 credentials → AWS SigV4-signed PUT →
  upload registration.
- Typed throughout (`py.typed`, mypy strict clean).

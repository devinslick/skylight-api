# Sync the client library with the integration through v3.5.1: hardening, password sign-in, wire-shape fixes

Carries every wire-shape correction and hardening fix the `skylight` Home
Assistant integration (MegaTheLEGEND/skylight_calendar) learned from live
probes since the 0.1.0 extraction — 39 commits against its `api.py` +
`password_login.py` since 2026-10-06 (49 all-time). The library and the
integration now share one wire-level truth.

## Summary

- **Request-path safety:** every record id passes `api._id()` (letters,
  digits, `-`, `_`; `None`/booleans refused before a request exists), and
  every finished path is full-matched against `/api/` plus id-safe
  segments in `_request_once` — the layer that cannot be bypassed by how
  a caller assembled the string. Reproduces the traversal fix
  (`../chores/1` in an id turned a list delete into a chore delete; yarl
  resolves `..` in path strings).
- **Response hardening:** a non-JSON 200 (captive portal, maintenance
  page, WAF interstitial) raises `SkylightAPIError` describing the body by
  length and character class — never echoing it (a 200 from the OAuth or
  credentials routes can hold live tokens). Collection getters parse rows
  defensively through `_data_rows` (non-object rows dropped, wrong shapes
  raise); `_request_json` narrows document endpoints honestly instead of
  the old silent `{}` swallow; every body read uses `errors="replace"` so
  a mis-declared charset cannot crash the read; the ETag cache is filled
  only AFTER a successful parse, so an HTML 200 can no longer poison a
  later 304 replay.
- **OAuth hardening:** the refresh is single-flight (`asyncio.Lock`) with
  a stale-token check (a caller that waited behind a concurrent refresh
  skips the second refresh); present-but-null refresh tokens keep the
  stored one; non-string tokens are refused before storage; the refresh,
  code-exchange and refresh-exchange paths describe non-JSON bodies
  without quoting them; transport failures during refresh map to
  `SkylightAPIError` (not auth errors, so callers' mapped catches see
  them). On non-200 statuses the library also describes bodies with
  `_body_hint` where the integration still quotes `body[:200]` —
  deliberate; keep the library side on the next sync. Transport failures
  anywhere in the request boundary map to `SkylightAPIError`.
- **Password sign-in without a browser** (`skylight_api.password_login`):
  the hosted sign-in form is posted to Skylight's own host only — the pin
  is total (control characters anywhere in the URL, userinfo, bad ports
  and unparseable actions all refuse; the host must be a plain ASCII
  name; subdomains allowed) — and redirects are followed by hand (a
  307/308 carrying a body is followed only same-origin; 301/302/303 after
  a POST become body-less GETs, as browsers do). Accounts with email
  verification raise `SkylightMfaRequired` carrying the challenge form
  and its page; `async_answer_mfa_challenge` answers THAT form on the
  same session (a new authorize request restarts the sign-in and loses
  the challenge — wire-proven on a real account). New exceptions:
  `SkylightLoginError`, `SkylightInvalidCredentials`,
  `SkylightInvalidMfaCode`.
- **Wire-shape corrections:** list create/update send flat bodies — the
  JSON:API envelope the library shipped was wire-proven wrong
  2026-12-15 (the server reads it as blank fields on create → 422, and
  answers 200 while changing nothing on update); `create_list` now
  requires `kind` and `color` (breaking, documented). Undated chores via
  `create_chores(start=None)` (wire-verified 2026-12-22: the route
  answers 200 and the dated feed returns the row with `start: null`).
  `complete_chore` gained `instance_time` (timed occurrences answer
  `422 instance_time can't be blank` without it) and `category_id`
  (credit an explicitly selected member); `uncomplete_chore` gained
  `instance_time`.
- **New endpoints and helpers:** `set_device_sleeping` (the app's
  Sleep now / wake — bodyless action posts), `adjust_reward_points`
  (signed star delta), `get_message` (the only place a photo caption
  lives — the feed carries none), `delete_message`, `frame_plus`
  (Calendar Plus status from the frames payload — `GET /api/plus_access`
  answers an empty list to the integration's token even for a Plus
  household), `auth_error_message`. `get_frames` rows carry each frame's
  Plus status fields.
- **Upload hardening:** `upload_media` validates the credentials document
  (bucket/region must be plain host labels — a tampered response must not
  steer the signed PUT to another host; keys non-empty strings; a
  malformed 200 names the call instead of leaking a KeyError), signs
  off the event loop (`asyncio.to_thread`), and uses a 300 s upload
  timeout.

## Version

0.2.0 (breaking: `create_list` signature; flat list bodies). CHANGELOG
updated; README updated — including correcting its "no headless sign-in"
premise, which the password_login port makes false.

## Tests

160 unit tests (was ~40): path-id validation runtime + static guard with
mutant negatives and honesty tests, parse-hardening matrices (non-JSON
200s, mis-shaped documents, undecodable bytes), OAuth token-leak rules
(SECRET documents in junk/leading-junk/BOM variants asserted never
echoed), ETag poison/304 replay, single-flight/stale-token refresh,
upload credential validation matrix, endpoint body assertions for every
wire correction, and the password sign-in + origin-pin + MFA matrix
against the ported fake auth server.

## Live verification

On the real API: the 401 cascade on dead stored tokens; the OAuth 400
described without content; headless password sign-in with the email
verification MFA round-trip on the held session; PKCE exchange; fresh
tokens persisted through a rotation callback; read-only checks green
(frames with Plus status, 20-entry palette, 7-day calendar window,
devices, lists).

Local: mypy strict clean, flake8 clean, pytest 160/160 (Python 3.14
locally; CI matrix 3.11–3.14 will run on push).

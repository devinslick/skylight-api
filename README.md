# skylight_api

Async Python client library for the [Skylight Calendar](https://www.ourskylight.com/)
API. Designed for Home Assistant integrations: aiohttp-native, accepts an
external `ClientSession`, and rotates OAuth tokens through a callback so the
caller can persist them.

## The Skylight clients

Three clients of one wire. Its contract — an OpenAPI spec with per-operation
provenance, per-domain digests and a conformance matrix across all three —
lives with the Python SDK, and the other two are checked against it.

| Repo | What it is | Status |
|---|---|---|
| **[devinslick/skylight-api](https://github.com/devinslick/skylight-api)** | The Python SDK (`pip install skylight_api`): aiohttp-native, typed, refuses locally where the wire fails silently — and the wire spec itself. | Beta, 0.x |
| [MegaTheLEGEND/skylight_calendar](https://github.com/MegaTheLEGEND/skylight_calendar) | The Home Assistant integration (HACS): calendar events, chores, meals, lists, stars, Task Box, device settings and photo upload as entities and actions. | Maintained, 3.x |
| [devinslick/skylight-cli](https://github.com/devinslick/skylight-cli) | The terminal client, written in Blood: a noun-verb surface at parity with the SDK, names instead of ids, tokens that renew silently, an agent skill embedded in the binary. | Pre-alpha, personal use |

(`devinslick/skylight_hass` is my HACS mirror of the integration; the
canonical repo is the one above.)

## Installation

```bash
pip install skylight_api
```

Requires Python 3.11+.

## Authentication

Skylight uses OAuth2 authorization code + PKCE. Two ways to get the code:

- **In a browser** (the fallback that always works): open the authorize URL,
  sign in, and paste the callback URL (or just the code) back.
- **Headless, with the password sign-in** (`skylight_api.password_login`):
  the library signs in on Skylight's hosted page over HTTPS — pinned to
  Skylight's own host, with redirects followed by hand — and reads the code
  from the redirect it never follows. Accounts with email verification
  raise `SkylightMfaRequired` carrying the challenge form; answer it with
  `async_answer_mfa_challenge` on the same session. The password is only
  ever posted to Skylight's own sign-in form and is never stored or logged.

```python
from skylight_api import authorize_url, extract_code, pkce_pair

verifier, challenge = pkce_pair()
print(f"Open and sign in:\n{authorize_url(challenge)}")
# Skylight's OAuth server has a single registered redirect, so after signing
# in the browser lands on a URL containing ?code=... — paste that whole URL
# (or just the code) back:
pasted = input("Paste the callback URL or code: ")

import aiohttp
from skylight_api import exchange_authorization_code

async with aiohttp.ClientSession() as session:
    tokens = await exchange_authorization_code(session, extract_code(pasted), verifier)
    # Persist tokens["access_token"], tokens["refresh_token"] and the
    # device_fingerprint from the response headers/params as appropriate.
```

`exchange_refresh_token(session, refresh_token, device_fingerprint)` performs
the same grant for an existing refresh token — useful to verify stored
credentials before building a client.

## Usage

```python
import aiohttp
from skylight_api import SkylightAPI, SkylightAuthError, SkylightAPIError

async with aiohttp.ClientSession() as session:
    api = SkylightAPI(
        session,
        access_token=tokens["access_token"],
        refresh_token=tokens["refresh_token"],
        # Called whenever the 401-refresh cascade rotates tokens — persist them:
        token_update_cb=my_persist_callback,
    )

    frames = await api.get_frames()
    frame_id = frames[0]["id"]

    events = await api.get_calendar_events(
        frame_id, date_min="2026-10-01", date_max="2026-11-01", timezone="America/Chicago"
    )
    await api.create_calendar_event(
        frame_id, summary="Dentist", starts_at="2026-10-20T15:00:00",
        ends_at="2026-10-20T16:00:00", timezone="America/Chicago",
    )
```

On a `401` the client refreshes the access token once and retries; if the
refresh itself fails it raises `SkylightAuthError` (re-authentication
required). All other HTTP failures raise `SkylightAPIError` with
`status_code` and `response_body` attached; on `422` the library logs the
outgoing payload at DEBUG because Skylight's validation errors never name
what was sent.

### Endpoint coverage

Frames & devices (incl. Skylight Buddy alarms, sleep now / wake), calendar
events (CRUD), source calendars, categories/family members (with each
frame's Calendar Plus status), lists & list items, chores (fan-out create
including undated chores, complete/uncomplete with occurrence date and time,
delete), meals & recipes, rewards (create/redeem/adjust stars), task box,
photo feeds (feed, per-photo details incl. caption, delete), and Messages
(text that renders full-screen on the frame: windowed list, create with
person/device targeting, scheduling and recurrence, edit, delete, and the
delivery ledger). Media upload (`upload_media`) performs the full dance:
short-lived S3 credentials, AWS SigV4-signed PUT, then registration with
Skylight.

Several request shapes were captured from the Skylight web app; a few are
inferred and marked as such in the docstrings (with notes on what a `422`
means for them). The docstrings carry the wire knowledge — quirks like
"the completion endpoint wants the *series* id, never the composite id" and
"an on-demand chore must omit `instance_date` entirely" live there.

Nouns follow the app's labels, not the wire slugs: `get_photos` /
`get_photo` / `delete_photo` address the photo stream (wire `/messages`,
the app's Photos tab), while `get_messages` / `create_message` /
`update_message` / `delete_message` address the app's **Messages** — text
that renders full-screen on a frame, optionally read aloud (wire
`/nudges`).

### Messages

```python
from skylight_api import message_row

# Windowed list — both bounds are required on the wire; map each row:
doc = await api.get_messages(frame_id, after="2026-12-28T00:00:00-06:00",
                             before="2026-12-29T00:00:00-06:00")
rows = [message_row(r) for r in doc["data"]]

row = await api.create_message(
    frame_id, "Bedtime", deliver_at="2026-12-28T19:30:00-06:00",
    all_profiles=False, category_ids=[1234567],   # integers — the wire's type
    all_devices=False, device_ids=["7654321"],     # strings — numbers are dropped
    rrule="FREQ=DAILY", recurring_until="2027-01-31",
    voice_kind="silent",
)
row["device_ids"]            # the bound screens — [] means the targeting did not take
await api.update_message(frame_id, row["id"], {"rrule": None, "recurring_until": None})
await api.delete_message(frame_id, row["id"])     # removes the whole recurring series
ledger = await api.get_message_deliveries(frame_id, after=..., before=...)  # what rendered
```

Every Messages route carries the two headers that gate delivery
(`User-Agent: SkylightMobile (web)` and `Skylight-Api-Version: 2026-12-14`,
plus the web app's `Origin`/`Referer`) — the same payload without them is
accepted and never renders. Other endpoints keep their own verified
headers. `deliver_at` must carry an offset (a naive timestamp is stored as
UTC; a timezone-aware `datetime` is accepted too), `voice_kind` is
`kirk_voice` / `parent_voice` / `silent` (`None` is a 500), and the library
refuses the wire's silent slips locally: a string `category_ids`, a numeric
`device_ids`, a missing targeting flag, or an array beside the flag that
replaces it.

### ETag caching

Getters the web app caches with `If-None-Match` (frames, categories, devices,
source calendars, avatars, colors) accept `cacheable=True` behavior by
default: a `304` replays the cached body. Chores and rewards are never
cached — Skylight's validators don't reliably move when those records change.

### Wire spec — this repo is the source of truth for the wire

`skills/skylight-api/` holds the contract every Skylight client is checked
against — this library, the `skylight_calendar` Home Assistant integration
and `skylight-cli`: `references/openapi.yaml` (OpenAPI 3.1; every operation
carries `x-skylight-status` — verified-live / captured / inferred / disputed —
with the date and method of its probe), per-domain digests for what a schema
cannot say, and the verbatim probe contract for Messages.
`docs/conformance.md` is generated from the spec and each client's source
(`scripts/gen_conformance.py`; CI fails when the library column drifts), and
`tests/unit/test_spec_coverage.py` makes the spec executable — every request
the library makes is a modelled operation. To record a newly probed fact or
add an operation, read `skills/skylight-api/references/contributing.md`.

## Development

```bash
uv venv --python 3.14 .venv
uv pip install -e '.[dev]' --python .venv/bin/python
.venv/bin/python -m pytest tests/unit -v
.venv/bin/python -m mypy skylight_api/
.venv/bin/python -m flake8 skylight_api/ tests/
```

CI runs lint + strict mypy and the unit test matrix on Python 3.11–3.14.
Publishing to PyPI happens automatically when a GitHub Release is published.

## License

MIT — see [LICENSE](LICENSE).

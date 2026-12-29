# Messages — wire digest

The app's **Messages**: text that renders full-screen on a frame, optionally
read aloud. Wire resource `nudges`. Spec operations: `listMessages`,
`createMessage`, `updateMessage`, `deleteMessage`, `listMessageDeliveries`
(`openapi.yaml`, tag `messages`). The probe session's working contract is kept
verbatim in [messages-wire-contract.md](messages-wire-contract.md) with its
ids made synthetic; this page is the digest.

Status: every operation here is **verified-live on 2026-12-28** by
byte-identical A/B probes unless a line says otherwise.

## The delivery gate

Two headers decide whether the server delivers a Message at all:

    User-Agent: SkylightMobile (web)
    Skylight-Api-Version: 2026-12-14

Send them, plus the web app's `Origin: https://ourskylight.com` and
`Referer: https://ourskylight.com/`, on every `/nudges` and
`/nudge_deliveries` request. The same payload without them is accepted
(HTTP 200), appears in the API list, and **never renders on any frame**.
That is why skylight-cli's earlier probes saw zero deliveries: its ruled-out
list included "the SPA's UA" — a browser user agent — and the older API
version, never this client identity. Every other Skylight route keeps the
default client identity (`Skylight-Api-Version: 2026-05-01`, a browser-grade
UA); the gate is scoped to these routes.

## Request shapes

Flat JSON — the app's own schema. Both targeting booleans are ALWAYS present;
an array appears only beside a `false` flag.

Everyone, every screen (send now):

    {"body": "Dinner in 10", "all_profiles": true, "all_devices": true,
     "sender_category_id": null, "deliver_at": "2026-12-28T17:18:52.276-06:00",
     "rrule": null, "voice_kind": "kirk_voice"}

Person, all screens — `category_ids` are the named-profile category ids from
`GET /api/frames/{fid}/categories`, as **integers**:

    {"body": "Chores time", "category_ids": [1234567], "all_profiles": false,
     "all_devices": true, "sender_category_id": null,
     "deliver_at": "2026-12-28T17:20:00.000-06:00", "rrule": null,
     "voice_kind": "kirk_voice"}

Person, one screen, repeating — `device_ids` as **strings**:

    {"body": "Bedtime", "category_ids": [1234567], "all_profiles": false,
     "device_ids": ["7654321"], "all_devices": false, "sender_category_id": null,
     "deliver_at": "2026-12-28T19:30:00.000-06:00", "rrule": "FREQ=DAILY",
     "recurring_until": "2027-01-31", "voice_kind": "silent"}

Field rules, each probed:

| Field | Rule | Failure if broken |
|---|---|---|
| `body` | string, required | 422 `Body can't be blank` |
| `deliver_at` | offset-aware ISO 8601 (`±HH:MM` or `Z`) | naive is stored as **UTC** — accepted, wrong time |
| `category_ids` | array of **integers**; omitted when `all_profiles` is true | empty array beside `true` → 422 |
| `device_ids` | array of **strings** | numeric ids are **silently dropped**: 200, no relationship, never renders |
| `all_profiles`, `all_devices` | booleans, always sent | a shape missing one is accepted 200 and never renders |
| `sender_category_id` | integer category id or `null`; key always sent | — |
| `rrule`, `recurring_until` | RRULE string / date string or `null` | clearing a repeat = PATCH both to `null` |
| `voice_kind` | `kirk_voice` \| `parent_voice` \| `silent`; omitted → `kirk_voice` | `null` or anything else → **HTTP 500** |

## Response shapes

The list puts an **array** under `data`; a create or edit echo puts a **single
object** there. One decoder for both hands a list back where a row is expected.
Beyond `attributes` (`body`, `deliver_at`, `rrule`, `recurring_until`,
`recurring`, `voice_kind`, `all_profiles`, `all_devices`, `audio_url` — server
TTS on read-aloud messages, null on text) the echo carries the targeting as
relationships, and that is the only reshape a client should do:

- `relationships.categories.data[].id` → the recipients
- `relationships.devices.data[].id` → the bound screens — **the binding
  proof**. Empty after a create that named devices means the targeting did not
  take (almost always numeric `device_ids`).
- `relationships.sender_category.data` → the From line, or `null`

A recurring Message is listed as one row per occurrence sharing the parent id,
and the expansion can run past `recurring_until` to the window end.

## The delivery ledger

`GET /api/frames/{fid}/nudge_deliveries?after&before` records what actually
rendered and is the source of truth when testing. A `deliver_at` of about-now
produces its row in the same second and the frame renders immediately; a future
one at due time. Rows carry `nudge_id` (null on rows the app's own Send Now
produces), `deliver_at`, `body`, `voice_kind`, `sender_category_id`,
`recipient_category_ids` and `target_device_ids` as **integer** arrays (unlike
the create body's string `device_ids`), `all_profiles`, `all_devices`,
`audio_url`, and on per-device rows `device_id` and `reaction`. The window
can span at most **62 days** — longer answers 422 "The window can't be
longer than 62 days." (verified 2026-12-29, skylight-cli).

## Behaviour

- `deliver_at` ≈ now → delivered the same second, with audio unless `silent`.
- After delivery the Message leaves the list (consumed); the ledger row stays.
- `DELETE /nudges/{id}` removes a recurring series **and every future
  occurrence**; there is no instance-level delete. A later DELETE on a consumed
  Message may answer 404 — treat it as done.
- A due-but-undelivered Message deleted before its time never delivers.
- Messages can take a few minutes to appear in some app views; the API list and
  the ledger are current immediately.
- Business-rule failures answer 422/400 with human messages in
  `{"errors": [...]}` — an **array** here (recipes answer an object keyed by
  field). Surface them verbatim.

## Testing discipline

1. Reads first — list a window and the ledger, note the before-state.
2. Create a probe with an obvious body (`PROBE: …`) and a `deliver_at` far
   enough out that it cannot render; verify (a) the echo's
   `relationships.devices` when devices were named, (b) the list shows it.
3. Edit → re-read the changed field. Delete → gone from the list.
4. Net-zero: never leave a probe scheduled. `delete` cleans a series whole; sweep
   stranded `PROBE:` rows by listing first.
5. A created Message that never renders: check the ledger (no row = the delivery
   gate, almost always the headers), then the `devices` relationship (empty =
   wrong `device_ids` type).

A render test is family-visible (a full-screen popup); `voice_kind: silent`
keeps it quiet, and the ledger row is the wire's witness of delivery.

## Open questions

- Voice-note Messages (`audio_url` set on a voice upload) use a separate
  multipart flow that has not been captured.
- The app's Send Now produces ledger rows with `nudge_id: null` — whether it
  goes through this resource at all is unproven.
- `parent_voice` is accepted; what it reads aloud (a recorded parent voice vs a
  different synth) is unproven.
- "Need an Idea?" (the app's suggestion feature) has no discovered route.

<!--
Provenance: live-verified wire contract for the app's Messages feature (wire
resource: nudges), A/B-probed byte-identical against the production API on
2026-12-28 by the probe session that produced this document. Copied from that
session's working document with the probe's household record ids replaced by
synthetic ones (1234567 / 7654321 / 555001) and nothing else changed. The
structured form of every fact here is references/openapi.yaml; the domain
digest is references/messages.md.
-->

# PROMPT: Implement Skylight Messages (nudges) in another client

You are adding Skylight's "Messages" feature (internally called **nudges**) to
an existing Skylight client. This document contains the complete, live-verified
wire contract. Follow it exactly — every fact below was verified against the
production API on 2026-12-28 by byte-identical A/B probes, and several "obvious"
implementations fail silently.

## Goal

Add create (send now / scheduled / recurring), list, show, edit and delete for
text messages that render on Skylight frame screens (full-screen popup with
optional text-to-speech audio), addressed to family members and targeted at
specific devices.

## Authentication & transport (CRITICAL — the delivery gate)

- Auth: `Authorization: Bearer <access_token>` (standard OAuth token,
  client_id `skylight-mobile`, scope `everything`).
- API base: `https://app.ourskylight.com`
- **REQUIRED HEADERS — these are the delivery gate.** Identical payloads sent
  without them are accepted (HTTP 200) but NEVER render on any frame:

  ```
  User-Agent: SkylightMobile (web)
  Skylight-Api-Version: 2026-12-14
  ```

  Also send `Origin: https://ourskylight.com` and
  `Referer: https://ourskylight.com/` for parity with the web app.
- Do NOT send generic library user agents (`python-urllib/...` etc.) — the WAF
  403s some routes for them, and client identity influences server behavior.

## Wire resources

| Operation | Call |
|---|---|
| List (windowed) | `GET /api/frames/{frame_id}/nudges?after=<ISO>&before=<ISO>` |
| Create | `POST /api/frames/{frame_id}/nudges` |
| Edit | `PATCH /api/frames/{frame_id}/nudges/{nudge_id}` |
| Delete | `DELETE /api/frames/{frame_id}/nudges/{nudge_id}` |
| Delivery ledger | `GET /api/frames/{frame_id}/nudge_deliveries?after=<ISO>&before=<ISO>` |

- List/create require **both** `after` and `before` (missing either → 422
  `"After is required."` / `"Before is required."`).
- The delivery ledger records what actually rendered. Use it as the source of
  truth when testing (see Testing below).

## Create payload (exact shape)

The app's own schema — both targeting booleans are ALWAYS present, recipient
arrays appear only when used, `sender_category_id` is always carried:

```json
{
  "body": "Dinner in 10",
  "all_profiles": true,
  "all_devices": true,
  "sender_category_id": null,
  "deliver_at": "2026-12-28T17:18:52.276-06:00",
  "rrule": null,
  "voice_kind": "kirk_voice"
}
```

Person-targeted, all screens:

```json
{
  "body": "Chores time",
  "category_ids": [1234567],
  "all_profiles": false,
  "all_devices": true,
  "sender_category_id": null,
  "deliver_at": "2026-12-28T17:20:00.000-06:00",
  "rrule": null,
  "voice_kind": "kirk_voice"
}
```

Person + specific device + repeat:

```json
{
  "body": "Bedtime",
  "category_ids": [1234567],
  "all_profiles": false,
  "device_ids": ["7654321"],
  "all_devices": false,
  "sender_category_id": null,
  "deliver_at": "2026-12-28T19:30:00.000-06:00",
  "rrule": "FREQ=DAILY",
  "recurring_until": "2027-01-31",
  "voice_kind": "silent"
}
```

### Field rules (each verified by probe)

- `body` — string, required (blank → 422 `"Body can't be blank"`).
- `deliver_at` — string, required (blank → 422 `"Deliver at can't be blank"`).
  **Must be offset-aware ISO 8601** (`±HH:MM` or `Z`). Naive timestamps are
  stored as UTC, which is almost never what the user meant.
- `category_ids` — **array of integers** (the UI sends `map(Number)`).
  Recipients = family-member "profile" categories (the named people). An empty
  array must be OMITTED when `all_profiles: true`, or the create 422s
  (`"Category ids can't be blank"`-class errors).
- `device_ids` — **array of STRINGS**. Numeric device ids are silently dropped
  server-side: the create returns 200 but no device relationship is created and
  the message never renders. This silent-drop cost hours to find; do not
  "normalize" these to numbers.
- `all_profiles` / `all_devices` — booleans, ALWAYS present (even `false`).
  Hybrid shapes with missing booleans are accepted 200 but produce nudges that
  never render. `true` replaces the corresponding array (the app's
  "Everyone"/"All devices" toggles).
- `sender_category_id` — integer category id or `null` (the optional "From"
  attribution line). Always include the key.
- `rrule` — RRULE string or `null`. `recurring_until` — date string or `null`.
  Clearing a repeat = PATCH both to `null` (verified: `recurring` flips false).
- `voice_kind` — one of `kirk_voice` | `parent_voice` | `silent`. `silent` =
  no read-aloud. `null` or any other value → **HTTP 500** (not 422). Omitted
  defaults to `kirk_voice`.

## Response shapes

Create/edit echo a SINGLE object (`data` is an object, not an array):

```json
{"data": {"id": "555001", "type": "nudge", "attributes": {
  "id": 555001, "body": "Test message",
  "deliver_at": "2026-12-28T23:37:59.694Z",
  "rrule": null, "recurring_until": null, "recurring": false,
  "voice_kind": "kirk_voice", "recurring": false, "all_profiles": true,
  "all_devices": true, "audio_url": null
}, "relationships": {
  "categories": {"data": [{"id": "1234567", "type": "category"}, ...]},
  "sender_category": {"data": null},
  "devices": {"data": [{"id": "7654321", "type": "device"}]}
}}}
```

- `relationships.devices` is the binding proof: if it is absent/empty after a
  create, the targeting did not take.
- List responses use `data` as an ARRAY. Recurring nudges are expanded into
  per-occurrence rows that share the parent id.
- After delivery, the nudge disappears from the list (consumed) but the
  delivery ledger row persists.

## Delivery ledger (`nudge_deliveries`)

Each row: `nudge_id` (null for some legacy deliveries), `deliver_at`, `body`,
`voice_kind`, `sender_category_id`, `recipient_category_ids` (int array),
`target_device_ids` (int array), `all_profiles`, `all_devices`, `audio_url`,
`device_id`/`reaction`/timestamps on per-device rows.

## Behavioral facts (all verified live)

- `deliver_at` ≈ now → the delivery row is created **instantly** (same second)
  and the frame renders immediately with audio.
- Future `deliver_at` → the delivery row appears at due time.
- `DELETE /nudges/{id}` removes a recurring series **and all its future
  occurrences**; there is no instance-level delete.
- Deleting a due-but-undelivered nudge prevents delivery (correct).
- Nudges may take a few minutes to appear in some UI views after creation;
  the API list and the delivery ledger are current immediately.
- Business-rule errors come back 422/400 with human messages in
  `{"errors": [...]}` — surface them verbatim.

## Implementation notes

- Parse list responses as `{data: [rows]}` and create/edit echoes as
  `{data: {row}}` — using one decoder for both fails.
- Keep `audio_url` (`null` on text nudges; set on voice-note nudges — voice
  upload is a separate multipart flow, out of scope here).
- Do not reshape the JSON:API envelope beyond mapping `attributes` +
  `relationships.categories.data[].id` → recipient ids and
  `relationships.devices.data[].id` → bound device ids.

## Testing discipline

1. Reads first: list a window, note the before-state.
2. Create a probe with an obviously-labeled body ("PROBE: ..."), future
   `deliver_at` (+2 min), then verify: (a) create echo has
   `relationships.devices` populated when `device_ids` was sent, (b) the list
   shows it, (c) the delivery ledger shows a row at due time.
3. Edit → verify the changed field. Delete → verify the ledger/list.
4. Net-zero: never leave probe nudges scheduled. `delete` cleans recurring
   series whole.
5. If a created nudge never renders: check the delivery ledger first (no row =
   the delivery gate — almost always missing client headers), then the
   `devices` relationship (empty = wrong device_ids type).

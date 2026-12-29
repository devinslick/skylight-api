# Add the app's Messages (wire nudges) with the delivery-gate headers

The app's Messages feature — text that renders full-screen on a frame,
optionally read aloud; wire resource `nudges` — against the wire contract
verified on production on 2026-12-28 by byte-identical A/B probes (#2's spec
carries it under tag `messages`). Nouns follow the app's labels, so `messages`
now means Messages and the photo stream (wire `/messages`, the app's Photos
tab) moves to `photos`. That is a breaking rename of three methods.

## Summary

- **Messages surface:** `get_messages(after, before)` (both bounds required on
  the wire), `create_message` (person/device targeting, scheduling, `rrule` +
  `recurring_until`, read-aloud mode), `update_message` (flat PATCH; explicit
  nulls preserved — clearing a repeat sends both), `delete_message` (removes a
  recurring series whole), `get_message_deliveries` (the ledger of what
  actually rendered), the `message_row` flattening helper (attributes +
  relationships → `category_ids` / `device_ids` / `sender_category_id`) and
  the `MESSAGE_VOICE_*` constants. There is no `get_message` counterpart —
  no single-message GET exists on the wire.
- **The delivery gate:** every Messages route sends
  `User-Agent: SkylightMobile (web)`, `Skylight-Api-Version: 2026-12-14` and
  the web app's `Origin` / `Referer`; the same payload without them is
  accepted and never renders. Scoped through a per-request `extra_headers`
  override on `_request` / `_request_once`, carried through the 401 retry.
  Every other endpoint keeps the headers it is verified against.
- **Where the wire fails silently, the library refuses locally:**
  `category_ids` as integers, `device_ids` as strings (numeric ids are dropped
  server-side), both targeting flags always present and never beside the
  array they replace, an offset-aware `deliver_at` (a string sent byte-exact,
  or a timezone-aware `datetime`; naive refused), `voice_kind` in
  `{kirk_voice, parent_voice, silent}` (null is a 500).
- **Echo and list decode separately:** a create/edit echo is one `data`
  object, the list an array. The echo's `relationships.devices` comes back
  as `device_ids` — the binding proof; empty after a create that named
  devices means the targeting did not take.
- **Breaking:** `get_messages`, `get_message` and `delete_message` now address
  Messages; the photo feed they used to address moved to `get_photos`,
  `get_photo` and `delete_photo`. No alias is possible — the same name would
  address the wrong resource silently. The CHANGELOG carries it under
  Unreleased; the version bump is left to the release.
- **Tests:** 110 new in `tests/unit/test_messages.py` — the gate on every
  route and through the 401 retry, other routes keeping their own identity,
  exact bodies, every refusal, both echo shapes — plus the photo trio's
  rename pinned to the wire `/messages` feed. A mutation run of twelve
  realistic wrong implementations (gate unmerged or leaked onto every route,
  int `device_ids`, string `category_ids`, naive `deliver_at`, null voice,
  dropped PATCH nulls, an array echo decoded as a row, …) killed 12/12 with
  the source restored byte-identical. The conformance matrix is regenerated:
  the library covers 61 of the spec's 71 operations.
- **Docs:** README section; CHANGELOG Unreleased (Breaking + Added). The
  spec's Messages digest and conformance column already describe the surface.

## Reviewing

The gate scoping (`_MESSAGE_HEADERS` and the `extra_headers` plumbing), the
refusals in `create_message` — two of them are judgment calls: the contract
says `true` replaces the matching array, and the library goes further by
refusing a non-empty array beside the flag, because the flag would silently
win — and `message_row`.

## Not yet live-verified

The unit suite and the mutation run stand; the live check (create a
far-future silent probe → binding → list → edit → delete, and the render
proof through the ledger) is prepared as `skylight_api_live_check.py wait
--probe | --render` in the vault's `skylight` skill and needs a fresh MFA
code. The release stays held for it.

## Follow-ups

- skylight-cli's Messages routes: it PATCHes edits (a disputed spec row),
  lacks the ledger, and its docs still say nudges never render — the CLI
  audit against the spec.
- The integration has no Messages surface; it arrives with the SDK adoption.

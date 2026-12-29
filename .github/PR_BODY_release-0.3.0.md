# Release 0.3.0

Version bump only: `pyproject`, `__version__`, the version test, and the
CHANGELOG's Unreleased section dated. The content is #2 (the wire spec),
#3 (Messages) and #4 (the audit's settled facts).

## What 0.3.0 contains

- The app's Messages (wire `nudges`): `get_messages`, `create_message`,
  `update_message`, `delete_message`, `get_message_deliveries`, the
  `message_row` helper and the `MESSAGE_VOICE_*` constants, with the
  delivery-gate headers scoped to those routes.
- **Breaking:** the photo stream (wire `/messages`, the app's Photos tab)
  moved from `get_messages` / `get_message` / `delete_message` to
  `get_photos` / `get_photo` / `delete_photo`; `messages` now means
  Messages. No alias is possible.
- The wire spec as the repo's source of truth (`skills/skylight-api`),
  the generated conformance matrix, and the coverage tests that keep the
  library honest to the spec.

## Verification

CI green on #3 and #4 (lint, strict mypy, spec validation and the drift
check, tests on 3.11–3.14); a 12/12 mutation run on the Messages surface.
Live through this library on 2026-12-28: headless sign-in with the MFA
challenge answered in-process, token exchange and persistence; the
read-only checks; the Messages list and ledger with the gate headers
accepted; and a net-zero write cycle — create (silent, due a week out),
the echo's device binding, list, repeat set and cleared through
explicit-null PATCHes, delete, nothing left. Not run: the family-visible
render proof; the render half of the gate is proven on the wire by the
skylight-cli audit's ledger reads.

## After merge

Tag `v0.3.0` and cut the GitHub Release; PyPI publishes through trusted
publishing. The integration's SDK adoption vendors this tag.

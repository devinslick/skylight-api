# Recording a fact, promoting a status, running the checks

The spec leads. Code is checked against it; it is never edited to match a
client. These are the only ways `openapi.yaml` and the digests change.

## Status rules

| Status | Meaning | How it is earned |
|---|---|---|
| `verified-live` | exercised against production | a probe, dated, with its method in `x-skylight-verified` |
| `captured` | observed in the web app's own requests (HAR) | the capture's date; not re-probed |
| `inferred` | best-effort from sibling routes | say which siblings and what a 4xx would teach |
| `disputed` | clients disagree and no probe has settled it | name the probe that settles it |

Never promote a status without the probe that earned it. A status never moves
backwards silently either — if a probe contradicts a verified fact, the
operation becomes `disputed` with both claims in its notes until a second probe
decides.

## To record a probed fact

1. Find the operation in `references/openapi.yaml` (by path, or by
   `operationId` in `docs/conformance.md`). Update its `x-skylight-status`,
   `x-skylight-verified` (date + method) and `x-skylight-notes`; adjust the
   schema only if the wire shape itself changed. Edit the YAML directly —
   `openapi.yaml` is the only canonical artifact. Never regenerate it from
   fragment files: any fragments are an authoring leftover, and they drift
   from the committed file after the first direct edit.
2. Update the domain digest (`references/<domain>.md`) — the traps table and the
   testing section are what the next reader needs.
3. Regenerate the matrix whenever a client's behaviour changed — and always
   on the branch that changes what the LIBRARY requests: `python
   scripts/gen_conformance.py` (all three columns when the integration and
   skylight-cli checkouts are on disk; CI checks the library column against
   the branch's own source). A matrix committed on one branch fails the
   coverage test on a branch that added or renamed a request.
4. Run the checks and commit the three together:

       openapi-spec-validator skills/skylight-api/references/openapi.yaml   # .venv/bin/ when not activated
       python scripts/gen_conformance.py --check
       python -m pytest tests/unit/test_spec_coverage.py

   The coverage tests fail on an undated verified claim, a non-verified
   operation without notes, a library request the spec does not model, and a
   public library method that maps to no operation.

## To add an operation

Add the path/operation with status, date and notes before writing the client
call. Declare per-route headers as parameters (see the Messages gate). Request
bodies are FLAT unless proven otherwise — if the only evidence is a sibling
route, say `inferred` and let the 422 echo the payload.

Write the YAML so it loads as intended: quote every date in
`x-skylight-verified` (a bare `2026-01-01` loads as a date object, and the
coverage test wants a string), keep prose out of `{ }` flow mappings (a
`: ` or `,` inside a flow scalar splits it and the tail parses as a key —
use block style for anything with a description), and run
`openapi-spec-validator` before committing; it catches the structural ones.

## Writing a digest

A domain digest follows the Messages digest's shape — scope line with the
operationIds, status line, what the server does, request shapes with
synthetic ids, response shapes, a traps table (field / rule / failure),
behaviour, testing, open questions — and draws its facts from three places
only: the spec's notes, the vault `skylight` skill's wire references (history,
with identifiers to replace) and the clients' docstrings. When several
digests are due, delegate two agents at a time (the provider's cap), each
chartered with: the model digest as the template, the status rules above,
the synthetic-id map (categories 1234567, devices 7654321, frames 9999999,
lists 1111111, items 2222222, chores 3333333, recipes 4444444, rewards
6666666, events 7777777, messages 555001, uploads 8888888), a self-grep for
`[0-9]{6,}|@` before finishing, and an `unsourced_facts` field in its
result. Read that list before the digests: routes no client implements and
facts no source dates are the audit's find — new operations (marked
`captured` or `inferred`) or open questions.

## Household data

This repository is public. Ids in every example are synthetic
(`1234567` / `7654321` / `555001`); no frame, category, device, member or
email from a real household appears in the spec, the digests, the tests or
the matrix. A probe document copied in gets its ids substituted BY SCRIPT that
asserts each real id occurs before replacing it and that none survives
after — a header saying "synthetic ids only" does not make the examples so.
Before committing, grep the touched files for the known real ids and for
email addresses.

## What stays out of the spec

Entity and service design for the Home Assistant integration (its
`docs/design.md`), the CLI's noun/verb surface (its repo), and the operational
procedures — live-testing on the pod, releases, the credential helper — which
stay in the vault's `skylight` skill.

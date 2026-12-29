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
   schema only if the wire shape itself changed.
2. Update the domain digest (`references/<domain>.md`) — the traps table and the
   testing section are what the next reader needs.
3. If the fact came from a client's behaviour, regenerate the matrix:
   `python scripts/gen_conformance.py` (all three columns when the integration
   and skylight-cli checkouts are on disk; CI checks the library column).
4. Run the checks and commit the three together:

       openapi-spec-validator skills/skylight-api/references/openapi.yaml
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

## Household data

This repository is public. Ids in every example are synthetic
(`1234567` / `7654321` / `555001`); no frame, category, device, member or
email from a real household appears in the spec, the digests, the tests or
the matrix. Before committing, grep the touched files for the known real ids
and for email addresses.

## What stays out of the spec

Entity and service design for the Home Assistant integration (its
`docs/design.md`), the CLI's noun/verb surface (its repo), and the operational
procedures — live-testing on the pod, releases, the credential helper — which
stay in the vault's `skylight` skill.

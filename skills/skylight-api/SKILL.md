---
name: skylight-api
description: Use when working on the skylight_api Python SDK — client surfaces, auth/refresh, upload signing — or when a change touches any wire behavior it implements.
---

# skylight-api — the Python SDK

The wire's source of truth lives in
[skylight-community/skylight-openapi](https://github.com/skylight-community/skylight-openapi)
(rendered at <https://skylight-community.github.io/skylight-openapi/>):
`openapi.yaml`, per-domain digests in `docs/`, and the cross-client
conformance matrix. This library carries no copy of the spec —
`tests/unit/test_spec_coverage.py` checks every request it makes against a
pinned revision of that spec.

- **Read the operation in the spec** (and its domain digest) before changing
  code that builds a request, encodes a body, or parses a reply.
- **A wire change is spec-first.** PR the spec in skylight-openapi (its CI
  lints and previews it), then change this library, referencing the spec PR.
  When the spec pin moves, that is the same PR as the library change.
- **When the library and the spec disagree**, settle the fact with a dated
  live probe, record it in the spec first, then fix the library. Never bend
  the spec to match a client bug or a guess.
- The full protocol — provenance rules, digest discipline, verification
  checks — is the [AGENTS.md in
  skylight-openapi](https://github.com/skylight-community/skylight-openapi/blob/main/AGENTS.md);
  library usage is the README.

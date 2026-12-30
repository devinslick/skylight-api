---
name: skylight-api
description: Skylight wire contract (source of truth) and how to use it — openapi.yaml, per-domain digests, conformance matrix. Use when adding, changing or auditing a Skylight API call in any client (skylight_api library, HA integration, skylight-cli), or when a Skylight request succeeds but nothing happens.
tags: [homelab, skylight, smart-home, api, spec, standards]
---

# skylight-api — the Skylight wire contract

Repo-hosted at `/repos/skylight-api/skills/skylight-api` and the source of
truth for what `app.ourskylight.com` accepts and returns. Three clients are
checked against it — the `skylight_api` Python library (this repo), the
`skylight_calendar` Home Assistant integration, and `skylight-cli` — and none of
them defines it. Operational procedures (live-testing on the pod, releases, the
credential helper, frame-sleep experiments) stay in the vault's `skylight`
skill; this one is the wire.

## Start here

| You are… | Read |
|---|---|
| Adding or changing a Skylight call in any client | `references/openapi.yaml` — the operation's `x-skylight-notes` first, then its domain digest |
| Recording a fact you just probed, promoting a status, adding an operation | [contributing.md](contributing.md) — status rules, the checks to run, the public-repo rules |
| Auditing a client against the wire | `docs/conformance.md` in the repo (generated; per-client columns and stamps) |
| A request answers 200 but nothing happens | the domain digest's traps section, then [testing.md](testing.md) |
| Signing in, tokens, MFA, the OAuth grants | [auth.md](auth.md) |

## Digests

[auth](auth.md) · [calendar](calendar.md) (events, source calendars, categories)
· [chores](chores.md) · [lists](lists.md) · [devices](devices.md) (settings,
sleep, alarms) · [meals](meals.md) (sittings, slots, recipes) ·
[rewards](rewards.md) (stars, rewards, task box) · [photos](photos.md) (the
stream, upload) · [messages](messages.md) (the app's Messages; wire `nudges`;
the verbatim probe contract beside it) · [testing](testing.md) (the ledger and
probe discipline).

## Rules that hold everywhere

- The spec leads; code is checked against it. Status changes only with the
  probe that earned it, and every dated claim says when and how.
- Synthetic ids only in this repo — it is public. No household identifiers.
- Writes are flat unless the operation says otherwise; a JSON:API envelope on a
  flat route reads as blank fields. A 200 on an update proves nothing — re-GET.
- Default client identity: `Skylight-Api-Version: 2026-05-01` and a browser-grade
  User-Agent. The Messages routes add the delivery gate (`SkylightMobile (web)`,
  `2026-12-14`, Origin/Referer) — without it a Message is accepted and never
  renders.
- Ids are opaque `[A-Za-z0-9_-]` tokens; a request path is built from id-safe
  segments only.
- Nouns follow the app's labels in every client, never the wire slug: the
  app's Messages is `messages` (wire `nudges`) and the photo stream is `photos`
  (wire `/messages`). Name a new surface by what the app calls it.

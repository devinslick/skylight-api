# Rewards, stars and the Task Box — wire digest

The frame's **Rewards** (what stars buy), the **star balances** they are
spent from, and the **Task Box** (reusable chore templates with no date).
Spec operations: `getRewardPoints`, `adjustRewardPoints`, `listRewards`,
`createReward`, `updateReward`, `deleteReward`, `redeemReward`,
`unredeemReward` (`openapi.yaml`, tag `rewards`) and `listTaskBox`,
`createTaskBoxItem` (tag `taskbox`). Body-format history is the vault
`skylight` skill's `references/api-format-notes.md`.

Status: `getRewardPoints`, `listRewards`, `deleteReward` and `listTaskBox`
are **verified-live on 2026-12-15** (task box 2026-12-26);
`adjustRewardPoints` is **captured from the web app's Give stars sheet
2026-12-15** and applied live +1 / -1 through the integration; `redeemReward`
and `unredeemReward` are **captured 2026-12-15**; `createReward` and
`updateReward` are **INFERRED**; `createTaskBoxItem`, `updateTaskBoxItem`
and `deleteTaskBoxItem` settled **verified-live on 2026-12-29**
(skylight-cli audit: the create is FLAT — the modelled envelope answers
422 "Summary can't be blank"; PUT 200; DELETE 204). June 2026 facts are
marked by their month and listed under Open questions where they disagree.

## What the server does

- Stars are per member: a balance row per `category_id` with
  `current_point_balance` and `lifetime_points_earned` (verified 2026-12-15;
  key names captured June 2026). Stars move three ways — a chore completion
  earns them (`meta.reward_points` on the completions reply), a redemption
  spends `point_value`, and a give/take applies a signed delta to each
  `category_ids` member (spec). Taking stars away needs Calendar Plus on the
  Skylight side — without it the request is rejected (spec 2026-12-15; the
  app checks Plus before showing the take control, captured June 2026). Read
  `plus` from `GET /api/frames`, never from `/api/plus_access` (verified
  2026-12-15, tag `frames`).
- A reward belongs to exactly ONE member: the list returns one record per
  member per reward, duplicated across members rather than shared, each with
  a to-one `category` relationship (verified 2026-12-15). A reward for two
  children is two creates from one fan-out body, two rows, two ids. The list
  window also pulls in already-redeemed rewards (the web app passes a rolling
  30 days of both); the route is NOT revalidated — do not cache (verified
  2026-12-15).
- The Task Box is a pool of undated items (`summary`, `emoji_icon`,
  `routine`, `reward_points`) the frame pulls from when a chore is added
  ad hoc, assigning a day then (read verified 2026-12-26; the assignment
  behaviour from the integration's docstring, undated in source).

## Request shapes

Give / take stars — flat body, `category_ids` as STRINGS, a signed delta
applied to each member (captured 2026-12-15):

    POST /api/frames/9999999/reward_points
    {"category_ids": ["1234567"], "points": 1}      -- give
    {"category_ids": ["1234567"], "points": -1}     -- take away (needs Plus)

Create a reward — INFERRED: mirrors the confirmed chore create (flat,
`category_ids` as an array of strings). The field is `name`, not `summary`
(captured June 2026):

    POST /api/frames/9999999/rewards
    {"name": "PROBE: movie night", "point_value": 10, "description": null,
     "emoji_icon": null, "respawn_on_redemption": false, "category_ids": ["1234567"]}

Edit a reward — INFERRED flat PATCH; the web app's reward edit has not been
captured (spec):

    PATCH /api/frames/9999999/rewards/6666666
    {"point_value": 15}

Redeem — `category_id` is the redeeming member (captured 2026-12-15):

    POST /api/frames/9999999/rewards/6666666/redeem
    {"category_id": "1234567"}

Unredeem — an EMPTY JSON body (captured 2026-12-15):

    POST /api/frames/9999999/rewards/6666666/unredeem
    {}

Delete a reward — `DELETE /api/frames/9999999/rewards/6666666` (verified
2026-12-15, no body).

Add a Task Box item — **flat body, verified-live 2026-12-29** (skylight-cli:
the modelled envelope answers 422 "Summary can't be blank"; a flat
`points` key is silently ignored — the stars key is `reward_points`; `0` is
refused "must be greater than 0", so no stars is `null` — skylight_api
0.3.1, 2026-12-29):

    POST /api/frames/9999999/task_box/items
    {"summary": "PROBE: water plants", "emoji_icon": null,
     "routine": false, "reward_points": null}

Edit one — flat PUT, verified-live 2026-12-29 (200); delete — 204 empty
(2026-12-29). skylight-cli ships all three as `taskbox add` / `taskbox
edit` / `taskbox delete`.

The June 2026 matrix recorded this route as FLAT `{summary, reward_points}`
— see Open questions.

## Response shapes

Star balances (`getRewardPoints`): a BARE array
`[{category_id, current_point_balance, lifetime_points_earned}]` — settled
live 2026-12-29 through skylight_api (fifteen rows). The spec once declared
a JSON:API list here and 0.3.0's object-only reader raised on every real
reply; 0.3.1 reads the array and the spec now says so
(`RewardPointBalance`). The integration's reader accepts both shapes — a
bare row keyed by `category_id`, or a JSON:API row whose
`attributes.current_point_balance` hangs off
`relationships.category.data.id` (integration sensor, undated in source) —
which is why the integration never noticed. A decoder written for one shape
fails on the other.

Adjust reply: 200, the balance rows after the change (spec); the June 2026
capture did not record it.

Rewards list (verified 2026-12-15):

    {"data": [{"id": "6666666", "type": "reward",
               "attributes": {"name": "PROBE: movie night", "description": null, "point_value": 10,
                              "emoji_icon": null, "respawn_on_redemption": false,
                              "redeemed_at": null, "points": ...},
               "relationships": {"category": {"data": {"id": "1234567", "type": "category"}}}}]}

Reward create: the spec declares 201 with a single document; the June 2026
capture recorded `{data: [...]}` — a LIST, one row per member, like the chore
create. Redeem: 200, the redemption and the member's new balance; unredeem:
200, the reward after the refund (both spec); the June 2026 capture recorded
an empty body for both. Delete: 200, empty body; 404 on a gone id.

Task Box list (verified 2026-12-26): `{data: [{id, type: "task_box_item",
attributes: {summary, emoji_icon, routine, reward_points}}]}`.

## Traps that fail silently

| Field / Rule | Failure if broken |
|---|---|
| `summary` on a reward create | the field is `name` (captured June 2026) — a `summary` key is an unobserved key on an inferred route |
| `category_ids` as a scalar, or a `categories` to-many relationship | wrong key AND cardinality — a reward has a to-one `category` and is created per member (inferred, from the confirmed chore create) |
| reward create decoded as a single object, or as a list; `reward_points` read as `{data: [...]}` only, or as a bare array only | one of the two sources is wrong for each — decode defensively until the probes (spec vs June 2026) |
| negative `points` without Plus | rejected — 403 declared in the spec; the exact body is not recorded |
| redeeming past the balance | a legitimate server refusal with a human message ("Not enough points to redeem reward.") — surface it, never retry or work around (skylight-cli writing.md, exercised live) |
| a balance change that is not net zero | the family sees it — test +1 then -1 on your own profile, reading `current_point_balance` first (spec) |
| a JSON:API envelope on a flat route | blank fields — 422 on create, 200 changing nothing on update (verified 2026-12-15 on sibling routes; the Task Box create joined them 2026-12-29 — its modelled envelope answers 422) |
| a `points` key on a Task Box create | silently ignored — the wire key is `reward_points` (verified 2026-12-29, create echo) |
| a 200 on a reward edit | proves nothing — re-GET and compare (spec rule) |
| `GET /api/frames/{fid}/rewards/points` or `/star_balances` | 404 — the balance route is `reward_points` (captured June 2026); do not retry the wrong paths |

## Behaviour

- Redeeming reduces `current_point_balance` by `point_value`; unredeeming
  refunds the points to the redeeming member and clears `redeemed_at`
  (captured 2026-12-15).
- A reward edit through the integration is a PATCH (inferred); the June 2026
  matrix lists the reward edit as a PUT — unresolved.

## Testing this domain

1. Read balances first — `GET reward_points`; note `current_point_balance`
   per member, yours in particular — the before-state every star test is
   judged against.
2. Give +1 to your own profile → re-read → +1. Take -1 → re-read → the
   original number. Net zero; the give is the only star write that needs no
   Plus pre-check.
3. Create a `PROBE:` reward on your own profile with the inferred body. On a
   422, read the echoed payload and the `errors` body and correct from them;
   then list the window and count rows per member.
4. Redeem the probe → balance drops by `point_value`, `redeemed_at` set;
   unredeem → refunded, `redeemed_at` null. Net zero again.
5. PATCH the probe's `point_value` → re-GET; a 200 alone is not the proof.
6. Delete the probe → gone from the window.
7. Task Box: list first (note ids). Create a `PROBE:` item with the modelled
   envelope; if it 422s, send the flat `{summary, reward_points}` shape and
   record which landed. The spec has NO task box delete — a probe item stays
   until a delete route is found, so create one only if that is acceptable.

## Open questions

- `getRewardPoints` shape: JSON:API list (spec) vs bare array (June 2026).
- Reward create reply: single document, 201 (spec) vs `{data: [...]}` list
  (June 2026); the status code is not pinned by a probe either way.
- `createReward` / `updateReward` are inferred; the edit verb is PATCH in
  the spec and integration, PUT in the June 2026 matrix. Capture the web
  app creating and editing a reward.
- Redeem body: flat `{"category_id"}` (spec) vs `{data: {attributes:
  {category_id}}}` (June 2026); redeem/unredeem reply: a document (spec) vs
  empty (June 2026).
- Task Box create: envelope (spec, unverified) vs flat (June 2026); and the
  item PUT / DELETE routes `/task_box/items/{id}` the June 2026 matrix lists
  have no operations in the spec.
- What `respawn_on_redemption` changes on redeem (the reward reappears? at
  what point value?); reward attribute `label` vs `name` — the spec lists
  both; the 403 body on a take without Plus.

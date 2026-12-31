# Chores — wire digest

The frame's **Chores**: day-scoped assignments, one per family member, that
earn star points when ticked. Spec operations: `listChores`, `createChores`,
`updateChore`, `setChoreCompletion`, `deleteChore` (`openapi.yaml`, tag
`chores`). The recurring-chore internals behind this page are the vault
`skylight` skill's `references/recurring-chores-investigation.md` and
`references/api-format-notes.md`; the composite-id parser is the
integration's `chore_ids.py`.

Status: `listChores`, `deleteChore` and `setChoreCompletion` are
**verified-live on 2026-12-15** (completion in both directions;
`instance_time` 422 pinned 2026-12); `deleteChore` is additionally
**verified-live 2026-12-31** with the full `apply_to` matrix (live probe,
skylight_calendar#95); `createChores` is **verified-live
2026-12-15** (web app shape), **2026-12-22** (`start: null` creates an
undated chore) and **2026-12-31** (recurring create rules); `updateChore`'s
shape is **bundle-mined 2026-12-31** (the app's own code), still not
wire-verified. Facts from the June 2026 investigation are marked by their
month and listed under Open questions where they disagree with the spec.

## What the server does

- No singular create route: `POST /chores` answers `422 Category is required`
  however the category is passed; the only create is `chores/create_multiple`,
  which fans out ONE chore per `category_ids` member (verified 2026-12-15).
- The feed lists a recurring chore once per occurrence under a composite id:
  `<series>-YYYY-MM-DD` for an all-day chore, `<series>-YYYY-MM-DD-HHMM` for
  one scheduled at a time of day; a one-off chore keeps the bare series id
  (verified 2026-12-15; id shapes from the integration's `chore_ids.py`,
  undated in source). Every chore route is keyed on the SERIES id alone — the
  suffix becomes `instance_date` / `instance_time` in the completion body.
- Completion is a state on a sub-resource, not a field on the chore: the same
  PUT on `chores/{series}/completions` with `status: complete` or `pending`
  (verified 2026-12-15, both directions).
- Up-for-grabs chores (no assignee) are missing from the feed without
  `include_up_for_grabs=true`, and from every per-member list; delete is the
  only way to remove one (verified 2026-12-15).
- The feed can OMIT a just-written row for seconds and bring it back a
  minute later — fold a write into the local view, never refresh at once (verified 2026-12-15).

## Request shapes

List — `after` / `before` required dates; `include_late=true` pulls overdue rows (verified 2026-12-15):

    GET /api/frames/9999999/chores?after=2027-01-04&before=2027-01-05&include_late=true&include_up_for_grabs=true

Create — flat body, EVERY key sent, nulls included (the app's known-good
payload, captured 2026-12-15); `category_ids` are strings, one chore per
member; `status`, `reward_points` and `emoji_icon` are never sent on create —
do not add unobserved keys. Undated one-off chore (verified 2026-12-22):

    POST /api/frames/9999999/chores/create_multiple
    {"start": null, "up_for_grabs": false, "routine": false, "start_time": null,
     "recurrence_set": null, "renewal_interval": null, "renewal_unit": null,
     "recurring_until": null, "summary": "PROBE: wipe table",
     "description": null, "category_ids": ["1234567"]}

Recurring, dated — the schedule is `recurrence_set` as an ARRAY of RRULE
lines with `recurring_until` bounding it. The server rejects the other repeat
mechanism alongside it — `422 {"errors": {"base": ["a chore cannot repeat on
both a schedule and after completion"]}}` when `renewal_interval` /
`renewal_unit` are non-null, `422 {"errors": {"start_time": ["must be
blank"]}}` when `start_time` accompanies `recurrence_set`, and `422
{"errors": {"recurrence_set": ["BYHOUR not allowed for non-routine chores"]}}`
for BYHOUR while `routine: false` (all verified 2026-12-31). The 2026-06-04
payload that paired `start_time: "07:00"` with renewal fields is refused by
the current server; a feed row showing `BYHOUR=7` belongs to a routine chore.
The verified recurring create:

    {"start": "2027-01-04", "up_for_grabs": false, "routine": false, "start_time": null,
     "recurrence_set": ["RRULE:FREQ=DAILY;INTERVAL=1"], "renewal_interval": null,
     "renewal_unit": null, "recurring_until": "2027-03-31",
     "summary": "PROBE: feed cat", "description": null, "category_ids": ["1234567"]}

Complete an occurrence — `chore_id` in the path is the bare SERIES id;
`instance_date` picks WHICH occurrence and `completed_on` records WHEN, neither
defaulted for the caller's local date (verified 2026-12-15):

    PUT /api/frames/9999999/chores/3333333/completions
    {"status": "complete", "instance_date": "2027-01-04", "instance_time": "07:00",
     "completed_on": "2027-01-04"}

Bare-id chore — OMIT `instance_date` even when the chore has a `start` date:
`{"status": "complete", "completed_on": "2027-01-04"}`. Up-for-grabs credit:
add `"category_id": "1234567"`. Un-tick — the same PUT with `pending` and no
`completed_on` (all verified 2026-12-15):

    {"status": "pending", "instance_date": "2027-01-04", "instance_time": "07:00"}

Edit a chore's own fields — flat PUT (bundle-mined 2026-12-31: the app sends
the chore fields plus `apply_to`, `apply_to_profiles`, `category_ids`,
`after`, `before` on the same flat body; not wire-verified); completion is not
editable here (spec). Delete — see the Delete semantics section below; the
integration's no-body DELETE works only on one-time chores (verified
2026-12-15; recurring answers 400, verified 2026-12-31):

    PUT /api/frames/9999999/chores/3333333
    {"summary": "PROBE: feed cat, renamed"}
    DELETE /api/frames/9999999/chores/3333333

## Delete semantics (wire-verified 2026-12-31, skylight_calendar#95)

`DELETE /chores/{chore_id}` — the id form and `apply_to` TOGETHER pick the
scope. The value enum is `one` | `future` | `all` (bundle-mined from the web
app's `ScheduledItemUpdateApplyTo`: This→`one`, Future→`future`, All→`all`;
the values the spec carried before — `this`, `this_and_future` — do not exist
on the wire and answer `400 "you must have a valid value for apply_to"`):

| id form | body | result |
|---|---|---|
| bare, one-time | none | 200, deleted (also verified 2026-12-15) |
| bare, one-time | any apply_to | 400 `one-time chores should not have a value for apply_to` |
| bare, recurring | none | 400 `you must have a valid value for apply_to` — skylight_calendar#95's bug |
| bare, recurring | `"all"` | 200, whole series gone |
| bare, recurring | `"future"` | 200, whole series gone (anchor-and-future; the anchor is the series start) |
| bare, recurring | `"one"` | 200 but a NO-OP — nothing changes (acceptance ≠ effect) |
| composite, recurring | none | 400 `you must have a valid value for apply_to` |
| composite, recurring | `"one"` | 200, ONLY that occurrence goes (the app's delete-this-occurrence) |
| composite, recurring | `"future"` | 200, that occurrence and every later one |
| composite, recurring | `"all"` | 200, whole series gone |

`apply_to_profiles` (`"all"` or a profile id) appears in the app's body for
linked tasks only and is optional server-side — the whole matrix ran without
it and succeeded. A bulk route exists: `DELETE /chores/destroy_multiple` with
`{ids: [...]}` (bundle-mined, not wire-verified). Delete answers 200 with an
empty body; 404 on a gone id (2026-12-15; the sweep re-delete 2026-12-31).

## Response shapes

Feed row — the assignee is NOT in `attributes`; it is
`relationships.category.data.id` (captured June 2026; verified 2026-12-15):

    {"id": "3333333-2027-01-04-0700", "type": "chore",
     "attributes": {"summary": "PROBE: feed cat", "status": "pending", "start": "2027-01-04",
                    "start_time": "07:00", "reward_points": 2, "recurring": true, "routine": false,
                    "recurrence_set": ["RRULE:FREQ=DAILY;INTERVAL=1;BYHOUR=7"], "dates": [...],
                    "instances": [...], "up_for_grabs": false, "linked_to_profile": true,
                    "completed_on": null, "completed_at": null},
     "relationships": {"category": {"data": {"id": "1234567", "type": "category"}},
                       "completed_category": {"data": null}, "linked_task_group": {"data": null}}}

Create reply: a list of created rows (`{data: [...]}`) — the exact status
code is not pinned by a probe (spec); the 2026-12-22 undated probe saw 200.
Completion reply: `{data: {...chore...}, meta: {reward_points,
milestones_achieved}}` — `milestones_achieved` is an ARRAY (`[]` when none),
never a scalar; a typed decoder reading it as an integer fails the whole
reply (captured June 2026).

## Traps that fail silently

| Field / Rule | Failure if broken |
|---|---|
| `include_up_for_grabs` omitted | unclaimed chores are missing from the feed entirely — no error (verified 2026-12-15) |
| composite occurrence id used in a completion or update URL | those routes are keyed on the series id; the suffix becomes `instance_date` / `instance_time` (`chore_ids.py`, undated in source) — only the DELETE route accepts the composite id, and only with `apply_to` (verified 2026-12-31) |
| recurring DELETE with no body | `400 you must have a valid value for apply_to` (verified 2026-12-31, #95) — loud |
| `apply_to` value `this` or `this_and_future` | not wire values — `400 you must have a valid value for apply_to` (verified 2026-12-31); the enum is `one` / `future` / `all` |
| bare series id with `apply_to: "one"` | 200 but a NO-OP — the occurrence is unnamed and nothing changes; re-list before believing it (verified 2026-12-31) |
| `start_time` beside `recurrence_set` on create | `422 {"errors": {"start_time": ["must be blank"]}}`; renewal fields beside it: `422 {"errors": {"base": ["a chore cannot repeat on both a schedule and after completion"]}}` (verified 2026-12-31) |
| `BYHOUR` in `recurrence_set` while `routine: false` | `422 {"errors": {"recurrence_set": ["BYHOUR not allowed for non-routine chores"]}}` (verified 2026-12-31) |
| `status` literal `completed` | a chore's finished state is `complete`; the list-item spelling left a chore un-ticked with no error (integration docstrings, undated in source) |
| `completed_on` derived from UTC | a late-evening tick is filed under tomorrow — accepted, wrong date (verified 2026-12-15) |
| `instance_time` omitted on an HHMM occurrence | `422 instance_time can't be blank` (verified 2026-12, issue 18) — loud |
| `instance_date` sent on a bare-id chore | must be omitted (spec); the failure when sent is not recorded |
| `category_id` on a chore that already has an assignee | `422 {"errors": {"category_id": ["must be blank"]}}` (captured June 2026) — loud |
| `routine: true` on create | HTTP 500 (captured 2026-06-04) |
| `category_ids` as a scalar | must be an array (captured 2026-06-04) |
| `status`, `reward_points`, `emoji_icon` added on create | unobserved keys on a known-good payload — do not (spec) |
| `milestones_achieved` decoded as a number | the whole completion reply fails to decode (captured June 2026) |
| a refresh right after a write | the row may be absent for seconds and return a minute later — fold the write into the local view (verified 2026-12-15) |
| reading doneness from `status` alone | a recurring occurrence can carry `completed_on` / `completed_at` without the parent's status changing (integration docstring, undated in source) |
| a JSON:API envelope on create | reads as blank fields, 422 (spec rule, verified 2026-12-15) |

## Behaviour

- `start: null` creates an undated chore: 200, and the dated feed returns the
  row with `start: null`, with or without a renewal schedule (verified
  2026-12-22). `None` out means "no date", never "today".
- An on-demand (undated) chore ACQUIRES an instance date by being completed —
  un-ticking it passes the date that completing it created, and clears
  `completed_on`, `completed_at` and `completed_category` (integration
  docstring undated in source; the clear verified 2026-12-15). Whether it
  refunds the points the completion earned is not recorded anywhere.
- Delete answers 200 with an empty body, 404 on a gone id (verified
  2026-12-15; the sweep re-delete 2026-12-31). An up-for-grabs chore is
  removed only through it. Scope is picked by the id form + `apply_to`
  together — see the Delete semantics section.
- The feed is NOT revalidated by the web app — do not cache (spec).

## Testing this domain

1. Reads first — list a window with `include_late` and `include_up_for_grabs`,
   note the before-state keyed by SERIES id (split every composite id).
2. Create a `PROBE:` chore assigned to your own profile; read it back and
   expect the transient omission — re-list after a minute before judging.
3. Completion round-trip on the probe: complete → re-read `completed_on` /
   `completed_at` and the `meta`; un-tick → both null. Read the star balance
   (`GET reward_points`) before, between and after — the completion earns
   points, and the un-tick's effect on them is the open question.
4. Timed occurrence: create with `start_time`, complete WITHOUT
   `instance_time` (expect the 422 and read its message), then WITH it.
5. Edit the probe's summary (inferred route) → re-GET; a 4xx echoes the
   payload — correct from the body, never by guessing twice. Delete the probe
   → gone from the feed; sweep stranded `PROBE:` rows by listing first. The
   chore chart is family-visible: keep probes on your own profile and
   short-lived.

## Open questions

- `include_up_for_grabs`: the spec (2026-12-15) says send it; the June 2026
  notes say the live API refused it with `422 {"errors":
  {"include_up_for_grabs": ["must be supported by API version"]}}` — an
  API-version gate the current header may satisfy.
- `updateChore` body: the web app's own code (bundle-mined 2026-12-31) sends a
  FLAT body — chore fields plus `apply_to`, `apply_to_profiles`,
  `category_ids`, `after`, `before` — not the JSON:API wrapper the June 2026
  matrix claimed; still not wire-verified.
- `apply_to_profiles` values: bundle shows `'all'` or a profile id, sent only
  for linked tasks; the server accepted its absence across the whole delete
  matrix (2026-12-31). Whether it scopes linked-task deletes the way the
  app's analytics strings suggest is not wire-verified.
- `POST /chores`: spec says 422 Category is required; June 2026 saw it accept
  and silently ignore recurrence fields (200). Whether an un-tick refunds the
  points the completion earned; the failure when `instance_date` is sent on a
  bare-id chore.

# Lists — wire digest

The frame's **Lists**: shopping and to-do lists, each a label, a kind and a
palette colour, with flat items that can be ticked. Spec operations:
`listLists`, `createList`, `getList`, `updateList`, `updateListPatch`,
`deleteList`, `addListItem`, `updateListItem`, `updateListItemPatch`,
`deleteListItem` (`openapi.yaml`, tag `lists`). Body-format history is the
vault `skylight` skill's `references/api-format-notes.md`.

Status: every operation is **verified-live on 2026-12-15** (create also
2026-12-23, empty kind or color refused; `addListItem` captured from the web
app and created live through the integration) EXCEPT `updateListItem`, which
is **disputed**, and `updateListPatch` / `updateListItemPatch`, which are
**disputed** alternative verbs. Facts from the June 2026 capture are marked
by their month.

## What the server does

- Two kinds of list — `shopping` and `to_do` — each with a `label` and a
  `color`. The collection route returns list headers only (label, kind,
  color); a list's items come from the detail route with
  `include=list_items`, as `included` rows of type `list_item` (verified
  2026-12-15).
- An item carries `label`, `status` (`pending` / `completed`) and `position`;
  a completed item also reads `completed_at` / `completed_on` on the feed
  (verified 2026-12-15; status/position keys from the integration's
  coordinator, undated in source). A list item's finished state is the
  literal `completed` — a chore's is `complete`; the two resources differ.
- The lists route is NOT revalidated by the web app (no `If-None-Match`
  observed) — do not cache (verified 2026-12-15).
- Deleting a list deletes its items (verified 2026-12-15).

## Request shapes

Create a list — flat body; `label`, `kind` and `color` are ALL required.
`color` is a palette hex from `/api/colors` (`#2178AF` is a known-good
default) (verified 2026-12-15; empty kind/color refused 2026-12-23):

    POST /api/frames/9999999/lists
    {"label": "PROBE list", "kind": "to_do", "color": "#2178AF"}

Rename or recolor — flat PUT, only the keys sent change (verified 2026-12-15):

    PUT /api/frames/9999999/lists/1111111
    {"label": "PROBE list, renamed"}

Read a list with its items — `GET /api/frames/9999999/lists/1111111?include=list_items`
(verified 2026-12-15).

Add an item — flat body (captured 2026-12-15; created live through the
integration):

    POST /api/frames/9999999/lists/1111111/list_items
    {"label": "PROBE: milk"}

Edit an item — flat PUT. The completion key is `status`
(`"completed"` / `"pending"`), the value the integration writes and the
feed carries; a `completed: true` key is ignored — an unknown field, not a
refusal — which is skylight-cli's dropped tick (spec `updateListItem`,
verified-live 2026-12-28; body from the integration's `todo.py`):

    PUT /api/frames/9999999/lists/1111111/list_items/2222222
    {"status": "completed"}        -- tick, the integration's shape
    {"status": "pending"}          -- reopen
    {"label": "PROBE: oat milk"}   -- rename only

skylight-cli sends `{"completed": true}` through PATCH and the flag is
silently dropped: 200, the label lands, `completed` never does (2026-12-28,
per the spec). The write shape that carries completion is THE open probe
(see Testing and Open questions).

Delete an item — `DELETE /api/frames/9999999/lists/1111111/list_items/2222222`;
delete a list — `DELETE /api/frames/9999999/lists/1111111` (both verified
2026-12-15, no body).

## Response shapes

Lists (verified 2026-12-15):

    {"data": [{"id": "1111111", "type": "list",
               "attributes": {"label": "PROBE list", "kind": "to_do", "color": "#2178AF"},
               "relationships": {...}}]}

Create: 201, `{data: {id: "1111111", type, attributes: {label, kind, color}}}`.
Update: 200, `{data: {...}}` carrying the applied attributes — re-read before
trusting it. Detail with items:

    {"data": {"id": "1111111", "type": "list", "attributes": {...}},
     "included": [{"id": "2222222", "type": "list_item",
                   "attributes": {"label": "PROBE: milk", "status": "pending",
                                  "position": 0, "completed_at": null, "completed_on": null}}]}

Add item: 201, `{data: {id: "2222222", type: "list_item", attributes: {...}}}`.
Item update: 200, `{data: {...}}` — the echo's status is not proof; re-GET.

## Traps that fail silently

| Field / Rule | Failure if broken |
|---|---|
| a JSON:API envelope on create | reads as blank fields — `422 Label can't be blank / Kind can't be blank / Color can't be blank, Color is invalid` (verified 2026-12-15) |
| a JSON:API envelope on list PUT | **200 and nothing changes** — a rename silently no-ops (verified 2026-12-15) |
| `color` missing, null or empty | `422 Color is invalid` (verified 2026-12-15 and 2026-12-23) |
| `kind` missing | 422 (verified 2026-12-23) |
| `kind` outside `shopping` / `to_do` | HTTP 500, not a 422 (captured June 2026) |
| an off-palette hex on UPDATE | accepted — palette validation is a UX choice, not a wire rule (captured June 2026) |
| `completed: true` on an item edit | 200, label lands, completion never does — at least through skylight-cli's PATCH write (2026-12-28); disputed |
| a list whose detail fetch failed | absent from a client's view WITHOUT being deleted — never read "missing from this poll" as "gone" (spec 2026-12-15; integration coordinator, undated in source) |
| an empty-body 200 on the lists route | parses to `{}` and reads as "the frame has no lists" — fail the read instead (integration coordinator, undated in source) |
| reading the name from `attributes.name` | the name is `attributes.label` (captured June 2026) |
| `status` spelled `complete` on an item | an item uses `completed`; the chore spelling is the other resource's (integration docstrings, undated in source) |
| PATCH as the edit verb | unproven for both lists and items — a wrong verb would drop a write as silently as a wrong body (spec, disputed) |

## Behaviour

- Items arrive as `included` rows — filter on `type == "list_item"`; the
  detail document's `data` is the list itself (verified 2026-12-15).
- A ticked item reads `completed_at` / `completed_on`; reopening clears them
  (spec 2026-12-15 for the read; the clear is the integration's write
  path, undated in source).
- Delete list or item: 200 with an empty body; 404 on a gone id (verified
  2026-12-15).
- The palette (`/api/colors`, 20 entries, verified 2026-12-15) is
  account-wide and cacheable; the lists route is not.

## Testing this domain

1. Reads first — list the lists, then each with `include=list_items`; note the
   before-state (ids, labels, statuses, positions).
2. Create a `PROBE list` with a palette hex; verify the echo; add two `PROBE:`
   items; re-read the detail and check the `included` rows and positions.
3. The completion probe (the open one), on the same item, reading back after
   each write: (a) `{"status": "completed"}` via PUT — expect `completed_at` /
   `completed_on` set; (b) `{"status": "pending"}` — expect them cleared;
   (c) `{"completed": true}` via PUT, then via PATCH — record status code and
   whether the flag lands. Then capture the web app ticking an item (HAR of
   the request body and verb) and record that shape in the spec.
4. Rename via PUT → re-GET; then try PATCH on the list → record the status
   and whether the label changed (settles `updateListPatch`).
5. Net-zero: delete the items, then the `PROBE list`; sweep stranded
   `PROBE` rows by listing first. A list is family-visible on the frame's
   list view — keep the label obvious and the lifetime short.

## Open questions

- The completion key is settled (`status`, see above). What stays open is
  the verb: `updateListPatch` and `updateListItemPatch` — whether the server
  accepts PATCH at all on these routes, which only skylight-cli sends. The
  probe is a PATCH with `{"status": "completed"}` followed by a re-GET; the
  HAR of the web app ticking an item would show the body the app itself sends.
- Item create/update body: the spec says flat `{label}` (created live through
  the integration); the June 2026 matrix lists list-item POST/PUT as
  JSON:API. Is the envelope also accepted, or was the June note wrong?
- Whether `due_date` is accepted on an item update — in the spec schema, no
  probe recorded.
- Whether an out-of-enum `kind` still answers 500 on the current API version.

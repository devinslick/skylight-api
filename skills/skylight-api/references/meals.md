# Meals — wire digest

The frame's **Meals**: the recipe box, the meal slots (Breakfast, Lunch,
Dinner, Snack) and the sittings that put a recipe — or nothing — into a slot
on a date. Spec operations: `listMealSittings`, `createMealSitting`,
`listMealCategories`, `listRecipes`, `createRecipe`, `getRecipe`,
`updateRecipe`, `deleteRecipe`, `addRecipeToGroceryList` (`openapi.yaml`,
tag `meals`). Body-format history is the vault `skylight` skill's
`references/api-format-notes.md`.

Status: `listMealSittings` verified-live 2026-12-15; `createMealSitting`
verified-live 2026-12-15 (web app) and 2026-12-28 (the array-shaped reply);
`listMealCategories` verified-live 2026-12-15 and 2026-12-26; `listRecipes`
verified-live 2026-12-27 and 2026-12-28; `createRecipe` verified-live
2026-12-28; `getRecipe` verified-live 2026-12-26; `updateRecipe`,
`deleteRecipe` and `addRecipeToGroceryList` **captured from the web app
2026-12-15**. Facts from the June 2026 capture are marked by their month and
listed under Open questions where they disagree with the spec.

## What the server does

- Slots (`listMealCategories`): a small fixed set whose display name is
  `attributes.label` — NOT `name` — with `position` and `emoji_icon` — not
  `icon` (verified 2026-12-26). A decoder keyed on `name` / `icon` prints blank
  slot names (skylight-cli v0.4.1, 2026-12-26).
- Sittings (`listMealSittings`): one row per slot per date, optionally linked
  to a recipe. Each sitting carries `meal_category_id`; the slot's label is on
  the `included` `meal_category` row — join it, never print a bare id
  (verified 2026-12-15). The row's attributes carry `summary`, `description`,
  `note`, `rrule`, `draft`, `recurring`, `instances` and NO date attribute;
  the serving date is the query window (captured June 2026).
- The recipe box (`listRecipes`): rows with a to-one
  `relationships.meal_category.data`; `include=meal_category` brings the slot
  rows into `included` for their labels. An empty box is an empty `data`
  array (verified 2026-12-27).
- `addRecipeToGroceryList` pushes a recipe's ingredients onto the frame's
  DEFAULT grocery list as new items; the response is the updated list
  document (captured 2026-12-15).
- Deleting a recipe leaves a sitting's slot in place (captured 2026-12-15).

## Request shapes

Schedule a sitting — flat body; **the recipe is required** (2026-12-29,
skylight-cli audit: omitting `meal_recipe_id` answers 422
`meal_recipe can't be blank` — the captured block-the-slot shape did not
reproduce; a sent `summary` is refused with `must be blank`, it is derived
from the recipe). Slot ids are synthetic here:

    POST /api/frames/9999999/meals/sittings
    {"date": "2027-01-08", "meal_category_id": "555003", "meal_recipe_id": "4444444"}

The web app's captured sitting body also carried `summary`, `description`,
`note: ""`, `rrule: null` and `saveToRecipeBox: false` (captured June 2026);
the spec models only the three keys above.

Create a recipe — flat body; `description` is sent even when `null`;
`meal_category_id` is treated as REQUIRED (the app and skylight-cli always
send it; a categoryless create was refused in a live smoke, skylight-cli
v0.4.0) (verified 2026-12-28):

    POST /api/frames/9999999/meals/recipes
    {"summary": "PROBE: lemon soup", "description": "Ingredients:\n- 1 lemon\n- 2 cups stock",
     "meal_category_id": "555003"}

Edit a recipe — flat PATCH, only the keys sent change. The web app's recipe
edit is a PATCH — unlike lists and calendar events, which it edits with a
PUT (captured 2026-12-15):

    PATCH /api/frames/9999999/meals/recipes/4444444
    {"summary": "PROBE: lemon soup, revised"}

Delete a recipe — `DELETE /api/frames/9999999/meals/recipes/4444444`
(captured 2026-12-15; the June 2026 capture also sent the query parameter
`apply_to_sittings=`, an empty string, and called it required). Push to the
grocery list — an EMPTY JSON body (captured 2026-12-15):

    POST /api/frames/9999999/meals/recipes/4444444/add_to_grocery_list
    {}

Reads: `GET .../meals/sittings?date_min=…&date_max=…&include=meal_category,meal_recipe`
(`date_min` / `date_max` required, verified 2026-12-15);
`GET .../meals/recipes?include=meal_category` (2026-12-27);
`GET .../meals/recipes/4444444` (2026-12-26); `GET .../meals/categories` (2026-12-15).

## Response shapes

Sittings — `{data: [...], included: [...]}`; the `included` rows are the
`meal_category` and `meal_recipe` records. Row attribute names captured
June 2026; relationship ids per spec (verified 2026-12-15):

    {"data": [{"id": "555004", "type": "meal_sitting",
               "attributes": {"summary": "PROBE: lemon soup", "description": null, "note": null,
                              "rrule": null, "draft": false, "recurring": false, "instances": [...],
                              "meal_category_id": "555003", "meal_recipe_id": "4444444"},
               "relationships": {"meal_category": {"data": {"id": "555003", "type": "meal_category"}},
                                 "meal_recipe": {"data": {"id": "4444444", "type": "meal_recipe"}}}}],
     "included": [{"id": "555003", "type": "meal_category", "attributes": {"label": "Dinner", "position": 3}},
                  {"id": "4444444", "type": "meal_recipe", "attributes": {"summary": "PROBE: lemon soup"}}]}

Sitting create reply: 201, a JSON:API document whose `data` is a
ONE-ELEMENT ARRAY — unlike a recipe create (verified 2026-12-28). The June
2026 capture read it as a bare top-level list `[{id, type, attributes}]`.

Slots: `{data: [{id: "555003", type: "meal_category", attributes: {label:
"Dinner", position: 3, emoji_icon: "...", color, enabled}}]}` — `label`,
`position`, `emoji_icon` verified 2026-12-26; `color` and `enabled`
captured June 2026. A missing `enabled` flag means enabled; only an explicit
`false` disables (captured June 2026).

Recipes: `{data: [{id: "4444444", type: "meal_recipe", attributes: {summary,
description}, relationships: {meal_category: {data: {id: "555003",
type: "meal_category"}}}}], included: [{id: "555003", type: "meal_category",
attributes: {label: "Dinner"}}]}` (verified 2026-12-27).

Recipe create: 201 with ONE `data` object (verified 2026-12-28). A blank
`summary` is a 422 whose `errors` is an OBJECT KEYED BY FIELD — not the array
the Messages routes answer (verified 2026-12-28). Grocery push: 200, the
updated list document (captured 2026-12-15).

## Traps that fail silently

| Field / Rule | Failure if broken |
|---|---|
| slot name read from `attributes.name` | blank slot names — the key is `label` (verified 2026-12-26) |
| slot icon read from `attributes.icon` | missing — the key is `emoji_icon` (verified 2026-12-26) |
| `enabled` absent on a slot row | the slot is ENABLED — only an explicit `false` disables (captured June 2026) |
| sitting create reply decoded as `data` object | decode fails — `data` is a one-element array (verified 2026-12-28) |
| recipe create reply decoded as `data` array | decode fails — `data` is one object (verified 2026-12-28) |
| blank `summary` on a recipe | `422` with `errors` keyed by field — a decoder expecting the Messages-style array reads it as "no errors" (verified 2026-12-28) |
| `meal_category_id` omitted on a recipe create | refused — `400 {"message": "API version does not support categoryless recipes."}` (captured June 2026); the spec says only "refused" (live smoke, v0.4.0) |
| a sitting's date read from its attributes | nothing there — the date is the query window (captured June 2026) |
| `meal_category_id` printed without the join | a bare id instead of "Dinner" — join against the page's own `included` rows (skylight-cli v0.4.1, 2026-12-26) |
| `GET/PUT/DELETE .../meals/sittings/{id}` | 404 always — not routed (captured June 2026); there is no sitting detail route in the spec |
| a JSON:API envelope on a sitting or recipe create | reads as blank fields, 422 (spec rule, verified 2026-12-15 on sibling routes) |

## Behaviour

- Recipe edit is PATCH (captured 2026-12-15); lists and calendar events are
  edited with PUT — do not share one verb helper across the three.
- A sitting keeps its slot when its recipe is deleted (captured 2026-12-15).
- Recipe delete answers 200 with an empty body; 404 on a gone id (captured
  2026-12-15).
- Slot enable/disable: `PATCH .../meals/categories/{id}` with a flat
  `{"enabled": false}` is wire-proven (captured June 2026) but has no
  operation in the spec.
- Sitting edits and deletes: the June 2026 usage notes name
  `.../sittings/{id}/instances/{date}` with the date REQUIRED (undated in
  source, api-usage.md); nothing in the spec models either.

## Testing this domain

1. Reads first — the slots (ids and labels), the sittings window with
   `include=meal_category,meal_recipe`, the recipe box with `include=meal_category`.
2. Create a `PROBE:` recipe in a slot; verify the 201 is a single object;
   then send a blank `summary` and read the field-keyed `errors`.
3. Schedule the probe recipe into a far-out date; verify the array-shaped
   reply; read the window back and join the slot label.
4. PATCH the probe's summary → re-GET. Push it to the grocery list → read the
   default grocery list → the ingredient lines are new items → delete them.
5. Delete the probe recipe → gone from the box; the sitting from step 3
   keeps its slot. **Sitting cleanup (verified 2026-12-29):**
   `DELETE /meals/sittings/{id}/instances/{date}` removes the sitting from
   that date (200; the id is the one the CREATE echoed — its `data` is an
   array, take the first row). 404s on the family's own parent/recurring
   rows whose instance date differs — deletes only on ids your own create
   echoed. The meal plan renders on the frame: keep probes far out.

## Open questions

- Sitting create reply: JSON:API `data` one-element array (2026-12-28) vs the
  bare top-level list the June 2026 capture recorded.
- ~~Sitting edit/delete~~ settled 2026-12-29: `PUT`/`DELETE`
  `/meals/sittings/{id}/instances/{date}` both answer 200 with the create's
  flat body ({date, meal_category_id, meal_recipe_id}); the bare
  `/meals/sittings/{id}` stays 404 (not routed). `updateMealCategory`
  remains unprobed (no client sends it).
- The captured block-a-slot-without-a-recipe shape: contradicted
  (2026-12-29, `meal_recipe can't be blank`). If the product still wants it,
  the request shape that creates a blank slot is undiscovered.
- Slot attributes: `icon` / `color` / `enabled` (June 2026) vs `emoji_icon`
  (2026-12-26) — which keys the current API version sends; and the slot
  `enabled` PATCH (June 2026) — a real route absent from the spec.
- Categoryless recipe create: status and body (`400` with a `message` in
  June 2026; "refused" in the spec). Recipe DELETE `apply_to_sittings=`
  (June 2026): required, optional, or ignored — and what it applies to when
  the recipe sits in several sittings.
- Whether a sitting accepts a free-text `summary` / `description` without a
  recipe (the web app's body carries them; the spec models three keys).
- How `add_to_grocery_list` splits a description into ingredients (one item
  per line?) — not recorded anywhere.

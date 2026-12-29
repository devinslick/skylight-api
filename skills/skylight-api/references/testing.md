# Testing — the probe discipline

How to probe the Skylight wire in any client, record what the probe earned,
and leave nothing behind — without claiming more than the wire can witness.
Applies to every operation in `openapi.yaml`; the Messages ledger
(`listMessageDeliveries`) is the one wire witness of delivery. Operational
procedures (the pod, releases, the credential helper) stay in the vault's
`skylight` skill and the skylight-cli skill; this page is the discipline only.

Status: no operation is stamped here. The rules are distilled from live probe
sessions dated 2026-12-14 to 2026-12-28 (the Messages A/B probes 2026-12-28;
the frame-sleep observations 2026-12-15 and 2026-12-24; the app-bundle
findings 2026-12-14; the upload round-trips June 2026). Where a source gives
no date, the line says so.

## What the server does — and what it cannot witness

- **A 200 proves the server accepted the body, nothing more.** On an update
  it proves nothing at all: re-GET and compare (spec). A write that lands in
  the API is not proof it reached the frame.
- **The wire cannot see the screen.** `currently_sleeping` flips on
  `start_sleep` while a Calendar frame stays lit (observed 2026-12-24);
  brightness 0 reads back as 0 while the display keeps its level for hours
  (observed 2026-12-24); a Message is accepted 200, listed, and never renders
  without the gate headers (verified 2026-12-28). A screen-level claim is
  never verified from a 200 plus a read-back — write "unobserved".
- **For Messages there is a wire witness:** the delivery ledger
  `GET /api/frames/{fid}/nudge_deliveries?after&before` records what rendered
  (verified 2026-12-28). No other resource records what the family saw.
- **The wire cannot see the app's UI either.** A control the website lacks may
  exist in the mobile app (sleep-now is in the Android bundle and not on the
  website — captured 2026-12-14), and a zero-hit grep over a capture whose
  bodies came back empty (a 304, a warm-cache chunk) is not a negative
  (2026-12-14).
- **Statuses lie; bodies tell.** A 200 can be HTML — a captive portal, a
  maintenance page, a WAF interstitial — and a body that holds tokens is
  described by length and character class only, never quoted (spec).

## Request shapes

No request shapes of their own — take them from the domain digest. A probe
has one shape rule of its own: the record is labelled so anyone who sees it
knows what it is — `PROBE: …` in a Message body, a `PROBE` alarm label, a
`PROBE …` photo caption, a `REPRO …` event for a device-facing bug — and
every id in any recorded artifact is synthetic or absent.

## Response shapes

Record, for every probe: the status, the response shape (keys and value
classes — never values that are household identifiers or tokens), the
read-back after the write, and the time. Tokens: a fingerprint only (sha256
prefix + length). Fixture or capture text: compare byte lengths against the
source — a read may render `***` over credentials in URLs and shorten long
strings (the vault's `credential-helper-contract.md`, June 2026).

## Traps that fail silently

| Rule | Failure if broken |
|---|---|
| Trusting a 200 on an update | The attribute never changed; the fix ships unproven |
| Trusting the read-back as the screen | The frame refused the value; the family sees the defect (observed 2026-12-24) |
| Polling `currently_sleeping` to witness a sleep | A schedule sleep never flips it — the flag is blind to the screen (verified 2026-12-24) |
| A Message probe without the gate headers | 200, listed, never renders; the ledger has no row (verified 2026-12-28) |
| Numeric `device_ids` on a Message probe | 200, no relationship, never renders (verified 2026-12-28) |
| A refresh used as a "read" | Rotation is a write to the chain — every other holder is now dead (skylight-cli `auth.md`, undated in source) |
| One refresh chain shared between probe machines | `invalid_grant` on the loser (undated in source) |
| A probe left scheduled | It renders to the family later |
| A multi-step scripted timeline when a person must watch | It finished before they read the message — "I didn't notice" (undated in source) |
| A remembered count compared across runs | Stale; assert against a wire read taken in the SAME run (undated in source) |
| A token-endpoint or credentials body quoted in an error | Leaks live tokens (spec) |
| A refusal test aimed at a real record | A refusal that does not fire deletes the real thing (undated in source) |
| The natural-expiry path driven through setup | Proves the re-entry path, not the live one; expiry is the ending that gets missed (undated in source) |

## Behaviour

- **Reads first.** List the window, the feed, the device — note the
  before-state (the Messages probes, 2026-12-28).
- **Reproduce before fixing.** A device-facing bug goes: (1) create the
  labelled artifact, far enough out to be harmless and near enough to see;
  (2) read back the raw values and state exactly what to look at; (3) WAIT for
  the visual validation; (4) only then fix, and re-run the same
  create/read/delete as proof. A defect can be real on the wire and invisible
  on the device (zero-length all-day events render as one day) or the reverse
  — say which, and do not pre-empt the fix (undated in source).
- **One action per turn when a person observes the frame.** Act, report the
  timestamp, end the turn, wait for what they saw. The state must persist and
  self-restore — they may read the message hours later; never ask them to
  look within a time window. Say what the wire can and cannot witness first
  (undated in source).
- **Restore as soon as the observation is in, and say so** (undated in source).
- **Net-zero.** Nothing scheduled, nothing orphaned, every changed attribute
  back to its before-value with a read-back to prove it; pair what must be
  paired (a give and a take). Test deletes only on records the test created —
  a delete has no undo. Never probe a route that has no delete verb with a
  real write; it orphans (skylight-cli `writing.md`, undated in source).
- **The ledger rule (Messages).** A created Message that never renders: check
  the ledger first — no row means the delivery gate, almost always the
  headers — THEN the `devices` relationship; empty after a create that named
  devices means a wrong `device_ids` type (verified 2026-12-28).
- **Every ending of a time-based behaviour on its own path** — the user's
  action, its natural expiry, a client restart — and drive the expiry one
  through the path the live code registers, not a re-entry point. A green
  recovery test says nothing about the live expiry (undated in source).
- **A guard or policy is "tested live" only as a MATRIX:** every rung of its
  decision ladder × every write path it guards × inside and outside the
  polled window × every id form a client could send, each driven over the
  real transport with a read-back after it, reported as a table with the
  branches NOT exercised named. Plan by what the transport can reach before
  promising a test; a path that cannot be driven headlessly is reported as
  untested, never as passed (undated in source).
- **The two rows a matrix must not skip:** the SIGN-IN path (exercise an
  email-verification account and a plain one — they share the password step
  but not the finish) and a SOAK (the tested build stays running overnight;
  the next morning confirm a token refresh and a day of poll cycles ran on
  THIS code) (undated in source).
- **Static evidence before live, live before bytecode.** When the app has a
  control the website lacks, read the bundle first (captured 2026-12-14) —
  but settle a body-shape question with ONE live REPRO probe (create → read →
  delete) instead of reading more disassembly; a static grep cannot show how
  a screen builds its body (2026-12-14).
- **Parse a capture before probing.** When the wire mismatches the app, a HAR
  names the exact field in one read; a speculative probe costs a live object
  per variant and still guesses (skylight-cli `troubleshooting.md`, undated in
  source).
- **Probe the live attributes (keys and value classes only) before building
  on where a key lives** (2026-12-14).
- **A review validates code against its stated premise, never the premise
  against the world.** Any claim about how Skylight shapes its data — in code,
  a docstring, a README or a commit message — gets a wire probe BEFORE the
  code is written. A feature whose premise live testing disproves is
  REVERTED, not patched in place, and every reference that stated the premise
  is rewritten in the same pass (undated in source).
- **Family-visible writes go to the owner as a numbered batch**, the
  reversible ones grouped (undated in source).
- **A status never moves without the probe that earned it.** A probe that
  contradicts a verified fact makes the operation `disputed` with both claims
  until a second probe decides (contributing.md).

## Testing this domain

- Re-run the same create/read/delete after a fix as proof; a green test in a
  harness says nothing about the live wire (undated in source).
- Fingerprint stored tokens before and after a sign-in: rotated means the
  flow completed; unchanged means it never did — a failed code attempt
  rotates nothing (verified 2026-12-15).
- A stale emailed code is rejected exactly like a wrong one and the wire
  cannot tell which: restart the sign-in for a fresh email rather than retry
  (June 2026).
- Compare a client's decoded read against the raw document fetched from the
  same endpoint before patching the decoder (skylight-cli `troubleshooting.md`,
  undated in source).
- Report findings in plain terms first — what they mean for users — then the
  evidence (undated in source).

## Open questions

- The ledger witnesses nudges only; an upload's arrival on the frame has no
  wire record and was a visual check (June 2026). A device-side witness for
  sleep or brightness needs a person at the screen every time.
- Which screen-level claims have ever been observed is tracked nowhere in
  this repo beyond a digest line saying "observed <date>" — a claim without
  one is unobserved.
- The natural-expiry ending of every time-based behaviour other than the
  frame sleep schedule has not been driven on the wire.

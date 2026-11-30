---
schema: 1
type: feature
scope: hearsay-tell-build
date: 2026-11-29
title: Arrt tells Heresay the museum fetches and searches its sources make
closes: [brookstalley/arrt#451]
---
The plan for #451 and its build (`build-plan-hearsay-tell.md`, scope `hearsay-tell`;
`owner-rulings.md`, "how Arrt tells Hearsay (#451)", "Arrt uses Heresay's current
client", and the rulings of 2026-11-29). Heresay was called Hearsay until 2026-11-29.
This record replaces the one the plan's own merge added (`hearsay-tell.md`), so the
release carries one entry for the scope. One copy point in the host, with a label in
each plugin; a queue on disk fills before anything is sent, and the owner turns sending
on. The backfill is split out as #454.

- **The tap and the queue (Chunk 01).** The host's transport (`arrt.library.heresay.tap`)
  copies what each plugin's `tells` label marks into `ART_ROOT/heresay/outbox.sqlite`
  as the plugin reads it: a record GET as a fetch, a search as a search, with the query
  and scope off the request and the results off the museum's answer. Only text is told,
  and a tell never slows or fails a museum read. Each row is the payload as it will go,
  built with `heresay-client`'s own `wire()`, with the Arrt release that queued it.
- **Searches (Chunk 02)**, and a fetch made for a search linked to it.
- **Every built-in labelled (Chunk 03)**, at plugin interface 1.7
  (`SourceContext.transport`, `SourcePlugin.tells`), and the Wikidata registry with a
  label of its own. The National Gallery's open-data CSVs are not told (Heresay #47),
  nor is the registry's SPARQL, which waits for Heresay to keep a request's body (owner,
  2026-11-29; brookstalley/hearsay#124). The server and `python -m arrt.identify` hand
  each labelled reader a tap over the one queue.
- **The sender (Chunk 04).** Once the owner turns sending on, a task drains the queue
  strictly oldest first under each item's idempotency key, naming each tell's reader by
  the id Heresay gave it at the release that queued it. An item Heresay refuses as the
  caller's is kept with its code; a tell naming a reader Heresay no longer holds
  registers the readers again; a refusal of the sender, or any other code that is not
  retryable, stops it until a restart; no answer, or a queue locked by another process,
  waits and tries again, up to 15 minutes apart. `python -m arrt heresay [--show N]` prints what is queued and the
  next N exactly as they will be sent; `heresay replay` sends every sent item again
  after a Heresay reset. Status's Heresay panel and `heresay` on `GET /api/health` and
  `art_display(action='status')` say what waits and whether sending is on, and a
  stopped sender is a trouble the top bar counts (owner, 2026-11-29).
- **The records (Chunk 05):** `source-plugins.md` (1.7, and § Trust's note that a
  plugin's reads are told), `architecture.md` (channel 8), `security-model.md` (the key,
  and what flows out), `operational-spec.md` (the variables, the command, and that
  `heresay/` is not backed up), `boundary-patterns.md`, `observability-strategy.md` (the
  panel, the trouble and the journal's events) and `api-contract.md`.

**The departure.** `architecture.md` called `AcquisitionService` "the one service that
leaves the machine to do its job". That was description and never true (discovery asks
OpenRouter and the finders, the mat engine a vision model, the registry Wikidata), and
the sender is a further outbound edge, to a service the operator runs: the sentence is
corrected and the edge recorded as channel 8. `api-contract.md`'s closed-world note on
`art_taste` (nothing there leaves the machine) is untouched, since that tool tells
nothing.

## Consumer note
A deployment now writes `ART_ROOT/heresay/outbox.sqlite` as its sources read museums
and Commons, whether or not anything is sent; the file is not backed up, and its
waiting items are capped at 512 MiB. Nothing leaves the machine until `HERESAY_URL`,
`HERESAY_KEY_FILE` and `HERESAY_ENVIRONMENT` are all set and `HERESAY_SEND` is on; some
but not all of the three, or sending on without them, refuses the start by name
(`.env.example`). Read `python -m arrt heresay --show 5` before turning it on. The top
bar counts a stopped sender as a trouble. A source plugin may declare `tells` and build
its clients on `context.transport` (interface 1.7); one written for 1.6 loads unchanged
and is told of nothing.

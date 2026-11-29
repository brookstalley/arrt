---
schema: 1
type: feature
scope: hearsay-tell
date: 2026-11-25
title: Tell Heresay the museum fetches and searches
---
The plan for #451 and the owner's rulings on how Arrt tells Heresay, the service
called Hearsay until 2026-11-29 (`build-plan-hearsay-tell.md`; `owner-rulings.md`,
"how Arrt tells Hearsay (#451)" and "Arrt uses Heresay's current client"). One copy
point in the host, with a label in each plugin. A queue on disk fills before
anything is sent, and the owner turns sending on. The backfill is split out as #454.

Built so far (Chunks 01 to 03; the sender, Chunk 04, is not):

- **The tap and the queue.** The host's transport (`arrt.library.heresay.tap`) copies
  what each plugin's `tells` label marks into `ART_ROOT/heresay/outbox.sqlite`, as the
  plugin reads it: a record GET as a fetch, a search as a search, with the query and
  scope off the request and the results off the museum's response. Only text is told.
  A tell never slows or fails a museum read.
- **Every built-in labelled**, at plugin interface 1.7 (`SourceContext.transport`,
  `SourcePlugin.tells`), and the Wikidata registry with a label of its own. The
  National Gallery's open-data CSVs are not told (Heresay #47), nor is the registry's
  SPARQL, which waits for Heresay to keep a request's body (owner, 2026-11-29;
  brookstalley/hearsay#124).
- **The wiring.** The server and `python -m arrt.identify` hand each labelled reader a
  tap over the one queue. `python -m arrt heresay [--show N]` prints what is queued,
  and the next N items exactly as they would be sent.

Nothing leaves the machine: there is no sender yet.

## Consumer note
A deployment now writes `ART_ROOT/heresay/outbox.sqlite` as its sources read museums
and Commons. The file is not backed up and holds only what can be fetched again.
`python -m arrt heresay` is new. A source plugin may declare `tells` and build its
clients on `context.transport` (interface 1.7); one written for 1.6 loads unchanged
and is told of nothing.

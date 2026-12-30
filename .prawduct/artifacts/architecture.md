---
artifact: architecture
version: 1
depends_on:
  - artifact: product-brief
  - artifact: data-model
  - artifact: nonfunctional-requirements
last_validated: null
---

# Architecture

A server on the household's NAS and a Player at each wall, joined by HTTP on
the LAN. The server, Arrt, is this repository: one process holding the Library
(what exists and what to go and get) and Programming (what hangs where, and
when). Each Player, Arrt Player, lives in its own repository, pulls what the
server publishes into a local cache, and renders only from that cache. The split
exists so a wall keeps showing art while the server is restarted, upgraded or
crashing, and so the hardware at a wall stays with the host that drives it.

> **History.** Until 2026-10-02 the product was two processes on one Raspberry
> Pi sharing one directory, with one file between them (Decision Log,
> 2026-07-20). The owner's direction of 2026-09-30 (`re-architecture.md`) moved
> the server to the NAS, the channel to HTTP, and composing the mat to the
> Player; wave 5 (2026-10-27) moved the Player to its own repository. Where a
> norm below binds the Player's code, its guard runs there, and a path written
> `arrt-player:<path>` names a file there. The norm statements stay here, beside
> the contract they constrain. Each norm's own dated notes are kept as written;
> where one says a wave is still to come, § Overview & Topology and the sections
> after it say what is built.

## Direction

<!-- Ratified by the owner 2026-07-20. Enforcement row in project-preferences.md. -->

**The theme manifest file is the only channel from curation to display.** The
display plane reads the manifest and the image tree. It makes no network call to
the curation process, imports no curation module, and queries no curation
database. Adding a second channel is a departure requiring a recorded decision.

> **Why:** The availability norm in `nonfunctional-requirements.md` says the
> display plane never requires the curation plane to be reachable. A single
> file-shaped channel makes that structurally true rather than carefully
> maintained — there is nothing to be unreachable. The danger a norm is needed for
> is the *plausible* second channel: "just fetch the label text live", "just ask
> curation which work is next". Each would work perfectly in development and in
> every test, because curation is up in development and in every test. The
> fallback path is the one that never gets exercised until the night it matters.
>
> **Corollary — the channel is one-directional.** Curation writes, display reads.
> Display never writes the manifest or the catalogue; its own device state lives in
> its own store (see Data Ownership).
>
> **Status:** steady-state.
>
> **Retroactivity:** No existing code has two planes. Nothing to migrate.
>
> **AMENDED 2026-09-30 (owner's direction; see `re-architecture.md` § Seam 2).**
> Target statement: **the per-wall manifest document and immutable,
> content-addressed media, pulled into a Player-local cache, are the only channel
> from the server to a Player.** The Player renders only from its cache, imports
> no server module, and queries no server database. It makes exactly three
> kinds of request: fetch the manifest, fetch media by hash, post its heartbeat.
>
> `[DECISION: the file-only channel becomes an HTTP pull into a Player-local
> cache | the norm's why has two halves, and both survive. (1) Display must never
> require curation to be reachable: the Player renders from its cache, so a
> server restart or NAS reboot leaves the wall running. (2) A fallback path is
> never exercised until the night it matters: the cache is not a fallback, it is
> the only path the Player ever renders from, exercised on every rotation. The
> "just fetch the label text live" shortcut this norm exists to stop is still
> forbidden: the Player may not ask the server anything the manifest does not
> already carry. NFS or SMB mounts of the art tree were rejected because a network
> mount that hangs on a NAS reboot is exactly the failure the norm prevents |
> user can veto/override]`
>
> **Status from 2026-09-30 to 2026-10-02:** `in-transition`. The tracking ref is `re-architecture.md` (waves
> 2–3; the backlog items are not yet filed). **Interim rule:** until wave 2 lands,
> the file channel as built is the only channel, and
> `tests/preferences/test_plane_isolation.py` keeps enforcing it unchanged. Wave 2
> narrows that test's "opens no HTTP client" clause to "only the manifest client
> module opens HTTP, and only to the three endpoints", and keeps the
> no-curation-import clause whole. Wave 3 retires the file channel. The
> one-directional corollary survives: the Player writes nothing the server owns,
> and the heartbeat is a report, as the heartbeat file is today.
>
> **Wave 2 landed 2026-09-30 (wave 2b Chunks 03 and 04).** Arrt serves the
> three routes behind a per-wall token, and Arrt Player's `MANIFEST_SOURCE=http` pulls
> into `CACHE_DIR` through `arrt-player:src/arrt_player/pull.py`, the one module the isolation test now
> lets open an HTTP client, and only to routes `contract/routes.json` names. The
> file channel is still the default and still works, so today both channels are
> in force, and a Pi switches by configuration after a soak. Wave 3 retires the
> file channel.
>
> **Amended 2026-10-02 (`clients.md`):** the per-wall token is replaced by a
> per-client token, admitted for the walls assigned to that client, and the
> server gains `GET /client` and `POST /client/heartbeat` (`player-contract.md`
> § Transport). Wall tokens are retired. **The Player is a client from
> `build-plan-clients.md` Chunk 03:** one process supervising one worker per wall
> the server assigns it (`arrt-player:src/arrt_player/client.py`), each pulling into its
> own `CACHE_DIR/<wall id>/`. `WALL_ID`, `WALL_TOKEN` and `MANIFEST_SOURCE` are
> retired and refused by name, and the file channel is retired on the Player's
> side: a client always pulls. `pull.py` stays the one module that opens an HTTP
> client, and spells the two client routes besides the wall's.
>
> **AMENDED 2026-10-05 (the owner, at the Norm Health sweep).** The target
> statement's "exactly three kinds of request" was written before the client
> routes existed. It now reads: **the Player makes only the requests
> `contract/routes.json` names** (today six: the manifest, media by hash, a
> label by its id, the wall heartbeat, `GET /client` and `POST /client/heartbeat`;
> the label route joined them on 2026-10-08). The contract file is the list, so
> another route is a contract change rather than an edit to this sentence.
>
> **Status:** steady-state. The transition ended when the Player
> retired the file channel on 2026-10-02; `arrt-player:tests/test_plane_isolation.py`
> holds the statement as amended.

<!-- Ratified by the owner 2026-08-07, in the words they stated it: "The display
     device HAS to render the label. We may have multiple pi's with different
     displays, we may have a pc or Mac with a monitor and no e-ink that renders
     labels in the mat area." Raised mid-build while Chunk 13A was choosing where
     to render, and written before the interface was designed to it. -->

**A display device renders its own label, and the label travels as metadata.**
What crosses from curation is the label *text* the manifest already carries. How
that text is arranged, and what it is drawn onto, are decided by the device that
owns the output surface — never upstream of it. The chain is **metadata →
layout → rendering**, and only the first link is shared: layout and rendering
both live on the display device.

> **Why:** There is not one output surface and there will not be. Today's is a
> 1448×1072 e-paper panel on a Raspberry Pi; the deployment may hold several Pis
> with panels of different geometry, and a display device may have no e-ink at all
> — a PC or Mac with a monitor, where the label is drawn into the mat area around
> the artwork rather than onto a panel beside it. A label rendered upstream has to
> be rendered once per surface by something that knows every surface, which is the
> catalogue plane learning the geometry of every device on the wall. That is the
> shape `data-model.md` names by example as its anti-pattern: the 2024 index's
> `label_file` with `_w648_h480` baked into the filename.
>
> The alternative considered and rejected was pre-rendering label images in
> curation and shipping them down. It fails three ways: it puts per-device
> geometry in the catalogue plane, it makes the label a derived artifact with two
> upstreams to invalidate — edit a title and every stale image must be found — and
> it forecloses a label that says anything about *now*, since a pre-rendered image
> can only say what was known when it was drawn. It does not even buy a leaner
> display plane, because the e-paper driver takes a decoded image, so that plane
> needs an imaging dependency either way.
>
> **Corollary — output surfaces are plural and the interface must not assume
> e-ink.** The seam a device implements is "a surface a label can be put on",
> with its geometry as configuration. "This device has no label surface" is a
> valid configuration, not a fault.
>
> **Status:** steady-state.
>
> **Retroactivity:** The 2024 `ArtLabel` hardcodes one geometry and one panel and
> is retired with the rest of the 2024 modules; nothing else renders a label yet.
>
> **RULING 2026-09-30: the norm extends to the mat** (see `re-architecture.md`
> § Compositing moves to the Player). A device that draws its label into the mat
> area, which this norm's own ratifying words name, has to compose the mat to do
> it. So compositing belongs on the device too, and curation's `tv_display`
> rendition (a 3840×2160 canvas with the mat composed upstream) is the last
> place where output geometry lives upstream of the device. It moves to the
> Player in wave 4. On a Samsung Frame, a caption in the mat means burning it
> into the image before upload, which is a second reason the composer and the
> label must be one plane. This is conformance, not amendment: the statement is
> unchanged, and this ruling applies it to a case (the mat) the built code had
> exempted.
>
> *(Wave 4g, 2026-10-10: the exemption is closed. The `tv_display` rendition
> and the server's compositor (`library/acquisition/compose.py`) are gone, and
> the server reads no panel geometry; each Player composes its own mat from the
> presentation master and the colour its feed carries.)*

<!-- Ratified by the owner 2026-07-20. Enforcement row in project-preferences.md.
     Given a Direction home on 2026-07-20 after Critic review found it cited as
     binding in four artifacts with no recorded ratification anywhere. -->

**Operation logic lives only in the service layer.** MCP tools and HTTP handlers
are thin bindings: they unpack arguments, call one service method, and format the
result. A handler that validates, orders, or decides is the violation.

> **Why:** The product requires the MCP surface at parity with the web UI, but the
> UI's own controls call HTTP, not MCP. Parity is therefore only guaranteed if both
> are bindings over a single implementation. Two implementations of "accept a
> candidate" diverge within weeks, and the divergence is invisible until an agent
> and a click produce different results on the same catalogue — a failure the
> curator would experience as the product being untrustworthy rather than as a bug.
>
> **Status:** steady-state.
>
> **Enforcement is judgement, not structure.** The enforcement column says "Critic",
> which means a reviewer reading handlers — there is no test that fails when logic
> creeps into a binding. This is the same gap that sent the manifest-channel norm to
> issue #7 for a real test, and it is named here rather than left for a later reader
> to discover.
>
> **Retroactivity:** There is no service layer yet, so the honest code answer is
> "nothing to migrate" — and that answer is exactly why this needs the *artifact*
> question asked instead. Checked 2026-07-20 against every artifact that specifies
> handler or tool behaviour: `api-contract.md`'s five action-dispatch tools are
> specified as dispatch plus formatting, with the error model deriving `isError`
> from the payload rather than deciding it in the tool; `boundary-patterns.md`
> places validation at the service boundary. **No specified behaviour violates the
> norm.** The one thing it does bind going forward is the registry-generated tool
> definitions — generation must not become a place where per-tool logic accretes.
>
> **RULING 2026-09-30: composing two services is still dispatch.** When
> Library and Programming are separate service packages (`re-architecture.md`
> § Seam 1), a surface action such as "accept this candidate into the Winter
> playlist" is two service calls composed by the binding. That is permitted,
> because the binding still decides nothing. A composition that branches on one
> call's result to choose the second is the violation, and belongs in a service.
>
> **AMENDED 2026-10-05 (the owner, at the Norm Health sweep; this closes the
> fork deferred at the 2026-08-02 sweep).** The statement now reads:
> **MCP tools and HTTP handlers are thin bindings. They unpack arguments, compose
> service calls, and format the result, and they never branch on a service call's
> result to decide what happens next.** Three transport shapes are not decisions
> and are permitted: answering a conditional request (ETag, `304`), mapping a
> service's "no such thing" to `404`, and admitting a caller by token, which is a
> FastAPI dependency rather than a branch in the handler. **A composition both
> surfaces need lives in a service, or is pinned by a test both surfaces run**
> (issue #204 is the first). *Why the amendment:* the 2026-10-05 measurement
> found 31 of 141 bindings composing more than one call, almost all of them
> read-back after a write or two reads joined for one page. None decides
> anything, so "call one service method" had stopped describing the norm the Why
> protects, while the Player's token gate, which did branch, was the one shape
> the Why is about. The handlers' departures row is retired with this amendment.
>
> **The same sweep drew the import boundary beneath it (the owner, 2026-10-05, on
> issue #24; recorded in `project-state.yaml`, that sweep's `rulings`).** A surface
> (`arrt.http`, `arrt.mcp`) may import persistence's record types and enums, and
> never a store, the backup writer or the storage driver, which it reaches through
> a service. Unlike the rest of this norm that half is structural, and
> `arrt/tests/unit/test_persistence_boundary.py::test_the_surfaces_import_persistence_records_and_never_a_store`
> holds it; its row is in `project-preferences.md` § Enforcement.

**The Library/Programming seam: four norms, born 2026-09-30 and `in-transition`.**
They come from the owner's ruling to "collapse the first two [roles], design with
seams to allow future separation" (`re-architecture.md` § The owner's rulings).
Their shared why: a later split of Programming from the Library has to be a
**deployment change, not a rewrite**. Each rule below closes one way the in-process
convenience would otherwise make that split a migration.

1. **One-way imports through a facade.** Programming imports only the Library's
   facade module, and the Library never imports Programming. *Why:* a
   transitive import is the seam's first crack, and it is invisible in review.
2. **The facade is written as if remote.** It is coarse-grained, takes and returns
   ids and plain data, never hands out ORM rows or lazy loads, and is idempotent.
   *Why:* an interface that only works in-process has to be redesigned at the
   split, which is the rewrite this rule avoids.
3. **Separate stores, no cross-seam foreign keys.** Programming's tables live in
   their own SQLite file and hold work ids as opaque references that may fail to
   resolve. *Why:* one file makes the cross-seam join too easy to resist, and a
   split then needs a data migration. Today `theme_memberships.artwork_id` and
   `directives.pinned_work_id` cross it. *(Wave 4g, 2026-10-10: the directives
   table is dropped, so `theme_memberships.artwork_id` is the one left.)*
4. **Library changes reach Programming as events.** Programming never reads
   Library tables to detect change, and media URLs in manifests are
   Library-served and content-addressed. *Why:* events become webhooks and URLs
   repoint at the split, with no code change on the consuming side.

> **Status:** `in-transition`, tracked by `re-architecture.md` § Order of work,
> except rule 3, which has no wave and is not being built toward: a
> Library/Programming split is not a requirement now (ruling 9 of 2026-11-19,
> `.prawduct/owner-rulings.md`), so its store split is not scheduled and no item tracks it (#216 was closed on 2026-12-22, citing that ruling).
> **Interim rule:** new code that touches themes,
> walls, directives (until wave 4g) or manifests is written against the rules above wherever it
> can be without the package split: no new cross-seam foreign keys, no new direct
> reads of catalogue tables from `programming/display.py`'s domain.
>
> **Retroactivity: migrate.** The inventory is the two foreign keys above, and
> `programming/display.py` / `programming/manifest/builder.py` reading catalogue records
> directly. Rules 1, 2 and 4 migrate in wave 2, ahead of the HTTP manifest
> endpoint, which is the facade's first consumer. Rule 3, the store split,
> was to migrate at the start of wave 3, so that the data would move to the NAS
> once; it has had no wave since ruling 9 of 2026-11-19, below.
>
> **Rules 1 and 2 migrated 2026-09-30** (wave 2b Chunk 01). The packages are
> `arrt.library` and `arrt.programming`. Programming reads the Library
> only through `library/facade.py`, whose `playable(work_ids)` answers every id
> with a frozen `PlayableWork` or `Unplayable`, and the readiness rule lives
> behind it in `library/readiness.py`. Programming's tables are reached through
> `programming/store.py`'s protocol, which one object implements beside the
> Library's until rule 3. `tests/preferences/test_seam_imports.py` holds rule 1
> and `arrt/tests/unit/test_library_facade.py` holds the answer shape of rule
> 2. **What rule 1 does not yet cover:** `persistence/records.py` holds both
> sides' record types in a shared module, so the guard cannot see Programming
> naming a Library record type. Programming's store hands it only its own
> tables, which is what prevents that in practice until rule 3 moves the records.
> **Rule 4 migrated 2026-09-30** (wave 2b Chunk 02). The Library announces
> `work.accepted`, `work.archived`, `work.image_changed`, `work.mat_changed` and,
> since backlog wave 2 (2026-12-22, #126), `work.label_changed` (a commentary
> written) and, since 2026-12-29, `work.facts_changed` (a movement or a subject recorded
> or withdrawn, which no label prints and which moves the work in a theme kept in
> order by it) through `library/events.py`, only after the change commits
> (`CatalogueStore.after_commit`). *(Since 2026-11-19 an announcement names every
> work one commit changed the same way, `WorkChanged.work_ids`, so a bulk archive of
> fifty works reaches Programming once: it reconciles every wall once and writes
> each feed once. The event stays remote-shaped, since a list is what a webhook
> would carry.)* Programming subscribes through the facade.
> Its handler and its startup reconciliation apply one rule: any work the Library
> now refuses comes off every published manifest carrying it, and any pin naming
> it is withdrawn. The published document is patched, never rebuilt. *(Since
> 2026-10-10, the owner superseding the 2026-09-30 ruling that additions wait for
> sync: a work of a wall's hung theme that the Library will now show joins that
> wall's feed, by a republish that keeps the slot on the wall now; a wall with a
> theme hung and no feed has one published at start; and the horizon rolls by
> building the hung theme, `build-plan-feed-follows-theme.md`.)* `archive_artwork`
> writes no Programming table.
> `arrt/tests/unit/test_library_events.py` and
> `arrt/tests/unit/test_reconciliation.py` hold it. *(2026-10-01: the same
> subscriber and startup catch-up offer a newly accepted work to the default
> theme, once, through `LibraryFacade.accepted_work_ids`; `arrt/tests/integration/test_default_theme.py`
> holds it. 2026-10-02: the offer is for the work's destination, which the
> handler and the catch-up both ask of `LibraryFacade.destinations`, the theme
> its Get named or None for the default, so a lost event and a delivered one
> land the work in the same theme. The run holds the theme id opaquely, with no
> foreign key; `arrt/tests/integration/test_get_destination.py` holds it.
> 2026-10-07: Programming's acts on the walls (a hang, *Not this one again*, its
> undo) reach the Library's history through `LibraryFacade.record`, written after
> Programming's own change commits, and the facade refuses any other kind;
> `work_exclusions` holds its work ids with no foreign key, as rule 3 asks.
> 2026-10-15: so does `showings`, what each wall has shown, written from the
> Players' heartbeats. 2026-12-24: and `asked_works`, the work last asked for by
> name on each wall.)* **Still in the
> inventory:** the two foreign keys (rule 3), and one migration:
> `mark_the_default_theme` (`persistence/migrations.py`) reads the Library's
> `artworks` to back-fill Programming's `default_theme_offers` on a file that
> predates them. On the shared file that is one statement; after the split it
> becomes a one-off read through the facade, and a fresh Programming file must
> not run it as written (there is no `artworks` table to read). Media URLs in manifests (the rest
> of rule 4) arrived with Chunk 03: the Library names each render's URL by the
> hash of its bytes (`library/readiness.py` `MEDIA_PATH_TEMPLATE`) and serves it.
> *(Re-scheduled 2026-09-30 from wave 6, after review: building the endpoint on
> the unsplit code would mean building it twice.)*
>
> Rule 4 also carries a reconciliation duty. With two stores there is no
> transaction spanning the Library's commit and Programming's handler, so a crash
> can lose an event. Programming reconciles every manifest against the facade at
> startup, so a lost event delays an update and never leaves a manifest wrong.
> *(Since wave 2b, 2026-11-20, Chunks 39 and 60, it also reconciles while running:*
> `FeedsJob` (`arrt/src/arrt/services/container.py`) hands the whole reconciliation
> to the Library's scheduler as a job, at its first pass and then every sixth
> (`RECONCILE_EVERY_PASSES`, thirty minutes at the five-minute pass), retrying the
> next pass after a failure. The scheduler still imports nothing of Programming
> (`test_seam_imports.py`): the job is the container's adapter and reads Programming
> through `DisplayService`. A reconciliation is one publishing transaction under the
> store's lock, so an act that arrives during one waits for it. Measured in-process on
> one machine, seven passes after a warm one, with nothing to fix: about 0.4 s a pass at
> 2,000 works and 1.1 to 2.5 s at
> 5,000, most of it the per-work lookups. A
> lost event now delays an update by at most about half an hour, not until the next
> start.)* *(Since audit wave 3, 2026-11-25, the lookups are batched:
> `LibraryFacade.playable` answers a set of works in five statements, six when any
> of them has an artist, at any size, where it sent about ten a work
> (`arrt/src/arrt/library/facade.py`, `held_works` in
> `arrt/src/arrt/library/services/catalogue.py`). Measured the same way, old and new
> taking turns on one seeded file, median (worst): 2,000 works on 4 walls 629 (739) →
> 250 (432) ms; 5,000 on 4, 1,059 (1,292) → 368 (577); 2,000 on 12, 845 (2,466) → 568
> (638); 5,000 on 12, 3,454 (6,599) → 1,534 (2,555), the machine loaded throughout.
> What is left of a pass is outside the store: each wall's feed read and the works'
> readiness, in `arrt/src/arrt/programming/feeds.py`. The cadence is unchanged.)*
>
> **Status 2026-10-10 (wave 4g): still `in-transition`, for rule 3 only.** The
> `retire_directives` migration (`persistence/migrations.py`) drops the
> `directives` table, which removes `directives.pinned_work_id` from the
> inventory above, and with it the pin withdrawal named in rule 4's handler. The
> one cross-seam foreign key left is `theme_memberships.artwork_id`. The store
> split that would have removed it was #216, which was closed on 2026-12-22
> without the split (ruling 9 of 2026-11-19, below). The `mark_the_default_theme` migration's
> read of `artworks` is unchanged. Rules 1, 2 and 4 are as migrated above;
> readiness now rests on the presentation master, still answered only through
> the facade.
>
> **Enforcement:** `tests/preferences/test_seam_imports.py` holds rule 1, a static
> import guard added in wave 2. Rule 3's schema test,
> `tests/preferences/test_seam_foreign_keys.py`, holds the count of foreign keys
> that cross; it landed on 2026-11-19 without the store split, and #216 was closed
> on 2026-12-22 without it. Rules 2 and 4 are held by the tests named above, and
> what no test reads is the Critic's. Rows are in `project-preferences.md`
> § Enforcement.
>
> *(2026-11-19: both guards are stricter than that paragraph says. The import
> guard counts the Library's five storage modules in `arrt.persistence` as the
> Library's (six since 2026-12-22, with the Heresay outbox), which it had not, so Programming importing a storage adapter is now
> reported. A test of rule 3 exists ahead of the store split:
> `tests/preferences/test_seam_foreign_keys.py` builds the file's schema, asks
> SQLite for every table's foreign keys, requires every table to be classified as
> the Library's or Programming's, and holds the keys that cross to exactly
> `theme_memberships.artwork_id`. It reads `REFERENCES` clauses and so cannot see a
> Library id kept as text and joined in SQL.)*
>
> **2026-11-19, ruling 9 (`owner-rulings.md`): rule 3 has no wave and is not
> built toward.** The owner: "Let's not worry about library and programming
> split. Right now, it's not a requirement." So the store split (#216), and with
> it the two SQLite files, Programming's records leaving `persistence/records.py`
> and the `mark_the_default_theme` migration's read of `artworks` becoming a read
> through the facade, is not scheduled and no work prepares for it. The rules
> already built and guarded stand as they are, because they cost nothing to
> keep: one-way imports through the facade (rule 1), the facade's
> remote-shaped answers (rule 2), the count of foreign keys crossing the seam,
> held at `theme_memberships.artwork_id` (rule 3's tested half), and events after
> commit with reconciliation at start (rule 4). The interim rule above, no new
> cross-seam foreign keys, still binds new code.

## Overview & Topology

**Two deployables on separate hosts, joined by HTTP on the LAN.** This is the
system as built since 2026-10-02, when the server moved to the NAS; the Player
left this repository on 2026-10-27. The single-Pi topology this section
described before then is in the Decision Log, under 2026-07-20.

- **The server, Arrt** (this repository's `arrt/`), runs as one container on the
  operator's NAS (x86_64). `arrt/Dockerfile` builds it from a commit: Python
  3.14 from uv (`.python-version`), an unprivileged user, port 8770, and a
  healthcheck on `/healthz`. `deploy/nas/compose.example.yaml` is the shape it
  is deployed in: a memory limit, `ART_ROOT` and `BACKUP_DIR` mounted from NAS
  storage, and the port published only to the address the reverse proxy
  reaches. It is **one process**: uvicorn serving the browser interface, its
  JSON API under `/api`, MCP at `/mcp`, and the Player surface at the root, with
  the acquisition queue, the scheduler and the backup job working inside it.
  It holds both server roles, the Library (`arrt.library`) and Programming
  (`arrt.programming`), over one catalogue file.
- **Players, Arrt Player**
  ([brookstalley/arrt-player](https://github.com/brookstalley/arrt-player)),
  run on their own hosts at the walls. Each is a **client** with one token
  (`clients.md`): it asks `GET /client` which walls and label outputs are its,
  pulls each wall's manifest and the media it names into a local cache,
  renders only from that cache, and posts its heartbeats. Everything that
  drives hardware (the television, the e-paper panel, composing the mat) is the
  Player's, in its repository. **Nothing in this repository reaches a
  television or a panel.**

```
            ┌──────────── operator's NAS (container) ──────────────┐
 Browser ──►│  arrt: one process, uvicorn, :8770                    │
 MCP ──────►│    /  and /api   browser interface and its JSON API   │── HTTPS ──► OpenRouter,
            │    /mcp          MCP, streamable HTTP                 │             museum APIs,
            │    ├─ Library      works · originals · discovery ·    │             Wikidata, Commons
            │    │               Watches · scheduler · masters      │── HTTP(S) ► Heresay, the
            │    │                                                  │             operator's own,
            │    │                                                  │             when sending is on
            │    └─ Programming  themes · walls · clients ·         │
            │                    displays · labels · schedule       │
            │    ART_ROOT: catalogue.sqlite · raw/ · presentation/  │
            │              thumbs/ · pictures/ · feeds · heartbeats │
            │              heresay/ (what waits to be told)         │
            │    Player surface (contract/routes.json):             │
            │      GET /client          POST /client/heartbeat      │
            │      GET /walls/{id}/manifest/v2                      │
            │      POST /walls/{id}/heartbeat                       │
            │      GET /media/sha256-{hash}   GET /labels/{id}      │
            └────────────────────────┬──────────────────────────────┘
                                     │ LAN HTTP, pulled, client token
          ┌──────────────────────────┼──────────────────────────┐
          ▼                          ▼                          ▼
     Arrt Player                Arrt Player                Arrt Player
     its own host               its own host               its own host
     local cache · composes     local cache · composes     local cache · composes
     its walls and labels       its walls and labels       its walls and labels
```

**Why two deployables.** The wall must not go dark when the server restarts, is
upgraded or crashes. A Player renders only from its cache, so a server outage or
a NAS reboot leaves every wall showing what it has (§ Direction, the first
norm). The hardware a wall needs (a television on the LAN, an e-paper driver
pinned to its own Python) belongs on the host at the wall; the catalogue, the
one irreplaceable asset, belongs on the NAS's storage beside its backups. The
cost is a network contract, paid once as the `arrt-contract` package and the tag
a Player pins (§ Deployment & Version Skew).

**The classification.** `multi_process_distributed` is the recorded
characteristic, and it is literally true: two kinds of process on different
hosts, with a network between them. § Failure Modes & Resilience covers that
network.

## Components & Responsibilities

### curation

- **Purpose:** turn curatorial intent into displayable, prepared artwork.
- **Platform:** the server's container image (`arrt/Dockerfile`): Python 3.14
  installed by uv, FastAPI on uvicorn, one process, restarted by the container
  runtime (`restart: unless-stopped`). Always-on but usually idle — on-demand in
  behaviour, resident in lifecycle. *(Until 2026-10-02 a venv on the Pi under a
  systemd unit.)*
- **Owned state (sole writer):** the entire catalogue — works, image instances,
  verdicts, suppression scopes, mat colours, themes and their membership,
  discovery runs. Plus the whole image tree, each wall's feed, and the Players'
  heartbeats as the server keeps them from their POSTs.
- **Serves three surfaces from one ASGI app:** the web UI, its HTTP API, and the
  MCP streamable-HTTP endpoint. All three are thin bindings over one service layer
  (`project-preferences.md`, Critic-enforced). **Ask's agent is a fourth binding
  (2026-10-08, `arrt/ask/`)**: a LangChain loop in the server process, offered
  the MCP tool definitions and calling the MCP `dispatch` on a thread of Ask's own
  pool (§ Cross-Cutting Runtime Concerns), so
  it reaches the services exactly as an MCP client does and owns no operation
  logic. Its threads live in memory, the server's only in-memory conversational
  state; a restart forgets them.

  *(Built 2026-08-01, and the first two turned out to be **one** surface rather
  than two. The UI is a static shell plus a script that reads `/api/*`; there is
  no server-side rendering and no template engine. Server-rendered pages would
  have left the HTTP API either unused or carrying a second shape of every read —
  the divergence the shared service layer exists to prevent, reappearing one
  layer up. No framework and no build step: a Node toolchain on the Pi buys
  nothing a single operator on a private network can see.)*
- **`arrt.services` is the surfaces' composition tier, and it spans both server
  roles** (recorded 2026-11-19). The package holds two kinds of module
  (`arrt/src/arrt/services/__init__.py`). A **shared kernel** either side may
  import: `errors.py`, `store.py`, `fields.py`. And **compositions over both
  sides**, which neither side imports: `container.py` wires every service;
  `health.py` states the health panel from Library and Programming readings;
  `works_filter.py` joins the Library's narrowings with Programming's theme
  members, walls and showings, as sets of opaque ids, and resolves a selection
  (by id, or a filter less the works unticked) to the works it means, refusing
  one that names both or neither. The compositions are how
  the thin-binding norm's "a composition both surfaces need lives in a service"
  is met without either role importing the other: they stand on the surfaces'
  side of the seam, with `arrt.http` and `arrt.mcp`, and the seam's rule that
  only the surfaces span both roles (`re-architecture.md` § Seam 1, rule 6)
  reads them as surface. Only `arrt.http`, `arrt.mcp`, `app.py` and
  `__main__.py` import them. The seam's import guard
  (`tests/preferences/test_seam_imports.py`) reports either role importing any of
  the three, because each reaches the other role: `works_filter.py` through its
  type-checking import of `container.py`, which the guard follows. Measured
  2026-11-19 by planting `works_filter` imports in a Programming module and in a
  Library module: both runs failed, naming the path.
- **`DisplayService` is a composition facade over five collaborators** (built
  2026-11-19, Chunks 20 and 21 of `build-plan-audit-wave-2.md`). `programming/display.py`
  builds one of each over one store, and each public method is a one-line delegation, so
  every surface still calls `services.display.<method>`. `programming/feeds.py`
  (`FeedPublisher`) builds, stages and publishes each wall's feed and keeps every
  published feed true to the Library; `themes.py` (`Themes`) holds themes, their
  membership, what hangs on each wall and *Not this one again*; `walls.py` (`Walls`),
  walls and their settings; `scenes.py` (`Scenes`), scenes from draft to released;
  `reports.py` (`Reports`), what each wall's Player reports and what is answered from
  it. Each calls only the publisher and the collaborators before it in that list, and
  every one publishes through the one publisher, so an act has one transaction and one
  set of feeds staged (`FeedPublisher.publishing`). The facade keeps one rule itself,
  `on_work_changed`. All of them log as `arrt.programming.display`, which
  `arrt/tests/unit/test_display_facade.py` holds beside the facade's signatures, its
  delegations and its one shared store and publisher. The rule that a feed is checked
  against the contract wherever it is built is held by the suite-wide feed guard
  (`arrt/tests/conftest.py`, `every_feed_keeps_the_contract`), which patches the
  builder where it now lives (`feeds.as_v2_document`); it checks feeds built in the
  test's own process. *(Since wave 2b, 2026-11-20, Chunk 50, a feed a server process
  publishes is checked too:* `arrt/tests/system/server_process.py` holds every feed
  each system test's server left on disk to the contract when the test ends
  (`feed_guard.published_problems`), and refuses, before a server starts, any path
  setting that would resolve outside the test's scratch root, read with the server's
  own `Settings.from_env`; the in-process guard has a monkeypatch of its own, so a
  test's `monkeypatch.undo()` no longer turns it off.) Every Programming collaborator
  looks a wall and a theme up through one `Lookups` (`arrt/src/arrt/programming/lookups.py`,
  Chunk 48), the one owner of the "no wall" and "no theme" refusals, which raise
  `NotFound` since Chunk 37; each act reads what it checks inside the transaction that
  writes (`arrt/tests/unit/test_reads_inside_their_writes.py`). This is cohesion, not the Library/Programming split, which is not a
  requirement (ruling 9 of 2026-11-19).
- **A fourth binding is not a surface:** `arrt/seed/` is a hand-run command
  that reads the 2024 index and mints its works through `CatalogueService`. It is
  bound by the same rule for the same reason — it enforces no catalogue
  constraint of its own, so a work that arrived from the old index obeys exactly
  what a work that arrived from discovery does. What it *does* own is how to read
  one particular outside file, and what to say about a record that would not seed
  cleanly. It takes the catalogue service alone rather than the container: it
  writes no discovery state and no wall state, so it needs neither the services
  that own them nor the startup reconciliation that repairs them.
- **Inside the browser client, one structural rule: no module under `screens/`
  imports another** (established 2026-08-12, when `app.js` was split). The client
  is `app.js` — boot and the route table — over `core/`, which holds the fetch
  plumbing, the render/generation guard and the shared badges, over `screens/`,
  one module per screen. Screens meet in `core/` and in the route table, and
  nowhere else. `core/` knows no screen; the dependency runs one way.

  **The reason is not tidiness.** One file is one writer, and the surface's build
  plan has six separate pieces of work rewriting the client — a screen that
  reaches sideways into another makes the second author a reader of the first's
  unfinished work, which is the single-writer file the split exists to end. It
  recurs on every screen added after this, which is why it is recorded here
  rather than in the plan that produced it: a structural rule that lives only in
  a build plan dies when the plan is archived.

  A screen needing something another screen has is the signal that the thing is
  shared, and the move is to `core/` — not an import across the boundary.
  `arrt/tests/unit/test_client_module_boundaries.py` enforces it, which it
  can because — unlike the Direction norm the same work implements — this
  violation is exactly an import and therefore greppable.
- **Internal layering, inside that plane** (established 2026-07-27; `acquisition/`
  added 2026-08-03 — the fetch paths, the guards and the URL policy, sitting beside
  `discovery/` as the other package that reaches outside the machine, and extended
  the same day with preparation: the mat engine, the compositor and the colour
  arithmetic they share. **`PreparationService` is a peer of `AcquisitionService`,
  not its tail**, because a work is acquired once and prepared repeatedly — on a
  panel change, a re-chosen mat, or a stale rendition — and folding the two
  together would make every re-render read as a re-fetch in the journal. The mat
  engine reaches OpenRouter through the same first-party client discovery uses,
  with its own model: discovery wants a text model that searches, preparation
  wants one that can see):

  ```
  MCP tools  ·  HTTP handlers  ·  browser client   bindings: unpack, call one method, format
        └──────────────┬──────────────┘            (the client renders JSON and decides nothing)
                 Services container                what a surface is handed; no surface names one service
   ┌────────────┬──────┴───────┬────────────┐
  Discovery     │           Display      SurveyService   every rule, transition and derivation
  Runner ──┐    │           Service           │          (all hold CatalogueService;
        │  │    │              │        ThumbnailService   it holds none of them)
        │  ├─ DiscoveryEngine (Protocol)      │          phase 1 — discovery's paid seam, reachable
        │  │    UnavailableEngine ships       │          by no other service. NOT the only paid edge
        │  │                                  │          any more: MatEngine is the second, below
        │  ├─ ImageSourcePool                 │          phase 2 — every Finder (Protocol) a
        │  │    commons, artic, met (plugins) │          plugin offers, asked at once; free
        │  ├─ CollectionBrowse (Protocol)     │          what the collection HOLDS by an artist, as
        │  │                                  │          opposed to what it can find: the offer
        │  │                                  │          supplementing works phase 2 could not confirm
        │  └─ PreviewCache ── PictureStore    │          keeps every picture fetched from outside,
        │                                     │          for good: the only caller of fetch_preview
        │                                HealthService    every signal the health panel states, in one
        │                                     │          call. A service and not a handler concern
        │                                  observations   because WHICH signals the panel makes is a
        │                                     │          product rule — so the next one is added in
        │                                     │          one place, testable without HTTP, rather
        │                                     │          than in a handler and a client separately.
        │                                     │          `observations.observe` is the single parse
        │                                     │          under both observed documents (the display
        │                                     │          heartbeat, the backup receipt): one parser,
        │                                     │          because two would drift. Absent, unreadable
        │                                     │          and aged are three answers, never an
        │                                     │          exception — a panel that raised where an age
        │                                     │          belongs would be an outage of its own.
        │                                     │          `Observation` is the base of both readings,
        │                                     │          and `ObservedOut` of both answers, each
        │                                     │          adding only its sentence and its instant's
        │                                     │          name, so a fact either document reports is
        │                                     │          added once and reaches both
  Discovery ── ReviewService                  │          the pre-acceptance twin of SurveyService
  Service      │                              │          answered from the PictureStore, never a museum
        │       │   AcquisitionService        │          fetches the master a work was accepted for.
        │       │    ├─ StreamOpener (seam)   │          the only service that runs a subprocess; all
        │       │    ├─ Resolver   (seam)     │          three edges are injected, so the policy above
        │       │    └─ Route       (seam)    │          them runs offline. Route is the odd one:
        │       │              │              │          it reaches a MUSEUM, not a network primitive,
        │       │              │              │          because only the plugin that claims a URL
        │       │              │              │          knows where its image is actually served
        │       │   PreparationService        │          turns a held original into a mat and a 4K
        │       │    └─ MatEngine  (seam)     │          canvas. Its seam is the SECOND paid edge —
        │       │              │              │          a vision model, keyless deployments fall
        │       │              │              │          back to the mechanical producer and say so
        │       └── CatalogueService ─────────┘
        │              │
  SqliteDiscovery  SqliteCatalogue                domain adapters: schema, record↔row, ordering
        └──────────────┬──────────────┘           and paging — the product judgements
              SqliteDurableStore                  generic: tables, keys, rows. Knows no artwork
  ```

  **`AcquisitionService`'s three foreign edges are injected rather than reached
  for** *(corrected 2026-11-29, #451: this sentence called it "the one service that
  leaves the machine to do its job", which was never so: `DiscoveryService` asks
  OpenRouter and the finders, `PreparationService`'s mat engine asks a vision
  model, the registry asks Wikidata, and the Heresay sender is a further edge,
  channel 8 below)*: an HTTP
  stream opener, a name resolver, and a route from a source's URL to the reader
  of the plugin that claims it (`SourceRoster.route`, since 2026-10-03; a
  per-provider tile-target resolver before that), which is the one that reaches a
  *museum* rather than a network primitive. It exists because the URL a `Source`
  records identifies the object and is not always where the pixels are served;
  only the plugin can close that gap, and storing its answer would put a derived
  URL in a durable row. It is a required constructor argument with no default,
  because a route that claimed nothing is indistinguishable from correct wiring
  until a museum source fails. That is the same
  arrangement `DiscoveryEngine`
  and `Finder` have one row up, for the same reason — the rules worth testing
  exhaustively (which source is used, what a refusal is recorded as, whether a
  host may be fetched at all) then run with no network. The subprocess is not
  behind a Protocol: there is one binary, its contract is captured in
  `dezoomify-cli-findings.md`, and a second implementation would be a second
  fiction rather than a second provider.

  **`ReviewService` is `SurveyService`'s counterpart on the other side of
  acceptance, and they are deliberately two classes rather than one.** Both
  compose "a work as a surface showing it to a human needs it", but they read
  different entities entirely — one the catalogue, one the pipeline — and share
  no logic, so a single service spanning both would hold the catalogue and
  discovery stores at once to save a name. `ReviewService` holds
  `DiscoveryService`, never the reverse, which keeps the dependency running the
  way the pipeline does.

  **The picture store is where every picture fetched from outside is kept**
  (`library/services/pictures.py`, since 2026-10-06; `data-model.md` § Direction).
  `PreviewCache` hangs off the runner, beside the two engine seams, and is the
  store's client: a preview is asked for at the moment an instance is found, and
  the store looks first, fetches once on a miss, and writes 480 and 2,048 px tiers
  through temporary names it renames. It is the only module that calls a source's
  `fetch_preview`, which a static test holds, so "never from the source again" has
  one place to hold. `ReviewService` reads the kept tiers through the store,
  never a museum: the card and the enlarged view get the kept bytes as they are,
  and the model's inline copy is re-encoded smaller from the 480 tier. The
  container builds the store whatever the deployment, so a plane with no image
  source still answers from what is kept; `reconcile` cleans the store's stray
  temporary files and imports the old `previews/` directory at every start.
  Nothing deletes a kept picture. *(Until 2026-10-06 a `PreviewSweep` thread
  deleted a decided work's previews on a timer; it retired with the norm, and its
  race with phase 2 went with it.)*

  `DiscoveryRunner` holds `DiscoveryService`, not the other way round, and the
  engine hangs off the runner alone — no other service can reach it, which is
  what "exactly one tool runs a *paid discovery engine*" looks like as a
  dependency edge rather than as a rule somebody remembers. *(Narrowed 2026-08-03:
  the edge is real and unchanged, but it never said "exactly one tool spends
  money", which stopped being true when `PreparationService` gained a mat engine
  reaching the same provider. The two paid paths share the transport and share
  nothing else — no service can reach both — and that is the property the
  structure actually enforces.)*

  **`DiscoveryRunner` and the engine seam were added 2026-08-02, and the split
  between the runner and `DiscoveryService` is the load-bearing part.**
  `DiscoveryService` owns the *records* — both state machines, the verdicts — and
  is deliberately synchronous with no notion of a process.
  `DiscoveryRunner` sits above it and owns everything that has one: a worker per
  run behind the handle `start` returns, the `status` hold, the estimates and
  their tiers, and spend reporting. A record layer that also knew
  about worker threads would be untestable without them.

  **The spend ledger is `SpendService`'s** (`library/services/spend.py`), apart
  from `DiscoveryService`, because discovery is one of its writers among three:
  a run's calls (through the runner), an Ask reply's (`app.py`) and a mat colour's
  (`PreparationService`, through its one-method `SpendLedger` protocol) are all
  written there, and a run's cost, a month's figure, the unattended allowance, a
  Watch's cap and the Spend page (`spend_history.read`) are all read there.
  `SpendTotal` and `RunCost`, the figures and their words, live beside it. It
  holds the discovery store, to read the spend rows and the runs they name, and
  the catalogue, to check a mat's work exists; it reaches no engine, so the two
  paid paths above still share nothing but the transport.

  **`DiscoveryEngine` is a Protocol, and every call that can cost money is behind
  it.** That placement is the structural half of the ratified norm that spend
  ceilings are the provider's: the engine reports what it spent and raises
  `BudgetExhausted` when the provider refuses, and nothing above it consults a
  local tally to decide whether it may proceed. It is also what makes the run
  lifecycle testable without a network, an API key, or a cent — a property a test
  enforces by parsing the modules behind the seam and refusing any import that
  could open a socket.

  A deployment gets `UnavailableEngine` only when it holds no API key, and it
  declares why it cannot run so that `start` is refused *before* a run exists. A
  convincing stand-in wired here instead would write invented works into a real
  catalogue, indistinguishable from found ones; the test double therefore lives
  under `tests/` and is deliberately out of a deployment's reach.

  **Phase 2 asks a pool of sources, since 2026-10-02** (`build-plan-get-and-ask.md`,
  the owner's ruling: no source special-cased, searched in parallel, open to
  more). `library/discovery/pool.py` holds every loaded plugin's `Finder` in an order
  of preference, asks each about a work at once, and keeps three answers apart:
  instances found, nothing held, and could not be asked. **The rule a source
  author most needs:** return an empty list only when the source looked and
  holds nothing; raise `ImageSearchFailure` when it could not be asked (for a
  source that reads pages, that includes a page it does not recognise, such as a
  site answering 200 with "unavailable": `procurement-corpus.md` § Gaps, 5), and
  `ImageQueryUnanswerable` when it cannot look a work like this up at all (Commons,
  for a work with no Wikidata item). Phase 2 settles a work only on an instance
  that clears the floor while any source was down, and no source answering is no
  answer, so the work waits. The order breaks level ties, in phase 2 and in the
  stored selection (`selection.py`, handed the pool's `precedence`). Previews go
  back to the source an instance was recorded under; a source's URL goes to the
  reader of the plugin that claims it. **Since 2026-10-03 every source is a
  plugin** (`source-plugins.md`), loaded through `arrt.sources` entry points, the
  built-ins included, and nothing in the wiring names one. `SOURCE_ORDER`
  sets the order; its default is Commons (with `WIKIDATA_USER_AGENT`) first and
  the Art Institute (with `ARTIC_USER_AGENT`) second, and a plugin it does not
  name follows by name, as the built-in `met` (the Met's open API) does. The
  built-in `wikidata` finds no image: it offers
  the pages a work's item records, and a page no installed plugin claims is kept
  as a sighting (`library/services/sightings.py`).

  **`Finder` (named `ImageSearch` until 2026-10-03) is phase 2's seam, added 2026-08-02, and it is a seam despite
  costing nothing.** Museum APIs are open and unmetered, so the money argument
  that placed `DiscoveryEngine` does not apply — the reason here is the other
  one: everything above the seam (driving a run, ranking instances, caching
  previews, deciding a work is unresolved) must be testable without a network,
  and `provider` is an open vocabulary in the data model precisely because one
  museum is the first of many. A second provider is an implementation of this
  protocol rather than a change to anything that consumes it. The same parsing
  test that guards the paid seam covers this one, as an allowlist over the whole
  package rather than a list of named files.

  **It grew a fetch-path member on 2026-08-04, and lost it on 2026-10-03.**
  `tile_url` answered "where are this object's tiles actually served", which
  acquisition asks and phase 2 never does. It went on the search protocol while
  one class served both, on the argument that a second protocol over the same
  client would be two names for one seam. Plugins changed the premise: finding
  depends on the holder and reading on the protocol, so they are now separate
  parts of a plugin (`Finder` and `Reader`), and acquisition routes a source's
  URL by the plugin that *claims* it rather than by the provider that recorded
  it (`source-plugins.md` § Three layers). `AcquisitionService` still depends on
  no discovery interface: it is handed a route as a plain callable.

  **The third concern arrived on 2026-08-04, and it was split rather than
  added.** Browsing a collection by artist is a different question from searching
  it for a work: a search is given a work and must judge whether what came back
  is it, while a browse is given a facet and everything matching is by
  construction a work the collection holds. `CollectionBrowse` is therefore its
  own protocol beside `Finder`, not a member on it. The rule this follows is
  the one stated above — split when a third concern arrives — and the test that
  decided it is whether a caller would ever want one without the other: a
  deployment can sensibly resolve images without offering adjacent works, and the
  reverse is incoherent, so they are genuinely separable. They are implemented by
  two classes over the same museum, wired independently from the same
  identifier.

  **What a run does with a browse is policy above the seam, beside phase 2's.**
  `CollectionSupplement` (`library/discovery/supplement.py`) decides which
  artists are asked about (those of the works phase 2 left unresolved, each
  once), spreads the answers round the artists, bounds them per run, and declines
  a work below the quality minimum, already in the run or rejected before.
  `DiscoveryRunner` holds it and decides only *when*: after phase 2, on a
  discovery run, with a collection wired and a bound above zero, and a
  collection that cannot be browsed costs the run a log line, never the run. It
  is tested without a runner (`test_collection_supplement.py`).

  **What is deliberately *not* behind it: the judgement.** A provider reports
  what its collection holds; whether any of it is the work that was asked for is
  decided above the seam, in `library/discovery/phase_two.py`, so two providers cannot
  come to disagree about what "confident" means. That placement is a measurement
  rather than a preference — the Art Institute's own relevance score was measured
  unusable for the purpose (`artic-api-findings.md`), and a design that trusted
  each provider's score would have taken it.

  **The asymmetry with phase 1 is deliberate**: a missing model client refuses
  `start` before a run exists, while a missing image provider leaves an existing
  run at `resolving_images` and says so through `status`. Phase 2 has a run in
  hand by the time it would refuse, and failing that run would record something
  breaking when in fact a capability is simply not configured. The run view
  carries whether resolution is available, so the surface's wording comes from
  the wiring rather than from a sentence that goes stale the day it is built —
  which is exactly what happened to the one it replaced.

  **The real implementation landed 2026-08-02 and is two modules, both behind the
  seam.** `library/discovery/openrouter.py` is a first-party HTTP client — one provider,
  one account, and no knowledge of what a discovery run is; `library/discovery/phase_one.py`
  is the engine, which turns an intent into works and attributes what that cost.
  The split is what keeps the client's measured response shapes testable against a
  recorded transport while the engine's decisions stay testable without either.

  **The network guard was inverted when the client landed, and the inversion is
  the interesting part.** It had named three modules that may not import a
  transport — the three that were the whole of discovery when it was written. A
  list of *guarded* files silently stops covering whatever is added next while its
  result looks identical, so a phase-2 engine added above the seam would have been
  unguarded with nothing to show it. It now guards **every module in the package
  except a named allowlist**, each entry carrying its reason in the list itself:
  the OpenRouter client and the Art Institute client, each the far side of its own
  seam and exactly where a transport belongs, and the legacy seed reader, which
  touches `urllib.parse` and makes no request. Reaching the provider from anywhere
  else fails the suite by default rather than by having been anticipated. *(The
  allowlist is named rather than counted here: it grew by one the moment phase 2
  landed a second client, and this sentence still said "two-name" until Critic
  review caught it — a count in prose about a list that exists to be added to.)*

  **Two services were added on 2026-08-01, with the first browser surface.**
  `ThumbnailService` produces the downscaled copies that make a forty-card grid a
  page, recording each as a `RenditionKind.THUMBNAIL` so the cache is catalogued
  rather than loose on disk and inherits the staleness rule already governing the
  television render.
  **Since 2026-10-07 it produces two kinds** (ruling 7, `ia-proposal.md`): a
  `THUMBNAIL` is the work itself, always drawn from the master, for a library
  tile; a `WALL_PREVIEW` is the wall render at a size the Work page draws sharply,
  drawn from the canvas when there is one. What the paragraphs below say of "the
  thumbnail" drawn from a canvas is now true of the wall preview.
  *(Wave 4g, 2026-10-10: there is no canvas now. Both kinds are drawn from the
  original, with no mat, so the shared `is_current` is the whole answer for
  every kind; `_drawn_from` and `tv_renditions_newest_first` are gone, and the
  readiness rule picks the presentation master with `master_rendition_of`
  (`library/readiness.py`). The decision below, that only a kind whose parent is
  another rendition earns a supplement, stands and has no case today.)*

  **That "inherits" became true on 2026-08-05 and was not before.** The rule was
  written twice — once in `CatalogueService.list_renditions`, once inline in the
  manifest builder, which reached past the service into the store to feed itself
  — so a change to what "current" means would have landed in one and left the
  other deciding wall membership by the old one: a work badged current on the
  review grid and silently dropped from the wall as `stale_rendition`. Both the
  predicate (`is_current`) and the preference between several television renders
  (`tv_renditions_newest_first`) now live with the records, and the grid, the
  thumbnail service and the manifest all read them. The second of those closed a
  live disagreement rather than a hypothetical one: the builder took the most
  recently generated render while the thumbnail service took the first current
  one the store returned, and the unique index on `(artwork_id, kind,
  target_width, target_height)` makes two television renders reachable.

  **One kind-local supplement joined it on 2026-08-10, and the shape of the
  exception is the point.** `is_current` compares a rendition against the
  *original*, which is the whole answer for every kind drawn from the original —
  and the thumbnail is the one that is not: once a work has a canvas, the
  thumbnail is a copy of *that*. Composing or recomposing a canvas never touches
  the original, so the shared predicate answered "current" for a thumbnail of an
  image that had since been redrawn. `ThumbnailService._drawn_from` supplies the
  missing term, and it deliberately did **not** join `is_current`: the shared rule
  is shared so three consumers cannot disagree, and folding in a term only one of
  them can evaluate would break exactly that. The two actions this paragraph would
  otherwise invite are both refused — do not move the term into `is_current`, and
  do not re-invent a second supplement at another surface. A kind whose parent is
  another rendition is the only thing that earns one.
  `[DECISION: currency stays consolidated in `is_current`, with a bounded
  kind-local supplement for renditions drawn from another rendition | this
  paragraph argued for consolidation and the #90 fix departs from it, so the
  departure is decided rather than asserted: the two alternatives are folding
  `_drawn_from` into `is_current`, which hands the shared predicate a term two of
  its three consumers cannot evaluate and so re-opens the disagreement
  consolidation exists to close, and a second supplement at another surface, which
  is the duplication the 2026-08-05 consolidation removed; the exception's bound is
  the parent — only a kind whose parent is another rendition earns one, which today
  is the thumbnail alone | user can veto/override]`

  `SurveyService` composes a work with the two derived facts a
  human-facing surface needs beside it — how large it would render on this
  deployment's wall, and which held image it would be shown — because
  `api-contract.md` requires that same pairing of `art_review`, and a composition
  written once at each surface is the divergence this layer exists to prevent.

  **The layer is split by concern, and the split runs all the way down.** The
  catalogue owns works already accepted; discovery owns runs, proposals, image
  instances and verdicts, and the spend ledger beside it is `SpendService`'s; display owns themes, the standing directive, and
  the manifest built from them. **Both discovery and display depend on the
  catalogue and neither is depended on by it** — acceptance is a promotion *into*
  the catalogue (a candidate becomes a work and its instances become that work's
  sources), and a theme is a grouping *of* catalogue works. Display reads the
  catalogue through `CatalogueService` and the theme/membership/directive tables
  through `CatalogueStore`, which is the same file: the manifest has to be built
  and the directive advanced in one consistent read. *(Wave 4g, 2026-10-10:
  the directive is gone; display owns themes, walls and the feeds built from
  them.)*

  **One write crosses the concern line, deliberately.** Archiving a work nulls a
  directive pin naming it, from `CatalogueService`. The line it respects is
  *integrity* versus *semantics*: clearing an unsatisfiable reference in the
  transaction that creates it, never advancing the sequence. Every rule about what
  an advance means lives in `DisplayService`, unduplicated. *(Retired in wave
  4g, 2026-10-10, with the directive: archiving writes no Programming table, and
  the `work.archived` event takes the work off every feed.)*

  **Both adapters share one connection**, which is what lets the promotion commit
  once or not at all; a surface takes the container rather than a service, so a
  fourth concern changes the wiring and nothing else.

  Three patterns are load-bearing enough to name here rather than leave in module
  docstrings:

  - **The persistence seam is split by schema knowledge, and its lower half is
    shaped to a foreign contract on purpose.** `SqliteDurableStore` matches the
    decomposition and naming of the `DurableStore` protocol in the operator's own
    three-tier framework, so that adopting that framework's collection layer later
    is an adapter over this class rather than a rewrite of it — while importing
    none of it, because a dependency is not worth taking to call no code. This is
    what the whole 3tears question resolved to; see the Decision Log below.
  - **The action surface is generated from one record per action.** The wire
    schema, argument validation, the `help` text and the error messages all derive
    from a single registry entry, so a tool cannot declare one thing and do
    another. Generation carries no per-tool logic — that would be the
    thin-binding norm's stated failure mode arriving by a side door.
  - **A schema change the file cannot be widened into is a migration, and there
    is no version number anywhere in the mechanism** *(added 2026-08-12, with the
    first such change this product has ever made — the walls one)*. The durable
    store widens a file by adding columns the declared schema has and the file
    lacks; that is the only change SQLite applies in place without losing data,
    so a column that goes *away*, a table replaced by a differently-keyed one, or
    rows carried between the two is written by hand in
    `arrt/src/arrt/persistence/migrations.py`. The facts a later schema
    change needs and cannot infer from reading one migration:
    - Migrations are **handed to the store at construction** —
      `SqliteDurableStore(path, schema, migrations=...)` — never reached for from
      inside it. The tier that knows no domain concept goes on knowing none.
    - They run **after widening and before the schema is read back**, in that
      order and for that reason: widening must not be denied the columns a
      migration will need, and the read-back must see the shape the migration
      left, because one of them may take a column away.
    - **Idempotent, and safe to interrupt.** Every step is guarded by what the
      file actually holds rather than by a recorded version, and the order is
      chosen so that any prefix leaves a file the next open finishes correctly —
      rows are carried before anything holding them is dropped. A version table
      was available and was deliberately not taken: it would be one more thing
      the file has to be trusted to keep accurate, and a half-applied migration
      is exactly the case where that trust is misplaced.
    - **`migrations.py` may hold no domain concept the durable tier does not.**
      It speaks in tables, columns and rows. The one exception is the default
      wall's *name*, which is a deployment value the migration must apply at the
      moment it creates the wall — declared there and read back down by
      `config.py`, rather than reached upward for.
    - **A migration makes the catalogue one-way**, which is a deployment fact
      before it is a persistence one — see § Deployment & Version Skew.
- **Must never:** talk to the TV, talk to the e-paper panel, know the **e-paper
  panel's** geometry, or know TV content ids. Every device fact belongs to display.
  Note the TV panel's *physical* geometry is not a device fact in this sense and
  is curation's — see § Configuration; the two were conflated until 2026-07-20.

### The Player surface

The display plane left this repository on 2026-10-27: it is Arrt Player, and its
architecture is `arrt-player:.prawduct/artifacts/architecture.md`. What it was
while it lived here is in the Decision Log, under 2026-07-20. **What this
repository holds for Players** is the routes they call and the records behind
them, all in the server process:

- **The routes,** in `arrt/src/arrt/http/player.py`, at the root beside `/api`,
  spelled by `contract/routes.json` and specified by `player-contract.md` §
  Transport: `GET /client`, `POST /client/heartbeat`,
  `GET /walls/{wall_id}/manifest/v{major}` (major 2 only; any other answers
  `404`), `POST /walls/{wall_id}/heartbeat`, `GET /labels/{label_id}` and
  `GET /media/sha256-{sha256}`. They are bindings like every route: admission is
  a dependency that asks the access service (`programming/access.py`).
- **Admission is by client token.** A client's token opens `GET /client` and
  its heartbeat, the wall routes of the walls assigned to it, and the label
  documents of the label outputs it holds; media, named by the hash of its
  bytes, is opened by any client's token. The server keeps only each token's
  verifier. A refusal is `401` (no valid token) or `403` (not this client's).
- **What the server keeps of what a Player says:** each wall's heartbeat as
  `display-heartbeat-{wall_id}.json` and each client's as
  `client-heartbeat-{client_id}.json` under `ART_ROOT`, written by the server
  from the POST (`DisplayService.record_heartbeat` for a wall's), with the
  showings, screen sizes and display records derived from them in the
  catalogue.
- **Must never:** drive a device, store a device's network address, or know a
  panel's geometry. A display's identity and its client are server records
  (`displays`); its address is configuration on the client's host.

## Communication & Boundaries

| # | Channel | Transport | Direction | Sync | Contract lives in |
|---|---|---|---|---|---|
| 1 | **Player surface**: the client document, each wall's manifest (major 2), label documents, media by hash | HTTP on the LAN, `GET`, with ETags; media immutable | server → Player, pulled by the Player | async (polled: the client document about every 30 s, a manifest and a label about once a second) | `player-contract.md` § Transport; `contract/routes.json` and `contract/schemas/` |
| 2 | **Heartbeats**: the client's and each wall's | HTTP on the LAN, `POST` | Player → server | async | `player-contract.md`; `contract/schemas/heartbeat.v1.schema.json`, `contract/schemas/client-heartbeat.v1.schema.json` |
| 3 | MCP tool surface | Streamable HTTP at `/mcp` | external client → server | sync | `api-contract.md` |
| 4 | UI HTTP API | HTTP JSON at `/api/*` | browser → server | sync | `api-contract.md` |
| 5 | Model + search | HTTPS | server → OpenRouter | sync | Foreign API |
| 6 | Sources | HTTPS | server → museum APIs | sync | Foreign API |
| 7 | **Registry** *(2026-10-01)* | HTTPS to constant endpoints, no redirects followed: POST to the query service, since 2026-10-05 GET to the Commons API for a picture's pixel size, and since 2026-12-23 GET to Wikipedia's for an article's opening. Since 2026-12-24 also GET for a small copy of a picture, whose redirects are followed by hand among Commons' own hosts (`security-model.md` § Registry text) | server → Wikidata's query service; Commons; Wikipedia | sync | `wikidata-findings.md`; `library/registry/` |
| 8 | **Heresay** *(2026-11-29, #451)*: the museum documents and searches the sources read, from a queue on disk | HTTP(S) to the operator's own Heresay at `HERESAY_URL`, through `heresay-client`, with its consumer key; only when the owner turns sending on | server → Heresay | async (a task drains the queue oldest first) | Heresay's contract, which `heresay-client` states; `library/heresay/` |

*(Renumbered 2026-11-19. The table before then numbered the file channels 1, 2
and 2b and the television and e-paper links 5 and 6; it is in the Decision Log,
under 2026-07-20. The television and the panel are Arrt Player's links now.)*

**Trust boundaries.** Every channel into the server arrives over the network:
1 and 2 from Players, 3 and 4 from browsers and MCP clients. **Channels 1 and 2
are a trust boundary**, a listener on the LAN, and a client's token is what
admits each request (§ The Player surface). Channels 3 and 4 ask no one who they
are (`security-model.md` § Trust Boundary): what bounds them is where the port is
published, which is why the compose file publishes it to the reverse proxy's
address alone (`deploy/README.md` § What is reachable, and what is logged).
Channels 5 and 6 reach the open internet and are where prompt-injection content
enters; bounds are in `security-model.md`. Channel 7 reaches it too, and what
comes back is anyone-editable text shown in the curator's browser rather than
read by a model: `security-model.md` § Registry text records what bounds it.
Channel 8 carries out only what channels 6 and 7 already brought in, and reads
back only Heresay's ids and codes, never a document; it goes to a service the
operator runs, under a key of its own (`security-model.md` § Credentials and
Secrets).

`[DECISION: for now, channel 8 runs on Arrt's own queue and sender
(arrt/src/arrt/persistence/heresay_outbox.py, arrt/src/arrt/library/heresay/sender.py).
The TellQueue and Sender that heresay-client ships since 0.12.0 are to replace them once
they can | read and compared 2026-12-24, and theirs run against Arrt's mock Heresay. One
owner has both products, so there is no lasting reason for two queues: what theirs lacks
is asked of Heresay, not kept here. It would retire most of these two modules, and it
does four things better: it takes up again by itself once a refusal is mended, sets aside
a tell that fails for ever, lets one sender at a time have the file, and forgets readers'
ids at a replay.
Asked of Heresay first, both filed 2026-12-24 with the owner's word:
(1) https://github.com/brookstalley/hearsay/issues/627, open: a way in for tells already
sent, each with its key and its answer. Arrt keeps what it sent for a replay (owner,
2026-11-26), and TellQueue takes a tell only as waiting.
(2) https://github.com/brookstalley/hearsay/issues/628, done, and released in 0.13.0, which
Arrt pins since 2026-12-28 (its changelog says so; Arrt has not run its queue): a refusal of
the product as a whole must hold the sender. In 0.12.0 it held, with why and when it tries again, only where the key,
the contract or the role is refused. Measured against a mock: audience_not_allowed refuses
every waiting tell at its first try, with the sender still sending; reader_not_allowed is
counted against each tell, as reader_unknown, and refuses it after some tries. Once the
cause is mended and the refused are sent again, fetches whose searches were refused go
without them for good.
The change waits for a client release that has both, so for (1), still open on 2026-12-28. Every code Arrt stops on
(`SENDER_REFUSED`) is to be compared with what that release does before it.
Arrt's to do in the same change: show a held sender, and refused tells, as the trouble in
the top bar (owner, 2026-11-29); keep the backfill's record of each page, and whether an
address was already told, in a small table of its own; and move what waits and what was
sent across once, by key | user can veto/override]`

### The theme manifest

> **Retired in wave 4g, 2026-10-10.** This section describes manifest major 1:
> the file channel, the 4K render path in each entry, the rotation settings and
> the directive block. The server no longer builds or publishes major 1 (its
> builder and the unversioned route `/walls/{id}/manifest` are gone and answer
> 404, as does `v1`), the directive is gone, and the Player reads only major 2,
> a schedule with presentation masters that it composes itself, pulled from
> `/walls/{wall_id}/manifest/v2`. The current contract is `player-contract.md`
> and `contract/`. *Show now* and *next* republish the wall's schedule
> (`player-contract.md` § What happens to `show_now` and `next`). What follows
> is kept as the record of why the directive was shaped as it was.

The single inter-plane contract. A JSON document written to ART_ROOT by curation,
read by display.

- **Atomicity:** written to a temp file in the same directory and `os.replace`d
  onto the target. POSIX rename is atomic within a filesystem, so display never
  observes a partial manifest. This is the entire concurrency-control story
  between the planes. *(Since 2026-11-19 the one writer is `arrt/atomic.py`, which
  every file the server writes this way uses: a staging name no other writer
  holds, the file synced before the rename and the directory after it, and the
  staging file removed on any failure. A file the server makes again when it is
  missing or empty, a thumbnail or a kept picture's tier, is staged and renamed
  the same way but not synced. The feeds one act decides are staged first
  and renamed as the last step of the transaction that decided them, so a feed
  changes only with what recorded it: `FeedPublisher.publishing`, `programming/feeds.py`.)*
- **Contents:** a schema version, the active theme's identity, the **rotation
  settings** that drive the display timer (`rotation_interval_seconds`, `shuffle`),
  a **directive block** (below), and an ordered list of entries — for each, the
  work id, the path to its prepared 4K render, and the label fields (title, the
  artist's whole name **and its family and given parts**, nationality, dates,
  date, medium, dimensions, commentary). Label *text* crosses; label *rendering*
  does not — which is why the parts cross as data rather than as a styled string:
  the plane that decides how the family name is set is the one that owns the
  panel, and the plane that knows which part is the family name is the one that
  owns the catalogue.
- **The directive block carries interactive commands.** A monotonically increasing
  `sequence` integer plus an optional `pinned_work_id`. When display sees
  `sequence` advance it acts once: with no pin it steps to the next work; with a
  pin it jumps to that work and continues rotating from there.

  > `[DECISION: interactive display commands ride in the manifest as a
  > sequence-nonce directive rather than getting their own channel | the ratified
  > norm makes the manifest the ONLY curation→display channel, and
  > `art_display(action='show_now'|'next')` was otherwise unimplementable — Critic
  > R-17. A directive in the manifest preserves the norm literally and in spirit:
  > still one channel, still one direction, and still no availability coupling,
  > because display works forever off the last manifest and simply stops receiving
  > directives if curation dies | user can veto/override]`

  The manifest is therefore **desired display state**, not merely a list. That
  framing is what makes commands expressible without a command channel.

  **Three semantics pinned before build (2026-07-20)**, because the directive is
  the one place where desired-state and command genuinely differ and none of the
  three follows from "it is a state file":

  - **The sequence is monotonic for the life of the catalogue; a manifest rebuild
    never resets it.** `sync` and theme switches rewrite the entry list but carry
    the current sequence forward unchanged — only `next`/`show_now` increment it.
    Curation owns the counter and stores it catalogue-side, which is what makes
    this cheap to guarantee. A rebuild that reset the counter would read to
    display as an advance (or mask a real one) and fire a phantom directive.
  - **Display persists the last-acted-on sequence in `display-state.sqlite`.**
    Without that, a restarted display re-observes the current manifest and cannot
    tell "already acted" from "new directive" — it would re-execute the last jump
    on every restart, and `Restart=always` makes restarts routine.
  - **Rapid directives coalesce.** Two `next` calls inside one poll interval
    advance the sequence twice but are observed once, producing one step.
    `[DECISION: latest-wins coalescing is accepted | the alternative — replaying
    every intermediate directive — turns the manifest into a command log, which is
    the channel shape the norm rejects; for a human pressing "next", latest-wins
    is also the expected behaviour | user can veto/override]`
  - **On sequence regression, display re-baselines without acting.** A manifest
    whose sequence is *lower* than the last-acted-on value is possible — the
    counter lives in the catalogue, and `operational-spec.md`'s exercised restore
    path can bring back an older one. A regression is not a directive: display
    logs one WARNING, adopts the observed value as its new baseline, and acts
    only on the next advance. Same posture as the unknown-major rule — when the
    channel says something impossible, keep state and say so rather than guess.
    This is what keeps a catalogue restore from replaying a stale pin.

- **Change detection:** display polls the manifest's mtime.
- **The poll interval is set by `next`, not by theme switching.** This is the
  non-obvious consequence of the decision above. A theme change tolerates seconds
  of latency happily; a human pressing "next" and waiting three seconds thinks the
  product is broken. So the interval is **~1 s**, which is one `stat()` per second
  — free — rather than the "few calls a minute" that the list-only design would
  have justified. Polling rather than inotify, deliberately: a mechanism that
  cannot silently unsubscribe.
- **Versioned, despite the co-location exemption.** See Deployment & Version Skew
  — this is where a recorded contradiction gets resolved rather than inherited.

### One manifest per wall — built 2026-08-12

The operator's ruling that **themes are global and assigned per wall**
(`data-model.md` § ThemeAssignment) reaches the inter-plane contract, because
everything above was written in the singular: *the* active theme's identity, *the*
sequence, *the* file. With more than one wall each of those is a per-wall fact.

**The manifest is one file per wall**, `theme-manifest-{wall_id}.json` under
`ART_ROOT` *(since wave 4g, 2026-10-10, `theme-manifest-{wall_id}.v2.json`, the
major 2 feed; old major 1 files are left on disk and read by nothing)*, and each display instance reads only the manifest for the wall it is
configured to serve. The directive semantics above are unchanged — they simply
became per wall, which is what the ruling already did to the counter itself.
*(The directive went with major 1 in wave 4g, 2026-10-10.)*

**The wall is carried by the filename and by nothing inside the document.** That
is deliberate and it is what makes the guarantee structural: a display resolves
one path from its `WALL_ID` and stats it, so another room's manifest is a file it
never opens — not a file it opens and declines to act on. A `wall` field in the
document would be a second answer to the same question, and two answers can
disagree.

`[DECISION: one manifest file per wall, rather than one file carrying a section
per wall | change detection is an mtime poll at ~1 s, and a shared file makes
every wall's display wake on every other wall's change while making "the
manifest's sequence" ambiguous exactly where the coalescing and
sequence-regression rules need it to be singular; per-file also keeps a display
plane unable to read a wall it does not serve | user can veto/override]` *(2026-10-13,
#350: a wall sharing a work with the one republished is republished with it,
since its slots to come are rebuilt to keep the two from showing that work at
once; a wall sharing none is still left alone.)*

**Two consequences, both taken:**

- **The heartbeat took the same treatment**, for the same reason and in the other
  direction — `information-architecture.md` requires health to name which wall is
  silent, and one shared heartbeat file had no way to say it: the second display
  would overwrite the first's report every minute, so a wall that had gone dark
  would read exactly like a wall that was fine. It is
  `display-heartbeat-{wall_id}.json`, and `GET /api/health` carries one reading
  per wall under `walls[]` with a `description` across them.
- **The single-writer table below generalises rather than growing rows.** One
  writer per file still holds; the file set is now indexed by wall.

**How the display plane knows which wall it is.** `WALL_ID` in its environment,
required and with no default, exactly as `TV_ADDRESS` is — because there is no
wall a second device could be guessed onto, and the consequence of a guess is the
failure this whole arrangement removes: a television showing another room's
pictures while every log line reads fine. The value is the id the curation
catalogue minted, read off the Walls screen or `art_display(action='walls')`.

*Direction changed 2026-10-02 (`clients.md`), built in `build-plan-clients.md`
Chunk 03:* a Player no longer reads this file and is not told a wall. It learns
its walls from `GET /client` and pulls each wall's manifest into its own
directory, `CACHE_DIR/<wall id>/manifest.json`; the structural guarantee above
holds by that directory instead — a wall's worker opens only the paths its id
derives. The server's per-wall file is now read by nothing on the Player's side.

**Built 2026-08-12** (`arrt/src/arrt/programming/manifest/builder.py`,
`arrt-player:src/arrt_player/config.py`). The one-wall installation is the degenerate
case: one wall, one manifest, one heartbeat, and behaviour identical to the
single-file form apart from the filename. Neither filename may be imported across
the planes — the isolation norm forbids it — so both were declared twice and held
equal by a root-suite test; the manifest's left the display plane on 2026-10-02
with the file channel, the heartbeat's when Players began POSTing, and since
wave 5 each plane holds its heartbeat key to the contract's `instant_key`
(`arrt-player:tests/test_heartbeat_key.py` and `arrt/tests/contract/test_heartbeat_key.py`).

## Data Ownership & Consistency

**Single writer per store, with no exceptions and no shared tables.**

| Store | Sole writer | Readers |
|---|---|---|
| `catalogue.sqlite` | curation | curation |
| `kept-answers.sqlite` — answers from slow foreign sources, disposable (`persistence/kept.py`), since 2026-10-02 | curation | curation |
| `pictures/` — every picture fetched from outside, kept for good (`library/services/pictures.py`), since 2026-10-06 | curation | curation |
| `sources/<plugin>/` — each source plugin's own copy of what it can fetch again (`SourceContext.data_dir`, interface 1.2); `sources/nga/` holds the NGA's open data, since 2026-10-06 | curation (that plugin) | curation (that plugin) |
| `theme-manifest-{wall_id}.v2.json` — the wall's feed (major 2), **one file per wall**, since 2026-10-09 (wave 4e); served at `/walls/{wall_id}/manifest/v2`. *(The major 1 file, `theme-manifest-{wall_id}.json`, was written beside it from 2026-08-12 until wave 4g, 2026-10-10.)* | curation | Players (over HTTP) |
| image tree (`raw/`, …); presentation masters served by hash at `/media/sha256-{sha256}`. *(`ready/`, the composed canvases, until wave 4g.)* | curation | Players (masters, over HTTP) |
| `display-heartbeat-{wall_id}.json` (a wall's last heartbeat) — **likewise one per wall** | curation, from what the wall's Player POSTs | curation |
| `client-heartbeat-{client_id}.json` (a client's last heartbeat), since 2026-10-02 | curation, from what the client POSTs | curation |

*(Until 2026-11-19 this table listed `display-state.sqlite`, the display plane's
own store, written and read by display alone. It is Arrt Player's now, on the
Player's host, and the heartbeat row named display as the file's writer, which it
was while the planes shared a directory.)*

There is no entity written by both planes, so there is no coordination protocol,
no conflict resolution, and no distributed-transaction problem. That is the payoff
of taking the manifest as the only channel: **the hard part of two-writer systems
is designed out rather than solved.**

> **On the heartbeat and the ratified norm.** The Direction norm governs the
> **server → Player** direction: a Player must never need the server reachable.
> The heartbeat runs the other way and creates no dependency in the protected
> direction: a Player renders from its cache whatever its post is answered. The
> server is the one writer of the file it keeps, from what was posted.
>
> Recorded explicitly because the omission was a real one — the heartbeat was
> introduced in `observability-strategy.md` and initially reached neither of these
> tables (Critic finding), which is how a second channel becomes load-bearing
> without ever being reviewed as one.

### Readiness — the question that was open, and why it dissolved

The recorded open question asked for "the single source of truth for *this artwork
is ready to display*", noting it was reconstructible only by joining six signals
with nothing owning the conjunction, and that an accepted-but-unacquired work is a
legal theme member — so the display plane could select something it cannot render.

**The bug was conflating two different readinesses.**

- **Catalogue readiness** — *can this be rendered?* An original exists, the fetch
  succeeded, the render is current, a mat colour is current. This is curation's
  question, and it is evaluated **at manifest-build time, in exactly one place**.
- **Device readiness** — *is this on the TV?* This is display's question, it lives
  in `display-state.sqlite`, and it never enters the catalogue.

Neither is a stored flag on the work, so neither can drift. **Manifest membership
IS catalogue readiness** — the manifest is the readiness-filtered projection of a
theme, and because it is the only thing display ever sees, the display plane
*cannot* select an unrenderable work. The failure mode is structurally impossible
rather than defended against.

Theme membership stays what it should always have been: a **curatorial** statement
("this belongs in this theme"), not a technical one. A work can be in a theme and
absent from the manifest.

**The cost, which must be paid explicitly.** A work can be in a theme and silently
not on the wall. That is precisely this product's characteristic failure — silence
— so it does not get to be silent: **the manifest build reports its exclusions**,
per work and with a reason, and the curation UI surfaces "3 works in this theme are
not currently displayable, because …". A manifest builder that only returns a list
is an incomplete implementation of this design.

**The five exclusion causes, as built (2026-07-31).** `archived`, `no_original`,
`no_mat_color`, `no_rendition`, `stale_rendition`. Each is a distinct thing a
curator would do something different about, which is the test for whether a cause
earns its own name. **A sixth, `not_in_catalogue`, arrived with the Library's
facade (2026-09-30)** for an id that names no work. The foreign key
`theme_memberships.artwork_id` makes it unreachable from a theme today. It exists
because the facade answers every id it is asked about. *(This said the foreign
keys go at wave 3's store split; that split has no wave, ruling 9 of
2026-11-19.)* The rule itself moved
from the manifest builder to `library/readiness.py`, and the build asks it
through the facade.

**What clears `no_original`, and with it `no_mat_color` and `no_rendition`, for a
newly accepted work (2026-10-02, `build-plan-after-review.md` Chunk 01).** The
acquisition queue (`library/acquisition/queue.py`), one background worker that
fetches each accepted work holding no original, then prepares it (a mat and a
current television canvas), one work at a time. Acceptance and a restore wake it,
and a pass at every start catches up on any work a lost announcement left behind,
so a work reaches its walls with nobody calling `retry_acquisition` and
`regenerate` by hand. The queue adds no readiness state: it changes the inputs the
rule reads, and Programming hears the result as `IMAGE_CHANGED` and `MAT_CHANGED`,
as it does from any other route. A work whose fetch keeps failing stays
`no_original`, and the queue's own record (`data-model.md` § AcquisitionQueue)
says why and when it will try again. A work that already holds an original but
whose render went stale is not the queue's: `stale_rendition` is still cleared by
`regenerate`.

> **"The fetch succeeded" is deliberately not a sixth check** *(settled at build;
> the four-signal sentence above reads as though it were).* Holding an original is
> what a succeeded fetch produces, so the condition is already carried by
> `no_original`. Read instead as "the *most recent* fetch attempt succeeded", it
> would take a work off the wall because a later re-acquisition failed while a
> perfectly good original and a current render were still held — a regression
> wearing a safety check's clothes. The signal is a conjunct of readiness, not an
> independent test of it.

**Archiving removes a work from the manifest and leaves it in the theme.**
Membership is curatorial and readiness is technical, so archiving moves one and
not the other; the work reappears on the wall if it is restored, with no
membership to rebuild.

### Consistency

Eventually consistent, with unbounded staleness by design. A Player picks up a
republished feed on its next poll of the manifest (about once a second, with an
ETag). If the server is stopped, a Player keeps playing the feed it holds: the
schedule runs to its horizon, and past it the contract's replay rule
(`player-contract.md` § Time) keeps the wall rotating. That is the correct
behaviour and not a degraded mode — see Failure Modes.

## Failure Modes & Resilience

There is a network between the server and every Player, and a Player renders
only from its cache, so the server's failures cost a wall nothing it already
holds. Failures of the television, the panel and the Player's own process are
Arrt Player's, in `arrt-player:.prawduct/artifacts/architecture.md`; the rows
this table carried for them until 2026-11-19 are in the Decision Log, under
2026-07-20.

| Failure | Effect on the rest | Intended behaviour |
|---|---|---|
| Server down, restarting or crashed | none **on any wall**; a run actively working dies with it, while one at `awaiting_approval` survives | Each Player keeps playing the feed it holds from its cache — **normal operation, not degradation**, the norm working. But this is *not* "no effect": a run actively working is lost, and **on next start curation reconciles runs left in a process-held state (`resolving_works`, `resolving_images`) to `interrupted`** (`data-model.md` → State Machines). `awaiting_approval` is deliberately NOT reconciled — it is human-held state that must survive a restart. Without reconciliation a crash would strand the run's works as permanently un-re-searchable via constraint 14. Note the server container's memory limit (`mem_limit`, `deploy/nas/compose.example.yaml`) exists to cause exactly this kill |
| Server unreachable from a Player (the network, a NAS reboot) | none on the wall; its feed is not refreshed | **Normal operation, not degradation.** The Player keeps rendering from its cache, as above, and its next poll that is answered brings it up to date. The server sees the wall's heartbeat age, and the health panel and Walls say which wall is silent |
| A Player down | its walls show nothing new; none on the server | The server goes on publishing. The wall's heartbeat ages, and the health panel and Walls name the silent wall |
| A manifest names media the server no longer holds | one work unshowable | `/media/sha256-{sha256}` answers `404`, and the Player skips that work (`player-contract.md` § Transport) |
| A Player asks for a major the server does not publish | that wall's feed not refreshed | The server publishes major 2 alone and answers `404` for any other, and the Player steps down to a major it reads or keeps the feed it holds (`player-contract.md` § The cutover) |
| A Player's token refused | its requests answer `401` or `403` | Nothing on the wall changes: it keeps its cache. The access service logs the refusal, at most once every ten minutes for each client and once for all unknown tokens together (`programming/access.py`, `REFUSAL_LOG_INTERVAL_SECONDS`) |
| Budget exhausted mid-run (the provider refuses — a 403; see `openrouter-api-findings.md`) | discovery halts partially | `halted_by_budget`, a modelled outcome. Already-acquired works stay acquired |
| The picture store grows | **curation only** | There is no ceiling (owner, 2026-10-06), so the store is watched rather than bounded: the health panel and `art_display(action='status')` state its files and bytes, from a walk at most ten minutes old. Nothing deletes a kept picture; the disk-headroom guard ahead of acquisition is unchanged. *(Replaced 2026-10-06 the row for the preview sweep stopping, which retired with the norm.)* |
| The art root's disk full | **the server** | **Built 2026-08-03**: `library/acquisition/space.py` refuses before a fetch begins, sized by `MIN_FREE_BYTES` (2 GiB) and protecting `catalogue.sqlite` on the same device rather than the fetch. It raises rather than recording, because a full disk is a fact about the machine that every work behind this one would hit. **It is not the only one, and this row said it was until 2026-08-04.** The rule is general: a condition no source is at fault for raises, because a `failed` row against a source sends whoever reads it to the museum to look for a problem that is in the deployment. Three qualify today — a full disk, `dezoomify-rs` missing, and a provider with no tile resolver wired — and the next acquisition failure is judged against that rule rather than against this list, which is why the rule is stated here and the count is not. *(Since 2026-11-19 the same rule holds for a fault of the host that surfaces in the middle of one work: a full or read-only disk (`ENOSPC`, `EROFS`) or a database error pauses the acquisition queue and counts against no work, where it used to count against each work in turn and give all of them up in about four days.)* |
| The art root's storage lost or corrupted | catastrophic | The catalogue is the irreplaceable asset. Mitigation is the backup job's generations in `BACKUP_DIR`, a different dataset from the art root (`deploy/nas/compose.example.yaml`); see `operational-spec.md` § Backup and Restore |

**Restart order does not exist**, and that is a property worth naming: neither
the server nor a Player depends on the other being up. Either can start first,
in any order, at any time.

**No unbounded queues between them.** The buffer between the server and a
Player is the feed document, replaced whole at each publish, and the Player's
cache of it, so backpressure is structurally impossible.

## Deployment & Version Skew

**Two repositories, released and deployed separately** (since 2026-10-27). The
server is an image built from a commit of this repository and deployed on the
NAS, and a rollback is the previous image (`deploy/nas/compose.example.yaml`). A
Player is deployed from Arrt Player's repository on its own host. Neither waits
for the other, so skew between them is routine rather than a restart window.
When a release changes both, `deploy/README.md` says which goes first.

**The contract is what absorbs skew.** It is the `arrt-contract` package
(`contract/`), which this repository owns and releases as `contract-v<version>`
tags; Arrt Player names the tag it is built against in its `pyproject.toml`, so
the skew between the two is a version anyone can read. A field a Player needs is
a change to that package here, then a tag the Player takes when it is ready.
Within a major a change is additive; a breaking change is a new major at its own
URL (`/walls/{wall_id}/manifest/v{major}`), the server answers `404` for a major
it does not publish, and a Player steps down to one it reads (`player-contract.md`
§ The cutover). Since wave 4g, 2026-10-10, the server publishes major 2 alone.
Why the manifest is versioned at all is the Decision Log's 2026-07-20 entry.

**No data migration spans the server and a Player**, because no data is shared:
the feed is regenerated, never migrated, and a Player's cache and device state
are its own.

**A migration makes the catalogue one-way.** Since 2026-08-12 some releases drop
a column or a table when they open the catalogue, and a previous image reopening
that file declines to start: the durable store's widening step refuses a NOT NULL
column it cannot default, loudly and before anything is served. So a rollback
across such a migration is a restore: the previous image together with the
catalogue as it was before the migration. Since 2026-11-19 the server takes that
copy itself before a migration that drops something, `pre-migration-<instant>.sqlite`
in `BACKUP_DIR`, and refuses to migrate when it cannot write it (`deploy/README.md`
§ Before an upgrade that drops something). **A rollback that crosses no change to
the catalogue's shape is the previous image alone**, after any statement on the
catalogue that `deploy/README.md` asks for on leaving that release (v0.14.0 has
two, and its generation was left alone on purpose: `release-plan-v0.14.0.md`
§ Rollback), and the code keeps that promise: every open records the shape generation its code expects
(`persistence/file.py` `SCHEMA_GENERATION`, raised by hand at each migration and
held to the shape by `arrt/tests/unit/test_schema_generation.py`), and a release
refuses a file only when it records a higher generation than its own, never for a
higher release number. A rollback across a raised generation is refused by a
release that carries the guard, and is a restore: the open that raised it copied
the file first, and the refusal names the copies beside the file that the older
release opens (2026-11-19, `build-plan-audit-wave-2.md` Chunk 06's amended
DECISION). `operational-spec.md` § Backup and Restore carries the operator's
numbered steps, the journal step among them.

## Scaling Model

Every component is a singleton and will remain one. Nothing scales horizontally,
nothing is replicated, and there is no load balancer, queue, or worker pool. This
is a recorded decision, not an oversight: the targets in
`nonfunctional-requirements.md` are one household, one TV, thousands of works
*(was "hundreds"; amended there 2026-08-10)*.

**The amendment does not weaken this paragraph, and the distinction is the whole
reason it survives unchanged.** Singletons are a decision about *load* — one
curator, one run at a time — and the amendment moved only *catalogue size*, which
no component's replication count answers. What a bigger catalogue does bite is
retrieval and the browser client, both above this layer.

**The known bottlenecks, in the order they will bite:**

1. **The art root's storage.** Tile caching plus ~10 GB of artwork, holding the
   one irreplaceable asset, on NAS storage since 2026-10-02 (on the Pi's SD card
   before then, where it was the first thing to fix). Signal: free space, which
   the disk-headroom guard ahead of acquisition reads.
2. **RAM during a gigapixel acquisition.** The container's memory limit (3 GB in
   `deploy/nas/compose.example.yaml`; the Pi's 8 GB until 2026-10-02) is
   comfortable for the measured
   corpus (largest work 49 MP → ~148 MB loaded; colour work is downsized to 2048²
   first, ~100 MB). A genuine 1–2 gigapixel Google Arts & Culture scan is 20–40×
   that and is the one input that could exhaust the limit. Signal: peak RSS of the
   server's container. Mitigation if it bites: a cap on stored source resolution, which
   is an open acquisition-pipeline decision anyway.

   **The other memory path is a preview, and unlike an acquisition it is driven
   by a stranger.** A preview URL comes out of a museum's JSON response and the
   fetch follows redirects, so both its size and its final host are the
   provider's choice, and the bytes are held whole in RAM before anything
   reaches disk. That read is bounded at `PREVIEW_MAX_BYTES` and enforced while
   streaming, so the ceiling — not the box — is what an endless body costs. The
   curation process's memory bound (the retired unit's `MemoryMax`; the
   container's `mem_limit` since the server moved) sits behind it and would contain the blast to "curation
   dies" rather than "the wall goes dark", which is worth stating because it
   made the unbounded read look survivable: a run lost to a thumbnail is still
   the tail wagging the dog.
3. **Nothing else.** SQLite at low thousands of rows, one concurrent user, and one
   discovery run at a time are not going to be problems and should not be designed
   for.

**Deliberately not scaled for:** multiple households, concurrent discovery
runs, and any form of high availability. These sit in the product brief's
*accommodate* list — designed around, not built. **Several walls and several
Players are the design** (one manifest per wall since 2026-08-12, a client per
host since 2026-10-02); the server stays a singleton. *(Until 2026-09-30
multiple TVs and multiple display planes were on the not-scaled-for list too.)*

## Cross-Cutting Runtime Concerns

**Correlation.** A discovery run id is the correlation key across the curation
plane and is carried in structured logs. It does **not** cross into a Player,
and should not: the manifest is a statement of current state, not a record of the run
that produced it. Display correlates on work id. Detail belongs to
`observability-strategy.md`.

**Time.** UTC everywhere internally; local time only at render (label dates, the
sun-position brightness loop on the Player, which is inherently local). One non-obvious
consequence already recorded: the OpenRouter key's spend limit resets at midnight
**UTC**, so the product's "month" is the UTC calendar month regardless of where the
curator lives.

**Configuration and secrets.** Environment variables with a `.env` file, per the
existing preference that deployment values never live in source. The server and
each Player read their own configuration at start, and a change restarts that
process only. **Nothing must agree between them but what the contract carries:**
a Player is configured with the server's address and its client's token, and
learns its walls and label outputs from `GET /client` (`clients.md`). *(Until
2026-10-02 `ART_ROOT` was the one value the two planes on the Pi had to agree
on; a mismatch was a silent failure, with curation writing manifests nobody
read.)*

**"Panel geometry" was one name for two different physical panels, and separating
them is what dissolves the shared-value problem** (2026-07-20):

- **The TV panel's physical geometry** (this deployment: 50", 16:9 — the worked
  examples elsewhere stay at 42" deliberately, as arithmetic demonstrations) is
  **curation's alone**. The mat is specified in physical inches and the resolution
  floor is a minimum size on the wall, so curation needs it to judge a source, to
  show the curator what a work would look like, and to compose the mat into the
  `tv_display` rendition. Display receives that rendition already composed and
  never needs the TV's size. *(Reversed by wave 4g, 2026-10-10: the TV panel's
  geometry is now the **Player's alone**. The server judges a source against
  `QUALITY_MINIMUM_PX` (wave 4b) and a wall's reported screens (wave 4e), and
  reads no `TV_PANEL_*`, `MAT_WIDTH_INCHES` or `MAT_BOTTOM_WEIGHT`; the Player
  reads them under the same names and composes the mat.)*
- **The e-paper panel's geometry** (1448×1072) is **display's alone**, for label
  typesetting. Curation never needs it.

Neither is shared, so neither can drift between planes — the quiet-mismatch risk
this section previously described for panel geometry does not exist once the two
are named apart. **Nothing may hardcode either panel's size**: the product must run
on whatever Frame someone owns. See `operational-spec.md` § Configuration.

API keys are the server's alone. A Player holds its client token and its own
device credentials (the television's pairing token), which are device state and
live on its host.

**Threads, and how many of each thing run at once.** The service layer is
synchronous and reached from threads: the HTTP handlers on Starlette's worker
threads; MCP's tool calls on a pool of MCP's own, `MCP_CALL_THREADS` (16), and
Ask's tool calls and taste reads on Ask's, `ASK_CALL_THREADS` (8), so a hold on
one surface never takes a thread from the other
(`arrt/src/arrt/services/threads.py`; since audit wave 3, 2026-11-25, where both
shared asyncio's default executor); and the background threads (the scheduler,
the acquisition queue, the topic sweep, each Get). A call that finds its pool full
waits its turn, first come first served, and the journal says so once a call
(`tool_call.queued`). A look's preview fetches are bounded process-wide,
`PREVIEW_FETCHES_AT_ONCE` (48), the rest waiting in order
(`arrt/src/arrt/library/services/look.py`, `look.pictures_wait`). Every one of
these reaches the one catalogue connection behind its reentrant lock, so the
pools bound how many wait there, not how many run in it.

**Environment parity.** The server runs unmodified on a developer Mac: it is a
FastAPI app over a filesystem and an HTTP client, and its container image runs
the curation suite in its test stage (`deploy/README.md` § The server on the
NAS). A Player's parity story, with the two device interfaces that cannot be
faked end to end (the television and the panel), is Arrt Player's.

## Decision Log

**2026-09-30 — Three roles, two deployables; co-location reversed.** The owner
split the product into a Library (procure, maintain, upgrade, enhance), Programming
(walls, playlists, hanging) and a Player (render to a screen), and collapsed the
first two into one server "with seams to allow future separation". The server
moves to the operator's NAS and Players stay at the walls. This **reverses
2026-07-20's "both planes run on the Raspberry Pi"**. That decision's accepted
trade-off, one hardware failure domain with curation competing for the Pi, no
longer has to be carried, and its benefit (no network contract) is exchanged
for a pull-to-cache contract that keeps the availability norm true. *Alternatives:*
three processes now (rejected: a second server for no consumer), and a monorepo
forever (rejected by the owner, who wants a Player that "reads that library" as
an independent product; the repo split is sequenced last, after the contract
settles). Full record: `re-architecture.md`.

**2026-09-30 — Compositing moves to the Player.** Reverses the 2026-07-20 reading
in `data-model.md` that a 3840×2160 matted canvas is "a property of the artwork's
presentation, not of a device". Plural screens (an LCD, a portrait monitor, a
caption in the mat) make that canvas device-specific. The Library keeps the
Original, the mat colour and the label text, and publishes a device-independent
presentation master. *Trade-off accepted:* the Pi composes, which the retired
"move image work off a Pi 4" rationale once argued against. That rationale was
already withdrawn (below), and a capped presentation master bounds the work.

**2026-07-27 — The catalogue's durable tier is first-party code shaped to the
`DurableStore` contract, and no framework dependency is taken.** The recorded plan
was to adopt the operator's three-tier framework for the catalogue. Reading it
before building against it retired the plan's target configuration and its stated
reason at once: its L1 tier is a *named in-memory* database, so an "L1-only SQLite"
catalogue persists nothing across a restart; it ships no SQLite durable backend, so
the tier that actually persists is this product's own code under every
configuration; and its collections are async throughout with no query API, which
would convert three layers to async against the ratified "async at the I/O
boundary, synchronous core". *Trade-off accepted:* the compatibility is structural
rather than enforced — nothing fails if the foreign protocol changes, and the
divergences (sync methods, no `conn` handle, no `cas` fence) are enumerated in
`persistence/durable.py` rather than asserted as parity. *Consequence:* the
"on-ramp to the framework's agents" rationale is retired and must not be cited;
`3tears-models` depends on neither this contract nor that framework's core.

**2026-07-20 — Both planes run on the Raspberry Pi, sharing a data directory.**
Reverses the recorded plan that curation would run on a desktop, NAS, or second Pi.
Operator's call. The image-processing rationale for offloading was checked and does
not hold: the existing code downsizes to 2048² before colour work, so peak memory
is a few hundred MB against 8 GB. Co-location removes the split's cost (network
contract, sync, two deployments) while keeping its benefit (independent restart).
*Trade-off accepted:* one hardware failure domain, and the curation process now
competes for the Pi's resources with the display daemon. *Consequence:* the
"moves work off a Pi 4" rationale is retired and must not be cited anywhere.

**2026-07-20 to 2026-10-02 — Two planes on one Raspberry Pi, as built.**
*(Moved here on 2026-11-19 from § Overview & Topology, § Components (the display
plane), § Communication & Boundaries, § Failure Modes & Resilience and §
Deployment & Version Skew, as those sections said it until then, when they were
rewritten to the server on the NAS and Players on their own hosts. Kept as
written, including its own dated notes.)*

Two processes, one machine, one shared directory, and exactly one file between
them. That is the whole system, and the shape is deliberate: the split exists so
the wall keeps showing art while the curation process is restarted, upgraded, or
crashing — not because the work is too big for one box.

> **Direction changed 2026-09-30. Read `re-architecture.md` first.** Everything
> below describes the system **as built**, and it stays accurate until the wave
> that changes each part lands. The **target** is different in three ways:
> - **Three roles in two deployables:** a server (Library plus Programming) on
>   the operator's NAS, and a Player at each wall.
> - **The channel between them** is an HTTP manifest plus immutable media, which
>   the Player pulls into a local cache. It replaces the shared directory.
> - **The Player composes the mat** for its own screen.
>
> The first Direction norm below is amended and `in-transition`. The second and
> third gain rulings. Four new norms for the Library/Programming seam are born
> `in-transition` at the end of § Direction. The Decision Log's 2026-09-30
> entries record the reversal of the 2026-07-20 co-location decision.
>
> **Since wave 5 (2026-10-27) this repository holds the server only.** Where a
> norm below binds the Player's code, its guard runs in Arrt Player's own
> repository, and a path written `arrt-player:<path>` names a file there. The
> norm statements stay here, beside the contract they constrain.

**Overview & Topology**

**One host.** Raspberry Pi 4 Model B, 8 GB, Raspberry Pi OS Trixie, booting from
SD card. Both processes run here. This is a **2026-07-20 change** from the
recorded plan (curation on a desktop, NAS, or second Pi) — see Decision Log.

```
                    ┌──────────────────── Raspberry Pi 4 (8 GB) ───────────────────┐
                    │                                                              │
  MCP clients ─────►│  ┌─────────────────────────┐                                 │
  (Claude Code,     │  │  curation                │  writes                        │
   in-UI agent)     │  │  Python 3.14 venv        ├───────────┐                    │
                    │  │  FastAPI + uvicorn       │           │                    │
  Browser ─────────►│  │    /        web UI       │           ▼                    │
  (curation UI)     │  │    /api/*   HTTP API     │   ┌──────────────────────────┐ │
                    │  │    /mcp     MCP (SHTTP)  │   │  ART_ROOT (shared dir)   │ │
                    │  │                          │   │                          │ │
                    │  │  discovery · acquisition │   │   catalogue.sqlite  (C)  │ │
                    │  │  image prep · mat colour │   │  theme-manifest-<wall>(C)│ │
                    │  └───────────┬──────────────┘   │   raw/ ready/ thumbs/    │ │
                    │              │                  │   tv-thumbs/ tile-cache/ │ │
                    │              │                  │   pictures/ sources/     │ │
                    │              │                  │   kept-answers.sqlite    │ │
                    │              │ HTTPS            │                          │ │
                    │              ▼                  │   display-state.sqlite(D)│ │
                    │   OpenRouter, museum APIs,      └────────────┬─────────────┘ │
                    │   Google Arts & Culture                      │ reads         │
                    │                                              ▼               │
                    │                                 ┌──────────────────────────┐ │
                    │                                 │  display                 │ │
                    │                                 │  Python 3.13 venv        │ │
                    │                                 │  systemd Restart=always  │ │
                    │                                 │  rotation · label render │ │
                    │                                 └────┬──────────────┬──────┘ │
                    └──────────────────────────────────────┼──────────────┼────────┘
                                                 LAN ws    │              │ SPI
                                                           ▼              ▼
                                                    Samsung Frame TV   e-paper HAT
                                                                       1448×1072

  (C) = written by curation only    (D) = written by display only
```

*(Wave 4g, 2026-10-10: `ready/` in this drawing held the server's composed
television canvases. Nothing writes it now; a deployment that has one may
delete it. The display box's "rotation" is the schedule programme reading
manifest major 2.)*

**Target topology (2026-09-30, `re-architecture.md`).** None of this is built yet. *(Wave 4g, 2026-10-10: much of it is now: the HTTP feed and media routes, the heartbeat, the Library/Programming packages, and each Player composing its own wall. The drawing was updated to drop the directive and name the major 2 route; `re-architecture.md` § Order of work says what is built.)*

```
            ┌──────────── operator's NAS (container) ─────────────┐
 Browser ──►│  server                                              │
 MCP ──────►│   ├─ Library      works · originals · facets · mat   │── HTTPS ──► OpenRouter,
            │   │               discovery · Watches · scheduler    │             museum APIs
            │   │               presentation masters (by hash)     │
            │   └─ Programming  playlists · walls · hanging ·      │
            │                   tags · heartbeats                  │
            │   GET /walls/{id}/manifest/v2   GET /media/{hash}    │
            │   POST /walls/{id}/heartbeat                         │
            └───────────────────────┬──────────────────────────────┘
                                    │ LAN HTTP, pulled
          ┌─────────────────────────┼─────────────────────────┐
          ▼                         ▼                         ▼
   Player (Pi, wall A)       Player (Pi, wall B)       Player (Mac, wall C)
   local cache · composes    local cache · composes    local cache · composes
   Samsung Frame + e-ink     HDMI LCD, caption in mat  monitor, caption in mat
```

**Why the product is split at all.** The original rationale — "it moves gigapixel
fetching, k-means over LAB arrays, and 4K compositing off a Pi 4" — **is no longer
true and must not be cited.** Co-location retires it. What survives:

1. **The display plane's Python version is pinned by hardware.** The IT8951
   e-paper driver compiles Cython from 2023 sources targeting 3.12/3.13, while the
   curation plane runs 3.14. Two venvs on one host is the cheap resolution, and it
   stays the resolution whatever the curation floor turns out to be.
   **What holds that floor is stated once, in `project-preferences.md` §
   Language & Runtime, and is not repeated here** — this item said the floor
   "rests on the models package alone" and was still saying it after that package
   moved to a test-only group. As of 2026-08-02 no default dependency requires
   3.14, so **this leg of the split is the weakest of the three** and the two
   below carry it: read them as the reasons, not this one.
2. **The wall must not go blank when curation restarts.** This matters *more* on
   one box, not less: during development the curation process is restarted
   constantly, and a single-process design would blank the TV every time.
3. **"E-paper behind an interface" becomes a process boundary** rather than a
   convention someone has to respect.

**What co-location removed.** The split's real cost was the distributed-systems
tax — a network contract, sync, two deployments, two failure domains to reason
about. A shared filesystem pays that down to near zero. The split got *cheaper*
when it stopped being distributed.

**Honest note on the classification.** `multi_process_distributed` remains the
recorded characteristic and this artifact remains warranted — two processes that
can fail independently is the trigger. But the product is now multi-process and
*not* distributed, which is why the resilience section below is much shorter than
it would otherwise be: there is no network partition between planes, because there
is no network between planes.

**display**

- **Purpose:** make the physical world match the manifest.
- **Platform:** Python 3.13 venv, systemd `Restart=always`. Genuinely always-on.
- **Owned state (sole writer):** `display-state.sqlite` — TV content-id bindings,
  per-work upload status, last selected work, whether this device has already
  switched the set's own slideshow off, and the last-acted-on directive sequence
  (see § The theme manifest). *(Wave 4g, 2026-10-10: the directive sequence is
  gone with manifest major 1; the Player reads only major 2.)*

  *(**Two corrections from building it, 2026-08-06.** "Brightness state" was
  listed here and is deliberately **not** persisted: it is recomputed from the sun
  and the clock on a timer, so a stored copy could only ever be a value that has
  gone stale — including after somebody moves the brightness with the remote —
  and the cost of not having it is one idempotent call on restart. The slideshow
  flag replaced it, and that one genuinely must survive a restart: `Restart=always`
  makes restarts routine and the call is only correct to make once.)* **Panel geometry
  is deliberately not listed** (corrected 2026-07-20 — it appeared here while
  every other artifact makes it *configuration* both planes read): a copy held as
  device state could drift from the value curation judges sources against, which
  is exactly the quiet mismatch `operational-spec.md` § Configuration warns
  about. Beyond `TvBinding`, this store's schema is display-internal and
  deliberately deferred (`data-model.md` § Deliberately not modelled).
  This is the ratified data-model norm ("per-device runtime state never lives in
  the catalogue") given a process to live in.
- **Reconciliation loop, as built (2026-08-06/07):** poll the manifest's mtime
  (~1 s) → adopt a new one, refusing an unrecognised major and keeping the last
  good document → reconcile the binding table against the set, removing what it
  holds that nothing accounts for → apply sun-position brightness → act on at most
  one directive → rotate when the interval is up. *(Wave 4g, 2026-10-10: the
  Player now pulls its feed over HTTP and reads only major 2: no directive, and
  the schedule programme (`programmes/schedule.py`) decides what is on the wall
  from the schedule's times rather than an interval timer.)* **Uploads are carried one per
  pass rather than batched on adoption**, so a fresh install shows something in
  seconds instead of blanking the wall for the five minutes forty uploads take.
  **A selection is confirmed by the set's own `image_selected` announcement**
  before anything is logged or recorded (§ Failure Modes). That callback is
  registered by the television seam, per connection. **The library keeps one
  handler per event rather than a list**, so a second subscriber registered
  directly would replace the confirmation handler rather than join it — silently,
  after which every rotation falls to its timeout and reports a wall that will not
  move while the newcomer works perfectly. That hazard is closed as of 2026-08-07:
  the seam fans the announcement out through `TvClient.observe_selections`, which
  resolves the pending selection first and then hands the announcement to every
  observer, isolating each so one that raises costs neither another observer nor
  the socket's reader task. Adding a listener is therefore safe; registering one
  with the library directly is still not, and nothing should.
- **Renders the e-paper label** (decided 2026-07-20 — see Decision Log). The
  **e-paper panel's** geometry (1448×1072) stays with the plane that owns that
  panel. Display does *not* render the mat — the mat is composed by curation into
  the `tv_display` rendition, so display never needs the TV's physical size.
  **The label follows what the set says is on the wall, not what this plane put
  there** — those differ whenever somebody picks a work with the remote, and a
  label driven only from the rotation would then name the previous picture for up
  to a full interval. It is the person standing in front of the wall who cannot
  tell a confident wrong label from a right one, so a picture the manifest cannot
  name gets an empty label rather than a stale one.
- **Direction changed 2026-09-30:** the sentence above ("display does *not*
  render the mat") is true of the built code and is reversed in wave 4
  (`re-architecture.md` § Compositing moves to the Player). The Player will
  compose for its own geometry and gain a framebuffer backend beside the
  Samsung one. *(Reversed in the code by wave 4g, 2026-10-10: the server no
  longer makes a `tv_display` rendition, and each Player composes its own mat
  from the presentation master, reading `TV_PANEL_*`, `MAT_WIDTH_INCHES` and
  `MAT_BOTTOM_WEIGHT` itself.)*
- **Must never:** write the catalogue, write the manifest, call the curation
  process, or import curation code.

**Communication & Boundaries**

| # | Channel | Transport | Direction | Sync | Contract lives in |
|---|---|---|---|---|---|
| 1 | Theme manifest | File in ART_ROOT, atomic write + rename | curation → display | async | Below, and `boundary-patterns.md` |
| 2 | Image tree | Files in ART_ROOT | curation → display | async | Path convention, below |
| 2b | **Heartbeat / display status** | File in ART_ROOT, atomic write + rename | **display → curation** | async | `observability-strategy.md` § The Health Surface |
| 3 | MCP tool surface | Streamable HTTP at `/mcp` | external client → curation | sync | `api-contract.md` |
| 4 | UI HTTP API | HTTP JSON at `/api/*` | browser → curation | sync | `api-contract.md` |
| 5 | TV control | LAN websocket (`samsungtvws`) | display ↔ TV | async both ways | Foreign API |
| 6 | E-paper | SPI | display → panel | sync | Foreign API |
| 7 | Model + search | HTTPS | curation → OpenRouter | sync | Foreign API |
| 8 | Sources | HTTPS | curation → museum APIs, GA&C | sync | Foreign API |
| 9 | **Registry** *(2026-10-01)* | HTTPS to constant endpoints, no redirects followed: POST to the query service, since 2026-10-05 GET to the Commons API for a picture's pixel size, and since 2026-12-23 GET to Wikipedia's for an article's opening. Since 2026-12-24 also GET for a small copy of a picture, whose redirects are followed by hand among Commons' own hosts (`security-model.md` § Registry text) | curation → Wikidata's query service; Commons; Wikipedia | sync | `wikidata-findings.md`; `library/registry/` |

**Trust boundaries.** Channels 3 and 4 are the only inbound ones, and both are
reached on the LAN, through the house's LAN-only reverse proxy, rather than by
public exposure — the network layer carries the trust boundary, which is what keeps
`security-model.md` short. Channel 5 crosses onto the LAN. Channels 7 and 8 reach
the open internet and are where prompt-injection content enters; bounds are in
`security-model.md`. Channel 9 reaches it too, and what comes back is
anyone-editable text shown in the curator's browser rather than read by a
model: `security-model.md` § Registry text records what bounds it.

**Channels 1 and 2 are not trust boundaries** — same host, same user, same
filesystem. They are *coordination* boundaries.

> **Direction changed 2026-09-30.** Channels 1, 2 and 2b become LAN HTTP in waves
> 2–3: a manifest GET, a media GET by hash, and a heartbeat POST. At that point
> they **are** trust boundaries (a listener on the LAN), which `security-model.md`
> takes up. Channel 5 moves with the Player, and a framebuffer output joins it.

**Failure Modes & Resilience**

There is no network between the planes, so most of the usual multi-runtime failure
catalogue does not apply. *(True as built. From wave 2 there is a network
between server and Player, and the rows to add are server unreachable, which
the Player keeps rendering from its cache, a normal condition; a stale cache
past a threshold, which is reported in the heartbeat; and a media hash that
fails to fetch, which skips that work, the same as today's missing-file row.
See `re-architecture.md`.)* What remains:

| Failure | Effect on the rest | Intended behaviour |
|---|---|---|
| curation process down/restarting/crashed | none **on display**; a run actively working dies with it, while one at `awaiting_approval` survives | Display keeps rotating the last manifest indefinitely — **normal operation, not degradation**, the norm working. But this is *not* "no effect": a run actively working is lost, and **on next start curation reconciles runs left in a process-held state (`resolving_works`, `resolving_images`) to `interrupted`** (`data-model.md` → State Machines). `awaiting_approval` is deliberately NOT reconciled — it is human-held state that must survive a restart. Without reconciliation a crash would strand the run's works as permanently un-re-searchable via constraint 14. Note the server container's memory limit (`mem_limit`, `deploy/nas/compose.example.yaml`) exists to cause exactly this kill |
| display process down | none to curation; wall freezes | TV stays in art mode holding the last work; label goes stale. systemd restarts |
| Manifest references a missing image file | one work unshowable | Display **skips it, logs at WARNING, continues the rotation.** Never crashes, never blanks the wall. Fatal-for-one-item, per the recorded error taxonomy |
| Manifest has an unknown major schema version | new theme not adopted | Display **keeps the previous manifest** and logs at ERROR. Refusing to guess beats rendering a misparse |
| TV unreachable / websocket drop | rotation stalls | Retry with backoff; the TV holds its last image. Expected operating condition, not an incident |
| **TV reachable, panel dark: it takes selections and displays none of them** | rotation stalls, and every call reports success | **The one failure a return value cannot carry**, and it is the everyday condition of a set someone switched off — measured on the deployment's own television (`arrt-player:.prawduct/artifacts/samsung-tv-state-findings.md`): uploads, deletions, listings and brightness all work, while `select_image` is accepted, raises nothing, emits no event, and changes nothing. So **a selection is confirmed by the set's own `image_selected` announcement**, which carries the id and an `is_shown` flag and does not fire at all in this state. It is the *only* sound signal: the set answers a "what are you displaying" question with the art-store slot, unchanged by anything this product selects, so the obvious confirming *read* reports every real rotation as a failure and parks the wall on one picture (measured 2026-08-07, both directions). Because the announcement is pushed rather than polled, **asking and confirming are one operation** at the television seam — a listener registered after the request races an answer measured arriving in half a second. A selection that did not land is its own outcome rather than a failure to show one work: the pass ends instead of walking the theme, the place in the rotation is given back rather than consumed, a `show_now` is left unconsumed by the same rule an outage leaves it unconsumed, and nothing is recorded as having been on the wall. Said **once**, with the set's own art-mode flag in the line, and said again when it recovers. **Backed off from on the same ladder as an unreachable set** (5 s doubling to 300 s, reset on recovery), because the rotation timer governs rotation and nothing governed the directive path: an unconsumed `show_now` — which is the correct thing to leave behind — would otherwise be re-asked once per poll all night. *(Since wave 4g,
2026-10-10, there is no directive path: a `show_now` is a republished schedule,
which the Player shows when the set is back in art mode.)* The cost is that the wall resumes within the current wait of someone switching the set on rather than instantly, which is the same trade this plane already makes for a television that has gone away |
| E-paper write fails | label stale | Log and continue; never let a panel failure stop the TV rotation |
| Budget exhausted mid-run (the provider refuses — a 403; see `openrouter-api-findings.md`) | discovery halts partially | `halted_by_budget`, a modelled outcome. Already-acquired works stay acquired |
| The picture store grows | **curation only** | There is no ceiling (owner, 2026-10-06), so the store is watched rather than bounded: the health panel and `art_display(action='status')` state its files and bytes, from a walk at most ten minutes old. Nothing deletes a kept picture; the disk-headroom guard ahead of acquisition is unchanged. *(Replaced 2026-10-06 the row for the preview sweep stopping, which retired with the norm.)* |
| SD card full | **both planes** | The one genuinely shared failure. **Built 2026-08-03**: `library/acquisition/space.py` refuses before a fetch begins, sized by `MIN_FREE_BYTES` (2 GiB) and protecting `catalogue.sqlite` on the same device rather than the fetch. It raises rather than recording, because a full disk is a fact about the machine that every work behind this one would hit. **It is not the only one, and this row said it was until 2026-08-04.** The rule is general: a condition no source is at fault for raises, because a `failed` row against a source sends whoever reads it to the museum to look for a problem that is in the deployment. Three qualify today — a full disk, `dezoomify-rs` missing, and a provider with no tile resolver wired — and the next acquisition failure is judged against that rule rather than against this list, which is why the rule is stated here and the count is not. *(Since 2026-11-19 the same rule holds for a fault of the host that surfaces in the middle of one work: a full or read-only disk (`ENOSPC`, `EROFS`) or a database error pauses the acquisition queue and counts against no work, where it used to count against each work in turn and give all of them up in about four days.)* |
| SD card corruption | catastrophic | The catalogue is the irreplaceable asset and it lives here. Mitigation is off-device backup — see `operational-spec.md` |

**Restart order does not exist**, and that is a property worth naming: neither
plane depends on the other being up, so systemd unit ordering between them is
unnecessary. Either can start first, in any order, at any time.

**No unbounded queues anywhere.** The only inter-plane buffer is a single file that
is overwritten, so backpressure is structurally impossible.

**Deployment & Version Skew**

> **Direction changed 2026-09-30.** "One deploy unit in practice" ends at wave 3,
> when the server runs as a container on the NAS and the Player stays on the Pi.
> After wave 5 they live in separate repos. Skew then becomes routine rather than a
> restart window, and the manifest's major/minor rule below is what absorbs it.
> Contract fixtures pinned by the Player's tests are what enforce it
> (`re-architecture.md` § Seam 2).
>
> **Landed 2026-10-27 (wave 5).** Arrt and Arrt Player are two repositories
> (brookstalley/arrt and brookstalley/arrt-player), released and deployed
> separately. The contract is the `arrt-contract` package, which this
> repository owns and the Player pins by tag (`contract-v<version>`), so the
> skew between the two is a version number anyone can read in the Player's
> `pyproject.toml`. A field a Player needs is a change to that package here,
> then a new tag the Player takes when it is ready. The text below describes the
> single-repository deployment that ran until then.

**One deploy unit in practice, two in principle.** Both planes live in one git
repo, are updated together (`git pull` plus two `systemctl restart`s), and there is
no scenario in which someone deliberately runs an old display against a new
curation.

**But skew still exists, and this is where a recorded contradiction gets
resolved.** `api-contract.md` exempts the curation↔display contract from stability
obligations as "single consumer, deployed together" — which the availability norm
contradicts, because deployed-together and survives-independently are not
compatible claims. The resolution is neither exemption nor a full compatibility
regime:

> **The manifest carries a schema version. Display refuses a manifest whose major
> version it does not recognise and keeps the one it has.**

That is a *small* obligation, and it is sized to the real risk. The two processes
restart independently even in a co-located deploy — there are seconds to minutes
during an upgrade where a new curation has written a manifest that an
old display is still reading, and a Pi that reboots mid-upgrade can extend that
window to "until someone notices". Without a version field the failure there is a
misparse rendering wrong art or a crash loop blanking the wall; with one it is a
logged refusal and yesterday's theme still on the wall.

**So the contract is not "no stability obligation".** It is: additive changes are
free, breaking changes bump the major version, and the display plane's response to
an unrecognised major is defined. `api-contract.md` now says exactly that
(amended 2026-07-20) — the blanket exemption is retired there too, so this
obligation reads as discharged, not outstanding.

**No data migration spans the planes**, because no data is shared — the manifest
is regenerated, never migrated. That half is unchanged and structural.

**Rollback stopped being `git checkout` plus two restarts on 2026-08-12**, and
the sentence said it for the whole life of the product before that. What changed
is *within* the curation plane: the walls migration drops `themes.is_active` and
the singleton `directive` table, and a previous release reopening that file hits
the durable store's widening step, which refuses a NOT NULL column it cannot
default. **The plane declines to start**, which is the good half — loud,
immediate, and before anything is served, where the alternative is a release
quietly reading a catalogue it does not understand. The missing half was the
record.

So a rollback **across a migration is a restore, not a checkout**: check out the
previous commit, put back the `catalogue.sqlite` copied before the deploy (since
2026-11-19 the server takes that copy itself before a migration that drops
something, `pre-migration-<instant>.sqlite`, and refuses to migrate when it cannot
write it), then restart both. **The backup is the rollback plan** — without one, rolling back
across this migration is not possible, and re-creating what the migration removed
by hand would reset the directive counter it was careful to carry. A rollback
that crosses no migration is still the old two-step. `operational-spec.md`
§ Routine Operations carries the operator-facing form. *(2026-11-19: the server
is a container now, so the "two-step" is the previous image alone, and from the
release carrying the catalogue's shape generation the code says which rollbacks
those are: a file recorded at the previous release's generation or a lower one
opens, one recorded at a higher generation is refused naming the copies that
open (§ Deployment & Version Skew above; `operational-spec.md` § Backup and Restore).)*

**2026-07-20 — The theme manifest file is the only inter-plane channel.**
Alternatives: a full local mirror on the Pi (rejected — a sync problem with a
conflict story, and nothing asks the Pi to make curatorial decisions); the display
plane polling curation over HTTP with a cache fallback (rejected — makes display a
client of curation, so the norm is satisfied only by a fallback path that is never
exercised until it matters). *Trade-off accepted:* the display plane cannot switch
themes on its own.

**2026-07-20 — The e-paper label is rendered on the display plane.** Alternative:
render on curation alongside the 4K TV image. Rejected because it would put panel
geometry in the catalogue, which the ratified data-model norm forbids and whose
2024 incarnation (`label_file` named `_w648_h480`) is that norm's cited
anti-pattern. Text rendering is cheap; it was gigapixel compositing that did not
belong on a Pi. *Secondary benefit:* keeps the PyGObject/Pango/cairo system stack
off the curation venv, where `pycairo` has no aarch64 wheel and would need a source
build.

**2026-07-20 — FastAPI serves the curation plane.** Alternatives: Starlette
directly (rejected — hand-written validation for an API recorded as needing typed,
paginated, partial data, and validation logic tends to leak into handlers, which
the service-layer norm forbids); `FastMCP.custom_route` alone (rejected — a minimal
API at lowest route precedence, making the UI surface a second-class citizen of the
MCP server rather than a peer). Neither of the operator's production MCP servers is
a precedent — hallucinote is stdio-only, cordyceps is C# on a hand-rolled
`HttpListener` — so this was decided on merits rather than inherited.

> **Integration hazard, recorded because it is silent and non-obvious.** Starlette
> does **not** run a mounted sub-app's lifespan. `Mount("/mcp",
> app=mcp.streamable_http_app())` therefore fails *every* request with
> `RuntimeError: Task group is not initialized` unless the host application enters
> `session_manager.run()` in its own lifespan
> (`mcp/server/streamable_http_manager.py:143-144`). Two related constraints:
> `session_manager` raises if touched before `streamable_http_app()` has been
> called, and `.run()` may be entered only once per instance. The SDK names this
> exact use case as supported (`fastmcp/server.py:263-265`), but the failure mode
> for getting it wrong is total and gives no hint about lifespans.

> **Re-verified 2026-07-27 against the installed SDK, mcp 1.28.1** (the pin had
> moved from the 1.27 this was written against). All three constraints hold
> verbatim: `handle_request` raises `RuntimeError("Task group is not
> initialized. Make sure to use run().")` when `_task_group is None`
> (`streamable_http_manager.py:159-160`); `run()` guards re-entry with
> `_has_started` under a lock; `FastMCP.session_manager` raises unless
> `streamable_http_app()` has been called. The one addition: `streamable_http_app()`
> sets its *own* Starlette lifespan to `self.session_manager.run()`
> (`fastmcp/server.py:1044`), which is precisely why mounting that app under a
> host is silent — the correct lifespan exists, mounted where nothing runs it.

**2026-07-27 — The service layer stays the shared implementation; MCP is not
built as a client of the HTTP API.** Raised as a direct question: does `3tears`
offer an abstraction that makes shipping the API and the MCP surface one job?
Investigated against the checkout at `0e37d8b3`. **It does not** — no package
renders one declaration to both surfaces. `McpTool` is MCP-only and carries a
hand-written `input_schema`; `APIRouter`/`fastapi` appears twice in the whole
repo, in a scrape sidecar and a channels webhook test, with no shared route
layer.

What 3tears *does* have is a different answer to the same problem, and it was
weighed on merits: `PlatformHttpClient` exists so that **MCP tool handlers call
the product's own REST API** (`packages/mcp/.../http_client.py`, whose docstring
gives `list_conversations` delegating to `client.get("/api/v1/admin/conversations")`
as the worked case). Parity is real under that shape — but rejected here for
three reasons, in ascending order of weight: an in-process loopback hop and
double serialisation to reach code already in memory; `3tears-mcp` drags
`3tears-epoch` and `3tears-nats`, and its mandatory default-deny
`required_permission` is backed by a Postgres `mcp_tool_grants` table with
nothing in this single-principal product to gate. **The decisive one is a
stability consequence not previously recorded anywhere:** `api-contract.md`
grants the HTTP API *no* stability obligation because it ships with its only
consumer, while the MCP surface carries a real external one. Building MCP on
top of HTTP would silently promote the UI's API to a frozen contract and make
every UI-driven shape change a breaking change on an external surface. The
service layer delivers the same single implementation one rung lower, where
neither surface constrains the other. *Trade-off accepted:* the two bindings
each format their own results, which is intended — tool results are shaped for
a model, HTTP responses for a UI.

*Scoped 2026-08-06, because this entry read as covering every projection and it
does not.* The rationale describes surfaces whose shapes genuinely **differ**, and
only the artwork pair actually does: `WorkOut` adds `fit` and `image` and drops
`accepted_at`/`created_at`, where `_artwork_fields` keeps the timestamps and has
neither — two shapes for two readers, exactly as argued. Theme, Artist and the
candidate-work summary are not that. They are one shape written twice, key for
key, from the same record. `http/models.py` already forbids the consequence —
*"they are not allowed to differ in what a thing is called, because that is how an
agent and a click come to disagree about the same catalogue in a way no test would
catch"* — and until this date nothing enforced it.

They stay independently formatted rather than merged: the MCP side returns plain
dicts and the HTTP side pydantic models whose field docstrings are documentation,
so a shared formatter would cost one of those. What changed is that divergence is
now a test failure at the moment of the edit —
`arrt/tests/unit/test_surface_parity.py`, which also asserts the artwork pair
still differs, since that divergence is this entry's only evidence.

**2026-07-20 — Readiness is manifest membership, not a stored flag.** Resolves the
open question by separating catalogue readiness (curation's, evaluated at
manifest-build time) from device readiness (display's, in its own store). Rejected:
a materialised `is_displayable` column (derived state that drifts when a recompute
is missed) and a readiness state machine on the work (machinery for a conjunction
that only one caller needs). *Obligation accepted:* the manifest build must report
its exclusions with reasons, or the design trades a loud failure for a silent one.

**2026-07-20 — The manifest is versioned; the co-location exemption is narrowed.**
Reverses `api-contract.md`'s blanket "no stability obligation, single consumer,
deployed together" for this one channel, which was in direct tension with the
availability norm. Independent restarts create a real skew window even on one host.

**Superseded — 2026-07-19's "the split moves image processing off a Pi 4".**
Retired by the co-location decision above. Retained here only so a future reader
who encounters the old phrasing in `project-state.yaml` knows it
was withdrawn deliberately.

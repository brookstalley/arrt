# Boundary Patterns — Samsung Frame Art Loader

<!-- Contract surfaces where components interact. When changes cross these
     boundaries, the builder investigates consumer impact before completing
     the chunk. The Critic verifies investigation occurred. -->

> **Status: three surfaces are real as of 2026-07-27**, the rest still
> prospective. The walking skeleton built the MCP tool surface, the service
> layer, and the catalogue schema end to end; the **Exists** column says which
> is which, per row. Everything below was written ahead of the code rather than
> left as a template, because an empty version of this file silently disarms the
> consumer-impact check for every future chunk — which is exactly what happened
> between 2026-07-19's two planning passes.

> **Landed (waves 2 to 5, `re-architecture.md`).** The product is a **server**
> (Library and Programming, on the operator's NAS) and a **Player** per wall.
> **curation ↔ display** is a network contract (Server ↔ Player): an HTTP manifest,
> content-addressed media and a heartbeat POST, pulled into a Player-local cache,
> across a machine boundary since wave 3 and a repository boundary since wave 5.
> The service layer has its Library ↔ Programming seam through a facade. The Player
> never reads `ART_ROOT`, which gained the presentation master. The server reads no
> `TV_PANEL_*`, `MAT_WIDTH_INCHES` or `MAT_BOTTOM_WEIGHT` (the Player reads them
> under the same names; the mat-colour engine's `MAT_MODEL`, `MAT_MAX_OUTPUT_TOKENS`
> and `MAT_IMAGE_MAX_EDGE` stay the server's). **Not built:** the catalogue is not
> two SQLite files (§ The catalogue schema, below). § curation ↔ display's
> "Exists" bullet is the file channel of 2026-08, and that section opens with what
> runs now.

## Contract Surfaces

### MCP tool surface

- **Exists:** **yes**, as of 2026-07-27 — `arrt/src/arrt/mcp/`. All five
  tool names are registered and served over streamable HTTP at `/mcp`. **Four of
  the five now carry real actions**; only `art_review` still answers `help` alone
  and returns a teaching error for anything else. **Read this as a live external
  surface, not a placeholder:** an action added to any of the four is an addition
  to something clients already call.
  **`tools.py` is the roster, and this row deliberately no longer enumerates the
  actions.** It listed them until 2026-08-02 and was wrong by then — it still
  said `art_discovery` answered only `help` after two chunks had put eight real
  actions on it, which is precisely the "Exists: no" failure this file's preamble
  warns silently disarms the consumer-impact check. A count goes stale far more
  slowly than a list, and the list has one authoritative home.
- **Producer:** MCP tool bindings on the curation plane.
- **Consumer:** **External** — Claude Code, the in-UI agent, any MCP client.
- **Contract:** tool names, `action` values, argument schemas, and result shapes.
  Stability tiers and the additive-only evolution rules are in
  `api-contract.md` → Surface Inventory & Stability Tiers.
- **Crossing this boundary is the highest-consequence change in the product.** Tool
  names are frozen; action removal is breaking; and — non-obviously — **a
  description change counts as breaking**, because it alters tool-selection
  probability even when the schema is untouched.
- **Generated, not hand-maintained.** Definitions derive from one registry record
  per action. A change to a record propagates to the wire schema, validation, `help`
  output, and error messages together; editing any of those by hand is the
  violation. Records live in `arrt/src/arrt/mcp/tools.py`; the generators
  in `registry.py`. `tests/contract/test_mcp_surface.py` pins the five names,
  the 2 KB description budget, the annotations, and that every action in a
  schema's enum also appears in the prose — the drift check.

### HTTP API (curation UI)

- **Exists:** **yes, as of 2026-08-01.** This row read "no" until then,
  including in the bundle that built it — which mattered because an `Exists: no`
  row silently disarms the consumer-impact investigation this file exists to
  arm, and the discovery half of the browser surface extends exactly this one
  rather than standing up a second.
- **Producer:** the server's FastAPI app — one module per resource in
  `arrt/src/arrt/http/routes/`, assembled in `arrt/src/arrt/http/api.py`, with typed
  responses in `http/models.py`.
- **Consumer:** the curation UI, and nothing else — `http/static/app.js`, which
  binds concrete field names (`work.status`, `s.rights_status`,
  `s.last_fetch_status`, the heartbeat and backup fields, and on the review grid
  `shown_is_on_offer`, `preview_available`, `instances_held` and the verdict).
  **It is a real consumer**: a renamed field breaks the page with no test failing
  unless one is written for it.
- **What now fails when it breaks:** the browser suite executes the client
  against the real routes, so a rename that reaches a bound field is caught rather
  than merely likely to be. That is coverage of *executed* behaviour, not of every
  field — `tests/browser/`, marker `browser`, and `tools/mutation_sweep.py` is
  what says which behaviours are actually defended.
- **Contract:** response models. **No stability obligation** — shipped and deployed
  with its only consumer. That exemption is about *versioning*, not about
  changing fields blindly: producer and consumer ship together, so a rename is
  free only when both move in the same commit.

### Service layer

- **Exists:** **yes**, as of 2026-07-27 — `arrt/src/arrt/services/`, split
  by concern into `CatalogueService` (works already accepted), `DiscoveryService`
  (everything before acceptance), `SpendService` (the spend ledger, which
  discovery runs, Ask and the mat write and the allowance, Watches and the Spend
  page read) and, since 2026-07-31, `DisplayService` (themes,
  walls, the standing directive until wave 4g, and the manifest built from them), bound by a `Services`
  container that every surface takes. Discovery, spend and display each depend
  on the catalogue and none is depended on by it. Later operations join one of
  these, or add a member beside them.
- **Producer:** service methods.
- **Consumer:** **both** the MCP tool bindings and the HTTP handlers.
- **Contract:** method signatures and return types.
- **This is the boundary the product's central norm protects.** Operation logic
  lives here only; MCP tools and HTTP handlers are thin bindings
  (`project-preferences.md`, Critic-enforced). A handler that validates, orders, or
  decides is the violation. A change here crosses to *two* surfaces at once, which
  is the whole point — parity is structural rather than remembered.
- **Landed (wave 2b, 2026-09-30; `re-architecture.md` § Seam 1).** The seam inside
  this layer is built. `arrt.library` and `arrt.programming` are packages;
  Programming imports one Library module, `library/facade.py` (`playable(work_ids)`,
  coarse-grained, id-based, returning plain data), held by
  `tests/preferences/test_seam_imports.py`. Library changes reach Programming as
  in-process events (`work.accepted`, `work.archived`, `work.image_changed`,
  `work.mat_changed`, `work.label_changed`, `work.facts_changed`), published after commit, heard through the facade and backed
  by startup reconciliation. Manifest readiness (`assess`) sits behind the facade,
  in `library/readiness.py`. `DisplayService` is most of Programming, and
  `CatalogueService` and `DiscoveryService` are most of the Library. The UI and MCP
  bindings stay the only code allowed to call both sides, and a composition of two
  services' calls is still dispatch, not logic, so the thin-binding norm holds.
  **The store split is not built** (below).

### curation ↔ display contract

- **What runs now (wave 4g, 2026-10-10).** The server publishes one feed per
  wall, manifest major 2 (`theme-manifest-{wall_id}.v2.json` in `ART_ROOT`),
  served at `GET /walls/{wall_id}/manifest/v2` with an ETag, beside presentation
  masters at `GET /media/sha256-{sha256}` and the heartbeat at
  `POST /walls/{wall_id}/heartbeat` (`contract/routes.json`). The Player pulls
  the walls `GET /client` names into its own cache, reads only major 2, and
  composes each wall itself. Major 1, its builder, the unversioned route
  `/walls/{wall_id}/manifest`, the directive block and the composed `ready/`
  canvases are gone; `v1` and the unversioned route answer 404. The heartbeat
  says which majors a Player reads (`capabilities.manifest_majors`), and a wall
  whose Player does not list 2 carries a notice on Walls and the MCP `walls`
  read. The contract is `player-contract.md` and `contract/`. The bullets below
  are the file-channel contract as it was built in 2026-08, and the plan that
  replaced it.
- **Exists: both halves, as of 2026-08-06; per wall since 2026-08-12.** Curation
  writes `theme-manifest-{wall_id}.json` into `ART_ROOT` (schema major 1),
  atomically, with the rotation settings and directive block the design calls for;
  the display plane resolves **one** such path from its own `WALL_ID`, polls its
  mtime, refuses a major it does not recognise while keeping the last good
  document, and converges the television on what it lists. **The wall is carried by
  the filename and by nothing in the document**, which is what leaves a display
  structurally unable to open a room it does not serve. The reverse
  direction is **no longer one-sided** *(corrected 2026-08-12)*: display writes
  `display-heartbeat-{wall_id}.json` per wall and curation reads it. This bullet
  said the reverse channel was unwritten "until the chunk that writes one", which
  had been false since 2026-08-07 and was contradicted three bullets down in this
  same file — the shape a retired claim leaves when it is edited where it is
  restated and not where it was first made.

  **Exercised end to end by neither plane's suite, and that is the residual.**
  Each side is tested against its own reading of the contract — curation asserts
  what it writes, display asserts what it parses, and the two fixtures were
  written from the same document — but nothing runs a real manifest from the real
  builder into the real reader. The cheap version of that check is the live pass
  on the Pi, which is outstanding.
- **Producer:** curation plane. **Consumer:** display plane. **Same machine.**
- **Contract:** the **theme manifest** — one versioned JSON document *per wall*,
  written atomically (temp + `os.replace`, by `arrt/atomic.py` since 2026-11-19) into the shared `ART_ROOT` and polled by
  display at ~1 s. Its filename is a template both planes declare separately and
  may not import from each other. *(The file channel is gone; since wave 5 each
  plane holds the heartbeat's instant key to the contract's `instant_key` in its
  own suite, which pins it, because both sides moving together is still a break.)* It carries a schema version, the active theme, rotation settings
  (`rotation_interval_seconds`, `shuffle`), a directive block (`sequence`,
  optional `pinned_work_id`), and an ordered list of entries — work id, render
  path, and the label fields.
- **`artist_nationality` is resolved by the producer, and that is the seam's one
  content decision. Recorded 2026-08-13.** The catalogue holds two strings — what
  the institution printed, and a curator's short display form where one was worth
  writing — and the builder sends `display_nationality or nationality`, so the
  consumer receives one string and never chooses. The reasoning is in
  `data-model.md` under `display_nationality`, including why this is content
  rather than a device reasoning about its own geometry, and what a device drawing
  into a mat area gets. **The alternative was carrying both and letting the device
  choose**, which is the shape to reach for if a surface ever appears whose reader
  is close enough for the provenance clause to earn its room.
- **Stability obligation: bounded, not absent.** Additive changes are free; a
  breaking change bumps the major, and display refuses an unrecognised major and
  keeps the manifest it has. See `api-contract.md` → Surface Inventory.
- **Crosses a process boundary — not a machine boundary** (corrected 2026-07-20;
  both planes now run on the one Pi). The two planes do not share a database:
  `TvBinding` is display-plane state and references catalogue ids *by id only,
  never by foreign key* (`data-model.md` → Relationships).
- **This boundary is governed by a ratified norm.** The manifest is the *only*
  channel from curation to display (`architecture.md` § Direction). A change that
  adds a second one is a norm departure requiring a recorded decision. Since
  2026-08-06 the norm is enforced mechanically rather than by judgement:
  `arrt-player:tests/test_plane_isolation.py` (issue #7) parses every display
  module, follows imports transitively through this repository's own files, and
  fails on a curation import or an HTTP client — the television websocket
  exempted, because talking to the set is that plane's job.
- **The reverse direction exists and is narrow:** display writes a heartbeat/status
  file that curation reads — one per wall, `display-heartbeat-{wall_id}.json`,
  since 2026-08-12, so health can name *which* wall is silent. Sole writer is
  display; it never checks whether anyone read it, so it creates no dependency in
  the protected direction.
- **Landed (waves 2 to 5, `re-architecture.md` § Seam 2 and `api-contract.md`
  § The Server↔Player surface).** This surface is the Server ↔ Player contract. The
  manifest is served per wall with an ETag, media at `GET /media/{hash}`, and the
  heartbeat accepted at `POST /walls/{wall_id}/heartbeat`; the Player pulls into a
  local cache and **renders only from that cache**. The file channel was retired
  in wave 3, which made this a machine boundary over the LAN, so the bullet above
  that says "Crosses a process boundary — not a machine boundary" no longer
  holds. Major 2 (the presentation-master reference plus the current mat colour,
  the Player composing for its own geometry) was published beside major 1 in wave
  4e and is the only major since wave 4g (2026-10-10). The Player has been its own
  repository since wave 5, so the schemas and example manifests in `contract/` (the
  `arrt-contract` package) are the only thing both sides are tested against, which
  closes the "exercised end to end by neither plane's suite" residual above by
  making the shared fixture the authority instead of each side's own reading.

  What survives:
  - The producer resolves content decisions, and `artist_nationality` stays
    the producer's.
  - Directives remain desired state, not commands. *(Since wave 4g there is no
    directive; *show now* and *next* republish the schedule, which is state.)*
  - The wall's identity stays with the Player's configuration, now carried in
    the URL instead of the filename.
  - `TvBinding` references catalogue ids by id only.
  - The heartbeat stays the Player *reporting*. It never makes the Player depend
    on the server being up.

  **The ratified norm that governs this boundary is amended, not bypassed.**
  "The manifest file is the only channel" becomes "the per-wall manifest
  document and immutable media, pulled into a Player-local cache, are the only
  channel". The recorded decision is in `re-architecture.md` § Seam 2, and the
  norm's own entry is in `architecture.md` § Direction.
  `arrt-player:tests/test_plane_isolation.py` forbids an HTTP client in the
  display plane today. **It must change in the wave-2 chunk that adds the pull**:
  allow exactly the manifest, media and heartbeat client, and keep refusing
  curation imports. Loosening the guard ahead of that chunk would disarm it.

### Catalogue schema

- **Exists:** **yes**, as of 2026-07-27 — sixteen tables as of 2026-08-12, on
  stdlib `sqlite3` in one file, behind two Protocols in
  `arrt/src/arrt/persistence/`: the `CatalogueStore` over Artwork,
  Artist, Theme, Wall, ThemeAssignment, Source, Original, Rendition, MatColor,
  ThemeMembership and a Directive **per wall** (dropped in wave 4g, 2026-10-10), and the `DiscoveryStore`
  over DiscoveryRun, CandidateWork, CandidateImage, SpendRecord and the
  ResolveRunWork join. A generic durable store sits under both adapters and is the
  only thing the server opens the file through, because acceptance writes across the two halves
  and has to commit once. The constraints in `data-model.md` § Constraints, both
  discovery state machines and startup reconciliation are enforced in the service
  layer — **with one exception since 2026-08-12**: Constraint 1 ("at most one
  theme hangs on a wall") is the `theme_assignments` primary key, so the store
  refuses a second assignment rather than the service checking for one. That is
  the shape a constraint takes when the thing it constrains becomes a row of its
  own, and it is why the walls change moved a rule *down* a layer for the first
  time.
- **The store gained a second in-place seam on 2026-08-12, and it is not the
  column-widening one.** `persistence/migrations.py` holds migrations handed to
  `SqliteDurableStore(path, schema, migrations=...)` at construction, and they
  run after the schema script, which adds the columns an older file lacks first and in the same transaction, and before the schema is read back —
  because a migration may take a column *away*, which is precisely what widening
  cannot do and why it could not be stretched to cover this. See
  `architecture.md` § Components for the mechanism and the facts a later schema
  change needs. The per-theme
  rotation settings landed with the manifest builder that reads them, and were the
  first change to a table that files on disk already carried — the durable store's
  column-widening step exists because of them. `work_dedup_key`'s derivation was
  decided by measurement on 2026-08-02; the column, the suppression that reads it
  and the caller that supplies the key were already in place, so **the change was
  to the value written, not to the surface** — which is why it crossed no boundary
  even though it altered every key. Changing it again against a catalogue holding
  `CandidateWork` rows *would* cross one, because stored keys would have to be
  recomputed: see `data-model.md` **Q3**. **That crossing happened on 2026-08-05,
  and what answers it is a mechanism rather than a one-off.** The citation rules
  gained the bare form, which changed the value written for seven rows already on
  disk; `DiscoveryService.reconcile` now re-cleans every stored title at startup
  and rewrites the key of any it changed, so the recompute is paid automatically
  by each later change instead of being owed by it. A future change to the
  derivation still crosses the boundary — it is the repair that is no longer
  each change's to write. **Until 2026-10-04 that held only for a change to the
  cleaning**: the repair re-keyed a row only when it re-cleaned the title, so a
  change to the derivation alone (dropping a leading article) would have left
  every stored key under the old rule. It now re-derives every key and rewrites
  any that differ, reported apart as `works.rekeyed`.
- **Producer:** the persistence layer. **Currently stdlib `sqlite3` behind a
  Protocol**, not 3tears collections — see the build plan's deferral note. The
  Protocol is what keeps that swap a one-module change.
  **Since 2026-11-19 the Protocols are checked, not only written:** the type
  checker runs on every change (in the governance suite's type gate,
  `tests/preferences/test_type_gate.py`, not in CI's lint step:
  `CLAUDE.md` § Dev commands), and `arrt/src/arrt/services/conformance.py` states in
  types that the SQLite adapters satisfy `CatalogueStore`, `ProgrammingStore`,
  `OneCatalogueFile` and `DiscoveryStore`, so an adapter that drifts from its
  Protocol fails `uv run mypy` (`project-preferences.md`, the type-check row).
- **Consumer:** services, and through them both external surfaces.
- **One exception, for tools a person runs by hand: they may read the file with
  their own SQL.** `arrt/tools/mat_masters.py` opens the catalogue read-only
  (`mode=ro`) and names `artworks`, `originals` and their columns itself, because
  opening it through the store runs the migrations, which write, and the tool
  has to run against an `ART_ROOT` that is not the configured deployment. The
  price is a second place that names columns the store owns, so **such a tool
  carries a test that builds its catalogue with the store**
  (`arrt/tests/unit/test_mat_masters.py`): a rename in the store then fails that
  test instead of an operator's run. A tool that opens the file writable, or
  reads a table with no such test, is not covered by this exception. Nothing
  the server runs is: it reaches the file only through the store.
- **Contract:** entity fields, enums, and the Constraints list in `data-model.md`.
- **A persisted format is a lock-in decision.** The questions the data must answer
  (Q1–Q12) are its requirements; adding a consumer query is a schema change, not a
  read.
- **Direction changed 2026-09-30 — the one-file store was planned to become two, and
  is not built.** See `re-architecture.md` § Seam 1, rule 3 and `data-model.md`'s
  header. The catalogue moved to the NAS as one file holding the Library's tables,
  the discovery store's and Programming's. **One foreign key crosses the seam**
  (`theme_memberships.artwork_id`; the directive's was dropped in wave 4g, and #216,
  the split that would have removed the other, was closed on 2026-12-22 without it),
  held at one by `tests/preferences/test_seam_foreign_keys.py`, and Programming's
  other tables hold Library ids as opaque text, which they tolerate not resolving.
  The split into two files, a data migration and so a rollback-is-a-restore change in
  the sense `architecture.md` § Deployment & Version Skew records, is not a
  requirement now (the owner, ruling 9 of 2026-11-19) and has no wave.

### `ART_ROOT` filesystem contract

- **Exists:** partially — the 2024 layout exists on the Pi; the split is recorded here.
- **Producer:** acquisition and rendering. **Consumer:** both planes.
- **Landed (waves 3 to 4g, `re-architecture.md`).** The contract's consumers, and
  one of its classes, changed.
  - **The Player never reads `ART_ROOT`** (wave 3). It lives on the NAS and is
    reached only through the server's HTTP surface; the Player keeps its own cache
    directory, which is Player state and not part of this contract.
  - **`ready/` is retired** (wave 4g): nothing writes the composed `tv_display`
    canvases any more, a startup migration forgets their rows, and the files are
    left for the operator to delete. The **presentation master** replaced them
    (wave 4b): derived from the Original, unmatted, capped, specific to no device,
    and served to Players by content hash.
  - That is a derived artifact which *is* transported, and this row's rule says
    derived artifacts are "regenerated, never transported". **The rule's why is
    device-specificity:** `data-model.md` scopes the norm to anything "rendered
    for a specific output geometry". The presentation master is rendered for no
    geometry, so it sits inside the norm. The composed canvas, which *is*
    geometry-specific, is regenerated on the Player, as the norm requires.
  - That reading is recorded as a ruling (2026-09-30) in `data-model.md`
    § Direction, beneath the "derived artifacts are regenerated" norm, so
    wave 4 does not re-argue it.
  - **`tv-thumbs/`** was already television state. It goes with the Player, if
    anywhere.
- **Contract:** **upstream artifacts** (`raw/`) are
  expensive and device-independent and *are* transported; **derived artifacts**
  (`ready/` until wave 4g, `thumbs/`, `tv-thumbs/`) are cheap and are **regenerated, never
  transported**. (`label/` removed from this row 2026-07-20 — see the retirement
  bullet below. `thumbs/` added 2026-08-01 — see the bullet below it.)
  **`presentation/` joined on 2026-10-08 (wave 4b)**: one presentation master
  per work, derived from `raw/` and regenerated from it like the rest, and the
  one derived class that *is* transported, to Players by content hash, under
  the ruling above (it is rendered for no geometry).
- **`tile-cache/` is neither, and `api-cache/` does not exist** *(corrected
  2026-08-03, when acquisition was built and the row's first list turned out to
  name one directory that is working space and one that has no producer)*.
  `tile-cache/` is transient working space for a fetch in progress: it holds the
  tiles of a **partial** download so a retry can resume, and it is removed per
  source as soon as that work holds a complete image. Transporting it would carry
  the debris of an interrupted fetch to another machine. `api-cache/` appears only
  in the 2024 `config.py`; the curation plane asks museums over HTTP, so nothing
  produces it. (What a source plugin keeps of a holder's published data lives
  under `sources/`, below.)
- All stored paths are relative to `ART_ROOT`. No absolute paths in any record.
- **`pictures/` joins the contract (added 2026-10-06, the owner's norm in
  `data-model.md` § Direction).** Every picture Arrt fetches from outside is kept
  there for good: `pictures/<2 hex>/<key>.<tier>.jpg`, tiers 480 and 2,048 px on the
  long edge, re-encoded as JPEG by `library/services/pictures.py`, the only module
  that asks a source for a preview. Written and read by curation only. **Neither
  upstream nor derived, and neither transported nor backed up:** it is a cache of
  outside pictures on the server's own disk, rebuilt by fetching again. Nothing
  deletes a picture; the store's only deletion is its own `*.tmp` files at startup.
  A row's `preview_path` names the larger tier. The old `previews/` directory is
  read by the import at each start, and removed by hand once that reports `done`.
- **`sources/` joins the contract (added 2026-10-06, interface 1.2,
  `build-plan-nga-source.md`).** `sources/<plugin name>/` is each source plugin's
  own directory (`SourceContext.data_dir`), for a copy of what it can fetch again.
  The first is `sources/nga/`: the NGA's open data, two gzipped CSVs and a
  `state.json` of their ETags and last check, about 43 MB. Written and read by
  that plugin only, in the curation plane. **Neither upstream nor derived, and
  neither transported nor backed up:** deleting it costs one download at the next
  query that asks the NGA.
- **`heresay/` joins the contract (added 2026-11-29, #451).**
  `heresay/outbox.sqlite` is the queue of what Arrt tells Heresay: each museum
  document and search the sources read, as the payload that will be sent, and every
  item sent, kept for a replay. Written by the host's tap and the sender, read by
  `python -m arrt heresay` and the health reading, in the curation plane only.
  **Neither upstream nor derived, and neither transported nor backed up:** losing it
  loses what was not yet sent (`operational-spec.md` § Backup and Restore).
- **The preview sweep is retired (2026-10-06, `build-plan-picture-store.md`
  Chunk 02).** From 2026-08-03 candidate previews were a disposable third class
  under `previews/`, deleted by a periodic sweep once every work naming one was
  decided, and `PREVIEW_SWEEP_INTERVAL_SECONDS` set its pace. The owner's norm
  that every picture fetched from outside is kept retired the class, the sweep
  and the setting together; the history is in `change-log.md`, scope
  `picture-store`. A file in `previews/` that no row names (#62) is left in place
  on purpose and removed by hand with the directory.
- **`label/` is retired from this prospective contract (recorded 2026-07-20).**
  Labels are rendered on the display plane from manifest label text; a rendered
  label is device state, so any cache of one lives display-side, never in
  `ART_ROOT`. Mentions of `label/` elsewhere describe the recovered 2024 layout,
  which had no display plane. `[DECISION: no label/ directory in the prospective
  ART_ROOT | label rendering moved to display 2026-07-20, and derived artifacts
  are regenerated not transported, so a curation-side label cache would have no
  writer | user can veto/override]`
- **`thumbs/` joins the contract (added 2026-08-01), and it is deliberately not
  `tv-thumbs/`.** The browser surface serves downscaled copies of held works —
  the masters run to 47 megapixels and the television renditions are 4K, so a
  grid of the real files is not a page. Written by curation, read by curation,
  regenerated on whatever machine is serving. **`tv-thumbs/` was the obvious
  place and is the wrong one:** the 2024 tree uses it for images *downloaded
  from the television*, keyed by `tv_content_id`, which is per-device television
  state — the class this catalogue was redesigned to keep out, and the same
  reasoning that retired `label/`. It stays in the row above because the display
  plane may still want it; nothing in curation writes or reads it.
  `[DECISION: curation's thumbnail cache is thumbs/, not tv-thumbs/ | tv-thumbs/
  holds per-device TV state and reusing it would re-import the identity defect
  the catalogue was rebuilt to remove | user can veto/override]`
- **Who removes a thumbnail: nobody. Settled 2026-08-05.** *Invalidation* was
  handled from the start and *eviction* was simply never stated, which left the
  answer readable only by inference from code. A thumbnail rendition carries its
  master's content hash, so a changed master makes it stale and the next request
  rewrites it at the same path with an upserted row; a missing file does the
  same. **A third trigger was added 2026-08-10 and this list was one short until
  then**: a thumbnail is also invalid once it predates the `tv_display` rendition
  it would now be drawn from — a work's first canvas, or a recompose in a new mat
  colour, neither of which touches the master the first trigger watches.
  Enforced at `ThumbnailService._drawn_from`, not in the shared currency
  predicate; `architecture.md` says why. **Since 2026-10-07 that third trigger
  belongs to the `wall_preview` kind**, the Work page's copy of the canvas; a
  `thumbnail` is the bare work, drawn from the master alone, and the first two
  triggers are its whole rule. Each kind is cached in its own subdirectory of
  `thumbs/`, and a row moved to a new path deletes the file it used to name, which
  is how thumbnails cached from a canvas before that date are replaced rather than
  served on. *(Wave 4g, 2026-10-10: the third trigger is gone with the canvas.
  A wall preview is drawn from the original like a thumbnail, `_drawn_from` is
  deleted, and the first two triggers are the whole rule for both kinds. The
  migration forgot every `wall_preview` row, so each is drawn again on next
  view.)* Nothing else ever deletes one, and
  archiving a work therefore leaves its file and its `RenditionKind.THUMBNAIL`
  row where they are.
  `[DECISION: thumbnails are never evicted — regenerated when stale or absent,
  retained otherwise, including for archived works | archiving is reversible and
  a thumbnail rebuilds from a master still on disk for one bounded decode, so a
  sweep would spend a mechanism and its own failure mode on the cheapest thing
  in the tree | user can veto/override]`
- **Neither `thumbs/` nor `pictures/` is swept, for different reasons.** A
  thumbnail belongs to a work already held and is one decode from returning, so a
  sweep would spend a mechanism on the cheapest thing in the tree. A kept picture
  is kept by norm (`data-model.md` § Direction, 2026-10-06): fetching it again
  costs a museum a request, and the store's growth is watched on the health panel
  rather than bounded. *(Until that norm, candidate previews were the contrast
  case: swept, because nothing re-fetched one.)*
- Each derived directory is device-specific in a different way, which is worth
  stating because the row above reads as if they were alike: `ready/` (until
  wave 4g) and `tv-thumbs/` are specific to the *television*, while `thumbs/` is specific to
  nothing — a thumbnail is a thumbnail. It is regenerated rather than
  transported because it is cheap and disposable, not because it would be wrong
  elsewhere.

### display ↔ television

- **Exists:** **yes**, as of 2026-08-06 — `arrt-player:src/arrt_player/tv/client.py` is the
  interface and `samsung.py` the one implementation.
- **Producer:** the television (a foreign device running Tizen). **Consumer:**
  display plane. **Crosses a machine boundary**, over two websockets and a REST
  endpoint on the LAN.
- **Contract:** an abstract base class, not a structural protocol — deliberately,
  so a verb added to the boundary fails the test double at import rather than
  leaving it behind while every test stays green. Everything the library does
  badly is corrected *below* the seam, and what crosses it is the corrected form:
  an upload returns an id or raises, a removal reports what the set actually
  holds afterwards, a selection is confirmed by a read, and every connection
  failure arrives as one `TvUnavailable` whatever the library's seven exception
  types did.
- **The interface exists because the client behind it is a liability** — the
  `samsungtvws` fork is unowned and pinned to a commit. The mitigation was never
  "switch upstreams"; it is keeping this surface small enough that replacing the
  client is a swap.
- **This is the surface where a return value means least.** Measured on the
  deployment's own set: `select_image` is accepted, raises nothing, emits no
  event and changes nothing whenever the panel is dark, while every other verb
  succeeds. So **no state-changing verb here is believed on its return** —
  uploads and removals read the set's list back, and selections read what it says
  it is displaying. `arrt-player:.prawduct/artifacts/samsung-tv-state-findings.md` is the state-by-state map, and
  it is the artifact to read before adding a verb.
- **Tested at the seam and only at the seam** — `arrt-player:tests/test_samsung_client.py`
  stubs the library, because the daemon suite runs against `FakeTv` and proves
  nothing about this file. A mutation sweep once deleted the close-on-failure here
  with no test objecting, for exactly that reason.
- **Direction changed 2026-09-30 — see `re-architecture.md` § Player outputs. The
  surface moved (wave 5, closed 2026-10-27); the framebuffer family below is still
  to come.** This surface is unchanged and is Arrt Player's, in its own repository.
  `arrt-player:.prawduct/artifacts/samsung-tv-state-findings.md` stays its authority.
  - It becomes **one of two output families** behind a higher-level "show this
    work" interface. The Frame is *push-to-appliance* (upload, select, confirm
    by announcement). The other family is **framebuffer**: an HDMI LCD on a Pi,
    or a monitor on a Mac, which composite and then draw.
  - The framebuffer family is new and will need its own boundary entry when it
    is built.
  - A caption drawn in the mat reaches a Frame only **burned into the image
    before upload**. That makes compositing, not this seam, the place the
    caption is decided.

### display ↔ its label typesetter (`Measure` / `Block`)

- **Exists:** **yes**, as of 2026-08-11 — `arrt-player:src/arrt_player/panel/layout.py`
  declares `Measure` and returns `Block`s; the daemon hands a surface's own
  measurer in and never supplies one of its own.
- **Producer:** `layout.py`. **Consumers:** every surface that can be drawn to or
  stood in for — the e-paper surface, `FakeSurface`, the `label_preview.py` tool,
  and the doubles in `test_tools.py` and `test_epaper.py`. **In-process, and that
  is what makes it dangerous rather than safe**: nothing at a machine boundary
  fails silently on a shape mismatch, and this does.
- **Contract:** `Callable[[Line, int, int], Extent]`, where a `Line` is a tuple of
  styled runs rather than a string. **A change to this callable's signature must
  enumerate every implementation in `src`, `tools` and `tests` in the same
  commit** — grep the seam, do not rely on the type checker or on red tests.
  *(Kept 2026-11-20, against Arrt's type gate (audit wave 2b, C32): that gate is
  `cd arrt && uv run mypy` over `arrt/pyproject.toml`'s `[tool.mypy] files`, which
  reads this repository and never Arrt Player's `panel/`; and the failure below
  need not fail a checker at all: a double whose parameter is unannotated, or
  annotated with the new type, may still call `len()` on it, which is as well-typed
  for a tuple of runs as for a string. A checker catches a changed arity or a
  mismatched annotation, not a double that reads the new argument the old way.)*
- **The enumeration rule is written from the failure, not from caution.** When
  `Measure` was retyped from text to runs on 2026-08-13, one double was missed:
  `FakeSurface._measure` kept calling `len()` on the argument, which now counts a
  handful of `Run` objects instead of a line of characters. Every label then
  measured one row tall however long the name was, so the drop rule could not
  fire through that surface at all — **and nothing went red**, because no test
  using it asserts a drop. All three Critic reviewers found it independently and
  it was fixed the same day; the identical stub in `test_tools.py` had been
  converted in the original commit, which is what made the miss invisible.
- **The predicted next crossing did not happen, and the one that did was a
  different seam.** This said 13B-4 would add a *role* axis to `Run`. It did not:
  a role is a fact about a whole line rather than about a stretch of one, so
  putting it on `Run` would have made every fact on the identification line
  answer for the tier of the family name beside it. It went on a new type
  instead — `panel/content.py`'s `Candidate`, which pairs a line's runs with its
  `Tier` — and `Run` is untouched, so `_attributes_for` never saw the change.
  **What crossed instead is `lay_out`'s own signature**, from `tuple[Line, ...]`
  to `tuple[Candidate, ...]`, with `LabelText.lines()` becoming `candidates()`.
  Consumers: `daemon._draw`, `tools/label_preview.py` (twice), and the display
  suite. The `Measure` seam and the rasterizers were unaffected, which is the
  whole benefit of having put the role above the run rather than on it.
  **Recorded as a correction rather than deleted**, because the prediction was
  reasonable and the reason it was wrong is the reusable part: an axis whose
  scope is the line does not belong on the type whose scope is the run.

### Configuration

- **Exists:** **yes**, as of 2026-07-27 — every deployment value reads from `.env`
  in both planes. _(This read "partially, and badly — `config.py` hardcodes the TV
  address, art root, and coordinates"; the same bundle that wrote that hoisted all
  three.)_
- **Producer:** environment / config file. **Consumer:** both planes.
- **Contract:** no hardcoded deployment values in source. Now mechanically
  enforced rather than Critic-enforced:
  `tests/preferences/test_deployment_values.py::test_no_source_file_carries_a_deployment_value` fails on
  a private address or a named home directory in any module line, and on the
  deployment's published paths in code; its sibling compares every tracked file
  against this checkout's own `.env` values (rebuilt 2026-10-05, so that the guard
  no longer publishes the values it guards).
- Values known to belong here: `ART_ROOT`, TV address, coordinates, the **phase-2
  approval work-count threshold** (added 2026-07-19 as a cost threshold; amended
  2026-07-20 to count — see `data-model.md`), and the **per-run search cap**
  (added 2026-07-20).
- **The LLM spend ceiling is deliberately *not* here** (struck 2026-07-20): the
  ratified norm is that spend ceilings are enforced by the provider, never by
  application code, so the ceiling is a setting on the OpenRouter key — not a
  value this product reads. Listing it as deployment config invited exactly the
  application-side enforcement the norm forbids. What the product *may* read is
  budget **remaining** (`GET /api/v1/key`), which is an observation, not a control.
- **Landed (wave 4g, 2026-10-10; `re-architecture.md`).** The values changed hands.
  - **`TV_PANEL_*` and `MAT_*` left the server.** Screen geometry and mat proportions
    are Player configuration, beside the e-paper values and `TV_ADDRESS` the display
    plane reads. `MAT_*` meant the two geometry keys, `MAT_WIDTH_INCHES` and
    `MAT_BOTTOM_WEIGHT`. The server neither reads nor warns about them, because one
    `.env` serves both on a development checkout. `ROTATION_INTERVAL_SECONDS` and
    `ROTATION_SHUFFLE` went the other way: they are the server's alone, and the
    Player no longer reads them.
  - **The Player has** the server's base URL, its local cache directory and a label
    mode (`none`, `caption` or `overlay`; a label on its own surface is a label
    output), and **`WALL_ID` is no longer Player configuration**: a Player is a
    client that learns its walls from the server (`clients.md`).
  - The **server** keeps `ART_ROOT`, on NAS storage, and every spend control.
  - "Consumer: both planes" is "each deployable reads its own", which is what it
    effectively was already. The no-hardcoded-deployment-values rule binds both
    unchanged.

## Test Levels

Every level below exists on the curation plane except end-to-end; the `Exists`
column is the authority, and it is per-row so that adding a level does not strand
a count in this sentence. Two
suites run: `uv run pytest tests` at the repo root for the 2024 modules, and
`cd arrt && uv run pytest` for the plane. *(Corrected 2026-08-03: the root
command was written without `uv run`. Both planes need the prefix — the dev tools
are in a uv-only dependency group — and `CLAUDE.md` is the authority.)*

| Level | Exists | When to Run | Location |
|-------|--------|-------------|----------|
| Unit | **yes** (curation) | Every change | `arrt/tests/unit/`, mirroring module layout |
| Integration | **yes** (curation) | Changes crossing the service-layer boundary | `arrt/tests/integration/` |
| Contract | **yes** (curation) | **Any MCP tool-surface change**, including a description edit | `arrt/tests/contract/` |
| Evaluation | **yes** (curation), opt-in | Any tool-surface change, before shipping it — **not** on every run | `arrt/tests/eval/`, marker `llm_eval` |
| Live API — paid | **yes** (curation), opt-in | Any change to the OpenRouter client, and when a recorded price or response shape is in doubt | `arrt/tests/live/`, marker `live_api` |
| Live API — free | **yes** (curation), opt-in | Any change to a museum client, and when a recorded response shape is in doubt | `arrt/tests/live/`, marker **`live_museum`** |
| Live binary — free | **yes** (curation), opt-in | Any change to the dezoomify-rs wrapper, and when a recorded CLI behaviour is in doubt | `arrt/tests/live/`, marker **`live_binary`** |
| Browser | **yes** (curation), opt-in | Any change to `app.js` | `arrt/tests/browser/`, marker **`browser`** |
| End-to-end | no | Before release | — |

**The evaluation level is the only one that does not gate, and that is the
design** (added 2026-08-01). It drives the surface with a real model over
OpenRouter, so a run costs money and — the disqualifying property — can reach
the same goal by a different route next time. A non-deterministic pass/fail
either flakes or is loosened until it asserts nothing, so it is deselected by
default and run deliberately with `-m llm_eval`. It measures; the contract level
gates.

**The live-API level, added 2026-08-02, is deselected for the first reason and
not the second.** It spends money, but it is entirely deterministic: it asserts
the provider's response shapes and prices — inline `usage.cost`, the flat
per-request search fee, citations, the key's monthly ceiling, strict structured
output, and a real 403 halting a real run — so a failure means the provider
moved, not that a model chose differently. It is the durable form of
`openrouter-api-findings.md`, which is otherwise prose nobody re-runs.

**It split into two markers later the same day, and the split is the point.**
The museum suite (`artic-api-findings.md`'s durable form) is deselected for a
*third* reason — neither non-determinism nor cost, but that it needs the network,
which a suite whose job is to be green cannot depend on. It rode `live_api`
briefly, which meant its own instruction to run `-m live_api` would also run both
OpenRouter suites and spend real credit whenever a key was in the environment: a
file arguing at length that it was free, filed on the marker whose registered
description reads "Costs money". **A marker is what records the distinction; the
paragraph explaining it is not.** Anything added that talks to a free API goes on
`live_museum`.

Every opt-in level is off by default, and **the marker expression that does it
lives in `arrt/pyproject.toml`'s `addopts` — read it there.** A copy used to
sit here reading `-m 'not llm_eval and not live_api and not live_museum'`, and it
was already wrong twice over: `live_binary` and `browser` had both been added to
the real one. A quoted config value is a second place for that config to be
wrong, and it drifts silently because nothing reads it.

**The evaluation level's dependency** is the default install. It was an opt-in
group (`eval`) until 2026-10-08, when Ask's agent made 3tears and LangChain
runtime dependencies (`build-plan-ask-agent.md`). The eval modules' import-time
`importorskip` guards went with the group, because nothing they import can now
be missing from a default install.

**The browser level, added 2026-08-05, is deselected for a fourth reason and
none of the first three.** It spends nothing, reaches no foreign API, and is
entirely deterministic. What it needs is a ~200MB browser on the machine, which
is too much to put on the default `uv sync` — so its deselection is a packaging
decision, not a statement about the tests, and `.github/workflows/tests.yml`
runs it on testament's pool on every pull request, with the other three suites,
so that being off the default run does not become never running. Its dependency is its own group for the same
reason the evaluation level's is, and its modules `importorskip` for the same
reason too.

**What it covers is the client, with `/api` as its boundary.** The other suites
assert what the API answers and take on trust that the page does something
sensible with it; that trust had been wrong three times, and none of the three
was visible to a test reading JSON. Where a real server can produce the state it
does — paging runs against a real catalogue and the real `truncated` flag — and
routes are stubbed only for states a server cannot be asked for deterministically,
such as a poll that changes nothing or each unresolved reason in turn. Stubbed
payloads are built from the API's own response models rather than hand-written
dicts, so a response that changes shape cannot leave these tests green against a
page that has started to break.

**Its acceptance was a mutation sweep, not a count of tests.** `tools/mutation_sweep.py`
drives `app.js` as readily as a Python file, and every behaviour this level claims
was demonstrated by deleting it and watching a test go red. That is what caught
the one test here whose fixture could not have failed: a run at the approval gate
re-checks its paint generation after fetching the estimate, so the check under
test was masked by the one after it, and only a run in a state with no second
fetch could falsify the claim.

**Within `tests/contract/`, two things now live side by side.** The surface
tests assert shape — names, schemas, descriptions, annotations, tips. The
scenario tests assert *navigation*: that the five consolidated tools compose
into real flows, with each step threading an id out of the previous step's
envelope. That threading is the point rather than a convenience — two tools can
each be correct in isolation and still disagree about the name of the thing they
hand each other, and that defect is invisible to both of their own tests.

**The contract level was built first**, as planned. The MCP surface is the only
one with external consumers, and it is the only place where a change that looks
cosmetic — rewording a description — is a real behavioural change. Both of the
operator's production MCP servers already do the narrow version of this: cordyceps
pins its tool names in an explicit test; hallucinote boots a real server and asserts
`list_tools()` output against its registry, including that prose and code cannot
drift. See `api-contract.md` → Validation.

**Both the contract and integration suites boot a real uvicorn server on an
ephemeral port and drive it with a real MCP client over HTTP.** That is not
ceremony. An in-process ASGI transport does not run the application's lifespan,
and the lifespan is the only thing making the mounted MCP server work — so a
test that skipped it would pass against an application that fails every request
in production.

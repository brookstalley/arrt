---
artifact: build-plan
version: 2
scope: hearsay-tell
branch: feat/hearsay-tell
base: develop
working-branches: []
partition: "serial for 01, which lays the tap, the queue and the plugin interface every later chunk uses. After 01, Chunk 04 (the sender, its configuration and the health line) may go to one delegate in an isolated worktree beside 02 and 03, which both edit loading.py and the plugins and stay serial. The coordinator integrates and runs the suites and the Critic. Decided when 01 lands, by whether 04's brief costs less than building it."
depends_on:
  - artifact: source-plugins
  - artifact: architecture
  - artifact: security-model
  - artifact: data-model
  - artifact: operational-spec
  - artifact: observability-strategy
governed_by:
  - artifact: architecture
    dispositions:
      - "the per-wall manifest and content-addressed media are the only channel to a Player → inapplicable because this plan adds no Player route and changes no manifest"
      - "a display device renders its own label → inapplicable because nothing here reaches a Player"
      - "operation logic lives only in the service layer → conforms: the queue summary is a service call, the health line is a HealthService signal, and the command that prints the queue is a thin binding over the same call"
      - "Library/Programming seam rules 1, 2 and 4 → conforms: the tap, the queue and the sender live in the Library; Programming is not touched"
      - "seam rule 3, separate stores → inapplicable because the queue is neither side's store and holds no work ids"
  - artifact: security-model
    dispositions:
      - "text from outside Arrt reaches the page as text → conforms: the health line shows counts and Heresay's error codes, rendered as text like every other signal"
  - artifact: nonfunctional-requirements
    dispositions:
      - "spend ceilings are enforced by the provider → inapplicable because Heresay is the operator's own service and no paid call is added"
      - "the display plane never depends on the curation plane → inapplicable because nothing here reaches a Player"
  - artifact: project-preferences
    dispositions:
      - "the server passes the type checker, no module excused → conforms: heresay-client ships py.typed, and mypy passes on Arrt's calls into it with no override"
      - "no hardcoded deployment values in source → conforms: the base URL, key and environment come from configuration only, and test_deployment_values stays green"
      - "no secret ever reaches a log line → conforms: Chunk 04 extends the startup test to the Heresay key"
      - "catch specific exceptions → conforms: a queue write failure is caught by the sqlite and OS errors it can raise, never broadly"
      - "a backup is restored from → conforms: the queue is outside the catalogue and not in a backup generation, which operational-spec.md will say"
      - "all other rows (formatting, naming, waivers, the design tokens, the arr layout, navigation, held-out artists, the heartbeat key, the TV token, drift probes, contract minors) → inapplicable because this plan touches none of their subjects beyond following them"
  - artifact: data-model
    dispositions:
      - "identity is never a source URL → conforms: queue rows are keyed by an id Arrt mints, and no artwork identity is derived from what is told"
      - "a work is distinct from an image of it → inapplicable because the queue holds documents and searches, not works"
      - "per-device runtime state never lives in the catalogue → inapplicable because the queue is its own file, not the catalogue"
      - "derived artifacts are regenerated, never transported → inapplicable because what is told is the museum's own document as read, not anything Arrt derived"
      - "a picture fetched from outside is kept forever under ART_ROOT/pictures/ → inapplicable because the tap never copies an image and the picture store is unchanged"
last_validated: 2026-11-25
lifecycle: completed
archived: 2026-11-30
released_in: v0.12.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan — Tell Heresay the museum fetches and searches

## What this plan is

#451. The owner ruled on 2026-11-25 that Arrt contributes to Heresay, the owner's
attributed claim store: the museum documents it fetches, and what discovery learns
(`.prawduct/owner-rulings.md`, "Arrt contributes to Heresay's knowledge graph"). The
same day the owner settled how (`owner-rulings.md`, "how Arrt tells Heresay (#451)").
There is one copy point in the host and a label in each plugin. The queue fills
before anything is sent, and there is no backfill (#454).

This plan builds the part Heresay can take today: **fetches and searches**, through
`POST /tell/fetch` and `POST /tell/search`, with Heresay's current client
(`owner-rulings.md`, 2026-11-29). Arrt's own statements, such as "record R is work W" and phase 1's proposals,
wait. Telling them needs `POST /tell/statements` (contract 1.2), and the owner ruled
on 2026-11-26 that judgements wait until a product's own statements resolve through
curated schemes (Heresay #47). They get a plan of their own then, and
`/tell/witnessed` is not used as a stand-in.

**Code starts after audit Wave 3 merges to `develop`.** Wave 3 changes
`library/sources/loading.py` and `nga.py`, so merge `develop` into this branch first.

## Goals

- **Response taken:** asked in batches. The owner answered on 2026-11-25 ("yes to all
  recommendations"), and Heresay's session answered the intake questions the same day.
- **Product:** Heresay keeps what Arrt reads from museums and Wikidata, and what each
  museum search returned. It will later read those into world claims, through a mapping
  per museum that the owner approves. Arrt drops a museum's document once it has parsed
  it, so a fetch that is not told is lost to Heresay for good. That is why the copy is
  taken as the document is read, and queued on disk.
- **Architecture: what must hold.**
  - **A tell never slows or fails a museum fetch, a search or a run.** Queueing is a
    local write. A queue that cannot be written is counted and logged, and the fetch
    goes on.
  - **Nothing leaves the machine until the owner turns sending on.**
  - **Only text documents are told.** Images, tiles and previews are never told.
  - **A request no plugin labels is not told.**
- **Architecture: what must stay possible.**
  - Arrt's statements, once Heresay can take them: the sender and the queue take a third
    kind of item without being redesigned.
  - Heresay's CSV intake (Heresay #47), so the National Gallery of Art's open data can
    be told later.
  - The backfill (#454), which refetches through the same tap.
- **What Heresay settled (its session, 2026-11-25, from its `api-contract.md` Tell
  and Limits).**
  - **Size.** A document's text is at most 2 MiB of UTF-8, and a request body at most
    8 MiB. A longer document is sent cut, with `chars_read` under `chars_total`;
    Heresay keeps it marked as cut and never reads it as the record. A checksum
    instead of the text is refused unless Heresay already holds that text.
  - **The National Gallery of Art's two CSVs are not told** until #47 settles how CSV
    is kept.
  - **Wikidata is told.** An entity document has audience `world`. A SPARQL query URL
    has audience `product`, because Arrt wrote the query.
  - **Readers.** One consumer reader per source module, `arrt-<module>` (`arrt-artic`,
    `arrt-wikidata`), whose version is Arrt's release.
  - **Search provider.** `Search.provider` is the plugin's stable id (`artic`), never
    the museum's name, because Heresay matches it exactly.
  - **Fetch or search.**
    - A search is told as a Search, the Art Institute's POST search included: the query
      as text, the structured query as `scope`, and the results it returned.
    - A Fetch is told only for a GET Arrt made for a record, linked to its search by
      `Fetch.search` when it was made for one.
    - A record that arrived inside a search's response stays a search result. A raw
      search response is never told as a Fetch.
    - Audience: a record URL that carries none of Arrt's words is `world`; a URL
      carrying Arrt's query is `product`.
- **Constraints.**
  - The base URL, the key and the environment name (`production`) live in the
    operator's private deployment configuration, never in this repo.
  - The consumer key Heresay issued sits outside every repo, and is never read, printed
    or committed here.
  - Hostnames and addresses never go in tracked files.
- **Tradeoffs accepted.**
  - **A third-party plugin is not covered.** One that does not build its HTTP client on
    the host's transport is not told (owner, ruling 1). All ten plugins today are
    in-tree.
  - **The queue is not backed up.** Losing the disk loses documents not yet sent,
    and the kept bodies a replay would resend. Heresay still holds what was sent,
    unless it is reset in the same window. Revisit if sending is ever off for long,
    or before a planned Heresay reset.
  - **Reads, and records the museum says are gone, are told; no other failure is.**
    Heresay's outcomes are `read`, `refused`, `failed`, `timed_out` and
    `not_attempted`, and only `read` carries a document. It has no outcome for "not
    there". So a 404 or 410 on a labelled record GET is told as `failed`, with Arrt's
    own reason ("HTTP 410 Gone"), which Heresay stores as Arrt's text and never
    interprets. "The record is gone" as a claim is Heresay's later work (#47).
    *Mine:* other failures (timeouts, 5xx, refusals) are not told, because they say
    more about the network than about the record. Revisit if Heresay asks for them.
  - **A queue size cap.** *Mine, and offered as removable:* a cap of 512 MiB on
    items still waiting, past which new items are refused and counted
    (`heresay.queue_full`), so a sender left off for months cannot fill the NAS. Kept
    sent items do not count against it. Their total size is on the health line, and
    they are dropped only when the owner says Heresay's data is kept for good. Drop
    the cap if you'd rather the queue grow without a bound.
- **What never goes** (owner, 2026-11-26, relayed by Heresay's session): the
  household's intents, rationales, verdicts or taste. Only museum records and what
  discovery learns go. So no taste verdict, rejection reason or watch text is
  queued. Heresay confirmed the line for searches (its proposal's question 6,
  2026-11-26). A search is in Arrt's own audience only, and its query is kept as
  erasable scoped text, so a household's words inside a query are allowed.
  - **Sent:** the query exactly as the museum received it ("Hilma af Klint"), the
    provider, the scope and the results.
  - **Never sent:** why it was asked, which Watch or request it came from, phase 1's
    rationale, or anything tying it to a household member.
  - **Never rewritten:** a phrase the museum never received is never put in the
    query. Heresay matches searches exactly on provider, query and scope.
- **Out of scope.**
  - Arrt's statements and judgements ("record R is, or isn't, work W"). These wait
    until a product's own statements resolve through curated schemes (Heresay #47),
    not only for contract 1.2.
  - The backfill (#454).
  - The National Gallery's CSVs (Heresay #47).
  - OpenRouter's calls, and the pages phase 1's web search read: OpenRouter fetched
    those pages, not Arrt.
  - Reading anything back from Heresay.
- **Decisions made mid-build:** *(appended while building, one line each)*
  - 2026-11-26 (builder): Chunk 01's collision-free part was built before Wave 3 merged: the package, the 1.7 fields, the Art Institute on the transport, the command's body. The loader's tap, `API_VERSION` 1.7, the `__main__` dispatch and the outbox's construction wait for the merge, since Wave 3 edits `loading.py`, `__main__.py` and `test_source_plugins.py`.
  - 2026-11-26 (builder): `hearsay-client` is pinned in Chunk 01, not 04, so the queue stores each payload as the client's own `Fetch.wire()` makes it and `--show` prints what will go. The archive URL sits in `[tool.uv.sources]`, because hatchling refuses a direct reference in `dependencies`.
  - 2026-11-26 (builder): the copy decodes gzip, deflate and zstd itself, since a transport sees the body before httpx decodes it; any other encoding, or several, is not told. A response already read inside the transport is copied from its decoded content.
  - 2026-11-26 (builder): a body closed before its end is not told, since nobody can say what the rest held. A told read carries the response's `ETag` and `Last-Modified`.
  - 2026-11-26 (builder): the queue is `arrt.persistence.hearsay_outbox`, not a module of `arrt.library.hearsay`: only the persistence package may bind to the storage driver (`test_persistence_boundary.py`), as the kept answers file does. The tap is on that test's network allowlist, with its reason.
  - 2026-11-26 (builder): a queue file that is damaged or of another format is never replaced (it may hold unsent items): every write is refused and counted. A failed or full queue logs once when it starts and once when it ends, not per document.
  - 2026-11-26 (**owner ruled**, `owner-rulings.md`): the Art Institute's reader asked for `fields=id,image_id`, so the record told was two ids and a licence block (measured on object 27992). It now asks for the whole record, still one GET.
  - 2026-11-29 (**owner ruled**, `owner-rulings.md`): Hearsay was renamed Heresay as a hard cutover, with no old name on the wire, so 0.2.1 could no longer reach production. Arrt moved to the current client (on 2026-11-29 `heresay-client` 0.8.0, contract 1.7) before Chunk 02, and its own names followed: `arrt.library.heresay`, `arrt.persistence.heresay_outbox`, `ART_ROOT/heresay/`, the `heresay` command and `heresay.*` log events. The fetch and search bodies are the same bytes in both clients (Heresay's session, checked against its release), so no queued item changes. No queue had been written outside the tests, so nothing moves from `ART_ROOT/hearsay/`. The branch and this plan keep their names (`feat/hearsay-tell`), which the plan's records and the merged PR #455 cite.
  - 2026-11-29 (builder): a search's results are read off the museum's response for each request (the label's `results`), not paired with the plugin's answer. The owner's words were "query and response are fine", and Arrt tells "the museum's response" (`owner-rulings.md`, ruling 3). The plugin's answer is filtered (the Art Institute drops a record with no image or no dimensions), so pairing would tell less than the museum returned. Reading per request also settles attribution across several requests with no guesswork. A search plugin whose museum returns ids without titles (the Met) is Chunk 03's to settle.
  - 2026-11-29 (builder): a POST whose JSON body is the structured query is told with an empty `query` and the body whole as `scope`. The museum received no query text, and Heresay matches exactly on provider, query and scope.
  - 2026-11-29 (builder): the Art Institute's surname check (`_names_one_artist`, `limit: 0`) is not told. Its answer is names and counts, not records, and told as a search it would read as one that found nothing.
  - 2026-11-29 (builder): results left out (no URL, no title, past 100) are named in `degradation` as `{"arrt_left_out": {"returned": N, ...}}`, as well as counted, so a reader of the search knows the museum returned more than the results kept. *Mine.*
  - 2026-11-29 (builder): Chunk 02 was built before Wave 3 merged, as Chunk 01 was. Its edit to `loading.py` is two lines that Wave 3 does not touch: `find_images` and `browse` run inside `searching`.
  - 2026-11-29 (builder): Chunk 03's labels were built before Wave 3 merged (still unmerged, no PR, `origin/fix/audit-wave-3` at `4edf2ca2`). They touch only the plugins, the registry and the tap; Wave 3's edits to `nga.py` and the registry are comment lines elsewhere in each file (checked against `4edf2ca2`). The wiring at the top of Chunk 03 still waits, and now includes handing the registry its transport where `__main__.py` builds it.
  - 2026-11-29 (builder): the Met's and the Rijksmuseum's searches answer with ids or record addresses and no titles, so each is told with its query and scope and no results, the results counted under `degradation.arrt_left_out.untitled`, by Chunk 02's rule. Ids are not paired with the records read after them, since that is the guesswork § Searches rules out.
  - 2026-11-29 (builder): a record's IIIF manifest is told as `world` where the plugin reads the record's facts from it (Yale, where it is the record; Getty, for rights). An image service's `info.json` describes an image, not the object, and is not told. Getty's SPARQL GETs are `product` fetches, as Heresay settled for a SPARQL query URL.
  - 2026-11-29 (builder): **Wikidata's SPARQL is not told; this drops the plan's "Wikidata's SPARQL are `product`" for the registry.** The registry POSTs each query with the query in the body, because a batch of identifiers runs past what a URL holds, and a Heresay `Fetch` carries only a URL. Told, the answer would stand without its question. The registry tells Commons `imageinfo` GETs alone; its label is `arrt.library.heresay.registry.tells`, since the registry reads no source (`test_registry_boundary.py`). **Owner ruled 2026-11-29: wait** until Heresay can keep a request's body (`owner-rulings.md`; Heresay's backlog holds it as brookstalley/hearsay#124).
  - 2026-11-29 (**owner ruled**, `owner-rulings.md`): Chunk 04 waits for audit Wave 3 to land in `develop`, since it edits `config.py` and the settings service Wave 3 rewrites. Order: Wave 3 lands, `develop` merged here, Chunk 03's wiring, then Chunk 04.
  - 2026-11-29 (builder): Chunk 03's wiring, after Wave 3 landed (PR #460) and `develop` was merged here (`00efdd81`). The loader takes a `Tap` (`load_sources(tap=...)`, typed in `plugin.py` with `Label`), so `loading.py` imports nothing of Heresay or httpx; `arrt.library.heresay.wiring` builds one `TellingTransport` per labelled plugin over the one queue (`Outbox.under(ART_ROOT)`), and one for the registry, which both `python -m arrt` and `python -m arrt.identify` use. A plugin with no label (Wikidata's, which asks only the registry) is handed no transport. A `tells` that cannot be asked is refused at load by name. `API_VERSION` is (1, 7).
  - 2026-11-29 (builder): Chunk 01's acceptance was run through the server's own wiring function (`arrt.__main__._sources`), not through an HTTP request: the deployment has no `WIKIDATA_USER_AGENT`, so no Get can start, and a discovery run spends. A live read of Art Institute object 27992 on a scratch `ART_ROOT` queued its whole record (25,268 characters, `world`, `arrt-artic`, with its ETag), and `python -m arrt heresay --show 1` printed it as it would be sent.
  - 2026-11-29 (builder): the tap tells a `TellFetch` only on a GET, and refuses by name a labelled search whose body is a stream (it took such a body as empty, so the search would have gone with the wrong scope). Credentials: no built-in's address carries a configured value. The rule is `SourcePlugin.tells`'s: a label answers `None` for a request whose address carries a secret. `test_heresay_sources.py` seeds every variable a built-in reads with a marker and asserts that no told payload carries it.
  - 2026-11-29 (builder): Chunk 04's pin is still Heresay's current release (`v0.8.0` at `ed1e3221`, `gh` 2026-11-29), so it does not move.
  - 2026-11-29 (builder): **a tell names its reader by the id `POST /readers` gives (`rd_…`), not by its name** (Heresay's `api-contract.md` § Readers and § Tell), and the queue held the name. So the sender fills `reader` in at send time, as it fills a fetch's `search`, and the queue keeps the Arrt release that queued each item (`release`), so the reader is registered at that version and a retry after an upgrade sends the same body under its key. `--show` names both fills. The queue moved to format 2 for the column, with every small column before the payload and a covering index for the summary (the cumulative review's R-2/R-3); a format-1 file is refused by name, and none was written outside a test or a scratch root.
  - 2026-11-29 (builder): the sender sends **the queued payload itself**: it rebuilds the client's `Fetch` or `Search` from it and stops, sending nothing, if that object's `wire()` is not the payload with the two fills. Strictly oldest first, so a search always goes before its fetches. A refusal of the key, its role, its readers or the contract (`unauthenticated`, `forbidden`, `contract_*`, `reader_*`, `operation_not_allowed`) stops the sender and refuses no item; any other non-retryable code refuses the item; no answer, `unexpected_response`, `internal` and retryable codes leave it waiting, with a wait doubling from 5 s to 15 min. *These lines are mine.*
  - 2026-11-29 (builder): a replayed search that Heresay answers with no event id (its full answer cleared after 30 days) keeps the id its fetches went with, so a fetch sent again carries the same body and is not refused as `idempotency_key_reused`.
  - 2026-11-29 (builder): the health line raises no trouble for the top bar: it states what waits, what was refused and a stopped sender in its own panel. *Mine*, kept to the plan's one signal; revisit if a stopped sender goes unseen.
  - 2026-11-29 (**owner ruled**, `owner-rulings.md`): a stopped sender is a trouble the top bar and the System badge count (`TroubleKind.HERESAY`, "Sending to Heresay has stopped"), mended from Status's own Heresay panel; a sender waiting to try again is not one. This replaces the line above.
  - 2026-11-29 (builder): carried from the cumulative review: a labelled search clears the call's link as it is asked, so a record read after a search that was not queued is linked to none (proven red first); the tap's own inner transport honours `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` and `NO_PROXY` as a plain client did. The private deployment sets no proxy (its config, grepped 2026-11-29), so this changes nothing there today.
- **Level: High** for the intake, and Medium for the tap's redirect handling,
  which is settled only by building it against the Art Institute. Chunk 01's
  verify-api questions are answered (2026-11-25, Heresay's session from its `api-contract.md` Tell, and the
  Dockerfile).
  - **`Fetch.search`** holds the `event` id that Arrt's own `tell/search` answered
    with (`SearchTold.event`). It is optional, but Heresay never edits what it has
    kept, so a fetch sent without it stays unlinked for good. The sender therefore
    sends a search and waits for its answer before the fetches linked to it. It
    fills in `search` from that answer, and sends a fetch unlinked only when its
    search's tell has been refused for good.
  - **Outcomes:** as in § Tradeoffs accepted.
  - **The image build has no `git`.** The Dockerfile's stages install none, and its
    test stage should reach no network. A `git+https` pin would need `git` for uv to
    fetch it. So the client is pinned as GitHub's archive of the commit
    (`https://github.com/brookstalley/hearsay-client/archive/<sha>.tar.gz`), which uv
    fetches over HTTPS and hashes in `uv.lock`.
  - **Which client.** Heresay's current release, pinned by commit (owner, 2026-11-29:
    "current heresay client"), which states the contract minor production serves. A
    client older than that is refused at `connect()`, so the pin moves with each
    release and needs no new ruling. It ships `py.typed`, and mypy passes on Arrt's
    calls into it. The commit is the one `arrt/pyproject.toml` names. The repository
    keeps the service's old name, `brookstalley/hearsay-client`.

## Design

### The tap (`new arrt/src/arrt/library/heresay/`)

- **Plugin interface 1.7** (`source-plugins.md` § Versioning and errors) adds two
  fields. A 1.6 plugin loads unchanged and is not told.
  - **`SourceContext.transport`** is the host's HTTP transport. A plugin builds its
    client on it, as each built-in's `_client(transport)` already takes one for tests.
  - **`SourcePlugin.tells`** is static, like `claims`. It maps a request's method and
    URL to `world`, `product` or nothing (not told).
- **The Wikidata registry** (`library/registry/wikidata.py`) is not a plugin. It gets
  the same transport and a label of its own.
- **What the transport copies.**
  - It copies a labelled request's response body as the plugin reads it, and only for
    a text content type (JSON, XML, HTML, `text/*`).
  - It copies up to the 2 MiB text cap. Past the cap it counts on and records the item
    as cut, with `chars_read` and `chars_total`.
  - It queues the item when the response closes.
- **What a told fetch carries.**
  - `url_requested`: the URL the plugin asked for.
  - `url_final`: where the body came from. Only the Art Institute's client follows
    redirects today.
- **Searches.** The query must be what the museum received, and only the plugin
  knows that. The host's `ImageQuery` is Arrt's request to the plugin, and each
  plugin turns it into its own museum query: URL parameters, an Elasticsearch body,
  or SPARQL. So the query is read off the request, and the results off the
  museum's response:
  - A plugin's label answers `TellSearch` for a search request. It names the URL
    parameter that holds the query text, and a `results` reader that turns the
    museum's parsed response into the results it returned, in its own order.
  - The tap reads the query and the scope off the request as it goes out: the named
    parameter is the query, and the other parameters, or a JSON body whole, are the
    scope. A POST body with no query text is told with an empty query. A query over
    Heresay's 2,000 characters is not told, never cut.
  - The tap queues one Search per labelled request, when its response ends. A
    search the museum answered with an error status, or that failed on the way, is
    queued with that error and no results. One the host stopped waiting for is
    queued when the museum does answer.
  - Each result carries its rank (the museum's place for it, from 0), URL, title
    and score. A result without a URL or a title is left out, as are results past
    Heresay's 100. What was left out is counted in the log and named in the
    search's `degradation`, under `arrt_left_out`.
  - The host's wrapper around `find_images` and `browse` (`loading.py`) marks the
    call (`arrt.library.heresay.calls`). A fetch made during it carries a link to
    the latest search that call queued. The sender turns the link into Heresay's id.
  - **Attribution when one call makes several search requests is exact:** each
    request is told with its own response's results, so nothing is split by
    guesswork.

### The queue (`ART_ROOT/heresay/outbox.sqlite`, its own file)

This is a persisted format. The questions it must answer, from its consumers (the
sender, the owner's inspection, the health line, and #454):

1. What is waiting, by source and kind, and how old is the oldest?
2. Exactly what a send will make: the payload as it will go out, for the owner to
   read before the first send.
3. What Heresay refused, with its error code. These items are kept until the operator
   acts, and never retried on their own.
4. Each item's idempotency key, minted when it is queued and stable across restarts
   and retries.
5. What was sent, with Heresay's answer (its ids and the store state), so every sent
   item can be sent again after a production reset of Heresay. **Sent items are kept,
   bodies included**, until the owner says Heresay's data is kept for good (owner,
   2026-11-26, relayed by Heresay's session; `owner-rulings.md`). A replay sends each
   kept item again, in its original order, with its original idempotency key. A
   search's new event id is written into the fetches linked to it before they go.

### The sender

- **Where it runs.** An asyncio task started by the app's lifespan.
- **Configuration.**
  - It needs `HERESAY_URL`, `HERESAY_KEY_FILE` and `HERESAY_ENVIRONMENT`.
  - `HERESAY_SEND=on` turns sending on, and it is off otherwise. With sending off, the
    queue still fills, and start-up says so in one line.
  - Partial configuration is refused at start, by name.
  - The key is read from its file and never logged.
  - `connect()` is given the configured environment. It refuses a service that is not
    Heresay, is in another environment, or serves an older minor than the client
    states, and then nothing is sent. It answers with the product the key belongs to.
- **Readers.** It registers each `arrt-<module>` reader at the Arrt release that queued the item, at the first item that needs it, and again when a tell is refused for its reader (after a Heresay reset); a tell names the reader by the id Heresay gave it.
- **Sending.**
  - It drains the oldest item first, and sends a search before the fetches linked to
    it.
  - A retryable error, or an unreachable service, leaves the item queued and backs off,
    with a cap.
  - A refusal moves the item to refused, with its code.

### What a person sees

- **The health panel** has one line: waiting, oldest, refused, last sent, and whether
  sending is on.
- **A command,** `uv run python -m arrt heresay`, prints the summary and, with
  `--show N`, the next N payloads exactly as they would be sent. This is how the owner
  looks before turning sending on. `heresay replay` marks every sent item waiting
  again, after the owner says Heresay's production store was reset.

### New structural context

| Concern | The tap and queue (new storage) | The sender (new context, new external surface) |
|---|---|---|
| Observability | `heresay.queued` / `heresay.queue_failed` / `heresay.queue_full` counts, logged once a pass, not per item | `heresay.sent` / `heresay.refused` / `heresay.unreachable` log events; the health line |
| Errors | A write failure never reaches the fetch: it is caught by name, counted and logged | Retryable versus refused follows Heresay's error codes, never by catching everything |
| Auth | None needed: a local file | A bearer key from a file; a new row in `security-model.md`'s secrets inventory |
| Config | `ART_ROOT` | Four variables, documented in `.env.example` (no values) and `operational-spec.md` |

## Build Chunks

### Chunk 01: The tap and the queue, through the Art Institute

- **Description:** a thin slice through the whole path for one source.
  - Plugin interface 1.7.
  - The transport that copies labelled text responses.
  - The queue file, with the Art Institute's label (`/artworks/<id>` GETs are
    `world`).
  - The command that prints the queue.
  - Record one real Art Institute record response as a fixture. None exists, and the
    Art Institute supplies most works.
- **Depends on:** Wave 3 merged into `develop`, and `develop` merged here.
- **Foreign API:** heresay-client, the current release (POST /tell/fetch, POST /tell/search)
- **Deliverables:**
  - The `arrt.library.heresay` package: tap and queue.
  - `SourceContext.transport` and `SourcePlugin.tells` at API 1.7.
  - The Art Institute plugin built on the transport, with its label.
  - The `heresay` command.
  - The new fixture under `arrt/tests/fixtures/artic/`.
- **Tests:**
  - A labelled JSON GET is queued with its URLs, text and audience.
  - An unlabelled GET, an image and a preview are not queued.
  - A body over 2 MiB is queued cut, with both counts.
  - A queue that cannot be written leaves the fetch's answer unchanged and counts the
    failure. Prove it red with the catch removed.
  - Each check runs through the plugin's real `read` and `find_images`, not the
    transport alone (core rule: test through the caller).
- **Acceptance criteria:**
  - A local server run that reads one Art Institute work leaves its record in the
    queue.
  - `python -m arrt heresay --show 1` prints it as it would be sent.
- **Done when:**
  0. verify-api: answered on 2026-11-25 and 2026-11-26 (Goals, Level). What is left
     is to read the pinned `heresay-client` and check that mypy passes on
     Arrt's calls into it.
  1. Acceptance criteria met, and the curation and governance suites pass
  2. `/prawduct:critic` run and blocking findings resolved
  3. Committed

### Chunk 02: Searches

- **Description:**
  - Search labels and the results readers for the Art Institute, whose POST body is
    the structured query.
  - The tap queues one Search per labelled museum search request, with the query
    exactly as sent, including an empty or failed one (§ Design, Searches).
  - The `loading.py` wrapper marks each `find_images` and `browse` call, and fetches
    made during it carry the search's link.
- **Depends on:** Chunk 01
- **Deliverables:** search items in the queue, queued by the tap, and their links
  from fetches, marked by the `loading.py` wrapper.
- **Tests:**
  - One search with results, one with none, one that failed, and one past its deadline.
  - The told query and scope equal the bytes the museum's request carried, compared
    against the request the mock transport received, not against the `ImageQuery`.
  - Nothing from the call's caller (the Watch, the request, phase 1's text) reaches
    the queued search: seed a marker string in each and assert it is absent.
  - A record GET inside a search call is linked; one outside a search call is not.
  - The raw POST response is never queued as a fetch.
  - A search result with no title follows `SearchResult`'s rule that a title is
    needed, and is dropped from the told results and counted, not sent and refused.
- **Acceptance criteria:** a discovery run against fixtures queues one search per
  provider asked, with its results in rank order.
- **Done when:**
  1. Acceptance criteria met and tests pass
  2. `/prawduct:critic` run and blocking findings resolved
  3. Committed

### Chunk 03: Every other source, and Wikidata

- **First, the wiring Chunk 01 left for after Wave 3** (01 was committed before audit Wave 3 merged, and these touch
  files Wave 3 edits; merge `develop` in once Wave 3 is there):
  - the loader builds one `TellingTransport` per plugin from `SourcePlugin.tells` and passes it as
    `SourceContext.transport`, and refuses a `tells` that is not callable at load, as it does `claims`;
  - `API_VERSION` → (1, 7), with the 1.7 line in its comment (`transport`, `tells`, `TellFetch`, `TellSearch`,
    `SearchHit`), and the tests that pin 1.6 moved on;
  - the outbox built once from `ART_ROOT` and shared by every tap;
  - `python -m arrt heresay [--show N]` dispatched in `__main__.py` to `command.run`;
  - Chunk 01's acceptance run: a local server that reads one Art Institute work leaves its record in the queue, and
    `--show 1` prints it.
- **Also from Chunk 02's review:** a search whose response fails while its body is still arriving (a read timeout, a
  dropped connection) is queued with nothing today, though § Design says a search that failed on the way is told with
  its error. Catch it where the body is read (`_Teed.__iter__` in arrt/src/arrt/library/heresay/tap.py), with a test.
  Add tests for the tap's two refusals no Art Institute request reaches (a body and URL parameters both; a streamed
  body that reads as empty) once a plugin here can reach them, and rename
  `test_the_art_institute_tells_a_get_of_one_record_as_a_fetch_and_nothing_else`, which now also checks a search label.
- **Description:**
  - Build every built-in plugin's client on the host transport, and label its record
    GETs: commons, met, smk, navigart, yale, getty, rijksmuseum and wikidata.
  - Getty's SPARQL and Wikidata's SPARQL are `product`.
  - The National Gallery of Art's CSV downloads are labelled not told, with the reason
    (Heresay #47) beside the label.
  - The Wikidata registry gets the transport and its label.
  - **Before labelling a search whose URL carries a credential:** a search's scope is
    every URL parameter but its query, so a key in the URL would be told. Settle how
    a label leaves such a parameter out, and test that no labelled request's scope
    carries a configured key. *Mine, from Chunk 02's review: no plugin's search
    carries one today.*
- **Depends on:** Chunk 01; after Chunk 02, because both edit the plugins.
- **Deliverables:** labels for nine plugins and the registry.
- **Tests:**
  - One test parametrised over the `arrt.sources` entry points (core rule: the symbol
    that names the set). It proves each built-in loads at 1.7, builds on the host
    transport, and labels at least one record URL and none of its image URLs.
  - National Gallery CSV URLs are not told.
- **Acceptance criteria:** with fixtures, a read through each plugin queues its record
  with the right audience.
- **Done when:**
  1. Acceptance criteria met and tests pass
  2. `/prawduct:critic` run and blocking findings resolved
  3. Committed

### Chunk 04: The sender, its configuration, and the health line

- **Description:**
  - Check that the pin in `arrt/pyproject.toml` is still Heresay's current release,
    and move it if not (Goals, Level, says why it is pinned by commit as an archive
    rather than `git+https`).
  - Read the four variables and refuse partial configuration by name.
  - Register the readers, then drain the queue in order, with backoff and refusals as
    in § Design.
  - Add one health signal.
  - Sending stays off by default.
- **Depends on:** Chunk 01, and verify-api's answers.
- **Foreign API:** heresay-client, the current release
- **Visual change:** yes. The health line needs a look on the Status page at phone
  and desktop width.
- **Deliverables:**
  - The sender in `arrt.library.heresay`.
  - The configuration in `config.py` and `.env.example`.
  - The health signal.
  - A browser test for the line.
- **Tests:** the client runs against an `httpx.MockTransport` that answers in the
  shapes verify-api recorded, built after it.
  - Off: nothing is sent.
  - On: items go out in order with their keys, and a search goes before its linked
    fetches.
  - Retryable and unreachable: kept and retried.
  - Refused: kept, with its code, and not retried.
  - Restart mid-drain: the same key, and nothing sent twice.
  - Replay: every kept item goes again in order with its original key, and a fetch
    carries its search's new event id.
  - Partial configuration: refused by name.
  - The key never appears in a log line. Seed a key and grep the captured logs.
  - Run the browser tests for Status, and the two curation guards CLAUDE.md names.
- **Acceptance criteria:** with sending off, a running server shows the waiting count
  on Status. With sending on against the mock, the queue empties and the line says
  when it last sent.
- **Done when:**
  1. Acceptance criteria met and tests pass
  2. `/prawduct:critic` run and blocking findings resolved
  3. Committed, and an operator-verification entry added for the health line

### Chunk 05: Records, then the first send

- **Description:**
  - **`source-plugins.md`:** 1.7's two fields, and § Trust's note that a plugin's
    reads are told.
  - **`architecture.md`:** the sentence that AcquisitionService is the one service
    that leaves the machine is description, not a Direction norm. Correct it: the
    Heresay sender is a new edge to the operator's own service. Check the sentence
    against DiscoveryService, the registry and OpenRouter, which it already seems not
    to count; core rule: run the search that would falsify it. `api-contract.md:598`
    is about `art_taste`, which is untouched; say so in the change record.
  - **`security-model.md`:** the Heresay key row.
  - **`operational-spec.md`:** the variables, the queue file and that it is not backed
    up.
  - **`observability-strategy.md`:** the events.
  - **The change fragment.**
  - **The backlog:** close #451 when merged.
  - **The first send:** the owner turns sending on in the private deployment config
    after reading `--show`.
- **Depends on:** Chunks 01–04
- **Type:** cumulative-final
- **Deliverables:** the records above, and the PR when the owner asks.
- **Acceptance criteria:**
  - Every artifact names what runs.
  - The change record states the departure.
  - The owner has seen a real `--show` before the first send.
- **Done when:**
  1. Records written, root and curation suites pass
  2. Committed, then `/prawduct:critic cumulative` run and blocking findings resolved

## Early Feedback Milestone

**Milestone chunk:** 01
**What the owner can do:** run `python -m arrt heresay --show 5` on a server that has
read real Art Institute works, and read exactly what Heresay would be sent. This is
the first look at what leaves the machine, before any sender exists.

## Governance Checkpoints

- **Commit and PR cadence:** commit per chunk after its review. One PR for the plan
  (owner, `one-pr-per-plan`), opened when the owner asks.
- **After Chunk 01:** confirm the tap's shape (transport plus static label) before
  nine more plugins are built on it.
- **Before the first send:** the owner reads the queue.

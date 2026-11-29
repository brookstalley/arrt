---
schema: 1
type: fix
scope: audit-wave-3
date: 2026-11-29
title: "The audit's third part: one reading for every answer about Players and walls, MCP and Ask on threads of their own, the reconcile batched, Status names an oversized feed and a refused report, the search record's three columns, contract 1.3.0 frozen"
closes: [brookstalley/arrt#313, brookstalley/arrt#307]
---
This is the third part of the audit (`build-plan-audit-wave-3.md`, chunks 67 to 89, 86 the
integration): the tail the second wave's change record left (`changes/audit-wave-2b.md` §
What is left open). Most of it is one of three kinds: an answer taken from two readings, a
sentence or a figure said two ways, and a test fixture that reads the machine's clock.
Every check it adds was shown red first, against the code before it or a deliberate
re-break. It closes #313 and #307 (below); #438 stays open. Chunk 83 is done by the owner's
ruling with no change; 81 and 84 moved to the next plan (the plan's `dropped:`), because
the owner has not answered Q1 and Q3.

### What each chunk settled

**One reading for the Players answers (67).** `ClientService.read_clients` takes one
survey in one store scope (`ClientsReading`, `arrt/src/arrt/programming/clients.py`), and
every Players answer, HTTP and MCP, is read from it, so a Player's walls and its displays
are one instant's and each Player's report is read once. `Walls.read_wall_reports` is the
one way into the walls reading (`arrt/src/arrt/programming/walls.py`). The Walls screen
reads `waiting_for` from the walls answer, not from `/api/health`.

**MCP and Ask on threads of their own (68).** Measured first: with eight calls held on a
four-core machine's default pool, the ninth MCP call and an Ask reply waited until a hold
ended. Now each surface has its own pool, MCP 16 threads and Ask 8
(`arrt/src/arrt/services/threads.py`), and a full pool writes `tool_call.queued`. The
service calls that can run at once rose from 8 to 24 on such a machine.

**Configuration imports only leaves (69).** Defaults live in `arrt/src/arrt/defaults.py`,
`library/discovery_settings.py` and `library/setting_declarations.py`, each importing no
module above it, and the old homes re-export them; `import arrt.config` loads 11 of
arrt's modules where it loaded 65 (`arrt/tests/unit/test_config_imports_leaves.py`).

**The reconcile's lookups, batched (70).** `LibraryFacade.playable` answers a set of works
in five store statements, six when any has an artist, where it sent about ten a work. A
reconcile with nothing to fix, measured in-process on one loaded machine: 629 → 250 ms at
2,000 works on four walls, 3,454 → 1,534 ms at 5,000 on twelve (`architecture.md` §
Direction, rule 4's note). The half-hourly cadence is unchanged.

**A Get that is gone, and Artworks on a phone (71).** A Get's address that no longer
exists draws the not-found page with the server's sentence as its second line, as text.
Artworks on a phone was measured and needed no change: at 390 × 844 the first title ends
at 557 px (Overview) and 574 px (Posters); a browser test holds that it fits.

**Contract 1.3.0 before its tag, and frozen (87, 82).** Three manifest fixtures 1.3.0 had
marked must-refuse name fields no Player acts on and are marked `false`
(`generated-at-malformed`, `generated-at-not-text`, `work-media-content-type-unknown`;
the schemas still refuse them); 25 must-refuse manifest fixtures remain. The client
heartbeat's `400` rows say a report is the same when everything but `reported_at` is.
`staging-repeated` stays must-refuse. The owner ratified 1.3.0's two narrowings, the cap
of 32 outputs and the repeated staging entry (`owner-rulings.md`, 2026-11-25, ruling 1),
and approved the tag; `contract-v1.3.0` was cut on `20970bf4`, and 82 froze
`contract/released/1.3.0/` from it, `release_tags` green by hand. A new guard demands a
frozen copy for every release § Releases calls tagged (`contract/tests/test_released.py`).

**What Status did not say (72, 88).** A wall that keeps its feed because its next would be
larger than its Player reads, when no person asked for that feed, is a trouble, `about:
feed`; a person's own act refused for size is said in its dialog only. A Player whose
client heartbeat the server refuses reads `report_unreadable` on Players, MCP's `clients`
and Status, which says for how long and why; the walls answer carries `report_problem`,
which the Walls card says. Both are kept in memory: a start forgets them
(`observability-strategy.md` § What audit wave 3 adds; `clients.md`). A changed Wikidata
item wakes the acquisition queue; the disk-fault words come from one table; the queue
answers a failure's instant. The health and Players answers read the report files inside
the catalogue's read scope (the plan's § Decisions made mid-build, with its measured cost).

**#313's three columns (73).** Status's sources table gains Searches, Answers with an
image (the issue's *Hit rate*, of the searches answered) and Median latency, from the
durable search record, so they survive a restart; what each counts is written in
`data-model.md` § SourceSearch. The index the count reads is
replaced by one that holds `images` (`source_searches_counted`); the shape generation is
unchanged.

**The server's sentences (74, and its follow-up).** Every count in a sentence goes through
`arrt.counting`, grouping digits from a thousand (`arrt/tests/unit/test_one_count_writer.py`);
a museum is named by its plugin's declared name
(`arrt/tests/unit/test_sentences_name_the_museum.py`); every sentence the server writes
that reaches a person says "Get", where it said "run", and MCP's names keep "run" (ruling 3
of 2026-11-25; `arrt/tests/unit/test_refusal_sentences.py`). Status's hit-rate column
reads "Answers with an image", with "60 of 80 answers" under the rate.

**One mat act, six read twins, the write routes inventoried (75).** `art_catalogue`'s
`set_mat_color` and `POST /api/works/{id}/mat` are one service act
(`PreparationService.set_work_mat`, `MatRequest`), refusing in the service's words on both
surfaces. MCP gains the twins of six read routes (`art_catalogue` `artists`, `artist`,
`mat`; `art_theme` `placements`; `art_discovery` `source_yields`, `budget`), each held whole
against its route (`arrt/tests/unit/test_surface_parity.py`), which also inventories the
write routes. `_list_themes` and the label document read in one scope.

**Programming takes its clock and ids (76, 77, and the follow-up).** Programming's
collaborators take `now` and `mint_id`, and a guard refuses a direct read outside the
defaults, aliases included (`arrt/tests/unit/test_programming_clocks_and_ids.py`);
`Lookups` is the one reader of what is kept off a wall (#307's third part). `Services.bind`
takes a clock and an id source, and the shared fixtures pass one of each
(`docs/testing.md` § The shared fixtures' clock and ids): uncacheable unit and integration
tests fell from 48.8% to 32.0%. Five writes read their time under the store's lock. A
fixture that writes a report for a wall no Player shows fails its test
(`arrt/tests/report_guard.py`).

**`api.py` by resource (78).** The routes are one module per resource in
`arrt/src/arrt/http/routes/`, assembled in `arrt/src/arrt/http/api.py` in a fixed
registration order; `app.openapi()` was byte-identical across the move, and
`arrt/tests/unit/test_route_table.py` holds the table.

**The browser tests' instants, and the large catalogue (79).** The browser suite keeps the
machine's clock (its tests are uncacheable for Playwright's process whatever their
instants, measured); the tests whose assertion reads a date or an age carry
`at_a_fixed_instant`, which fixes the server's clock and the page's `Date`.
`build_large_catalogue` seeds in 0.50 s where it took 1.13 s, the rows hash-identical.

**The preview fetches' own bound (89).** At most `PREVIEW_FETCHES_AT_ONCE` (48) run across
the process, the rest waiting in order, a repeat look joining its fetch; a look that waits
writes `look.pictures_wait` (`arrt/src/arrt/library/services/look.py`). This replaces the
bound the shared pool gave before 68.

**The comments sweep (80, and its follow-up).** Comments and docstrings state their reason
and name the server and the Player, carrying no chunk, finding or issue number; the
person-read "plane" strings (the `--help` line, the start-up log line, a transport error)
say "server". 85 reworded the root tests that still carried chunk numbers.

**CI's guard (the D follow-up).** `.github/scripts/assert_tests_ran.py` counts an errored
suite as not run and refuses a missing or errored suite by name, in the pool step and in
the fallback, tested on lines copied from observed runs.

**Records (85).** The artifacts above, `docs/testing.md`, `clients.md`, the plan's own
corrections and outcomes, `operator-verification.md`'s wave 3 entry, and
`security-model.md`: CI holds no model key, so it has no key's ceiling to record, and every
runner of the pool may run this repository's tests (ruling 1 of 2026-11-20), with what a
runner sees and can do. The real-Player test's pin, `arrt/tests/system/player-ref.txt`,
names `cfc04aa`, the merge of Arrt Player's third wave.

**Integration (86).** `develop`'s one owner for the clock and identities (`arrt/clock.py`, the
test-advice work) merged in: each service's injected clock and id source defaults to it, and
the shared fixtures' clock is also the moment it answers in a test. Two faults the boundary
review found, fixed with their tests: a heartbeat's roll refused for its own feed's size now
leaves Status every wall it held back on the way, each under its own id (`roll_v2`,
`publishing`, `arrt/src/arrt/programming/feeds.py`); and a survey of the Players reads its one
instant after the store's rows, so a report written while it waited on the lock is not aged
from before it was written (`Placements.survey`, `arrt/src/arrt/programming/clients.py`).

### Issues

- **#313 is closed.** Each box is met: the outcome vocabulary and retention bound are in
  `data-model.md` § SourceSearch (2b), and what the three columns count is beside them
  (73); each search writes one row, could-not-be-asked included (2b); the three columns
  read the durable record and survive a restart (73). The column the issue calls *Hit
  rate* is headed "Answers with an image", because a person read "75%" beside "Searches
  100" as 75 of the 100.
- **#307 is closed.** `DisplayService._withdraw` is gone and `FeedPublisher.reconcile` is
  the one path (found settled while planning); "is this theme a curator's" is
  `theme.hidden`, read in `arrt/src/arrt/programming/themes.py` alone (the same); and
  `Lookups` is the one reader of `list_exclusions()` (76).
- **#438 stays open.** Done here: the shared fixtures' clock and ids (77), Programming's
  clocks and ids (76) and the follow-up's smaller clocks. Left: a cache-safe `PictureStore`
  factory in `arrt/tests/fakes.py` (item 3), `ask/agent.py`'s `uuid4` (item 4), declining
  the causes that cannot clear (item 5), and `test_rerun_command` (its "Also", the
  coordinator's in 86).

### What is left open, and why

- **For the owner:** Q1, whether to amend four norm texts to what the code does (the async
  scope and the lint selection in `project-preferences.md`, the per-device norm in
  `data-model.md` § Direction, and Direction norm 1's home in `architecture.md`), and Q3,
  which household settings are set where. Both unanswered on 2026-11-29; 81 and 84 go to
  the next plan. Also open, without a recommendation: whether the Player's once-a-minute
  status poll keeps a sleeping television's network awake (to be seen at a set).
- **Vetoable decisions** (the plan's § Decisions made mid-build): the read scope kept
  across report-file reads; a refused report remembered in memory only; the index swap.
- **A refusal the server cannot hear of.** A Player that refuses the server's feed (for
  `staging-repeated`, say) cannot tell the server so; a wall-heartbeat field for it is a
  contract change proposed for the next plan.
- **Siblings found and left:** a scene's walls still read every Player's report once (the
  faults live there); `Walls.read_walls` parses every wall's feed inside the lock;
  `LibraryFacade.labels`, `resolve_details`, `pictured` and `FeedPublisher._held` read one
  work at a time; the batch renditions' `ORDER BY` is untested (index order rescues it);
  `LookService.picture` and a Get's previews are outside the preview bound; a refused
  wall heartbeat and a `413` client heartbeat are not remembered; `/api/health`'s Players
  row carries no problem text; the generation guard cannot see an index dropped; Ask is
  not offered the six new read twins (`ASK_SCOPE`).
- **Sighting hosts have no page** (ledger row 91): filed as #457, at stage idea.
- **For the operator's hands** (the plan's Chunk 86 checklist): close #313 and #307 by hand;
  #318's measurement after a Retry of the real queue; the paid probe for #150 by hand; the
  operator-verification entry for wave 3; the image suite, which failed on the pool's
  registry credentials (`failed to fetch oauth token: denied`), not on a test.

## Consumer note
**For a person running the server.** Status's *Needs attention* can now name a wall that
keeps its feed because its next is too large for its Player (a longer time for each work
makes it smaller), and a Player whose reports the server refuses, for how long and why;
both are forgotten at a restart and found again when they next happen. The sources table
has three more columns, Searches, Answers with an image and Median latency, from the
record of searches, so they survive a restart. The first start after the upgrade builds one
index on the search record (measured at 0.11 s at 100,000 rows, 0.58 s at 600,000, on one
machine); the shape generation does not rise, and the previous image opens the file and
builds its own index again. A reconcile of the feeds holds the store's lock for less (about
0.25 s at 2,000 works on four walls, 1.5 s at 5,000 on twelve, measured on one loaded
machine, not on the NAS). Sentences say "Get" where some said "run", and counts of a
thousand or more carry a comma.

**For an agent or script on MCP: additive.** No tool, action or key is renamed or removed.
New actions: `art_catalogue` `artists`, `artist` and `mat`; `art_theme` `placements`;
`art_discovery` `source_yields` and `budget`, each in its route's field names. `clients`
can say `report_unreadable`. Refusals and notices say "Get" for a Get (`run_id`,
`list_runs` and the action names keep "run"). `set_mat_color` with an empty `hex_rgb` is
refused as a colour, where it asked the paid model. Calls run on a pool of MCP's own, 16
threads, so a held `status` call no longer delays Ask.

**For a reader of `/api`** (the browser is its only one): no path, method or model changed
across the move to one module per resource. Additive fields: the walls answer's
`report_problem`, the health answer's `feed` trouble, the sources' `searches_with_images`
and `searches_median_latency_seconds`, and `since` on a `report_unreadable` Player.

**For Arrt Player.** `contract-v1.3.0` is cut and frozen. Arrt Player's third wave is
merged (its pull request 53, `cfc04aa`) and pins `contract-v1.3.0`; its reader refuses a
feed that repeats a staging entry (`staging-repeated`), and it sends a refused client
report again only when the report changes. The server cannot yet learn that a Player
refused its feed: a contract change for that is proposed for the next plan.

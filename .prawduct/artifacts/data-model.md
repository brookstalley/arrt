---
artifact: data-model
version: 1
depends_on:
  - artifact: product-brief
last_validated: null
---

# Data Model

> **Direction changed 2026-09-30. Read `re-architecture.md`; what it changed here
> has landed, except two things named below.** Each entity belongs to one of
> three roles, and `tests/preferences/test_seam_foreign_keys.py` (its `OWNER`
> table) holds every table of the catalogue file to one of the first two:
> - **Library:** Artwork, Artist, Source, Original, Rendition, MatColor, WorkFacet,
>   AcquisitionQueue, HistoryEvent, Affinity, DiscoveryRun, CandidateWork,
>   CandidateImage, SpendRecord, ResolveRunWork, Watch, Sighting, RunCitation and
>   StoredSetting.
> - **Programming:** Theme (a theme is what *playlist* named in the re-architecture,
>   and the contract's one `playlist` field keeps that name), ThemeMembership,
>   ThemeAssignment, DefaultThemeOffer, ThemeRemoval, WorkExclusion, AskedWork, Wall, Client,
>   Display, LabelOutput, Reported screen, Showing and Scene (`scenes`, `scene_pins`).
> - **Player:** TvBinding, which is Arrt Player's and not in this repository's code
>   (its section below stays as the record of what the per-device norm keeps out).
>
> Built since 2026-09-30: the `tv_display` Rendition and its `mat_hex` column are
> gone and the presentation master is what readiness rests on (§ Rendition); the
> Directive entity and its table are gone (§ Directive); the entities in § Entities the
> re-architecture added are built except ProgrammingTag and the smart theme rule.
> **Not built:** the two stores. Library and Programming share one catalogue file
> and one server process, and **one foreign key crosses the seam**,
> `theme_memberships.artwork_id`. The split into two files and that key's removal
> (`architecture.md` § Direction, rule 3; #216) are not a requirement now (the
> owner, ruling 9 of 2026-11-19), so Programming's tables stay in the file and
> hold the Library's ids as opaque text, as `showings`, `work_exclusions`,
> `asked_works` and `scene_pins` do.

## Direction

**Identity is never a source URL.** Every artwork carries a stable internal
identity independent of where it was found. Source URLs are attributes of a
*resolution attempt*, not of the work.

> **Why:** The 2024 catalogue keyed identity on the source URL. Two consequences
> followed: if a museum reorganises its site the artwork's identity breaks, and
> the same painting sourced from two institutions becomes two unrelated records.
> Both are silent corruptions — nothing errors, the Library just quietly
> degrades.
>
> **Status:** steady-state.
>
> **Retroactivity:** Not applied to `all.json`, which is being replaced rather
> than migrated. The 41 legacy records are re-ingested through curation as new
> works.

**A work is distinct from an image of it, at every stage.** Every entity that
represents "a piece of art" is a *work*; every entity that represents a file, URL,
scan, or photograph is an *instance* of some work. The two are never collapsed into
one row, before or after acceptance.

> **Why:** *The Persistence of Memory* is one work with many instances — the MoMA
> page, a Google Arts & Culture gigapixel scan, a Wikipedia upload, a poster shop's
> JPEG. A model that treats each found image as a candidate presents the curator
> with ten copies of one painting and asks them to approve one. Nothing errors; the
> product simply fails at the thing it exists to do. The distinction has to hold
> pre-acceptance too, because that is exactly where the duplication appears.
>
> **Corollary:** collapse aggressively, but never discard. Instances that lose
> canonical selection are *retained* as non-primary rows, so an over-eager merge is
> inspectable and reversible rather than silent. That is what makes biasing toward
> collapse safe: the failure mode of over-merging (a work quietly represented by
> the wrong scan) is recoverable, while the failure mode of under-merging (ten
> cards for one painting) is the one the curator experiences.
>
> **Status:** steady-state.
>
> **Retroactivity:** Not applied to `all.json`, which is being replaced.

**Per-device runtime state never lives in the catalogue.** Facts about a
particular television, panel, or rendering geometry live in device-scoped
entities owned by the plane that talks to that device.

> **Why:** The 2024 record embedded `tv_content_id` and `tv_content_thumb_md5`
> (facts about one specific TV) and a `label_file` whose name encoded
> `_w648_h480` (the geometry of a panel that is no longer the target). Mixing
> them in means the catalogue cannot be moved, shared, or rebuilt without
> carrying one television's state along with it — and it is why the recovered
> catalogue's label references point at the wrong panel.
>
> **Status from 2026-10-05 to 2026-10-10:** `in-transition` (set by the 2026-10-05
> Norm Health sweep, which found the built code departing). The `tv_display` renditions held one panel's
> geometry and layout in the catalogue (`persistence/sqlite.py`, the `renditions`
> table), beside `TV_PANEL_*` in `arrt/config.py`. Tracking ref:
> `re-architecture.md` § Order of work, wave 4, which moves compositing to the
> Player. **Interim rule:** no new per-device column or table in the catalogue.
>
> **Status:** steady-state, since 2026-10-10 (wave 4g). The departure is discharged.
> The `tv_display` rows are deleted and `renditions.mat_hex` dropped by a startup
> migration (`retire_television_canvases`, `persistence/migrations.py`), and the
> server no longer reads `TV_PANEL_*`, `MAT_WIDTH_INCHES` or `MAT_BOTTOM_WEIGHT`,
> which are the Player's settings under the same names. Every Rendition kind left
> is device-independent; `layout` survives as the presentation master's rule
> (`MASTER_RULE`), which names no screen. The one device fact the server still
> keeps is a wall's last heartbeat (the screens and majors its Player reports),
> one file per wall under `ART_ROOT`, outside the catalogue, and read as a fact
> about a place under the ruling below.
>
> **Rulings:** the Wall entity, and which client drives it on which named output,
> conform — a wall is a place and its assignment a curatorial act (§ Wall, ruled
> 2026-10-02 and amended by `clients.md`).

> **What the catalogue file holds per device today** *(a description, written
> 2026-11-19 from the code; the norm's wording above awaits the owner, question 1
> of the wave-2 decisions put to them, and is untouched)*. The Status of 2026-10-10
> above says the one device fact the server still keeps is a wall's last
> heartbeat, in a file outside the catalogue. That was the whole of it when
> written, and it is not now. The file `catalogue.sqlite` holds, each in a table
> Programming owns:
> - **`clients`:** a Player's name and the verifier of its one token. Nothing
>   about the device (`persistence/sqlite.py`).
> - **`displays`:** one physical screen by the `identity` its Player read from the
>   device (a Frame's device id, else `{client_id}/{output}`), the Player that last
>   reported it, the Player's name for the `output`, its `kind` (`frame` or
>   `framebuffer`) and when first seen.
> - **`label_outputs`:** a caption surface by Player and output name, and the wall
>   it captions.
> - **`walls`:** a place, its `display_id`, and the settings the server sends down
>   (mat mode, interval, shuffle, the range of shapes).
> - **`reported_screens`:** each screen size a display's Player reported, and
>   when it last did, kept a week, so a work is judged against the largest size
>   reported recently (§ Reported screen).
> - **`showings`:** what each wall showed, one row per stretch of one work, from
>   the Players' heartbeats (§ Showing).
>
> Still outside the catalogue, one file each under `ART_ROOT`, overwritten at
> each report: the last heartbeat of each wall (`display-heartbeat-{wall_id}.json`)
> and of each Player (`client-heartbeat-{client_id}.json`). A Player's network
> address, a panel's geometry and model, and a television's content ids are in
> neither; `reported_screens` keeps screen *sizes*, which is geometry, and says
> so. What `test_catalogue_store.py` holds is the columns of the tables it lists
> in `_EXPECTED_SCHEMA` (`clients`, `displays`, `label_outputs`, `reported_screens`,
> `walls` and `showings` among them; it fails on a table the file holds that the
> list does not name) and one forbidden column by name, `display_fit`; it does
> not hold the norm's sentence.

**Derived artifacts are regenerated, never transported.** Anything rendered for a
specific output geometry is reproducible from upstream inputs and is never
synced between machines.

> **Why:** Recorded in `boundary-patterns.md` § `ART_ROOT` filesystem contract. Derived files
> are rendered for whichever display was targeted; copying them between machines
> produces either wrong output or a cache that cannot be trusted. Regenerating on
> the target is cheap and correct.
>
> **Status from 2026-10-05 to 2026-10-10:** `in-transition` (see the correction below).
>
> **RULING 2026-09-30: a presentation master is not a derived artifact in this
> norm's sense, and caching it on a Player conforms.** The norm covers
> "anything rendered for a specific output geometry". The presentation master
> (`re-architecture.md` § Seam 2) is rendered for **no** geometry: no mat, and a
> size cap that exists only to bound transfer and decode cost. It is content-
> addressed, so a Player's cached copy cannot silently go stale, because a
> changed master has a different hash. What *is* geometry-specific, the composed
> and matted canvas, is regenerated on the Player that owns the screen, which is
> this norm applied more strictly than the built code applies it.
>
> **Status corrected 2026-10-05 by the Norm Health sweep:** `in-transition`, not
> steady-state, because the ruling above admits the built code departs:
> `http/player.py` serves the matted, geometry-specific `tv_display` canvas and the
> Player caches it. Tracking ref: `re-architecture.md` § Order of work, wave 4.
> **Interim rule:** no new geometry-specific render is served to a Player.
>
> **Status:** steady-state, since 2026-10-10 (wave 4g). The departure is discharged.
> Manifest major 1, which carried the canvas, is no longer published, and the
> server composes nothing for a screen: what it serves a Player is the
> presentation master (by hash, conforming under the ruling above) and the
> schedule. The matted canvas is made on the Player that owns the screen and
> never leaves it.

**A picture Arrt fetches from outside is kept forever under `ART_ROOT/pictures/`,
re-encoded as JPEG and keyed by its source; an ask of 2,048 px or less is answered
from it, never from the source again.** *(Born 2026-10-06, the owner's norm: "we
should persist all thumbnails we ever get/generate, and use them instead of hitting
sources when the ask is only for thumbnail size." It replaces the paragraphs that
called candidate previews a disposable third class, reclaimed once their work was
decided; those paragraphs are retired by it, not silently deleted, and their
history is in `change-log.md`, scope `picture-store`.)*

> **Why:** fewer requests to museums, faster pages, and pictures that outlive a
> source going down. A deleted preview never came back — nothing re-fetched one —
> so the disposable class cost a decided work its picture for good, and the sweep
> that reclaimed it carried races of its own (#61, #62, #81).
>
> **Re-affirmed: 2026-10-06, the owner — #61, #62, #81.** Cited as the history
> this norm closed, not as work it waits on: all three were the retired preview
> sweep's races, closed because this norm retired the sweep. The norm's reasons
> above stand without them.
>
> **What it means, as ruled by the owner the same day:** two sizes are kept,
> 480 px and 2,048 px on the long edge, so enlarging a scan at review stays as
> sharp as when it was re-rendered per request; the store is not in the backup,
> because it can be rebuilt; there is no ceiling, and the health panel shows the
> store's size and file count. Every surface that draws a picture of a candidate
> (the review card at 480, MCP inline at 400, the enlarged view at 2,048) is
> answered from the smallest tier at or above its ask, and a kept file smaller
> than its tier is the source's whole preview, so it answers a larger ask too.
>
> **Shape:** files only, `pictures/<2 hex>/<key>.<tier>.jpg`, with no table: every
> row that points at a picture already carries the `provider` and `url` the key is
> computed from, `sha256(provider + "\n" + normalise(url))`, where `url` is the
> instance's own address, not its preview's. `CandidateImage.preview_path` is still
> written, as the store path of the larger tier, so the column and its projections
> keep their shape. The same picture at two holders is two keys, and two instances.
>
> **Not a derived artifact, and not upstream either.** It is a cache of outside
> pictures on the server's own disk: never transported and never backed up, so the
> derived-artifacts rule above is not engaged, and nothing in the catalogue
> depends on it — an accepted work's imagery still comes from acquisition.
>
> **Enforcement:** `arrt/src/arrt/library/services/pictures.py` is the only
> module that asks a source for a preview
> (`arrt/tests/unit/test_only_the_store_fetches_previews.py`), and its only
> deletion is of its own temporary files at startup
> (`arrt/tests/unit/test_pictures.py`). Indexed in `project-preferences.md`.
>
> **Status:** steady-state since `build-plan-picture-store.md` Chunk 02 retired the
> preview sweep and `PREVIEW_SWEEP_INTERVAL_SECONDS` (2026-10-06). The store's
> files and bytes are on the health panel and `art_display(action='status')`, and
> the backup carries none of it (`arrt/tests/unit/test_backup_writer.py`).
>
> **Retroactivity:** applied to every preview already on disk. At startup, each
> file in `previews/` that a row names is imported under that row's key and the
> row repointed, whatever its work's verdict; a file no row names is left in
> place, and the operator removes `previews/` by hand once the import's log line
> reports `done`. `thumbs/` is not imported: it is derived from held masters and
> never touches a source.

## What this data must answer

Per `methodology/planning.md`, a persisted format is a lock-in decision and its
consumers' queries are its requirements. These are the questions the model exists
to serve, elicited from the Product Brief's core flows:

| # | Question | Flow |
|---|----------|------|
| Q1 | Which artworks belong to theme X, so the display plane can sync them? | 5, 6 |
| Q2 | Which artwork is the TV showing right now, so the label panel can match it? | 6 |
| Q3 | Has this **work** already been suggested and rejected, so discovery does not re-surface it? | 2, 3 |
| Q4 | What has been spent this month, and what did this run cost? | 1, 2 |
| Q5 | Where did this candidate come from, and why was it suggested? | 2, 3 |
| Q6 | Can this artwork be re-acquired from scratch if every derived file is lost? | 4 |
| Q7 | What mat colour was chosen for this work, and on what basis? | 4 |
| Q8 | Which renditions exist for which output geometry, and are they current? | 4, 6 |
| Q9 | Who is the artist — name, nationality, dates — for the physical label? | 4 |
| Q10 | Which image instances were found for this work, which one was selected, and on what basis? | 2, 3 |
| Q11 | Has this **image** been rejected for a work the curator still wants, so the re-search does not return it? | 3 |
| Q12 | Which proposed works could not be resolved to any credible image, and which kind of nothing was it? | 2 |
| Q13 | What has the curator reacted warmly or coolly to — by artist, movement, era or subject — so a later conversation opens knowing it and discovery can weight what it proposes? | 1, 2 |
| Q14 | How was each of those judgments arrived at, so it can be revisited, corrected, or rebuilt if the way we derive them changes? | 1 |
| Q15 | What is this work — its movement, period and subject — so a Library of thousands can be filtered down to the handful worth looking at, and so taste can be matched against it? | 5 |
| Q16 | Which theme do new works join, if any, so that what the curator accepts lands somewhere it can be hung? At most one, enforced by the store. | Ruling 8 |
| Q17 | Has this work already been offered to the default theme, so that neither a restart nor a restore puts back a work the curator took out? | Ruling 8 |
| Q18 | Is this registry result a work the library holds, so a list of an artist's works can mark the ones held without matching on titles? | Ruling 7 |
| Q19 | Which registry artist is this library artist, so the Artist page can show what the registry knows? | Ruling 7 |
| Q20 | Which held works and artists have no registry identity yet, so a later matching pass knows what to try? | Ruling 7 |
| Q21 | How was each identity set, and can it be trusted: matched automatically and unambiguously, or set by the curator, including set to *none*, so a correction survives the next pass? | Ruling 7 |
| Q22 | Which theme does a work accepted from this Get join? Asked by Programming at acceptance and at every start, so a lost announcement lands the work where a delivered one would. | Owner 2026-10-02 (destinations) |
| Q23 | Did this acceptance go into the everyday rotation? No destination means it did. Asked by plan 4's taste reader. | Owner 2026-10-02 (destinations) |
| Q24 | Which Gets were sent somewhere other than the rotation, so Queue and Review can say where a Get's works go? | Owner 2026-10-02 (destinations) |
| Q25 | Which topics does my library touch, and how many works in each? Asked by Library › Topics and by the Artworks rail. | Owner 2026-10-02 (topics) |
| Q26 | Which of my works are in this topic? A Topic page's first section, answered with no network. | Owner 2026-10-02 (topics) |
| Q27 | Where did this claim about a work come from, so a curator correcting it knows what they are arguing with? | Owner 2026-10-02 (topics) |
| Q28 | Which Topic page does this facet value open? | Owner 2026-10-02 (topics) |
| Q29 | Do I already have this answer from a slow foreign source, and is it fresh enough to use? Asked by every page section that asks one (the registry's first). | Owner 2026-10-02 (kept answers) |
| Q30 | How much is kept, and what can be thrown away first? Asked by the store itself on every write and at every open. | Owner 2026-10-02 (kept answers) |
| Q31 | Which accepted works hold no master image, or owe the preparation after one, and are due an attempt now? Asked by the acquisition queue at start and on every wake. | Owner 2026-10-02 (#167) |
| Q32 | How many times in a row has a work's fetch or preparation failed, and when may it next be tried? Asked by the queue's retry schedule: 1 hour, 1 day, 3 days. | Owner 2026-10-02 (#167) |
| Q33 | Why did the last attempt fail, in words a curator can act on? Asked by the Work page and Activity › Queue. | Owner 2026-10-02 (#167) |
| Q34 | Has the queue given up on this work? Asked by the Retry button. | Owner 2026-10-02 (#167) |
| Q35 | Which source should the next attempt use, when someone named one? Asked by MCP's `retry_acquisition`. | Owner 2026-10-02 (#167) |
| Q36 | Which works does the curator want and not yet hold a scan of, across every run? Asked by Wanted and `art_review(action='list_wanted')`. | Owner 2026-10-02 (#168) |
| Q37 | Was this work wanted because a scan was turned down, or because none was found? | Owner 2026-10-02 (#168) |
| Q38 | Which client drives this wall, and on which of its outputs? Asked by the Walls screen and by every listing of walls. | Owner 2026-10-02 (clients) |
| Q39 | Which walls does this client drive? The client's own question, asked over HTTP about every 30 seconds (`GET /client`). | Owner 2026-10-02 (clients) |
| Q40 | Is this request from a client allowed this wall? Asked by every per-wall Player route. | Owner 2026-10-02 (clients) |
| Q41 | What outputs did this client last report, and when? Asked by the curator choosing an output for a wall. | Owner 2026-10-02 (clients) |
| Q42 | Was this television canvas drawn with the mat, panel and drawing rule this deployment composes with now? Asked by preparation before it calls a canvas current, and at startup to queue the ones that are not. *(Retired with the canvas in wave 4g, 2026-10-10. Its successor on the server is whether a presentation master was made by today's `MASTER_RULE`; the canvas question is now the Player's.)* | Owner 2026-10-02 (#189, #74) |
| Q43 | Which hosts have pages for works still open (wanted, or unresolved with no verdict) that no installed source plugin reads, and for how many works each? Asked by `GET /api/sightings/hosts` and `art_review(action='sighting_hosts')`, to choose the next reader. | Agent 2026-10-03, in the owner's sources-are-plugins plan (`source-plugins.md` § Sightings) |
| Q43b | Which hosts have pages that an installed source plugin claims, for works still open, and which plugin claims them? Asked by the same route and action as Q43, as its `claimed` list, to see where a reader that exists falls short. Open stands in for "the plugin found nothing usable". Rows from before claimed pages were stored are missing, so it fills from new runs. | Owner 2026-10-05 (#214) |
| Q44 | When a source plugin is installed, which works' pages can it read now? Not asked yet: the upgrade loop will. | Agent 2026-10-03 (same) |
| Q45 | Where else has this work been seen? Not asked yet: a work's page will. | Agent 2026-10-03 (same) |
| Q46 | Which pages did this run's web search read, in its order? Asked by phase 2 whenever it searches a work the run proposed: on approval, on a re-search, and after a restart. | Owner 2026-10-05 (gallery works found through Ask's search, `build-plan-ask-pages.md`) |
| Q47 | Which hosts do the citations of runs with unresolved works name? Not asked yet: sightings for works with no Wikidata item would. | Agent 2026-10-05 (same) |
| Q48 | Which display does this wall use? Asked by Walls, by every listing of walls, and by the wall's own state. | Owner 2026-10-08 (`feeds-and-players.md` ruling 1, `build-plan-displays-and-label-outputs.md`) |
| Q49 | Which client drives that display? Asked by `GET /client` (the client's own walls), by admission to the per-wall routes, and by Walls. | Owner 2026-10-08 (same) |
| Q50 | Which label outputs caption this wall? Asked by Walls and by `GET /client` (the labels a client renders). | Owner 2026-10-08 (`labels-and-surfaces.md` ruling 3) |
| Q51 | Which client holds each label output? Asked by `GET /client` and by admission to `GET /labels/{label_id}`. | Owner 2026-10-08 (same) |
| Q52 | Was a display reported by two clients? Asked by `GET /client`, by admission, and by Walls and Settings › Players, which name both. | Owner 2026-10-08 (`feeds-and-players.md` § Displays are configured) |
| Q53 | Which work did this wall show last, and until when, whatever its screen does now? Asked by Walls for a dark screen, and by its MCP twin. | Owner 2026-10-11 (ruling 3) and 2026-10-14 (#316) |
| Q54 | Has this work ever been shown on any wall? Asked by Artworks' *Never shown*. | Owner 2026-10-14 (#316) |
| Q55 | Which works has no wall shown since this instant? Asked by Artworks' *Not in the last month / 3 months / a year*. | Owner 2026-10-15 (#316) |
| Q56 | When, and on which walls, was this work last shown? Not asked yet: a work's page would. | Agent 2026-10-15 (`build-plan-shown-record.md`) |
| Q57 | What was this wall showing at this instant? Not asked yet: a wall's History would, or "what was that painting at dinner?". The reason the record is a log and not a summary (the owner, 2026-10-15). | Owner 2026-10-15 (#316) |

**Q22 to Q24 are answered by one column, `DiscoveryRun.destination_theme_id`**
(`build-plan-topics-and-destinations.md` Chunk 01). A work reaches its run
through the candidate acceptance minted it from (`CandidateWork.artwork_id`), so
Q22 and Q23 are a join, and Q24 is the column read directly. The column is a
theme id held opaquely, with no foreign key (`architecture.md` seam rule 3): a
theme deleted since the Get still reads back, which is what lets Q24 say "a
theme that has been deleted" rather than nothing, and what tells Programming the
curator chose "not the rotation" for a work accepted after the deletion.

**Q25 to Q28 are answered by `WorkFacet` rows the topic sweep writes, and one
column, `WorkFacet.value_qid`** (`build-plan-topics-and-destinations.md` Chunk
04). Q25 is a count of works in circulation per (`kind`, `value_qid`); Q26 is the
works carrying a `value_qid` under a topic kind (`era`, `movement`, `subject`,
`medium`), so a palette value that names an item opens no Topic page; Q27 is
`derivation` and `source_note`, already there, which the sweep fills as `sourced`
and "Wikidata"; Q28 is the column. The label is `value`, as Wikidata wrote it when
the row was recorded, so the rail and the index read without asking anything. A
facet that names no item, as an inferred one usually will, has a null
`value_qid` and is a rail value with no page.

**Q29 and Q30 are answered by `KeptAnswer`, in a file of its own and
disposable** (`build-plan-topics-and-destinations.md` Chunk 03c). Nothing in the
catalogue refers to it and nothing in it is a record: deleting the file costs
each page section one more question of its source. That is why it is not part of
the catalogue, why a backup skips it, and why its format changes by being
replaced rather than migrated.

**Q31 to Q35 are answered by `AcquisitionQueue`, one table in the catalogue
file** (`build-plan-after-review.md` Chunk 01). Q31 is a join: accepted works with
no `Original`, or with a queue row, whose row is absent, or has no
`next_try_at`, or one that has passed, and whose `failures` is under the limit.
Q32 is `failures` and `next_try_at`; Q33 is `detail`; Q35 is `source_id`. Q34 is
`failures` reaching four (the first try and three retries), read rather than
stored, so a "gave up" flag cannot disagree with the count. *Since wave 2b
(2026-11-20) both read the row's retry rule first* (`outcome`, below;
`AcquisitionQueue._standing`, `arrt/src/arrt/library/acquisition/queue.py`): only
the schedule's rule gives up at four, and `failures` counts the failures in a row
under one rule, so failures under the rules that never give up do not use up the
schedule's tries. A settled outcome also waits for a Retry, or for another
Wikidata item. What is being fetched
right now, and why the queue is paused, are not stored: both are facts about the
running process, and a restart finds them out again by trying.

**Q36 and Q37 are answered by `CandidateWork.verdict` and the work's instances,
with nothing new stored** (`build-plan-after-review.md` Chunk 03). Q36 is every
work whose verdict is `wanted`, across runs (`DiscoveryStore.list_wanted_works`);
the service orders it newest run first, since the verdict carries no moment of its
own. Q37 is whether a wanted work holds any instance with `rejected_at` set — a
count read at the listing, so it cannot disagree with the rows it counts. Storing
the reason beside the verdict would be a second truth about the same instances.

**Q38 to Q41 were answered by `Client` and two columns on `Wall`, `client_id` and
`output`, until 2026-10-08** (`build-plan-clients.md` Chunk 01, `clients.md`),
when displays replaced the columns (the next paragraph). Q38 was the two
columns read directly. Q39 was the walls whose `client_id` is the client's, served
by the partial unique index `walls_one_per_output (client_id, output)`, which also
held that one output of one client shows at most one wall. Q40 was the client the
presented token's verifier matches (`Client.token_verifier`) compared with the
wall's `client_id`. **Q41 is deliberately not in the catalogue**, still: what outputs a
client has, whether each is connected and its size are the device's runtime
state, reported in `client-heartbeat-{client_id}.json` under `ART_ROOT` beside
the wall heartbeats and read as an observation with an age. The server stores
of the device only what § Display holds: who it is, where it is plugged in, and
its kind.

**Q38 to Q40 and Q48 to Q52 are answered by `Display` and `LabelOutput`, and
`Wall.display_id`, from 2026-10-08** (`build-plan-displays-and-label-outputs.md`
Chunk 02), which replaced the two columns above. Q48 is `Wall.display_id`. Q49
is `Display.client_id`, written by the client's heartbeat. Q50 is the label
outputs whose `wall_id` is the wall's; Q51 is `LabelOutput.client_id`. **Q52 is
deliberately not stored**: it is read from the client heartbeat files, as every
identity two or more clients report in a current report (readable, and no older
than the stale threshold Walls uses), so a host switched off stops claiming its
display without anything being cleared. Q38 is Q48 then Q49; Q39 is the walls on
the client's displays, less any display in Q52; Q40 is the same answer compared
with the presented token's client. The question `clients.Placements` answers once
for all three, so `GET /client`, admission and every display state cannot
disagree.

**Q15 is what makes the Library navigable at the amended scale**
(`nonfunctional-requirements.md`, thousands of works). At 41 works a curator
scrolls; at 4,000 an unfiltered grid is a wall of pictures with no way in. It is
answered by `WorkFacet`, in the same vocabulary `Affinity` uses, because the second
half of the question — matching taste against the Library — is impossible if the
two sides name things differently.

**Q13 and Q14 arrived together on 2026-08-10, with conversational intent-forming**
(`product-brief.md` flow 1). They are one capability split across two questions on
purpose: Q13 is what the *product* consults, Q14 is what makes Q13 **correctable**.
A taste model that cannot say where a judgment came from is one the curator can
only argue with, never fix — and it is the derivation, not the judgment, that this
product will change its mind about as the eliciting prompt improves.

**Q13 carries a distinction that looks like a nuance and is not.** "Meh on
Magritte, but open to learning more" is *two* facts: low warmth, and continued
willingness to be shown. Collapsing them into one scalar means a curator's honest
lukewarm reaction silently blacklists an artist they explicitly asked to keep
hearing about. This is Q3-versus-Q11 one level up — the same trap, at the level of
taste rather than of a work — and it gets the same answer: two fields, never one.

**Q3 is the one most easily missed.** Without persisted rejections, every
discovery run re-proposes the same works the curator has already declined, and
the product feels broken in a way no single component is responsible for.

**Q11 is Q3's trap.** The two look like the same question and must not share a
mechanism. Rejecting a *work* suppresses the work; rejecting an *image* must
suppress only that image and explicitly leave the work eligible — otherwise turning
down a scan of a painting the curator wants silently blacklists the painting. One suppression
key for both is the bug, and it is invisible until a curator wonders why a work
they asked to keep never came back.

**Q12 exists because phase 2 verifies phase 1.** A model asked for an artist's
famous works will occasionally invent a plausible title. A work for which no
credible instance can be found is evidence of exactly that, so the run must be able
to say "these N could not be resolved" rather than quietly returning a shorter
list — or, worse, attaching a confident near-match.

**Q12 was widened on 2026-08-04, not amended.** It always asked *which* works could
not be resolved, and it still does; what it now also answers is *which kind of
nothing* each one was. The original phrasing called an unresolved work "therefore
suspect", and that turns out to hold for only one of the four routes to
`unresolved` — see `CandidateWork.unresolved_reason`. The question is unchanged;
its answer got a second column, and a claim it carried was too broad.

## Entities

### Artwork

The canonical record of a work. Plane-independent, device-independent, and the
only entity the curator thinks of as "a piece of art".

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | Stable internal identity. Never derived from a URL. |
| `title` | string | required | Work title. |
| `artist_id` | UUID | FK → Artist, nullable | Null for anonymous or unattributed works. |
| `date_created` | string | nullable | Free text — sources give "1931", "c. 1650", "1888–89". Not a date type; normalising would destroy information. |
| `medium` | string | nullable | e.g. "Oil and graphite on fiber board". |
| `dimensions` | string | nullable | Physical dimensions as the source states them. Never rewritten: a label states the first measurement in the household's `label_units` setting, rounded to whole units, when its text is set (`arrt/src/arrt/library/dimensions.py`; accessibility-spec.md § Dimensions on the label). |
| `description` | text | nullable | May contain limited markup; see Constraints. The **holding institution's own paragraph**, at whatever length it was written; since 2026-12-23, where no institution gives one, the opening paragraph of the work's English Wikipedia article. |
| `description_source`, `description_url`, `description_licence` | string | nullable; all three or none | Whose words `description` is, the `https` page they stand on, and their licence's short name. Null for a description a person or an older release wrote. |
| `commentary` | text | nullable | A line written **for a wall label**, to be read at standing distance. Not `description`, and neither substitutes for the other. |
| `rights` | string | nullable | Rights statement as given. Display-only — rights gate nothing (decided 2026-07-20; constraint 13). |
| `status` | enum | required | `accepted` \| `archived`. See State Machines. |
| `accepted_at` | datetime | nullable | Set on creation from an accepted CandidateWork. |
| `created_at` | datetime | auto | |
| `note` | text | nullable, at most 4,000 characters | The person's private note on the work. Trimmed at its ends, line breaks kept; blank clears it. **No field of the `Artwork` record**: it is read and written on its own (`WorkNote`), so nothing built from a work carries it (`security-model.md` § The private note). |
| `note_updated_at` | datetime | nullable | When the note was last written; null with no note. A save may name the note it replaces by it, and is refused where another is there (`CatalogueService.set_note`). |

> **`commentary` is a separate field from `description` on purpose, added
> 2026-08-11.** Rendering the institution's paragraph where a label line belongs
> would put several hundred words on a 6-inch panel read from 7 feet, so a label
> that wants a sentence has to have one written for it. It is the label's
> lowest-priority line — the only one that identifies nothing, so the first thing
> a surface too small for everything gives up. **The curator writes it**: works
> enter this catalogue by seeding and by acquisition, and neither has a
> commentary to supply, so its one writer is the Work page's *Edit…*
> (`POST /api/works/{id}/commentary`, `art_catalogue(action='set_commentary')`),
> through `CatalogueService.set_commentary`. The text is trimmed at its ends,
> nothing left after trimming clears it, a line break inside it is kept (`\r\n`
> and a lone `\r` stored as `\n`, each break one character), and more than 280
> characters (`MAX_COMMENTARY_CHARS`), counted after that, is refused by name. A change is announced as `work.label_changed`, so every
> wall carrying the work is sent its new label.
>
> **An Artwork only exists once accepted.** This entity previously carried
> `candidate` and `rejected` statuses, which duplicated what `CandidateWork.verdict`
> now owns. Two entities modelling the same lifecycle is how they drift — a work
> `rejected` on one and `accepted` on the other is unresolvable, and nothing would
> flag it. Pre-acceptance state lives on `CandidateWork`; the catalogue holds only
> works that made it.

> **Filled facts** *(2026-12-23, `build-plan-art-first.md` Chunk 02)*. A work's
> `date_created`, `medium`, `dimensions` and `description`, and its artist's
> `nationality`, `born` and `died`, are filled **only where they are empty**, from
> the first of these that says: the accepted source's own museum record
> (`CandidateImage.facts`, read when the scan was found, and written with the
> acceptance); **another museum it was found at, where the work's own Wikidata item
> records that page** *(2026-12-24)*, which is where the words are when the best scan
> was on Commons (a title and an artist in common are not enough: two versions of
> one picture have both, and it says nothing of the artist's life); then Wikidata by
> QID; then, for the description alone, Wikipedia by the article the item links. All
> but the first, and the first for a work accepted before records were kept, are
> asked by the *Label facts* job (`library/services/fact_sweep.py`), woken by an
> acceptance and by an item given to a work or an artist, and daily. A source that
> does not answer is asked again after five minutes, then after three times as long
> each time; a silent museum keeps a work from Wikidata's answer until the third day,
> and never the artist from theirs. The rules
> are `library/services/facts.py`'s: a held fact is never written over, whoever
> wrote it; a description is kept only with its credit; an artist's facts come from
> a museum's record only when the match was confirmed, and not at all from a source
> that gives another year of birth or death; and a value a source is not sure of (a
> date known to its decade, two heights that disagree, a citizen of two countries) is
> left empty; of two years of making the earlier is taken, as the lists and the
> work's own page take it *(2026-12-24)*. Where a filled fact came from is recorded for the description only; the
> rest are logged (`facts.work_filled`). **What was learned through an item goes with
> it** *(2026-12-24)*: when a person gives a work or an artist another item, or none,
> each fact the old one told that still reads as it was filled in is emptied in the
> same act (Wikidata's, Wikipedia's words, and a museum's whose page the item
> recorded), and the *Label facts* job, woken by the change, asks the new one. A fact
> someone has changed since, one they took out, and what the accepted picture's own
> museum said all stay as they are. A work filled before this was kept has no such
> record, and keeps its facts.

> **Registry identity** *(the owner's ruling 7, built 2026-10-01; `wikidata-findings.md`)*.
> Two fields, on Artwork and on Artist alike:
>
> | Field | Type | Constraints | Description |
> |---|---|---|---|
> | `wikidata_qid` | string | nullable; `Q` followed by digits | The Wikidata item, stored as the QID itself (`Q160149`), never as a URL (identity is never a source URL). Null ⇒ none known (Q20). |
> | `wikidata_qid_set_by` | enum `matched` \| `curator` | nullable | Null ⇒ never set. `matched`: the matcher found exactly one candidate. `curator`: set by hand, **including set to none** (a null QID with `curator` is the curator saying "there is none", and the matcher never fills it) (Q21). |
>
> **A work's QID is matched only by the holding museum's identifier** on
> Wikidata (the Art Institute's `P4610`, Google Arts & Culture's `P4701`), read
> from the work's source URLs, never by title: a generic title cannot be told
> from another work with the same name. Two sources naming different items is
> ambiguous and stores nothing. **An artist's QID** is the creator (`P170`) of
> their matched works when that is one item; otherwise a name search whose
> candidates are narrowed by agreeing birth and death years, accepted only when
> exactly one remains. **The matcher fills only empty, never-curated identities**,
> so it is idempotent and a correction stands. No uniqueness is enforced: two held
> works naming one item is a duplicate for the curator to see, not a write to refuse.
> An artist is the exception: the matcher never gives one item to two artists, and
> reports the second as ambiguous.
>
> **The server runs the matcher** (#252, `build-plan-artist-identity-and-facets.md`
> Chunk 01), on the topic sweep's thread before each topic pass
> (`topic_sweep.py`). The sweep runs at start, on every acceptance and QID change,
> and daily, so an artist an acceptance mints is linked by the next pass with no
> command run, and the topic pass that follows gives their works their movements.
> **An unmatched work or artist is asked about again only when what it would be
> asked with has changed or the sweep's interval (a day) has passed**: a work's
> museum identifiers; an artist's name, birth and death years, and the QIDs of
> their works (`MatchMemory`, per process, not persisted). A record is read again
> under the store's lock before it is written, and left for the next pass if its
> identity is no longer open or its inputs moved while the registry answered. A
> registry that cannot be asked writes no work if it fails among the works'
> questions; part way through the artists' name searches, the artists decided
> before it are written and remembered and the rest are asked next pass, so a
> registry that throttles at the same point every pass still makes progress. A
> shutdown stops a pass between name searches. Either way the topic pass still
> runs (not after a shutdown). A curator's artist QID is checked against the other
> artists again under the store's lock, as it is written, since the matcher may
> have given that item away while the registry checked it.
> `python -m arrt.identify` runs the same matching with no
> memory, with the server stopped, for the full list of ambiguous and undated names.

### Artist

Separated from Artwork so the label can render nationality and lifespan without
re-parsing a blob, and so two works by the same artist agree.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | string | required | Display name, e.g. "Charles Demuth". |
| `nationality` | string | nullable | As the holding institution printed it, which is prose and not always a demonym — e.g. "American", but also "North coast, Peru". |
| `display_nationality` | string | nullable | The short form the e-paper label sets, e.g. "Russian". Falls back to `nationality` when unset. |
| `born` | integer | nullable | Year only. |
| `died` | integer | nullable | Year only. |
| `lifespan_text` | string | nullable | Fallback free text when `born`/`died` cannot be parsed, e.g. "active 1620s". |
| `biography` | text | nullable | |
| `family_name` | string | nullable | Which part of the name is the family name — the part the e-paper label leads with, e.g. "Katsushika" for Katsushika Hokusai. |
| `given_name` | string | nullable | The rest of the person's name, e.g. "Frank Lloyd" for Frank Lloyd Wright. |

> Directly replaces the 2024 `artist_details` blob
> (`"Charles Demuth\nAmerican, 1883–1935"`), which `metadata.py` re-parsed with
> regex on every read. The parsing logic is preserved — it moves to ingest time
> and runs once. **Q9.**
>
> **The two name parts are stored rather than derived, added 2026-08-11.** The
> e-paper label leads with the family name, so something has to
> know which part that is, and no rule over `name` can say: the 31 seeded artists
> alone break last-word ("Frank Lloyd Wright"), first-word ("Georgia O'Keeffe")
> and Western order ("Katsushika Hokusai"), and one of them is a culture rather
> than a person. Both are nullable and the two ways of being null are the same
> fact downstream — the label falls back to `name`, unstyled. Supplied for the
> seeded corpus by a written table (`arrt/src/arrt/seed/names.py`), never by a
> heuristic; `library/sources/artic.py` documents its own surname guess as unreliable.
> Nothing derives one part from the other, and nothing derives `name` from them.
>
> **`display_nationality` is the same decision one field over, added 2026-08-13.**
> `nationality` carries what the institution printed, and on this corpus that
> includes "Born Moscow (formerly Russian Empire, now Russia)" — a biography line
> more than twice the panel's width, which no layout rule can rescue. The label
> needs a short form and the catalogue is where a curator decides one. It is a
> *display* form and not a correction: the long string stays, because it is the
> provenance, and the short one is typography. **Nothing derives it** — a rule
> that turned that clause into "Russian" would be inventing a fact about a person,
> which is exactly what the name table exists so that nothing does. Null means the
> label uses `nationality` unchanged, so a record nobody has shortened reads today
> as it read yesterday.
>
> **[DECISION: this is content, not geometry, and the norm it sits next to is
> "A display device renders its own label, and the label travels as metadata"
> (`project-preferences.md`).]** That norm names its own violation shape —
> "curation growing a field" — so growing one here needs the applicability
> recorded rather than assumed. It conforms: what is stored is a curator's
> editorial judgement about a *record* ("Kandinsky is just Russian by any
> reasonable definition"), which is the same kind of fact as the name split
> beside it, and no panel dimension is consulted to produce or to store it. The
> panel's width is what *prompted* the question; it is not what answers it.
>
> **What a non-panel device gets, stated because the norm names one.** The
> manifest builder resolves the fallback, so a device drawing into a mat area
> receives the short form for the four records that have one and the institution's
> prose for the other 22 — it never sees both. That is the deliberate reading: the
> short form is the better label at any size rather than a concession to a small
> panel, so a roomier device has nothing to gain from the long string. **If that
> ever stops being true** — a device whose label is read at 18 inches, where the
> provenance clause is worth its room — the change is to carry both strings in the
> manifest and let the device choose, which is the shape this decision is
> deliberately not taking yet.

### Source

A place an artwork can be obtained from. Many-to-one with Artwork: the same work
may exist at several institutions, and a broken source does not break the work.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `artwork_id` | UUID | FK → Artwork, required | |
| `url` | string | required | Where this work can be *found* — the provider's own page or object record, which is what a curator follows to check provenance and what both surfaces publish. An attribute of the source, never the identity of this row. **It is not necessarily fetchable, and nothing may treat it as a fetch target.** For a provider serving tiles the pixels live at an image service the object's address does not name; getting from one to the other is a question only the provider can answer, so it is asked at fetch time rather than stored — see `acquisition_method`. |
| `provider` | string | required | e.g. `artic`, `google_arts`, `gallery_site`, `prize_site`, `artist_portfolio`, `http`. Open vocabulary — the contemporary web has no fixed provider list. |
| `source_class` | enum | required | `institutional` \| `contemporary_web`. The load-bearing distinction; see below. |
| `acquisition_method` | enum | required | `dezoomify` \| `direct_http` \| `api`. Determines the fetch path. **Amended 2026-08-04: it selects the path, and for `dezoomify` a resolution step runs first.** The earlier wording read as "the recorded URL is the fetch target, and this says how" — which is what the fetch path implemented, and it meant no Art Institute source could ever be acquired: those record the object's API link, and the tile fetcher declines it along with every other dezoomer. The step is not stored because it is derived from a base the museum advertises in its own responses, so a copy would go stale the day the institution moves its image service. A provider whose recorded URLs the fetcher already reads (Google Arts & Culture) needs no resolver and gets none. **`api` has no producer and no fetch path as of 2026-08-03**: the one museum client in the product resolves to tiled URLs, so nothing records it, and acquisition refuses it by name rather than guessing at a shape no response has ever exercised. The value is kept because a provider serving images through an API rather than a tile grid is a real thing this model should be able to say — building the path belongs with the provider that first needs it. |
| `rights_status` | enum | required | `public_domain` \| `in_copyright` \| `unknown`. |
| `is_primary` | boolean | default false | Which source was actually used for the held original. |
| `confidence` | float | nullable | Carried from `CandidateImage.confidence` at acceptance. |
| `selection_rationale` | text | nullable | Why this source was chosen as primary. Carried from `CandidateImage`. **Q10.** |
| `last_fetch_status` | enum | nullable | `ok` \| `partial_tiles` \| `failed`. `partial_tiles` is a normal dezoomify outcome, not an error. **Keeps these three values** (wave 2b): the finer outcome is the column below, and this one is always written from it (`FetchOutcome.fetch_status`), because an older release reads this column as `FetchStatus(value)` and would fail on a new word. |
| `last_fetch_outcome` | enum | nullable | *Added in wave 2b (2026-11-20, Chunk 32), widened onto an older file on open, shape generation unchanged.* `ok` \| `partial_tiles` \| `none_held` \| `unasked` \| `faulted` \| `link_gone` \| `failed` (`FetchOutcome`, `arrt/src/arrt/persistence/records.py`): what the last fetch said, finer than the status beside it. Null on a row from before it, which reads as `failed` unclassified. One fact in two columns: every outcome but `ok` and `partial_tiles` has status `failed`, and the enum's own mapping is the only rule joining them. A release from before ignores it. |
| `last_fetched_at` | datetime | nullable | |

> **Q6.** Multiple sources per work is what makes re-acquisition robust when an
> institution reorganises its site.
>
> **`source_class` is the field that carries the 2026-07-19 scope expansion.** The
> two classes have almost nothing in common operationally:
>
> | | `institutional` | `contemporary_web` |
> |---|---|---|
> | Resolution | gigapixel via IIIF tiles | web JPEG, often ≤2000px |
> | Metadata | structured API | scraped, partial, or absent |
> | Rights | usually public domain | usually in copyright |
> | Fetch path | `dezoomify` | `direct_http` |
> | Rate limits | published, throttled | unknown, per-site |
>
> Modelling this as one undifferentiated `provider` string would push the
> difference into conditionals scattered across the acquisition code. Making it a
> column means the pipeline can branch once, and the review grid can show the
> curator which kind of thing they are looking at.

### Original

The acquired master image. Upstream, expensive, device-independent — the half of
the art tree that rsync carries and git does not.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `artwork_id` | UUID | FK → Artwork, required, unique | One held original per work. |
| `source_id` | UUID | FK → Source, required | Which source produced it. |
| `relative_path` | string | required | Path **relative to `ART_ROOT`**, never absolute. |
| `width` | integer | required | |
| `height` | integer | required | |
| `byte_size` | integer | required | Zero-byte files are a known failure mode; see Constraints. |
| `content_hash` | string | required | Identifies the bytes; lets a rendition detect a stale parent. |
| `fetch_status` | enum | nullable | How the fetch that produced *these bytes* ended — `ok` or `partial_tiles`. Read by constraint 16. Null means the row predates the column. |

> **Why `fetch_status` is stored when `display_fit` was removed (added 2026-08-04).**
> The note below argues that a *verdict* must not be stored, and a reader arriving
> at this row is owed why the same argument does not retire it. It is the same
> distinction `width` and `height` sit on: `display_fit` is a judgement about a
> deployment's panel, and it goes silently wrong when the TV changes; `fetch_status`
> is a **fact about an event that already happened** — this file came back with
> gaps, or it did not — and no later change to any deployment can make it untrue.
>
> **It cannot be derived, which is the other half.** The obvious derivation is
> `Source.last_fetch_status` for the source named by `source_id`, and it is wrong:
> that column holds the source's *most recent* attempt, not the attempt that
> produced the held bytes. One failed re-fetch overwrites it to `failed` while the
> held original — protected by staging — is still the complete image from before.
> A guard reading it would then see "held quality: failed", conclude anything is an
> improvement, and let a partial overwrite a complete master, which is the exact
> defect constraint 16 exists to prevent.
>
> `failed` is not among the values. A failed fetch produces no bytes to record, so
> no Original can carry it.

> **`display_fit` is NOT a column — it is derived (decided 2026-07-20).** It was
> previously stored here, computed once at acquisition. That became wrong the moment
> panel geometry became a *deployment value* rather than a constant: whether an
> original is adequate depends on the artwork box, the artwork box depends on the
> panel and mat configuration, and this product must run on whatever Frame someone
> owns. A verdict computed at acquisition is a stored judgement about a machine the
> curation plane does not own, and it goes silently wrong the day the TV changes.
>
> `width` and `height` above are panel-independent **facts** and remain stored. The
> **verdict** is computed from `(width, height, panel geometry, mat configuration)`
> by one service-layer function, which both the review grid and the renderer call.
>
> **This preserves the real intent of the old constraint 12** — "keep the resolution
> policy in one place instead of implicit in each renderer" — using the ratified
> service-layer norm (`architecture.md` § Direction) rather than using storage to do
> it. Same guarantee, no value that can drift. Consistent with the readiness and
> re-search decisions: derived state cannot disagree with what it is derived from.
>
> **Values:** `native` (source ≥ artwork box; downscaled to fit) · `matted_small`
> (source smaller than the box; pasted at native size, so the mat is simply larger)
> · `below_floor` (would render smaller than the configured minimum wall size).
>
> **There is no `upscaled` value.** The pipeline never upscales — `image.thumbnail()`
> already never did, and "acquisition at gallery resolution" is a product promise.
> Upscaling is the one option that actively misrepresents quality: it converts an
> honest "this image is small" into an apparent rendering fault. A declared state
> with no producer is the same defect the re-search review flagged, so the value is
> removed rather than reserved.

> **Landed (waves 4b and 4e, 2026-10-08 and 2026-10-09; `re-architecture.md`).**
> The derived `display_fit` verdict above is judged against the Library's quality
> profile (§ Quality profile), in pixels and naming no device, by
> `library/services/quality.py`: `meets_minimum` or `below_minimum`, and none when
> a size is unknown. `native` and `matted_small` are retired with the box they were
> judged against. Programming judges a work against each wall's reported screen
> (`programming/adequacy.py`; § Reported screen), and the Player composes and
> does not judge. The paragraphs above stay as the record of why the verdict is
> derived.

### FactLookup

What was last asked, for one work or one artist, to fill its empty facts (§
Artwork, Filled facts). Added 2026-12-23, table `fact_lookups`. **It makes a second
pass free**: a question is put again only when the work's item is another one, a
source of it is one whose record was not read, or after 180 days.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `subject_id` | UUID | PK | The Artwork's id or the Artist's. No foreign key, since it is either; a row outliving its subject is never read. |
| `looked_at` | datetime | required | When the last answer was written down. |
| `wikidata_qid` | string | nullable | The item Wikidata (and Wikipedia, through it) last answered about. Null ⇒ not asked. |
| `sources` | JSON array of URLs | nullable | The work's sources whose museum's record was read: its own picture's, and since 2026-12-24 the others'. Null ⇒ none. |
| `had` | JSON array of field names | required | The facts known to have held a value. One of them found empty was emptied by someone, and is never filled again. A fact typed and taken out between two passes is not known to have been there. |
| `from_item` | JSON object, field name to value | nullable | What was learned through `wikidata_qid`, as it was written, so that it can be told from what a person wrote and taken back when the item is corrected (§ Artwork, Filled facts). Null ⇒ nothing. Added 2026-12-24. |

### ReplacedOriginal

> **Library-owned, in the catalogue file** (table `replaced_originals`, added
> 2026-12-29 for `upgrades.md` § What is built). A new table, so no migration was
> needed; a work replaced before it has no row.

The image a work held before the one it holds now, so a replacement can be undone.
**One a work, not a history**: the next replacement takes its place, and going back
makes the two change places, so going back twice changes nothing.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `artwork_id` | UUID | PK, FK → Artwork | One row per work. |
| `source_id`, `relative_path`, `width`, `height`, `byte_size`, `content_hash`, `fetch_status` | | as in Original | The image as its Original recorded it. `relative_path` is never the held Original's: a file replaced in place could not be gone back to. |
| `replaced_at` | datetime | required | When it stopped being the one held. |

A row is written when a whole held image is replaced by one with other bytes. An
image with missing tiles is not kept, nor one whose file is gone. **Its file goes
when its row does**, but for a file acquisition did not name itself: one the 2024
library brought may be the only copy there is, so it stays on the disk with no row.

### AcquisitionQueue

> **Library-owned, in the catalogue file** (table `acquisition_queue`, added
> 2026-10-02 for #167). A new table, so `CREATE TABLE IF NOT EXISTS` reaches a
> file written before it and no migration was needed.

The acquisition queue's memory of each accepted work it has started on and not
finished (Q31 to Q35). A row is written when the queue first attempts a work, or
when a curator asks for a Retry, and deleted when the work has been fetched and
prepared. So the table holds only the works still owing something:

- **No `Original` and no row**: the work has not had its first turn.
- **No `Original` and a row**: it has been tried and failed, or the queue gave up.
- **An `Original` and a row**: it was fetched and still owes its preparation
  (which failed, or the process stopped between the two), or a Retry named a
  source to fetch it again from. The next attempt prepares without fetching,
  unless a source was named.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `artwork_id` | UUID | PK, FK → Artwork | One row per work. |
| `failures` | integer | required, default 0, ≥ 0 | Attempts that failed in a row since the last success or Retry, **under the retry rule of the last one** (since wave 2b, 2026-11-20): a failure under a different rule than the one before starts it again at 1 (`AcquisitionQueue._record_failure`). The retry schedule and "gave up" (four) are read from it (Q32, Q34). No migration: a row an older release wrote reads by the `outcome` it carries, and one already given up by a count that other rules raised stays given up until a Retry, since nothing recorded tells it apart. Failures that alternate between could-not-be-asked and a scheduled failure are never given up: each scheduled one is retried after an hour. |
| `next_try_at` | datetime | nullable | When the work may next be tried (Q32). Null means now, or never once the queue has given up; `failures` says which. |
| `detail` | string | nullable | Why the last attempt failed, in the words acquisition or preparation gave (Q33). |
| `source_id` | UUID | FK → Source, nullable | The source the next fetch must use, when a Retry named one (Q35). Cleared once a fetch from it has been made. *(Since 2026-12-29)* a Retry that names none keeps it, for a work that holds an image: that fetch is what is being retried. **The image held is prepared before the fetch**, since naming a source replaces a row that may have owed that; and a start that finds the work owing a preparation makes this row due again, whatever it was waiting for, or a source that never answers would keep the work off every wall. Where the held image's own file is gone, a start puts the fetch of that in this row's place. |
| `outcome` | enum | nullable | *Added in wave 2b (2026-11-20, Chunk 32), as are the three below; each widened onto an older file, shape generation unchanged.* The last failed fetch's `FetchOutcome`. With `plugin`, it decides when the work is tried again (`RETRY_RULES`, `arrt/src/arrt/library/acquisition/queue.py`: `unasked` on the queue's next pass and never given up; `faulted` once Arrt next loads its plugins; `none_held` and `link_gone` settled until the work's Wikidata item changes; `failed` on the 1 h, 1 d, 3 d schedule, then given up) and the group Activity › Queue lists it under. Null on a row from before, tried on the schedule as before. |
| `plugin` | string | nullable | Which plugin said `outcome`. |
| `settled_qid` | string | nullable | The work's Wikidata item when an answer settled it (`none_held`, `link_gone`): the settled rule reads it against the work's item now. |
| `failed_at` | datetime | nullable | When the last failure was recorded, the give-up included; cleared by a Retry; the row goes with a success. Null on a row written before the column, which the health model reads as "not recorded" and never guesses (`failed_fetches.age_unknown`). |
| `failure_kind` | enum | nullable | *Widened onto an older file, shape generation unchanged.* What kind of failure the last one was (`FailureKind`, `arrt/src/arrt/persistence/records.py`: the source could not be reached, refused, had nothing there or failed (HTTP 4xx, 404/410, 5xx), the image was too large, empty or unreadable, its address was refused, it redirected in a way the transport does not follow, the bytes could not be written to this server's own folder, its tiles failed or timed out, no fetch path or source or primary, preparation failed, or something unexpected). A direct fetch's kind is named only by a match on what was raised and where (`direct.py`): a failure no rule names, a fault of this server's own code or wiring among them, is `unexpected`, never `unreachable`). Set only when `outcome` is null or `failed`, the failures the schedule retries: a classified outcome is its own group already. Activity › Queue groups such failures by kind and `plugin` (`KIND_CAUSES`, `queue.py`), so works whose words differ only in an address or a size are one cause. It never decides when a work is tried again; `outcome` does. Null on a row from before the column, or one a later release wrote a kind into that this one does not know: grouped by its words, as before. A release older than the column, run after a rollback, leaves the value of a failure it rewrites as it was, since its upsert names the columns it knows; the value is read only for grouping. |

| `better_only` | boolean | required, default false | *Widened onto an older file, shape generation unchanged (2026-12-29).* The fetch `source_id` names was asked for as a better scan of the image held: it replaces that image only if it is whole and longer on its long edge (constraint 16). Set only with `source_id`, and cleared with it, so it holds over a failed try, a restart and a Retry that names no source. |

> **What counts as a failure.** A fetch that records one (`Source.last_fetch_status
> = failed`), a refusal about the work itself (no source, or several and none
> primary), or a preparation that refuses. A fetch that comes back with gaps
> (`partial_tiles`) is an image and counts as acquired. A deployment fault (a
> short disk, no dezoomify-rs, a provider with no resolver) is not a failure of
> the work: the queue pauses and the row is unchanged.

### Rendition

A derived output. **Regenerated, never transported.** *(Wave 4g, 2026-10-10:
this read "a derived, device-specific output" while the server composed the
`tv_display` canvas. Every kind left is device-independent.)*

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `artwork_id` | UUID | FK → Artwork, required | |
| `kind` | enum | required | `thumbnail` \| `wall_preview` \| `presentation_master` (`tv_display` until wave 4g, 2026-10-10; a startup migration deleted its rows, and the `wall_preview` rows with them). A `presentation_master` is the Original, upright and unmatted, capped at 7,680 px on its long edge, JPEG at quality 95: the device-independent image a Player composes from (re-architecture wave 4). Its target is the cap, so a work keeps one row however its Original changes; it records the rule it was made by (`MASTER_RULE`: cap and quality) in `layout`, so a changed rule makes it owed again; it is made by `prepare()` and backfilled at startup for every accepted work with none recorded from its Original by today's rule (**added 2026-10-08, wave 4b**). Since wave 4g it is what readiness rests on: a work with no master, or one whose file cannot be read, is `no_rendition`, and one made from an earlier acquisition is `stale_rendition`. Transported to Players by hash, which conforms under the 2026-09-30 ruling in § Direction. A `thumbnail` is the work itself, drawn from the Original, for a library tile; a `wall_preview` is the work at the size the Work page draws, drawn from the Original with no mat (until wave 4g it was the `tv_display` canvas, downscaled). **`wall_preview` was added and `thumbnail` stopped being drawn from the canvas 2026-10-07** (ruling 7, `ia-proposal.md`: tiles show the work at its own aspect). **`label` was removed 2026-07-20** — see below. |
| `target_width` | integer | required | e.g. 3840 for the TV canvas. |
| `target_height` | integer | required | e.g. 2160. |
| `relative_path` | string | required | Relative to `ART_ROOT`. |
| `source_content_hash` | string | required | The `Original.content_hash` this was rendered from. Mismatch ⇒ stale ⇒ regenerate. Since wave 4g every row is drawn from the Original, so this answers whether any row is current; until then a `wall_preview` drawn from a `tv_display` canvas also carried the Original's hash (invariant 4). |
| `generated_at` | datetime | auto | Refreshed on upsert. Until wave 4g it was load-bearing: the only column that moved when a `tv_display` canvas was redrawn at the same path from the same Original, which made a stale `wall_preview` of it detectable (invariant 4). No row is drawn from another row now. |
| `content_sha256` | string | optional, indexed | *(Added 2026-09-30, wave 2b.)* The SHA-256 of the file's bytes: the render's identity once it is served, at `/media/sha256-<hex>`. The catalogue service hashes the file itself when the rendition is recorded, never taking it from the caller, for the reason `source_content_hash` is read rather than accepted. Null for a render recorded before the column existed, or whose file was not there to read, and filled in the first time the Library is asked to offer it as media. |
| `byte_size` | integer | optional | *(Added 2026-09-30.)* The file's size, recorded with the hash so a manifest can state it. |
| `layout` | string | optional | *(Added 2026-10-02, #189.)* For a `presentation_master`, the rule it was made by (`MASTER_RULE`), as above. *(Wave 4g, 2026-10-10: what follows described the `tv_display` canvas, which is gone; the column stays for the master.)* For a `tv_display` canvas, the geometry and drawing rule it was composed with: the panel and artwork box in pixels and the compositor's rule name (`compose.layout`). Answers Q42. A canvas whose layout is not the one this deployment composes with now is recomposed, and at startup the acquisition queue is given a preparation for each such work; the old canvas stays on the wall until the new one is recorded. Null for a thumbnail or wall preview, and for a canvas recorded before the column existed, which counts as out of date. Goes with `tv_display` in wave 4. |
| ~~`mat_hex`~~ | string | dropped | *(Dropped in wave 4g, 2026-10-10, by `retire_television_canvases`; the colour rides each wall's feed.)* *(Added 2026-10-03, #183.)* For a `tv_display` canvas, the mat colour it was painted in. A canvas whose `mat_hex` is not the work's current mat is not current and is recomposed by the next preparation, so a mat recorded before its canvas was redrawn (a crash or failed redraw between the two) cannot leave the old colour on the wall. Null for a thumbnail or wall preview, and for a canvas recorded before the column existed, which counts as out of date. Goes with `tv_display` in wave 4. |

> **Q8.** Geometry is *columns*, not a filename suffix. The 2024 design encoded
> it as `_w648_h480` in the filename, which is why the recovered catalogue points
> at a panel that no longer exists. Carrying `source_content_hash` is what lets
> staleness be detected rather than assumed — the 2024 code cleared TV state
> whenever it regenerated an image, which is the same intent expressed
> imperatively and only at one site.

> **`kind = 'label'` removed 2026-07-20 (Critic R-2).** A label Rendition carried
> `target_width` 1448 / `target_height` 1072 — the geometry of one specific e-paper
> panel — in the **curation catalogue**. That is the precise thing this artifact's
> third Direction norm forbids, and `_w648_h480` is the anti-pattern that norm
> cites. Moving geometry from a filename suffix into columns fixed the *encoding*
> and left the *ownership* violation intact, which is why it survived a norm
> written to catch it.
>
> Labels are rendered **on the display plane** from the label fields carried in the
> theme manifest (decided 2026-07-20). The panel's geometry lives with the plane
> that owns the panel, and the catalogue no longer knows a panel exists.
>
> What remains here is correct: `tv_display` at 3840×2160 is a property of the
> *artwork's presentation*, not of a device — any 4K display shows it, and the mat
> is composed against that canvas. `thumbnail` is device-independent by definition. `wall_preview` is a copy of whatever `tv_display` is, so it is exactly as device-specific as that.
>
> **Reversed 2026-09-30 (effective at wave 4; `re-architecture.md` § Compositing
> moves to the Player).** The paragraph above held only while there was one
> screen. A 1920×1200 LCD, a portrait monitor, or a caption set in the mat (which
> needs the mat sized for the caption) each need a different canvas. So
> `tv_display` is device-specific after all, and this is the `label` removal above
> repeated one level down. Target: `kind` gains `presentation_master`, which is
> device-independent, capped, unmatted, and served by hash to Players.
> `tv_display` is removed, and its producers (`library/acquisition/compose.py`, the
> `TV_PANEL_*` and `MAT_*` settings on the server) move to or are rebuilt on the
> Player. `thumbnail` is unchanged; `wall_preview` goes with `tv_display`, since what a wall shows is then the Player's to compose.
>
> *(Landed in wave 4g, 2026-10-10, with one difference: `wall_preview` stayed,
> drawn from the Original with no mat, because the Work page still needs a
> sharp picture of the work. `compose.py` is deleted, and the server's
> `TV_PANEL_*`, `MAT_WIDTH_INCHES` and `MAT_BOTTOM_WEIGHT` are no longer read;
> the Player reads them under the same names. The mat-colour engine's own
> `MAT_*` settings stay the server's.)*

### MatColor

Separate from Artwork because it is a *judgement* with provenance, and because
regenerating it costs money.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `artwork_id` | UUID | FK → Artwork, required | |
| `hex_rgb` | string | required | e.g. `#27285b`. *(Floor added 2026-10-03, #183.)* No darker than CIE L\* 15 (`MAT_LIGHTNESS_FLOOR`). `CatalogueService.record_mat_color` refuses one; the store itself does not check, so rows written before the floor remain. The seed does not carry a 2024 colour below it, or one the work has worn before. A current colour below it predates the floor: preparing the work chooses again, and at startup the acquisition queue gets a preparation for each work holding a presentation master with such a mat, or with none. *(Wave 4g, 2026-10-10: this read "redraws the canvas" and "holding a canvas"; nothing is drawn on the server now, and a mat change rides each wall's feed.)* |
| `lab_l`, `lab_a`, `lab_b` | float | nullable | Preserved when the model returns them. |
| `reason` | text | nullable | The model's stated rationale. |
| `method` | enum | required | `vision_model` \| `dominant_color_fallback` \| `manual` \| `derived`. `manual` is a person's colour, typed or a one-press preset; `derived` is the dominant-colour derivation asked for by a person, kept apart from `dominant_color_fallback`, which is the same derivation taken because the model gave no usable answer *(`derived` added 2026-10-16, #91)*. |
| `model_id` | string | nullable | e.g. the OpenRouter model slug. Which model chose it. |
| `is_current` | boolean | required | Superseded choices are retained, not overwritten. |
| `chosen_at` | datetime | auto | When this choice was made. **Added 2026-07-27 at build.** |

> **`chosen_at` was a gap this artifact's own purpose exposed.** The field list
> had no timestamp, while the paragraph below required the history to be
> reviewable and reversible — and "which colour did the new model replace" has no
> answer in a set of rows with no order. Every sibling entity already carries its
> instant (`Source.last_fetched_at`, `Rendition.generated_at`,
> `Artwork.created_at`); this one was simply missed.

> **Q7.** History is kept deliberately: mat quality is the product's subjective
> quality bar, the 41 hand-tuned legacy colours are the regression corpus, and
> "the new model picked a worse colour" must be answerable and reversible.
> `method` matters because `image_utils.get_mat_color` silently falls back to a
> darkened dominant colour when the model fails — today that fallback is
> invisible in the data.

### Theme

> **Programming-owned from 2026-09-30** (`re-architecture.md`). A theme is Programming's, and can become a **smart theme** (the re-architecture's smart playlist; **not built**): a rule over Library facets and Programming tags, plus manual additions and exclusions (see § Entities the re-architecture added). Its tables stay in the one catalogue file for now, because the store split is not a requirement (the owner, ruling 9 of 2026-11-19). The contract's `playlist` field is where a wall's feed names the theme; the field keeps its name until the contract's next breaking version (ruling 1 of 2026-11-19).

The curator's unit of intention. What "per-user preferences" resolved to — a
naming and grouping concept, not an accounts concept.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | string | required, unique | e.g. "American Modernists". |
| `description` | text | nullable | |
| `created_at` | datetime | auto | |
| `is_default` | boolean | not null, default false; at most one true (partial unique index `themes_one_default`) | Whether new works join this theme (Q16). Written only by *make default*, which moves the mark in one transaction, so a rename or any other update cannot clear it. A theme carrying it cannot be deleted; renaming it keeps it. *Built 2026-10-01.* |
| `is_hidden` | boolean | not null, default false; set at creation, never changed | A **selection**: works the curator hung on one wall by choosing them (`DisplayService.hang_selection`). Left off the Themes index and every theme picker (`survey_themes`, `theme_counts`); a wall hanging one reads as *a selection*. Its name is made up (`Selection for <wall> (<id head>)`) because names are unique. *Built 2026-10-07, `build-plan-walls-work-and-trust.md` Chunk 04.* |
| `cover_work_id` | UUID | nullable | The work that stands for the theme. Must be in the theme and not archived when set; cleared when that work leaves the theme or is archived (restoring it does not bring the cover back). |
| `arranged_by` | enum? | `year` \| `school` \| `subject` | *(2026-12-29.)* What the theme **keeps itself in order by**. Null ⇒ by hand, the order the curator gave it. |
| `holds_all` | boolean | not null, default false | *(2026-12-29.)* Whether every work in circulation belongs in it, beside the theme the work was sent to: each joins as it is accepted or restored, and at a start, unless a curator took it out (**ThemeRemoval**). Set where a theme is made with an order, which holds the whole collection; cleared by choosing *By hand*. |

> **A theme that keeps itself in order** *(the owner, 2026-12-29: an arranged show
> "keeps itself up to date")*. Its positions are derived from the Library's facts
> (`programming/arranging.py`, the one rule for what is proposed, made and kept) and
> are written again whenever a fact of one of its works changes, a work joins or
> leaves, or the server starts; nobody moves a work in it by hand, and a request to is refused in
> words that say how to end the arrangement. Works stand in groups, one group for an
> order by year; groups follow one another by the middle year of their works; a
> group's works stand by year, then title. What is unknown goes last: a work with no
> year in its group, a group with no years, then the works no group takes. A work in
> several schools stands in the one most of the theme's works are in. The builder's
> rules, told to the owner and not objected to: hanging one sets the wall's `shuffle`
> to false, and another wall setting may be chosen after.

> **A selection is a theme with a flag, not a new kind of source** *(the owner
> confirmed the decision, 2026-10-07)*. The manifest, the readiness facade, the
> directive and `ThemeAssignment` already work through themes, so a hidden theme
> changes two listing filters where a new source would change every reader of
> `theme_assignments`. It hangs "until changed": hanging anything else on the wall
> replaces it. **A selection lives only while it hangs**: when a wall stops
> hanging it (another theme or selection hung there, or the wall taken down) and
> no other wall hangs it, it and its memberships are deleted
> (`Themes.retire_selection`, `programming/themes.py`), in the same transaction as the change. Nothing
> can name one afterwards, so it is refused as a Get's destination and as the
> default theme (`get_listed_theme`). History needs no row: a hang event carries the
> selection's id and name itself. *(Until 2026-10-08 a selection that hung nowhere
> was kept, one hidden row per hang for good; the wave-1 review found it.)*

> **The default theme** *(the owner's ruling 8, 2026-10-01: "There should be a
> default 'all works' theme")*. Every work the Library announces as accepted joins
> it, at the end of its order, once (see **DefaultThemeOffer**), unless the Get it
> came from named another theme (`DiscoveryRun.destination_theme_id`, 2026-10-02),
> which it joins instead. With no theme
> marked, an acceptance joins nothing and still succeeds. The owner's existing
> *All works* is marked by migration: on a file holding works but no offers (one
> written before this field), the theme named *All works*, ignoring case, is
> marked if no theme already is. A catalogue without one gets no default until
> the curator makes one, from the Theme screen or `art_theme(action='make_default')`.

> **A theme is global, and hanging it is a separate act** *(ruled by the operator
> 2026-08-12)*. This entity carried `is_active` until that ruling — a boolean that
> could only mean "active on the one television", which is the single-wall
> assumption written into the noun. Activation now lives on **ThemeAssignment**
> below. Two walls may hang the same theme, and that requires no duplication,
> which is the property the boolean could not have.
>
> **Built 2026-08-12.** The column and the `themes_one_active` partial index are
> gone from the schema and are dropped from files already on disk — the first
> column this catalogue has ever removed. What hangs where is a
> **ThemeAssignment** row; Constraint 1 records how it is enforced and by which
> layer, and `architecture.md` § Components records the migration mechanism that
> took the column away.

### ThemeMembership

> **Programming-owned from 2026-09-30** (`re-architecture.md`). `artwork_id` is a foreign key across the seam today. The target holds it as an opaque work id that may fail to resolve, and the Library's `work.archived` event, not a join, is what removes a work from rotation.

Join entity. Explicit rather than implicit so ordering can be curated.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `theme_id` | UUID | FK → Theme, PK part | |
| `artwork_id` | UUID | FK → Artwork, PK part | |
| `position` | integer | nullable | Curator-defined order, dense from zero. Null ⇒ the curator has said nothing about where this work goes, and it sorts after the placed ones. Reachable only by asking for it on a *move* — an add places the work. In a theme with `arranged_by` it is worked out, never chosen. |
| `added_at` | datetime | auto | |
| `placed_in` | string | nullable | *(2026-12-29.)* The group Ask put the work in, in a theme kept in order by school or subject. **Ask's judgement for this theme alone, never written to the work**: a recorded school wins over it, and choosing another order forgets it. |

> **Q1.**

> **The column holds a place in the order; every caller states an *index* and the
> service computes the column.** Recorded 2026-08-12, when the Theme screen's reorder
> was built and the existing one turned out never to have worked downward; completed
> the same day by the operator's ruling on #132, which brought `add_to_theme` into
> line after Critic review found the reorder still wrong for every theme the product
> could actually build. `add_to_theme` and `move_in_theme` both insert at the index
> and renumber densely around it, so the index a surface reads off the list it was
> handed is the index it can send back — which is what makes a ↓ button possible at
> all. Writing the number and stopping left the moved row tied with its neighbour,
> and `list_memberships` breaks a tie on `added_at`, so the older row won and nothing
> appeared to happen.
>
> **An add therefore places the work**, at the end unless it says otherwise, and the
> renumber on a move spans the whole listing rather than its placed prefix. Both
> exist to keep the list a surface renders and the list the service renumbers the
> same list; a null position survives as something a curator can ask for on a move
> and as something no add produces. Reasoning is in `api-contract.md` § the theme
> routes.

### DefaultThemeOffer

> **Programming-owned.** `artwork_id` is an opaque work id with no foreign key,
> the shape `architecture.md` seam rule 3 asks of every new reference across the
> seam.

> **Since 2026-10-02 the offer is of the work's destination**, the theme its Get
> named (`DiscoveryRun.destination_theme_id`) or the default when none was named.
> The table keeps its name: renaming one is a written migration that buys
> nothing. A work whose named theme was deleted before it was accepted joins no
> theme and is recorded as offered all the same, so no start sweeps it into the
> default; the log names the work and the theme.

One row per work the default theme has been offered, whether or not one existed
to join (Q17). It is what makes the join happen once: the `work.accepted` event
is published for a restored work as well as a new one, and startup
reconciliation offers every accepted work that has no row, so without this record
a work the curator took out of the default theme would be put back by the next
restore or restart.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `artwork_id` | UUID | PK; not a foreign key | The work offered. |
| `offered_at` | datetime | auto | When. |

> **Recorded even when no theme is the default**, so that marking one later does
> not sweep in every work accepted before it. The theme a work was offered to is
> not recorded here: where the curator asked it to go is the run's
> `destination_theme_id` (Q22), and membership says where the work is now.
>
> **Back-filled once.** The migration that marks *All works* also records an offer
> for every work already in the catalogue, because those works predate the
> default and were placed by hand. The guard is what the file holds, as for every
> migration here: works present and no offers at all.

### ThemeRemoval

> **Programming-owned** (table `theme_removals`, added 2026-12-29). `artwork_id` is
> an opaque work id with no foreign key (seam rule 3).

A work a curator took out of a theme that holds the whole collection
(`Theme.holds_all`), by any of the three ways a work leaves one. Such a theme takes in
whatever it lacks each time a work is announced and at every start, so without this
record it would take that work back. **DefaultThemeOffer** cannot answer for it: that
row says a work was offered once, ever, and a work archived when the theme was made was
offered long before and never held.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `theme_id` | UUID | PK, FK → Theme, deleted with it | The theme it was taken out of. |
| `artwork_id` | UUID | PK; not a foreign key | The work. |
| `removed_at` | datetime | required | When it last was. |

A work put back by hand is a member, which is asked first, so its row is left.

### WorkExclusion

> **Programming-owned.** `artwork_id` is an opaque work id with no foreign key
> (seam rule 3). Table `work_exclusions`. *Built 2026-10-07,
> `build-plan-walls-work-and-trust.md` Chunk 04.*

*Not this one again*, **from every wall**: one row per work the curator said not
to show on any wall. Every manifest build leaves it out and names it among the
exclusions with reason `kept_off_every_wall` (`KeptOff`,
`programming/manifest/builder.py`); every published manifest and pin naming it is
patched off when the row is written, adding nothing. Removing the row is the undo
(from the Work page), and puts the work back on every wall hanging a theme that
holds it, if it can be shown. *(Until 2026-10-10 the undo republished nothing and
the next hang carried the work; the owner ruled then that a hung theme's feed
takes additions as they happen, `build-plan-feed-follows-theme.md`.)*

| Field | Type | Constraints | Description |
|---|---|---|---|
| `artwork_id` | UUID | PK; not a foreign key | The work kept off. |
| `excluded_at` | datetime | auto | When. |

> **Not Archive.** Archive takes the work out of the Library; this changes only
> what the walls show, because S8 says "nothing else changed". The work stays
> held and in every theme. *Not this one again* **from this theme** is not a row
> here: it removes the work's `ThemeMembership` in the theme hanging on that
> wall, and patches it off the walls hanging that theme.

### AskedWork

> **Programming-owned.** Neither id is a foreign key: `work_id` is an opaque work
> id (seam rule 3), and a release that does not know this table must still be able
> to delete a wall. Table `asked_works`. *Built 2026-12-24, #425.*

The work last asked for by name (*Show now*) on a wall, one row a wall. A dark wall
opens on a member of its theme or on a work asked for by name, and its feed says
which work it opens on but not why: a work taken out of the theme while the theme
hung nowhere is in the feed in the same way, and must not open the wall.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `wall_id` | UUID | PK; not a foreign key | The wall. |
| `work_id` | UUID | required; not a foreign key | The work asked for. |

**The row says nothing alone.** It is read against the wall's feed, and counts only
while the feed carries the work, the theme does not hold it, and its slot is still to
come (`FeedPublisher._asked_for`, `schedule.build`'s `asked_for`), so a row left
after the work was shown changes nothing. Another *Show now* replaces it, and taking
the work out of the theme the feed is of removes it, as deleting the wall does.

### Showing

> **Programming-owned.** Neither id is a foreign key: `work_id` is an opaque
> work id (seam rule 3), and a wall removed keeps the fact that a work was shown
> on it. Table `showings`. *Built 2026-10-15, `build-plan-shown-record.md`
> Chunk 01 (#316).*

One row per stretch of one work on one wall, kept from the Players' heartbeats
(`programming/showings.py`, written through `DisplayService.keep_showing`). It answers Q53–Q57. **A log, not a summary**: the
owner chose it on 2026-10-15, knowing it grows about 480 rows a day per wall at
the 3-minute default, because a first-and-last summary can never say what was on
a wall at an hour. Nothing prunes it.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `wall_id` | UUID | PK with `started_at`; not a foreign key | The wall. |
| `started_at` | datetime | PK with `wall_id` | When the screen began showing the work: the controller's `display_state.since`, or the first report naming it from a Player before minor 3. Never before the wall's previous showing ended. |
| `work_id` | UUID | required; not a foreign key; indexed with `last_seen_at` | The work. |
| `last_seen_at` | datetime | required | The latest report still naming it. |
| `ended_at` | datetime | nullable | When the wall reported something else: that report's `since`, or for `unreachable` the last sight. Null while it is up, or while its wall is silent. |

> **What is believed.** A report names a work only with `showing_art`, and only
> a work the wall's published feed carries when the report arrives is kept.
> Anything else on screen (a work the wall was never sent, a picture it did not
> put there, television) ends the open showing and starts none. A report older
> than the latest sight changes nothing. A Player before minor 3 sends no
> `since`, so its showing is the run of reports naming one work with no gap
> longer than `STALE_AFTER_SECONDS`.
>
> **Accuracy.** As good as the heartbeat: an HDMI wall reports a change within
> seconds. A Frame's controller also reads the set's power state and feeds this
> same record; that half is built in Arrt Player and has not been checked on a
> wall (`.prawduct/operator-verification.md`, "Display state on the Frame"), so
> how late or wrong a Frame can be after a remote-control change is not measured.
>
> **Not per-device state** (§ Direction): a showing names a place and a work,
> never a display, client or screen, and survives replacing the television.

### Wall

> **Programming-owned from 2026-09-30** (`re-architecture.md`). The forbidden list below holds harder in the target. A Player may report its geometry as a heartbeat *observation*, held by Programming. The Library never sees it, and a Wall row still never stores it.

A place where art hangs. One display serves one wall. *(Added 2026-08-12, on the
operator's ruling that themes are created globally and assigned per wall.)*

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | Stable identity, referenced across the plane boundary **by id only**, exactly as `TvBinding` already references an Artwork. |
| `name` | string | required, unique | "Living room". The curator's own word, and the noun every confirmation names — "Hang Winter in the living room". |
| `created_at` | datetime | auto | |
| `display_id` | UUID | optional, FK → Display | *(Added 2026-10-08, `build-plan-displays-and-label-outputs.md`.)* The display the wall is shown on. Null while it has none, which is an ordinary state. At most one wall per display, held by the partial unique index `walls_one_per_display` over the non-null ids. |
| `mat_mode` | enum? | optional: `none`, `proportional`, `full` | *(Added 2026-10-09, wave 4e.)* How the wall's Player draws the mat, sent as its feed's `settings.mat.mode` (§ Wall settings). Null leaves it to the Player. The values are checked by the service, because a `CHECK` on an added column would bind new files only. A curatorial choice about the room, not a fact about its screen. |
| `rotation_interval_seconds` | integer? | optional, > 0 (checked by the service) | *(Added 2026-10-13, #353; § Rotation.)* How long each work stays up on this wall: the slot length of its schedule. Null ⇒ the deployment default. |
| `shuffle` | boolean? | optional | *(Added 2026-10-13, #353; § Rotation.)* Whether the wall plays its theme in a fresh random order each cycle rather than in `ThemeMembership.position` order. Null ⇒ the deployment default. |
| `min_aspect_ratio` | real? | optional, > 0, ≤ `max_aspect_ratio` (checked by the service) | *(Added 2026-10-13, #370; § The wall's shapes.)* The tallest shape the wall shows, as width ÷ height. Null ⇒ no limit. |
| `max_aspect_ratio` | real? | optional, > 0 (checked by the service) | *(Added 2026-10-13, #370; § The wall's shapes.)* The widest shape the wall shows, as width ÷ height. Null ⇒ no limit. |
| `dark_from` | text? | optional, `HH:MM`; with `dark_until` or neither, never equal to it (checked by the service) | *(Added 2026-12-22, #425; § Wall settings.)* When the wall goes dark each night, a local time of day read in the household's `TIME_ZONE`. Null ⇒ lit all day. Widened onto older files as a null column, with no migration step. |
| `dark_until` | text? | optional, `HH:MM`; with `dark_from` or neither (checked by the service) | *(Added 2026-12-22, #425; § Wall settings.)* When it is lit again. Before `dark_from`, the dark hours cross midnight. |

*Removed 2026-10-08:* `client_id` and `output` (added 2026-10-02), which named the
client showing the wall and its output. A wall names a display now, and the
display names its client (§ Display). `migrations.walls_name_displays` carries
each assigned wall onto a display keyed `{client_id}/{output}` on the same client
and output, so every wall stays on its screen, then drops both columns and the
`walls_one_per_output` index.

*Removed 2026-10-02:* `token_verifier` and `token_issued_at`, the per-wall Player
token (added 2026-09-30). Clients replaced it; `migrations.retire_wall_tokens`
drops both columns from a catalogue that has them.

**How a wall begins and ends** *(2026-10-30, `build-plan-delete-a-wall.md`,
#391)*. The first is made by `migrations.establish_the_wall` when the file has
never had a `walls` table: a new file, or one from before walls (recognised by
`themes.is_active` too, so an interrupted first open still carries its hung
theme). A file whose `walls` table is empty opens with none, and Walls offers
*Add wall…*: almost always a curator who deleted them all, and otherwise a new
file whose first open was interrupted, which lands in the same designed state. `DisplayService.delete_wall` forgets a wall
for good, deciding each row that names it: its `ThemeAssignment` goes (a
selection nothing else hangs is retired), its `AskedWork` goes, its label outputs caption nothing, its
display is freed with the row, its pin in a draft scene goes, and its feed and
heartbeat files are removed after the commit. Its Showings, its History and an
applied scene's pins stay, as their own sections say a removed wall leaves them.
No event records the delete, as none records a theme deleted or a client
removed.

**Few fields, and the shortness is the design.** A Wall is an identity, a name,
the display it is shown on, and the presentation choices the curator made for
the room (§ Wall settings). It is not a device. The credential belongs to the
client (§ Client), and the display is a record of its own (§ Display), so a
screen moved to another client takes its wall with it.

> **This entity sits inside the catalogue, and that is a ruling against the third
> Direction norm rather than an oversight.** "Per-device runtime state never lives
> in the catalogue" exists because the 2024 record embedded `tv_content_id` and a
> `label_file` encoding one panel's geometry, which made the catalogue
> unmovable. Nothing on this table is per-device runtime state: a wall is a *place*
> and its name is a *curatorial* fact, and the assignment of a theme to it is a
> curatorial act — which is the whole reason it cannot live on the display side,
> where the curator cannot reach it.
>
> **The test the norm actually cares about is whether the catalogue survives the
> hardware, and this entity improves that answer rather than weakening it.**
> Replace the television and the wall persists, keeps its name, keeps its theme,
> and the new set binds to it — where a design that keyed assignment on a device
> would lose the curation along with the device.
>
> **What is therefore forbidden here, permanently:** geometry, network address,
> panel model, TV content ids, upload state, reachability, last-heartbeat. Every
> one is per-device runtime state and belongs to the display plane's own store or
> to the configuration both planes read. **Which display serves which wall is
> display-plane configuration** — each instance is configured with the wall id it
> renders, the same way it is already configured with `TV_ADDRESS`. The catalogue
> never learns what kind of device is on the other end.
>
> **Amended 2026-10-02 by the owner (`clients.md`):** which *client* shows a
> wall, and on which of its outputs *by name*, is now held here, because the
> server has to tell a client its walls. Everything else on the forbidden list
> stays forbidden: the output's kind, connection and size are reported by the
> client in its heartbeat file, never stored on this table.
> `[DECISION: the server records which client drives each wall and on which of
> its outputs, by name | owner's ruling 1 in clients.md | owner can veto]`
>
> `[DECISION: a Wall entity in the curation store, holding identity and name only |
> theme assignment is a curatorial act and has to be reachable from the curation
> surface, while everything device-shaped stays behind the plane boundary the third
> Direction norm draws | user can veto/override]`

### Client

> **Programming-owned, added 2026-10-02** (`clients.md`, `build-plan-clients.md` Chunk 01).

An installed Player, known to the server by a name and one credential. A client
drives any number of walls, each on one of its outputs, and learns which from
`GET /client`; its host is configured with the server's address and this
client's token and nothing else.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | string | required, unique | The curator's word for the host ("The Pi in the hall"). Every confirmation about a client names it. |
| `created_at` | datetime | auto | |
| `token_verifier` | string | optional | The SHA-256 hex digest of the client's token, never the token. Null until one is issued; such a client is admitted nowhere. `security-model.md` § Inventory has the credential. |
| `token_issued_at` | datetime | optional | When the current token was issued, so a curator can tell which host still holds an old one after a rotation. |

**Nothing about the device**: no address, no geometry, no model. What outputs a
client has is what it reports in `client-heartbeat-{client_id}.json` (Q41).
Removing a client removes its displays and label outputs, unassigns the walls
on those displays (they keep their themes) and drops its heartbeat file.

### Display

> **Programming-owned, added 2026-10-08** (`feeds-and-players.md` § Displays are configured, never discovered; `build-plan-displays-and-label-outputs.md` Chunk 02).

One physical screen a wall can be shown on, keyed by the identity its client read
from the device, so a Frame moved from one client to another keeps its walls.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | What `Wall.display_id` and `GET /client`'s `display` name. |
| `identity` | string | required, unique | Who the display is: a Frame's device id as its client read it (`device.duid`), or `{client_id}/{output}` for an output with no identity a client can read (an HDMI connector), and for a display placed before its client reported it. One display per identity. |
| `client_id` | UUID | optional, FK → Client | The client that last reported it, and so drives it. Null once another device has been reported on the output it was on: its wall then stays on it, shown by nobody. |
| `output` | string | required | The client's name for the output (`frame`, `hdmi-a-1`). At most one display per (`client_id`, `output`) among displays with a client, held by the partial unique index `displays_one_per_output`. |
| `kind` | string | optional | `frame` or `framebuffer`, as the client reported it; null until it has. A category, not a measurement. |
| `first_seen` | datetime | auto | When the server first recorded it. |

**Kept by the client's heartbeat** (`ClientService.record_heartbeat`): an output
reported with an identity is matched on it, one without on the client and the
output's name. A display recorded by place takes the identity when its output
first reports one, with its wall; an identity recorded on another client moves to
the reporting one with its wall, unless that client still reports it (Q52), which
is a fault left for the curator. A move is automatic and is logged at WARNING
naming both clients *(since 2026-11-19)*: any client's token can make one by
reporting an identity another client has stopped reporting, so a move nobody
made is one an operator can find in the journal. Nothing about the device beyond what it is and
where it is plugged in: the forbidden list on § Wall holds here too, and the
Frame's network address stays on the client's host.
`[DECISION: the Display record carries kind (frame, framebuffer) | Walls and Settings must say what a display is without asking the client, and kind is a category, not a measurement | builder's call, owner can veto]`

### LabelOutput

> **Programming-owned, added 2026-10-08** (`labels-and-surfaces.md` § The model; `build-plan-displays-and-label-outputs.md` Chunk 02).

A surface that captions a wall rather than showing one: today an e-paper panel,
on any client, mapped to a wall here.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | What `GET /labels/{label_id}` takes. |
| `client_id` | UUID | required, FK → Client | The client that holds it. A label output never moves between clients. |
| `output` | string | required | The client's name for it (`epd-0`). Unique per client (`label_outputs_one_per_output`). |
| `wall_id` | UUID | optional, FK → Wall | The wall it captions, or null. **A label output captions at most one wall** because this is one column; a wall may have many. |

Recorded when its client first reports it, or when a curator maps one the client
has not reported yet.

### ThemeAssignment

> **Programming-owned from 2026-09-30** (`re-architecture.md`). Unchanged in meaning. It moves to Programming's store with Wall and Theme.

What is hanging on one wall. The act `information-architecture.md` flow 6 calls
*hanging*, and the replacement for `Theme.is_active`.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `wall_id` | UUID | FK → Wall, **PK — the whole key** | |
| `theme_id` | UUID | FK → Theme, required | |
| `assigned_at` | datetime | auto | |

> **`wall_id` alone is the primary key, which is what makes "one theme per wall"
> structural.** The old rule needed a partial unique index plus a reconciliation
> pass to approximate it, and this artifact has already been bitten once by
> reading that arrangement as an absolute it never enforced (see Constraints).
> Here nothing needs to claim anything: a second theme on a wall is not a
> violation to detect, it is a row that cannot be inserted.
>
> **A wall with no row hangs nothing, and that is an ordinary state** — an empty
> catalogue, or a curator who took everything down. `information-architecture.md`
> § Screen States already designs it as one of the Walls screen's named empties.
>
> **Nothing promotes a theme automatically.** `reconcile()` promoted the oldest theme
> when none was active, which was right when there was one wall and one possible
> answer. With more than one wall the same rule hangs the same theme in every room
> unbidden, on a schedule nobody asked for.
>
> **Built 2026-08-12, and it took two removals rather than one.** `add_theme` also
> activated a theme whenever no other was active — the same rule by a second route,
> which nothing had noticed and which a search for `reconcile` would never have found.
> A wall a curator has not hung anything on now hangs nothing, and that empty state is
> designed rather than defaulted.
>
> **A wall is emptied by `clear_wall`**, reached as `DELETE /api/walls/{wall_id}/theme`
> and `art_display(action='unhang')` (on `art_theme` until wave 2b's one MCP break,
> 2026-11-20). It exists because generalising the delete refusal
> to "hanging on any wall" would otherwise have made a hung theme undeletable with no
> way out — the deadlock the 2026-08-11 last-theme ruling was written to avoid. Taking
> a theme down does **not** advance the wall's directive sequence, for the reason
> recorded at **Directive**: it is not an instruction to the display plane, and an
> advance would fire a directive nobody issued. *(Wave 4g, 2026-10-10: there is no
> directive now; taking a theme down writes no feed, and the wall goes on showing
> what it was showing.)*
>
> `[DECISION: automatic promotion is dropped rather than made per-wall | with N
> walls there is no defensible answer to "which theme should appear on a wall the
> curator has not hung anything on", and the honest empty state is already
> designed; the one-time migration assigns the currently-active theme to the single
> existing wall so no deployment loses its picture | MED impact | user can veto/override]`

### Directive

> **Retired in wave 4g, 2026-10-10.** The directive reached a Player only in
> manifest major 1, which is no longer published, so a startup migration
> (`retire_directives`, `persistence/migrations.py`) drops the `directives`
> table and its index, and no wall is seeded with one. *Show now* and *next*
> republish the wall's schedule starting with the work they name
> (`DisplayService.show_work_now` and `step_display`; `player-contract.md`
> § What happens to `show_now` and `next`). The pin's foreign key across the
> seam went with the table. What follows is the entity as it was, kept because
> the reasoning about phantom advances is cited elsewhere.

> **Programming-owned from 2026-09-30** (`re-architecture.md`). `pinned_work_id` is a foreign key across the seam today. Its target is an opaque id, and pin withdrawal on archive is driven by the Library's `work.archived` event.

The standing instruction to the display plane. **One row per Wall**, seeded when
the wall is created so that no caller ever has to make it.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `wall_id` | UUID | FK → Wall, PK | |
| `sequence` | integer | required | Monotonically increasing for the life of the wall. The display plane serving that wall acts once each time it observes this go up. |
| `pinned_work_id` | UUID | FK → Artwork, nullable | The work an advance points at. Null means the advance is a plain step. |

> **This was a singleton — "exactly one row, always" — until 2026-08-12**, and
> per-wall assignment is what ends that. A `next` aimed at the living room would
> otherwise step every wall in the house, because one counter cannot say which
> display an advance was meant for. The counter stays *per wall* rather than per
> theme for exactly the reason recorded below: it has to survive theme switching.

> **This entity was added 2026-07-27, at build, to close a gap this artifact had
> left open.** `architecture.md` § The theme manifest pins the directive sequence
> as *catalogue-side* — "curation owns the counter and stores it catalogue-side,
> which is what makes this cheap to guarantee" — and `operational-spec.md`'s
> exercised restore path restores it along with everything else, so it is part of
> the persisted format whether or not it was modelled. It had no entity here, and
> an unmodelled part of a persisted format is one the next chunk invents
> implicitly, in whatever shape that chunk happens to need.
>
> **Why it is not a column on Theme.** The sequence has to survive theme
> switching — a switch rewrites the manifest's entry list and carries the counter
> forward unchanged. A per-theme counter would reset on every switch, and a reset
> reads to the display plane as an advance (or masks a real one), firing a
> directive nobody issued.
>
> **When the pin is cleared** *(settled 2026-07-27; previously unstated)*. The pin
> is not standing state that persists until replaced, and it is not cleared by
> everything either. Exactly two things clear it:
>
> - **A `next` directive**, which supersedes it. A step that left the pin in place
>   would be read as "jump to that work again" rather than "move on", so the two
>   cannot both be in force.
> - **Archiving the pinned work**, which makes it unsatisfiable — an archived work
>   is out of circulation, so a pin naming one is an instruction that can never be
>   carried out. This withdrawal **does not advance the sequence**: archiving is
>   not an instruction to the display plane, and an advance here would fire a
>   directive nobody issued, stepping the wall to an unrelated work.
>
> Nothing else clears it. In particular a manifest rebuild carries both the
> sequence and the pin forward, because the display plane acts only on an advance
> and a pin sitting behind an unchanged sequence is inert.
>
> **Widened at build, 2026-07-31:** the refusal below now covers every work that
> could not reach the wall, not only archived ones — a work with no original, no
> render, a stale render or no current mat colour is unshowable in exactly the
> same way, and pinning one produced a written directive and a wall that never
> moved. The reasoning and the residual display-side obligation are in
> `api-contract.md` § How `art_display` reaches the display plane.
>
> For the same reason, `show_now` **refuses an archived work** rather than pinning
> one and relying on the manifest to filter it out later.

### WorkFacet

> **This is the Library's fact layer (2026-09-30, `re-architecture.md` § Two
> layers of tags).** Facets are what a museum cataloguer would say is true of the
> work, whoever's wall it hangs on: subject "snake, cup, biblical", movement,
> palette. Household-use labels ("funny", "party", "morning") are **Programming
> tags**, which are a separate entity in Programming's store. Programming never
> writes a facet.

What a work *is*, in the same typed vocabulary the curator's taste is expressed in.
Answers Q15. Added 2026-08-10 with the Library's retrieval surface
(`information-architecture.md` § Retrieval).

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `artwork_id` | UUID | FK → Artwork, required | |
| `kind` | enum | required | The same closed set as `Affinity.kind` — `artist` \| `movement` \| `era` \| `subject` \| `medium` \| `palette`. One vocabulary, two sides; see below. |
| `value` | string | required | "Baroque", "Late 19th c.", "Seascape". |
| `derivation` | enum | required | `sourced` (the institution published it) \| `inferred` (a model or a rule over the image assigned it). Never absent — an unlabelled facet is a guess wearing a citation. |
| `source_note` | string | nullable | For `sourced`, which field of which provider — e.g. `artic:classification_title`, or `Wikidata` for the topic sweep's rows. For `inferred`, the model id, or the rule's name for the palette (`palette.PALETTE_RULE`). |
| `created_at` | datetime | auto | |
| `value_qid` | string | nullable | The Wikidata item the value names: the Topic page it opens (Q28). Null for a value nobody tied to an item. Added 2026-10-02 by widening (nullable, no written migration), with an index for "which works carry this item". |

**Unique on (`artwork_id`, `kind`, `value`).** A work is Baroque once.

**A work's `artist` facet is no row** (2026-12-14, below): it is derived from
`Artwork.artist_id` at every read, so the table above describes the facets that
are stored, and every kind but `artist` is one.

> **`kind` is deliberately the same enum as `Affinity.kind`, and that is the
> entity's reason to exist.** One vocabulary then serves three purposes: what a
> work is (this), what the curator likes (`Affinity`), and what discovery weights
> when it proposes. Two vocabularies for one idea is the drift being avoided —
> "Post-Impressionism" as a taste and "post impressionist" as a catalogue value
> cannot be matched, and nothing would report the mismatch.
>
> **The two enums must therefore move together.** Widening one without the other
> silently breaks the join that makes taste useful.

> **`derivation` is load-bearing, not bookkeeping, and a measurement says so.**
> `arrt/src/arrt/library/discovery/browse.py` records that for the Art Institute
> **"style, classification and period were measured missing on ordinary
> spellings"** — which is why widening its browse facet past artist was gated. The
> field inventory in `artic-api-findings.md` bears this out: there is
> `classification_title`, and it holds a *medium* ("oil paintings (visual works)"),
> not a movement. **There is no style field.**
>
> So the expected steady state is that **most facets are `inferred`**, not
> `sourced`, at least for the wired collection. That is a fact about the providers
> rather than a defect, and it is exactly why every row must say which it is: a
> facet the museum published and a facet a model guessed carry different authority,
> and a curator correcting the Library needs to know which one they are arguing
> with.
>
> **The operator confirmed this direction on 2026-08-10 — lean on model
> inference** rather than accept the patchy coverage the sources actually publish.
> `derivation` is what keeps that honest, and it changes how the *interface* uses
> the field: since inferred is the norm, marking every inferred row is wallpaper
> that trains a reader to skip the one label that matters. **The default is stated
> once per screen and only `sourced` is marked** — the exception carries the badge,
> not the rule (`information-architecture.md` § Retrieval). The column is unchanged;
> what inverted is which value is worth pointing at.

> **The `era` facet is derived and sits BESIDE `Artwork.date_created`, never over
> it.** `date_created` is deliberately free text — "1931", "c. 1650", "1888–89" —
> because "normalising would destroy information", and that decision stands. An era
> facet is an additional, coarser, *lossy* reading of the same fact, kept in this
> table where its derivation is recorded, so the free text remains the evidence and
> the facet remains the index.

> **Inference must not become an unmetered paid path.** Where the assignment rides
> on a model call discovery is already making, it costs nothing extra and writes no
> row. Where it needs its own call, it spends, and it needs a `SpendRecord`
> category in the same chunk that builds it — the rule this artifact already states
> for `conversation_tokens`, for the reason `mat_color_vision` demonstrates.

> **Built 2026-08-12, as the `work_facets` table with the retrieval that stands on
> it.** Every field above is as designed. Three things the design left open were
> decided by building it, and one thing it implies is still not built.
>
> **`kind` is a shared enum in code, not a matching pair of them.** The rule above
> — that the two enums must move together — is carried by there being one:
> `persistence/records.py` declares `VocabularyKind`, `WorkFacet.kind` is typed by
> it, and `Affinity.kind` binds to the same type — which it now does, the entity
> having landed on 2026-08-12. Two enums that must agree is a promise; one enum is
> a fact.
>
> **`derivation` is a second, separate enum, and deliberately.** `FacetDerivation`
> is `sourced | inferred`; `Affinity.derivation` is `stated | inferred | observed`.
> Only the *vocabulary* is shared — where a claim about a work came from and where
> a claim about a taste came from are different questions with different answers,
> and folding them into one enum would offer `observed` to a facet and `sourced` to
> a taste.
>
> **No migration was written, and that is the finding rather than an omission.**
> `SqliteDurableStore` widens a file by adding *columns*, and `migrations.py`
> exists for what cannot be inferred from comparing two schemas — but this is a new
> table with a new unique index, and `CREATE TABLE IF NOT EXISTS` and `CREATE
> UNIQUE INDEX IF NOT EXISTS` both reach a catalogue file written before either
> existed. A file that predates facets gains them on its next open with no
> version, no step and nothing to interrupt. `test_work_facets.py` opens exactly
> such a file rather than leaving the claim to be read.
>
> **What is not built: inference by a model.** Until 2026-10-02 nothing wrote a
> facet on its own account. Since then the topic sweep does (below); since
> 2026-12-14 every work's artist is a facet without a row, and its palette is
> read from its image by a free rule (both below). No discovery path calls
> `record_facet`, neither surface offers a write, and the paid-path rule above
> still governs model inference when it lands.
>
> A facet's row id is not on the wire: `GET /api/works/{id}` names a facet by
> `kind`, `value`, `derivation`, `source_note` and `value_qid`, and no route removes
> one. `CatalogueService.remove_facet` stays for the correction act that waits on
> the open ruling on editing facts (`re-architecture.md` § Open questions).

> **The topic sweep writes `sourced` rows from Wikidata, 2026-10-02**
> (`library/services/topic_sweep.py`; `build-plan-topics-and-destinations.md`
> Chunk 04). For every work, it asks `topics_of` for the work's QID (its
> Gregorian century as an `era`, what it depicts or its genre as `subject`s, the
> kind of work it is as a `medium`, and any `movement` said of the work itself) and
> its artist's QID (their `movement`s). A work with neither gets none. **Since
> 2026-12-24 a work carries only the movements that may be said of it**
> (`library/movements.py`; `build-plan-art-first.md` Chunk 15): its own where it has
> any, else those its artist is known for, and only ones whose years hold the
> work's, with the wider movement a national one is part of. The rule runs at every
> start, so a catalogue written before it is put right by itself. It writes them with `source_note` "Wikidata" and
> `value_qid`, and **replaces rather than adds**: in one transaction,
> `CatalogueService.replace_sourced_facets` withdraws the work's rows that are
> `sourced` with that note and records the new answer. An `inferred` row is never
> withdrawn, and a claim the work already carries under any derivation is left as
> it stands, so an inferred value is not relabelled as sourced; another source's
> `sourced` rows are left alone. A work whose QIDs were cleared loses its
> Wikidata rows with nothing asked. The sweep runs at start, when a work is
> accepted or restored, when a QID is set, cleared or matched in the server
> (the hand-run `python -m arrt.identify` is another process, seen at the next
> pass), and otherwise daily; which works it asks about is kept in the process's memory, so a start
> asks about every work once. A period facet is the century only, because
> `topics_of` gives works no other period. Archived works are swept too: a facet
> says what a work is, and the rail filters by status.

> **The `artist` facet is derived from the catalogue, never stored, 2026-12-14**
> (`build-plan-artist-identity-and-facets.md` Chunk 02, #165). Every work with an
> artist carries one `artist` facet: `value` the artist's name (`Artist.name`),
> `value_qid` the artist's `wikidata_qid` (null where they have none),
> `derivation` `sourced`, `source_note` "the Library". It is read from
> `Artwork.artist_id` in one place, `_FACETS` in `persistence/sqlite.py`, which
> every read of facets selects from: the Artworks rail's vocabulary and counts,
> its filter, a work's own facets (the Work page), and the topic reads. A row
> would be a second copy of who made the work, to keep current across a rename,
> a merge and a reassignment; the derivation cannot go stale, and a reassigned
> work moves in the counts with nothing written.
>
> **The writes never see it.** `record_facet` refuses an `artist` facet, and
> removing it is refused by name (its id, `artist:<work id>`, is no row's): the
> work's artist is the one thing that changes it. `replace_sourced_facets` and
> `record_facet`'s check for a claim already held read the stored rows only.
> A stored `artist` row, which nothing writes, is left out of every read, so
> the counts' `COUNT(*)` still sees one row per (work, kind, value): a work has at
> most one artist. Two artists sharing a display name share a rail value,
> accepted at household scale. **An artist is not a topic**: Library › Topics
> and a Topic page read only the four topic kinds, so an artist's QID opens no
> Topic page, and the Work page links the artist facet to the Artist page.

> **The `palette` facet is read from the work's image, 2026-12-14**
> (`build-plan-artist-identity-and-facets.md` Chunk 03, #165; the owner's ruling
> of that day: "the free offline approach first, then see how it does"). A free,
> deterministic rule (`library/acquisition/palette.py`) names the presentation
> master's colours in a closed vocabulary of fifteen words: Red, Orange, Yellow,
> Green, Blue, Purple, Pink, Brown, Black, White and Grey, the colours covering a
> tenth of the picture (a neutral, a quarter), at most four; and Dark or Light,
> Muted or Vivid, for its character. Every picture gets at least one colour. The
> rows are `inferred`, with the rule's name as `source_note`, written by
> `CatalogueService.replace_inferred_facets`, which withdraws only that rule's
> earlier rows and those of the rules it replaced (`EARLIER_PALETTE_RULES`), so a
> museum's palette, a model's and any other source's are left alone.
> **A vivid colour names a dull picture** (rule 2, 2026-12-24): one covering 15% of
> the picture or more stands first where the commonest colour is a neutral, Brown or
> greyish, because a blazing sky over dark trees is what the eye goes to and *By
> colour* files a work under its first word. `PreparationService` reads it whenever it makes a work's master or finds
> the work has no palette by today's rule, so a replaced Original's new master
> gets a new palette; at startup `AcquisitionQueue.owe_palettes` queues every
> accepted work with a master and none. A master that cannot be read for a
> palette fails nothing: a wall needs no palette, and the next start asks again.
> A changed rule is a new name, and the old one joins `EARLIER_PALETTE_RULES`: every
> work is then read again at the next start, and the old name's rows are withdrawn.

### Affinity

What the curator has reacted to, and how. Answers Q13; retained, and what
discovery consults.

> **Direction, 2026-11-08 (`agents-and-memory.md` rulings 1 and 4, items 1–3).**
> Ask and discovery's phase 1 read affinities; Ask and a household's own agent
> over MCP write `stated` ones; review's verdicts write `observed` ones, by the
> owner's rule of 2026-11-08 (`agents-and-memory.md` open question 1). Ask reads them and writes `stated` ones since
> 2026-11-08 (`build-plan-taste-in-ask.md`), each reply's prompt carrying
> `describe_taste`'s rendering, and phase 1's prompt carries the same rendering
> with the newest `REJECTED_TOLD` rejected works. Review's verdicts write `observed`
> ones since 2026-11-08 (`build-plan-observed-taste.md`): `taste.observe_artist`,
> by artist (`artist_key`), on every accept and reject and for every artist at
> startup. At least 5 rejected and at least 90% of the artist's verdicts is
> `declines`, not open to more; the mirror is `likes`, open to more; anything else
> withdraws the observed row. The rule touches only rows it wrote: a `stated` or
> `inferred` row under the same key stands, and an observed row beside it is
> withdrawn. The rationale carries the counts. Forgetting an observed row lasts
> only until the verdicts are read again (the artist's next verdict, or the next
> start), and Taste's Forget dialog says so; correcting it, which writes `stated`,
> is how the curator overrules it.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `kind` | enum | required | `artist` \| `movement` \| `era` \| `subject` \| `medium` \| `palette`. Closed, and widening it is a migration — see below. |
| `value` | string | required | The thing itself, as named: "Kandinsky", "Surrealism", "1920s", "seascapes". **A string, never a foreign key** — see below. |
| `sentiment` | enum | required | `loves` \| `likes` \| `cool` \| `declines`. |
| `open_to_more` | boolean | required | Whether to keep offering this. **Independent of `sentiment`** — Q13's two-facts rule. |
| `derivation` | enum | required | `stated` (the curator said it) \| `inferred` (the model read it from what they said) \| `observed` (read from accept/reject behaviour in review). Answers Q14. |
| `rationale` | text | **required when `derivation` is `inferred` or `observed`**, nullable otherwise | The model's own account of the judgment, in the curator's terms. Null is normal for `stated`, where the curator's own words are the account. Required for the other two since 2026-08-12, and since 2026-10-09 the only evidence either has: the turn an inferred judgment cited is no longer stored. |
| `artist_id` | UUID | FK → Artist, nullable | Set only where `kind='artist'` **and** the name resolves to a catalogue artist. Derived and re-derivable; never the identity. |
| `created_at`, `updated_at` | datetime | auto | |

**Unique on (`kind`, `value`).** One live judgment per thing, corrected in place
rather than accumulating a history of contradictions the product would then have
to arbitrate between.

> **An `inferred` judgment cannot be written since 2026-10-09**, and the ones
> stored keep their derivation and rationale. One cited the conversation turn it
> was read out of, and conversations are no longer stored (§ Conversations,
> retired). The wave that saves Ask's threads decides how a judgment cites one.
> Until then only `stated` is writable by a caller, so the rule that a weaker
> provenance may not overwrite a stronger one has nothing to refuse, and its
> code went with the citation.

> **`value` is a string and not a foreign key, and this is the entity's central
> decision.** The product exists to surface artists the curator could not have
> named — which means the overwhelmingly common case at the moment an affinity is
> recorded is an artist with **no row in this catalogue at all**. An FK would make
> the taste model unable to hold exactly the judgments it exists to hold, and would
> silently invert the flow: you could only love an artist you already owned.
> `artist_id` therefore *follows* the name when a match happens to exist, and its
> absence means nothing.
>
> It does mean two spellings of one artist can produce two rows. That is accepted
> and is the cheap failure: the reconciliation is a name match a curator can see
> and merge, whereas the FK version's failure is a judgment that could not be
> written down.

> **`kind` is a closed enum, and the operator's "perhaps more dimensions" is served
> by migrating it rather than by making it free text.** A free-text kind turns a
> typo into a new dimension of taste, silently, and nothing downstream can tell
> `subject` from `subjcet`. Six named kinds cover what conversation elicits today;
> a seventh is a schema change, which is the point — it is a decision about what
> taste *is* in this product, and those should cost a commit.

> **`sentiment` and `open_to_more` are two fields because one scalar is a bug.**
> "Meh on Magritte, but open to learning more" is the operator's own example, and
> a single warmth score renders it as a low number indistinguishable from "never
> show me this again". The curator's lukewarm honesty would then quietly blacklist
> an artist they explicitly asked to keep hearing about — the same shape as
> Q3-versus-Q11, where rejecting an image must not suppress the work.

> **Built 2026-08-12**, as the `affinities` table, `library/services/taste.py`, the Taste
> screen, and the `art_taste` tool. Every field above is as designed. Three things
> the build decided that the design did not state:
>
> **What makes one provenance "weaker" than another was undefined, and `set`
> refuses to overwrite with a weaker one.** The ranking built is `stated` >
> `observed` > `inferred`, at `_PROVENANCE_RANK` in `library/services/taste.py`: what the
> curator said outranks what their behaviour showed, which outranks what a model
> read into their words. Equal ranks are permitted, so a re-inference can correct
> an earlier inference and a second statement can correct a first. *This is the
> builder's ruling rather than an artifact's, named by them as the thing most worth
> challenging — and they were right to. It is a norm born mid-build.*
> *Removed 2026-10-09 with the ability to write `inferred`: with only `stated`
> writable, the strongest rank, the ranking had nothing to refuse (§ Affinity).
> The wave that lets a weaker derivation be written again restores it, ranks and
> all.* *Restored 2026-11-08 where it now matters: review writes `observed`, and
> `taste.observe_artist` applies it at that one writer, writing over neither
> `stated` nor `inferred` (an inferred row is no longer re-creatable, so it is
> kept rather than ranked away). `set` writes only `stated`, the top
> rank, so it still has nothing to refuse.*
>
> **`observed` is refused at runtime by `art_taste`, while all three values are
> published on `set`.** The registry permits one declaration of a parameter across
> a tool's actions, so the schema cannot offer two of the three and hide the third;
> the contract instead requires a refusal that names the path which *can* write an
> observed affinity, which is review.
>
> **A reaction is keyed on (`kind`, `value`), so per-picture judgments are not
> expressible.** The IA and the build plan both put the reaction controls on each
> *sample*, and three samples of one artist therefore write the same row. Built as
> specified because the upsert makes it harmless, and stated here rather than left
> to be discovered: **if per-picture judgments are wanted, this entity changes, not
> the screen.**

### Conversations, retired 2026-10-09

`Conversation` and `ConversationTurn` held Ask's threads from 2026-08-10: each
turn verbatim, what it offered, and `committed_run_id`, the seam to the run a
direction started. Ask became one thread with an agent on 2026-10-09
(`build-plan-ask-agent.md`), held in memory and not saved, by the owner's ruling
of 2026-10-08 that old threads "are just gone" until saving earns its place. The
catalogue migration `retire_conversations` dropped both tables and the two
columns that cited a turn, `Affinity.source_turn_id` and
`SpendRecord.conversation_turn_id`. Deleting a conversation had always nulled
those two and kept the rows (the operator's ruling of 2026-08-12, issue #118),
so the migration did to every row what a delete did to some: every judgment and
every cent stands.

**What went with them is Q14's second half.** Transcripts were retained
(the operator, 2026-08-10) so affinities could be rebuilt when their derivation
improved. With no stored turns, no judgment can be rebuilt from its words, and
no `inferred` one can be written (§ Affinity). Saving threads is the later wave
that returns it.

### DiscoveryRun

One invocation of the discovery flow. Exists to make cost visible and to give
candidates provenance.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `kind` | enum | required | `discovery` \| `resolve` \| `get`. A `resolve` run is phase 2 only — the re-search behind `resolve_images`. A `get` run is phase 2 only over works the curator chose by their Wikidata items (`build-plan-get-and-ask.md` Chunk 03); it has no parent and no intent, is priced at nothing, and is never supplemented. See below. |
| `parent_run_id` | UUID | nullable, FK → DiscoveryRun | Set on `resolve` runs: the run that originally proposed these works. Null on `discovery` runs. |
| `intent_text` | text | required for `kind='discovery'`, else nullable | The curator's natural-language intent, verbatim. A `resolve` run has no intent of its own — it inherits the parent's. |
| `strategy` | text | nullable | The interpreted plan, for explaining results. **Written with the search's pages once the phase-1 engine answers, before any work it named (2026-08-02)** — it is the model's own account of how the intent was read, so it cannot exist before the intent has been read, and a run still in `resolving_works` honestly has none. Deliberately not composed from configuration, which would describe the deployment rather than the reading. |
| `initiated_by` | enum | required | `web_ui` \| `web_ui_agent` \| `mcp_client` \| `unattended`. Which surface started this run. `unattended` (2026-11-09) is Arrt itself with nobody watching; its runs' spend is what the month's unattended allowance counts (`nonfunctional-requirements.md` § Cost Constraints). |
| `status` | enum | required | `resolving_works` \| `awaiting_approval` \| `resolving_images` \| `completed` \| `failed` \| `declined` \| `cancelled` \| `halted_by_budget` \| `interrupted`. See State Machines. |
| `estimated_cost_usd` | decimal | nullable | Phase-2 estimate, computed from the phase-1 work count. |
| `actual_cost_usd` | decimal | nullable | Reconciled after. |
| `approval_required` | boolean | required | Whether the run stopped for approval. **Always false on a run started since 2026-10-07**, when the gate was removed (the owner's ruling 3 of 2026-10-07, #290: asking is the approval). True only on a run that crossed the retired work-count threshold before then; kept, not rewritten, as that run's history. |
| `unresolved_work_count` | integer | nullable | Works from phase 1 for which no credible instance was found. **Q12.** |
| `started_at` | datetime | required | **Narrowed from nullable 2026-07-27.** A run row is only created by starting one, and both entry states (`resolving_works` for a discovery run, `resolving_images` for a resolve run) are active — there is no state in which a row exists and the run has not started. Nullable would have made every reader handle an absence that cannot occur. |
| `completed_at` | datetime | nullable | Written by whichever transition ends the run. On `interrupted` it records when the death was *observed* at startup, not when it happened: the process that died could not write one, and a terminal run with no end time silently drops out of any window a report asks for. |
| `destination_theme_id` | UUID | nullable; **not** a foreign key | The theme a `get` run's accepted works join instead of the default, or null for the default (**Q22-Q24**). Programming's id, held opaquely across the seam (rule 3), so it may name a theme deleted since. Written once, when the Get starts; the surface asks Programming that the theme exists first. Null on `discovery` and `resolve` runs, which keep joining the default (`build-plan-topics-and-destinations.md` § Requirements Confidence), and on every run written before the column. *Built 2026-10-02.* |
| `end_reason` | text | nullable | Why the run's own worker ended it, in the sentence it composed. **Written only by `failed` and `halted_by_budget`**, the two endings nobody asked for, in the same write as the status; required and non-blank on both (`DiscoveryService.fail_run`, `halt_run_for_budget`). Null on `completed`, `declined`, `cancelled` and `interrupted`: the first three need no explaining beyond the curator's own act or the tallies, and reconciliation knows only what `interrupted` already says. Null too on every run that ended before the column, which widening adds in place. A fault nothing anticipated stores a fixed sentence pointing at the server log, never the exception's text. *Built 2026-10-05 (#207).* |
| `watch_id` | id | nullable, no foreign key | The Watch whose scheduled pass started the run (§ Watch); null for every run a person or an agent started, and for every run from before the column, which widening adds in place. Written when the run starts and never changed. A run outlives its Watch. *Built 2026-11-09 (`build-plan-watches.md`).* |

> **The re-search is a run, not a side effect (decided 2026-07-20).** `resolve_images`
> is a paid, minutes-long operation, and it previously created no row at all — so the
> one tool the design says is the only one that spends money had no handle to poll, no
> cancel, no cost of its own, and nothing stopping the same work ids being submitted
> twice concurrently. Modelling it as a `DiscoveryRun` with `kind='resolve'` fixes all
> four at once by reusing machinery that already exists, rather than inventing a
> second, weaker handle beside it. A resolve run enters directly at
> `resolving_images`: `resolving_works` and `awaiting_approval` are unreachable for
> it, because phase 1 already happened on the parent.
>
> **`parent_run_id` is what keeps cost attributable to intent.** Spend from a
> re-search belongs to the resolve run — that is the point of giving it a row — but
> "what did asking for Dalí actually cost?" must still be answerable, so it rolls up
> through the parent chain. This supersedes the earlier rule that re-search spend
> attributes directly to the originating run; that rule existed only because there
> was no other row to attribute it to. A `completed` parent still never reopens.
>
> `halted_by_budget` is a first-class terminal state, not an error. The cap fails
> closed and the curator must be able to see that is what happened.
>
> **A run produces one batch, reviewed as a grid** (decided 2026-07-19). The run
> completes, then the curator reviews its candidates together and accepts or
> rejects in bulk. This is why `estimated_cost_usd` is meaningful: a batch run has
> a knowable scope to estimate, which an open-ended iterative conversation would
> not. It also matches the "short curation sessions" constraint — the curator is
> not held at the keyboard while discovery works.
>
> **Conversational intent-forming arrived on 2026-08-10 and this decision held
> unchanged, which is why it was built the way it was.** `Conversation` sits
> *upstream* of the run: it answers from model knowledge, shows sample pictures,
> acquires nothing, and starts nothing. So the thing being estimated is still a
> batch with a knowable scope, and the curator is still not held at the keyboard —
> the fast turns are fast precisely because they do no discovery. Had the
> conversation been allowed to acquire per turn, this paragraph would have had to
> be reversed rather than reaffirmed; that it did not is the reason for the split.
>
> **Direction changed 2026-10-08 (the owner), built 2026-10-09.** Ask now
> searches as it talks, so the half of this split that kept turns fast no longer
> holds: a reply can take as long as its searches. The other half does: a reply
> still acquires nothing, a Get remains a batch with a knowable scope, and it still
> proceeds behind a handle. Ask's replies are no longer estimated before they
> run (`nonfunctional-requirements.md` § Cost visibility).
>
> **`target_candidate_count` is resolved, and it is not a column.** This artifact
> previously deferred it, listing three options: the curator sets it per run, it is
> a global preference, or the agent decides from how much matches the intent. The
> two-phase split produces a fourth that beats all three — **the phase-1 work list
> *is* the count**, and it is a reviewable, trimmable list rather than a number
> guessed in advance. Nothing needs to be stored: the count is
> `COUNT(CandidateWork)` for the run.
>
> **`approval_required` is stored rather than derived** because a run that
> stopped for approval before the gate was removed (2026-10-07) must still read
> as "this stopped for approval".
>
> **`initiated_by` exists because agents can now start runs.** An MCP client can
> issue "add all of Salvador Dalí's most famous works" without the curator
> watching, so "why did forty Dalí candidates appear, and who asked for them"
> must be answerable from the data. It is also the field that makes agent spend
> attributable in `SpendRecord` — cost per surface, not just cost per month.
>
> Note what `initiated_by` is **not**: an authorisation input. Every surface has
> identical authority, because `has_multiple_party_types` is false and there is
> one principal. Agent-initiated runs queue candidates for exactly the same
> reason UI-initiated runs do — the review gate is universal, not a restriction
> applied to agents. Branching behaviour on this field would reintroduce the
> parity split the MCP requirement exists to prevent.

### CandidateWork

A *work* discovery proposed, and the curator's verdict on it. Produced by phase 1,
before any image exists. Distinct from Artwork: most candidate works never become
artworks.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `discovery_run_id` | UUID | FK → DiscoveryRun, required | |
| `artwork_id` | UUID | FK → Artwork, nullable | Set on acceptance. |
| `proposed_title` | string | required | As phase 1 named it; may be wrong or invented. |
| `proposed_artist` | string | nullable | |
| `rationale` | text | required | Why the model matched this work to the intent — **for a proposed work.** On an offered one no model reasoned about it, and this carries a fixed sentence saying the collection volunteered it. **A work a gallery listed** (phase 1 named an artist at a gallery whose cited page's excerpt named no works, and the plugin claiming the page listed it, `source-plugins.md` § Versioning and errors, 1.10) is a `proposed` work whose title and artist are the gallery's (the artist whose page it is, where the listing credits none), with `source_confirmed` true, and this says where it was listed: "Listed on `<host>`'s page for `<artist>`, which the search cited and whose excerpt named no works." No column marks one; the rationale is the record. It deliberately holds no fact about the browse query: that is per-*query*, and folding it in here is what made one run print the same thirty-word sentence on twelve cards (issue #95). **Q5.** |
| `offered_for_artist` | string | nullable | The browse query that produced an offered work — the **run's** spelling of the artist, which is what `proposed_artist` carries on the works the run named, so the two halves of a group can be counted against each other. Null on a proposed work, which no query produced. **Null does not mean proposed**: an offered row written before this column carries null too, and `provenance` remains the only thing that says which a work is. |
| `offered_artist_matched` | integer | nullable | How many works that query matched in the collection. **The collection's holdings, never capped by `offered_works_per_run`** — the per-run bound is what a reader reconciles it against, so capping it here would collapse the comparison `product-brief.md` requires (telling one-of-four-hundred from one-of-one). Null under the same conditions as `offered_for_artist`. |
| `offered_by` | string | nullable | The source (provider id) that offered an offered work, recorded at the offer. Kept on the work rather than read off its scans, because the scan an offer arrives with can be turned down and another museum's found. Null on proposed and chosen works, and on offers recorded before 2026-10-08. |
| `work_dedup_key` | string | required, indexed | Normalised work identity for cross-run suppression. **Q3.** |
| `wikidata_qid` | string | nullable | The Wikidata item a `chosen` work was asked for by, or, on any undecided work, the item the curator picked from Wikidata's matches for its title (`DiscoveryService.set_wikidata_item`, since 2026-10-02, `build-plan-after-review.md` Chunk 04; never matched by title on its own, § Registry identity). Null otherwise. Handed to the image sources, so a source that looks a work up by item (Commons) can, and stored on the artwork at acceptance, set by the curator. Nullable so widening adds it to older files. |
| `provenance` | enum | required, defaults `proposed` | `proposed` \| `offered` \| `chosen`. Who put this work in front of the curator: the model named it, a wired collection volunteered it, or the curator chose it from Wikidata for a Get. Nullable *on disk* only so the column can be added to files written before collections were browsable — a null reads as `proposed`, that being the only thing which could have written a row then. |
| `resolution_status` | enum | required | `pending` \| `resolved` \| `unresolved`. Reflects the **latest** resolution attempt, whether that was the original phase 2 or a later re-search. `unresolved` ⇒ that attempt found no credible instance the curator has not already rejected. **Q12.** |
| `unresolved_reason` | enum | nullable | Which kind of nothing: `not_held` \| `identity_refused` \| `size_unknown` \| `below_floor` \| `all_rejected`. Set whenever `resolution_status = unresolved`, null otherwise — **with one honest exception: a row whose attempt predates the column reads null beside `unresolved`.** The column was added nullable and existing files are widened without backfill, so the two runs that motivated it are themselves in that state. A null beside `unresolved` therefore means "this attempt happened before the reason was recorded", never "no reason applies". **`below_floor` keeps its stored spelling** although since 2026-10-08 it means *below the quality minimum*: it is a persisted value, and renaming it would strand every row written before. **Q12.** |
| `verdict` | enum | required | `pending` \| `accepted` \| `rejected` \| `wanted`. See State Machines. `wanted` was `awaiting_better_image` until 2026-10-02 (`build-plan-after-review.md` Chunk 03); a migration on open rewrites stored rows, and nothing reads the old spelling. **Q36, Q37.** |
| `rejected_reason` | text | nullable | Optional curator note. |
| `decided_at` | datetime | nullable | |
| `source_confirmed` | boolean | nullable | Whether a source names a work phase 1 **proposed** by its artist. True when a search result it was given does, read off the page's title and excerpt (`library/discovery/cited_works.py`, #478); when a gallery's own page lists the work (see `rationale`), named by the model as well or not; and once a search finds a record that names it (`phase_two.names_the_work`: its title or its linked page, and its artist in whatever order the name is written; a work with no artist by its title alone, unless that names nothing in particular or is a number), whether or not the curator keeps that scan or the record gives the image a size. A record that names no artist for a work that has one does not. False when none has. **Never the model's word**: its `source_found` is counted in the log and not stored. Null when the run was given no search result with words in it, when no page can be read for the title (a number, or an *Untitled* by nobody), on every work proposed before the column existed (widened without backfill), and on every chosen or offered work, which no model named. A work proposed after the column and before #478 keeps the model's word, because a run keeps its pages' addresses and not their excerpts, so nothing is left to read again. Read through the derived **`confirmation`** (`confirmed` \| `unconfirmed` \| `unknown`): a chosen or offered work is `confirmed` by where it came from, a proposed one only on true, and a null is `unknown`, never confirmed. The review listing orders confirmed, unknown, unconfirmed within each resolution group (#276, `build-plan-walls-work-and-trust.md` Chunk 08). |
| `keep` | boolean | nullable, null reads false | The curator asked to keep the work as they chose it (`POST /api/gets` with `keep`, 2026-12-23), so a search that finds a confirmed scan at or above the quality minimum accepts it (`DiscoveryService.record_resolution`). On the work and not its run, because it can be asked of one work of a Get already under way. A kept work whose run ended without settling it, any way but by being cancelled, is searched for again at the next start, unless a museum asked to be left alone and that time is not over (`left_alone_until`). Asking again after cancelling is a new wish. |
| `not_kept_because` | enum | nullable | Why the latest search left such a work for review: `doubtful_match` \| `below_minimum` \| `size_unknown` \| `not_found` \| `not_asked` \| `turned_down` \| `already_held` \| `another_picture` \| `not_compared` \| `looked_again` (the last three since 2026-12-24: no scan large enough shows the picture Wikidata names for the work; nothing could be said of any; or nothing is wrong with the scan, and the work was looked for again while it waited in New arrivals with one to judge. **No search accepts such a work**: it was put to the curator, and their answer may be in its Undo time. Wanting it gives it back to the searches). `below_minimum` says that the best copy that shows the picture is too small, and stands before `not_asked`: such a copy settles the work (`unresolved`, `below_floor`) though a source could not be asked, since it can be kept today and the work is then the curator's to judge. Null until a search settles it, on a work never asked to be kept, and once it is accepted. **It is the last finished search's answer**: while a work is being looked for again it says what the search before made of it, whenever Keep was pressed, and stands if this one never finishes. What a search finds of a work and what that settles are written together or not at all, so one cut short leaves the work as it was. A pending work carrying one counts as waiting in New arrivals even with no image, since it was promised. |
| `not_asked_of` | json array | nullable, null reads empty | The image sources, by provider id, that could not be asked about the work in its latest search, where that left it unsettled (2026-12-24, `build-plan-second-walk.md` Chunk 01). Told only of a work asked to be kept (`told_not_asked_of`). It is recorded of any other too, since *Keep* can come later while the Get goes on: the work is then told of it, and promised a search, as if it had been asked for before. Emptied when a search settles it, and for a work nobody asked to keep when another begins. |
| `search_due_at` | datetime | nullable | When the scheduler's job `keeps` searches again for a kept work that search left unsettled, which has no scan to judge: ten minutes, one hour, then six hours after (`ASKED_AGAIN_AFTER`), or as long as the source asked to be left alone when that is longer. Null when none is due: after the last of them, where a source asked for more than twelve hours (`LONGEST_PROMISE`), while the search is under way, once the search is cancelled, once anybody has answered the work, and at a start with no image source installed. A start with one searches at once, or promises it here where a source is still to be left alone. |
| `times_asked_again` | integer | nullable, null reads 0 | How many of those have been made. A search a person asks for starts the count afresh, and one made because the server started counts as none of them. |
| `left_alone_until` | datetime | nullable | Until when a source that could not be asked in the latest search asked to be left alone (`ImageSearchFailure.retry_after`), the longest where several did; null where none did, and once another search begins. Recorded, as `not_asked_of` is, of a work nobody asked to keep as well. **No search the server makes by itself comes sooner**, one made at a start included (2026-12-24): a start inside it sets `search_due_at` to it where nothing is due, unless it is more than twelve hours away. |

> **`confidence` has a fourth derivation, and it is not a comparison result.**
> The three tiers below this table grade *how much of an identity was
> confirmable* when a provider's record was checked against a work someone else
> named. An `offered` instance was never checked against anything: the collection
> produced the work and the picture of it from one row of its own catalogue, so
> there is no near-match question to answer. It is recorded at the same value as a
> confirmed title-and-artist match and means something different — **anything
> ranking, thresholding or auto-accepting on `confidence` is reading two kinds of
> number**, and must consult `provenance` to tell them apart. Not raised to 1.0
> for the same reason the confirmed tier is not: nothing has inspected the image.

> **An `offered` work is a candidate in every respect but its origin.** It takes a
> verdict, it can be accepted into the catalogue, and its instance is recorded and
> selected like any other — the label is not a lesser class of row. What the label
> forbids is the merge: an offered work's image may never be attached to a
> `proposed` work, and an offered work is never presented under a title the model
> named. Those are the same rule from two directions, and together they are what
> keeps this from becoming the confident near-match constraint 9 forbids. The two
> counts are also reported apart wherever a surface shows a number, because the
> curator approved a work list of a stated size and the supplement adds to it.
>
> *(The approval gate this paragraph described, which could not see offered works
> because it was computed before phase 2 ran, was removed 2026-10-07: #290.)*

> **`wanted` is the verdict an accept/reject binary cannot express** — "I want this
> work, and I hold no scan of it I would accept; find one." It covers a work whose
> scan on offer the curator turned down and a work no scan was found for at all,
> because those are one wish (the owner's #168, 2026-10-02: "'want a better scan'
> is not that different from 'want any scan at all'"). Which it was is read from
> the work's instances — a wanted work holding a turned-down instance was turned
> down — and never stored (**Q37**). It is not an edge case, and it is not
> terminal: the work returns to review once a new instance is selected. Modelling
> it as a rejection would suppress the work via `work_dedup_key` and silently lose
> a painting the curator explicitly asked to keep (**Q11**).
>
> **`resolution_status = unresolved` is a first-class outcome, not an absent row.**
> Phase 2 failing to find any credible instance is one of the signals that phase 1
> may have invented the work. Dropping it from the batch discards that signal;
> attaching a low-confidence near-match actively launders it.
>
> **`unresolved` must say which kind of nothing, and the sentence above is why.**
> A work reaches `unresolved` by five routes that are not interchangeable: nothing
> came back whose title matched (`not_held`); a record matched the title and
> disagreed on the artist (`identity_refused`); a matching record reported no
> dimensions, so it could not be judged against the floor (`size_unknown`); every
> matching record renders below the floor (`below_floor`); or the work holds
> instances and the curator has turned down every one of them, with this attempt
> finding nothing to add (`all_rejected`). The first is a fact about the
> collection, the second about two spellings of a name, the next two about the
> record, and the last about the curator. **Only the first carries the
> invented-work signal** — the rest are the collection saying "I have this, but not
> like that", or the curator saying "not that scan", which are nearly the opposite.
> So the claim that `unresolved` means phase 1 may have invented the work is
> narrowed here to `not_held`, and the docstrings asserting the broader reading are
> amended with it.
>
> > **`all_rejected` was added on 2026-08-04 after the list had been written at
> > four, and the correction is kept rather than smoothed over** because the reason
> > it was missed is reusable. It was ruled unreachable on the grounds that
> > rejecting every instance sets the *verdict* to `awaiting_better_image` (now `wanted`) rather
> > than the resolution status — true at the rejection, and irrelevant, because the
> > write that matters happens later: the re-search that finds nothing then lands
> > the same work at `unresolved`, which this document already said in as many
> > words a few paragraphs above. **Reachability was argued from the write site
> > that sets the value and not from the one that sets the status**, and a test
> > asserting the whole path existed the entire time. An enum value is reachable if
> > *any* path reaches it, so the search has to be over paths, not over the site
> > that looks most relevant.
>
> A curator reading a bare `unresolved` cannot tell those apart, and neither can
> anyone diagnosing a run afterwards — which is how two runs that resolved nothing
> on 2026-08-04 sat unexplained while both suites were green. The reason is
> therefore **derived on the same write as the status, from the same instances**,
> and reported on the wire beside it. It records decisions phase 2 already makes
> and currently throws away; it is not a new judgement, and it is not asserted by
> the caller.
>
> **Precedence is by how far the work got: the deepest gate any of its records
> reached is what it reports.** A work is `not_held` only when *no* record matched
> its title; a single title match takes that reading off the table however many
> other records missed. Past that, deeper beats shallower — `size_unknown` over
> `identity_refused` — because the deepest gate is the most informative thing that
> is true: "the collection holds this, too small for your wall" is actionable, and
> "some record somewhere did not match" is not. Stated here rather than left to the
> write site, because choosing one label where several apply is a judgement, and an
> underived rule is how it silently becomes whichever result the provider happened
> to return first.
>
> **The two deepest reasons need no precedence against anything, and that is a
> property of the data rather than a convention.** `below_floor` and `all_rejected`
> are read from the rows the work already holds, and they are mutually exclusive by
> construction: rejected instances are filtered out before the floor is applied, so
> a work whose surviving instances are all below the floor is `below_floor`, and a
> work with no surviving instances at all is `all_rejected`. A work cannot be both,
> and either one outranks every reason derived from what the search discarded —
> because a row on the card is further than a result that never became one.
>
> **One value was considered and deliberately left out.** A `no_rights_clear_image`
> is unreachable: rights are a quality weight and never a filter (constraint 13),
> so nothing is ever refused for them. Adding it would be a value nothing can
> produce, which reads to the next person as a route that exists — and the way to
> be sure of that is to look for a path that reaches it, not for a site that would
> set it.
>
> **Redefined 2026-07-20, deliberately and with the hazard named.** It previously
> meant "phase 2 found no credible instance" — an outcome of the original run only.
> It now tracks the *latest* resolution attempt, which is what gives a failed
> re-search a terminal representation without adding a verdict value for it. A work
> that is `wanted` and whose re-search comes back empty lands at
> `unresolved`, and constraint 9 already forbids presenting it as accepted-able or
> silently omitting it — so the dead end reports itself.
>
> **This only happens when every instance is rejected.** If unrejected instances
> remain, re-search finding nothing new is not a dead end: constraint 8 selects the
> next-best surviving instance and the work returns to `pending`. So `unresolved`
> after a re-search means what it always meant — there is nothing here to accept.
> The redefinition is written down rather than left implicit because a widened
> meaning that nobody records is how the next drift starts.
>
> **Q3.** `work_dedup_key` is what stops discovery re-proposing declined works
> forever. The *column* was specified before its derivation, because retrofitting
> suppression after rejections have accumulated makes the early rejections
> unrecoverable. **The derivation was decided by measurement on 2026-08-02** and is
> recorded below.
>
> **A source identifier was considered and is ruled out.** An earlier phrasing here
> offered "normalised artist + title, *or a source identifier where one exists*".
> Both halves of that fail. It contradicts this document's own § Direction norm —
> **identity is never a source URL** — whose reasoning covers an institution's
> accession number just as well: the same painting held by two institutions would
> take two identities. And it is unreachable in any case, because the key is
> written by `propose_work` during phase 1, before phase 2 has found any source at
> all.
>
> **An interim derivation ships before the spike settles it, and that is named
> rather than left to happen (2026-08-02).** The column is `required`, and phase 1
> mints `CandidateWork` rows as soon as it exists — so discovery phase 1 cannot
> wait for the spike that chooses the derivation. Whatever phase 1 ships is
> therefore a **provisional** key: normalised artist + title, marked provisional at
> its single implementation site, and treated by the spike as its starting
> hypothesis rather than as an incumbent to be argued against.
>
> **Why this needed saying:** unrecorded, the sequence produces a derivation that
> is never *decided* — it is merely first, and by the time the spike runs there are
> rows depending on it. The spike's remit explicitly includes replacing it, and
> replacing it is a **re-key of existing rows**, not just a code change: keys
> already written under the provisional rule must be recomputed, or suppression
> silently splits into two regimes and the same work gets proposed twice.
>
> **Shipped 2026-08-02 at one site: `arrt/src/arrt/library/discovery/dedup.py`.**
> Normalised artist and title — casefolded, accents stripped, punctuation
> dropped, whitespace collapsed — joined by a separator normalisation guarantees
> cannot appear inside either half. A work with no artist is keyed under
> `(unattributed)`, whose brackets are load-bearing: no real name can normalise
> to it, and a bare sentinel collided with an artist actually so named.
>
> **Both known failure modes have tests asserting the wrong behaviour**, which is
> deliberate. "Untitled" by one artist collides with itself across genuinely
> different paintings (a false positive: one rejection suppresses a work nobody
> declined), and a translated title splits one work in two (a false negative:
> suppression quietly stops working). They pull in opposite directions, which is
> precisely why neither can be fixed by guessing — and a replacement argued for
> later needs the current behaviour written down rather than remembered.
>
> ---
>
> **DECIDED 2026-08-02 — the derivation, measured against real output.** The
> provisional key held **7 of 36** recurring works together across 128 proposals
> captured from 22 real runs. The rule now shipped holds **29 of 36**. That
> fraction is not a code-quality metric: it is the share of a curator's rejections
> that keep working, so a fifth of them holding meant Q3 was mostly not answered.
>
> **The provisional key's two named hazards were both wrong about what bites.**
> The feared false positive — bare "Untitled" repeated by one artist — barely
> occurs, because real catalogue titles carry disambiguators (`Untitled #1`,
> `Untitled #12`, `No. 1 (Untitled)`) that the normalisation already preserves.
> The dominant failure was one nobody had listed: **the same model, on the same
> intent, minutes apart, appends a year.** `Abstraction Blue` and `Abstraction
> Blue (1927)` are one painting and were two identities.
>
> The rules, each answering an observed rewrite: citation markup removed; a
> trailing date dropped; a trailing `from the series ...` clause dropped; a
> trailing alternate title in parentheses dropped *unless the remainder names
> nothing in particular*; a parenthesised alias dropped from the artist.
>
> *(Amended 2026-10-04, by the owner's ruling: **a leading English article is
> dropped** — `the`, `a` or `an`, as the title's first word with another after it.
> It answers a rewrite observed between a holder and a request rather than between
> two proposals: MoMA catalogues Agnes Martin's "The Tree", which reached it as
> "Tree", and the title gate refused it (`procurement-corpus.md` § Run 3). The
> corpus holds no work recurring with and without its article, so the rule unites
> nothing there and merges nothing there. Its merge direction is two works by one
> artist whose titles differ only by a leading article, which was judged rare
> enough to carry. The guard on generic titles asks its question of the title
> without its article, so "The Portrait (Hands)" keeps its parenthetical as
> "Portrait (Hands)" does; and the article is read from the title as written, so
> the initial in "A. Lincoln" is not one. Other languages' articles are left alone, being prepositions or
> pronouns often enough to merge titles that differ. A change to the derivation
> re-keys stored rows at the next start: `DiscoveryService.reconcile` re-derives
> every key, not only those whose title it re-cleaned.)*
>
> *(Amended 2026-08-02: this list also carried "a bilingual `Original / English`
> compound reduced to its first half". That rule was removed from the code the same
> day and the clause is struck here so the decision record does not go on
> prescribing what the decision un-made. It fired on nothing — zero of the 128
> realistic proposals in the corpus carry the form, which appeared only in a capture
> whose intent had asked for titles in both languages — and its direction could not
> be chosen from evidence, while its failure direction is merge, the one with no
> recovery.)*
>
> **The two directions are not symmetric, and that decides every close call.** A
> split asks the curator about one painting twice — visible, self-correcting. A
> merge silently withholds a painting nobody turned down: it is skipped, and
> nothing tells them it existed. So two rules that *scored better* were rejected —
> stripping any trailing parenthetical (which collapses Richter's hundreds of
> `Abstraktes Bild` onto one identity) and reducing an artist to first and last
> name (which turns `Hans Holbein the Younger` into `hans younger`).
>
> **Note that this asymmetry is the opposite of the one in § Direction's "collapse
> aggressively, but never discard".** That corollary is scoped to *instances*,
> where a losing candidate is retained as a non-primary row and an over-eager merge
> stays inspectable. Nothing is retained at the work scope, so the same instinct
> applied here would invert the safety property — which is the Q3/Q11 trap in a
> new place.
>
> **The seven residual splits are two known shapes**, both asserted by
> `tests/unit/test_dedup_key_corpus.py` so the claim fails rather than decays: a
> trailing provenance tail (`..., ca. 1633-35, The Metropolitan Museum of Art`),
> and a patronymic (`Jacob Isaacksz van Ruisdael` against `Jacob van Ruisdael`).
>
> **The corpus cannot demonstrate an over-merge**, holding no two works any
> candidate would wrongly unite, so its zero merges is absence of evidence rather
> than evidence of absence. The cases that would show one are pinned as separate
> unit tests.
>
> **One known merge risk is carried deliberately, in the harmful direction.** The
> rule that drops a trailing parenthetical holds it back when the remainder "names
> nothing in particular", and *nothing in particular* is an enumerated,
> English-only set — `untitled`, `study`, `landscape`, `portrait` and the like. So
> `Landschaft (Studie)` reads as distinctive, its parenthetical is dropped, and it
> can merge onto a different `Landschaft`. Enumeration is still the right shape:
> length and word count cannot separate these from real one-word titles, since
> `Coquelicots` is as short as `Untitled`. The list grows only when a real proposal
> carries the term — never on the guess that a model might emit it — which means
> the exposure is non-English titles in that one narrow form, and it is recorded
> here rather than left to be rediscovered from the code.
>
> **The re-key shipped on 2026-08-05, as a mechanism rather than a one-off.**
> When it was written this said "no re-key shipped, because no rows exist to
> re-key" — true then, and false by the time the citation rules gained the bare
> form, by which point the catalogue held rows and seven of them were keyed under
> a citation the rules now strip. `DiscoveryService.reconcile` re-cleans
> every stored title at startup and rewrites any key the current rules derive
> differently (since 2026-10-04; before, only the keys of titles it re-cleaned),
> so the obligation is discharged by each start rather than owed by each change. It is
> idempotent and normally a no-op. A title the cleaning empties is left exactly as
> stored — `require_text` refuses an empty one on the way in, so writing one would
> make the row unreadable and destroy the evidence of a rule that reached too far.

### CandidateImage

One image *instance* found for a candidate work. Many per work; exactly one
selected. Produced by phase 2.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `candidate_work_id` | UUID | FK → CandidateWork, required | |
| `url` | string | required | Where this instance was found. Unique per `candidate_work_id` — see constraint 7. |
| `preview_url` | string | nullable | Small image for review. Source-side URL. |
| `preview_path` | string | nullable | The kept picture's path in the picture store (its larger tier), relative to `ART_ROOT`. Review must not depend on a museum server being reachable (§ Direction, pictures kept forever). |
| `provider` | string | required | e.g. `artic`, `google_arts`, `gallery_site`. Open vocabulary. |
| `source_class` | enum | required | `institutional` \| `contemporary_web`. |
| `acquisition_method` | enum | required | `dezoomify` \| `direct_http` \| `api`. How the bytes are fetched. **Added 2026-07-27** — see below. |
| `estimated_width`, `estimated_height` | integer | nullable | Best pre-acquisition guess at available resolution. |
| `rights_status` | enum | nullable | `public_domain` \| `in_copyright` \| `unknown`. |
| `confidence` | float | required | Is this genuinely that work — not a detail crop, study, poster, or "after"? |
| `facts` | JSON | nullable | What the holder's record says of the work and its maker (`RecordFacts`: date, medium, dimensions, description with its credit, nationality, born, died), as the finder read it. `{}` ⇒ read, and it says nothing; null ⇒ found before records were kept (2026-12-23), so it was never asked. |
| `quality_score` | float | nullable | Resolution, fidelity, rights, institutional provenance. |
| `selection_rationale` | text | nullable | Why this instance was chosen over the others. **Q10.** |
| `is_selected` | boolean | required | Exactly one per work at a time. |
| `selected_by_person` | boolean | nullable | Whether a person chose the selected scan, themselves or through an agent (added 2026-12-24). Null, as in every row written before, reads as a search's choice. Read of the selected scan alone: a Keep accepts the work on that scan, whatever it shows, and a later search leaves it on offer. Cleared when the curator wants a better one (`want`), and by any automatic selection. |
| `rejected_at` | datetime | nullable | Set when the curator rejects this instance; suppresses it from re-selection. **Q11.** |
| `shows_picture` | boolean | nullable | Whether the scan shows the picture Wikidata names for the work, by comparing the two small copies (`library/services/likeness.py`, added 2026-12-24; the rule and what it was measured on are `wikidata-findings.md` § A scan that is not the picture). False: it seems a detail, or something else. **Null is never a yes**: the two were not compared, as in every row written before, because Wikidata names no picture, or one whose shape is not that of the size it records, a copy could not be read, or the work is a thing in the round seen from another side. Scans are chosen and listed true, then null, then false, then by the order there was; a Keep takes only a true one. |

> **`confidence` and `quality_score` are separate because they conflict.** A
> museum's own page is maximum confidence and may be lower resolution than a
> gigapixel scan elsewhere. Collapsing them into one number makes the trade
> invisible and the choice unexplainable — and `selection_rationale` is what the
> review card shows when the curator asks *why this one*.
>
> Which axis dominates depends on `source_class`. For `institutional` sources many
> instances of one work exist and canonicity is the hard problem. For
> `contemporary_web` there is usually exactly one image and the risk is that it is
> the wrong one — a photo of the gallery wall, or an "inspired by" — so confidence
> carries almost all the weight.
>
> **`source_class`-dependent dominance is NOT built, and the ranking is
> unconditional (2026-08-02).** This is an explicit deferral, not an oversight —
> recorded here because the paragraph above reads as a description of shipped
> behaviour and is not one.
>
> **Why it is deferred: nothing produces a `contemporary_web` candidate.** Phase 2
> reaches museum APIs only, and every instance it records is `institutional`. The
> value appears on the candidate side nowhere else; the one other producer in the
> tree is the legacy seeder, which writes catalogue `Source` rows for works already
> accepted and never passes through this ranking. So a switch on `source_class`
> would today have exactly one reachable branch, and its other branch would be a
> test asserting behaviour no deployment can reach — the green-test-that-cannot-fail
> this project rejects elsewhere.
>
> **What replaces it is stronger in the direction `contemporary_web` needs, which
> is why the deferral is safe.** Confidence is not a weight here at all: an
> instance whose title or artist disagrees with the request is **refused**, not
> ranked lower. For a work with exactly one candidate image — the
> `contemporary_web` shape — that means confidence carries not "almost all" the
> weight but all of it, since a wrong image is discarded rather than left to lose a
> comparison it has no competitor in.
>
> **What is genuinely not yet built is the `institutional` half: canonicity.**
> Quality currently orders equally-confident instances by resolution and rights,
> which is a reasonable proxy while every candidate comes from the holding
> institution itself and is not one once a second provider offers copies of the
> same work. **The chunk that adds a non-museum provider owns this**, and should
> reopen this paragraph rather than inherit it.
>
> **Reopened 2026-10-02, when Commons became a source** (`build-plan-get-and-ask.md`
> Chunk 02). The owner ruled that no source is special-cased: every source is
> asked at once, and *"Commons then Chicago"* is an order of preference. So
> canonicity is still decided by resolution and rights, and the order sources are
> listed in breaks a tie between instances that rank level. A Commons copy that
> is larger than the holding museum's own scan wins; a museum scan that is larger
> wins. Commons instances are recorded `institutional`, because they arrive
> with structured metadata, stated rights and published limits, and are reached
> through the work's own Wikidata item rather than a title search. Their
> identity is therefore at least as strong as a museum's title match, and the
> `contemporary_web` risk of a wrong image does not arise the same way. What
> remains unbuilt is a preference for the holding institution's own file over an
> equally sized copy, which nothing has yet asked for.
> **How both scores are derived (settled 2026-08-02, when phase 2 was built).**
> The two fields existed with their meanings recorded and their *derivations*
> open. Both are now decided, and the first one was decided by measurement rather
> than by design.
>
> **`confidence` is an identity comparison, never a provider's relevance score.**
> The Art Institute's search was measured returning a real work by a real artist,
> at a comfortable score, for a painting it does not hold: asking for *The
> Persistence of Memory* surfaces *Ann-In Memory* by Joseph Cornell. Its scores
> are also not comparable between queries — two correct searches topped out at
> 3,362 and 122 — and a nonsense query returns the whole collection rather than
> nothing (`artic-api-findings.md`). So the test is whether the title the provider
> returned *is* the requested title and whether the artists agree, **derived from
> the same normalisation `work_dedup_key` is built from** rather than a second
> one free to drift from it.
>
> Three tiers, because how much of the identity was confirmable differs:
> both title and artist agree; the title agrees and the *request* named no
> artist; the title agrees and the *record* names no artist. **A disagreement
> between two named artists is disqualifying, not a deduction** — this collection
> holds *American Gothic* by Grant Wood and *American Gothic* by Elizabeth Layton,
> so a scheme that merely ranked one above the other would attach the wrong one
> whenever the right one was absent.
>
> **A page the work's Wikidata item records passes the title comparison**
> (2026-10-04, by the owner's ruling). A holder may catalogue a work under a
> shorter title — MoMA holds Taeuber-Arp's *Composition of Circles and Overlapping
> Angles* as *Composition* — and a shorter title accepted on its own would match
> every *Composition* she made. So the shorter title does not pass; the item does.
> When a result's title differs, the work has a QID, and the result's `url` is,
> exactly, one of the pages `Registry.pages_about` gives for it, the record is the
> work, and the artist comparison still decides. The registry is asked once per
> work, only when a title or an artist differs; one that cannot be asked means
> no link. This is not identity
> by source URL (§ Direction): the work's identity stays its key and its QID, and
> the page is evidence in one resolution attempt, the mirror of the QID matcher
> reading a holder's identifier from a source URL.
>
> **On such a page, two names Wikidata records for one of the item's creators
> are not a disagreement** (2026-10-06, arrt#245). Holders write "Laurence Stephen
> Lowry" for the Library's "L. S. Lowry" and "Rembrandt van Rijn" for
> "Rembrandt". So when the artists' keys differ and the result's page is one the
> item records, the record is accepted at full confidence if both names are,
> under the same key, a label or an alias, in any language, of one creator the
> item records (`Registry.creator_names`, asked once per work and only then).
> Off the item's pages the rule does not apply: aliases are open to anyone and
> some name two people ("Canaletto" is an alias of Bellotto), so beside a title
> match alone an alias would accept a son's copy under his father's name. Measured
> on NGA, Pompidou and Art UK in `artist-name-identity-findings.md`. A page the
> item records does not vouch for the artist on its own: the name is still
> checked (the owner, 2026-10-06).
>
> **A credit naming several people is read into its makers, for the comparison
> only.** NGA writes "Robert Havell after John James Audubon" and "Willem de Passe
> and Magdalena de Passe"; the holder names the asked artist outright, so on a
> title match as on the item's page the record is accepted at full confidence when
> the asked artist is one of the makers (`dedup.credited_makers`). For "X after Y"
> only X is a maker, so a copy after the asked artist stays refused. A part
> carrying a role in a parenthesis ("Ambroise Vollard (publisher)") is not a
> maker. A credit whose parts are not each a person's name is read whole, and so
> compared whole, as the stored key is: one carrying an attribution qualifier, or
> with a part of one token ("Bernd and Hilla Becher"), not beginning with a
> capital ("Lucas Cranach, the Elder"), holding a digit ("Hans Holbein, Active
> 1515-1543"), naming a generation or a dynasty's numeral in any case ("Hans
> Holbein, The Younger"; `dedup.NOT_A_PERSON`), made of an article and one word
> ("Le Jeune", and so "Le Corbusier"), or carrying a firm's word ("Tiffany
> Studios") or one saying no name is known ("Unknown Artist"). Taken alone, the name beside such a part could be another person's:
> Holbein's father for Holbein the Younger. The stored key stays the whole
> credit's.
>
> **The same name in another order is accepted below an exact name**, at 0.75
> (`phase_two.REORDERED_NAME`): the Art Institute files "Funasaka Yoshisuke" for
> the Library's "Yoshisuke Funasaka", and a comma form ("Holbein, Hans") arrives
> as a bare reversal. Two painters can be token-anagrams ("Wang Li", "Li Wang"),
> so an exact match from another record always outranks a reorder, a reorder
> that Wikidata records as one creator's two names on the item's page is kept at
> full confidence, and `work_dedup_key` stays ordered: a rejection never
> suppresses the other painter's work.
>
> Nothing that fails the comparison is recorded at all: a near-match kept at low confidence is still selected the moment nothing
> better exists, which is precisely the case a work no museum holds produces, so
> the only safe representation of "this is a different painting" is absence.
>
> **`quality_score` is the fit verdict banded, then graded within the band**, plus
> a small rights term. The metric is *not* rendered size, and the difference bites:
> a 6949x8400 master rendered into a wide artwork box is limited by the box's
> height and comes out shorter on the wall than a 2000x1500 one that suits the
> shape — while having four times the resolution to spare. Ranking on rendered
> inches prefers the smaller file. `nonfunctional-requirements.md` § Output Quality
> says what isolates resolution: whether the render is a downscale or a
> native-size paste. So the verdict picks the band and coverage grades within it.
>
> Rights contribute a minority term, which is this field's own definition
> ("resolution, fidelity, rights, institutional provenance") and **not a rights
> gate** — constraint 13 stands: nothing is excluded or filtered on rights, and an
> in-copyright instance with better resolution still wins.
>
> **`preview_path` exists because review cannot depend on the network.** The review
> grid — in the web UI and over MCP alike — must show the picture. A source-side URL
> alone means a curator reviewing an hour later sees broken images if a museum is
> down or rate-limiting, and it means the MCP surface has nothing local to inline.
>
> Kept in the picture store under `pictures/` in `ART_ROOT` *(since 2026-10-06;
> until then a disposable copy under `previews/`)*, apart from `thumbs/`, which is
> derived from a master the catalogue holds. The file is named from the
> instance's key, so a work re-searched later, or a second work resolved to the
> same scan, finds its picture already kept and the museum is asked once per
> distinct image rather than once per attempt. **A preview that will not download is not a failure** — the
> instance is recorded with its source-side URL and no `preview_path`, because
> losing a work over a missing thumbnail would be the tail wagging the dog.
>
> **Losing instances are retained, never deleted.** They are what makes an
> over-eager merge inspectable, they are the alternates the review card offers, and
> on acceptance they become the work's non-primary `Source` rows — which is what
> makes re-acquisition robust when an institution reorganises its site (**Q6**).
>
> **`rejected_at` is instance-scoped suppression** and must never be conflated with
> `CandidateWork.work_dedup_key`. See **Q11**.
>
> **`acquisition_method` was added 2026-07-27, when promotion was first
> implemented.** The Relationships section says the candidate-side and
> catalogue-side shapes mirror each other deliberately, "so acceptance is a
> promotion rather than a transformation" — and every field of `Source` did have a
> counterpart here except this one, which is `NOT NULL` on the far side. So the
> claim was very nearly true and the one exception fell on the field that says how
> to fetch the bytes.
>
> The alternatives were both worse than adding the column. Deriving it at
> acceptance from `source_class` guesses (an institution with a public API is
> `institutional` and is not dezoomify), and a wrong guess surfaces as a
> re-acquisition that fails at exactly the moment every derived file has already
> been lost — the scenario **Q6** exists for. Making it nullable on `Source` would
> weaken a catalogue-side record to accommodate a pipeline-side omission. It
> belongs here because it is knowable only here: the search reached this instance
> *through* a provider that offers tiles, a file, or an API, and nothing
> downstream can recover which.

> **A fourth derivation exists and is not a comparison result.** An `offered`
> candidate — one a wired collection volunteered rather than the model naming it
> — was never checked against anything: the collection produced the work and the
> picture of it from one row of its own catalogue. Its instance is recorded at the
> same value as a confirmed title-and-artist match and means something different,
> so **anything ranking, thresholding or auto-accepting on `confidence` is reading
> two kinds of number** and must consult `provenance` to tell them apart. The
> reasoning is restated at § CandidateWork, where `provenance` is defined.

### Where a candidate's fields land on acceptance

Promotion is mechanical, and this table is what makes "mirror rather than
transform" checkable rather than asserted:

| `CandidateImage` | → `Source` | Note |
|---|---|---|
| `url`, `provider`, `source_class`, `acquisition_method`, `confidence`, `selection_rationale` | same field | Carried unchanged |
| `rights_status` | `rights_status` | `unknown` where the candidate has none: constraint 13 forbids absence, and "we did not check" is honestly `unknown` |
| `is_selected` | `is_primary` | The selected instance becomes the primary source; the rest are retained as alternates (**Q6**) |
| `facts` | *(the Artwork's and the Artist's empty fields)* | The selected instance's only: another instance's record may be of another picture (§ Artwork, Filled facts) |
| `preview_url`, `preview_path`, `estimated_width`, `estimated_height`, `quality_score` | *(not carried)* | Pre-acceptance facts. The kept picture stays in the picture store, keyed by the instance's URL, which the `Source` carries; real dimensions come from the acquired `Original` rather than from an estimate |

`CandidateWork.proposed_artist` is **not** carried into an `Artist` row here. It
is free text that has to be parsed and matched against existing artists; until
that lands an accepted work carries no `artist_id` and the attribution is added
with it.

**What the 2026-08-02 derivation spike settles for this, and what it does not
(recorded because "settled with `work_dedup_key`" used to stand here and is too
strong).** Artist matching is the third call site the derivation is meant to
serve, alongside cross-run suppression and within-run dedup. The first two are
live and share `arrt/src/arrt/library/discovery/dedup.py`; **this one must derive
its identity from that module rather than reimplement normalisation**, which is
the whole point of settling it once.

What is settled: casefolding, accent-stripping, punctuation-dropping and
alias-dropping — `El Greco (Domenikos Theotokopoulos)` and `El Greco` are one
painter, and that is measured.

What is **not** settled, and is a live hazard for this call site specifically: an
artist's name varies in ways a work's title does not. `Jacob Isaacksz van
Ruisdael` and `Jacob van Ruisdael` appeared in the same corpus as one painter and
key apart. The obvious fix — keeping the first and last name tokens — was measured
and rejected, because it turns `Hans Holbein the Younger` into `hans younger`. So
whoever builds this inherits an open question rather than a solved one, and it
carries the harsher failure direction: merging two painters attributes a work to
the wrong person on a physical label (**Q9**), where splitting one merely creates
a duplicate `Artist` row.

No artist-identity function ships ahead of that call site. There is nothing to
measure a candidate against until `Artist` rows are being matched, and shipping an
unmeasured one now would repeat exactly the mistake this spike was convened to
correct.

`[DECISION: a candidate matches an existing Artist only on exact `artist_key()`
equality, and a near-miss is reported rather than merged | the failure directions
are not symmetric, so the tie goes to the reversible one — a duplicate `Artist`
row is visible in the catalogue and can be merged later, where a wrong merge puts
another painter's name on a physical label and leaves no trace that a decision was
ever made. Every heuristic that would close the `Jacob Isaacksz van Ruisdael` /
`Jacob van Ruisdael` gap was measured against the corpus and takes the harsher
direction to do it: keeping first and last tokens turns `Hans Holbein the Younger`
into `hans younger`, and a stopword list for the forms that break it (`the
Younger`/`Elder`, `Sr`/`Jr`, patronymics like `Isaacksz`, nobiliary particles) is a
set of guesses measured against nothing until real accepted works exist to measure
against. So the split is taken deliberately and made *visible*: when a new row is
minted and an existing artist shares a surname token, acceptance says so, which
turns a silent duplicate into a reported one a curator can act on. | user can
veto/override]`

**Two properties this inherits from `artist_key()` rather than restating.** It
normalises casefolding, accents, punctuation and parenthesised aliases, so
`El Greco (Domenikos Theotokopoulos)` and `El Greco` are one painter without any
work here. A parenthesised attribution qualifier is not an alias (`dedup.ATTRIBUTION_QUALIFIERS`),
so `John Constable (after)` mints an artist of its own rather than matching
Constable's row. Honours at the ends of a name leave the key (a leading `Sir` or
`Dame`, and a closed list of post-nominal letters in capitals), so `Gillian Ayres
CBE RA` matches the row for Gillian Ayres. And it returns **empty** for a name that normalises to nothing — which
a matcher must read as *unattributed*, never as a key. Two unattributed works
share that empty string, so a lookup that keyed on it would merge every
unattributed work in the catalogue into a single artist named nothing: the
worst-case wrong merge, reached without any name being similar to any other. An
unattributed candidate takes no artist at all, which is what `artist_id`'s
nullability is for.

### StoredSetting

**A household setting as last chosen, and by which surface** (2026-11-09,
`build-plan-unattended-settings.md`). One row per setting anyone has changed, in the
catalogue file's `settings` table; a setting with no row reads as its default, and
one the environment gives reads as that and is locked, whatever is stored. Which
settings exist, their defaults and their spelling as text are declared once, in
`SETTINGS` (`arrt/src/arrt/library/setting_declarations.py`, re-exported by
`arrt/src/arrt/library/services/settings.py`), not here.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `key` | string | PK | A key `SETTINGS` declares. |
| `value` | string | required | In the setting's own spelling, so a new setting needs no column. A value this release cannot read, or one the deployment now rules out (an allowance above a lowered budget), is **set aside**: the default applies, the setting reads as `source` `set_aside` with a reason, and the log says so once per value (#417). The row is kept, so who chose it stays said. |
| `updated_at` | datetime | required | When it was last changed. |
| `updated_by` | enum | required | `InitiatedBy`: which surface changed it. Recorded for tracing a surprise; it decides nothing. |

Additive: a release from before it ignores the table.

### SpendRecord

**Attribution and history — not enforcement.** This is the record of what was
spent, on what, by which surface. It does **not** hold the ceiling and no code
path consults it before spending.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `discovery_run_id` | UUID | FK → DiscoveryRun, nullable | Null for non-discovery spend, e.g. mat colour. |
| `artwork_id` | UUID | FK → Artwork, nullable | Set for per-artwork spend. |
| `category` | enum | required | `discovery_tokens` \| `web_search` \| `image_research` \| `mat_color_vision` \| `conversation_tokens` \| `ask_tokens` — **`mat_color_vision` is written since 2026-10-02; see the note below. Nothing writes `conversation_tokens` since 2026-10-09**, and its rows still read and count. **`ask_tokens` is one row per Ask reply that was billed anything** (#337). |
| `model_id` | string | nullable | |
| `input_tokens`, `output_tokens` | integer | nullable | Null where the unit is not tokens. |
| `units` | integer | nullable | e.g. number of web searches. |
| `cost_usd` | decimal | required | What was actually billed. **0 on a row whose `cost_status` is `unknown`**, which is not a claim that the call was free: the column stays NOT NULL, because widening cannot make it nullable and a rebuild of the table raises the shape generation and refuses every rollback. |
| `cost_status` | enum | required, default `known` | *Added in wave 2b (2026-11-20, Chunk 35), widened, shape generation unchanged.* `known` \| `unknown` (`CostStatus`, `arrt/src/arrt/persistence/discovery_records.py`): whether `cost_usd` is the provider's figure, or a call that was sent and ended without saying what it cost (a read timeout, a dropped connection, a 5xx or 408, an unreadable 2xx body, an Ask reply cancelled mid-call). Every sum counts unknown rows apart (`SpendTotal`), so a month reads "at least $X, and N calls whose cost is unknown". The ledger never settles an unknown row: the generation lookup that could was measured answering 404 (`openrouter-api-findings.md`) and was not built. An older release sums such a row as $0 and writes `known` (measured on v0.11.0). |
| `occurred_at` | datetime | auto, indexed | Indexed for reporting windows. **Not** the basis of any ceiling — see below. |

> **`conversation_tokens` ships with its producer or not at all (2026-08-10).**
> *Its producer, the stored conversation, was retired on 2026-10-09; the rows it
> wrote stay in every month total, and `SpendRecord.conversation_turn_id`, which
> cited the turn, was dropped with the turns. Ask's replies write `ask_tokens`, one
> row per reply that was billed anything, with no run and no artwork: the owner
> ruled on 2026-10-09 (#337) that Ask's spend counts in the month's total, rather
> than being left to the provider's own figure. A reply stopped at the step limit,
> refused or abandoned still writes what its calls were billed before it stopped.*
> The category and its FK exist because intent-forming spends real money — a model
> call per turn, plus whatever the sample lookups cost — and Q4 asks what was spent
> and on what. The rule is written here because this table already carries one
> category that was declared before anything wrote it, and a month total that
> silently omits a whole paid path is exactly the failure recorded below. Whichever
> chunk builds the conversation writes the row in the same chunk, or declares in
> the plan that it does not and why.
>
> Conversation spend is **not** attributed to the run the conversation eventually
> seeds. The two are separate questions — "what did talking cost" and "what did
> asking for Kandinsky cost" — and folding the first into the second would make
> `estimated_cost_usd` unfalsifiable against the actuals, since the estimate never
> covered the conversation.

> **This table does not enforce the ceiling, and must never be made to.** The
> ratified Direction norm (`nonfunctional-requirements.md`) is that *spend ceilings
> are enforced by the provider, never by application code* — the hard cap is an
> OpenRouter per-key credit limit that refuses calls when exhausted. A local sum that
> fails open is indistinguishable from one that works: no error, no alert, just a
> bill. `halted_by_budget` is therefore derived from **the provider's refusal**, and "budget left"
> is read from `GET /api/v1/key` (`limit_remaining`), never from `SUM(cost_usd)`.
>
> What this table *is* for: per-run and per-surface cost attribution, the
> after-the-fact "what did this run cost", and monthly reporting. Those are real
> needs and none of them is enforcement.
>
> **`mat_color_vision` is written, with the work's `artwork_id`, since 2026-10-02**
> (`build-plan-after-review.md` Chunk 01). It was declared and unwritten from
> 2026-08-04: the producer (a vision call per work through `MatEngine`) returned its
> cost on `cost_usd` and nothing kept it, so the month total omitted every mat call.
> The acquisition queue prepares every accepted work unattended, which turns an
> occasional cost into a routine one, so the row is now written by
> `PreparationService` wherever it asks the model: a first preparation (from the
> queue or MCP's `regenerate`) and `choose_mat`. A row is written when the model
> answered, or billed for an answer it could not use; a call that never reached
> the model costs nothing and writes nothing. `model_id` names the model asked even
> when the colour fell back, since that is who billed. *(Since 2026-11-19 the row
> is written before the colour is, so a colour the store then refuses leaves the
> billed cost recorded where it used to leave none; and one work is prepared by one
> caller at a time, a second `prepare` or `regenerate` of it waiting for the first,
> while different works do not wait for each other.)*
>
> **The coupling the earlier deferral named is removed.**
> `record_spend` lives on `SpendService`, the ledger's own service, and preparation
> reaches it through a one-method protocol (`SpendLedger`), so it holds nothing it
> does not use.

> **Q4.** `category` separates `web_search` because it is billed per search rather
> than per token, so a token-only breakdown would misattribute cost. The earlier
> claim that it "may dominate token spend entirely — an unresolved open question"
> is **retired**: resolved 2026-07-20 at $0.03–0.25 per run against $0.13–0.24 of
> tokens, so worst case it roughly doubles a run. Search fees bill as OpenRouter
> credits, so the provider ceiling already covers both without this table's help.
>
> **`image_research` is re-search spend, and it attributes to the RESOLVE run**
> (2026-07-20). `discovery_run_id` points at the `kind='resolve'` run, which is the
> point of giving the re-search a row of its own; cost rolls up to the original
> intent through `DiscoveryRun.parent_run_id`. **This supersedes the earlier rule
> that it attributed directly to the originating run** — that rule existed only
> because there was no other row to attribute it to. Still true, and unchanged: the
> originating run never reopens, and its `status` stays `completed`.
>
> The re-search is `art_discovery(action='resolve_images')` — deliberately not
> a side effect of `art_review(action='reject_image')`, so that searching stays out
> of the review tool. It costs nothing today, so `image_research` rows are written by
> nothing yet; they are where a paid image provider's cost would land (corrected
> 2026-10-02, `build-plan-after-review.md` Chunk 05b). See `api-contract.md`.

### SourceSearch

> **Library-owned, in the catalogue file** (table `source_searches`, added in wave 2b,
> 2026-11-20, Chunk 33, #313). A new table, so `CREATE TABLE IF NOT EXISTS` reaches a
> file written before it and a release from before ignores it; the shape generation
> is unchanged (`arrt/src/arrt/persistence/sqlite_discovery.py`).

The newest search of one candidate work at one image source: when phase 2 asked,
what the source said, and whether its answer came after the run stopped waiting.
Designed from four questions (`SourceSearch`, `arrt/src/arrt/persistence/discovery_records.py`):
**(1)** Status, after a restart: has this plugin answered anything in the searches it
was asked; **(2)** phase 2: is any source still owed an answer for this work, so its
next pass waits for that source rather than for the window; **(3)** what each source
contributed; **(4)** retention: one row per work and source, the newest, so the table
grows with the works searched and never with the passes.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `candidate_work_id` | UUID | PK (with `provider`), FK → CandidateWork | The work searched for. Candidate works are never deleted, so nothing cascades. |
| `provider` | string | PK (with the work) | The source's name, the plugin's own. **Never a URL**: none of the four questions needs an address. |
| `asked_at` | datetime | required | When the run asked. |
| `outcome` | enum | required | `answered` \| `declined` \| `unreachable` \| `link_gone` \| `owed` (asked, and not answered within the run's window; its answer replaces it) (`SearchOutcome`). |
| `answered_at` | datetime | nullable | When its answer arrived; null while owed. |
| `images` | integer | required | How many images it handed over with that answer. |
| `late` | boolean | required | Whether the answer arrived after the run stopped waiting (the look's 30 s window), so the run settled the work without it; a late answer is written by the worker that received it, and the work's next pass reads it. |

> **Bounded reads.** Status counts each source's newest 100 searches
> (`SEARCHES_COUNTED`) through a covering index, `source_searches_counted` on
> `(provider, asked_at, outcome, answered_at, images)`, so
> the count reads that many index entries however many works were searched
> (measured by the chunk: 23 ms unbounded over 87,600 searches, a median of 1.33 ms
> bounded, for 12 sources, on one machine). A search the pass did not make (a
> plugin held back for the rest of a pass after three could-not-be-asked answers in
> a row, `HOLD_BACK_AFTER`, `arrt/src/arrt/library/sources/loading.py`) writes no row.
>
> **The index was replaced in audit wave 3** (2026-11-25): `source_searches_by_provider`
> did not hold `images`, which the hit rate reads, so each open drops it if it is there
> (`DROP INDEX IF EXISTS`) and creates `source_searches_counted`
> (`arrt/src/arrt/persistence/sqlite_discovery.py`). An index is not a shape the
> generation guard counts, so the generation stays where it was; an older release that
> opens the file creates its own index again beside it. The first open after the
> upgrade builds the index (measured at integration: 0.11 s at 100,000 rows, 0.58 s at
> 600,000, one machine). **The generation guard cannot see an index dropped**, only
> tables and columns; that is left open.

**What Status's sources table reads from it** (`_tally`, the same file; Status's
columns since audit wave 3, #313). Over each source's newest `SEARCHES_COUNTED` (100)
searches, one per work:

- **Searches**: how many there are (at most 100).
- **Answered**: those whose `outcome` is `answered`, `declined` or `link_gone`: the
  source said something, whether or not it held the work.
- **Answers with an image** (the hit rate): of those answered, how many handed over
  at least one image (`images > 0`). The screen says it as "60 of 80 answers".
- **Median latency**: the median of `answered_at − asked_at` over those answered that
  record an arrival time; an owed answer that arrived late counts its true latency. A
  source with no answered search reads "—" for the rate, with "no answers" under it,
  and "—" for the latency, never "0%" (`arrt/src/arrt/http/static/screens/health.js`).

Because the record keeps each work's newest search only, a rate or a latency is over
each work's newest answer, never its history, and says how the source does now.

### ResolveRunWork

Which `CandidateWork`s a `kind='resolve'` run covers. A join, nothing more.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `resolve_run_id` | UUID | FK → DiscoveryRun, required | Must reference a run with `kind='resolve'`. |
| `candidate_work_id` | UUID | FK → CandidateWork, required | |
| | | PK (`resolve_run_id`, `candidate_work_id`) | A work appears at most once per run. |

> **This entity exists because the 2026-07-20 re-search decision was incomplete
> without it** — caught by Critic review, not by the design that introduced the
> gap. Modelling the re-search as a `DiscoveryRun` and deriving its state from the
> run row silently assumed a coverage relation that nothing recorded. Two claims
> depended on it and neither was answerable: constraint 14's double-spend guard had
> no data to evaluate, on the only tool that spends money; and the CandidateWork
> table's "re-search in flight ⇒ an active resolve run *covering this work*" could
> not be computed. `art_discovery(action='status')` on a resolve run also had no way
> to say which works it was resolving.
>
> **It is a join, deliberately, and not a `resolve_run_id` column on CandidateWork.**
> A nullable column on the work would be a second copy of status living beside the
> run row — precisely the stored-truth-that-can-drift the readiness decision
> rejects, and it would lose the history of earlier resolve attempts. A join records
> a *fact about the run's scope*, which does not change when the run's status does.
>
> Constraint 14 is enforced against this table: at creation, a resolve run is
> refused if any requested work already appears in a `ResolveRunWork` row whose run
> is still `resolving_images`.

### Sighting

A page about a work that no installed source plugin reads: a holder seen, not yet
reachable (`source-plugins.md` § Sightings). Written when a search finds a page
(`FoundPage`) and no installed plugin claims it.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `wikidata_qid` | string | required | The work's Wikidata item. |
| `url` | string | required | The page. **Never sent to the browser**: it came from a registry anyone can edit (`security-model.md` § Direction). |
| | | PK (`wikidata_qid`, `url`) | A page found again is the same sighting. |

> **Two columns, because Q43 to Q45 need no more.** Q43 counts hosts, read from the
> URL, and Q43b groups the pages a plugin claims by host and plugin, from the same rows, over the works still open, read from `CandidateWork` and `Artwork` by item.
> Q44 gives each URL to the installed plugins' claims, and Q45 is a read by item.
> A host column would be a second copy of part of the URL. *Mine, 2026-10-03.*
>
> **Keyed by the item, not by a CandidateWork**, because a work is one item across
> every run that proposed it, and the only finder that offers pages answers only by
> item. A page found for a work with no item is not stored. Rows are never
> deleted: a page seen stays seen, and a plugin installed later is what Q44 asks
> about. Every page is stored, claimed by a plugin or not, since the plugins are
> asked when the rows are read; pages a run saw before claimed ones were stored
> were dropped, so Q43b fills from new runs only.

### RunCitation

A page a discovery run's phase-1 web search read (`source-plugins.md` § Pages a
search read). Written once, before any work phase 1 named, and never changed: a run stopped
after its works are stored has its pages for a later search of them. Table
`run_citations`.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `discovery_run_id` | UUID | FK → DiscoveryRun, required | The run whose search read it. |
| `url` | string | required | The page, as the search cited it. **Never sent to the browser**: it is a page from the open web (`security-model.md` § Direction). |
| `position` | integer | required | Its place in the search's order, from 0. A page cited twice keeps its first. |
| | | PK (`discovery_run_id`, `url`) | The search read a page once, however often it cited it. |

> **Keyed by the run, not by a CandidateWork**, because the search answered the
> run's intent, not one work: a search for an artist's paintings cites the
> gallery's artist page, which is about every work the run proposed. Q46 reads by
> run; a work reaches its pages through `CandidateWork.discovery_run_id`, which a
> re-search does not change. *Mine, 2026-10-05.*
>
> **Only what the search engine read**, never an address from the model's answer
> (`source-plugins.md` § Pages a search read). Nothing here says whether a page
> is reachable: phase 2 checks each one when it hands it over, since a name's
> answer can change between the run and a re-search.

### HistoryEvent

> **Library-owned**, in the catalogue file. Table `history_events`. *Built
> 2026-10-07, `build-plan-walls-work-and-trust.md` Chunk 03 (the owner's ruling 6
> of 2026-10-07: "events, from now on").*

One row per act, written where the act happens, inside its transaction where it
has one. **From now on**: nothing before the table existed is recovered, and past
hangs cannot be. Read newest first (`occurred_at`, then `rowid`), filtered by kind
and by wall (`GET /api/history`, `art_catalogue(action='history')`).

**Retention: every event is kept and nothing prunes the table.** It grows with acts, not with time: an
estimate (not measured on a deployed catalogue) is tens of rows on a busy day and a few megabytes a year,
far below `showings`, which the owner chose to keep as a log. A history outlives what it names, so a pruned
one would stop answering the question it exists for. The rule is the coordinator's inference of 2026-12-22
from the product's other logs (`showings`, scenes, kept pictures and Heresay's sent items are all kept), not
an owner's ruling. What would reopen it: the catalogue file's size on the health panel, or a history read
measured slow; a pruning pass would then run on the scheduler the feeds job uses.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `kind` | enum | required | `EventKind` (`persistence/records.py`): `get.started`, `get.finished`, `work.accepted`, `work.rejected`, `work.archived`, `work.restored`, `wall.hung`, `work.left_theme`, `work.excluded`, `work.allowed`, `scene.applied`, `scene.ended` (from 2026-10-26: one line per wall a scene pins, `work_id` its work, `detail` the scene's id, the wall's name, the work's title, and `lifetime` and `until` when applied or `how` it ended: `released`, `replaced` or `ran_out`, with `ended_at`, when it ended, since a run-out is noticed later). |
| `occurred_at` | datetime | required | |
| `work_id` | UUID | nullable; not a foreign key | The Library work. Null for a rejected candidate, which never became one (its id is in `detail`). |
| `run_id` | UUID | nullable; not a foreign key | The Get. |
| `wall_id` | UUID | nullable; not a foreign key | Programming's wall, held opaquely. What a wall's history filters on. |
| `theme_id` | UUID | nullable; not a foreign key | Programming's theme, held opaquely: what a hang was drawn from. |
| `detail` | JSON | nullable | The words the event is read by, copied at the time: `title`, `candidate_work_id`, `theme_name`, `wall_name`, `selection`, `works`, `run_kind`, `intent`, `status`, `reason`. |

> **No foreign keys, deliberately.** A history outlives what it names, and walls
> and themes are Programming's (seam rule 3). That is why `detail` copies names
> rather than leaving them to be joined. Every kind that names a wall carries
> `wall_name` from 2026-10-30 (`work.left_theme` and `work.excluded` gained it
> then), so a deleted wall's history still names it; an older event of those two
> kinds reads "a wall no longer recorded".
>
> **Who writes which kind.** The Library writes its own: `DiscoveryService` at
> each run start (`start_discovery_run`, `start_resolve_run`, `start_get_run`),
> each ending (decline, complete, fail, halt, cancel, and `interrupted` at
> startup), and each verdict; `CatalogueService` at archive and restore.
> Programming writes `wall.hung`, `work.left_theme`, `work.excluded`,
> `work.allowed`, `scene.applied` and `scene.ended` through
> `LibraryFacade.record`, which refuses any other kind,
> **after** its own change commits (after a split there is no shared transaction,
> and a history line for a hang that rolled back would be false).
>
> **Which act writes which, for a work leaving a wall** *(as built in audit wave 2b,
> 2026-11-20, Chunks 39 and 60; `arrt/src/arrt/programming/themes.py`)*. One writer,
> `Themes._record_left`, writes `work.left_theme` once for each wall the theme hangs
> on, for removing one work from a theme (`remove_from_theme`, which `DELETE
> /api/themes/{id}/works/{artwork_id}` and `art_theme(action='remove')` call), for HTTP's
> *Not this one again* with `scope=theme` (`leave_theme`), and for removing a selection
> (`remove_works_from_theme`, works × walls lines). `work.excluded` is *Not this one again* from every wall (HTTP
> `scope=every_wall`, MCP `art_display(action='not_again')`), and it leaves the work in
> its theme. Deleting a theme and retiring a selection write neither.

### CatalogueOpened

> **The file's own**, neither the Library's nor Programming's: one row in the
> catalogue file's `catalogue_opened` table, declared in `persistence/file.py`
> (`OPENED_SCHEMA`) beside the two adapters' schemas, and read and written only
> by the open. *Built 2026-11-19, `build-plan-audit-wave-2.md` Chunk 06;
> `schema_generation` added the same day, after the boundary review (the
> DECISION's dated amendment).*

Which release last opened the file, when, which catalogue shape that release's
code expects, and whether that open finished its migrations. It answers three
questions and holds nothing else: the operator's before a rollback (which
release last opened this, and when), the server's at start (was this file
opened by code expecting a shape this code does not know), and support's after
a failed upgrade (did the last open finish migrating).

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | integer | PK, `CHECK (id = 1)` | One row at most; the store enforces "at most one", and every open through `open_catalogue_file` writes it, so a file any release from 2026-11-19 on has opened has exactly one. |
| `release` | string | required | The opening release's version as its installed package states it (`importlib.metadata.version("arrt")`, which is `pyproject.toml`'s `version`). **A fact for the operator and the journal, not what the guard compares**: `develop` carries one version string across many schema changes. Checked before it is written: a release that does not start with three numbers stops the open (`UnreadableRelease`). |
| `opened_at` | datetime | required | When that open began, by the open's clock. |
| `migrations_completed` | boolean | required | Written false before the first migration and true after the last, so an open killed mid-migration leaves it false. |
| `schema_generation` | integer | nullable | The catalogue shape generation the opening code expects (`file.SCHEMA_GENERATION`, raised by hand at each migration and at any table, column or index taken away or redeclared; `arrt/tests/unit/test_schema_generation.py` holds it to the shape). Null only on a row a build from before generations wrote, until the next open; widening adds the column to such a row, which is why it is nullable. |

> **Not `PRAGMA user_version`**, which marks a migration in progress from its
> pre-migration copy until its last step (`backup.MIGRATION_BEGUN`). **A file
> whose row names a higher `schema_generation` than this code's is refused**
> before anything touches it (`NewerRelease`, naming both releases and both
> generations, and the copies beside the file that this code opens), and so is
> a generation it cannot read; a file at this generation or a lower one opens
> whatever `release` says, and a file with no row opens. A row with no
> generation opens unless its `release` is numbered later than this code's (the
> refusal the guard before generations made). The open that raises a file's
> generation copies the file first. The guard protects a downgrade only to a
> release that carries it: v0.11.0 and older ignore the table and start
> (`operational-spec.md` § Backup and Restore). Additive: no copy is taken for
> the table or its new column, and a release from before either ignores it.

### TvBinding *(display plane only)*

Everything about one specific television. **Not part of the catalogue** — this is
the entity that enforces the second Direction norm.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `wall_id` | UUID | required | The wall this television serves, from the display plane's own configuration. **By id only, never a foreign key** — see Relationships. |
| `artwork_id` | UUID | required, **unique per `wall_id`** | Reference to the catalogue's Artwork id. One television holds at most one image per work. |
| `tv_content_id` | string | **required when `upload_status = 'uploaded'`, null otherwise** | The TV's own identifier for the uploaded image. **A per-set cache key, not an identity** — see below. |
| `tv_thumb_md5` | string | nullable | **Modelled, and nothing writes it** (recorded 2026-08-06). It was to re-match after the TV loses or renames content; the display plane instead marks such a binding orphaned and uploads again, which costs one transfer and is correct even when nothing was renamed — fetching a thumbnail per work to compare hashes costs more than the re-upload it saves. The column stays because a future device driver may need it; the value is null on every row. |
| `render_fingerprint` | string | nullable | The composed file's modification time and size when it was sent, so a picture rewritten in place is sent again. *(Wave 4g, 2026-10-10: this said the file was the server's `ready/{artwork_id}.jpg`, stable across re-renders. The Player now composes its own picture, named by its composition key, so a new mat arrives under a new name; the fingerprint still catches a file rewritten in place.)* Without it a picture rewritten under a name the binding holds leaves the television showing the old composition indefinitely with every record agreeing. Null on rows written before this column existed, which counts as changed. |
| `uploaded_at` | datetime | auto | |
| `upload_status` | enum | required | `uploaded` \| `failed` \| `orphaned`. |

> `upload_status` is explicit because the 2024 `upload_file` caught every
> exception, logged, and still reported success — recording `tv_content_id =
> None` while the retry loop set `success = True`. A nullable id with no status
> makes that failure indistinguishable from "not yet uploaded".
>
> **`artwork_id` was globally `unique` until 2026-08-12, and that one word was the
> whole multi-display blocker.** `information-architecture.md` § More than one wall
> found it: the constraint says one row per artwork *across the entire
> installation*, so two televisions showing the same painting is a state the model
> forbids — each needs its own `tv_content_id` and only one row may exist to hold
> one.
>
> **The operator's ruling names why the fix is a widened key rather than a second
> identity** (2026-08-12): *our* artwork id is the identity, and it is independent
> of any per-renderer id. `tv_content_id` is closer to a **cache key** — it is
> whatever this particular set called the bytes after we uploaded them, it varies
> per television, and it is meaningless off that set. So the same work legitimately
> carries a different one per wall, and the key that was doing the work of an
> identity becomes (`wall_id`, `artwork_id`): what this row records is not "the
> artwork" but "what one television currently knows about one artwork".
>
> **`tv_content_id`'s constraint was `required` until 2026-08-06, and that could
> not be built.** A `failed` row has no id to record — that is what failed — so
> the two columns as written could not both be satisfied, and a builder would have
> had to choose silently between deleting the row (losing the distinction the
> status exists to draw) and inventing an id. The conditional form above is the
> reading that makes the entity coherent, and the display plane enforces it as a
> **check constraint rather than as care**: a row cannot claim `uploaded` without
> naming the identifier the television gave back, so the 2024 defect is unwritable
> rather than merely avoided. The absence of a row still means "never tried",
> which is the third state and the reason a failure keeps its row.

### KeptAnswer *(curation plane, `kept-answers.sqlite`; disposable)*

One answer a slow foreign source gave, kept so the next visit, and the next
process, need not ask again (`arrt/src/arrt/persistence/kept.py`). **Not part of
the catalogue**: a file of its own under `ART_ROOT`, holding no record and
referred to by none. General purpose: the store names no source; each use
registers a namespace with its own maximum age, size and codec. The registry's
page sections are its first users (namespaces `registry.artist.looked_into`,
`registry.similar`, `registry.work.looked_into`, `registry.search.looked_into`, and since 2026-10-06
`registry.people` (an unlinked artist's name search, keyed by the name), each
7 days and 512 answers).

A namespace may say of an answer that has something missing from it that it is asked
again sooner (`sooner`, 2026-12-24). It then counts as no answer to whoever can ask,
and goes on being the last one (`Kept.last`) for a reader that asks nobody and for a
page whose question fails, until its namespace's age. The registry's works, artists,
topics and searches do so with a picture Commons did not say anything of.

Two namespaces since 2026-12-23 (`build-plan-art-first.md` Chunk 03).
`registry.work_topics.known_for` holds the topics that may be said of a work not held,
keyed by its QID, as the others are kept. (A name's last part is the rule its answers
follow: when the rule changes the name does, so an answer kept under the old one is
never read, and is thrown away as it ages out.) **`today.finds` holds one day's finds**, keyed
by the household's date ("2026-12-23"): up to twenty works not held, the first
eight that day's and the rest to stand in for one accepted or turned down during
it, each with its reasons and its `form` (`picture`, `object` or `unsaid`: whether it was made to
hang, which the artist's, topic's and work's kept answers carry too), `whole`, false when the registry could not answer
for enough of them, so the next pass gathers the day again, and `beginning`, true
where there was nothing to go on and these are somewhere to begin, which the next
pass gathers again once there is. A new library's first three are not gathered at all:
they are the server's own list (`library/services/first_edition.py`), so the first page
has pictures before Wikidata is asked, and whether or not it answers. Kept 23 days, so the
job can tell what was shown lately and offer something else. Losing the file
costs one pass of the job. What the household has done about a find is never in
it: held, waiting, wanted and declined are read fresh on every call.

`registry.picture_mat`, since 2026-12-24, is the mat a picture on Commons gives,
keyed by the picture's address: `{mat}`, a `#rrggbb`, or null for a file that is no
picture or too large a one, which is an answer and is kept like any other. Not being
able to fetch it is not kept.

| Field | Type | Constraints | Description |
|---|---|---|---|
| `namespace` | string | PK part | The use the answer belongs to. Two uses never read each other's answers, and a name is registered once per open file. |
| `key` | string | PK part | The question, as JSON of the caller's key (a QID, or a tuple of words and flags). |
| `value` | string | required | The answer, as the namespace's codec wrote it. The registry's are JSON of their answer dataclasses, read back strictly: a field added, removed or retyped since makes it unreadable. |
| `written` | float | required | When it was kept, in seconds since the epoch. **Q29**: an answer is used while `0 <= now - written < max_age`, the maximum age the namespace sets today; otherwise it is a miss and is deleted. |
| `expires` | float | required | `written` plus the maximum age it was kept for. Read only at open, to throw away the answers of a namespace nobody registers any more. |
| `used` | integer | required | A counter, larger for more recent use: a `put` and every hit raise it. Resumed from the file's largest at open. |

**What the store enforces, Q30.** On every `put`, the namespace's answers older
than its maximum age go first, then those beyond its size, least recently used
first: so each namespace holds **at most** its size, and a burst in one (a
typed search) never evicts another (an artist's page). At open, every answer
past its `expires` goes, whichever namespace. Nothing bounds the file as a whole
beyond the sum of the registered sizes and the expiry of the unregistered.

**What is never kept, which is the callers' rule and not the store's.** A
failure: callers `put` only what answered. A registry's "no such item": an item
can be created. The library's own marks (*Held*), which are read fresh on every
call and never stored with the answer.

**Once open, every failure is a miss.** An entry its codec cannot read is
deleted and asked again; a read or write the disk refuses is logged and the page
goes on without it. At open, a file that is not a database, is damaged, or is of
another format (`PRAGMA user_version` other than `FORMAT`) is replaced; a file
that cannot be created at all stops the start, as an unwritable `ART_ROOT` stops
the catalogue.

> **Trust.** A registry answer read back from this file is the client's own
> earlier output, with its image URLs already narrowed to Commons files
> (`security-model.md` § Registry text). The file sits beside the catalogue
> under `ART_ROOT` and is no easier to write than it is, so it adds no path for
> outside text that the catalogue does not already have.

## Relationships

- An **Artist** has many **Artworks** (one-to-many, optional — anonymous works
  have no artist).
- An **Artwork** has many **Sources** (one-to-many). Exactly one may be
  `is_primary`.
- An **Artwork** has one **Original** (one-to-one) and many **Renditions**
  (one-to-many, one per `kind` × geometry).
- An **Artwork** has many **MatColors** (one-to-many), of which exactly one is
  `is_current`.
- An **Artwork** belongs to many **Themes** and a **Theme** contains many
  **Artworks** (many-to-many via **ThemeMembership**).
- A **DiscoveryRun** produces many **CandidateWorks** (one-to-many). A
  **CandidateWork** has many **CandidateImages** (one-to-many), of which at most one
  has `is_selected`. A **CandidateWork** becomes at most one **Artwork**, and on
  acceptance its **CandidateImages** become that Artwork's **Sources** — the
  selected one as `is_primary`, the rest retained as alternates. The
  candidate-side and catalogue-side shapes mirror each other deliberately, so
  acceptance is a promotion rather than a transformation.
- A **DiscoveryRun** with `kind='resolve'` **covers** many **CandidateWorks**
  (many-to-many via **ResolveRunWork**), and a work may be covered by many resolve
  runs over its life — but by at most one *active* run at a time (constraint 14).
  This is a different relation from the one above: `CandidateWork.discovery_run_id`
  records which run **proposed** the work and is its provenance (**Q5**); coverage
  records which run is **re-searching** it. Overloading provenance to mean coverage
  would destroy the provenance, and `parent_run_id` cannot serve either, because a
  resolve run covers a *subset* of the parent's works.
- A work's **Sightings** are matched to it by Wikidata item, not by a foreign key:
  to every **CandidateWork** and **Artwork** carrying that `wikidata_qid`.
- A **DiscoveryRun** accrues many **SpendRecords** (one-to-many).
- An **Artwork** has many **WorkFacets** (one-to-many), unique per (`kind`,
  `value`). Its `artist` facet is derived from the work's **Artist** when read,
  never stored (§ WorkFacet). A work with none is ordinary rather than broken — it means nothing was
  published and nothing has been inferred yet.
- **WorkFacet** and **Affinity** share the `kind` vocabulary and are joined on
  (`kind`, `value`) rather than by a foreign key. **Deliberately a value join:** an
  affinity may name a movement no work in the catalogue has yet, which is the
  normal state for taste that runs ahead of the Library — and an FK would make
  that judgment unwritable, the same reason `Affinity.value` is not an FK to
  `Artist`.
- An **Affinity** may resolve to one **Artist** (many-to-one, optional). **The
  optionality is not an edge case:** an affinity naming an artist the catalogue
  has never heard of has no Artist, which is the normal state for the artists
  this product exists to surface.
- A **Wall** hangs at most one **Theme** (one-to-one, optional, via
  **ThemeAssignment**), and a **Theme** may be hung on many **Walls**. **The
  many side is the point:** two rooms showing the same theme is one theme and two
  assignment rows, never a duplicated theme.
- ~~A **Wall** has one **Directive** (one-to-one, seeded with the wall).~~
  *(Retired in wave 4g, 2026-10-10, with the entity.)* Advances are still per
  wall: *next* and *show now* republish one wall's schedule, so stepping one
  room does not step the others.
- A **TvBinding** references an **Artwork** and a **Wall** across the plane
  boundary — **by id only, never by foreign key**, because the two planes do not
  share a database. This is why `wall_id` on that table carries no FK while the
  identical column on **ThemeAssignment** does: the catalogue can enforce what it
  owns, and the display plane holds a copy of an id it was configured with.
- A **Client** drives many **Displays** (one-to-many, via `Display.client_id`),
  one per output; a **Display** shows at most one **Wall** (via
  `Wall.display_id`). A wall nobody shows, a display with no wall and a client
  with no displays are all ordinary.
- A **Client** holds many **LabelOutputs**; a **LabelOutput** captions at most one
  **Wall**, and a wall has any number, on any clients.
- **Nothing in the catalogue points at a device.** A Wall is a place; which
  television or panel serves it is the client's, and the catalogue holds only
  which client and the output's name, and is rebuildable without knowing more.

## State Machines

### Artwork

```
(created from an accepted CandidateWork)
        │
        ▼
    accepted ──archive──▶ archived
        ▲                     │
        └──────restore────────┘
```

- Creation — a `CandidateWork` is accepted; the Artwork is minted, its
  `CandidateImage`s become `Source`s, and acquisition and preparation begin.
- `accepted → archived` — removed from circulation without losing the record or
  its mat history. If the work is the **Directive**'s pin, archiving withdraws
  the pin; that rule and its reasoning live with the Directive entity and are
  deliberately not restated here. *(Wave 4g, 2026-10-10: the directive is gone;
  archiving a work patches it off every wall's feed, through the Library's
  `work.archived` event.)*
- `archived → accepted` — restoration is permitted; renditions may be stale and
  are checked via `source_content_hash`.

Rejection has no Artwork state: a rejected work never becomes one. Suppression of
re-proposal is `CandidateWork.work_dedup_key` (**Q3**).

### DiscoveryRun

```
kind='discovery':

resolving_works ──┬──────────────────────────▶ resolving_images ──▶ completed
   (phase 1)      ┊                                (phase 2)
                  ┊┄┄▶ awaiting_approval ──┬──▶ resolving_images
                                           └──▶ declined

  ┊┄┄▶ retired 2026-10-07: no run enters awaiting_approval now (asking is the
       approval, #290). A run stored there before still leaves it by approve,
       decline or cancel, so those edges stay.

kind='resolve':          (the re-search — phase 2 only)

                                          resolving_images ──▶ completed
                                            (entry state)

{resolving_works, resolving_images} ──┬──▶ failed
                                      ├──▶ halted_by_budget
                                      └──▶ interrupted   (curation startup reconciliation)

any of {resolving_works, awaiting_approval, resolving_images} ──▶ cancelled
```

**`failed` and `halted_by_budget` are drawn from both working states, not only
from phase 2 (corrected 2026-07-27, when the machine was first implemented).**
Phase 1 makes model calls and can search the web, so it both spends and can
break; drawing these only from `resolving_images` left the run that actually
broke during phase 1 with no ending that says so. They are refused from
`awaiting_approval`, which is the other half of the same rule: nothing is
executing there, so neither ending would be describing something that happened.
`cancelled` stays available from all three, because a curator looking at a work
list may simply want the run gone — which is a different act from declining it.

The three groupings above are not cosmetic. **A run can end by breaking, by being
refused credit, or by having its process stopped exactly when it is the process
doing the work** — which is why those three share a source set, and why
`awaiting_approval` is in none of them.

**Runs left in a PROCESS-HELD state are reconciled to `interrupted` when the
curation plane starts (added 2026-07-20; scope corrected same day).** Without this,
the state machine had no edge for *process death* — every one of its terminal states
required the run's own process to write it, which a crashed process by definition
cannot do.

> **`awaiting_approval` is deliberately excluded, and getting this wrong was the
> first version of this fix.** The justification for reconciliation is that a run
> only advances while the process that owns it is alive — which is true of
> `resolving_works` and `resolving_images` and **false** of `awaiting_approval`.
> That state advances when the *curator* calls `approve`; it is durable, human-held
> state that is *supposed* to outlive a restart. Reconciling it would let a
> `systemctl restart` — the documented deploy step — silently destroy a pending
> decision along with the phase-1 spend already incurred to produce it, and curation
> is restarted constantly during development. A rule justified by process liveness
> must apply only to states process liveness actually governs.
>
> Nothing else depends on the wider scope: a `resolve` run can never enter
> `awaiting_approval`, so coverage release and constraint 14 are unaffected.

Reconciliation logs one WARNING per run it moves, carrying the run id and prior
status — see `observability-strategy.md` § What Each Failure Looks Like. That line
is the *only* signal a run died, because the dying process cannot report its own
death.

**This was a real defect and it was self-inflicted.** The re-search decision
rejected a stored `resolving` verdict on the grounds that "a crashed resolve run
would leave the work reading `resolving` forever with nothing to correct it" — then
moved the truth to the run row without re-asking that question of the run row. The
defect moved with it, and got worse: combined with constraint 14, a crash left the
covered works **permanently un-re-searchable**, silently, on the only tool that
spends money. The curation process's memory bound (the retired unit's `MemoryMax`, the
container's `mem_limit` since the server moved) exists precisely to cause OOM kills,
and a deploy is a restart — so this is routine, not exotic.

**Why startup reconciliation rather than timeouts or heartbeats:** a run in a
process-held state only advances while the curation process that owns it is alive,
and there is exactly one such process (one systemd unit). If curation is starting,
no previously-recorded run is running, so the inference is total rather than
heuristic — no timer to tune, no liveness field to keep fresh, and nothing that can
be wrong.

**`interrupted` is its own terminal state, not a flavour of `failed`.** The rule
below — each terminal state describes a different thing and none may absorb
another — applies to this one too. "The process was stopped underneath it" and
"something broke" call for different operator responses: an interrupted run is
simply re-run, a failed one is investigated. Folding them together would need a
free-text reason field to tell them apart again, which is the absorption the rule
exists to prevent.

`interrupted` is terminal, so reconciliation also releases `ResolveRunWork`
coverage — which is what makes the works re-searchable again.

A `resolve` run enters at `resolving_images` and can never reach `resolving_works`,
`awaiting_approval`, or `declined` — phase 1 already happened on the parent, so
there is no work list to approve or decline. A `get` run enters the same way and
for the same reason: the curator named every work, by its item, so there is no
list to draw up. Every other state behaves identically,
which is the point of reusing the entity: `status`, `cancel`, `halted_by_budget`,
and spend attribution all work on a re-search without a line of new machinery.

`cancelled` is reachable from `resolving_works`, `awaiting_approval`, and
`resolving_images` — a run stopped on request while it was working. It is the
terminal state behind `art_discovery(action='cancel')`; a run that spent money
before being cancelled keeps its `actual_cost_usd`, because the spend happened.

**Each terminal state describes a different thing, and none may absorb another.**
`completed` (it finished), `failed` (something broke), `halted_by_budget` (the cap
fired), `declined` (the curator saw the work list and its price and said no),
`cancelled` (stopped on request mid-flight), `interrupted` (the curation process was
stopped underneath it — re-run it, do not investigate it). *(The count is
deliberately not stated: it read "four" while listing five, then "six" while another
sentence still said four. A number that must be maintained in prose gets it wrong.)*
Collapsing any
of them makes a deliberate choice indistinguishable from a malfunction — the same
mistake this artifact already refuses to make for `halted_by_budget`, and the same
reason `api-contract.md` requires an agent to be able to tell "you are out of
money" from "the fetch failed".

`awaiting_approval` is no longer entered (*retired 2026-10-07*, the owner's ruling 3
in `ia-proposal.md` § Rulings (2026-10-07)): every run goes straight to phase 2, and
the state survives only for runs a file written before then holds, which approve and
decline still answer. It used to be entered when the resolved **work count** crossed
the configured threshold; the amendment below records why the threshold counted works.

> **Amended 2026-07-20** from "the phase-2 estimate crosses the configured
> threshold". The gate was originally framed on cost. Once real per-run costs were
> measured ($0.16–0.49), a dollar threshold was gating on the axis that does not
> matter — it either never fires, or fires at a number that means nothing to a
> curator. The judgement the gate exists to invite is *scope*: "you asked for Dalí
> and I found 200 works — really?" Count is what a curator can act on at a glance.

`completed` covers runs where some works were `unresolved`. A run that resolved 34
of 40 works succeeded partially; it did not fail.

### CandidateWork

```
   ┌─────────────────────────────────────────────┐
   │                                             │
   ▼                                             │
pending ──┬──▶ accepted  (mints an Artwork)      │
          ├──▶ rejected  (terminal; suppresses)  │
          └──▶ wanted ───────────────────────────┘
               entered ONLY via want — directly, or
               through reject_image on the scan on offer
                    │
                    ├──▶ accepted   via set_verdict
                    └──▶ rejected   via set_verdict
```

`wanted` is **not terminal**. It returns to `pending` once a resolution attempt
selects a fresh instance, and it must not write `work_dedup_key` suppression —
that is reserved for `rejected` (**Q11**).
**The curator may also leave it directly** via `set_verdict` — accepting the best
instance on offer, or giving up on the work — which is why the two edges above
exist (added 2026-07-20; the diagram previously drew no exit but `set_verdict`
constrains only its *target* value, so the transition was reachable and unmodelled).

**Terminal verdicts are never overwritten by a resolve run (decided 2026-07-20).**
`verdict` has two writers — the curator through `art_review`, and a resolve run
completing — and only the curator's is authoritative. A resolve run writes
`pending` **only if the work is still undecided (`pending` or `wanted`) when it finishes**;
if the curator has since accepted or rejected it, the run's result is **reported,
not applied**, and the verdict stands. Without this rule a resolve completing after
an accept writes `pending` over `accepted`, leaving a work with an `artwork_id` and
a non-accepted verdict — a combination nothing else in this model can produce or
repair. Constraint 14 does not cover it: that guards resolve-run *creation*, not
the write at completion. Note the guard lives at the completion write, not on
`set_verdict`, which stays available at all times — a curator must never be blocked
on a background job.

**The three situations inside it are distinguished without storing them
(decided 2026-07-20).** The verdict was carrying "not yet re-searched",
"re-search running", and "re-search found nothing" as one indistinguishable
value, so a curator could not tell a pending job from a dead end. The fix is not
more enum values — it is to stop conflating curator *intent* with job *state*:

| Situation | How it is known |
|---|---|
| Curator wants it; nothing running | `wanted`, and no `ResolveRunWork` row for it on a run in `resolving_images` |
| Re-search in flight | A `ResolveRunWork` row for this work whose run is in `resolving_images` |
| Re-search found nothing | `resolution_status = unresolved` — see above |

`wanted` therefore means exactly one thing: *the curator wants this work and holds
no scan of it they would accept*. It is a statement of intent, and intent does not
change when a job starts or finishes.

**This follows the readiness decision rather than re-litigating it.** Storing
"re-search running" as a verdict value would create a second truth beside the run
row, and the two can disagree — a crashed resolve run would leave the work reading
`resolving` forever with nothing to correct it. Derived state cannot drift from the
thing it is derived from. See `architecture.md` § readiness.

**Entry is single-path by construction (decided 2026-07-20, amended 2026-10-02).**
`set_verdict` does **not** accept `wanted`; `want` is the only way in. On
2026-07-20 the way in was `reject_image`, because two paths had reached the old
`awaiting_better_image` and only `reject_image` set `rejected_at`, so a re-search
could legitimately return the image the curator had just rejected — the exact
suppression failure **Q11** exists to prevent, reappearing on the instance scope.
On 2026-10-02 (#168) the verdict became `wanted` and its entry became `want`, which
takes the scan being turned down as an optional argument and suppresses it in the
same transaction as the verdict. The reason survives the move: **turning a scan
down is still the only way to suppress one**, and a verdict reached by naming a
scan always suppresses it. `want` naming no scan suppresses nothing, because a
work found with no scan has nothing to turn down. `reject_image` makes a work
`wanted` only when the scan was the one on offer; turning down an alternate
suppresses it and leaves the verdict where it was.

## Constraints

**How the store says a write failed** *(since 2026-11-19)*. A row the file refuses
(a key or a constraint) is a `StorageError`, worded for whoever asked. A fault of the
database itself (another process holding its lock, a file that cannot be opened, a
full, read-only, failing or corrupt disk, read from SQLite's result code) is a
`StorageFault`, raised in place of the driver's own error, so nothing above the
persistence layer imports the driver to recognise it. An error of the statement
itself (a table or a column the file does not have) is neither, and reaches the
caller as the driver raised it. A commit the file refuses rolls the transaction back, so none of its
writes is read back afterwards as if kept, and so does a single write outside a
transaction that fails (`persistence/durable.py`).

1. **At most one Theme hangs on a Wall, enforced by `ThemeAssignment.wall_id`
   being the primary key.** There is nothing here to detect or reconcile: a second
   theme on a wall is a row the store will not accept. A wall with no assignment
   hangs nothing, which is an ordinary state and not a violation.

   **Built 2026-08-12.** The single-wall predecessor is gone: `Theme.is_active` and
   the `themes_one_active` partial index are dropped — the first column this schema
   has ever removed — and the migration establishes a wall, names it from
   configuration, hangs whatever was active and carries the singleton directive's
   counter and pin onto it.

   **Automatic promotion was removed twice, not once**, which is worth recording
   because the plan only knew about one of them. `reconcile()`'s promote-the-oldest
   was the known case. `add_theme` also activated a theme when no other was active —
   the same rule reached by a second route, equally indefensible once a wall has to be
   named, and invisible to anyone searching for the first. With N walls there is no
   defensible answer to which theme should appear on a wall the curator has not hung
   anything on, so the honest empty state is what a wall gets.

   *This constraint read "Exactly one Theme has `is_active = true`" until
   2026-08-11, which the index had never enforced and the empty catalogue had
   always contradicted. It was found by Critic review (R-8) being reasoned from — a
   decision about deleting the active theme argued from an invariant the store does
   not have. An absolute here is not a stronger claim than a bounded one; it is a
   claim a reader will act on. The replacement above is stated as what the key does,
   which is the form that cannot drift from the store.*
2. **Exactly one MatColor per Artwork has `is_current = true`.**
3. **At most one Source per Artwork has `is_primary = true`.**
4. **A Rendition is stale when its `source_content_hash` differs from its
   Artwork's Original `content_hash`.** Stale renditions are regenerated, never
   served. **This is necessary and, for `kind = 'wall_preview'`, not sufficient
   (amended 2026-08-10, when it was `thumbnail` that was drawn from the canvas;
   moved to `wall_preview` 2026-10-07).** Every other rendition is drawn from the
   Original, so comparing against it answers the whole question. A wall preview is
   drawn from the *`tv_display` rendition* whenever one is current — it is the
   model's only derived-from-derived row — and composing or recomposing that canvas
   never touches the Original, so this invariant reports "current" for a preview of
   an image that has since been redrawn. A wall preview is additionally stale when
   its `generated_at` does not postdate the `generated_at` of the rendition it
   would be made from now. **Enforced at `ThumbnailService._drawn_from`, not in
   `list_renditions`/`view.stale`** — a reader implementing a second consumer will
   not find it in the shared predicate, and that separation is deliberate
   (`architecture.md`). The two states that reached a curator before this was
   added: a card badged "wall render" showing the unmatted master, and a mat
   colour they set that changed the wall and not the picture in front of them.
   **Was open (#116, closed 2026-10-10 by wave 4g)** for the wall preview: nothing recorded what a cached one was actually drawn
   from, so the mirror — canvas-derived bytes served under an `original` badge
   once the canvas file goes — was reachable and needed provenance on the row.
   *(Wave 4g, 2026-10-10: the amendment above no longer applies. The `tv_display`
   canvas is gone, a wall preview is drawn from the Original like every other
   row, and `_drawn_from` went with it, so the shared predicate is the whole
   answer for every kind. The migration forgot every `wall_preview` row, so none
   drawn from a canvas survives; #116's premise is gone with it.)*
5. **`Original.byte_size` must be greater than zero.** A zero-byte original is a
   known download failure — the 2024 code detected and deleted these inline; the
   constraint makes it impossible to record one as valid.
6. **All stored paths are relative to `ART_ROOT`.** No absolute paths in any
   record. This is what makes the catalogue portable between planes and machines,
   and it is the fix for `/home/<user>/art` having been hardcoded in `config.py`.
7. **Suppression has two scopes and they never share a key.**
   a. A `rejected` **CandidateWork**'s `work_dedup_key` suppresses that *work* from
      future proposals, unless the curator explicitly reconsiders it.
   b. A **CandidateImage** with `rejected_at` set is excluded from re-selection for
      its work, and this must leave the work itself eligible. Acceptance honours
      it too *(since 2026-11-19)*: a turned-down scan stays a candidate and is
      promoted into no `Source` of the work, which has no field to carry the
      rejection, so a promoted one would return as an ordinary alternate that a
      retry or a better-image flow offered beside the real ones.
   Enforcing (b) through (a) is the failure mode: turning down a scan would
   blacklist the painting. **Q11.**
   **(b) is scoped to the URL, not to the row that holds it** *(added 2026-08-03,
   when the re-search was first built and immediately defeated it)*. A work holds
   **at most one instance per `url`**: recording one it already has returns the
   instance already held rather than adding a second. Without that, suppression
   lasts exactly as long as nothing searches again — a re-search re-offering the
   same URL, which is the normal case because museums do not move their images
   between two searches a minute apart, wrote a fresh row with a null
   `rejected_at` and selected it. The curator asked for a better scan and was
   handed back the one they had just turned down, with nothing anywhere recording
   that it was the same image. The rule also retires the duplicate alternate a
   second search would otherwise add to every review card.
8. **Exactly one CandidateImage per CandidateWork has `is_selected = true`**, while
   the work has any unrejected instance **that clears the display floor**. There
   are two selectionless states, not one, and they are different situations for a
   curator:
   - *Every instance rejected.* The work re-enters phase 2 rather than sitting
     selectionless.
   - *Every surviving instance below the floor.* Selection declines them all —
     that is what the floor is for, so nothing under it is ever chosen without
     being asked for. The instances are still shown, still labelled with the size
     they would appear at, and still choosable; what does not happen is an
     automatic choice. **Acceptance is refused until one is chosen explicitly**,
     because promoting with no selection mints an artwork whose every source is
     `is_primary = false` — no record of which scan produced the original, and a
     work on the wall nobody picked.

   > The second state was reachable and undescribed until 2026-08-03: the
   > constraint named only the rejection case, while `selection.best` had declined
   > below-floor instances since the floor was introduced. The guard that now
   > refuses acceptance is what makes the constraint true of the code rather than
   > only of the intent.
9. **A CandidateWork with `resolution_status = unresolved` is never presented as
   accepted-able**, and never silently omitted from the run's results. It is
   reported. **Q12.**
10. **`Artwork.description` may contain only `<i>` and `<b>` markup.** Sources
   return `<p>` and `<em>`; these are normalised at ingest. The label renderer
   passes description text to Pango markup, so unescaped or unexpected markup is
   a rendering failure — today `art.py` does this substitution inline at render
   time, which means every renderer must remember to.
11. **`halted_by_budget` is derived from the provider's refusal, never from a local sum.**
    The ceiling is an OpenRouter per-key credit limit; no application code path
    stands between the product and an unbounded bill (ratified Direction norm,
    `nonfunctional-requirements.md`). `SpendRecord` is attribution and reporting
    only. Where "budget remaining" is shown, it is read from `GET /api/v1/key`
    (`limit_remaining`), which cannot drift from a local tally because it is the
    authority. Reporting windows follow the provider's reset: **midnight UTC**, so
    the month is the UTC calendar month, not the operator's local one.
    *(Amended 2026-07-20 — this constraint previously specified an application-side
    monthly sum, which is exactly the defect the norm was ratified to prevent.)*
12. **An Original's `display_fit` is derived wherever it is needed, from a single
    service-layer function — and is never stored.** *(Amended 2026-07-20; this
    previously required derivation at acquisition and storage on the row.)* The
    verdict depends on panel geometry and mat configuration, both deployment
    values, so a stored verdict is a claim about one specific TV that no longer
    holds when the TV changes — and nothing would report the drift. The original
    intent, "resolution policy in one place rather than implicit in each renderer",
    is now met by the service-layer norm (`architecture.md` § Direction): the review
    grid and the renderer call the same function, and neither has a policy of its
    own. *(2026-10-08, wave 4b: the verdict is judged against the quality profile,
    a deployment's minimum in pixels, rather than panel geometry. The rule stands
    for the same reason: the minimum is a deployment value too.)*
13. **`Source.rights_status` is recorded for every source, including `unknown`.**
    Absence of a value is not permitted — "we did not check" and "we checked and
    could not tell" are different facts, and only the second is honest as
    `unknown`. **Rights gate nothing (decided 2026-07-20)** — the value is
    display-only, surfaced in the review grid as a *provenance and source-quality*
    signal rather than a legal one, because a holding institution's own
    public-domain scan is usually the authoritative file while unknown-rights
    images are more often downstream reproductions. Private household display keeps
    the legal stakes genuinely low, and the corpus is deliberately in-copyright, so
    a filter would contradict a decision already made. **Reopen if** the product
    gains sharing or export, or the catalogue itself becomes public — those change
    the analysis, and this is recorded so the trigger is recognisable rather than
    rediscovered.
    **Reopened 2026-10-08 for public channels only** (`feeds-and-players.md`
    ruling 5): sharing arrived as public channels, and a channel carries only works
    whose chosen image is `public_domain`, refusing `unknown`. Private walls are
    unchanged, and rights still gate nothing there.
14. **A CandidateWork is covered by at most one active `resolve` run at a time.**
    Coverage is recorded in **ResolveRunWork**; the constraint is enforced at
    run-creation time by checking that table — `resolve_images` refuses any work id
    appearing in a `ResolveRunWork` row whose run is in a **non-terminal** status,
    and names the offending ids in the refusal rather than silently deduplicating.
    Without this, double-submitting the same ids searches twice for one result,
    and would spend twice if a paid image provider is ever added.
    **"Non-terminal" is safe to key on only because of startup reconciliation** (see
    State Machines). Every terminal state *except* `interrupted` is written by the
    run's own process — which is precisely why `interrupted` had to exist: without
    it, a crash left no writer for the terminal state, and this constraint would
    refuse those work ids forever. The guard against double-spend must not become a
    permanent block, which is exactly what it was before reconciliation was
    specified.
    *(Corrected 2026-07-27, when this was first implemented.)* This constraint
    previously added: "Note a run sitting at `awaiting_approval` also holds its
    coverage, and that is correct." **It cannot.** Coverage rows name a
    `kind='resolve'` run, and the State Machines section says in as many words
    that a resolve run can never reach `awaiting_approval` — the reconciliation
    note above even relies on that fact to argue coverage release is unaffected.
    So the two halves of this artifact disagreed, and the dead half had reached
    `operational-spec.md` as a remedy telling an operator to approve a run that
    cannot exist. A live coverage-holding run is always `resolving_images`.
15. **`wanted` is reachable only through `want`** *(amended 2026-10-02; it read
    "`awaiting_better_image` is reachable only through `art_review(reject_image)`")*.
    When `want` names a scan being turned down, the path that sets `rejected_at` and
    the path that sets the verdict are the same transaction, so instance suppression
    can never be skipped; naming none suppresses nothing. `reject_image` reaches
    `wanted` only through `want`, and only for the scan on offer. `set_verdict`
    rejects the value with an error naming `want` — see `api-contract.md`
    § `set_verdict` cannot set `wanted`. Enforced by the service (the store's
    `verdict` column holds any string; nothing below the service refuses one), and
    pinned by `arrt/tests/unit/test_discovery_constraints.py` § 15.
16. **A re-fetch never lowers the quality of the image a work already holds: a
    `partial_tiles` result does not replace a held Original unless that Original is
    itself recorded as `partial_tiles`.** *(Added 2026-08-04.)* Re-acquisition is an
    ordinary operation the surface actively invites after a partial result, so the
    guarantee a curator needs is that asking again cannot cost them what they have.
    Chunk 18A's staging discipline established half of it — a fetch that *fails*
    replaces nothing — and this is the other half: a fetch that *succeeds partially*
    must not either. Without it `Original.fetch_status` and `Source.last_fetch_status`
    are written and displayed while no decision reads them, and the tool tip on
    `retry_acquisition` promising that a retry is safe is true only for the failure
    case it happens to name. **A fetch asked for as a better scan** (`better_only`,
    2026-12-29) **is held to more: it replaces nothing unless it is whole and longer
    on its long edge than the image held**, partial or not. An ordinary re-fetch still
    compares no sizes, since moving a work to another holder's smaller file is a
    curator's choice.
17. **A work carries a given (`kind`, `value`) facet at most once, enforced by the
    `work_facets_once_per_work` unique index.** *(Added 2026-08-12 with the
    entity.)* A work is Baroque once. **Load-bearing rather than tidy:** the number
    a curator reads beside a facet option is a plain `COUNT(*)` over this table,
    chosen precisely because the index makes `COUNT(DISTINCT artwork_id)` the same
    number — so a duplicate row would inflate the count while the grid it labels
    still showed that work once, which is a wrong number with nothing on screen
    contradicting it. Above the index, `CatalogueService.record_facet` returns the
    row already held rather than writing a second, so re-recording a claim is a
    no-op; the index is what protects a catalogue written by anything else. The
    stored `derivation` is the *first* recording's and is never relabelled by a
    later one, because a sweeping inference pass must not be able to quietly
    restate a museum's own value as a guess.

    **The comparison is quality, not recency, and it is deliberately coarse.** Only
    the complete/partial distinction is read. Pixel count is *not* consulted: a
    complete fetch from a smaller scan is a legitimate re-acquisition — a curator
    switching to a different institution's file — and refusing it would make the
    guard second-guess a choice acceptance already made. Two partials replace each
    other freely, because neither is authoritative and the second may hold more
    tiles; nothing in a tile count is comparable across two runs.

    **A null `fetch_status` counts as complete.** Rows written before the column
    existed cannot be distinguished, and the protective reading costs nothing real:
    a partial replacing an unknown was never an improvement worth having, while the
    permissive reading reintroduces the data loss for exactly the oldest rows.

    A refused promotion is **not** a failed fetch. The staged file is discarded, the
    held original and its `Source` row are untouched, and the result says plainly
    that the work kept the better image it already had — recording it as a failure
    would put a `failed` status on a source that just answered correctly, and send
    whoever read it to a museum that is working.

## Rotation is host-driven, and the product owns its timing

> **This section corrects an earlier assumption in this artifact.** Rotation
> ordering and timing were initially listed as "deliberately not modelled — owned
> by the TV's own art-mode slideshow settings". Verifying the Samsung art API
> against the `samsungtvws` source proved that wrong, and the correction changes
> the model rather than being a footnote.

The TV supports exactly **one** user-upload category (`MY-C0002`), and its native
slideshow can only be scoped to a whole category — `set_slideshow_status` takes
`duration`, `type`, and `category_id`, and no content-id list. There is no album,
playlist, or non-destructive "remove from rotation" verb.

Taken at face value that forces delete-and-re-upload on every theme switch. But
the library author's own production examples
(`async_art_slideshow_anything.py`, `async_art_update_from_directory.py`) **never
call `set_slideshow_status`.** They keep the full library on the TV and drive
rotation from the host with a local timer calling `select_image(content_id)`.

**This product adopts host-driven rotation.** The consequence for the model: an
active theme becomes a *host-side pointer into a TV-side content library*, and
rotation timing becomes this product's data rather than the TV's setting.

### Rotation — how a wall plays its theme

How long each work stays up and whether it plays shuffled are **fields on Wall**
(`rotation_interval_seconds`, `shuffle`, § Wall), not on Theme. *(Moved
2026-10-13, #353, by the owner's ruling 2 of 2026-10-11, `ia-proposal.md`: a
theme has an order and is never shuffled; shuffle and the interval are settings
of the wall that plays it. The owner chose the wall over the hanging on
2026-10-13, so both survive hanging another theme and clearing the wall.
`migrations.carry_rotation_to_walls` gave each wall its hung theme's values and
dropped the theme's columns. Until then both were nullable fields on Theme, an
`[ASSUMPTION]` that a contemplative theme could breathe while a busy one moved.)*

> **Where "the default" lives** *(settled 2026-07-31, at build).* It is
> deployment configuration — `ROTATION_INTERVAL_SECONDS` and `ROTATION_SHUFFLE` —
> defaulting to **180 seconds on shuffle**, which is what the 2024 plane ran the
> wall at. The values were carried forward rather than chosen: a wall that
> silently changed pace at cutover would have been a regression nobody asked for.
>
> Null is therefore "the default", never "unset". The distinction is load-bearing
> in two places: the row mapping keeps null as null rather than coercing it, and
> a partial update to a wall (`DisplayService.set_playback`, MCP
> `art_display(action='set_playback')`) leaves an unnamed field alone rather than
> clearing it.

### The wall's shapes *(Programming; fields on Wall)*

A wall may limit the shapes of work it shows: `min_aspect_ratio` (the tallest)
and `max_aspect_ratio` (the widest), each width ÷ height and each optional. A
portrait wall that shows "nothing wider than 1:1" holds `max_aspect_ratio = 1.0`.
*(Added 2026-10-13, #370. The owner ruled the same day: a min–max range, set by
hand and off by default, with the screen's reported shape shown only as a hint;
and a range that leaves nothing is honoured, so the wall goes dark with a
warning.)*

- **Measured on the presentation master**, which is written upright, so a
  portrait photograph stored sideways counts as portrait.
- **Inclusive, with 1% of give** (`programming/shape.py`), so a square scanned a
  few pixels off square still fits a square-only wall.
- **Applied when the wall's feed is built.** A playable work outside the range
  is left off and named among the exclusions with reason `outside_wall_shape`
  (`KeptOff.WALL_SHAPE`). A work kept off every wall is reported as that
  instead, and a work the Library refuses is reported for that, so the
  shape never hides a work that needs repair. The Player sees only a feed with
  fewer works.
- **A wall with nothing hung keeps the feed it carries untrimmed.** The range
  applies at the next hanging, because with no theme to rebuild from, a work
  the range took off could not come back when the range was widened.
- **An explicit show-now is not filtered.** `show_work_now` names one work for
  this moment, which is the curator overriding the range, as it overrides the
  theme's membership. *(Decided at build, 2026-10-13; for the owner to veto.)*

### Why this is nearly free here

Host-driven rotation normally trades away independence: the TV stops rotating if
the host stops. **This product already pays that cost.** The e-paper label
requires the display plane to be running and reacting to `image_selected`
callbacks, so a stopped Pi already means a stale label. Adding rotation to the
same process introduces no new availability requirement — a stopped Pi now yields
a frozen image *and* a stale label instead of a rotating image *and* a stale
label. The failure is benign: the TV stays in art mode showing the last selected
work.

What it buys is large: **theme switching becomes zero TV writes.** The
delete-and-re-upload path costs roughly 5 seconds per file by the examples'
own budgeting, so switching a 50-work theme would take minutes of churn — for the
single interaction the product exists to make easy.

### Consequent requirements

1. **`TvBinding` is persistent and survives theme changes.** It already is, in
   this model. Under the native-slideshow design it would have had to be
   torn down and rebuilt per switch.
2. **The native slideshow must be explicitly disabled once** —
   `set_slideshow_status(duration=0)` — so it does not fight host-driven
   `select_image` calls.
3. **The display plane resolves nothing from the catalogue.** It reads the **theme
   manifest** — an ordered list of entries written by curation into the shared
   `ART_ROOT` — and rotates over that. It then maps each work id to a
   `tv_content_id` using its *own* device-local store, which it is the sole writer
   of.

> **Corrected 2026-07-20 (Critic R-1/R-18).** This requirement previously read
> *"The display plane resolves active Theme → ThemeMembership → Artwork →
> TvBinding.`tv_content_id`, then rotates over that id list."* Theme,
> ThemeMembership and Artwork are **catalogue** entities, and the Direction norm
> ratified the same day says the display plane "makes no network call to the
> curation process, imports no curation module, and queries no curation database."
> A builder implementing the old sentence would have violated the norm on day one
> — and it is exactly the violation issue #7's plane-isolation test exists to
> catch.
>
> The resolution from theme to ordered id list happens **on the curation side, at
> manifest-build time**, which is also where catalogue readiness is evaluated (see
> `architecture.md` § Readiness). `TvBinding` is device state and lives in the
> display plane's own store, not in the catalogue — per this artifact's own third
> Direction norm.

## Entities the re-architecture added (2026-09-30)

Proposed in `re-architecture.md` and settled in the wave that built each. **Built:**
Watch, Player observation, Wall settings (the mat mode, interval, shuffle and
shapes; the label settings wait), Schedule entry, Reported screen, Scene (less
*keep*) and the Quality profile; each says so and where it lives. **Not built:**
ProgrammingTag and the smart theme rule, which have no wave. Field lists on the
two not built are starting points, not contracts; each is a persisted format, so
the plan that builds one enumerates the questions it must answer before the
fields are fixed (`methodology/planning.md`).

### ProgrammingTag *(Programming)*

| Field | Type | Description |
|---|---|---|
| `work_id` | string | An opaque Library work id. **Not a foreign key.** |
| `tag` | string | Open vocabulary, normalized (case, whitespace), offered through autocomplete. "funny", "party", "morning". |
| `derivation` | enum | `curator` \| `suggested` (a model read the work's facts; paid, so recorded in `SpendRecord`). |
| `created_at` | datetime | |

Unique on (`work_id`, `tag`). The vocabulary is open, unlike `VocabularyKind`,
because it is household language rather than a taxonomy that taste has to join
against.

### Smart theme rule *(Programming; fields on Theme; not built)*

The re-architecture's *smart playlist*. A theme gains an optional **rule**: boolean AND/OR/NOT over Library facets
(`kind: value`), Programming tags, and perhaps a date range. Explicit
memberships act as manual additions, and an exclusion list removes works. The
rule is evaluated in Programming: the Library facade returns the ids matching the
facet terms, and Programming applies its tags. How rich the rule language gets is
an open question.

### Watch *(Library)*

**A household's standing request in words, which Arrt re-runs on a cadence with
nobody watching** (built 2026-11-09, `build-plan-watches.md`). In the discovery
store's `watches` table. Its one policy is to leave what it finds in New arrivals:
auto-accept is not offered (the owner, 2026-11-09). The anchor's planned
`facet_filter`, `sources` and `on_match` were descoped, because a run is driven by
its words alone and there is one policy.

| Field | Type | Description |
|---|---|---|
| `id` | UUID | |
| `intent_text` | text | Required, not blank, at most 1,000 characters. Shown as text, never parsed as markup. |
| `enabled` | bool | |
| `cadence` | text or null | `hourly` \| `daily` \| `weekly` (`Cadence`). Null follows the `unattended_cadence` setting when read. |
| `monthly_cap_usd` | decimal or null | What its runs may spend in a UTC month. Refused above the unattended allowance when written, and read as at most the allowance. Null leaves only the allowance. |
| `created_at`, `updated_at` | timestamp | |
| `created_by`, `updated_by` | `InitiatedBy` | The surface that wrote it, for tracing a surprise (`security-model.md` § The unattended trigger fired). |
| `last_attempt_at` | timestamp or null | The last pass that judged it due, whether it started or was refused. Written by the scheduler. |
| `last_run_id` | run id or null | Its last started run. That run's status is its outcome, never copied here. |
| `last_refusal` | text or null | `off` \| `no_key` \| `allowance_spent` \| `cap_spent` \| `could_not_start` (`WatchRefusal`), from the last attempt that did not start. Null when the last attempt started. |

**`DiscoveryRun.watch_id`**, nullable, with no foreign key: the Watch whose pass
started the run, which outlives the Watch. What a Watch spent is read through it,
from `SpendRecord`, and never stored twice.

The memory of what a Watch has already seen is the existing dedup and
rejected-candidate records, not a new table. Upgrade monitoring (re-searching
works whose verdict is `wanted`) runs on the same scheduler.

### Player observation *(Programming)*

From wave 4, a heartbeat carries the Player's **capabilities**: output geometry,
backend (Frame, LCD, monitor) and label hardware present. It also carries cache
state. Programming keeps the latest heartbeat per wall for the health view.
For the per-wall adequacy verdict, which Programming computes, it keeps every
screen size each display reported in the last week and judges against the
largest (§ Reported screen; built 2026-10-09, wave 4e). The Player sends no
verdicts. This is device information held by Programming as an **observation**,
never as configuration, and never in the Library.

*The one health model (wave 2b, 2026-11-20, Chunks 30 and 40) persists nothing.* A
Player's state (`PlayerState`, `arrt/src/arrt/programming/player_state.py`: `no_token`,
`awaiting_report`, `reporting`, `not_heard_from`, `report_unreadable`), each output's
state, a wall's `display_state`, the troubles and the setup steps are derived on every
read from what is already kept: the client's `token_issued_at`, its last heartbeat file
and its age, the walls' assignments, and the acquisition queue's rows (`failed_at`
above). No table or column was added for them.

### Wall settings *(Programming; fields on Wall)*

Set centrally and sent down in the manifest, so the operator never configures a
Player to change them: label mode (chosen from the capabilities the wall's Player
reports), which facts the label shows, and viewing distance. Viewing distance is
a fact about the room, and the Player uses it with its own geometry to size
label type. Wave 4. *(Built 2026-10-09, wave 4e: the mat mode, as `mat_mode`
above. The label settings wait for a display that can draw text, the caption
in the mat, wave 6+.)*

**Dark hours** *(2026-12-22, #425)*: `dark_from` and `dark_until` above, local
times of day read in the household's time zone (the `TIME_ZONE` setting, which
has no default). Not sent as a setting: Programming leaves each night's span with
no slot when it builds the wall's schedule (§ Schedule entry), placing its edges
at their local times on that night, the night of a clock change included, so a
span is eleven hours the night the clocks go back and nine the night they go
forward. An edge at a time the clocks skip falls when they go forward; one at a
time they repeat falls the first time it is reached. The slot on the wall when
the hours are set is cut at the next dark start, and the cycle carries on after
the gap with the next work. **A dark wall keeps its place**
(`arrt/src/arrt/programming/schedule.py`, A wall's place in its cycle): a feed
rebuilt in the night opens on the work the wall was going to open on, a work
asked for with *Show now* opens it whatever another wall shows then, and *Next*
opens it on the work after the one it was going to. It opens only on a member of its
theme or on a work asked for by name (§ AskedWork). A work that has left the
theme gives way to the next one, where on a lit wall it finishes the slot it is in.

A scene is cut to its stretch outside the dark hours when the wall's feed is
built, by the one function every publish path's control layer calls
(`FeedPublisher.scene_stretch`), and stays live in Arrt; a heartbeat carries its
next stretch once the published one has ended.

Setting the hours is refused, naming `TIME_ZONE`, until a zone is set; hours set
before the zone was removed are kept but not applied, so the wall is lit all
day, and the wall's reading says why. A zone changed or removed republishes at
once each wall whose published nights it moves, those cut from its scene included
(a wall may show a scene and have no slot), and a start or a scheduled
reconcile does the same for one changed in the environment
(`FeedPublisher.follow_time_zone`), so the reading and the feed name one zone.
No per-weekday hours and no "skip tonight".

### Schedule entry *(Programming)*

A work for one wall over a time span (from, until), computed for each wall
against every other wall's published schedule over a horizon of three days (`player-contract.md` § Settled before
wave 4), so rules such as "no work on two walls
at once" are central calculations. Dark hours are gaps. The Player follows the
clock from its cache. Wave 4, with schema major 2. *(2026-10-13, #350: a wall's
republish also rebuilds the entries to come of every wall sharing a work with
it, keeping the entry on each now, so the walls alternate shared works rather
than each holding one.)*

### Reported screen *(Programming)*

A screen size a display's Player reported in a minor 2 heartbeat
(`capabilities.screen`), keyed (display, width, height), with when it was last
reported. Sizes older than a week are forgotten. Programming judges whether a
work is too small for a wall against the largest size its display reported in
that week, not the latest (`player-contract.md` § The heartbeat, minor 2). Built
2026-10-09, wave 4e (`reported_screens`). Answers one question: what is the
largest screen this display has been in the last week?

### Scene *(Programming)*

A live override spanning walls: a pin per wall, and a lifetime of *preview*
(expires back to the schedule), *hold* (until released) or *keep* (becomes
ordinary Programming state). It takes over the pin's temporary, multi-wall
uses; `show_now` and `next` themselves become republishes of the schedule, and
the directive's sequence retires with major 1 (`player-contract.md` § Major 2).
*(Wave 4g, 2026-10-10: that half is built. Major 1 and the directive are gone,
and `show_now` and `next` republish the schedule; scenes and staging are 4f.)*
The manifest also lists works under
**staging**, so Players fetch and compose a scene's works while it is being
assembled. Wave 4.
*(Wave 4f, 2026-10-26: built less keep, which waits for a pin or a theme to
keep into (`build-plan-wave-4f-scenes.md`). Two tables: `scenes` (id, status of
draft, live or ended; lifetime of preview or hold; `starts_at`, `until`,
`created_at`, `ended_at`) and `scene_pins` (scene, wall, work; one work per wall
per scene). A live preview past its `until` reads as ended without a write
(`Scene.status_at`), and a heartbeat writes the end down. Whether a wall
reached the scene is never stored: it is the heartbeat's `scene_id`. A draft's
pins are the staging; a live scene's pin is the wall's `scene`. Both keys are
derived from these tables at every feed write, never read back from the feed.
Answers: which scene is live and until when, which walls it pins to which work,
what a draft stages on each wall, and when a scene was applied and ended.
**Retention:** a discarded draft is deleted; an applied scene is kept, ended,
with its pins. Nothing prunes them. The bound is the curator's hand: a scene is
applied by a person, a few a day at most, so a decade is tens of thousands of
small rows, and the per-write lookup reads by an index on `status` rather than
scanning them.)*

### Quality profile *(Library)*

A minimum in pixels on the long edge, naming no device: `QUALITY_MINIMUM_PX`,
default 1,000 (the owner, 2026-10-06). Instance selection, the review card, the
collection supplement and the *Size* facet judge against it, and a scan below
it is offered and labelled but never chosen for the curator. It has **no
cutoff** (the owner, 2026-10-02, `upgrades.md` ruling 1): Arrt never stops
looking for a bigger scan, and how often it looks falls with the held size.
Configuration, not a stored entity, while it is one number (the owner,
2026-10-08). Built in wave 4b, replacing the artwork box derived from
`TV_PANEL_*` / `MAT_*` everywhere but the compositor.

## Deliberately not modelled

- **Users, accounts, roles, sessions.** Single operator; `has_multiple_party_types`
  is false. Adding these later is accommodated by the fact that Theme and
  DiscoveryRun already have owners implicitly (there is one).
- ~~**Agent conversation history.** Agents are stateless across sessions by
  decision; there is no memory to persist.~~ **Amended 2026-08-10 — this is now
  modelled**, as `Conversation`, `ConversationTurn` and `Affinity`. The exclusion
  was written when the only conversational surface was an MCP client whose
  transcript belonged to the client, not to us. Conversational intent-forming
  (`product-brief.md` flow 1) made the transcript *ours*, and Q14 made it
  load-bearing: affinities are derived, the derivation will improve, and rebuilding
  them needs the words. Struck rather than deleted, so the reversal is visible to
  anyone who remembers the rule.
  **Still true within the amendment:** agents remain stateless *across* sessions —
  what persists is the record, which a new session reads, not a session that stays
  alive. **Amended again 2026-10-09:** `Conversation` and `ConversationTurn` are
  retired (§ Conversations, retired). Ask's thread lives in the server's memory
  and is not modelled; `Affinity` remains.
- **TV favourites (`MY-C0004`).** A tagging primitive exists (`change_favorite`),
  but the library author notes that on 2022+ sets favourites can only be applied
  to Art Store artwork, not user uploads. Unconfirmed against real hardware, and
  it would only ever support one active subset rather than named themes — so it
  is not a path to this product's requirements even if it works.
- **`display-state.sqlite` beyond `TvBinding`.** The display plane's other device
  state (last selected work, brightness state, and until wave 4g the
  last-acted-on directive sequence) is display-internal, never read by curation, and specified at build
  time. Only `TvBinding` is modelled here, because it is the entity that enforces
  the per-device Direction norm; the rest earns no catalogue-side contract.
  Panel geometry is in neither store — it is configuration both planes read
  (`operational-spec.md` § Configuration). *(Wave 4g, 2026-10-10: only the
  Player reads it now; the server reads no panel geometry.)*

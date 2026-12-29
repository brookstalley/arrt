---
artifact: observability-strategy
version: 1
depends_on:
  - artifact: product-brief
  - artifact: architecture
  - artifact: nonfunctional-requirements
last_validated: null
---

# Observability Strategy

**The defining constraint: failure is silent by construction.** The only feedback
channel the household has is a picture on a wall, and a stalled loader is
indistinguishable from a working one showing a static image. Everything below
exists to make "down" distinguishable from "up", because nothing about the
product's own behaviour does that.

Scaled to a medium-risk single-household product: **structured logs, one health
surface, and no backends.** No metrics store, no tracing collector, no dashboards.
Naming what is deliberately absent matters as much as what is present — a future
reader should not conclude these were forgotten.

> **Landed (waves 2, 3 and 6).** The defining constraint is unchanged, and so is
> the single panel in the curation UI. The heartbeat is an HTTP POST from each
> Player to the server and no longer a file in a shared directory; logs live on two
> machines (the server's in the NAS container's log, each Player's in its Pi's
> journal); and the server has scheduled work (Watches, built 2026-11-09), whose
> failures happen with no curator in the session and fire the push-notification
> revisit trigger recorded under § Accepted detection latency (*revisited
> 2026-11-09: panel-only holds, see there*).

## Signals

| Signal | Present? | Where |
|---|---|---|
| Structured logs | **Yes** — the primary signal | Both planes, to the systemd journal |
| Health/heartbeat state | **Yes** | Display writes it; the curation UI reads and displays it |
| Spend | **Per run, yes; the month's remaining budget, yes, in the sidebar** *(since 2026-10-07; it was "never" until the owner reversed it, see the note below the table)* | Recorded spend is on the run and reported by the discovery surface. What is left this month is `GET /api/budget`, read from `limit_remaining` (`library/services/spending.py`), display only and never on the health panel |
| Ask's replies | **Yes, per reply, since 2026-10-08** | One INFO line on `arrt.ask` per reply: thread, how it ended (`answered`, `step_limit`, `budget_spent`, `failed`, `cancelled`), model calls, tool calls, cost (OpenRouter's own `response_metadata["cost"]`, summed) with the number of calls that carried none, and seconds. A failed reply also logs its traceback. The cost is shown to the curator under the reply. **One `SpendRecord` (`ask_tokens`) is written per reply that was billed anything**, however it ended, so `art_discovery(action='spend')` and the month's total include Ask (the owner, 2026-10-09, #337). A write the store refuses is logged at ERROR and the reply still ends |
| Metrics (time series) | No | No store, no query surface, nobody to read them. Revisit only if a real question needs a trend |
| Distributed tracing | No | Two processes with no request/response between them. There is no distributed call to trace. *(2026-09-30: after wave 2 there is one: the Player's manifest poll and media pull, and its heartbeat POST. Each is a single hop with no fan-out, so `work_id` and the wall id remain enough correlation, and this row still holds. See `re-architecture.md`.)* |
| Uptime monitoring (external) | No | Follows from the operator's alerting decision below |

> **On `limit_remaining`, and why this row shrank (2026-08-02).** The Spend row
> read "**Yes** — read from the authority | `GET /api/v1/key` → `limit_remaining`".
> No surface exposes that figure: the client can read it, and nothing in the
> services, HTTP or MCP layers calls the reader. More importantly it should not be
> the budget indicator on its own even once something does — it lags by minutes,
> and was observed reporting credit remaining while live calls were already being
> refused. A panel built naively from it would tell the operator they had money at
> the exact moment spending stopped working. The signals that do not have that
> failure mode are recorded per-run spend and the `halted_by_budget` outcome.
> (`operational-spec.md` § Troubleshooting corrected the same claim the same day;
> this artifact was the copy that sweep did not reach.)
>
> *(**Reversed by the owner 2026-10-07** (`ia-proposal.md` § Rulings (2026-10-07), ruling 3): the month's remaining budget is shown. How, and what was weighed, is the note in `nonfunctional-requirements.md` § Direction, under its *read from the authority* corollary; #290 builds it; the server half, `GET /api/budget`, was built 2026-10-07.)*
>
> **Settled 2026-08-04 by the operator: it is not surfaced, in any form.** The
> question left open here was whether to show it anyway as a lagging advisory
> figure with its age on screen. That option was the serious one — it appears to
> satisfy this artifact's own panel rule, *state the observation and its age, not a
> verdict* — and it was declined because **the figure's failure mode is inversion,
> not staleness.** A caveat about age warns that the number may be old; what was
> measured is a number that was *wrong in the reassuring direction*, reading credit
> remaining while live calls were already refused. Age-stamping does not caution
> against that, so the panel would carry a figure whose one dangerous reading is
> the one the caveat does not cover. A lagging balance is a green dot wearing a
> timestamp, and § The panel shows staleness in absolute terms forbids green dots.
>
> **This settles display, not provenance.** The ratified corollary in
> `nonfunctional-requirements.md` § Direction — "budget remaining" is read from the
> authority, never from a local tally — is untouched and was never in question; it
> governs where the number comes from *if* shown, and the answer here is that no
> surface shows it. Nothing in this resolution amends that norm.

**Both planes use stdlib `logging`, and neither takes a dependency for it.**

> **Corrected 2026-07-27.** This section previously said "`3tears-observe` is
> available on the curation plane and carries structured logging plus
> OpenTelemetry at no infrastructure cost — take the structured logging". The
> 2026-07-27 technology amendment withdrew every 3tears dependency, and nothing
> replaced this claim: `arrt/pyproject.toml` does not declare the package, its
> explicit "deliberately not pinned yet" list does not mention it, and the plane
> ships stdlib logging. So the artifact naming structured logs as the primary
> signal rested on a package no manifest carries. The withdrawal was swept through
> the dependency lists and not through here, which is the repo's own recorded
> obligation — retiring a claim is a repo-wide grep, not a local edit.

**Curation's shape is one JSON object per line, and the run id is bound rather
than passed** (built 2026-08-02, `arrt/src/arrt/logs.py`). This discharges
the debt this section recorded: the plane previously emitted
`"%(asctime)s %(levelname)s %(name)s %(message)s"`, which was enough for startup,
refusals and reconciliation and not enough for the per-run correlation below.

Two decisions worth not re-deriving:

- **JSON, not logfmt.** Both are structured; the deciding case is free text. An
  intent is the curator's own words and goes in a log line, and quoting it into a
  key=value stream is a rule every call site has to get right. A traceback is
  carried as one field for the same reason — multi-line output would break the
  one-line-one-object property the whole shape rests on.
- **`run_id` rides a context variable and is stamped by a filter**, so a module
  that logs inside a run carries the key without knowing runs exist. Threading
  the id through every call site that might log is a discipline, and one
  forgotten site defeats it — the lines lost that way are the ones emitted from
  deep inside a failure, which are the ones worth having.

The OTel question does not reopen: an exporter with no collector is machinery
pretending to be observability.

> **A finding worth keeping, from building it.** The first implementation cleared
> every root handler to make `configure()` idempotent. That silently disabled the
> test harness's own capture, and it failed as *"nothing was logged"* rather than
> as *"your logging setup removed my handler"* — a library evicting handlers it
> did not install is this product's characteristic failure shape in miniature. It
> now removes only its own, and both halves are pinned by test.

## Two Defects to Fix, Not Inherit

These are named specifically because they exist in the 2024 code and are the exact
shape of failure this strategy exists to prevent.

**`upload_file` catches every exception, logs it, and returns success anyway** —
recording a null content id while the retry loop sets `success = True`. This is
worse than no logging: it produces a log line *and* a false success, so the system
actively asserts a thing that did not happen. The rule it violates is already a
recorded norm (never report success on a failed operation), and it is why the
"catch specific exceptions" preference has an advisory audit home rather than a
janitor one.

**`print()` is used for operational output throughout** (`ai.py`, `display.py`,
others), producing journal lines with no level and no timestamp. Under systemd
that means failures are present in the journal but unfilterable and unsortable —
technically logged, practically invisible. *(Restated 2026-08-01: this said
"Critic-enforced preference; converted on touch", and both halves changed on
2026-07-27. It is now a **linter** rule — ruff `T20` in both `pyproject.toml`s —
and its disposition for the eight legacy modules is a **dated waiver, not
convert-on-touch**: they die with the 2024 modules at the legacy retirement,
because convert-on-touch had no mechanism behind it and all eight were touched without a
single call being converted. Do not convert them against that waiver, and do not
report their survival as a defect. The authority is `project-preferences.md`'s
`T20` row.)* *(2026-10-26, wave 5: the eight modules were deleted at the legacy
retirement, so the waiver is closed and every `print()` left is in a hand-run
tool.)*

## Correlation

Deliberately minimal, because the topology does not need more.

- **`run_id`** — a discovery run's correlation key, on every log line emitted
  during that run on the curation plane. This is the one place where a single user
  action fans out across minutes and many external calls, so it is the one place a
  correlation key earns its keep. **This covers re-searches too**, since
  `resolve_images` creates a `DiscoveryRun` with `kind='resolve'` (2026-07-20) —
  before that decision the product's second paid, minutes-long fan-out emitted log
  lines with no correlation key at all. Where a resolve run's lineage matters, it is
  `parent_run_id`, not a second field on the log line.
- **`look_qid`** — a look's correlation key *(added 2026-10-06,
  `build-plan-look-before-get.md`)*: the Wikidata item a look is asking the image
  sources about, bound by `logs.look_context` as `run_id` is bound, on every line
  logged from the look's own threads, its picture route and the model's picture
  fetches, the picture store's `picture.*` lines included (`test_look.py` holds
  both). A look is not a run
  (it writes nothing and has no id), so it gets its own key rather than borrowing
  `run_id`; `jq 'select(.look_qid == "Q…")'` returns one work's look.
- **`work_id`** — the only identifier that spans both planes. It appears in
  curation logs, in the theme manifest, and in display logs. That is sufficient to
  answer "why is this artwork behaving oddly" across the process boundary.
  **Bound, never passed — which is why it has to be bound where the paths meet.**
  Display's label events inherited the id for free on the rotation path, because
  the selection binds one around everything it does; the path that captions a work
  somebody chose with the remote bound nothing, so the journal could report a
  panel failing and not say which work it failed to name. Corrected 2026-08-13 by
  binding inside the caption itself rather than at its two callers: one forgotten
  call site defeats a discipline, and the lines lost that way are the ones logged
  from inside a failure.
- *(Direction changed 2026-10-08, build plan displays-and-label-outputs Chunk 06:
  the label is drawn by a label renderer from a label document, not by the Frame
  loop, so no label event carries `tv_content_id` any more. Every one carries
  `label_id`, a caption binds the document's `work_id`, and `label.blanked` and
  the new `label.card` carry the `display_state` that asked for them. The
  renderer's own events are `label.renderer_started`, `label.server_unreachable`
  / `label.server_reachable`, `label.refused` / `label.accepted` and
  `label.document_refused` / `label.document_readable`, each once per episode;
  the client's are `client.label_started`, `client.label_stopped`,
  `client.label_unplaceable`, `client.label_crashed` / `client.label_ended`, and
  `client.identity_unreadable` / `client.identity_read` for the Frame's device
  id. The paragraph below is the history of the Frame loop's events.)*
- **`tv_content_id` on a label event is not a duplicate of `work_id`**, though it
  looks like one on the path where both appear. The set's own id is the *only*
  identity available when the wall shows a picture the manifest cannot name —
  there is no work, so there is nothing else to tie the line to — and it is what
  joins a caption to the `rotation.selected` that preceded it. It is carried on
  `label.drawn`, `label.blanked`, `label.failed` and — since 2026-08-13 —
  `label.unusable`, for that reason, and deliberately **not** on the rest: a
  second id there would be a field defended only by the test written to defend it.
  They are not silent for the same reason, and whoever adds the next label event
  needs the difference. `label.truncated`, `label.shrunk` and `label.name_wrapped`
  are all unreachable without a work — a blank label has no lines to drop, no type
  to reduce and no name to break — so `work_id` is always bound under them.
  `label.absent` names the work directly, because the whole point of it is which
  record had nothing to print. `label.unusable` carries the content id
  because it is a statement about the *device*: the surface has no usable area at
  all, which is true of whatever the wall happens to be showing. **`label.recovered`
  carries neither id on the blank path** — it is emitted before the caption knows
  whether it has a work, so a panel recovering on a blank caption logs a bare
  recovery line. That is left alone deliberately: it is a statement about the
  surface rather than about a work, and the very next line it emits is the
  `label.drawn` or `label.blanked` that names what the recovery was drawing.
- **`run_id` deliberately does not cross into display.** The manifest is a
  statement of *current state*, not a record of the run that produced it. Carrying
  a run id into it would imply a provenance relationship the manifest does not
  have.

There is no request-id propagation between planes because there are no requests
between planes.

> **Phase 2's events, added 2026-08-02, and what they exist to make visible.**
> Phase 2 is where a run can fail *quietly* in the one direction this product
> cannot otherwise detect — by finding nothing and looking like it worked, or by
> finding the wrong painting and looking like it found the right one. So the
> discards are logged as loudly as the successes:
>
> | Event | Says |
> |---|---|
> | `phase_two.searched` | which collection was asked about which work, how many results came back, and how many were usable at all |
> | `phase_two.judged` | how many instances were credible, how many of those are below the quality minimum (`instances_below_floor`, named when the minimum was an inch floor), and `refused_at` — the gates that turned the rest away, which is the per-work summary of the `not_the_work` and `size_unknown` lines below |
> | `phase_two.not_the_work` | a result was discarded as a different painting, naming what the provider called it and who it says painted it, its `found_url`, the work's `qid`, and `link`: why no Wikidata link settled a differing title (`no_registry`, `no_qid`, `registry_unavailable`, `not_recorded`), or how the title was settled before the artist refused it (`title_matched`, `linked`); and, on an artist refusal, `names`: why Wikidata's names for the creator did not settle it (the page link's own word when the page is not the item's, `names_unavailable`, or `not_a_creators_name`) |
> | `phase_two.renamed` | a result whose artist is named differently was kept, on a page the work's item records, because Wikidata records both names for one of the item's creators; naming both artists, the page and the item |
> | `phase_two.linked` | a result whose title differs was kept because the work's Wikidata item records its page, naming both titles, the page and the item |
> | `phase_two.link_unavailable` | Wikidata could not be asked which pages describe a work, so no page of it was taken as the work: a differing title, or a differently named artist, was refused; at WARNING, once per work |
> | `phase_two.names_unavailable` | Wikidata could not be asked the names of a work's creators, so a differently named artist was refused; at WARNING, once per work |
> | `phase_two.size_unknown` | a result was discarded because the provider reported no dimensions |
> | `phase_two.unreachable` | a provider could not be asked about a work, which leaves it pending rather than unresolved |
> | `phase_two.unanswerable` | no wired image source can look a work like this one up (Commons alone, for a work named by title); the work stays pending. Kept apart from `phase_two.unreachable`, which says a source was down |
> | `image_pool.unreachable` | one image source of several could not be asked about a work, naming the source; the others' answers stand, and the work waits unless one of them found an instance that clears the floor |
> | `commons.not_raster` | the image a Wikidata item names on Commons is not a picture the acquisition path can decode (SVG, PDF, video), naming its type; the work is answered as having none there |
> | `get.asked` | a Get was asked for, with the run it started (`started_run_id`), the theme its accepted works join (`destination_theme_id`, null for the default), how many works it chose, how many it skipped for each reason, and `keep`, whether it asked for what it finds to be kept on sight |
> | `keep.settled` | what became of a work somebody pressed *Keep* on: accepted, or waiting in New arrivals with `not_kept_because`. The line to look for when a kept picture did not arrive |
> | `keep.not_asked` | a kept work's search could not ask every museum and found no copy of the picture: which (`sources`), how often it has been asked again (`times_asked_again`) and when it is next (`asked_again_at`, null when it is not) |
> | `keep.not_searched_again` | the searches owed to kept works could not be started (`run_id`, `works`), with why; the works stay due and the next pass tries again |
> | `catalogue.note_set` | a work's private note was set or cleared, by the work's id; the words are never logged |
> | `source.plugin_facts_refused` | at WARNING: a plugin's facts about a work were not of a kind Arrt can keep, with why; the image is kept without them (`source-plugins.md`) |
> | `phase_two.verdict_stands` | a resolution finished against a work the curator had already decided; the result is reported, not applied |
> | `phase_two.preview_too_large` | a provider's preview body passed the size ceiling and the read was abandoned, naming the URL and the ceiling. Distinct from `preview_failed`, which is a preview that could not be fetched at all — this one *was* being served, and the far end was sending more than a thumbnail. Both leave the card falling back to the source URL, so the log line is the only place the difference is visible |
> | `picture.kept` / `picture.absent` | whether a review card will have a kept picture to show: `picture.kept` names the store path and the bytes of each tier written; `picture.absent`, at INFO, names a source's reason none was kept (it returned nothing or raised, or the bytes are not a picture). A failure of this machine's own disk is not a miss and is never logged as one: see `picture.unreadable` and `picture.unwritable` below. Replaced `preview.cached` / `preview.absent` on 2026-10-06 |
> | `run.completed` | the run's works split into resolved, unresolved and unreachable |
> | `look.started` | a look queued an ask at one or more image sources (`providers`) for a work (`work_title`); not logged when every source's answer is still kept, so a quiet reload is visible as the absence of this line |
> | `look.source_answered` | one source answered a look: its `state` (`found`, `holds_none`, `refused`, `cannot`), how many finds it holds (`found`), `refused_at`, and `registry_unavailable`: true when Wikidata could not be asked which pages describe the work, or its creators' names, so the judge decided without them and the answer, whatever it found, is kept ten minutes rather than six hours. `left_uncompared` *(2026-12-24)* is true when a scan was not compared with the work's picture for want of Commons, Wikidata or time (`likeness.compared` says which), and the answer is kept ten minutes for that too. Phase 2's own `phase_two.not_the_work` lines appear beside it, since the look judges with phase 2's judge |
> | `look.source_unreachable` | at WARNING: a source could not be asked for a look, with its `reason`; kept for ten minutes and asked again after, never recorded as holding nothing. Also, with a traceback, when a finder or the judge raised something unexpected, and when the thread asking a source stopped or could not be started, whose waiting asks are all answered this way |
> | `look.abandoned` | a queued ask was dropped before it started: nobody had polled the work for 20 seconds (`unwatched`), or the look was no longer kept (`forgotten`) |
> | `look.picture_served` | a look's picture was served from the picture store, by `key` and `size`; the store's own `picture.kept` / `picture.absent` say whether it had to be fetched |
> | `better_scans.asked` | somebody asked for bigger scans of held works: `works`, and how many of them could not be looked for (`cannot`) |
> | `better_scans.compared` | a bigger find's preview was compared with the image held: `image_url`, `same_picture` (null where nobody could say), `reason`, `alike` |
> | `better_scans.looked` | one work's search ended: `artwork_id`, how many scans it offers (`found`), how many bigger pictures it left out (`left_out`) and the sources that did not answer (`silent`) |
> | `better_scans.taken` | a scan was taken: `artwork_id`, `provider`, `same_picture`, and whether the curator had compared it (`compared`); what came of it is the queue's `acquisition.*` |
> | `better_scans.gone_back` | a work holds again the image it held before (`artwork_id`) |
> | `better_scans.broke` | at ERROR: a search met a fault of the server's own; the page says so and it can be asked for again |
> | `picture_mat.unavailable` | at WARNING: the small copy a registry work's mat is read off could not be fetched from Commons, with why; its page keeps the ground for a work with no mat, and the next to show it asks again |
>
> **The supplement's events, which are a separate subsystem.** A run may offer
> works from a wired collection when phase 2 cannot confirm what phase 1 named,
> and that path fails differently from a search: it is a *supplement*, so its
> failures are swallowed rather than surfaced to the run — which means the
> journal is the only place they appear at all.
>
> | Event | Says |
> |---|---|
> | `browse.searched` | how many artists the collection was asked about in one request, how many it holds anything for, and how many works came back |
> | `browse.offered` | how many works the run actually offered, against how many the collection holds for those artists — the ratio a bound is judged by |
> | `browse.unreachable` | the collection could not be browsed. **A supplement failing must not fail the run**, so this is the only signal that one was attempted and lost |
> | `browse.surname_retried` | an artist was recovered under a different spelling, naming the surname and the artist the collection filed it under. **The one line to read when a wrong-hand offer reaches a curator**: this is the only path that returns work under a name nobody asked for, and it is licensed by a measurement the museum could change under us |
> | `browse.surname_ambiguous` | a retry was refused because the surname reaches several artists — the guard working, and the counterpart to the line above |
> | `browse.below_floor` | a work was not offered because it is below the quality minimum (the event keeps its name from when that was an inch floor, so a journal query written then still finds it). **Systemic rather than per-work**: one wrong `QUALITY_MINIMUM_PX` makes every browse result fall below it, and without this line the supplement offers nothing for ever while reporting only `works_offered: 0` |
> | `work.suppressed` / `work.already_present` | an offer was declined because the curator rejected that work earlier, or because the run already carries it |
>
> **Acquisition's events, which start here.** `acquisition.source_read` (named
> `acquisition.tile_target_resolved` until 2026-10-03, when readers became
> plugins) is the product's first, and it exists because the fetch that follows it is
> against an address no record holds — without the line, a failed tile fetch
> cannot be told apart from a museum that went away, and the recorded failure
> names only the URL the source carries, which was never the one fetched.
>
> | Event | Says |
> |---|---|
> | `acquisition.source_read` | a plugin's reader turned a source's URL into what to fetch, naming the plugin, the recorded URL, the URL actually fetched, and whether it was tiles or a direct image |
> | `acquisition.unclaimed` | a source was fetched as recorded because no installed plugin claims its URL. Ordinary for a 2024 seed row or a Commons image URL; the line that traces a source whose plugin was uninstalled, since nothing else can tell that case apart |
> | `acquisition.deployment_fault` | acquisition refused before it started for a reason no source is at fault for — a full disk, a missing binary, a source whose plugin is installed and not loaded (`SourcePluginUnavailable`). **At ERROR, and for these three conditions it is the only journal signal there is**: unlike a failed fetch, which is recorded against the source and readable afterwards, these reach the caller as a refusal the tool boundary answers without logging — and the person who can fix them is not the one holding the tool result. **Emitted by `AcquisitionService` at the raise, so the signal follows the condition and not the route in** — every caller gets it, and a surface added later inherits it rather than inheriting silence. The operator-facing *remedy* is held once beside the conditions, in `DEPLOYMENT_REMEDIES` (`library/acquisition/service.py`): the acquisition queue pauses on these conditions (`acquisition.queue_paused`, naming the condition), and the Work page, Activity › Queue and MCP's `get` all show the pause with that remedy (since 2026-10-02, `build-plan-after-review.md` Chunk 02; until then `retry_acquisition`'s three `except` clauses wrote it). (Until 2026-08-05 the line was emitted by that binding instead, so it existed only where acquisition was driven over MCP. Harmless while MCP was the only caller and a trap the moment it was not.) |
> | `acquisition.acquired` | INFO: a work now holds the image fetched: `artwork_id`, `provider`, `outcome` (`ok` or `partial_tiles`), `byte_size`, `width`, `height`, and `reduced`, whether it was a JPEG held at the pixel ceiling. The success count; without it, a day's acquisitions could be counted only from the queue's passes |
> | `acquisition.kept_held` | INFO: a refetch came back partial and the complete image the work holds was kept, or a better scan came back no bigger or not whole (`artwork_id`, `provider`, `outcome`) |
> | `acquisition.unreadable` | WARNING: the fetched bytes are not an image this server reads, with the traceback and the `error`'s type; recorded against the source as `acquisition.failed` of kind `unreadable` too. A type no museum's bytes would cause (a `TypeError`) is this server's own fault |
> | `acquisition.tiles_partial` | INFO: a tile fetch came back with `tiles_fetched` of `tiles_expected`; the work is held and shown, and a Retry may fill it |
> | `acquisition.tiles_uncounted` | WARNING: the tile fetcher wrote an image and said nothing of its tiles (`returncode`), so it is recorded as partial, the claim that is never silently wrong |
> | `acquisition.direct_raised` | WARNING: a direct fetch raised (`error`, its type, and `failure_kind`), with the traceback; recorded as `acquisition.failed`. The kind says which end: the source's (`unreachable`, an HTTP kind, `url_refused`, `redirect_refused`), this server's folder (`not_written`), or neither (`unexpected`: this server's own code or wiring) |
> | `acquisition.cleanup_failed` | WARNING: a staged or unusable file (`file`, its name) could not be removed (`errno`). Never read again, and swept when stale; a stream of these is a disk or permissions problem |
> | `mat.model_unanswered` / `mat.model_unreachable` | INFO: the vision model's call ended with no cost said, or could not be made (`image`, and `error` for the second); the mat falls back |
> | `mat.asked_again` | INFO: the model answered below the lightness floor (`hex_rgb`, `lab_l`) and is asked once more, a second billed call |
> | `mat.fell_back` | INFO: the mat is the dominant colour, not the model's (`image`, and `why`, the reason's name in lower case: `not_configured`, `unanswered`, `unreachable`, `unusable`, `too_dark_twice` and the rest of `_Why`, `library/acquisition/mat.py`). How often a mat falls back, and why, is a count of this |
> | `mat.lifted_to_floor` / `mat.held_at_ceiling` | INFO: a derived colour was moved to the lightness floor, or held at the corpus ceiling (`derived_l`, `lab_l`), which `method` cannot say |
> | `mat.candidates_offered` | INFO: a curator's *Ask for three…* was answered (`image`, `offered`, how many colours, and `lifted`, how many were below the floor and lifted to it) *(backlog wave 2, #379)* |
> | `mat.candidates_unusable` / `mat.candidates_unanswered` / `mat.candidates_unreachable` | INFO: asking for three answered with nothing usable, ended with no cost said, or could not be made (`image`, and `error` for the last); the curator is told, and the spend of the first two is recorded |
>
> **A work's commentary written** *(backlog wave 2, 2026-12-22, #126)*: INFO
> `catalogue.commentary_set` names the work (`artwork_id`) and the commentary's
> length (`characters`, 0 when cleared), never its words; a write of what the work
> already carries logs nothing.
>
> **Every journal line acquisition writes names its event**:
> `arrt/tests/unit/test_acquisition_events.py` reads each `log` call under
> `library/acquisition/` and fails on one with no `extra={"event": ...}` written
> at the call, so each question above is a count of one event.
>
> **`phase_two.not_the_work` is the one to read first when a run comes back
> emptier than expected.** It carries the museum's own title and artist beside the
> requested ones, so the failure modes it sits between are distinguishable from
> the journal alone: a work the collection genuinely does not hold, and a work it
> holds under a name the identity comparison did not match. The second is a defect
> in the comparison; the first is the product working.
>
> **There is a third, and this split could not express it — which is how it went
> unseen (2026-08-04).** A record the query *never retrieved* emits no event at
> all, because nothing reached the comparison to be discarded. The measured case:
> the artist was folded into the free-text museum query, its tokens competed with
> the title's for the ten places a result has, and works the collection
> demonstrably holds fell outside the window. Every one of them looked, from the
> journal, exactly like a work the collection does not hold — the product
> working. A two-way split over *what was discarded* is blind by construction to
> what was never fetched, so the journal alone cannot close this, and the count
> already on `phase_two.searched` is what distinguishes a thin result from an
> absent one. **When a run comes back emptier than expected and
> `not_the_work` explains all of it, the next question is what the query asked
> for**, not what came back.

> **The picture store's events, added 2026-10-06** (`library/services/pictures.py`,
> `build-plan-picture-store.md`). They replace the preview sweep's, which retired
> with the norm that every picture fetched from outside is kept
> (`data-model.md` § Direction): nothing deletes a kept picture, so there is no
> periodic job whose silence is the fault.
>
> | Event | Level | Says |
> |---|---|---|
> | `pictures.cleaned` | INFO | the store's stray temporary files were removed at startup, with how many. Logged at every start, zero included |
> | `pictures.imported` | INFO | the startup import of the old `previews/` directory ran, with rows `imported`, `missing`, `refused` and `failed`, files no row names (`unnamed`), and `done`. Logged at every start while `previews/` exists; `done` is when it may be removed by hand, after which a start logs `pictures.import_retired` instead |
> | `pictures.import_failed` | WARNING | one row's old preview could not be read, or its picture or row could not be written. Counted in `failed`, so `done` is false until a later start succeeds |
> | `picture.unreadable` | WARNING | the store could not be read: when keeping a picture (so nothing is fetched over it), or when a card or the model's copy asked for a kept file that will not read or decode. Every kept file is one the store wrote and checked, so this is the disk, never a museum |
> | `picture.unwritable` | WARNING | a picture arrived and could not be written: a full or read-only disk. The instance is recorded without a picture, and the run goes on |
> | `pictures.import_retired` | INFO | the old `previews/` directory is gone, so the startup import walked nothing. The state after the operator removes it |
>
> The store's size is not a log line: its files and bytes are on the health panel
> and `art_display(action='status')`, from a walk at most ten minutes old, because
> a store with no ceiling is watched as a figure rather than as an event. **The
> walk counts what it could not read** (`unreadable`), and the panel's sentence
> then says the store could not be read in full rather than "no pictures yet": an
> unreadable store must never read as an empty one.

> **What each wall has shown, added 2026-10-15** (now `programming/reports.py`, behind the `programming/display.py` facade,
> `build-plan-shown-record.md`). Written on each heartbeat; neither refuses the
> heartbeat, which is the Player's.
>
> | Event | Level | Says |
> |---|---|---|
> | `showings.not_recorded` | ERROR | a wall's report could not be written as a showing, with `wall_id` and `reported_at`: the store refused it, or the disk did (full, failing, or locked). The heartbeat file is still written, so the health panel is unaffected; Walls' last-shown work and the Artworks *Last shown* facet fall behind until a later report is kept |
> | `showings.not_in_feed` | INFO | a wall reported showing a work its published feed does not carry, with `wall_id` and `work_id`, and it was not kept. Only when the wall has a published feed and the report is newer than the last one kept: a wall with nothing hung, or a late report, is not this. A work taken out of a theme a moment before is ordinary; a steady stream for one wall is a Player showing from a feed this server did not send |

> **The topic sweep's events, added 2026-10-02** (`library/services/topic_sweep.py`,
> `build-plan-topics-and-destinations.md` Chunk 04). The sweep keeps the
> library's works' topics as facet rows from Wikidata: at start, when a work is
> accepted or a QID changes, and daily. Its failure mode is any periodic job's:
> Library › Topics and the Artworks rail quietly stop changing.
>
> | Event | Level | Says |
> |---|---|---|
> | `topics.off` | INFO | logged **once, at start**, when `WIKIDATA_USER_AGENT` is unset: no sweep is started and topics stay as they are. Nothing else about the sweep is logged in that state |
> | `topics.sweep_started` | DEBUG | a pass began; against `topics.swept`, a start with no finish is a pass waiting on Wikidata or wedged |
> | `topics.swept` | INFO | a pass finished, with how many works were due, how many of those were asked about (the rest have no QID and no artist QID), and how many rows were withdrawn and are now written. Logged on every pass, including one with nothing due |
> | `topics.sweep_unavailable` | WARNING | Wikidata could not be asked; nothing was replaced, and the due works are asked again next pass. Not followed by `topics.swept` |
> | `topics.sweep_error` | ERROR | a whole pass raised, with its traceback; the loop continues |
> | `topics.sweep_wedged` | WARNING | shutdown asked the sweep to stop and it did not within five seconds |
> | `identity.matched` | INFO | before each topic pass, the server matched the library's works and artists to Wikidata (`IdentityService.match`): how many of each were matched, ambiguous, unknown or unchanged since last asked, and the works with no museum identifier. Logged on every pass, including one that matched nothing; the hand-run `python -m arrt.identify` logs it too |
> | `identity.match_unavailable` | WARNING | Wikidata could not be asked while matching. A failure among the works' questions writes no work. Any failure in the artists' half is preceded by `identity.matched`, with `interrupted` true and the counts so far (the works matched included); a failure part way through the name searches also writes and remembers the artists decided before it. The topic pass still runs, and the next pass asks what was not answered |
> | `identity.match_error` | ERROR | matching raised, with its traceback; the topic pass still runs, and the next pass tries again |
>
> At a daily interval `topics.swept` is one line a day plus one per acceptance or
> QID change, so its absence over a day is the signal that the sweep died.

> **The label facts job's events, added 2026-12-23** (`library/services/fact_sweep.py`,
> `build-plan-art-first.md` Chunk 02). It fills what a held work's label leaves
> empty, when a work is accepted, when an item changes, and daily. Its failure mode
> is any periodic job's: new works stay undated and undescribed.
>
> | Event | Level | Says |
> |---|---|---|
> | `facts.off` | INFO | logged **once, at start**: no image source is installed and `WIKIDATA_USER_AGENT` is unset, so there is nobody to ask |
> | `facts.swept` | INFO | a pass finished: works asked about, works filled, facts written, works waiting for a source to answer, and whether Wikimedia's silence ended it early. Logged on every pass, including one that asked nothing |
> | `facts.work_filled`, `facts.artist_filled` | INFO | which facts one source wrote, by field name, and to which work or artist; an acceptance logs them too |
> | `registry.size_implausible` | INFO | Wikidata's size of a work cannot be right (a side no work has, or a shape its picture has not, where it is no sculpture or other object, whose photograph has a shape of its own), so it is left off the label, or off the page of a work not held, which logs it too: the item, and the size as recorded |
> | `registry.last_answer` | WARNING | Wikidata could not be asked again for an answer it was time to ask for again (one with a picture Commons had not said anything of), so a page shows the last one |
> | `facts.taken_back` | INFO | a person corrected a work's or an artist's Wikidata item, and these facts, by field name, went with the old one; the pass the correction wakes fills them from the new |
> | `facts.lookup_unavailable` | WARNING | Wikidata or Wikipedia could not be asked about one work, which a pass within minutes asks again; three in a row end the pass |
> | `facts.work_failed` | ERROR | one work raised, with its traceback; the pass goes on, and takes that work last from then on |
> | `facts.sweep_error` | ERROR | a whole pass raised, with its traceback; the loop continues |
> | `facts.sweep_wedged` | WARNING | shutdown asked the job to stop and it did not within five seconds |

> **What a scan shows, added 2026-12-24** (`library/services/witness.py`,
> `build-plan-art-first.md` Chunk 15). A scan is compared with the picture Wikidata
> names for its work before a Keep takes it. The failure mode is Keeps
> that all wait in New arrivals as `not_compared`, which says only that nothing could be
> said of any scan. **Which of its causes it was is `reason` in `likeness.compared`**: one
> work's own (`no_picture`, `picture_doubted`, `size_at_odds`, `another_side`), or something failing for every
> work (`commons_silent`, `wikidata_silent`, or `no_preview` throughout).
>
> | Event | Level | Says |
> |---|---|---|
> | `likeness.compared` | INFO | what was said of one scan, once each time it is compared, by a Get, a look or a Keep pressed on a waiting work: the work (`qid`), the scan (`image_url`), `shows_picture` (true, false, or null when nobody can say), and the `reason` that settled it. True: `lies_over`. False: `out_of_shape` (not the shape of the work's recorded size) or `unlike` (it cannot be laid over the picture). Null: `another_side` (of a thing in the round), `size_at_odds` (the picture and the recorded size disagree, so neither is believed), `no_picture` (Wikidata names none, or no item is known), `picture_unreadable` (what Commons has cannot be opened here, or is too large to), `commons_silent`, `wikidata_silent` (while the named picture cannot be had, the recorded size, which it would have checked, refuses nothing either), `no_preview` (the scan's small copy is not kept here), `preview_unreadable`, or `out_of_time` (a look's bound). `alike` and `stretch` where the two were laid over each other, against `ALIKE` and `STRETCH` in `likeness.py`: a near miss reads apart from another picture |
> | `likeness.no_reference` | WARNING | Commons could not give the picture a work's scans are compared with, and why; it is asked again after a minute |

> **The palette's events, added 2026-12-14** (`library/acquisition/preparation.py`
> and `queue.py`, `build-plan-artist-identity-and-facets.md` Chunk 03). A work's
> palette is read from its master by preparation, free; its failure mode is a
> Palette group on the Artworks rail that is missing works, with nothing else
> wrong.
>
> | Event | Level | Says |
> |---|---|---|
> | `preparation.palettes_queued` | INFO | at start, how many accepted works with a master and no palette by today's rule were queued to have it read. Expect every prepared work on the first start after the rule ships or changes, and few after: a work whose master cannot be read, or whose every palette value is already held from another source (so no row of the rule's is written), is queued on every start, a free read each |
> | `preparation.palette_read` | INFO | one work's palette was read from its master: the values, and how many of the rule's rows were withdrawn and written |
> | `preparation.palette_unreadable` | WARNING | a work's master could not be read for a palette; the work is prepared anyway and is queued again at the next start |

> **The acquisition queue** (`library/acquisition/queue.py`, since 2026-10-02,
> `build-plan-after-review.md` Chunks 01-02) fetches and then prepares each
> accepted work holding no image, one at a time: woken by acceptance, a pass at
> start, and otherwise when the next retry falls due or a day passes. Its failure
> mode is the sweeps': accepted works quietly stay off every wall.
>
> | Event | Level | Says |
> |---|---|---|
> | `acquisition.queue_pass` | INFO | a pass finished: how many works were due, acquired, failed, given up on and waiting, and the pause it ended in if any. Logged on every pass, including one with nothing due |
> | `acquisition.queue_failed` | INFO | one work's attempt failed; it names the try and when the next is due, and its `failure_kind` when the failure is the schedule's (below) |
> | `acquisition.queue_gave_up` | WARNING | a work failed its last try and waits for Retry; `failure_kind` as above |
> | `acquisition.queue_paused` | WARNING | a deployment fault (`DEPLOYMENT_FAULTS`) paused every fetch, naming the condition; Activity › Queue and the Work page show it with its remedy |
> | `acquisition.queue_host_fault` | ERROR | a fault of the host's, met in the middle of one work (a full or read-only disk, `ENOSPC` or `EROFS`; or a `StorageFault`, which the store raises for a fault of the database itself, a lock another process holds included), with its traceback and the `condition` the pause is named by. The queue pauses and the work's failure count is left as it was, since the same fault would meet every work behind it. A locked database pauses it too, and the queue tries again after fifteen minutes or on the next wake |
> | `acquisition.queue_unexpected` | ERROR | an error nothing anticipated, from one work's attempt, with its traceback; it counts as that work's failure |
> | `acquisition.queue_error` | ERROR | a whole pass, or the wait for the next work, raised, with its traceback; the queue pauses and the loop continues |
> | `acquisition.queue_retry` | INFO | a curator or an agent asked for a work again |
> | `acquisition.queue_held_unprepared` | WARNING | the image a work holds could not be prepared before another was fetched from a source somebody named; the fetch goes on, and may be what puts it right |
> | `acquisition.queue_wedged` | WARNING | shutdown asked the worker to stop and a fetch was still running after five seconds |
> | `acquisition.missing_files_queued` | INFO | at start, how many accepted works were queued because a file their rows name is not on disk: `originals` (fetched again from the Original's source) and `masters` (made again). Expect zero, and every work after a restore without the image tree; a work the queue already held is not counted |
> | `acquisition.tile_cache_swept` | INFO | at start and after each pass, what the sweep of `tile-cache/` kept and removed: `kept`, `kept_bytes`, `removed`, `removed_bytes`, and `unremovable`, the entries it could not remove. Kept is the tiles of fetches the queue will retry on its own and of partial images, each changed within the week (`operational-spec.md` § Routine Operations, Add disk headroom) |
> | `acquisition.tile_cache_unremovable` | WARNING | one source's cached tiles could not be removed (`entry`, `errno`): a permissions problem or a read-only mount. The sweep goes on with the rest and tries again after the next pass |
> | `acquisition.tile_cache_sweep_failed` | ERROR | a sweep raised, or could not list `tile-cache/` at all (`errno`; swept as empty, so the start goes on serving), with its traceback. The queue is not paused, since a sweep costs disk and not fetches; it sweeps again after the next pass |
>
> `acquisition.queue_pass` is at least one line a day and one per acceptance, so
> its absence over a day, or after an acceptance, is the signal that the worker
> died.

> **Today's finds' events, added 2026-12-23** (`library/services/finds.py`,
> `build-plan-art-first.md` Chunk 03). A daily job gathers the works not held that
> the first page offers. Its failure mode is that page saying *gathering* for
> ever, or showing the last thing it had.
>
> | Event | Level | Says |
> |---|---|---|
> | `finds.off` | INFO | logged **once, at start**, when `WIKIDATA_USER_AGENT` is unset: the job is not started |
> | `finds.gathered` | INFO | a pass finished: the days gathered with how many works each holds, and why there was nothing, when there was not. Logged on every pass, including one with nothing to do |
> | `finds.unavailable` | WARNING | Wikidata could not be asked for some of a day's works; what the rest gave is used, and a day left short is gathered again within the hour |
> | `finds.error` | ERROR | a whole pass raised, with its traceback; the loop continues |
> | `finds.wedged` | WARNING | shutdown asked the job to stop and it did not within five seconds |
> | `picture-mats.failed` | WARNING | the mat of a work not held could not be worked out, for a reason other than Commons being out of reach; its page keeps the ground for a work with no mat |
> | `beyond.failed`, `beyond-facts.failed` | WARNING | one question of *Beyond* a work failed; the page shows the rest |

> **The kept answers file's events, added 2026-10-02** (`persistence/kept.py`).
> The file is disposable and every way it fails is a miss, so a page never
> shows the fault: it only asks its foreign source again, and is slow. The
> journal is the one place the difference between "kept" and "asked every time"
> is visible, so each quiet state has a line of its own.
>
> | Event | Level | Says |
> |---|---|---|
> | `kept.opened` | INFO | the file was opened at startup, with its path, how many answers it holds, and how many it threw away as expired |
> | `kept.replaced` | WARNING | the file was not a database, was damaged, or was of another format, and was replaced by an empty one, with the reason. Every page asks again once. Once after an upgrade that changes the format is expected; at every start it is a disk that is failing |
> | `kept.unreadable` | INFO | one answer could not be read back by its namespace's codec, naming the namespace and the error's type, and was dropped. A run of these after an upgrade is a changed answer shape costing one question each; one namespace logging them at every visit is a codec that cannot read what it writes |
> | `kept.unwritable` | WARNING | a namespace's codec could not write an answer, so it is not kept. A bug in the caller's declared type, never a condition of the machine: the page has its answer, and every visit asks again |
> | `kept.failed` | WARNING | a read or write of the file raised (a full disk, a read-only mount), naming the namespace and the operation. The answer is asked fresh or not kept |
>
> Hits and misses are not logged: a page section asks at human pace, and a
> line per view would bury the four above.

## What the museum is told about us

The Art Institute's API is open — no key, no account — but asks callers to
identify themselves. `ARTIC_USER_AGENT` carries a deployment name and a contact
address, and **there is deliberately no default**: sending a made-up identifier
would misrepresent whoever runs this to a third party. Unset leaves the Art
Institute out of phase 2's image sources rather than asking it anonymously, and
Commons is in them only when `WIKIDATA_USER_AGENT` is set, for the same reason.
That is why the startup line `phase2 image_sources=` names the sources configured
— a run stuck at `resolving_images` should be one journal read from its
explanation.

No rate-limit headers exist on that API to read back (measured, not assumed), so
there is no budget signal to log and none is invented.

## The Health Surface

> **Landed (waves 2 and 3, `re-architecture.md` § Seam 2).** The heartbeat's
> *transport* changed and its *contract* did not: each Player sends the same document
> as `POST /walls/{wall_id}/heartbeat`, the file channel is retired, and the one named
> key, `reported_at`, stays the contract. The wall id is in the path, and both
> copies of the name are checked against each other. Both sides are tested against
> `contract/schemas/heartbeat.v1.schema.json` and the spelling of the route against
> `contract/routes.json`, and `contract/` is the only thing the two repositories
> share.
>
> What changes with the transport:
> - **The 60-second interval stops being a wear budget.** It remains bounded by
>   the rotation interval, and it no longer writes the card.
> - **A POST can fail in a way a file write cannot.** The server may be
>   unreachable while the wall is fine, because the Player renders from its
>   cache. A Player that cannot deliver its heartbeat must not stop, retry
>   unboundedly or treat it as a wall failure. It logs, and the panel shows the
>   last heartbeat's age, as today.
> - **The Player may add its screen geometry** as an observation, so the panel
>   can say a work is below the floor *on that wall*. The Library never reads it.
> - **The Player's cache state becomes worth reporting**: how many of the
>   theme's media it holds, and whether any are missing. That is the new way
>   "down looks like up": a newly hung theme whose media never arrived.

**Display writes a heartbeat; curation reads and displays it.**

The display plane writes a small status document to the shared directory on a
regular interval, using the same atomic write-and-rename discipline as the
manifest. It carries: the moment it was written, the manifest version currently
loaded, the work currently displayed, TV connectivity state, e-paper state, and
the last error if any.

**Two names in it are a contract, not a suggestion, because the reader is already
built** (`arrt/src/arrt/programming/manifest/heartbeat.py`): the file is named by the
template **`display-heartbeat-{wall_id}.json`** under `ART_ROOT`, and the timestamp
key is **`reported_at`**, an ISO-8601 instant.
The reader treats any other spelling as an unreadable heartbeat and says so — so a
writer that calls the field `timestamp` produces a plane that looks *down* to
curation while running perfectly. That is this product's defining failure mode
manufactured by the mechanism built to detect it, which is why the key is named
here rather than left to the writer. Everything else in the document is the
writer's to shape: the reader hands the whole object through untouched.

**One heartbeat per wall, since 2026-08-12**, matching the manifest
(`architecture.md` § One manifest per wall). The wall id is the one the curation
catalogue minted. Until 2026-10-02 the display plane took it from `WALL_ID` in its
environment, exactly as it takes `TV_ADDRESS`. The client Player
(`clients.md`) learns its walls from the server's client document and refuses
`WALL_ID`, and one process now writes one heartbeat per wall it shows. The reason is this section's own
requirement read across two rooms: `information-architecture.md` asks health to
name *which* wall is silent, and one shared file cannot — a second display would
overwrite the first's report every minute, so a wall that had gone dark would
read identically to a wall that was fine. The filename is a template rather than
a constant on both sides, and the two copies were held equal by a root-suite
test (since wave 5, each side's instant key is held to the contract's
`instant_key` in its own suite), whose value is that **both sides
moving together is still a break**: a rename that updated both planes would
orphan every heartbeat already on disk and every line of this document.

**The interval is 60 seconds, and it is a wear budget as much as a freshness one.**
This file is rewritten forever, on the same medium as the catalogue, and the
storage decision in `operational-spec.md` § Risks rests on this product having no
unbounded small-write source: a writer that borrowed the manifest poll's ~1 s
cadence by symmetry would commit roughly 86,400 write-and-rename cycles a day to
that medium in perpetuity. The ceiling on the other side is the rotation interval —
the document names the work *currently* displayed, so a heartbeat slower than the
wall's rotation would report works the wall had already left, and would skip others
entirely. Sixty seconds sits comfortably under the 180 s rotation default with
margin for a faster theme. A theme rotating faster than the heartbeat will have
works the panel never names; that is a reporting limitation of a coarse cadence,
not a fault, and it costs nothing because no display behaviour reads this file.

Freshness costs nothing here either, because the panel states staleness in absolute
terms rather than judging it: "last heartbeat: 4 days ago" reads the same whether
the interval is one second or sixty, and nothing downstream compares the age to a
threshold.

> `[DECISION: the display heartbeat is written every 60 seconds | the cadence was
> unspecified while being the product's only unbounded small-write source on the
> medium named as the top operational risk, and the reader judges heartbeat age
> absolutely rather than against a threshold, so a coarse interval costs no
> fidelity; bounded above by the rotation interval, since the document names the
> work currently displayed | user can veto/override]`

> `[DECISION: display writes a heartbeat file rather than curation reading
> display-state.sqlite directly | a file keeps the planes' schemas decoupled and
> reuses a discipline already proven for the manifest, where a cross-process read
> of another plane's database would couple curation to display's internal schema |
> user can veto/override]`

This does not violate the manifest-only norm, which governs the curation → display
direction. The heartbeat runs display → curation, and it creates no availability
dependency for the display plane: display writes it and never checks whether
anyone read it.

**Everything else in the document reaches the panel unread**, as of 2026-08-05.
`GET /api/health` carries the heartbeat's whole object through as `reported`, and
the panel renders whatever keys it finds. That is what gives the TV, panel and
last-error rows of the failure table below a reader — they had none until then,
which made them a monitoring plan whose evidence existed only in a file no
surface opened.

**As of 2026-08-12 it carries one such reading per wall**, under `walls[]`, each
with the wall's id and name beside it, plus one `description` across them all —
which names the wall that has not reported rather than reporting that *a* wall
has not. The sentence applies no threshold and uses no word like "healthy": a
wall has written a heartbeat or it has not, and if it has, the age is stated in
the unit a person reads it in. Deciding whether four minutes is late stays the
reader's, because this plane does not know whether that television was switched
off on purpose.

Passed through rather than unpacked into named fields, and that is the same
decision as naming `reported_at` here: exactly one key is contract, so inventing
more on the reading side would be a second contract the writer never agreed to,
and a writer that spelled one of them differently would drop off the panel in
silence — the failure the one named key exists to prevent, reintroduced for every
other field.

### A client, and a wall on its screen (2026-10-02, `clients.md`)

**Two levels of report, kept apart.** The **client heartbeat** (`POST
/client/heartbeat`) says which outputs a client has, whether each is connected,
and at what size. Settings › Players shows it with its age. **Each wall's
heartbeat** stays what it was: the work on the screen and the last error. A
screen that is unplugged shows up in the first as `connected: false`, while the
wall's own heartbeat keeps beating, because its worker keeps rotating.

The Player's journal events for a client and an HDMI wall:

| Event | Level | Means |
|---|---|---|
| `client.started` | INFO | The process is up, naming its server and cache, and whether it has a Frame |
| `client.wall_started` / `client.wall_stopped` | INFO | The server assigned or took away a wall on an output |
| `client.unreachable` / `client.reachable` | WARNING / INFO | The server cannot be reached; the walls run on from the cache |
| `client.refused` | ERROR | The server refuses this client's token (`CLIENT_TOKEN`) |
| `screen.absent` / `screen.returned` | WARNING / INFO | No screen on the wall's connector, then one again (drawn at once) |
| `screen.draw_failed` / `screen.draw_recovered` | WARNING / INFO | The output refused a picture, said once per episode. The commonest cause is a service user outside group `video` |
| `screen.refresh_failed` / `screen.refresh_recovered` | WARNING / INFO | The same, for the redraw tried on every poll |

On the server, a display that one Player reports while another held it
moves to the reporter with its walls, and the server logs `client.display_moved`
at WARNING, naming the display, both Players and the output, so a move nobody
made can be found by its event as well as its words.

**A Player that has stopped leaves the text console on an HDMI screen**: the
kernel gives the screen back when the process lets go of the display card. On
the wall, that is how an outage looks, and Settings › Players shows the Player
heartbeat ageing.

### The backup records that it succeeded, and the panel reads its age

`operational-spec.md` promises backup age on this panel in absolute terms — "last
successful backup: 6 days ago" — because a backup that silently stopped
succeeding a month ago is the failure that matters for the one asset nothing else
protects. The reading side shipped 2026-08-05, ahead of the job.

**The receipt is `backup-status.json` under `ART_ROOT`, and the key is
`completed_at`.** It is written **only on success**, which is what makes its age
mean what the panel says it means: a job stamping every attempt would report a
fresh age for a backup that has been failing since Tuesday. Everything else in it
is the job's to shape and reaches the panel the same way the heartbeat's does.

> `[DECISION: the backup records its success in a file beside the catalogue,
> never as a row inside it | the backup copies the catalogue, so a receipt
> recorded as a row could only ever be written after the copy was taken — every
> restored catalogue would then carry the *previous* backup's receipt and report
> an age older than the file it came from. A file beside it is stamped by the run
> that succeeded and restores as whatever the destination actually holds |
> user can veto/override]`

**The start-up pass and the copy before a migration say what they did.** A start
that finds the newest generation younger than `BACKUP_INTERVAL_SECONDS` takes no
generation and says so at INFO (`backup.skipped_recent`, with the generation's age
and when the next pass falls due); a backup directory that cannot be listed cannot
vouch for a recent one, so the pass runs and says why at WARNING
(`backup.unlisted`). Before a migration that drops a column or a table, the server
copies the catalogue (`operational-spec.md` § Backup and Restore): INFO
`catalogue.snapshot_taken` names the copy, what the migration would drop and the
copies pruned (its `drops` list carries a rise of the shape generation as one more
item, worded "the catalogue shape generation from 1 to 2", and `SnapshotFailed` says
it as a rise, never as something dropped: wave 2b, Chunk 49, `persistence/migrations.py`
`ShapeGenerationRise`); INFO `catalogue.snapshot_kept` that an earlier copy stands, taken in
the same second or before the migrations a failed start left unfinished; WARNING
`catalogue.snapshot_prune_failed` that an older copy could not be removed, which
stops nothing; and ERROR `catalogue.snapshot_failed` that the copy could
not be written, which stops the start with the catalogue as it was. Every open
of the catalogue records which release opened it (`catalogue_opened`,
`data-model.md`): ERROR `catalogue.newer_release_refused` says the file expects a
catalogue shape generation this release does not know (`recorded_generation` against
this release's `generation`; a newer release number alone refuses nothing), names both
releases, the path and the instant, and stops the start before anything is copied or
changed, at every entry point; WARNING `catalogue.unreadable_release_recorded` says the
recorded release is one this code cannot read (`recorded_release`), which no longer
stops a start; WARNING
`catalogue.migrations_unfinished` says the last open began its migrations and did
not finish them, and this open finishes them. The refusal protects only a
downgrade to a release that itself carries the record (`operational-spec.md`
§ Backup and Restore): v0.11.0's code, measured, opens a file a newer release
migrated without a word. Each pass
that succeeds logs INFO `backup.completed` with the generation's `path`, its
`bytes`, the generations `kept` and how many were `removed`, and, since
2026-11-19, `copy_seconds`: the monotonic time its `VACUUM INTO` took, which is
how long the server's commits could have waited on the copy's lock, and the
figure that would reopen the rollback-journal-over-WAL decision
(`build-plan-audit-wave-2.md`, Goals). The receipt
and the panel's age are the generations' alone: a copy before a migration is not a
backup and does not move the age.

Both ends of this one are ours, unlike the heartbeat's, so the key cannot drift
across planes. It can still drift in time — the reader is built and the writing
job is separate, later work — which is why the name is written here rather than
left in the code that reads it.

### Source plugins: what loaded, and what faulted (2026-10-03, `source-plugins.md`)

Image sources are plugins, so a source can now be missing or broken for reasons
outside this repository. Either way the symptom is works that read as held by
nobody, which looks like a fact about art rather than about this deployment. So
the panel names every installed plugin and what became of it.

- **At startup, each plugin is loaded, declined or failed.** A declined plugin is
  installed and not configured here (the Art Institute without
  `ARTIC_USER_AGENT`), and says which setting would change it. A failed one could
  not be imported, was written for another interface major, raised in its
  factory, or broke the interface's rules, and says which. Logged as
  `source.loading` (INFO, before each factory runs, so a factory that hangs
  leaves its name), `source.loaded`, `source.declined` (INFO) and `source.failed`
  (ERROR). A `SOURCE_ORDER` name no installed plugin has is
  `source.order_unknown` (WARNING), because a misspelling would otherwise
  reorder the sources in silence.
- **While running, a loaded plugin's faults are counted.** A fault is anything a
  plugin raises outside its three answers. It is contained to the call, logged at
  ERROR as `source.plugin_fault` with the traceback's frames, and the panel shows the count
  since startup and the age of the last one. Counts reset with the process,
  because the count is about the code running now. A fault includes answering in
  a shape the interface forbids: an image under another plugin's name, or a
  `None` where a list belongs.
- **A plugin's call past its deadline, and one that has only ever not answered.**
  A finder or reader that has not answered in time (60 s, 30 s for a preview and
  120 s for a browse, unless the plugin declares more, at most 3,600 s) is "could
  not be asked", logged at WARNING as `source.plugin_deadline` naming the plugin
  and the operation, and counted against the plugin beside its faults: it is not a
  fault. The call goes on running on a daemon thread, and its answer, when it
  comes, is dropped with `source.plugin_late` (WARNING); a plugin with four such
  calls still running is answered "could not be asked" at once, without a call.
  The pool does the same for a source it stops waiting for (`image_pool.late`,
  WARNING). A call the run stopped waiting for while still inside its deadline is
  *owed*, and while a plugin owes one no other is started there by a pass going from
  work to work (a look, a preview or Ask makes its one call and is never refused for it;
  `image_pool.still_asking`, `source.plugin_still_asking`, in the table below;
  `docs/source-plugins.md` § Deadlines). The panel's sentence for a plugin that has answered "could not be
  asked" and nothing else since startup says so and how many times, where it used
  to read "loaded, 0 faults": a museum page the parser no longer recognises is no
  fault, and without that sentence it was invisible. Two loaded plugins claiming
  one URL are logged once per pair, naming both (`source.claims_overlap`,
  WARNING).
- **Every URL's query string is cut from every journal line**, by the formatter
  (`logs.JsonFormatter`): message, fields and traceback alike. An HTTP client's
  error names the URL it asked, a reader may answer a URL with a key in it, and a
  paid source's key usually travels in the query, so this is the "no secret in a
  log line" rule (`project-preferences.md`) applied at the one place every line
  passes. What leaves by other routes is scrubbed where it leaves: a plugin's
  failures and decline reason at the containment (they reach the health panel),
  and a recorded acquisition failure in `_record_failure` (it reaches the Work
  page and MCP).
- **A Player's successful request writes no access line** (2026-11-19).
  uvicorn writes one `uvicorn.access` line per request, and a wall's Player asks for
  its manifest and its label every second, so one wall wrote about 170,000 lines a
  day (an estimate from the intervals, not a measurement) and buried the `run_id`
  lines this shape exists for. `logs.QuietPlayerPolls`, attached to that logger by
  `logs.configure`, drops a `2xx` or `304` answer to a Player route; a refusal, a
  missing feed and every other route keep their line, because those are what the
  log is read for. A Player's liveness is its heartbeat on the Walls and Status
  pages, never its access lines. The container's own log is bounded as well
  (`deploy/nas/compose.example.yaml`).
- **The System badge counts a failed plugin and a faulting one**, never a
  declined one, which is a choice and not a problem.
- **Pages a search found are journalled by what became of them** (2026-10-03,
  `source-plugins.md` § Sightings), all at INFO, since none is a problem:
  `sightings.recorded` (how many pages, and how many were new sightings),
  `sightings.claimed` (a page an installed plugin claims, naming the plugin and
  the host, and left to it), and `sightings.no_item` (pages for a work with no
  Wikidata item, which have no key to be kept under). The count by host is a
  query (`GET /api/sightings/hosts`), not a panel signal: it chooses the next
  reader, and is read when that choice is being made.

### The one health model, and what wave 2b adds to the journal (2026-11-20)

**One story about the walls and the Players** (`build-plan-audit-wave-2b.md` Chunks 30,
31, 40 and 60; `arrt/src/arrt/services/health.py`). `GET /api/health` and
`art_display(action='status')` answer, beside the readings above, `troubles` (each a
fault the household should hear of, `about` one of `wall`, `player`, `display_fault`,
`backup`, `source`, `watch` and `failed_fetches`: `TroubleKind`) and `setup_steps` (each a step not yet taken: no wall
recorded, a wall no Player shows, a Player with no token or no first report). The top
bar and the System badge count troubles and never setup steps; the words of a wall's
and a Player's states are the contract's `vocabulary.json` (`display_states`,
`player_states`), quoted by the server with a test against the package. A Player not
heard from and the walls it shows are one trouble, stated on the Player and naming the
walls. **Works the queue holds as failed are a health observation** (`failed_fetches`:
how many, how many will be retried and how many were given up on, and the age of the
newest failure from `acquisition_queue.failed_at`; `age_unknown` counts failures written
before that column, whose time is not guessed), linking to Activity › Queue. Nothing of
it is persisted (`data-model.md` § Player observation). **One step for one cause**
(Chunk 62, `walls_waiting` and `HealthReading.setup_steps`): a Player with no token, or
with one and no first report, is one setup step naming the walls that wait for it ("The
living room Pi has no token yet, so The hall and The study wait for it"), and a wall
waiting for it is neither a step nor a trouble of its own. Such a wall's `display_state`
stays `silent`, the state a Player's label already carries (a new state would change the
contract), and `GET /api/health` says beside it whom it waits for, `waiting_for`
(`{client_id, name, state, words}`), which Status's panel reads; the Walls card reads the
same `waiting_for` from the walls answer (`GET /api/walls`), which carries it since audit
wave 3, so Walls asks `/api/health` for nothing of a wall. A wall
waits only while its Player is being set up and nothing was ever written for it, or its
Player has no token; a wall whose reports came and stopped is a trouble, as it always
was.

**What the journal gains**, each line JSON with its `event` (`arrt/src/arrt/logs.py`):

| Event | Level | Says |
|---|---|---|
| `acquisition.failed` | INFO | a fetch failed with a classified outcome, naming `outcome` and `plugin` (`library/acquisition/service.py`), and `failure_kind`, the kind of failure it was (`FailureKind`, `persistence/records.py`: `unreachable`, `http_missing`, `too_large`, `url_refused` and the rest), null for an outcome that classifies it alone. A count of one kind at one plugin over a day answers "is this museum down, or its links gone, or its images too large" without reading the words, which carry each work's address |
| `acquisition.queue_failed`, `acquisition.queue_gave_up` | as above | now carry `outcome` and `rule`, the retry rule the outcome chose (`RETRY_RULES`, `library/acquisition/queue.py`) |
| `image_pool.link_gone` | INFO | a source answered that every page the work's Wikidata item links at it is gone (interface 1.6), named apart from could-not-be-asked |
| `image_pool.owed` | INFO | phase 2 stopped waiting for a source at the look's 30 s window; its answer is owed to the work's search record |
| `phase_two.judged` | as before | gains `owed`, the sources still owed an answer when the run settled the work, and `gone`, those that answered every linked page is gone (`library/discovery/phase_two.py`) |
| `image_pool.late` | WARNING | gains `recorded`: whether the late answer was written to the search record for the work's next pass, or discarded |
| `image_pool.search_unrecorded` | WARNING | a search's record could not be written; dropped by name, never raised on the run (`library/discovery/pool.py`) |
| `image_pool.still_asking` | INFO | a run, inside its pass over its works, did not ask a source about a work because the source still owes another work an answer (`OWED_CALLS_PER_PLUGIN`, one), whether the pool's own check or the plugin's wrapper refused it: the one line for a run's refusal; the work is not asked there, no search is written, with `provider`, `work_title` and `owed` (`library/discovery/pool.py`) |
| `source.plugin_still_asking` | INFO | within the acquisition queue's pass (a caller that waits for every call it makes), a search or a read was not started at a plugin that owes a call already; a run's refusals are `image_pool.still_asking` and do not write this line; with `plugin`, `operation`, `owed` and `under_way`; the work is left as it was, nothing counted against the plugin (`library/sources/loading.py`) |
| `source.plugin_held_back` | WARNING | once per pass per plugin: after three could-not-be-asked answers in a row (`HOLD_BACK_AFTER`) the rest of the pass did not ask it, with `not_asked` and `after`; the works not asked are left exactly as they were (`library/sources/loading.py`) |
| `spend.cost_unknown` | WARNING | a paid call was sent and never said what it cost; its spend row is recorded with cost unknown (`spend_id`, `category`, `model_id`, `run_id`) |
| `feeds.reconciled` | INFO | the periodic reconciliation corrected a feed: `walls`, `republished`, `refused`, `cause`, `startup` (`programming/feeds.py`) |
| `feed.over_bound` | WARNING | a feed would exceed the contract's `max_bytes` and was not published; the wall keeps its old feed; said once per wall |
| `scheduler.pass` | INFO | now also once per pass for the job `keeps`, which searches again for the kept works that are due, at most five a pass (`ASKED_AGAIN_PER_PASS`), and for the job `feeds`, which reconciles at the first pass and every sixth (`RECONCILE_EVERY_PASSES`, thirty minutes); its counts are walls looked at, walls rewritten and works refused |
| `client.request_refused`, `client.token_issued` | WARNING, INFO | gain the `event` field they lacked (`programming/access.py`) |

Ask's reply line (`arrt.ask`, § Signals) gains `unanswered=`: the model calls that
may have run and been billed with nobody told (no status, a 5xx or a 408), apart from
an answered refusal (`arrt/src/arrt/ask/agent.py`). Since Chunk 62 each such call, and
each call the provider answered without saying what it cost, is a spend row of its own
marked unknown, never a known $0 (`app._record_ask_cost`, `arrt/src/arrt/app.py`).

### What audit wave 3 adds to Status and the journal (2026-11-25)

**Two troubles, and a Player's refused report** (`build-plan-audit-wave-3.md`;
`arrt/src/arrt/services/health.py`, `TroubleKind`). A wall whose next feed would be larger
than a Player reads, held back by an act no person asked for (a heartbeat's roll, a
reconcile, a neighbour rebuilt), is a trouble, `about: feed`, its subject the wall
("‹wall›'s new feed is too large for its Player, so it keeps the one it has; a longer time
for each work on it makes the feed smaller"); a person's own act refused for size is said
to them in its dialog and is not a trouble. It is read from
`FeedPublisher.feeds_over_bound`, which is **kept in memory**: a start begins with none,
and a wall is found again only when a roll or a reconcile next tries its feed and is
refused, not by the start itself. A Player whose client heartbeat the server refused reads
`report_unreadable` (the contract's `player_states`) on Players, MCP's `clients` and
Status, where it read as waiting for its first report or not heard from; Status's trouble
says for how long and why ("‹name›'s reports have been refused for ‹age›. Its last report
could not be read: ‹problem›"), and the walls answer carries the same problem as
`report_problem`, which the Walls card states. The refusal too is kept in memory only,
because 1.3.0 § Transport says the server writes nothing of a refused report: a restart
forgets it, and the Player reads as its last accepted report says until its next report
is refused, which a Player at 1.3.0 sends only when its report changes or it restarts, so
possibly never (`RefusedReports`, `arrt/src/arrt/programming/clients.py`). Status's
sources table gains Searches, Answers with an image and Median latency, read from the
search record (`data-model.md` § SourceSearch).

**What the journal gains**, each line JSON with its `event`:

| Event | Level | Says |
|---|---|---|
| `tool_call.queued` | WARNING | an MCP or Ask call waits for a thread because every thread of its pool is busy (`pool`: `mcp`, 16 threads, or `ask`, 8; `threads`; `waiting`, how many wait), once per call that waits (`arrt/src/arrt/services/threads.py`) |
| `look.pictures_wait` | WARNING | a look's preview fetches wait for a place among the process-wide `PREVIEW_FETCHES_AT_ONCE` (48), once per look that waited, with `pictures`, `fetches_running`, `fetches_waiting` and `fetches_bound`: where a person diagnosing the server's memory sees how many previews were in flight (`arrt/src/arrt/library/services/look.py`) |
| `client.report_refused` | WARNING | a Player's client heartbeat was refused, with `client_id` and `problem`; once per run of one problem, so a Player sending the same refused report every cycle writes one line (`arrt/src/arrt/programming/clients.py`). uvicorn's access line for each `400` is kept as before |
| `feed.over_bound` | WARNING | unchanged, and now beside the trouble above: said once per wall until a feed of the wall is written again |

### A heartbeat is aged by when it arrived

**Every heartbeat the server keeps, the wall's and the client's, carries the
instant the server received it**, as `received_at`, written into the kept file
over any a Player sent (`RECEIVED_AT_KEY`,
`arrt/src/arrt/programming/manifest/heartbeat.py`). Every age the panel states,
every Player's `since`, a silent wall's *Not heard from since*, and every showing
Walls and *Last shown* read is counted from it, so a Pi with no clock battery,
booted on its last saved time a week stale and reporting before NTP corrects it,
reads as reporting from its first report. A file kept before the server wrote
receipts is aged from its `reported_at`, as it always was. `reported_at` stays
the Player's, required, and is read beside the receipt to tell a clock fault, which
`player-contract.md` § Time promises the server can: the same clock picks the slot
the Player's screen shows. A key in the file rather than its modification time,
because a copy or a restore of `ART_ROOT` moves the second.

| Event | Level | Says |
|---|---|---|
| `client.clock_skew` | WARNING | a Player's client heartbeat says a `reported_at` more than 120 seconds (`CLOCK_SKEW_SECONDS`) from when it arrived, with `client_id`, `skew_seconds` (negative behind), `reported_at` and `received_at`; once per episode, which ends at the first report within the bound (`arrt/src/arrt/programming/clients.py`). Kept in memory, so a restart says a clock still wrong once more |
| `wall.clock_skew` | WARNING | the same for a wall's heartbeat, with `wall_id` in place of `client_id` (`arrt/src/arrt/programming/reports.py`) |

### What Arrt tells Heresay (2026-11-29, #451)

**Status's Heresay panel, and `heresay` on `GET /api/health` and `art_display(action='status')`**
(`HeresayReading`, `arrt/src/arrt/services/health.py`): what waits to be told, its bytes and
the age of the oldest; what Heresay refused, kept with its codes for the record (`python -m
arrt heresay` lists them by code); what was sent, when last, and the bytes kept of it for a
replay (`sent_bytes`), which no cap bounds; and whether sending is `off`, `starting`, `sending`
(from the handshake on, and again once an item goes after a wait), `waiting` (with why, and
when it tries again: `retry_at`, `retry_in_seconds`, which hold a wait Heresay asked for, up to a day) or `stopped` (with why, and that a
restart is what sends again). With sending off it
is the one place a person sees how much waits, since the queue fills regardless. An
observation with its ages, never a verdict, except one: **a stopped sender is a trouble**
(`about: heresay`, no subject, "Sending to Heresay has stopped"), which the top bar counts,
because nothing more is told until its cause is mended and the server restarted (the owner's ruling of 2026-11-29). It
is mended on Status itself, as the backup is, so the trouble links nowhere else. A sender
that waits is not a trouble: it tries again by itself. A queue file that cannot be read
reads as `unreadable`, every count unknown rather than zero.

**What the journal gains**, each line JSON with its `event`. The tap's and the queue's lines
never fail a read; the sender's say what it did with the queue:

| Event | Level | Says |
|---|---|---|
| `heresay.label_failed` | WARNING | a plugin's `tells` label, or its search's results reader, raised or answered something it may not (a `TellFetch` for a request that is not a GET); that request is not told and the read goes on, with `source` and `error` (`library/heresay/tap.py`) |
| `heresay.not_copied` | INFO | a labelled response could not be copied; not told, the read goes on |
| `heresay.search_not_told` | INFO | a labelled search cannot be told as the museum received it or as it answered (a streamed body, a body beside parameters, an answer that is not a document, not JSON, or past the size the tap copies), with `reason`; the search goes on |
| `heresay.results_left_out` | INFO | some results a search returned are not told, counted as `unreadable`, `untitled` and `past_limit`: Heresay takes none without a URL and a title, and at most a fixed number |
| `heresay.queue_failed` / `heresay.queue_full` / `heresay.queued` | WARNING / WARNING / INFO | the queue cannot be written, or is at its cap, so what the sources read is not kept for Heresay; then written again, with the counts missed so far. Said once per change of state, not per read (`persistence/heresay_outbox.py`) |
| `heresay.connected` | INFO | the handshake passed, naming Heresay's `environment` and `product` (the product a deployment's key belongs to, checked at the first send) |
| `heresay.sent` | INFO | once per pass over the queue that sent anything, with `count` |
| `heresay.refused` | WARNING | Heresay refused one item with a code of its `caller` class, kept with its `code` for the record and never sent again, with `key` and `source`. A code the sender tries again whatever its class (`TRY_AGAIN` in `library/heresay/sender.py`) is not one |
| `heresay.unreachable` | WARNING | Heresay cannot take what waits for now, or the queue file is locked by another process; said once when a wait starts (again after an item has gone since), and again where Heresay asks for a longer wait than the one it has; with `wait_seconds` and `retry_at`, since a wait Heresay asks for can last a day and Status forgets it at a restart. The items stay queued |
| `heresay.stopped` | ERROR | the sender has stopped, with `problem`: Heresay refused the sender (the key, its role, its readers, the contract, the environment) or answered a code that is not retryable and not the caller's; nothing more goes until that is mended and the server restarted |
| `heresay.sender_raised` | ERROR | the sender raised, with its traceback, and has stopped; Status says so as for `heresay.stopped` |
| `heresay.backfill_plugin` | INFO | one line per plugin at the end of `python -m arrt heresay backfill`: `plugin`, `dry_run`, and the counts `read`, `told`, `not_told`, `gone`, `failed`, `set_aside`, `already`, `unreadable`, `would_read` (`library/heresay/backfill.py`) |
| `heresay.backfill_page_failed` | WARNING | one page the backfill counted `failed`, with `plugin`, `page` (its address, scrubbed as every line is) and `error`: the museum could not be asked, its reader stopped at the answer it was given, or Heresay's queue was full, unwritable or held by the server; the page is not recorded as done, so the next run asks it again (`library/heresay/backfill.py`) |
| `heresay.backfill_page_set_aside` | WARNING | the third run in which a page's reader stopped at a record that was told, in place of that run's `heresay.backfill_page_failed`, with `plugin`, `page`, `tries` and `error` (what the reader refused): no later run asks the page, and an operator puts it back (`operational-spec.md` § Telling Heresay, `library/heresay/backfill.py`) |

### A wall's dark hours (2026-12-24)

| Event | Level | Says |
|---|---|---|
| `wall.dark_hours_set` | INFO | a curator set or cleared a wall's dark hours: `wall_id`, `dark_from`, `dark_until`, both null when the wall is lit all day (`programming/walls.py`) |
| `setting.not_followed` | ERROR | a setting was changed and what was built from the old value could not be rebuilt, with its traceback and `setting`: today the time zone, whose walls keep the nights they had until the next reconcile puts them right (`services/container.py`) |

A wall republished because its nights were read in another zone says so at INFO, naming the zone and what noticed: the
setting changing, a start, or the scheduled reconcile (`FeedPublisher.follow_time_zone`).

### A household pass's neighbours (2026-12-22)

A wall republished rebuilds every wall sharing a work with it (`FeedPublisher._write_v2`). A
neighbour whose rebuild is refused (a `ServiceError`) keeps its feed and is said at WARNING
after the pass, as before. One whose rebuild raises anything else is refused the same way, so
the act asked for on the wall republished is still done, and said as it is caught:

| Event | Level | Says |
|---|---|---|
| `household.neighbour_failed` | ERROR | a neighbour's rebuild raised an error nothing expected, with its traceback, `wall_id` (the neighbour) and `beside` (the wall republished); the neighbour keeps the feed it has (`_Household.build_neighbour`, `arrt/src/arrt/programming/feeds.py`) |

### What the server says of itself: About, Logs and Tasks (2026-12-22)

*(`build-plan-backlog-wave-2.md` Chunk 10.)* Three readings of the server's own
state, each one service call (`arrt/src/arrt/services/system.py`) that the route
and the MCP action both return, so the two answers are equal value for value
(`arrt/tests/integration/test_system_reads.py`).

**About** (`GET /api/system/about`, `art_display(action='about')`, the last
section of System › Status): the package version, the commit the image was
built from, when the server started and its uptime, the Python it runs, the
Player manifest's schema and the source-plugin interface. The commit is the
image's `ARRT_COMMIT` build argument, read at start (`arrt/Dockerfile`,
`arrt/src/arrt/__main__.py`); an image built without it says *not recorded*,
and a value that is not a hexadecimal commit is not recorded either, with one
WARNING `system.commit_unreadable` naming its length, never the value. The art
root is in the answer and the browser shows it only under `?debug`. Nothing else
in it is a host, an address, a path or a key.

**Logs** (`GET /api/system/logs?level=&limit=`, `art_display(action='logs')`,
System › Logs): the newest lines since the server started, newest first, from a
**ring of 2,000 records held in memory** (`logs.RING`, `RING_CAPACITY`),
installed by `logs.configure()` on the root beside the journal's handler. The
ring formats each record with the journal's own `JsonFormatter`, so `scrub` has
already run on a line it holds: a URL's query string is cut there exactly as in
the journal. It is bounded and drops the oldest. **It never blocks or fails a
logging call**: a record it cannot format is dropped and counted (`unformatted`
in the reading), and a reader parses the held lines outside the ring's lock, so
a slow reader holds no logger up (`arrt/tests/unit/test_log_ring.py`). A
restart empties it; the journal keeps every line, and the page says so. **The
access line of a request the server answered (a status below 400) is left to the
journal alone** (`logs.QuietAnsweredRequests`, a filter on the ring): the browser
client's own requests for its scripts and readings were otherwise every line the
page showed, as the UX walk of 2026-12-23 found; a refused or failed request
keeps its line in both. A level
narrows to that level and above, and a level or a limit outside 1 to 2,000 is
refused by name.

**Tasks** (`GET /api/system/tasks`, `art_display(action='tasks')`, System ›
Tasks): every background job once it has started, in the order each started:
its schedule in words, whether something can wake it early, the pass running now,
the last pass's start, end, outcome (`ok`, `failed`) and what it did in the job's
own sentence, and when the next is due. The four periodic jobs (the backup, the
scheduler, the topic sweep, the acquisition queue) run on one loop,
`arrt/src/arrt/periodic.py`, which reports each pass to the task board
(`arrt/src/arrt/services/tasks.py`); the Heresay sender, which runs on the event
loop, reports its own. A pass's detail is scrubbed as the journal is and bounded
to 500 characters. **A task-board write that fails never stops a job**: it is
logged and the job goes on (`arrt/tests/unit/test_periodic.py`,
`arrt/tests/unit/test_task_board.py`). The board is in memory, so a restart
lists each job afresh with no pass yet.

**Each failure is logged once.** The loop logs a pass that raised something
its job did not expect, with its traceback, at the job's own event; a failure
the job names and logs itself (a backup's known failures, `backup.failed`) is
not logged a second time, and the task board carries its outcome either way.

| Event | Level | Says |
|---|---|---|
| `backup.pass_raised` | ERROR | a backup pass raised an error the writer does not name, with its traceback; the loop continues (a known failure is `backup.failed`, once) |
| `backup.wedged` / `scheduler.wedged` | WARNING | shutdown asked the job to stop and its pass was still running after the job's join bound (`waited_seconds`); `topics.sweep_wedged` and `acquisition.queue_wedged` say the same, with the same field |
| `scheduler.loop_raised` | ERROR | a scheduler pass raised outside the jobs it runs, with its traceback; the loop continues |
| `topics.warm_error` | ERROR | warming the topics' read after a sweep raised, with its traceback; the sweep's own result stands |
| `periodic.wait_raised` | ERROR | a job's wait for its next pass raised; the loop waits out its interval instead, so a broken wake cannot spin |
| `periodic.on_failure_raised` | ERROR | what a job does after a failed pass (the queue's pause) raised; the loop continues |
| `tasks.report_failed` | WARNING | the task board refused a job's report, with `task` and its traceback; the job goes on, and the page shows that pass as it last heard of it |
| `system.commit_unreadable` | WARNING | `ARRT_COMMIT` held something that is not a commit, so About says it is not recorded |

### The panel shows staleness in absolute terms

**Never a green dot.** The health panel displays "last heartbeat: 4 days ago", not
a status light. A green indicator that is green because nothing checked is exactly
this product's characteristic failure wearing a UI, and it would be worse than no
panel at all because it manufactures false confidence.

The same rule applies to every derived status the panel shows: state the
observation and its age, not a verdict.

**"4 days ago" is the wording, not shorthand for it.** Both readings state their
age in the unit a person reads it in, because the conversion is the whole service
this panel performs: a display plane down since Tuesday reported "345600 seconds
ago" until 2026-08-05, which is arithmetic handed back to the reader on the one
surface built so they would not have to do any. A negative age — the planes'
clocks disagreeing — is reported as itself rather than folded into zero.

**Nothing here compares an age to a threshold**, and the backup is where that
restraint earns its keep: six days is alarming for a nightly job and unremarkable
for a destination that is usually asleep, and this panel does not know which
deployment it is on.

### Accepted detection latency, stated as a number

**Alerting decision, 2026-07-20:** the operator chose the curation UI health panel
as the only alerting surface — no push notifications, no email, no external
monitor.

The consequence, recorded honestly rather than left implicit: **mean time to
detection is bounded by how often the curator opens the UI**, which for a leisure
activity done in short sessions may be days. Nothing detects a stalled display
plane in the meantime.

This was stress-tested and holds up. If the display plane stalls, the TV keeps
showing the last selected work — the household sees art, just not rotating.
Budget exhaustion and disk-full are self-announcing at the next curation session,
because that is when they block something. The one failure that is genuinely bad
while undetected is **the label disagreeing with the artwork**, which shows guests
confidently wrong information; it is minor, and it is the thing to watch if this
decision is ever revisited.

Deferred rather than rejected: a push notification path (self-hosted ntfy or
similar) for the small set of conditions that would want a human now. Revisit
trigger: if undetected staleness turns out to be annoying in practice, or if
unattended/scheduled discovery is ever added — the latter removes the curator from
the session, which is what makes self-announcing failures self-announcing.

> **2026-09-30: the second revisit trigger is scheduled to fire.**
> `re-architecture.md` § Procurement adds **Watches**, standing searches that
> re-run on a schedule and may auto-accept, plus scheduled upgrade re-searches
> (wave 6). That is exactly "unattended/scheduled discovery", so the
> panel-only decision must be revisited in the wave-6 plan, before Watches ship.
> Three conditions no longer announce themselves at the next session:
> - a Watch whose job silently stopped firing. This has the topic sweep's
>   shape, so it needs a positive signal on every run, including empty ones.
> - a Watch that hit its per-period spending cap;
> - a Watch that auto-accepted something.
>
> Revisiting is not deciding to add push notifications. The operator has
> declined notifications for now. The decision is the operator's, made with this
> trigger in view.

**Revisited 2026-11-09, and panel-only holds: the owner chose "browser only"**
(`build-plan-watches.md`, on the advisor's recommendation). With the trigger in
view, each of the three conditions has a home that does not need a push:

- **A Watch that stopped firing** is *overdue* on Settings › Watches (an hour
  past due with nothing tried), flagged on the status indicator, and missing its
  `scheduler.pass` lines in the log (§ the failure table). Overdue is reckoned
  when a Watch is read, so a dead scheduler shows too.
- **A Watch refused for its cap, or for the allowance,** shows the refusal's
  sentence on the Watch, and the indicator flags an allowance that is spent.
  Neither is a fault. Both are the household's own budget holding, and the cost
  of not knowing is a Watch that waits for the month to turn.
- **A Watch that auto-accepted something** cannot happen, because auto-accept is
  not offered (`security-model.md` § The unattended trigger fired).

**What is accepted:** a Watch that fails or is refused is noticed at the next
visit to the browser, which may be days, as every other failure here is. What
it costs is finds arriving later, never a wrong picture on a wall. **The revisit
trigger becomes:** a household finding that it learned too late that a Watch
had stopped, or any unattended path that can change a wall.

### The one surface the panel does not cover: CI

**Scope correction, 2026-08-06.** The decision above says "the curation UI health
panel as the only alerting surface", and it was written when every failure in
this strategy happened on the operator's own hardware. There is now a class that
does not: a foreign API moving under a measurement recorded in one of the
`*-api-findings.md` documents. `.github/workflows/api-drift.yml` re-runs those
measurements on a schedule, and the panel cannot show its result — the panel
reads a running display plane, and this failure happens on GitHub's runners,
possibly while nothing of ours is running at all.

So the panel-only rule is amended rather than broken: **it governs the running
product; CI has its own route, and this section is that route written down.** Two
distinct faults, two mechanisms, because a run that failed and a run that never
happened leave completely different traces:

**A probe ran and failed.** The failing job opens an issue in this repo's
backlog, one per contract, via `.github/scripts/report_drift_failure.py`. Repeat
failures comment on the open issue rather than opening another, so the comment
history is how long the contract has been moving. **It does not close itself when
the probe goes green**, and that is deliberate: a green run proves the probe
passed, not that anyone reconciled the findings document against what the API now
returns. The operator closes it, having done that work.

**A probe red for a cause nobody has established is known-blocked, so that a new
red still shows (owner's ruling of 2026-11-19, `.prawduct/owner-rulings.md` item
5).** `.github/known-blocked.json` lists each such probe with its issue, the
reason (or "not established"), and an expiry no more than 60 days out;
`.github/scripts/judge_drift_probes.py`, not pytest's exit code, decides whether
the job fails. A red probe that is listed is excused and named in the job summary
with its expiry, so the excuse is visible on every run; a red probe that is not
listed fails the job and opens or comments on its issue as above; a listed probe
that is green fails the job ("delete the row"), unless its row says `intermittent`,
when the summary names it as green this time and the expiry is what ends the
excuse (2026-11-30: the Art Institute's image host refused the museum job in
ten of its twelve runs from 2026-09-21 and answered two, and the job was red on both kinds); an expired row fails by name. A
probe that never ran is never excused. While a probe is excused the weekly run
no longer comments on its issue (#109 and #110 were being commented on every
week with nothing new): the issue is where the cause is worked, and the
expiry is what brings the question back.

*Why an issue rather than email.* GitHub's default Actions email for a scheduled
run goes to whoever last edited the cron file, is silently absent for anyone whose
Actions notifications are off, and breaks the moment somebody else touches the
file. It is also the exact mechanism the 2026-07-20 decision rules out. An issue
survives an unread inbox, does not depend on edit history, and lands where the
remedial work is already tracked. Scheduled runs only — a hand-dispatched run
already has somebody watching it.

**The schedule stopped firing.** Nothing above can fire, because no job runs.
This is the same shape as the topic sweep's `topics.swept`: the positive
signal is a successful run, and its *absence* over an interval is the fault.
`drift-freshness.yml` measures how long since the free tier last
succeeded — **past 21 days fails** (`STALE_AFTER`). *(Until audit wave 2b's Chunk 66,
2026-11-20, it read a paid tier apart too, past 75 days; the paid probe left CI by
the owner's ruling that CI makes no paid call, and is run by hand, so there is no
paid tier to watch.)*
Both known routes land here: a workflow not on the default branch has never run,
and a schedule GitHub disabled for repository inactivity stops refreshing. A tier whose only red probes are unexpired known-blocked rows counts fresh, by the
job's own conclusion; what this check owns of the file is its age, since a row that
expired fails nothing on a day no probe job runs, so on every push to `main` each
row is checked and an expired one fails by name.

*Its limit, stated rather than implied.* That job runs only on a push to `main`,
so absence is detected at the next push, not continuously. A pull request cannot
fix either fault, so failing one would be a red check nobody on that branch can
clear. The undetected window is therefore exactly the window in which nobody was
working — which is the same window in which GitHub disables a schedule, and the
same one in which a stale museum measurement costs nothing.

## Spend as an Observability Signal

Spend is a *signal* here, not only a cost control: the hard cap cannot be trusted
to fail closed without something reading it.

**Read from the authority, never from a local tally.** Per-generation `cost` is
the actual spend for a run, and `limit_remaining` from `GET /api/v1/key` is the
provider's own figure for budget left. A local counter would be a second source of
truth for a number the provider owns, and the two would drift — which is the
reasoning behind the ratified provider-enforced-ceilings norm.

> *(Reversed by the owner 2026-10-07; the note under the signals table says how. #290 builds it: `GET /api/budget`, server half built 2026-10-07.)*
>
> **`limit_remaining` is not surfaced, and as of 2026-08-04 that is settled rather
> than pending.** Two measured facts stand against it: nothing outside the client
> and its tests reads it, and it lags by minutes — it was observed reporting credit
> remaining while live calls were already being refused. A panel built on it would
> tell the operator they had money at the moment spending stopped working.
>
> The question raised 2026-08-02 — show it anyway, as an advisory figure with its
> lag on screen? — **was answered no by the operator.** The reasoning is under the
> signals table: the figure fails by inversion rather than by staleness, so stating
> its age does not warn about the case that bites.
>
> This does **not** overturn the corollary above, which is a ratified norm owned by
> `nonfunctional-requirements.md` § Direction and is not this artifact's to amend.
> The corollary answers "where does budget-left come from if you show it" —
> authority, never a local tally — and that answer is untouched. The honest budget
> signals remain recorded per-run spend and the `halted_by_budget` outcome.

Surfaced in two places: before a run (the estimate, so the curator can decline)
and after (the actual). `halted_by_budget` is a first-class outcome that must be
distinguishable in both logs and tool results from an ordinary failure — an agent
has to be able to tell "you are out of money" from "the fetch failed" and stop
rather than retry.

## Sensitive Data in Logs

**No secret may ever reach a log line.** This has unusual force here because the
repository is **public** and log excerpts are exactly what gets pasted into a
GitHub issue. Concretely: no OpenRouter API key, no TV pairing token, no
client token, no Heresay key, no full `Authorization` header, no `.env` dump on
startup. The startup line says whether Heresay sending is on and in which
environment, and never its address or its key (`arrt/tests/integration/test_startup.py`). A refused
Player request is logged by the client it came from, or as "an unknown client",
with the reason (`Refused a Player request from …`), once per that subject per
ten minutes, and never with the token it presented or the wall id it asked for;
`arrt/tests/contract/test_player_surface.py` holds that.

**Programming's reconciliation says what it changed** (from 2026-09-30): `Wall
…: took works the Library no longer offers off the published manifest (…)` and
`withdrew the standing pin` at INFO, naming only the works that wall lost, and at
startup, when there is nothing to do, `Reconciled N walls against the Library at
startup: nothing to change`. A start that cannot rewrite a manifest logs the
failure at ERROR and serves anyway.

Beyond credentials there is very little to filter — no accounts and no user
records. Prompts and model responses may be logged freely; they contain artwork
metadata and curatorial intent.

> **"No PII" stopped being true on 2026-08-12 and this paragraph did not notice**
> — found by Critic review, and corrected here rather than argued with.
> From then until 2026-10-09 `ConversationTurn.text` was the product's only
> retained free-text record of a person; since then the curator's words are held
> only in the server's memory for a thread's life (`security-model.md` § The
> curator's own words). Either way that is a classification this section owns the
> log-filtering consequences of, and the path is live: a Get from words hands the
> curator's sentence to `DiscoveryRunner.start(intent_text=...)`, and
> § Correlation's stated reason for structured logging is that "an intent is the
> curator's own words and goes in a log line".
>
> **So forgetting a thread does not reach the journal, and that is a limit rather
> than a gap to close.** A log line is written once and shipped; a retraction mechanism
> over journald would be a second, weaker copy of a deletion guarantee this
> product does not otherwise make. What follows instead is that **the words are
> the one thing here whose logging is a decision rather than a freedom**: an
> intent is logged because a run cannot be explained without the sentence that
> started it, and a turn's full text is not. That is the built shape rather than
> an aspiration: `run.started` carries `intent_text`, and Ask's one line per
> reply carries its thread, steps and cost and no words at all. If that ever changes,
> it changes here first. `security-model.md` is the authority on what the record is; this
> section is the authority on where it may be repeated.

## What Each Failure Looks Like

The practical test of this strategy — for each failure in `architecture.md`, what
signal exists:

| Failure | Signal |
|---|---|
| The wired collection could not be browsed | `browse.unreachable` at WARNING, and nothing else — a supplement is swallowed so it cannot fail the run, which makes this line the only trace that one was attempted. **Distinguish it from a collection that answered and offered nothing**, which is `browse.offered` carrying `works_offered: 0` against a non-zero `collection_holds`: that is every candidate declined, and `browse.below_floor` / `work.suppressed` / `work.already_present` say which gate did it |
| Display plane stalled or dead | Heartbeat stops advancing; panel shows its age |
| TV unreachable | Heartbeat carries TV connectivity state; WARNING in the journal. **The panel renders the heartbeat's whole reported document as of 2026-08-05**, so this row and the two below it have a reader rather than naming a field nothing displayed |
| E-paper panel not updating | Heartbeat carries its state, and the panel shows it — same mechanism as the row above, and no second contract. *(2026-10-08: the panel is a label output now, so its state is the client heartbeat's `label_outputs[].connected` — false for a panel that would not open or whose last draw failed — and no longer the wall heartbeat's `has_label_surface` / `label_surface_working`, which every wall reports false / null. Two things the wall heartbeat carried, why a panel would not open (`panel.unavailable`) and a geometry with no usable area (`label.unusable`, the panel still `connected`), are in the journal and, since contract 1.4.0, in the report too, as the label output's `problem`, which the Players screen states under the panel while the Player reports.)* **The journal answers the question the heartbeat cannot**, added 2026-08-13: the heartbeat is a snapshot of current state, so it can say the surface is working and never say *what it captioned*, and its `current_work_id` is the rotation's rather than the label's — the two disagree exactly when the label is wrong, which is the failure that matters. `label.drawn` names the work per draw, so the panel's history is reconstructable after the fact and joinable to `rotation.selected` |
| **The panel is captioning, and nobody can read it** | `label.shrunk` at WARNING per draw, carrying the lines set below the floor as the catalogue spells them, the derived `floor_px` and the `smallest_px` actually set. **The only WARNING this plane emits about legibility, and the condition an accessibility ruling rests on.** Type never shrinks to fit — except for the facts that identify the work, which shrink rather than vanishing, because a name too small to read at 7 feet can still be read by somebody who steps closer. That exception is only safe because this line exists: illegible type fails invisibly, and a panel routinely setting names below the floor is a misconfigured device — too small a panel, or one read from further than `EPD_VIEWING_DISTANCE_INCHES` claims — which nobody discovers by eye. **INFO would have been wrong**: a dropped medium is the engine working as designed and a name below the floor is a deployment that cannot show its corpus. **Not episode-gated, unlike `label.failed`**: the shrunk set is per work rather than per device, so a gate would swallow a different label's shrink to spare a repeat of the first |
| **The label surface has no usable area at all** | `label.unusable` at WARNING, added 2026-08-13, replacing the `label.drawn` that would otherwise claim a caption that is not there. Reachable rather than theoretical: the margin derives from the primary tier, which grows with viewing distance, so a device configured to be read from far enough away borders its own label out of existence. **It is guarded on facts having existed and not been placed**, because a work whose institution published no label text also lays out to nothing — and that is a fact about the record rather than about the device. **Episode-gated like `label.failed` and unlike `label.shrunk`**, and the split is the same one the `work_id` paragraph draws: a shrunk set belongs to one work, so a gate would swallow the next work's, while this is a statement about the surface and says the same thing whatever the wall shows. What causes it is a geometry setting, so it holds until somebody changes one — ungated, that is the same line some five hundred times a day at the default rotation, in the only channel this plane reports failure through. **The episode ends on `label.drawn` with no recovery line of its own**: a label actually placed is the proof, and that line already names it, where `label.recovered` exists only because `label.failed`'s success path is silent. **The heartbeat carries it too, added 2026-08-13, and the episode gate is why it must**: this row described the journal as the whole answer, and the one WARNING an episode emits can be hours scrolled away on a headless Pi while the panel has been blank throughout — so the condition is written to `last_error`, which the health panel reads every beat. **`label_surface_working` stays `true`** on that path, because the driver took the frame and the geometry is what failed; reporting the driver broken would send somebody to the panel wiring for a margin they can change in a config file |
| **A name the line breaker split across rows** | `label.name_wrapped` at WARNING per draw, added 2026-08-13, carrying the line as the catalogue spells it, the row count and the wrap width. **The fault a person found by standing in front of the panel, and the channel that would have said it.** The wall drew `KATSUSHIKA,` / `Hokusai, Japanese` / `1760–1849` — every fact split mid-phrase, the comma that inverts the name stranded at a row end where the weight distinguishing it from a list separator cannot work — and nothing reported it: type was at its tier so `label.shrunk` was silent, every fact was placed so `label.truncated` was silent, and `label.drawn` said the panel was captioning the work. The name ladder exists to prevent this and normally does; reaching here means no arrangement of the name fitted, which is a fact about the *device* — too narrow a panel, or type calibrated for a reader further away — which is why it is a WARNING beside `label.shrunk` rather than an INFO beside `label.truncated`. **Load-bearing beyond its own report**: `legibility.MARGIN_TO_PRIMARY_RATIO` cites the ladder's wrap trigger to declare itself freely movable, and without this line the next margin, viewing-distance or panel change could put the fault back on the wall in silence |
| **A work whose institution published no label text** | `label.absent` at INFO per draw, added 2026-08-13. Not a failure and not `label.unusable`: that one is the device bordering a label out of existence, this is a record with nothing to print, where a blank surface is the right answer. It has its own line because the success line it used to fall through to made two claims that were both false — that the panel was captioning the work, of a frame with no ink, and (by ending the `label.unusable` episode) that the surface had usable area again, which a label with nothing in it cannot demonstrate. Ending the episode there would have silenced the warning for every later work until the geometry changed |
| **The panel captions the wrong work, or stops captioning** | `label.drawn` at INFO per draw, carrying `work_id` and `tv_content_id`. **The only positive label signal, and it exists because every other one is an exception** — `label.failed`, `label.truncated` and `label.recovered` all fire on something going wrong, so before 2026-08-13 a panel captioning correctly all day emitted nothing whatsoever and was indistinguishable in the journal from one that stopped at boot. Its *absence* over a rotation is what says the label stopped following the wall. **A picture no manifest can name is `label.blanked`, not a success and not a failure**: somebody choosing an art-store image with the remote gets a deliberately blank panel, and a success event there would answer *why is the label empty* by naming a work that is not on the wall. It carries the content id because there is no `work_id` on that path to carry |
| Backup silently stopped succeeding | **`backup-status.json` stops advancing; the panel shows its age.** The receipt is written only on success, so a failing job goes stale rather than reporting fresh. Nothing has ever written one is itself an observation the panel states plainly |
| Manifest references a missing file | WARNING per work, and the work is skipped — the run continues |
| A transaction's rollback fails after its body failed | `store.rollback_failed` at ERROR, with the rollback's traceback and its `detail`. The caller still receives the body's own error (a refusal stays a refusal, and a fault stays that fault), so this line is the only trace of the second failure (`persistence/durable.py`) |
| **The TV takes selections and displays none of them** | `rotation.wall_unchanged` at WARNING **once**, carrying the id that was accepted and the set's own `art_mode` — then `rotation.wall_recovered` at INFO when the wall starts changing again. **The pairing is the design**, because the condition lasts as long as somebody leaves the panel off: a line per rotation would be a hundred a night saying the one thing that has not changed, and journald rate-limits by dropping the ERRORs this plane's only failure channel carries. The art-mode flag is read on this path for the operator's sake — it is the answer to *why is the wall not changing*, and it costs one call on a rotation that has already failed. It is read **separately, before every selection**, for a different purpose: the plane may not touch a television somebody is watching, and that gate asks whether it may act at all rather than why it did not. **The absence of `rotation.selected` is not itself the signal**: nothing distinguishes a wall that stopped changing from a daemon that stopped running, which is what this line exists to say |
| Manifest major version unrecognised | ERROR, previous manifest retained. *(2026-09-30: the same over HTTP, from wave 2. Wave 4's major-2 bump, when compositing moves to the Player, is the planned occasion for it, so the ERROR is how an un-upgraded Player announces itself. See `re-architecture.md`.)* |
| *Planned, 2026-09-30:* the server is unreachable from a Player | The Player keeps rendering from its cache (`nonfunctional-requirements.md` § Direction, amended). It logs the failed poll once per episode rather than per poll, the same pairing `rotation.wall_unchanged` uses. The panel shows the heartbeat's age, which grows only if the POST also fails. It becomes a real fault when the manifest names media the cache does not hold, and the heartbeat's cache report exists to say that. Built in wave 2 |
| *Built 2026-11-09 (`build-plan-watches.md`):* a scheduled Library job (Watch; later the upgrade re-search) stopped running | `scheduler.pass` at INFO once per job per pass (every five minutes, `PASS_SECONDS`), including empty ones, as with the topic sweep, carrying `due`, `started` and `refused`. Absence over an interval is the fault in the log; `scheduler.started` says the thread began, and `scheduler.wedged` that it would not stop. **In the browser, a Watch is *overdue* when it is on, unattended work is on, and it has been due for over an hour (`OVERDUE_AFTER`) with nothing tried**, whatever its cadence, because a live scheduler tries a due Watch within one pass. Reckoned when the Watch is read, not by the scheduler, so a scheduler that died is still seen: Settings › Watches says so and the status indicator flags it. No push channel (the owner, 2026-11-09, § Accepted detection latency) |
| *Built 2026-11-09:* a scheduled job's pass raised | `scheduler.pass_failed` at ERROR with the job's name and the trace; the other jobs' passes still run, and the next pass tries again |
| *Built 2026-11-09:* a due Watch did not start | `watch.refused` at INFO with its `refusal` (`off`, `no_key`, `allowance_spent`, `cap_spent`, `could_not_start`), and the refusal stored on the Watch, which Settings › Watches shows in a sentence. Not a fault: the household's budget holding. `watch.could_not_start` at ERROR with the trace is the one refusal that is a fault |
| *Built 2026-11-09:* a Watch's run started but its record did not | `watch.unrecorded_start` at ERROR, naming the run. The Watch is not started again: since 2026-11-19 "due" reads the newest run carrying the Watch's id (`WatchService.standing`), so the run is the record of the attempt and the Watch next falls due a cadence after it. Before then the next pass, not seeing the note, started the Watch again, a paid run each time |
| Budget exhausted | `halted_by_budget` outcome on the run, and the refusal text names the cause. *(Corrected 2026-08-02: this also promised "`limit_remaining` at zero in the UI" — a figure no surface exposes, and one that lags badly enough to read non-zero while calls are already being refused. See the note under the signals table.)* |
| Acquisition queue stopped running | `acquisition.queue_pass` at INFO on every pass, including empty ones; its absence for more than a day, or after an acceptance, is the fault, and Activity › Queue keeps showing *queued* works that never move. A run of `acquisition.queue_paused` or `acquisition.queue_host_fault` is the deployment refusing (disk, binary, provider, database), not the worker dying |
| Topic sweep stopped running | `topics.swept` at INFO on every pass, including empty ones; its absence for more than a day, or after an acceptance, is the fault. A run of `topics.sweep_unavailable` is Wikidata refusing, not the sweep dying. With no `WIKIDATA_USER_AGENT` the one `topics.off` line at start says why there is nothing |
| The picture store grows without bound | **By design** (owner, 2026-10-06: no ceiling). Its files and bytes are on the health panel and `art_display(action='status')`, counted at most ten minutes ago; the operator watches the figure. *(Replaced 2026-10-06 the row for the preview sweep stopping, which retired.)* |
| Disk nearly full | Guarded *before* acquisition starts, not discovered as an exception during it |
| A work silently absent from a theme | **The manifest build reports exclusions** with a per-work reason — see `architecture.md`. Not a log line: a first-class UI surface |
| Mat colour degraded to the dominant-colour fallback | Recorded on the record itself (`MatColor.method`), not merely logged. The 2024 code degrades invisibly |
| Curation killed mid-run (OOM, deploy restart, crash) | **Startup reconciliation logs one line per run it moves to `interrupted`**, at WARNING, with the run id and its prior status. This is the only signal that a run died — the dying process cannot report its own death, and the operator's next clue would otherwise be `resolve_images` refusing work ids. Silence here means reconciliation did not run, which is itself the bug (`data-model.md` → State Machines) |
| A foreign API moved under a recorded measurement | **An issue in this repo's backlog, one per contract**, opened by the failing `api-drift.yml` job; repeat failures comment on it rather than opening another. Not the panel — this failure happens on GitHub's runners, possibly while nothing of ours is running. It stays open until a human reconciles the `*-api-findings.md` document, because a green re-run proves the probe passed and nothing about whether anyone did the work. A probe listed in `.github/known-blocked.json` (cause not established, expiry within 60 days) is excused and named in the summary instead, and only a probe that is red and not listed opens one. See § The one surface the panel does not cover |
| The API-drift schedule stopped firing | **The only signal is a positive one, exactly as with the topic sweep**: a successful run per tier, whose *absence* is the fault. `drift-freshness.yml` fails past 21 days for the free tier, the only one CI runs since wave 2b's Chunk 66 (the paid probe is run by hand). Covers both routes — never on the default branch, and disabled for repository inactivity. Detected at the next push to `main`, not continuously |
| A default-suite regression reaches `main` | `tests.yml` runs every suite `.testament.toml` declares but `image` (governance, curation, browser, contract, and since wave 2b's Chunk 29 `player`, the real-Player test) on testament's pool on every pull request (`image`, the server image's test stage, needs a run signed with an owner secret CI's key does not hold, and is run from a machine doing the work: Chunk 65, `NOT_CI` in `pool_or_fallback.py`), after a lint step of ruff and black (the type check runs on the pool, in the governance suite's type gate); when the pool cannot answer for ten minutes it runs lint and the governance, curation and contract suites on the GitHub runner instead, each from the manifest's own command (`pool_or_fallback.py fallback --suite`, Chunk 52), never the browser or real-Player suite (`LEFT_OUT`, by the owner's ruling of 2026-11-20), and the job summary opens with one line saying where it ran (`.github/scripts/pool_or_fallback.py`), so a green check is "every suite" only when it says it ran on the pool. Since 2026-11-18 a push to `main` runs nothing: the release pull request already ran the tree it merges. The image's own test target is built by `image.yml` on a pull request into `main`, which is a release, and when run by hand, and on no other pull request (since wave 2b's Chunk 56; it had built on any pull request that changed the image's environment, a step now gone). What that costs before `develop`: a Dockerfile, lockfile or interpreter change that no longer builds, or a test that passes only as the files' owner, is met at the pull request into `main`; `tests/test_the_image_carries_what_tests_read.py` holds what the image's test stage copies against what the tests open. Until 2026-08-06 there was no such signal at all: the repo had two workflows, and neither ran the suites that gate correctness, so a reviewer reading two green checks was reading the browser suite and a schedule |

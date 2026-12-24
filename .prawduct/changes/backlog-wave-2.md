---
schema: 1
type: feature
scope: backlog-wave-2
date: 2026-12-23
title: Backlog wave 2, the items that built on wave 1
closes: [brookstalley/arrt#97, brookstalley/arrt#126, brookstalley/arrt#135, brookstalley/arrt#140, brookstalley/arrt#141, brookstalley/arrt#150, brookstalley/arrt#186, brookstalley/arrt#204, brookstalley/arrt#210, brookstalley/arrt#211, brookstalley/arrt#214, brookstalley/arrt#221, brookstalley/arrt#228, brookstalley/arrt#231, brookstalley/arrt#235, brookstalley/arrt#282, brookstalley/arrt#315, brookstalley/arrt#320, brookstalley/arrt#379, brookstalley/arrt#385, brookstalley/arrt#425, brookstalley/arrt#433, brookstalley/arrt#439, brookstalley/arrt#454, brookstalley/arrt#457, brookstalley/arrt#458, brookstalley/arrt#475]
---
Built by twelve delegates, one per chunk of `build-plan-backlog-wave-2.md`, and integrated by the coordinator.

- **Players' reports (#97, #475, #315, #458).** A wall's heartbeat and a Player's report are one kind of observed
  reading, aged by when the server received them, so a Player with a wrong clock is no longer shown as silent or
  as fresh. A clock far from the server's is said once per episode. A label panel says why it cannot be used
  (`problem`), and the Players page shows it in the Player's words. A report refused for its size is remembered
  as refused, as a malformed one already was.
- **Catalogue listing (#204, #211, #135).** The list of ways to narrow Artworks is stated once and both surfaces
  read it. Artworks sorts by the artist's surname. `facet_id` is gone from the listing; facets a model infers are
  filed as a narrower item.
- **The label (#141, #385).** The label corpus holds the longest title and dimensions of the 2024 index as Arrt
  sends them, and a commentary with a line break. The contract says what a label's title can be: the catalogue
  refuses an empty one, and a work with no title carries the one its source or curator gave it, often "Untitled",
  which Arrt never makes up (`player-contract.md` § The manifest's label).
- **Programming (#439, #425).** A wall has dark hours, read in the household's time zone (`TIME_ZONE`): the
  schedule published to its Player has a gap for them each night, a scene is cut at them, and they are set from
  the Walls screen and from `art_display`. Their edges keep local time across a clock change. A wall whose feed is
  rebuilt in the night opens on the work it was going to open on, unless that work has left its theme; *Show now* in
  the night puts its work up when the wall is lit again, whether or not the theme holds it, and *Next* moves the
  opening on by one.
- **Sources (#235, #228, #231, #221, #282, #140).** Three museums join the built-in sources: the Cleveland Museum
  of Art, the V&A, and the Smithsonian's art museums. Commons offers the files marked as a work's reproduction
  beside the item's own image, and its review card says what was compared. A record that names a culture where a
  maker goes ("Moche") matches that culture asked for with or without the word "culture", and a makerless Art
  Institute record carries its printed attribution as the image's culture. The plugin interface is 1.10.
  Europeana (#227) was measured and not built.
- **Heresay (#457, #214, #454).** The Sources screen counts the sites whose pages named works, and how many of those
  pages an installed plugin could read. `python -m arrt heresay backfill` reads each museum record the Library
  holds once more, so Heresay is told what Arrt read before it kept anything for it: paced, with a dry run that
  writes nothing, and a log line for each page it could not finish. It records each page before and after asking it,
  so a rerun asks only the pages whose record was not told; a page whose reader stops at its record in three runs is
  set aside, and the runbook says how to have it asked again.
- **Deployment (#186, #433).** The backup writer's receipt has one path, its schedule is proven by a test that
  starts the server, and the image's test stage runs the suite it ships. The backup, the scheduler, the topic
  sweep and the acquisition queue run on one loop (`arrt/src/arrt/periodic.py`), and a failed backup is one log
  line where it was two. The backup's job is still declared beside the backup writer, as each other job is
  declared in its own module; the loop itself is out of persistence.
- **The Work page (#126, #379).** *Edit…* writes a commentary of at most 280 characters, shown under the label
  and sent to the wall's label. The mat's *Ask for three…* offers three colours from a model, at a stated cost,
  and takes one.
- **System (#320).** System › Status gains About: the version and the commit the image was built from, when the
  server started, its Python, the manifest schema and the plugin interface. Logs is a page of the server's most
  recent 2,000 log lines, scrubbed as the log is. Tasks is a page of each background job, when it last ran, what
  it did or why it failed, and when it is next due. All three are also `art_display` actions.
- **Discovery (#210, #150).** An artist can be looked for at a gallery that lists their works, and the works it
  lists are proposed after the model's. An OpenRouter answer that cannot be read because it ran away, into blank
  space or one endless string, is named as that.
  The drift probes agree with what OpenRouter answers today.

### Assertions this wave changed

Each is the required behaviour moving, not a weaker check.

- Artworks' expected order in two listing tests: by surname (#211).
- Two sightings tests that said a page an installed plugin claims is not stored now say it is stored and never
  counted as unread (#214).
- Tests that aged a Player's report through `reported_at` age it through its receipt (#475), the Walls card's
  silent-wall browser test among them.
- The wall dialog's panels are held by name, eight with *Dark hours*, where a count of seven was held (#425).
- The Work page's toolbar test expects *Edit…* (#126).
- `test_discovery_scoring`: the evaluation's worst-case bound at the measured search fee.
- `test_heresay_search` `FIELDS` gains `artist_display`; the plugin-order test holds the two built-in firsts and
  an alphabetical rest, where it listed three names.
- `test_heresay_sender`'s sender double takes the task board the server now passes; no assertion changed.
- `test_mcp_break`: an argument's list of choices may gain a member and may not lose one; exact equality read
  the household's time zone joining `art_settings` as a break.
- Three migration tests pin the `walls` table's columns and gain the two new ones.
- The Art Institute fixture built on an unmeasured shape is replaced by two recorded answers, and the Smithsonian
  test that refused the bare host now accepts it (both corrected by the live checks).
- The Commons live test reads the first of an item's files, now that an item offers its reproductions too.

## Consumer note

- **Settings:** `TIME_ZONE` is new and has no default; dark hours are refused until it is set, and a changed zone
  republishes each wall that has dark hours at once. `MAT_CANDIDATES_ESTIMATE_USD` is new and has a default.
  **`SMITHSONIAN_API_KEY` is new, and the Smithsonian plugin declines without it**: a key is free from
  api.data.gov (`.env.example`). **`DISCOVERY_SEARCH_COST_USD` is now 0.005 by default, where it was 0.001**, the
  measured price of a search. The old `.env.example` set 0.001 as a live line, so a deployment that copied it goes
  on quoting every run's searches at a fifth of what they cost: delete the line, or raise it to 0.005. Nothing is
  renamed or removed.
- **Catalogue:** `walls` gains nullable `dark_from` and `dark_until`, widened onto an existing file at startup, and
  the table `asked_works` is new: the work last asked for by name on each wall, which a dark one may open on.
  Heresay's queue, a file of its own (`ART_ROOT/heresay/outbox.sqlite`), gains a table recording what came of each
  page the backfill asked, made on its first real run (`operational-spec.md` § Telling Heresay). No migration, no schema
  generation change; an older release ignores all three.
- **API and MCP:** `PUT /api/walls/{wall_id}/dark-hours` and `art_display(action='set_dark_hours')` are new, as
  are the routes and actions behind commentary, the mat offer and the three System pages. The two observed
  answers (a wall's heartbeat, the backup's receipt) list their timestamp last; no key or value changed.
  `art_settings(action='set')` accepts `time_zone`. Artworks' default order changed to the artist's surname.
- **Source plugins:** interface 1.10 is additive. `FoundImage.culture` and `from_registry` are new and optional,
  and `Finder.list_works` is optional. A plugin written for 1.9 loads unchanged.
- **Contract:** 1.4.0 is written and not cut. Every change is additive: a label output's `problem`, six
  client-heartbeat fixtures, two label-corpus records and the untitled title, one schedule feed with seven
  vectors, and the too-large row's meaning. `player-contract.md` § What a Player does at 1.4.0 says what a Player
  does when it moves its pin. The package's version, its tag and its frozen copy move together on the owner's
  word.
- **Arrt Player:** nothing here changes what a Player at `contract-v1.3.0` does. Sending `problem` and taking the
  new corpus records are filed in its repository.
- **Image:** the Dockerfile has `runtime`, `build` and app stages and ignores `tests/live`; the image built is
  the same. It takes a new build argument, `ARRT_COMMIT`; a build that passes none, as the operator's deploy
  script does until it is changed, shows the commit on About as "Not recorded".
- **Shutdown:** a background job whose first pass is due at once runs that pass even when the server is stopped
  in the instant after it starts; the pass is handed the stop and the halt still waits only its bound.

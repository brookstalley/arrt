---
artifact: information-architecture
version: 1
depends_on:
  - artifact: product-brief
  - artifact: data-model
  - artifact: nonfunctional-requirements
  - artifact: api-contract
last_validated: null
---

# Information Architecture

The curation plane's screen structure, navigation and flows. Authored 2026-08-10,
after the surface had already been built across six chunks — so this artifact is
partly a description of what exists and partly a redesign of it, and every place
those differ is marked **CHANGE** with the reasoning.

> **Direction changed 2026-09-30 — see `re-architecture.md`; most of it has
> landed.** The curation plane is the **server** of a two-product system. It
> holds the *Library* (what exists and what to acquire) and *Programming* (what
> hangs where), and it runs on the household NAS, not the Pi. **This remains the
> one human interface.** *(The navigation norm below was amended later the same
> day, to the *arr layout. The owner's ruling and its cost are in § Direction.)*
> Built since, and in the tables below: **Watches** (standing searches), as a
> Settings page, and Settings' five pages (Players, Sources, Watches, General
> and Taste) under the Settings index. Not designed into a screen yet: a **smart
> theme** (a rule over facts and tags, which `re-architecture.md` calls a smart
> playlist) and a second, open layer of *programming tags*. § Open questions
> names where each is expected to land.

> **Direction changed 2026-10-01 — see `ia-proposal.md` § Rulings.** The owner
> ruled nine decisions on an IA derived from `user-scenarios.md`: one-world search
> (held and unheld works together, each with its state), an Artist page as hub,
> Topic pages, Add New dissolved into a *Get* action and *Ask*, a default *All
> works* theme that ordinary acceptances join, registry IDs stored, and hanging
> for a duration left to wave 4. *(2026-10-02: ruling 5a's "excursion" became a
> **destination** on every Get, *All works* by default or any other theme, by the
> owner's rulings in `build-plan-topics-and-destinations.md`, which also places
> Topics (under Discover since 2026-12-23). *Topic pages* are built by that plan's Chunk 05:
> Topics at `#topics` and one topic at `#topic/<qid>`, in the tables below.)*
> **The authority chain, as it now runs.** This artifact describes what runs, and
> its tables are guarded against the built client. The proposal's rulings of 2026-10-01,
> 2026-10-07, 2026-10-11 and 2026-10-27 have been carried into the tables below,
> so for a screen they name, **these tables win**; `ia-proposal.md` is the record
> of the proposal and of each ruling's words, and marks the sections the tables
> superseded. A ruling not yet built is stated in its own place as not built.

## Direction

<!-- Ratified by the owner 2026-08-11. Amended by the owner 2026-09-30 and 2026-12-23. Enforcement row in project-preferences.md. -->

**The machinery is laid out like the *arr apps, behind *Manage*. The rest is laid out for someone looking at art.**
Behind Manage there is a sidebar of sections with their pages, and a page an *arr app also has goes where the *arr app
puts it and takes its name. At the front there are four places, *Today*, *Discover*, *Collection* and *Walls*, and
`experience-vision.md` decides what is on them. A page belongs behind Manage when it is about how the software is doing
(Activity, Wanted, Settings, System), and at the front when it is about art. Home is Today. A subsystem that gains a UI
gets a page inside an existing section, never a section of its own; a new one needs an owner ruling.

> **Why:** the owner ruled on 2026-12-23 that the app is for people who love art and that the builder may take chances
> (`owner-rulings.md`). Someone who comes to look at a picture should not come in through the plant room, and someone
> mending the server should find things where Sonarr and Radarr put them, which is the ruling of 2026-09-30 (*"More
> important to be familiar than to have our own thing"*) kept for the half it fits.
>
> **What it replaced.** From 2026-09-30 the whole surface was laid out like the *arr apps, with the library as home;
> before that (2026-08-11) it was three flat places with no drawer. Two rulings give way with it: *no new top-level
> section* (ruling 9 of `ia-proposal.md`) and *home is the library* (ruling 1). *(The builder's reading of the mandate,
> kept by the owner on 2026-12-28: `owner-rulings.md`.)*
>
> **Enforcement:** the Critic judges placement and naming, because neither can be
> found with a grep. The browser suite holds the shape of both halves (the four
> places and their pages, the sidebar's sections, and the home page), and
> `tests/preferences/test_screen_tables.py` holds § The *arr layout to the route table.
>
> **Status:** steady-state. `build-plan-art-first.md` Chunk 05 moved every page.
>
> **Retroactivity:** migrate, completed with the amendment; no page is left in the old frame.
>
> **Ruled departure, 2026-10-01: Add New is dissolved.** Every *arr app has an
> Add New page, so the norm would keep one. The owner ruled it away
> (`ia-proposal.md` ruling 3): acquiring becomes a *Get* action on any selection,
> and the conversation becomes *Ask*, now a page of Discover. Behind Manage the *arr
> names stand where an *arr page exists (Queue, History, Wanted).
>
> **Ruling 2026-10-05 (the owner, at the Norm Health sweep): Wanted becomes a
> top-level section.** Ruling 9 placed it under Activity, which the paragraph
> above described as keeping the norm. It did not: Sonarr, Radarr and Lidarr all
> give Wanted its own section, and this statement names Wanted as the precedent
> for one. The owner chose the precedent over ruling 9 for this page. Activity
> keeps Queue and History. Built by `build-plan-norm-sweep-2026-10.md`, which
> brought the tables below to match.

<!-- Ratified by the owner 2026-10-07. Enforcement row in project-preferences.md. -->

**Navigation is a link; an act is a button.** Anything that takes the curator
to another screen or address is an `<a href="#…">`, so it opens in a new tab,
copies as an address, previews in the status bar, and is announced as a link.
A `<button>` does something here: accept, hang, get, archive, sort, open a menu.
A control is never both.

> **Why:** the first UX walkthrough (`ux-review-2026-10.md`, finding 4) found
> every work, artist, topic, run and review opened by a button calling the
> router, while the sidebar and one Walls link were real links. Nothing had
> chosen buttons: the router answers a plain `#…` link already. The cost was
> four lenses' worth of findings: no new tab or copyable address, links that
> look like tags and buttons that look like links, and a screen reader that
> announces "Open … in Artworks" (moves you) and "Accept" (spends) the same way.
> Each screen's button was a locally reasonable choice, which is the shape a
> norm exists for.
>
> **How a link is built:** `link()` in `core/router.js` — an `href` from the
> same `formatRoute` the router writes, and a plain click still routed through
> `go`, which remembers where the page it leaves was scrolled and which link left
> it, so Back returns there with that link focused, where in the window it was,
> and keeps it there while the rest of the page comes in, until the person does
> anything (`core/returning.js`, for every page, since 2026-12-24). A click with a
> modifier is the browser's (a new tab). Arriving at a screen scrolls to its top and focuses
> the view without scrolling it; a change of state on the same screen (a sort, a
> filter) keeps the place.
>
> **What stays a button, and why it is not navigation:** an act that lands
> somewhere afterwards (Ask's *Get* opens the Get it started); a
> filter, View, Sort or Theme toggle on the page showing, which changes that
> page's state rather than which page it is (`goWithParams`). **And one recorded
> exception:** the search's suggestions are `role="option"` rows of a
> combobox, chosen with the arrow keys and Enter, which ARIA does not allow to
> be links; *All results for "…"* among them opens the results page, whose
> address is a link everywhere else. *(Builder's decision, 2026-10-07 —
> challenge it if the combobox is ever replaced.)*
>
> **Enforcement:** `arrt/tests/unit/test_navigation_is_a_link.py` reads every
> client module and fails on `go(` bound straight to a click or a row's `open`
> handler — the shape every list was built from — naming the file and line. It
> is a pattern over the source, so a navigation reached some other way (a handler
> that calls a helper that calls `go`) passes it; the Critic covers that. The
> browser suite holds the behaviour: `arrt/tests/browser/test_navigation.py`.
>
> **Status:** steady-state. #273 migrated every site (`build-plan-walls-work-and-trust.md`
> Chunk 01).
>
> **Retroactivity:** migrate, completed: no in-content `go(` call is bound to a
> click.

**A working prototype of everything below is committed beside this file:**
`prototypes/curation-ia-prototype.html` — one self-contained page, no build step,
opened directly in a browser. It carries a synthetic 2,000-work corpus because
every scale claim here is unfalsifiable against the real 41. It is a **design
deliverable, not a component**: it shares the product's tokens deliberately, but
nothing in `arrt/` imports from it and it ships to no one.

> **What the prototype does not demonstrate, so it is not mistaken for complete.**
> It has no archived works, so the **Restore** half of the archive rule below has
> nothing to render — the two Archive controls are there and their undo is not.
> *(The controls read "Remove" and were styled `danger` until 2026-08-11. Both were
> wrong for the same reason and the second was the sharper one: styling a cheap,
> reversible act as destructive produces exactly the hesitation the rule exists to
> prevent. A correction that reached this artifact and not the page it points at is
> this repo's most-recurred learning arriving one file away from where it was
> being applied.)*

## The problem this artifact was written to fix

The built surface has five equal tabs — Works, Discovery, Themes, On the wall,
Health. Those are **the pipeline's internal stages**, in pipeline order. They were
each correct as the chunk that produced them, and the sum is an interface organised
around how the software works rather than around what a curator does.

Three symptoms, each traceable to that:

- **Themes are a separate destination from the works they select from.** A
  curator organising work sees the Library in one tab and the organisation of it
  in another, and must hold the mapping in their head.
- **Health is a peer of the art.** An appliance-status panel sits at the same rank
  as the Library, in a product whose stated identity is "museum, not gadget".
- **The wall is fourth.** The thing the entire product exists to produce is the
  fourth item in the navigation, behind three tabs about producing it.

## Labels

*(The owner, 2026-10-07, #267: "there's a pervasive pattern of 'The works' or
'the sources' labeling that feels affected. Why not just Works, Sources, etc.")*

**A label is a bare noun or a bare verb**: *Works*, *Sources*, *Backup*, *Get*,
*Review*, *Cancel*. That covers every place a word names a thing or an act
rather than saying something about it — navigation, headings, column headers,
buttons, field labels, a contextual screen's way back (*← Get*, *← Review*),
panel titles handed through a helper, and captions. A label may say what it
acts on when the screen does not (*Get again*, *Allow on walls again*), and
never opens with an article. **Sentences stay sentences**: notes, empty states,
announcements and failures are written as prose, and "The themes could not be
read" is a sentence, not a label.

Guarded by `tests/preferences/test_labels_are_bare.py`, which reads every string
literal in the client and the text of `index.html` — whatever form the label
takes — and refuses one of five words or fewer that opens with "The ".

## Vocabulary

*(Ruling 4 of 2026-10-07, `ia-proposal.md` § Rulings; #291 and #283.)*

- **Every spending request is a Get**, wherever it started: from words in Ask,
  again for works a Get found no scan of (*Get again*), or for works the curator
  chose. Its page is `#get/<id>`; `#run/<id>` is an alias (`core/route.js`
  `FRAGMENT_ALIASES`), so old links and bookmarks still open it. The server's
  records and the MCP tool still say *run* (`RunKind`, `art_discovery`'s
  `start`, `status`, `list_runs`, `resolve_images`): tool and action names are a
  frozen contract with the agents already calling them, and the MCP surface has
  no action aliases, so `art_discovery`'s summary tells an agent to call a run a
  Get when it speaks to the curator, and the names stay.
- **"Search" means only the free search**: the masthead's box and its results
  page. The model's own web lookups while choosing works are *web lookups*.
- **"Run" is not a curator-facing word**, nor *re-search*, *phase 1*,
  *manifest build* or *directive*. A work comes back "into the rotation of every
  wall hanging a theme that holds it", which it does by itself *(since 2026-10-10;
  until then it came back "the next time a theme holding it is hung", and
  re-hanging was how to make that happen sooner)*.
- **The words for walls** *(rulings 2, 4, 5 and 7 of 2026-10-27, `ia-proposal.md`
  § Rulings (2026-10-27))*. A **wall** is a place that shows art. A **Player**
  is the device at a wall, never a *client* on a screen a person reads; its
  outputs are a **screen** (*HDMI 1*, not `hdmi-a-1`) and a **label panel**. A
  wall **hangs** a theme (*Hanging*, not *Drawing from*). **Skip** moves a wall on;
  **Remove…** takes a work out of a wall's rotation (it was *Not this one again*).
  **Forget…** drops a record the household made of something outside it, as a
  Player and a Watch are: *Players*' and *Watches*' *Remove…* read *Forget…* since
  audit wave 2b, chunk 41 (audit-5 F14), so *Remove* is left to a thing taken out
  of a set (a work out of a theme or off a wall) and *Delete…* to a wall or a
  theme with its dependents. A Player is forgotten, not removed: its dialog, its
  confirmation and its outcome say "Forget Hall Pi" and "Hall Pi is forgotten".
  A **scene** is works hung on walls together for a while. A search that reads
  only held works says so: *Search your collection*. These land page by page with
  the three plans that ruling names; until each lands, the page it changes keeps
  its old words. The server's records, routes and MCP tools keep `client` and
  `not-again` (`POST /api/walls/{id}/not-again`, `art_display(action='not_again')`), as
  `run` did above: they are a contract with what already calls them. *(Since audit
  wave 2b, 2026-11-20, chunks 45 and 39: the MCP action is on `art_display`, not
  `art_theme`, and takes no `scope`: it keeps a work off every wall, writing
  `work.excluded`, and the work stays in its theme. HTTP's route keeps its `scope`:
  `every_wall` does the same, and `theme` takes the work out of the theme hanging on
  that wall, writing `work.left_theme` on each wall the theme hangs on. On MCP that
  removal is `art_theme(action='remove')`, which writes the same `work.left_theme`
  lines, as removing a work on the Theme page does: `data-model.md` § HistoryEvent.)*
- **The words for a work's images** *(2026-11-19, `build-plan-audit-wave-1.md`;
  confirmed by the owner the same day, ruling 6 of 2026-11-19 in
  `owner-rulings.md`)*. The image acquired of a work, the Original in the records,
  is its **picture** (*Picture* on the Work page, *No picture* where there is
  none). The copy made from it that each wall's Player is sent, the presentation
  master in the records, is its **copy for the walls**, the household's word.
  Neither is a *master* on a screen a person reads: the one word meant both.
  *Picture* follows the pages that already said it. The records, routes and MCP
  action names keep `master`, as `run` and `client` do above.
- **A theme, never a playlist** *(ruling 1 of 2026-11-19)*. A person reads *theme*:
  on a screen, in a dialog, in a message, in an agent's description. *Playlist*
  is the name of one field the contract keeps until its next breaking version
  (`playlist` in the manifest, `player-contract.md`), and of `re-architecture.md`'s
  target, where Programming owns what it calls a smart playlist; a theme with a
  rule would be a *smart theme* on a page. The field, its code names and the
  records keep their spellings.
- **Your collection, the Library and Works** *(ruling 2 of 2026-11-19, amended 2026-12-23 and
  2026-12-24 by `build-plan-art-first.md`, kept by the owner on 2026-12-28)*. What the household holds
  is **your collection** in every sentence at the front of the house: *In your collection*,
  *Already in your collection*, *It stays in your collection*. That goes for whatever a page of
  the front can open, a Get and a Review among them, and for the search. It read *your library*
  until 2026-12-24, beside a door labelled *Collection*, so one thing had two names a line apart;
  ruling 4 of 2026-11-25, which left those strings as they were, was asked of their capital and
  not of the word. Behind *Manage*, in the records, and to an agent the same holdings are **the
  Library**. The place that shows it is **Collection**, and its first page is **Works**
  (*Artworks* until 2026-12-23; its address was always `#collection`). A museum's holdings are
  *its* collection, never *the* Collection, and *catalogue* still names only the store (the
  catalogue file) and the MCP tool `art_catalogue`.
- **New arrivals** is what came and has not been looked at yet *(2026-12-23; *To review* until
  then, and still `#to_review`)*. One of them is still *reviewed*: the page changed its name, the
  act did not.
- **Manage** is the way to the machinery, and never a page's name.
- **Commentary** *(backlog wave 2, 2026-12-22, #126)*: a work's own line on its
  wall label, written by the curator in the Work page's *Edit…*. The data-model
  and API term, kept on the screen, with a help line saying what it is for. It
  is not the **description**, the holding institution's paragraph, which stays
  as the source gave it.
- **One date formatter**, `core/dates.js`: a readable date and how long ago
  ("5 Oct 2026, 14:46 (3 days ago)"). The instant itself goes only in a
  `<time datetime>` or inside a *Details* disclosure; `tests/browser/
  test_no_machine_dates.py` fails on one shown anywhere else.
- **Costs to the cent** (`core/spend.js` `dollars`): "$0.04", and "under $0.01"
  for a cost above nothing that would round to it.
- **Museums by their names**, never by plugin id (`core/providers.js`): "Art
  Institute of Chicago", not `artic`. Server states and reasons are words too
  (a Get's state, why a work is not on a wall, a plugin's state), each map held
  to its enum by `tests/unit/test_client_vocabulary.py`.

## Screen Inventory

Priority is **core** (on a stated core flow) or **supporting**.

**The debug view** *(2026-10-11, ruling 1 of `ia-proposal.md` § Rulings (2026-10-11), #355)*: a page opened with `?debug` in its own query (`/?debug#work/<id>`) keeps it across every in-app link, and only then shows engineering detail. On Work, under *Where it came from*, which then stands open, the picture's file and content hash, *What has been rendered* and *Mat colour*; on Status, each panel's *Details* (each wall's display state and *Last error* stay outside it, in words; a label panel is under *Players*, and the superseded *Television* and *Label panel* rows went in wave 2b, chunk 31); on Sources, each plugin's id, package and interface; on a Get, how the model read the request. The rows below describe a page with the flag; without it, those parts are absent.

| Screen | Purpose | Entry points | Priority |
|---|---|---|---|
| **Today** *(new 2026-12-23)* | The home page: one picture, large, on its own mat's room, with its label, the date and why it is today's, or which wall it is on now and since when, *Look closely* (the viewer) and *More about it*. Then, each only where there is something true in it, in one order every day: a few works that share something, on a centre line, with *Hang these together* and *Walk through*; a part of a picture to recognise, with *Show me the whole*; the museums' finds, each with a *Keep* (while a collection is too small to lead to eight a day, eight well known pictures go on being offered, with up to four that follow from what is kept first: keeping the first picture takes none of the others away *(second walk, 2026-12-24)*); an anniversary; works not seen for a while; and one line saying how many new arrivals wait. **With no work here yet it is pictures before words** *(second walk, 2026-12-24)*: under one sentence saying what Arrt is, the server's well known pictures, the first row of them whole on the first screen of a desk and of a phone, each at its own shape before it loads and none cut, with its *Keep*. The server chooses them by the household's date (`GET /api/today`, `GET /api/today/finds`) *(`build-plan-art-first.md` Chunk 06)* | Launch; the masthead; the product's name | core |
| **Wander** *(2026-12-24, `build-plan-art-first.md`)* | Discover's first page: from a picture to a picture without typing. One picture large in its own room with its label, and under it five doors, each a picture with why it is there (`core/reasons.js`): the same hand, the same years, the same movement or subject, the same colours, and always one that is something else entirely. The library's doors stand at once and Wikidata's take the places left for them, moving none that is up; what has been met on this walk gives way to what has not. Choosing a door makes that picture the centre and changes the address (`#discover?at=<id>`, the library's id or Wikidata's), so Back walks back to the same doors and a step can be shared. The one act is *Hang…* on a work of theirs and *Keep* on any other. *Keep* says how an earlier one went, after a reload and on a later visit, as the work's own page does and for one question a picture; once the work is theirs *Hang…* takes its place, and the picture, its doors and the walk stay as they are *(second-walk Chunk 01)*. **Your walk** runs along the foot, each step a way back, kept for the session and across a reload; *Make a theme of it* puts the held works in a new theme and Keeps the rest into it, and *Clear* forgets it. A bare `#discover` starts on one of today's finds or one of theirs, another each time, and *Start somewhere else* does so again. Under the room, one line opens Ask with its words filled in and never sent, and *Ways in* shows a dozen movements, centuries, subjects and artists each by a picture. **No picture stands on the page twice** *(second walk, 2026-12-24)*: not in two ways, nor in a way and in the room over them. A way whose own are all up is shown by another of the same (an artist's other works here, a topic's in Wikidata), one with none left has its name, set large, where its picture would be, and a step that brings a way's picture into the room gives that way another. Topics, where a library is told off topic by topic, shows one twice rather than a page of names. Opening it and walking spend nothing | Discover; *Wander from here* on a Topic's page; its own address | core |
| **Walls** | Each wall drawn as it is in the room *(2026-12-24, art-first Chunk 10; `experience-vision.md` § Walls)*, one after another, under one quiet line: with several walls, how many there are, how many are showing art and their names, each going to its wall; *Add wall…* and *Scene…*. **The drawing** is plaster with light falling on it, a frame of the shape of the screen its Player reports (a portrait one drawn portrait) holding the work inside the mat that Player draws (`core/wallpicture.js`, laid out by `core/mat.js`, which the contract's vectors hold), its label beside it, on a card where a label panel captions the wall and as plain words where none does, a skirting and the floor; it fits the first screenful with the wall's name under it, at 1440 by 900 and at 390 by 844. In its dark hours the room is in low light; a screen that is off shows the work it showed last, dimmed; **a wall no Player shows yet is drawn as it would hang** *(second walk, 2026-12-24)*: the work its schedule has up now (`scheduled`; in its dark hours the one it opens on, dimmed, with when), in the frame and mat the hanging sheet showed, and beside the frame (on a phone, under its label) that none shows it yet and the step to take; so is a wall whose Player is still being set up; a wall with nothing hung and nothing up, or with no work that can go up, is an outline where the screen would hang, holding "Nothing is hanging here" with *Hang something*, or the step. **Under it, in the wall's own voice**: its name and its screen's state as a badge, in the contract's words (`vocabulary.json` `display_states`, quoted by `core/states.js`: *Showing*, *Screen off*, *In use*, *No screen*, *No Player yet*, *Not reporting*, *Not known*, or *Scene* while one shows there; *No Player yet*, a setup step, is drawn without a fault's colour); one sentence naming what hangs and how it plays ("Hanging *Hard edges*, a new work every 3 minutes, in the theme's order."), the theme's name the way to its page; *Hang something else*, *Skip* and *Remove…* (its dialog asks from this theme or from every wall); and the next three from its schedule, small, each with its time (`upcoming`; a work that would follow itself is not said, so one hung alone has none). With the screen off and nothing logged, the work drawn is the next one (rulings 3 of 2026-10-11 and 6 of 2026-10-27). ***Hang something else* is one act** (`core/hangsheet.js`): a sheet of pictures, the themes by their covers and single works from a search of the collection, where pressing one hangs it here; the page then says so, says when the room will show it, and offers what was there back (*Put {theme} back*), or *Take it down* where nothing was. Each single work in the sheet is drawn in this wall's frame at the size it would be, and says when it would be small there; a theme somebody has arranged, hung on a wall that shuffles, says "You put {theme} in an order, and {wall} plays it shuffled." with *Play in order*, which sets that wall *(art-first Chunk 15; whether a wall shuffles stays the wall's, ruling 2 of 2026-10-11)*. Its last line: *History* (a link), *Choose works* (a link: Works opens selecting for this wall, `#collection?hang_on=<id>`, and its *Hang on {wall}…* hangs the works chosen there without asking which wall, then returns here at the wall; the owner's ruling of 2026-11-20, wave 2b chunk 57), *Edit…* and, only when there are any, *{n} works can't be shown here…*, which opens the list with why. Which Player shows the wall is on the page only when it is a step to take (*No Player shows this wall yet.*, a muted line with *Choose its Player…*, or while no Player has been added the way to Settings › Players, where one is) or a problem (a display two clients report). **A wall holds at most one notice, chosen by state** *(audit-6 6; wave 2b, chunk 31)*: a display two Players claim, then a read that did not arrive, then a Player that cannot read the feed, then a Player that has not reported (carrying "… so the wall is dark." inside it when that holds too), then an empty theme, then a theme none of whose works reach the wall, then dark hours the server does not apply because no time zone is set, in its sentence; the next is said once the first is mended. While its feed has it dark by its dark hours, the drawing says so beside the frame, not as a notice: "Dark by schedule until {time}", the time in the household's zone *(2026-12-22, #425)*. A wall has at most one filled act. Its settings are its *Edit…* dialog (Chunk 04): *Name* (*Rename*), *Where it shows* (Player and screen pickers, a screen named as *HDMI 1*, never its port; *Show it there*, which stays disabled, with its reason beside it, until the chosen Player has reported a screen: the Player has no token yet, has not reported, reported unreadably, or reported no screen, and the section asks again every few seconds while the dialog is open, so the act enables itself once the Player reports; None takes it off its Player), *Label panel* (*the label panel on {Player}*, its port only where that Player has several; each with *Stop captioning*; *Caption it*, offering only panels that caption no wall), and its rotation, shapes and mat, and its *Dark hours* (*Dark from* and *Lit again at*, both empty for lit all day, with the zone they are read in, the server's reason when they are not applied, and for a wall a Frame shows that the Frame keeps its last picture up through them; 2026-12-22, #425), which leave the dialog open and the page catching up when it closes. Each section is its own quiet act, because each writes its own route and the server may refuse one or keep one with a notice to read where it was made, and the dialog has **one filled act**, *Show it there*, the one setting without which a wall shows nothing anywhere (it is disabled, and looks it, while its Player has reported no screen); a line above *Close* names any section edited and not yet set ("Not set yet: Name. Close leaves it as it was."); then *Delete…*, last, asked with the dialog closed (*Delete {wall}?*, naming the theme it hangs, which stays, the Player that stops showing it, its label panels, and that its history stays) *(2026-10-30, `build-plan-delete-a-wall.md`, #391)*. The dialog reads the wall and its Players when pressed, never from the page's last paint *(2026-10-30, #400)*. *Add wall…* in the toolbar asks a name; the new wall's Player is set in its *Edit…* and what hangs there with *Hang something*. The **Scene** is assembled in the *Scene…* dialog: a work per wall from a search of your library (*Search your collection*), staged as picked ("Preparing the walls"), *Apply* with a preview length (5, 20 or 60 minutes) or *Hold*, asked first naming each wall and its work; a live one is above the walls, "Scene until {time}" or "Scene, held until released", each wall's work with its picture and whether it has reached it, and *Release*. *(2026-10-27 to 2026-12-24 each wall was a card, and *Hanging* a list of themes whose choice asked first.)* | The masthead; after activating a theme; any mention of a wall elsewhere (Work, Theme, History, Players, Status), at that wall (`#walls?wall=<id>`) | core (flow 6) |
| **Works** | Everything acquired, seen five ways (§ Information Hierarchy, "Five ways of seeing Works"). Find, sort, narrow, organise into themes, archive, walk through. The first page of Collection. *(Artworks until 2026-12-23.)* | Collection; the Search results page's *Open in Collection* (Enter opened it directly until 2026-10-06); from a theme; after a run's accepted works land; a theme's *Add works*, selecting for that theme (`?add_to=<theme id>`) *(2026-12-24)*; a wall's *Choose works* on Walls, selecting for that wall (`?hang_on=<wall id>`) *(2026-11-20, wave 2b chunk 57)* | core (flows 3, 5) |
| **Work** | One work: mostly its picture, then what it is, how big it is, what it is to you, and what else is like it. **Since 2026-12-24** (`build-plan-art-first.md` Chunk 08; `experience-vision.md`) it opens on **the room**: the way back, the picture as large as the window allows on the work's own mat, which is the whole room's colour, and its label beside it (who, their life, the title as the page's heading, when, what of, how big, and the line written for its label or the opening of the museum's account; a fact nobody knows leaves no trace). Under the label: *Hang…*, the filled act, which opens the walls (§ Flow 6; it hangs alone until something else is hung there), *Look closely*, which opens the viewer as pressing the picture does, *Add to theme…* (*New theme…* included, offering only themes without it), and *More*, holding *Edit…*, *Change the mat…*, *Look for a better scan*, *Match on Wikidata…* and *Archive…*. ***Look for a better scan*** *(2026-12-29, `upgrades.md` § What is built)* opens a part under the room, *A better scan*, absent until somebody looks or an earlier picture is kept: how the search stands in a sentence, each bigger scan with its size and whose it is, *Take this one* for a museum's own of the same picture and *Compare with yours…* alone for any other, whose comparison holds *Take the bigger one*, what became of one taken, and *Go back to it* for the picture held before. In the viewer ← and → go through the list the work was opened from; a page opened by its address shows the one work. An archived work's filled act is *Restore*, and it has no *Hang…*. A work with no picture has *Hang…* disabled, with "No picture yet, so there is nothing to show on a wall." under it, and in the picture's place a sentence saying what is happening to it and roughly when. A work kept off every wall says so in one line with *Allow on walls again*, and *Hang…* is away while it is. ***Change the mat…*** opens the choices in the room, under the picture: the ready mats, *From the picture* when it would change the mat, and *Ask for three…*, the one paid choice, with its cost tier (*Cost: $*, the tier of `MAT_CANDIDATES_ESTIMATE_USD`), whose three colours join the others with the model's reason and, for one darker than the mat floor, that it was lifted to it. Choosing turns the room at once; *Use this mat* records it, and *Keep the current mat*, *Close* and Escape turn it back. *Edit…* holds the work's one setting, *Commentary*, counted against the server's 280 characters. Below the room, each left out when there is nothing to say: **About it**, the description whole, its emphasis shown, with a link to whoever wrote it and its licence (`description_credit`); the household's own commentary apart from it, under *Your words for its label*; and what it is filed under, each value opening its artist, its topic, or Works holding yours that share it. **How big it is**, the work drawn to scale beside a visitor 1.7 m tall, with its size in words in the units the wall labels use (`label_units`); one side known is said and not drawn, and neither leaves the section out. **With you**: when it came, how many times it has hung, where and when last, claiming nothing from before the walls were counted (`GET /api/works/{id}/life`); the walls it hangs on and the themes that hold it (a selection said as its wall, one hanging nowhere not said); *What has happened to it*, its own History (`#history?artwork_id=`); and **your note**, which saves itself when the typing rests or the field is left and says so, keeps in the browser every word a failed save did not land, lays a note written on another screen meanwhile under this one and waits for *Keep both*, *Keep mine* or *Keep the other* *(2026-12-24, Chunk 14)*, and says nobody but this page shows it (`security-model.md` § The private note). Then **Like it, in your collection** (`…/related`) and **Elsewhere** (`…/beyond`): works not yours that this one leads to, each with why and *Keep*, its place held while it is asked and added to while the answer is unfinished. Last, closed, **Where it came from**: the Get that brought it, its Wikidata item, its picture's pixels, size and fit, and *Where it can be obtained*. There is no Rights fact. At `#work/Q…`, a work Wikidata knows that the library does not hold: the same room and label, *Not in your collection* over them (and that it is on the Wanted list when it is), with *Keep* the filled act, followed to its end (below); its facts, holder and number there; how big it is; *What is like it*; the rest of its artist's work; and, as the slower way, *Get this work* into a chosen theme beside what the image sources hold. The library's own page replaces it, in place, when the library holds it. **A Keep ends on the wall** *(art-first Chunk 15; `core/following.js`, `core/offer.js`)*, wherever it was pressed: it is asked after soon and then less often, and the place says which end it came to. "It's yours.", and under it the picture matted on the wall of the house that suits it best, drawn as Walls draws it, with what hangs there now, *Hang it* and a quieter way to another wall; or "It waits in New arrivals.", with why and the way there; or that no copy was found, with *Try again* and *Add to Wanted*. **What it says is what is so** *(second-walk Chunk 01)*: the best copy that shows the picture being a small one is said with its size, whatever museum could not be asked, with *Keep it anyway*, which takes that copy, and *Add to Wanted*; museums that could not be asked are named, and another try is spoken of only with the time the server has given for it, when the page follows what comes of it. The button reads *Keeping* under the finger and is as it was, with the reason beside it, where the server refuses; a sentence is put in the live region once. The offer is made once, takes no focus and covers nothing: under the facts on a work's page, under the whole row in a wall of pictures, a newer one taking the place of an older. With no wall that has a screen there is only "It's yours." and the way to the work. Here the page becomes the held work's page with the picture where it was, waiting while somebody reads further down. Leaving loses nothing: the Keep is followed from page to page, and a page opened later asks the server which Get is looking (`asked`). **It shows what the image sources hold now, before any Get** (`build-plan-look-before-get.md`, 2026-10-06): *Where a copy might be found* says how it stands in one sentence ("Found at 3 of 11 museums. Still asking 4."; and when done, how many could not be asked), *See what each one said* opening a row per source, and shows the finds best first, each enlargeable, the page polling every two seconds while any source is still being asked; Wikidata's picture stays in the room when there is one, and otherwise the first find takes the room and keeps it. The line under *Get this work* reads "These are what the sources hold now; getting the work records them and spends nothing.", and Wikidata's picture, when there is one, is said to be Wikidata's. *(Until 2026-12-24 the page opened as a list page does, with a title, a line of facts holding the mat, a toolbar and a boxed strip beside the picture, drawn inside its mat by the rule a Player draws by: ruling 8 of 2026-10-27, amended by `build-plan-art-first.md`.)* | A picture anywhere: in Works, on a wall, among an artist's or a topic's works, in what another work leads to; a row in Review | core (flows 4, 5) |
| **Search results** | What a few words find, for somebody who half remembers a picture, in one world (ruling 2). **The work the words name comes first and large**, in a room of its own (its title, its title and its maker's name, or the start of a famous one, as *the great wave* is; which one, the server says: `named`, `library/naming.py`), before a parody that only holds them. **Then one wall, never cropped**: theirs first, then the world's, the best known first, each with its artist, its year and *Keep*, theirs saying *In your collection*; a picture that may be of something else says so. A work of theirs is found by what it is as well as by name (`GET /api/search`): where its artist is from, its movements, subjects, colours, medium, decade and century; it says what matched, and one whose description alone holds the words hangs last. **What nobody has a picture of follows as words.** When the words are an artist's or a topic's name and no work's, the way to their page is the first line (one artist found by that name, or of several the one who made half of what was found); the other artists and topics found are at the foot. No group is headed and no work carries a badge. One line under the name says how many are theirs ("2 in your collection, then the best known elsewhere."), or what is being waited for. *Select* is on the toolbar, the one model every list shares: works of theirs to hang, add to a theme or archive, others to get. *(Built 2026-10-01, `build-plan-one-world-search.md` Chunk 04; from 2026-10-06 to 2026-12-24 rows under* Held *and* Not held *headings with a mark on each, the owner's grouping, replaced by the wall in `build-plan-second-walk.md` Chunk 03: a person looking for a picture was shown a list.)* | Enter in the search box; the dropdown's last row, *All results for "…"*; its own address (`#search?q=`; a `view=` left in an old one is ignored) | core (S2, S3) |
| **Ask** | *(Direction changed 2026-10-08, the owner: one conversation with an agent that searches as it talks, replacing the box, the two acts and the separate Conversation screen — `build-plan-ask-agent.md`.)* Asking for something in words. **On top since 2026-10-08 (Chunk 03), the thread with Ask's agent**: each thing the curator said, then the reply as it is written — a line for each thing the agent looked at, ✓ when it answered, its words with any Markdown as words and links and the Wikidata items it cites dropped, then a card for each work, artist or topic it named that a tool returned (a work with its mark and *Get this work*, which gets it into the default theme with no *Add to* and no tier beside it *(the owner, 2026-10-09)* and says where it went, as any Get does; an artist or topic with its reactions, three until 2026-10-09 and two since) **— since 2026-10-09 each card is a poster, as Collection › Artists draws an artist** *(the owner, 2026-10-09: "there should always be one thumbnail to give some idea of the work or the artist's style")*: a picture filling the card's width, then the name and one line under it. A work is pictured by its own picture; an artist by one of their works (a held artist as Collection › Artists pictures them, anyone else by their most renowned work Wikidata has a picture of); a topic by the first of its representative works with a picture. The card draws at once and its picture fills in as it arrives, from the routes the Artist and Topic pages already use (three asked at a time), so a reply never waits on Wikidata; with none found it says *No picture*, and with none to be had because Wikidata or the picture could not be reached, *Picture unavailable*. An artist or topic carries two quiet reactions, *more like this* and *not this*; *tell me more* is on the Artist page (added there the same day, so an artist with no judgment yet can still be given it) and Taste's rows. A held artist or work is marked ● *In your collection*; one not held carries no line. What the reply cost is said under the cards ("This reply cost under $0.01."); a reply stopped at the step limit says so in its place. With nothing said yet the page opens on up to four things to say, made of the artists and movements they hold and what they have said they like (`core/moods.js`; 2026-12-24), each filling the box and sending nothing. Under the thread, *What are you looking for?*, the filled act *Ask* (both disabled, with their reason, on a server with no key), with "Searches as it answers; each reply says what it cost" under it, and the quiet *Start over*. *Ask about "…"* fills this box and sends nothing. Opening the page writes nothing: a thread is opened by the first thing said, held in memory, and forgotten when the server restarts. Nothing else is on the page: the direct intent box, its *Get* with roughly what it costs under it, *Talk it through first* and the stored conversations below the thread were retired on 2026-10-09 (Chunk 04). No link to Taste, which is under Settings *(owner, 2026-10-08)*. *(Discover until 2026-09-30, when it also listed every run; Add New until 2026-10-02, when ruling 3 made acquiring a Get action and this page Ask, at the same address `#discover`.)* | Discover; *Ask about "…"* in the search box and on an empty results page; an empty Works, Artists, Queue and Taste | core (flows 1, 2) |
| **New arrivals** | What Arrt found and is unsure of, whichever Get it came with, the newest Get's first: one picture at a time, large, with one line saying why it is here, its date and medium where they are known, what is in doubt in plain words (a work already held among them, with the way to it), and *Keep*, *Pass* and *Look closely*; its scans side by side when there are several (those that show the whole picture first, and one that seems a detail or another picture saying so, *2026-12-24, Chunk 15*), and one on another in the same place (`core/comparing.js`). *All together* (`?view=all`) hangs them all, to select several and keep or pass on them at once. The line saying why leads to its Get, where everything a review card does still is. Nothing says how many wait, on its link or on the page: Today says what has arrived, once *(2026-12-24, Chunk 13; a muted count stood on the link before)*. *(2026-12-24, `build-plan-art-first.md` Chunk 12; a table of Gets, each opening Review, from 2026-10-02 until then.)* | Collection | core (flow 3) |
| **Queue** *(new)* | The Gets that have not ended: working, or stored stopped at the approval gate before it was removed (2026-10-07, #290). Beneath them, **Fetching images**: every accepted work still owed its image or its preparation *(the owner's decision on #167, 2026-10-02, `build-plan-after-review.md` Chunk 02)*, in two lists. **Failed**: the works that failed or were given up on, one row per cause (the last try's reason, naming no work) with its count and a *Retry* that says how many it retries (*Retry 3*, or *Retry* for one) and retries the whole group in one request *(2026-10-08; it read "Retry all", which over one cause of several promised more than it did)*; *Show the works* opens a group at its own address (`#queue?cause=…`) into its works, each named by its title as a link to the work, where its own Retry is (a row carries no button, `design-direction.md` § How a page reads), and a *Retry* over more than five works asks first, naming the count *(2026-11-19)*; the section's count is said once, under *Fetching images*, and the *Retry* is the page's one filled act when there is one group, none when there are several. **In line**: the works queued, fetching or paused, in the order the queue will try them. Both page from the server at its default page size; a pause is said above them with its remedy *(2026-10-08, #281, `build-plan-lists-settings-and-scale.md` Chunk 08)*. Not counted on its link: a fetch needs time, not the curator. | The sidebar, under Activity | core (flow 2) |
| **History** *(new)* | The event log, newest first: Gets started and ended, verdicts, archives, restores, hangs, *Not this one again*, and a scene applied and ended on each wall (released, replaced, or its time run out; from 2026-10-26), each with how long ago; filtered by kind, or to one wall (`#history?wall=<id>`, from its Walls card). Recorded from 2026-10-07 on *(Chunk 03, ruling 6 of 2026-10-07)*. | The sidebar, under Activity; a wall's *History* on Walls | supporting |
| **Wanted** *(new 2026-10-02)* | Every work the curator wants and holds no acceptable scan of — wanted on a no-scan card, or by turning down the scan on offer — each pictured by the scan its card shows, enlargeable and badged (usually below the floor; words where no scan stands, *added 2026-10-06*, `build-plan-wanted-pictures.md`), saying why it is wanted (scans turned down, found only too small, or none found), with its Wikidata item or none, the Get it came from, *Get again* (its tier, *Free*, beside it) and *Forget*, which waits five seconds with *Undo* as a review verdict does; *Get all again* above. Get again on a work with no item first offers Wikidata's matches to pick from (`build-plan-after-review.md` Chunks 04-05; the owner's ruling on #168). Empty, it names the two controls that put a work here: *Want* on a review card for a work a Get found no scan of, and *Turn it down* on the scan a card offers *(2026-10-07, #292)*. | The sidebar's Wanted section, always (ruling 5 of 2026-10-07); a review card's *Want*; turning down a scan on offer | core (flow 3) |
| **Get** | One Get while it works and after it stops, at `#get/<id>` (`#run/<id>`, its address until 2026-10-07, is an alias): what it proposed, what it found images for, *Approve the list* and *Decline it* only for a Get stored at the approval gate before asking became the approval (2026-10-07, #290), why it stopped (one halted at the cap: the server's "This month's budget is spent…"), and its works. A finished Get from words says three counts, *Asked for*, *Found with an image* and *Not matched*, in place of a paragraph; its works are listed under *Asked for (N)*, with why the run named each, then under *Also offered by <museum> (N)*, one section per museum that offered works on top, with no reason column; every row carries the picture found for it *(2026-10-08, `build-plan-get-and-review-clarity.md` chunk 02)*. Each work's title opens its page: the work it was accepted as, else the library's own copy (a row for one also says *In your collection*), else its Wikidata item; a proposed work with none of these stays text. A picture not kept reads *No picture kept*. *Review these works* shows while a card is left to judge; when only works found with no image are left it reads *Want or forget the N works it found no image for*; when every card is decided there is no link *(2026-10-11, #363)*. **A Get of chosen works is reviewed on its own page**: the review cards in place of the work table, and no *Review these works* *(the owner's ruling, 2026-10-02, `build-plan-topics-and-destinations.md` Chunk 07)*. *(Run until 2026-10-07, ruling 4.)* | Queue or History; Ask, as it starts; a Get's *Open the Get*; a Get's row in New arrivals; a *Get these again* on the review grid or Wanted; its own address | core (flow 2) |
| **Review** | Judging one Get's candidates: accept, reject, choose a scan, ask for a better one. One work to a row, the picture left and the facts and verdicts right (one column on a phone), the scan's pixels above the fold, *Scans* opening beneath as a table, one row a scan; clicking a picture enlarges it in place. The same cards are a Get of chosen works' page; `#review/<id>` still answers for one. A card whose work nothing the Get found names by its artist says *Not confirmed* (with why), and one there was nothing to check against *Unchecked*; a confirmed one carries no mark. The model's notes show their Markdown as words and links (`http(s)` only), never as brackets or markup. **A verdict waits five seconds with *Undo* and the seconds left before it is sent**, since the server cannot take an acceptance back; a card drawn again while its verdict waits shows the wait, not the verdict again; leaving the page sends it, and a failure then is said at the top of the page left for, naming the act and the work *(2026-10-07, #276; rewording notes into the product's voice waits for paid evals)*. **What can be judged by its picture leads; the rest folds** *(owner, 2026-10-08)*: cards still to judge come first, in the server's order (works with an image, then any still being looked up, a work no source confirms after the ones a source does). After them, one line, *N found no image*, folds the cards whose Get found none; it only opens, onto the same cards with their *Want* and *Forget*. Last, one line, *N decided*, folds the cards already accepted or rejected. Folding happens when the page is drawn, so a card decided now stays where it is until the next visit. This replaces the earlier stated reason for the order, "a possibly invented title is judged first", which the code had already stopped following: it sorts unconfirmed works after confirmed ones. | A finished Get from Ask or Get again, from its own page or New arrivals; the Get's own notification | core (flow 3) |
| **Artists** | The artists the library holds, by surname, as Lidarr's poster index — each a card pictured by their first accepted work that holds an image *(2026-10-08)*, or by the placeholder every work with no picture shares when none does *(2026-10-14, #358: the fallback to a work with no image asked for a thumbnail the server refuses)*, with life dates and how many works of theirs are in circulation — with a View menu to the table, kept in the address (`?view=table`), and how many artists in the page's line of facts above the toolbar *(under it until 2026-11-19, `build-plan-audit-wave-1.md`)* *(the owner's ruling on #173, 2026-10-02; the surname is the stored family name, else the last word once *the Elder* / *the Younger* / *Jr.* is set aside)*; and at its own address **one artist** *(since 2026-12-24, `build-plan-art-first.md` Chunk 08, a screen of its own, `screens/artist.js`)*: the page opens on a large picture of theirs in its own room, the one the index knows them by, with their name, nationality and life, a few words from Wikidata, *Walk through* (the viewer, over all of theirs that has a picture), and, quietly under them, *More like this*, *Not this* and *Tell me more*; with no picture of theirs it opens on the name. Then *In your collection*, how many works and every one of them in circulation, hung, with *Select*; a sentence when two of them are one work on Wikidata; *Their other work*, the best known of what Wikidata lists that is not here, as pictures with *Keep*, and under them, by name, the ones nobody may share a picture of, folded behind their count past twelve; any of it can be ticked to get (*Get N works…*, whose dialog holds *Add to*); and *Similar artists*, visual artists sharing a movement, by renown, as a picture where a work of theirs is here and by name otherwise, each with how many of their works have a picture. At the foot, *Where their work is*, and which Wikidata item this is with one quiet *Edit* *(the owner's ruling on #174, 2026-10-02)* that reveals the control to change it (looked up and shown before it is stored) and to say there is none (confirmed). At `#artist/Q…`, an artist Wikidata knows that the library does not hold: the same page from the registry alone, saying nothing of theirs is in the collection; the library's page replaces it, in place, when the library holds them. An artist with no item, and none said, is offered Wikidata's people of that name, those whose years agree first, each with *This is them*; at `#artist/Q…`, a library artist of the same name with no item is offered *Link them to this item*; and an artist Wikidata lists no works for is offered *Ask for their work*, which fills in Ask and starts nothing *(the owner's Franz Kline and Lucy Bull, 2026-10-06, `build-plan-artist-search-review-fixes.md`)*. *(Built 2026-10-01, ruling 4; the QID form, Similar artists and the control the same day, `build-plan-one-world-search.md`.)* | Collection; an artist's name on a work card, a table row or the Work page (either form); the search's Artists group; its own address | core (S2, S3, S11) |
| **Themes** | A theme is a show: a few pictures, a title and a reason to see them together *(2026-12-24, `build-plan-art-first.md` Chunk 09; before it, an index of cards and a page with a toolbar over a table, `build-plan-ui-pass-themes-players.md`)*. **The index** has the page's name, one line of facts (how many themes, and which is the default when one is) with *New theme…* beside it, then each theme as a poster: its title set large, its cover on that work's mat, and a line for how many works, whether kept works join it, and where it hangs, each wall a link. *New theme…* asks for a name, for pictures out of the collection, or for both; pictures with no name yet make *Untitled*, opened on its title. That no theme is the default is a quiet line after them. **One theme**, at its own address, opens as the way in to an exhibition does: the cover's room (`cover_work_id`, or the first work with a picture), the title very large, the words on the wall (its description, line breaks kept; with none, *Write a few words for the wall*), and *Walk through* (filled: the viewer, between a title card and a card to end on), *Hang on…* (with one wall and the theme not on it, the question at once; otherwise every wall, drawn with the theme's cover on it, ticked where it hangs, saying what hangs there now and how many of its works would be small there, asked once; after it, when each wall shows it, and *Play in order* where a wall shuffles a theme somebody arranged), *Arrange*, and behind *⋯* *Make this the default* (absent on the default), *Take down from {wall}…* and *Delete…*. Then its works, hung large in order and numbered, each with what a wall will not do with it (*Too small for {wall}*, *Archived, so no wall shows it*). **Arrange** (`?arrange=`) is where it is made: title and words written in place and kept as each is left, the pictures small enough to see together and moved by dragging, by Shift with an arrow, Home or End, by *Earlier* and *Later*, or to a place by number, each move said; the cover chosen; works taken out, added to other themes, archived, with *Add works* leading to Works, where *Add to theme…* acts on a selection; *Done* leaves it. ***All works* is the collection and not a show**, and is known by that name: no poster, no room, no numbers, no card and no invitation to write about it. A theme has an order and is never shuffled, and nothing on its page speaks of shuffle; how a wall plays it is the wall's, on Walls (ruling 2 of 2026-10-11). | Collection; a wall's theme control; its own address | core (flows 5, 6) |
| **Topics** | The periods, movements, subjects and media the library's works are in, by kind, each shown by a picture of what it means with its name and how many under it *(2026-12-24; names in columns until then)*, a work of theirs where there is one and else one Wikidata knows, by name and set across the page *(the owner's ruling on #175, 2026-10-02: a long kind uses the width)*, two to a row on a phone, each opening its page; beside them, under *Centuries* and *Major movements* (*Other …* where some are held), the centuries from the 13th to the 21st and a short list of movements, offered whether or not a work is in them and never listed twice; the artists with the most works held, last, with a way to all of them; and *Find a topic*, which asks Wikidata for any other (`#topics?find=`). A picture only Wikidata has is asked for as its place nears the window, a few at a time, into a place already its size. *(Built 2026-10-02, `build-plan-topics-and-destinations.md` Chunk 05; topics come from Wikidata, so without `WIKIDATA_USER_AGENT` the page says they need it and offers no search and nothing to open. The offered list added 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 09, #289: the server's `OFFERED_TOPICS`.)* | Discover, after Ask | core (S12) |
| **Topic** | One topic, browsed like a genre. It opens on a large picture of it, a work of theirs where there is one and else the best known Wikidata has a picture of, the room taking that picture's colour once it is there, beside its name, kind, Wikidata's description, how many they have, *Wander from here* and a link to its item *(2026-12-24)*. Then, **as pictures**: *In your collection*, hung; and *Representative works*, the most renowned Wikidata lists that are not theirs, each with *Keep*, those nobody has a picture of by name. **As a list** (*Show as a list*, `?as=list`): *In your collection*, tickable to hang, add to a theme or archive, as on Works *(2026-10-16, #317)*; and every one of the *Representative works* in a table, each by § A work's mark (○ reading *No image known*), the unheld tickable to get into a theme named after the topic (*Add to* defaults to it). Both end with *Artists*, those whose works in it are best known first (the sum of those works' sitelinks), each opening their page. A period's works are headed with its years ("Works from 1501–1600"), since they are matched by date alone. *Representative works* fill as Wikidata answers: the works are listed when their ranking lands, with *Still asking…* where their makers will be and no tick boxes or *Keep* yet, and the whole list replaces them when the makers do. *(Built 2026-10-02, `build-plan-topics-and-destinations.md` Chunk 05; filling as it arrives added 2026-10-08, Chunk 09 of `build-plan-lists-settings-and-scale.md`.)* | Discover › Topics; Wander's *Ways in*; *Find a topic*; the masthead's *Held: topics* and *Not held: topics* groups and the Search results page; its own address | core (S12) |
| **Status** | The observations the panel states. *(It was said to hold "the spend record" until 2026-11-19, and never did: what was spent is System › Spend's, which Status links to from its own *Spend* panel, one link *(wave 2b, chunk 36)*; the budget line in the sidebar is the other way in.)* First *Needs attention*: the server's `troubles`, the list the masthead and the System badge are made of, each linking to where it is mended, or "Nothing needs attention." *(wave 2b, chunk 31)*. Each wall's panel leads with its display state in the contract's word and glyph, as Walls' badge says it (a wall no Player shows: *No Player yet*, "No Player shows this wall yet, so there is no report to read.", drawn as a step), and names the work its display state says is on it, by title and linked to it; the superseded *Television* and *Label panel* rows (`television_reachable`, `television_showing_art`, `has_label_surface`) are gone, and the last error stays *(wave 2b, chunk 31)*. *Players* lists each Player with its state in the contract's word (`player_states`) and each of its outputs, screens and label panels alike, any number of each, with its state (a label panel not connected is said as one, and is no trouble); *Failed fetches*, only when the queue holds some, gives the server's sentence (how many, the newest's age) and the way to Activity › Queue; times read as a readable date and how long ago; the raw fields (heartbeat file, the instant, the Player's reported keys, the backup record) sit behind a *Details* disclosure *(2026-10-07, #283)*. *Image sources* is one table, one row per installed source, most preferred first: Source (the museum's name, and for one not working here the reason, which names the setting), State (a word), Offered (distinct images it has offered to a search or as a held work's source), Chosen (works held by an image from it), Only here (of those, works no other source offered an image for), Median long edge (of its offered images whose size is known), Faults since startup and Last fault. Source, State, Offered and Chosen always show; as the width narrows Median long edge goes first, then Last fault, then Only here, then Faults since startup, whose count then moves into State ("Loaded · 2 faults") so a fault is always on screen; on a phone each row is a card *(2026-10-08, #265)*. *(Audit wave 3, 2026-11-25:)* three columns from the search record follow Only here: Searches (its newest searches, at most 100), Answers with an image (of the searches it answered, the share with an image, with "60 of 80 answers" under it, or "—" with "no answers" under it for a source that answered none) and Median latency. The order they leave in, narrowest last: Median long edge, Searches, Last fault, Median latency, Only here, Answers with an image, Faults since startup; once Answers with an image has gone, its sentence ("60 of its 80 answers had an image (75%); 20 of its 100 searches were not answered.") stands under the source's name, on screen and never only in a title, which a touch screen does not show (`SOURCE_COLUMNS`, `arrt/src/arrt/http/static/screens/health.js`). *Needs attention* may also hold a wall keeping its feed because its next is too large for its Player, and a Player whose reports this server refuses, said for how long and why. No geometry panel: it was one television's, and a wall's own returns under Players in wave 4 *(2026-10-08, #266)*. *Watches* names each overdue Watch by its words and says when a spent allowance holds them, with the way to Settings › Watches; the status indicator names the same *(2026-11-09, `build-plan-watches.md`)*. Last, *About* *(2026-12-22, `build-plan-backlog-wave-2.md` Chunk 10)*: the server's version, the commit its image was built from (*Not recorded* when the image was built without `ARRT_COMMIT`), when it started and how long it has run, its Python, the Player manifest's schema and the source-plugin interface it serves, read from `GET /api/system/about` apart from the health reading, so a server that cannot say it still paints Status; the art root only under `?debug`. *(Health until 2026-09-30.)* | The sidebar, under System; the masthead's status indicator; a failure's own link | supporting |
| **Spend** *(new 2026-11-20, wave 2b, chunk 36)* | What was spent, by UTC calendar month, newest first, the current one always the first (up to twelve months, and a count of the earlier ones that spent something, which are not listed). Each month: the page's name and a line of facts (*{month} so far: {the server's sentence}*), then a panel per month holding its total in the server's sentence (`summary`: *$0.42*, or *at least $0.42, and 2 calls whose cost is unknown*; no screen words a total from `cost_usd` itself), **the calls whose cost is unknown listed apart** (when, what, model and which Get, each Get a link, with the line that the provider may have billed them and Arrt cannot settle them), *What it was spent on* (a row per kind of spending: its calls and its cost) and *Which Gets spent it* (a row per Get: its own calls that month, never its family's, so a call is counted under one month). **It sets no limit and says none is set**: spending ceilings are the provider's (`nonfunctional-requirements.md` § Cost visibility), so the page offers no control. On a phone each table row is a card. Read from `GET /api/spend`; `GET /api/runs/{id}/spend` is one Get's whole cost, retries included | The sidebar, under System; the sidebar's budget line; Status's *Spend* panel | supporting |
| **Tasks** *(new 2026-12-22, `build-plan-backlog-wave-2.md` Chunk 10)* | The jobs the server runs on its own, once each has started (the catalogue backup, the scheduler, the topic sweep, the image queue, the Heresay sender): its name, when it runs in words, its last run (or *Running since …*), how long that took, its outcome as a glyph and a word (*Done*, *Failed*), what the pass did in the server's sentence (a failed one says why, scrubbed as the log is), and its next run, *By …* for a job something can wake sooner. Read-only: no *Run now*. On a phone each row is a card. Read from `GET /api/system/tasks`; `art_display(action='tasks')` answers the same | The sidebar, under System | supporting |
| **Logs** *(new 2026-12-22, `build-plan-backlog-wave-2.md` Chunk 10)* | The server's newest log lines since it started, newest first, at most the newest 2,000, held in memory (the container's output keeps every line, and the page says so), without the access line of a request the server answered: each line's time, level, component, event and message, as the journal's formatter wrote them, so every URL's query is already cut. Narrowed by level with a link per choice (*Everything*, *Warnings and errors*, *Errors*), an address (`#logs?level=WARNING`). Shown without `?debug`, as Sonarr's is; each line's own fields only under it. Read from `GET /api/system/logs`; `art_display(action='logs')` answers the same | The sidebar, under System | supporting |
| **Settings** *(new 2026-10-08)* | The index of Settings' pages, as Sonarr's and Radarr's v4 /settings: Players, Sources, Watches, General and Taste, in that order, each a link with one line on what it holds (General since 2026-11-09, Watches since 2026-11-09). *(Chunk 04, #286; Settings opened on Taste until then.)* | The sidebar's Settings | supporting |
| **Taste** *(new)* | The affinities the product has accumulated, with their derivation, correctable. Headed *Taste* ("What this product thinks you like" until 2026-10-08), with help naming every control that records a judgment: *more like this* and *not this* on an artist or topic Ask offers (*tell me more* too until 2026-10-09); an Artist page's *More like this*, *Not this* and *Tell me more* (the third since 2026-10-09); this page's own corrections; accepting or turning down at least five of an artist's works in review, nearly all one way (observed, since 2026-11-08, `build-plan-observed-taste.md`); and telling Ask, or an assistant over MCP, how you feel about something (both through `art_taste`; Ask since 2026-11-08, `build-plan-taste-in-ask.md`). | The sidebar, under Settings, last; the Settings index; a suggestion's "why am I seeing this?" | supporting |
| **Players** *(new 2026-10-02 as Clients; Players since 2026-10-29, ruling 7 of 2026-10-27)* | Built to "How a page reads" *(`build-plan-ui-pass-themes-players.md` Chunk 02)*: the page's name, one line of facts (how many Players, how many reporting, and how many the page is still waiting on: "1 Player · waiting for it to report"), and a toolbar with *Add Player…*. Then a table, one row per installed Player the server knows (`clients.md`): its name; its status in a glyph and a word, the server's state for it in the contract's words (`vocabulary.json` `player_states`, quoted by `core/states.js`; *(wave 2b, chunk 31: until then *No token* and *Waiting for it to report*)*): *Reporting* with its last report's age, ▲ *Not heard from since {date}*, ○ *No token yet*, ◌ *Waiting for its first report* for a Player with a token that has not yet reported, with what it waits on (it is running with its token, and then reports within a minute or so), and ▲ *Report unreadable*; the first two of the setup states are steps, never faults; under its name, *Its settings page*, a link to the Player's own settings page only when the server served its address (`settings_url`, which it serves only when it passes `client-heartbeat.v1`'s check), set as given with `rel="noopener noreferrer"`; its screens, each named as *HDMI 1* or *Samsung Frame*, never its port (on Walls' screen picker too), its size, whether a screen is detected, and the wall on it (a link) or *No wall*; its label panels, any number of them and on a Player with no screen too (the owner's ruling 8 of 2026-11-19), each ● answering or ○ not connected (a panel not connected is said, and is no fault), its size and the wall it captions (a link) or *No wall*, named by its port only where it has several. Each screen's and panel's state is the server's (`state.outputs`), never read again from the report. A display two Players report is a ▲ line under the table, said once, naming both. One quiet *Edit…* per row: *Name* (*Rename*), its token (when it was issued; *Rotate the token…*, which asks first, or *Issue a token*), and *Forget…* last (it read *Remove…* until audit wave 2b, chunk 41), which asks first naming the walls left without a Player. A token is shown once, in the dialog that issued it, with *Copy* beside it (the clipboard where the page is secure, the field selected for the keyboard where it is not), what to put in the Player's own settings page in that page's own field names (*Token*, and *Server address*, which is the address this browser reached the server at), and what happens next; the list behind the dialog already holds the Player when it opens. *Add Player…* asks a name and issues its token in the same act. Which wall a screen or a label panel shows is the wall's setting, in its *Edit…* on Walls, and is only said here. *(Until 2026-10-29 the page was a panel per client, and assigned walls and captioned them as well; built 2026-10-02, `build-plan-clients.md` Chunk 02; labels added 2026-10-08, `build-plan-displays-and-label-outputs.md` Chunk 04.)* | The sidebar, under Settings, first; the Settings index; *See Settings › Players* beside a display two Players report on the Walls screen; a Player's name on Walls, at that Player's row (`#clients?client=<id>`; the address kept its spelling, § Navigation Structure) | core (flow 6) |
| **Sources** *(new 2026-10-06)* | Every installed image source plugin, most preferred first (`source-plugins.md`): its museum's name and its plugin id, the package that installed it and that package's version, whether it loaded, declined or failed and why, what it provides, the plugin interface it was written for beside the one Arrt provides, and its place in the order. Read-only. The same reading Status's *Image sources* panel shows, and `art_discovery(action='source_plugins')` answers. Its last section, *Pages no source reads*, counts by host the open works with a page that no installed plugin reads, and beside it the plugins that claim a page for an open work and found nothing usable (`GET /api/sightings/hosts`, `art_review(action='sighting_hosts')`): hosts and counts as text, no link and no address, shown without `?debug`. *(Built 2026-10-06, `build-plan-met-source.md` Chunk 02; the section 2026-12-22, `build-plan-backlog-wave-2.md` Chunk 11.)* | The sidebar, under Settings, after Players; the Settings index | supporting |
| **Watches** *(new 2026-11-09)* | The household's Watches (`build-plan-watches.md` Chunk 05), as Radarr's Settings › Lists, built to "How a page reads": the page's name, one line of facts (how many Watches, how many on), then whether unattended work may run now in the server's sentence, with the way to Settings › General where it is switched on. Then *New Watch*: what to look for in words, *How often* (as Settings › General, or hourly, daily, weekly) and *Monthly cap* (dollars, empty for only the allowance), and *Add Watch*. Then a panel per Watch, in the order written: its words as the heading, the server's sentence for where it stands (running, refused and why, overdue, or what its last run did), *Runs* (On, Off), *Look for*, *How often* and *Monthly cap*, each applied when changed; *This month* (spent of what it may spend), *Next* (when it is due), *Last run* (its Get); and *Forget…* (it read *Remove…* until audit wave 2b, chunk 41), which asks first. A Watch never accepts anything: what it finds waits in New arrivals, where its Get says it was found by a Watch. The same Watches `art_watches` reads and writes. | The sidebar, under Settings, after Sources; the Settings index; Status's *Watches* panel; a Watch's Get | supporting |
| **General** *(new 2026-11-09)* | The settings for the whole of this Arrt (`build-plan-unattended-settings.md` Chunk 02, #329), built to "How a page reads": the page's name, one line of facts (and how many are set in the environment, when any are), then each setting the server declares, in its order: its label, its value as its own control (a picker of its choices, applied when chosen, with no Save), its description, and where the value came from when that is worth a line (*Changed {date}*). A setting the environment gives shows its value as text, not a control, and *Set by {variable} in this Arrt's environment…*, because the server refuses a change to it. The first setting is *Label units*. A setting that is not a choice is a field (dollars to the cent, a model's name) sent when it is left or Enter is pressed. On a phone each label stands over its field *(2026-11-19)*. Settings in a section other than General are under that section's heading: **Unattended work** (Chunk 03) holds *Unattended work* (Off, On), *Monthly allowance*, *How often* and *Model* (empty is the discovery model), then a line saying whether such work may start now, or why not, and a muted line of what it has spent this month, of what allowance, and what is left. The same settings `art_settings` reads and changes. | The sidebar, under Settings, after Watches; the Settings index | supporting |

**One row here per screen the client routes.** Taste is new, and exists because
asking in words does (`product-brief.md` flow 1). Its sibling, Conversation, was
retired into Ask on 2026-10-09.

> **Stated as a rule rather than as a count, and the count it replaced was
> wrong.** This line read "Nine screens" while the route table carried ten — Run
> had been routed, built and reachable by URL for chunks, and appeared in none of
> this artifact's three tables (#148). A number here has to be edited by whoever
> adds the tenth screen, which is exactly the person who did not edit this table;
> the rule does not. **`tests/preferences/test_screen_tables.py` is what holds
> it** — it reads `app.js`'s route table and all three tables below, and fails
> when a screen has no row or a row has no screen.

**CHANGE — Themes stops being a top-level screen.** A theme is a *saved selection
over the Library*, not a parallel noun, and the built surface's own routes say
so: every theme operation is membership and order over works. Promoting it to a
peer of Works is what forces the curator to hold a mapping in their head.
It becomes a rail inside Works — a filter that is also editable — plus a
**Theme** screen for the one thing that genuinely is its own act: hanging it.

> **RULING 2026-08-17 — Theme is an index *and* an addressable detail (#133).**
> The row above described one theme, and the built screen was a themes index: a
> create form plus a panel per theme, with no address for any of them. Both are
> real, and the honest record is that the screen is both. `#theme` is the index;
> `#theme/<id>` is one theme.
>
> **The rule this settles is § Navigation Structure's** — "every screen and every
> consequential state is addressable" — and one theme is a consequential state.
> It is what a wall's theme control is *about*, what a curator bookmarks while
> deciding an order, and the only thing an agent can be given a link to. The rule
> had no enforcement, so a screen shipped unaddressable and stayed that way until
> it was noticed by eye a chunk later.
>
> **The index survives because creating a theme, and managing the set of them,
> have no other home.** Works' rail is a *filter over the grid*; making it a
> manager is a redesign of two screens and moves organising away from the works
> being organised, which is what the CHANGE above just decided. So the id is
> optional rather than required — the third mode `core/route.js`'s grammar grew
> for this, and the only route that uses it.
>
> **Two alternatives were put to the owner and declined.** Making Theme
> detail-only matches this table's old wording literally and pays for it with that
> redesign. Deep-linking a panel with `?focus=` satisfies the navigation rule in
> wording only: the address would name the index and a scroll position, not the
> theme.
>
> **Both paths carry every act.** Rename, reorder, hang and delete are the
> theme's own, and a curator must not lose one by having arrived a different way.
> The only difference is what a delete does afterwards — the index repaints from
> the themes that remain, and the addressed view has to leave, because the thing
> it addresses is gone.

## The *arr layout, and the front of the house

The layout § Direction requires, all of it built (`build-plan-art-first.md` Chunk 05; the
*arr half by `build-plan-arr-navigation.md`). `tests/preferences/test_screen_tables.py`
holds the table to the route table.

**At the front of the house** a masthead is the only frame: the product's name, the four
places, then the search and *Manage*. A page of Collection or Discover has a second,
quieter line under it, that section's pages.

```
  Arrt   Today  Discover  Collection  Walls            Search   Manage
         Works  Artists  Themes  New arrivals 16

  (the page, the full width of the window)
```

**Behind Manage** the same masthead stands over the sidebar every *arr app has.

```
  Arrt   Today  Discover  Collection  Walls            Search   Manage
┌──────────────┬──────────────────────────────────────────────┐
│ ↻ Activity   │                                              │
│   Queue      │                                              │
│   History    │                                              │
│ ◑ Wanted  ⑦  │                                              │
│ ⚙ Settings   │                                              │
│   Players    │                                              │
│   Sources    │                                              │
│   Watches    │                                              │
│   General    │                                              │
│   Taste      │                                              │
│ ♥ System  ②  │                                              │
│   Status     │                                              │
│   Spend      │                                              │
│   Tasks      │                                              │
│   Logs       │                                              │
├──────────────┤                                              │
│ $12.40 left  │                                              │
└──────────────┴──────────────────────────────────────────────┘
```

| Place | What was there before | Why it is there |
|---|---|---|
| **Today** (home) | New 2026-12-23 | The app opens on a picture (`experience-vision.md` § What they want, 1) |
| Discover › **Wander** | New 2026-12-23 | A place's first page is the place: *Discover* opens here |
| Discover › **Ask** | Ask, under Artworks (Add New until 2026-10-02) | Asking in words is a way to find art, for when wandering will not do |
| Discover › **Topics** | Topics, under Artworks | A period or a movement is a way in, held or not. Its pages, one topic each (`#topic/<qid>`), are contextual and return to it |
| Collection › **Works** | Artworks, and the home until 2026-12-23 | Everything held, seen five ways: hung, at true scale, by year, by colour, and as a list |
| Collection › **Artists** | Artists, under Artworks | Everything held, by who made it. An artist's page also lists what is missing |
| Collection › **Themes** | Themes, under Artworks | The shows made from it |
| Collection › **New arrivals** | To review, under Activity | What came and has not been looked at. It is art to look at, not a queue to clear, so its link has no count and the pictures themselves are the page. Each leads to its Get, and a search's to Review |
| **Walls** | Walls | What is hanging in the house now |
| Activity › **Queue** | Queue | Radarr's Queue: work in flight, downloads included. A Get and a Work open from here |
| Activity › **History** | History | Radarr's History |
| **Wanted** | Wanted; a section of its own since 2026-10-05 (the owner's ruling) | Lidarr's Wanted › Missing: what the library wants and does not have. Always shown, counted when something is wanted (ruling 5 of 2026-10-07). *Upgrades* (works held small, `upgrades.md`; it replaces Radarr's Cutoff Unmet, since the owner ruled out a cutoff on 2026-10-02) becomes its tab when it exists |
| **Settings** (its index) | Settings | Sonarr's and Radarr's v4 /settings: the section's link opens a list of its pages, each with a line on what it holds, so no page has to be "first" |
| Settings › **Players** | Players (Clients until 2026-10-29) | Radarr's Settings › Download Clients: the server's list of the external programs it works with, which here are the installed Players. A wall's Player is set on the wall (its *Edit…*), as the *arr apps set a series' indexer on the series |
| Settings › **Sources** | Sources | Radarr's Settings › Indexers: the places the server searches, which here are the installed source plugins. Read-only, because the order is `SOURCE_ORDER` and installing a plugin is an image build |
| Settings › **Watches** | Watches | Radarr's Settings › Lists: what the server checks on its own and adds from, which here are the household's standing requests. After the places it searches, before its own settings |
| Settings › **General** | General | Radarr's and Sonarr's Settings › General: the server's own settings. After what the server works with, before Taste |
| Settings › **Taste** | Taste | Radarr's Profiles: the preferences that rank what it finds. Last, after what the server works with, because it is what the server has come to believe |
| System › **Status** | Status | Radarr's System › Status, with health checks at the top and *About* last (the version, the build's commit, the uptime). *Manage* opens here: it is the page that says whether anything needs doing |
| System › **Spend** | Spend | None: no *arr app lists its own spending. It sits beside Status because both are the server's own account of itself, and the sidebar's budget line opens it |
| System › **Tasks** | Tasks | Sonarr's and Radarr's System › Tasks: each background job's schedule, last run, how long it took and next run. Read-only: theirs offers *Run now*, which this page does not, because a job here may spend or fetch |
| System › **Logs** | Logs | Sonarr's and Radarr's System › Logs: the newest log lines, newest first, narrowed by level. After Tasks, as theirs is |

**A contextual page keeps the frame of the page that opened it, except a page of art, which is
always at the front.** A Work opened from Queue is still a picture, so it has the masthead alone
and the way back to Queue. A Get and a Review have no half of their own, so they take their
opener's, and Manage's when they are opened from a bookmark (`core/router.js`, `placed`).

**The bar marks a place only for what is in it** *(2026-12-24)*. A search is of everything there
is, so it is in none of the four and marks none, wherever it was made. A work or an artist the
household does not have, addressed by its Wikidata item, marks none either, unless it was met in
Today or in Discover; it said *Collection* until then. A work kept from its own page is in the
collection from that moment, and the bar turns to say so.

- **Sub-pages show only under the current section**, as in Sonarr and Radarr.
  Other sections show just their names.
- **Under the sections, what is left of this month's budget** (#290, the owner's
  ruling 3 of 2026-10-07), read from `GET /api/budget`: "$12.40 left this month"
  where the key's limit or the configured budget gives a figure, what was spent
  where neither does, *Nothing spends* with no key, *Budget unknown* when the
  provider could not be asked, and the server's note beneath wherever it gives
  one (a configured budget nothing enforces says so). **The line is a link, and
  a Tab stop, to System › Spend** *(2026-11-19 to History filtered to Gets, until
  a page of what each Get cost existed; to Spend since 2026-11-20, wave 2b, chunk 36)*:
  where checking spend goes. Read again on a
  navigation once a minute old. **Every spending control shows its tier**
  (*Free*, `$`, `$$`, `$$$`, the server's `tier`) beside it before it is
  pressed: *Approve the list* on a Get stored at the gate, and, free by
  construction, every *Get* of chosen works, *Get these again* on a review and
  Wanted's *Get again* and *Get all again*. **Not a work card's *Get this work*
  in Ask** *(the owner, 2026-10-09)*: a poster carries neither the tier nor
  *Add to*, and its Get goes to the default theme.
- **The product's name in the masthead is a link to Today.** It is not a
  heading: each screen's own heading is the page's `h1` *(2026-10-16)*.
- **Health gets the *arr badge on System, and a status indicator beside
  *Manage*.** At the front of the house the indicator speaks only when something
  stops a picture reaching a person (`experience-vision.md`, rule 8), in a glyph and
  one word (*Unwell*, *Setting up*), with the whole sentence for a screen reader and
  as its title *(2026-12-23)*. That is a wall or a Player in trouble, a display two
  Players claim, a feed a wall cannot take, a museum source failing, a step left to
  set a wall up, and a health reading that cannot be had. The backup, the Watches,
  the failed fetches and Heresay wait behind Manage, and `AT_THE_FRONT`
  (`core/status.js`) gives every kind its side. Behind Manage it is always there, in
  full. The badge shows the number of problems, as Sonarr's does. A number
  alone breaks `accessibility-spec.md`'s rule of glyph plus word plus colour, which
  says a state indicator with no word is a bug at every viewport. So the badge
  cannot stand for the indicator, which names what is wrong and opens
  System › Status.
  **Both say the server's troubles, and count them once** *(audit 2026-11-19,
  audit-5 F4 and audit-6 3; wave 2b, chunk 31)*: `GET /api/health`'s `troubles`
  is every fault the server's one health model finds (a wall a Player shows that
  has stopped reporting, a Player not heard from or whose report cannot be read,
  a display two Players claim, the backup, a source, an overdue Watch, the
  failed fetches), each in the household's words; the indicator joins the words,
  the badge counts them, and Status lists them under *Needs attention*, each
  linking to where it is mended (the failed fetches to Activity › Queue). No
  screen judges a reading again. A setup step (a wall no Player shows, a Player
  with no token or no report yet, or no wall recorded at all: `vocabulary.json`'s
  `setup` flags) is never a trouble and never well: `GET /api/health`'s
  `setup_steps` states each, in the household's words *(wave 2b, chunk 41; the
  client decided "no wall recorded" for itself until chunk 40 made the server
  state it)*. The indicator then has three readings, each a glyph and a word:
  troubles (▲, counted on the badge), setup to finish (○, "Setting up" on a
  phone, in the server's words, in the indicator's own text colour and not a
  fault's, with no number on the badge and the System link named "System: 1 step
  to finish"), and well (●). With both, the indicator says the troubles and the
  steps after them, apart, and the link's name says both. Status lists the steps
  under *Still to set up*, each linking to where it is taken, beside *Needs
  attention*.
  *(Builder's collision ruling, 2026-09-30: the accessibility rule outranks
  familiarity where they meet, because the familiarity norm governs where things
  are and what they are called, not whether a state can be read. The owner can
  overrule it.)*
- **One search box, two scopes, as in Sonarr.** *(2026-10-01: `user-scenarios.md`
  questions this from the scenarios side. A query can mean held, exists,
  seeable or hangable. An unaccented `dali` found no held Dalí until 2026-10-01, when search began ignoring accents.)* Read from Sonarr's source on
  2026-09-30 (`frontend/src/Components/Page/Header/SeriesSearchInput.js` and
  `AddSeries/AddNewSeries/AddNewSeriesSearchResult.js`; Radarr shares the code):
  - Its box searches **the library** as you type. Its dropdown has two
    groups: *Existing Series*, the library's matches, and *Add New Series*, one
    row reading *"Search for {query}"*. Picking a match opens it, and picking the
    second row goes to `/add/new?term={query}`.
  - On Enter, Sonarr opens the first library match, or goes to Add New when
    nothing in the library matches.
  - Add New searches **everywhere** (TVDB). A result already in the library is
    marked *"Already in your library"*, and clicking it opens the library entry
    instead of the add dialog.

  **One world, since 2026-10-01** (ruling 2, `build-plan-one-world-search.md`
  Chunk 03), **in two halves since 2026-10-06** (the owner, `build-plan-search-held-not-held.md`):
  under an *In your collection* heading, the groups *In your collection: artists*, *works*,
  *topics* and *themes* (the library's matches, themes by name, and any of
  Wikidata's matches the library holds that those rows do not show); under an
  *Everywhere else* heading, *Everywhere else: artists*, *works* and *topics*
  (the rest of Wikidata's; the headings read *Held* and *Not held* until 2026-12-24,
  `build-plan-second-walk.md` Chunk 03); then *Ask*, then *Search*, whose one row, *All results
  for "…"*, opens the Search results page. A listbox cannot nest groups, so each
  group's accessible name carries its half and the two headings are drawn for
  the eye only (`aria-hidden`). A half with nothing in it is one line, not a
  group for each kind it lacks: "Nothing in your collection matches.", and, once Wikidata
  has answered, "Wikidata has nothing more." The second half is left out below
  Wikidata's three letters, when there is nothing it could say. Wikidata's rows arrive after the library's and never hold them
  back, are asked from the third letter, carry a mark only where a work or an artist waits
  for a decision or a work is wanted, since the half's heading says the rest and a picture
  is seen (§ A work's mark), leave out what the library's rows already show, and open the library's
  page for a held match and the page by QID otherwise. Their arrival is announced
  in a polite live region and moves no highlight; a new query starts with none, so
  Enter is never sent to a row the curator did not choose. Wikidata off or down is said
  in a note where its rows would be, in its own class, apart from the library's
  note. Enter with nothing highlighted opens the Search results page (below).
  *(Topics added 2026-10-02, `build-plan-topics-and-destinations.md` Chunk 05:
  *Topics* is the topics your works are in whose names hold the words, after
  works as `ia-proposal.md` § Search orders the objects, each naming its kind;
  *Wikidata: topics* is the periods, movements, subjects and media Wikidata finds
  for them that *Topics* does not already show, each with Wikidata's description,
  which is what tells six *Impressionism*s apart. Both open the Topic page. The
  topic search is asked beside Wikidata's other search and arrives with it, under
  one note when Wikidata cannot be asked. Since 2026-10-06 the two are in the two halves,
  and a topic of Wikidata's that your works are in is in the first even when its name is
  not the one the library knows.)*

  Arrt follows that shape. The library's groups are under *In your collection*, and the last two are *Ask* (*Add New* until
  2026-10-02) and *Search*, *Ask* named as Sonarr names its second group for the page it
  opens, and the row reads *Ask about "{query}"*, offered only where the server has a
  key to ask with *(since 2026-11-19: with none, the dropdown has no Ask group)*.
  Picking it goes to
  `#ask?term={query}` (`#discover?term=…` until 2026-12-23, and still answered). A candidate that is already an accepted work is
  marked *Already in your collection*, and its first control opens that work.
  **Three departures, each forced by a fact Sonarr does not face:**
  - **Ask fills in the term and does not start the search.** Sonarr's lookup
    is free and instant. Arrt's is a discovery run, which takes minutes and
    spends money, so Ask shows the free estimate beside the filled-in box
    and the curator presses Search. *(Builder's ruling: nothing may spend on a
    keystroke.)*
  - **Enter opens the Search results page for the query, not its first match.**
    A series title usually matches one series, but an artist or a movement
    matches many works, so the first match is an arbitrary one. The page hangs
    every match, and leads on to Works filtered to the
    words through *All N in Collection*. The matches in the
    dropdown are still one arrow key away. *(**Ruled by the owner 2026-10-06**,
    reversing the ruling of 2026-09-30, kept 2026-10-01, that Enter opens
    Works filtered to the query: Works lists only what is held, so a search
    for a work not held found nothing there and offered no way on. This remains
    a recorded departure from the *arr precedent, for the reason above.)*
  - **A held work keeps a quieter *Accept anyway*.** Sonarr's card for a series
    already in the library offers no add at all, because a TVDB id makes
    "already held" certain. Arrt's is found by title and artist, which two
    different works can share ("Untitled"), so removing Accept would block
    acquiring a painting the library does not hold. Opening the held work is
    the card's first control. *(Builder's ruling, 2026-09-30, recorded as a
    DECISION in `build-plan-arr-navigation.md`. The owner can overrule it.)*
- **The toolbar** on Works puts the page's acts and the selection's on the
  left, and Sort, *Narrow* and *Select* on the right, in that order, *Select*
  last (confirmed by the owner, ruling 6 of 2026-11-19; `core/toolbar.js` decides
  the order once, for every list page). **How the works are seen is chosen above
  it**, by five links under the page's name *(2026-12-24, `build-plan-art-first.md`
  Chunk 07; a *View* menu of three densities until then)*, each an address
  (`?view=`). Sort offers Title, Artist (by surname, the order Collection › Artists
  keeps; unattributed last), Year, Recently added, Largest and Longest unseen, and
  applies to a theme narrowed to here as to anything else (a theme's curated order
  is its own page's; #169); the views that are an order of their own have no Sort.
  ***Narrow* opens the choices beside the works**, with their counts, and on a
  phone as a sheet over them; it is shut until it is asked for, so what the page
  opens on is works *(departing from the owner's ruling of 2026-09-30 that the
  rails stay beside the grid, by the direction of 2026-12-23,
  `experience-vision.md`)*. What is narrowing the works is always said above them
  in words that take themselves off, since they would otherwise read as the
  whole Library. An Artist's page and the search results have the same
  toolbar, with what they have to put in it. *(Until 2026-11-19 they, and a
  Topic's page, had a toolbar holding *Select* alone, built 2026-10-08, with the
  toggle beside the acts it brings in. The owner's page rules of 2026-10-27,
  which put View, Sort, Filters and Select on the right (`design-direction.md`
  § Component Patterns, "How a page reads"), came later and win; the pages were
  brought to them on 2026-11-19, `build-plan-audit-wave-1.md`, and a Topic's
  page after them, through `toolbar({ selection })`. A theme's works are chosen in its *Arrange*, whose
  acts stand in a tray at the foot of the window.)* Other list pages have none yet, because they have
  no actions or views to put in one.
- **Two clean-up facets under *Narrow*** *(2026-10-08,
  `build-plan-lists-settings-and-scale.md` Chunk 06, #288)*: *Size*, the
  bands of the verdict against the quality minimum (Meets minimum, Below
  minimum, and No size known for a work with no picture; *Size on the wall*,
  with Native and Matted small, until wave 4b took the panel out of the Library
  on 2026-10-08), and *Walls › Not on any wall*,
  the works no wall plays now through the theme or selection hanging on it
  (the owner's ruling of 2026-10-08), and *Last shown* (from 2026-10-15, #316):
  one choice among *Never shown*, *Not in the last month*, *Not in 3 months*
  and *Not in a year*, read from the log of what each wall has shown, each
  period counting the never-shown works too. All are counted by the server
  like a facet and compose with the search, the theme and the facets. Each
  group is drawn only once it can narrow: *Size* when two bands hold works,
  *Not on any wall* once something hangs, *Last shown* once a wall has shown
  something.
- **Wanted holds the works the curator wants** *(shown since 2026-10-02, the
  owner's ruling on #168, `build-plan-after-review.md` Chunk 05)*: a work wanted
  on a no-scan review card, or whose scan on offer was turned down, which is one
  state. Its link is always in the sidebar, with its count when something is
  wanted, as in every *arr app (ruling 5 of 2026-10-07, #292). It is also
  where *Upgrades* (held works and what a search for a bigger scan found,
  `upgrades.md`, parked; there is no cutoff) lands, as a tab beside today's list.
  Watches themselves follow Radarr's Lists and go under Settings. *(A Watch's
  *Missing* tab was withdrawn 2026-11-09: a Watch's request is open-ended, so
  there is no list of works it lacks to show. What a Watch finds goes to New
  arrivals, `build-plan-watches.md`.)*
- **Below 52rem the four places are a bar at the foot of the window**, on every page,
  each a 44px target or more, clear of a phone's own rounded corners, and the page ends
  above it. The masthead keeps the name, the search (a magnifier that opens over the
  whole line) and *Manage*, in one row. *(2026-12-23; one drawer held everything until then.)*
- **Behind Manage on a phone the sidebar is a drawer**, as in the *arr apps, and its
  *Menu* button stands where *Manage* does elsewhere. **Below 40rem Activity's tables
  (Queue, a run's works) are stacked cards**, each value under its
  heading, and where the row opens one page the whole card is that link. No page scrolls
  sideways at 390 px, pinned per route from the route table by
  `arrt/tests/browser/test_keyboard_and_phone.py`. *(2026-10-07, #279.)*

## Navigation Structure

**Primary pattern: four places at the front, the *arr sidebar behind *Manage***, laid
out in § The *arr layout above. That section places each page; this one holds the
rules that apply to all of them.

- **Persistent:** the masthead: the product's name (a link home), the four places, the
  search and *Manage*, with the status indicator beside it when there is something to say.
- **Contextual:** everything that is not a page of a section. Work, Get, Review,
  Topic and Search results are reached *from* a page and return to it. A page showing one
  of its own things — one theme, at `#theme/<id>` — is contextual in the same
  way, and returns to whichever page opened it.
- **Status is a page under System**, with Sonarr's count badge on System, and it is
  where *Manage* and the status indicator both open. § The *arr layout says when
  the indicator speaks.

**Back/escape.** Every contextual screen returns to the page it was opened from,
not to a fixed parent — a Work opened from Review returns to Review, the same Work
opened from Works returns to Works with scroll position intact. A section's
page is named in `?from=` by itself; a screen about one thing is named with its
thing (`?from=review/<id>`, `?from=artist/<id>`), and only for the screens its
`returnFor` lists, so the hops between a run and its review record nothing
(`core/router.js`, `returnFor`). Work, Artist, Topic and one Theme return to
each other this way, and Search results with their query (`?from=search/<query>`);
a Get's page is its review, so a Work opened from one of its cards returns to it
the same way (2026-10-02; widened 2026-10-14, #356). **The back link names
what it returns to** — "← Salvador Dalí", "← Results for “Rothko”" — from the
name that page gave itself this visit; a page reached from a bookmark that
carries an opener names its kind instead ("← Artist") and still returns there.
Browser back does this natively if each is a real URL, which is the reason they
are. A section's page has no back link: the masthead or the sidebar is its way out.

**An address that names nothing** — a work, artist, topic, theme, Get or
review that is not there — paints one not-found page: what was asked for, and
the index that lists what is. Nothing of the page before it stays on screen, and
a fresh load reaches it rather than waiting (2026-10-14, #361; `core/router.js`,
`notFound`).

**URLs.** Every screen and every consequential state (a search query, an active
filter set, a run) is addressable, so a curator can bookmark
"unmatted works by Kandinsky" and an agent can link to one. **The fragments kept
their spellings when the labels changed** — `#collection` is Works, `#to_review`
is New arrivals, `#health` is Status — because an address is
what a bookmark and an agent's link hold, and none of them should break over a
word the curator never sees. Older fragments still resolve through
`FRAGMENT_ALIASES` in `core/route.js`. One address changed its page: `#discover` was
Ask until 2026-12-23 and is Wander since, so a `#discover` that carries a question
(`?term=`) opens Ask, and one that carries none opens Discover. Players kept `#clients` when it was
renamed on 2026-10-29, for the same reason. **A wall and a Player are addressed
on their pages** — `#walls?wall=<id>`, `#clients?client=<id>` — which bring that
wall's card or Player's row to the reader, and are what every mention of a
wall or a Player elsewhere links to (2026-10-14, #362; `core/places.js`).

> **The home page is Today** *(2026-12-23)*: it was the Walls, then the library
> (2026-09-30, as in every *arr app). A person who opens the app to look at art is
> shown some.

## More than one wall

The operator stated on 2026-08-10 that multiple displays are coming soon. Nothing
here builds for them; what this section does is fix the **shape** now, while the
shape is still free to choose, and name what genuinely blocks the extension so it
is found in a plan rather than in a chunk.

**The governing rule: one wall is the degenerate case of many, never a special
case.** The screen is "The Walls" from the outset. With one display it shows one
wall filling the screen and reads exactly as a single-wall home would; with three
it shows three. There is no single-wall layout that a second display replaces —
which is what stops the extension from being a rewrite of the product's home.

Three consequences, all cheap to honour now and expensive to retrofit:

- **Every act that changes a wall names which wall**, in its control and in its
  confirmation, even when there is one and the answer is obvious. "Hang Winter"
  becomes "Hang Winter in the living room". A confirmation that reads correctly
  today only because there is one possible target is a sentence that silently
  becomes wrong.
- **Health is per-device and already nearly is.** The masthead's status
  indicator aggregates — "well", or "the study panel has not reported since 09:14" — so it
  gains a device dimension rather than a new design.
- **A theme is not owned by a wall.** Themes stay Library-scoped; *hanging* is
  the per-wall act. Two walls may hang the same theme, and that must not require
  duplicating it.

> **Direction changed 2026-09-30 — see `re-architecture.md`.** This rule survives
> and gains an owner: Programming owns the theme (built: its tables are
> Programming's), still global, and still hung per wall. **Not built, and not
> started as design:** besides a hand-ordered list, a theme may be a **smart
> theme** (`re-architecture.md`'s smart playlist): a rule over Library facets
> (`subject: Nativity`) and programming tags (`party`), plus manual additions and
> exclusions. The Theme screen will need to show which members came from the rule
> and which were placed by hand.

### Two structural blockers, found 2026-08-10 — both ruled on 2026-08-12

Both were in `data-model.md`, both needed a decision before multi-display could be
planned, and both were answered by the operator on 2026-08-12. Recorded here
because an interface designed against them unknowingly is the expensive kind of
wrong — and kept rather than deleted, because the shape of this design was chosen
while they were open.

- **`TvBinding.artwork_id` was `required, unique`** — one row per artwork across
  the whole installation, so two televisions showing the same work was a state the
  model forbade. **Ruled:** our artwork id is the identity and is independent of
  any per-renderer id; `tv_content_id` is a per-set cache key, not an identity, so
  the same work legitimately carries a different one per wall. The key becomes
  (`wall_id`, `artwork_id`).
- **Constraint 1 — the single-wall assumption stated as an invariant.** **Ruled:**
  themes are created globally and assigned per wall. Activation moves off
  `Theme.is_active` onto a new **ThemeAssignment**, whose primary key *is* the wall
  — so "one theme per wall" is a key rather than a claim, and two walls may hang
  the same theme with no duplication. A new **Wall** entity holds the identity and
  the name and nothing device-shaped.

**Neither changed anything in this artifact's layouts**, which is the evidence that
fixing the shape early was worth it. What they changed is underneath: the routes
(`POST /api/themes/{id}/activate` and `GET /api/manifest` become per-wall), the
`Directive` singleton (one row per wall, so a `next` in the living room does not
step the study), and the inter-plane contract (`architecture.md` § One manifest per
wall).

**The data half is built as of 2026-08-12** — walls, assignments, per-wall directives,
the routes and tool actions that name a wall, and an unhang. **The inter-plane half
landed the same day**: one manifest and one heartbeat per wall, and each display
plane serves the one wall its `WALL_ID` names (`architecture.md` § One manifest per
wall). That is what lets the health panel meet this artifact's requirement to name
*which* wall is silent, which one shared heartbeat file could never have done.
**The screens followed, and landed by 2026-08-12**: the Walls screen renders one
section per wall with no single-wall layout underneath it, the Theme screen hangs
on named walls and takes down from them, and Collection, Discover, Work, Review,
Conversation and Taste all ship — with the navigation being the three
destinations the Direction asked for until its 2026-09-30 amendment, rather than a
list of screens.
Every layout described in this artifact is built.

**What is not built is named where it is described, not here.** A blanket "the
screens are not" outlived its truth by a day and was still being read a chunk
later, which is the failure this replacement is shaped to avoid: a claim about
the whole surface goes stale the moment any part of it moves, so the remaining
gaps belong beside the thing that has them. `build-plan-curation-ux.md` is the
record of which chunk delivered what.

## Retrieval: search and facets

The amendment to `nonfunctional-requirements.md` made search mandatory rather than
optional. This section states what it has to do, and one thing it currently
*cannot*.

### A control never offers a dead end

**Facet options are derived from the current result set, carry their counts, and a
zero-count option is disabled.** The first prototype offered Movement and Era as
independent lists, which let a curator select "Colour Field" and "1920s" — a
combination that cannot exist — and get an empty grid with no explanation. A filter
that promises results it cannot produce is worse than no filter: it teaches the
curator that the Library is smaller than it is.

Three rules make that hold:

- **Each facet's counts are computed over the results filtered by every *other*
  facet, never by its own.** Including its own collapses the control to the single
  value already chosen, so the curator cannot change their mind without first
  clearing.
- **A zero option is disabled, not hidden.** Hiding it makes the vocabulary appear
  to shrink, which reads as data loss rather than as an empty intersection.
- **Counts are shown.** "Baroque (51)" is the difference between a filter and a
  guess, and at thousands of works it is how a curator decides where to look.

### The vocabulary has more than one axis

The operator's own list — "baroque, pointilism, street art, architecture,
impressionism" — mixes three kinds of thing, and that is evidence rather than
carelessness:

| Named | Actually |
|---|---|
| Baroque, Impressionism, Street art | **movement** — a school, with a period |
| Pointillism | **technique** — a method, used within a movement |
| Architecture | **subject** — what the work depicts |

A single flat "movement" facet forces all three into one list, where they read as
alternatives to each other and their counts become meaningless. **The facet
vocabulary is therefore typed, and it should be the same typed vocabulary
`Affinity.kind` already uses** — `artist`, `movement`, `era`, `subject`, `medium`,
`palette`. One vocabulary then serves three purposes: what a work *is*, what the
curator *likes*, and what discovery *weights*. Two vocabularies for the same idea
is the drift to avoid.

**A movement also implies its period.** Selecting Baroque should narrow Era to the
17th and 18th centuries automatically, because that is a fact about the world and
not a preference. This falls out of derived facets rather than needing its own
rule — but only if the underlying data actually carries both.

### The fields did not exist, and now have a home

**`Artwork` has no `movement`, no `subject` and no period.** It carries `title`,
`artist_id`, `date_created`, `medium`, `dimensions`, `description`, `rights` and
`status`. The first version of this section was designed against fields the
catalogue does not have — recorded rather than quietly fixed, because it is the
failure this artifact exists to prevent.

**Resolved 2026-08-10: `WorkFacet`** (`data-model.md`), carrying `kind`, `value`
and a required `derivation` of `sourced` or `inferred`. It uses **the same typed
vocabulary as `Affinity.kind`**, which is what lets the Library be filtered and
the curator's taste be matched against it in one set of terms.

Two consequences the interface must show rather than hide:

- **Most facets are `inferred`, and the marking is therefore inverted.**
  `arrt/src/arrt/library/discovery/browse.py` records that for the wired collection
  "style, classification and period were measured missing on ordinary spellings",
  and the recorded field inventory has no style field at all. The operator's
  direction is to lean on model inference rather than accept that coverage — so
  inferred is the *rule*, and **the screen marks only what is recorded, with a tick and
  not a word, and says once under the values what the tick means** (*✓ Recorded by a
  museum or Wikidata. The rest is Arrt's own reading.* since 2026-12-24, and only what is
  so of the values above it; it read *Every value above is inferred unless it carries ✓…*
  until then, which is the store's word and not a person's). A first draft badged
  every inferred row, which is the failure mode to avoid: a label on almost
  everything is a label nobody reads, and it buried the rare sourced value that
  actually carries authority.

  **Two corrections followed from the same instinct, and they generalise.** The
  bordered word "sourced" was louder than the value it qualified — an annotation
  must not outrank its subject — so it became a tick, with the word kept for
  assistive technology so neither colour nor shape is the sole carrier. And the
  sentence explaining the default sat *above* the facts, where a rule that holds
  for every work outranked the facts particular to this one; it belongs below them,
  where a museum label puts its qualifications.
- **Era is a derived, lossy reading that sits beside `date_created`, never over
  it.** The free text stays the evidence; the facet is only the index. A work shown
  as "Late 19th c." must still show "1888–89" on its own screen.

### A work's mark

*The owner's ruling on #172, 2026-10-02.* Wherever registry works are listed —
the search typeahead, the Topic page's *Representative
works* as a list — each carries its picture in the image style of its state, then glyph
and word. *(On the walls of pictures the Artist page, a work's* More by *and, since
2026-12-24, the Search results page hang, the caption says in words what has happened to a
work, and* Keep *says that nothing has.)*

| State | Picture | Glyph and word |
|---|---|---|
| Held | The library's own thumbnail, in the held style; the mark opens the work | ● *Held* (*Held ×n* for a duplicate) |
| Waiting for review (a run found it and it has no verdict; `in_review`) | None | ◔ *Waiting for review*; the mark opens that review (`#review/<run>`), except inside a search suggestion, and the row has no Get *(2026-10-07, #275)* |
| Wanted (the Wanted section, matched to the item) | Wikidata's picture where it has one, in the wanted style | ◑ *Wanted* |
| Not held, with a picture | Wikidata's picture, in the not-held style | ◐ *Not held · Image found*; none in the typeahead |
| Not held, no picture | None | ○ *No image known*; none in the typeahead |

**Under a heading the words say only what the heading does not** (the owner,
2026-10-06: "the 'not held' box on search results doesn't really make sense when the
whole section is 'not held'"): the typeahead marks a work or an artist outside the
collection only when it waits for a decision or, for a work, is wanted. An artist a run
proposed a work of is marked *Waiting for review* on the Search results page too
(2026-10-07, #275).

Held wins over waiting for review, which wins over wanted. **The three image styles are one block in `app.css`**,
to be tuned against one another: the owner asked to "css style held, wanted,
not held as image styles and then iterate on what's most clear". Held has a
quiet outline and wanted a dashed accent outline; not held is the picture plain,
marked by its badge, since the owner's ruling on tiles (`ia-proposal.md` §
Rulings 2026-10-07, ruling 7) that a preview of a work not held is a real
picture with a badge, not hatching. Every picture is drawn whole at its own
aspect inside its square, never cropped. Glyph and word carry the state whatever the
picture does, so a picture that fails to load, or none, leaves every state
readable (`accessibility-spec.md`).

**The picture shows at every width** *(the owner's feedback of 2026-10-05: on a
phone the lists showed none, which made choosing what to Get guesswork)*. In the
three lists (*Their work*, *Representative works*, *More by*) it is 5rem, large
enough to judge a work before spending on it (3rem until ruling 7; the typeahead draws it
at 2rem); on a phone the badge stacks the picture above
glyph and word, and the By and Year columns fold under the title so the row
fits without scrolling sideways.

## User Flows

Each core flow from the Product Brief, traced through screens. A flow that cannot
be traced means the inventory is wrong.

### Flow 1 — Express curatorial intent *(rewritten 2026-08-10; again 2026-10-09)*

`Works → Ask → a reply's cards → Get, a Work, an Artist or a Topic`

Since 2026-10-09 Ask is one thread with an agent that searches as it talks (the
owner, 2026-10-08; `build-plan-ask-agent.md`). The 2026-08-10 flow, a
conversation that answered from memory and committed a direction to a separate
run, and the in-place commit card that kept the curator in the thread while that
run worked, are retired with the screen they lived on.

1. The curator opens Ask and types. Opening the page writes nothing; the first
   thing said opens a thread, held in memory and forgotten on restart.
2. The agent looks before it answers: a line in the thread for each thing it
   looked at, then its words, then a card for each work, artist and topic it
   named that a tool returned. An item it names that no tool returned gets no
   card, so nothing invented can be got.
3. An artist or topic card carries "more like this" / "not this" / "tell me
   more", which write an `Affinity` with `derivation='stated'` and change nothing
   else on the page. A work card carries its mark and *Get this work*.
4. Getting a work, or opening an artist, topic or work, is the curator's own
   press. The thread stays as it was; the Get is listed under Activity.
5. Each reply says what it cost when it ends. Nothing is estimated before.

   > **Where an artist card lands is usually a page of things not held.** The
   > artists Ask surfaces are often ones the curator could not have named, so the
   > common outcome is a library holding nothing by them. The Artist page says so
   > as a normal state, and so does Works filtered to that artist: *"Nothing
   > by Wassily Kandinsky yet"*, a third empty state for Works rather than a
   > variant of the other two.

### Flow 2 — Discovery

`Ask, Search results, an Artist or a Topic → Get → Review`

A Get of chosen works starts from a press on a work the curator can see. The
two-phase Get from words (phase 1 proposes a work list, phase 2 finds images)
is no longer started from the browser: the direct intent box was retired on
2026-10-09 by the owner's ruling of 2026-10-08, *one box, not two ways in*,
since the curator's words already say whether they know what they want and the
agent answers either kind. An MCP client still starts one with
`art_discovery(action='start')`, and those Gets are listed and reviewed like any
other.

### Flow 3 — Review and accept

`Review (grid of candidates) → Work or the card's own alternates → verdict`

Judging is the product's highest-stakes screen: accepting spends money and
acquires, rejecting suppresses a work from future runs (Q3). Both are consequential
and neither is fully reversible, which drives two rules:

- **No gesture-based judging**, on any viewport. No swipe-to-accept, no
  swipe-to-reject. Verdicts are explicit, labelled controls.
- **The picture is the evidence and gets the space.** Every other element on a
  candidate card yields to it.

### Flow 5 — Organise into themes

`Works → Select → add to theme` *(and)* `Collection › Themes → Theme → reorder`

**CHANGE — organising happens in Works, against the works being
organised.** Membership is edited from the grid, in place, with multi-select.
What is genuinely about the theme rather than about the works (their order, its
cover, its title and words) happens on its own page, in *Arrange*, which also adds
works out of the collection *(2026-12-24, `build-plan-art-first.md` Chunk 09; the
owner's ruling of 2026-10-29 had sent adding to Works alone)*.

**Radarr's pattern, the owner's ruling of 2026-10-02 (#169).** The rail's theme
list read as the way to add works to a theme, and the toolbar's theme picker as
a filter; the two were redrawn apart:

- **A theme is one more group in the *Filter* rail**, beside the facets, one
  theme at a time. It composes with the facets and the search on the server
  (`GET /api/works?theme=`), and each theme carries the count it would select
  given every other filter, disabled at zero, as a facet value does
  (§ A control never offers a dead end). A theme filtered here is in the Sort
  menu's order, as any filter is; its curated order is its own page's. The
  rail's separate theme list and its per-theme *Open* are gone: themes are
  reached from Collection › Themes.
- **Adding and removing appear only in *Select* mode**, as Radarr's mass editor
  does: a *Select* toggle in the toolbar shows ticks on the
  tiles and the acts on what is ticked beside it, each saying the whole act:
  *Add to theme…* opens a dialog with a visibly labelled *Theme* picker whose
  button says "Add 3 works to Winter", and "Remove 3 from Baroque" stands in
  the toolbar when a theme is in the filter. Outside the mode, nothing on the screen changes
  a theme's members. Leaving it drops the ticks.
- **One selection model on every list** *(2026-10-08,
  `build-plan-lists-settings-and-scale.md` Chunk 05, #285)*: Works, an
  Artist's page, the search results and a Topic's page share `core/selecting.js`.
  The toggle's label says the mode — *Select*, then *Stop selecting*. Outside
  the mode a card carries no tick and so no Tab stop. In it, the toolbar's
  left side offers *Select all*, then every act valid for what can be
  ticked there: *Hang…* for held works *(2026-11-19, `build-plan-audit-wave-2b.md`
  Chunk 34; audit 5 F9. On Works, an Artist's page, the search results and a
  Topic's page, not a theme's own page, which has a *Hang on…* that hangs the
  theme)*, first among the held acts and quiet like them: the walls are read when
  it is pressed and drawn with the first of the works on each, and pressing one
  hangs them there (§ Flow 6). Only works a wall can
  show are sent, so a work with no picture yet, an archived one and a work not
  held (which has no id) are left out, and the question says how many; with
  none left it says there is nothing to show. Hung, the ticks are spent and the
  selection says "Hung 3 works on {wall}." as the Work page does. Then *Add to theme…* with *New theme…* in its dialog (so S7 runs
  without leaving Works) and *Archive…* for held works, asking first; *Get…*
  for works not held, whose dialog holds *Add to* and the tier. The toolbar sticks to the top of the window while the
  mode is on, so the acts stay in reach down a long list, and on a phone
  Sort and *Narrow* step out of it until the mode ends *(2026-10-29,
  `build-plan-ui-pass-work-artworks.md`; a bar at the window's foot until then:
  ruling 1 of 2026-10-27, "the acts on what is selected take the toolbar's left
  side")*. **Select all means every work the list's filter matches, loaded or
  not**: the acts send the filter and the works unticked since, not the ids on
  screen. Since a selection can always make a theme or archive, *Select* is
  offered on Works with no themes at all.

**One theme is the default, and acceptance fills it** *(the owner's ruling 8,
built 2026-10-01)*. A work accepted from any route joins the default theme at the
end of its order, once: taken out by hand, it stays out through a restart and a
restore. A Get may name another theme as its destination: the Get control's *Add to*
select (in the dialog *Get N works…* opens, on a selection, since 2026-10-29), the API and MCP (`build-plan-topics-and-destinations.md` Chunks 01-02,
2026-10-02). Its accepted works join that theme instead, and none if it was
deleted meanwhile; Queue, the run page and Review say which. One Get takes at most 50
works (`MAX_ITEMS_PER_GET`), so a longer selection, or a longer walk made into a theme,
becomes several, each with its own link *(2026-12-24)*: a part the server refuses keeps
none of the others from being asked for, and is said, left ticked and asked for again by
itself. The Themes screens say of the default that works you keep join it, offer
*Make this the default* on every other theme, and say so when
no theme is the default. The default cannot be deleted until another theme is
made the default. *(The 2026-08-12 "whether it is the active theme" status this
screen once carried was retired with `is_active`; the hierarchy row now reads
"which walls it hangs on".)*

### Flow 6 — Display and sync

`The Walls → Hang something else → press a picture` *(or)* `Theme → hang this`

Activation is the one act in the product that changes what other people in the
house see. **Where the wall is drawn before the press, the press is the answer**
*(2026-12-24, art-first Chunks 10 and 15)*: on Walls the curator opened that wall's
own sheet; from a work, a selection, Today or Wander they are shown the walls, each
drawn with the work in its frame at the size it would be, what hangs there now (a
theme by its name, one work hung alone by its title, "a selection of 4 works"), and
what is against it (too small, not a shape it shows, no Player), so a question would
ask what they have just answered. In its place the page says, where it was hung from,
what was hung and when the room will show it, and offers what was there back in one
press, or *Take it down* where nothing was. The sheet of walls opens on the first
wall, and a page that is short of room moves just far enough to show what it said
and the way back *(second walk, 2026-12-24)*. **A theme's own page still asks**, though
it draws the walls too: its ticks hang on some and take down from others at once,
which one press cannot put back, and its question is where the server says which
works each wall cannot show. Either way the wall repaints from the published manifest
rather than from optimism.

> **Landed (waves 2 and 3, `re-architecture.md`).** "The published manifest" is a
> per-wall document the server serves over HTTP, and a wall's Player pulls it into
> a local cache. Unchanged for the curator: the confirmation's wording still names
> the wall and the consequence.

## Information Hierarchy

The governing rule, inherited from `product-brief.md` § Identity: **the artwork is
the primary content on every screen that shows one, and chrome yields to it.** What
follows applies it per screen.

**One row here per screen in § Screen Inventory, and the agreement is the check.**
Stated as a rule rather than as a count on purpose: a number written here would
have to be edited by whoever adds the tenth screen, which is exactly the person
who did not edit this table.

> **The rule keeps its sentence and has lost its job to a test.** It still says
> what agreement *means*, which is why it is not deleted — without it
> `tests/preferences/test_screen_tables.py` asserts a contract no artifact
> states. What it no longer says is that *reading the two lists against each
> other* is the enforcement, because that has now failed three times in this one
> artifact: Conversation and Taste shipped into § Screen Inventory and this table
> stayed at seven rows for a chunk (#123, closed 2026-08-12); then Run was routed
> and built and appeared in none of the three tables, while § Screen States
> claimed to assess every screen and carried seven of ten (#148).
>
> Three failures of one rule is the rule's measurement, not the readers'. The
> drift is invisible per-chunk — the chunk that adds a screen adds it where the
> work is, and these tables are in another project's directory — which is
> precisely the class of thing a test catches and a careful reading does not.

| Screen | Primary | Secondary | Actions | Status |
|---|---|---|---|---|
| Today | One picture, on its own mat's room | Why it is today's, or the wall it is on now; its label: who, what, when, one thing worth knowing; then the day's passages (§ Screen Inventory) | *Look closely*, *More about it*; *Hang these together*, *Walk through*; *Show me the whole*; *Keep*; open any picture | What stops a picture reaching a person, one word beside *Manage*, and nothing otherwise |
| Wander | The picture, in a room of its mat's colour; for a work not held, the neutral room until its picture is there, and then the mat that picture would have *(2026-12-24)* | Its label; under it five pictures it leads to, each with why, its title, artist and date, and *Yours* on those that are | Go through a door; *Hang…* or *Keep*; look closely; open the work; go back to any step of the walk, make a theme of it, clear it; start somewhere else; take words to Ask; open a topic or an artist | Whether more doors are still coming; that Wikidata did not answer, or that looking further did not work where it was this server that failed, where every door is theirs because of it |
| Walls | What each wall's screen is doing, from the server's `display_state` *(2026-10-08, `build-plan-display-state.md` Chunk 04)*, as a badge beside the wall's name *(2026-10-27)*: showing art leads with the work, large, under "On the wall now", and a picture the wall did not put there says "A picture {wall} did not put there"; a dark screen leads with the last-shown work, dimmed, or the next one, beside "Off since {time}", so the page says the screen is off once, in the badge; a wall in its dark hours is drawn in low light beside "Dark by schedule until {time}"; "Somebody is using the screen", "No screen" or "Not known", each with since when where known; a wall silent past three heartbeats says "Not heard from since {time} ({age}), so this may have changed. Its reading is on Status." and leads with the work it last reported | Title, artist, date and medium; what hangs (the theme, a work by itself, or "a selection of {n} works") and how it plays (every {interval}, in the theme's order, in the order chosen or shuffled; one work stays up); which wall; "No Player shows this wall" in the wall, with *Choose its Player…*, which opens the wall's *Edit…*, only when none does, and a display two Players report as the ▲ fault naming both, with *See Settings › Players*; in its *Edit…* dialog, *Where it shows*: which client shows it ("Shown by Hall Pi", the port only with `?debug`), "Assigned to…" with no screen detected or why that is not known, a report older than three heartbeats not known now, and which label outputs caption it *(2026-10-02 to 2026-10-15; moved off the card 2026-10-27, ruling 4)*; under the work, "Too small for {wall}: …" when it is too small for the largest screen its Player reported in the last week; "… so the wall is dark." when its theme puts nothing on it; the live scene above the walls, each wall's work, its picture and "{wall} is showing it.", "{wall} is waiting for the television to be free.", "{wall} has not shown it yet.", "{wall} is dark until {time}." or "{wall} cannot show it, so it shows its schedule." with the server's reason; under a wall while a scene shows there, "A scene shows {work} here until {time}. Skip moves the schedule beneath it, and the wall shows that when the scene ends.", its end the wall's own dark hours where those come first ("until the wall goes dark at {time}") | *Hang something else* (*Hang something* on a wall with nothing), where one press on a picture hangs it, and then *Put {theme} back* or *Take it down*, and *Play in order* where the wall shuffles a theme somebody arranged; *Skip*, *Remove…* (its dialog: *Take it out of {theme}* or *Keep it off every wall*), *Choose works* (a link), *History* (a link), *{n} works can't be shown here…* (a dialog listing each with why), open work and each of the next three; in its *Edit…* dialog, its name (*Rename*), its Player and screen (*Show it there*), its label panels (*Stop captioning*, *Caption it*), how it rotates (*Minutes each work stays up*, *Order*, *Set the rotation*), the shapes it shows (*Shapes*, *Tallest*, *Widest*, *Set the shapes*) and the mat (*Set the mat*), each confirmed in place, and *Delete…* *(2026-10-30, #391)*; under the wall's state, the server's `feed_notice` when its Player cannot read the feed; *Scene…* in the toolbar: per wall *Search your collection* and the works found to pick, *Remove* a pick, *Apply* with *Preview length*, *Hold*, *Discard*; once live, *Release* above the walls | Panel + TV health, quietly |
| Works | The works themselves, hung at their own shapes; each one's title, artist and date beneath it on the page's ground, never behind hover | How many, and what narrows them | See them another way (the five links); search; narrow by theme, by facet, by size against the minimum, by *Not on any wall* and by when last shown, which compose; take a word off; *Walk through*, which opens the viewer on the set as it is narrowed and ordered; *Select* mode (`core/selecting.js`, one model on every list), last on the toolbar's right after Sort and *Narrow*, in every view but True scale, its acts on the toolbar's left; while it is on, a press on a picture picks it and Enter on it still opens it; its acts are *Select all* — every work the narrowing matches, loaded or not — and those that hang the ticked works on a wall (*Hang…*, the ones a wall can show), add them to a theme or to a *New theme…*, remove them from the theme narrowed to, or archive them; opened by a wall's *Choose works*, it is already selecting, says above the toolbar which wall the works are for ("Choosing works to hang on {wall}…", with *Leave {wall} as it is*, which changes nothing and goes back to Walls), and *Hang on {wall}…* asks only whether, then opens Walls at that wall; the state is the address alone, so a reload or Back to it shows it again with its note, and the sidebar, Back to Walls, *Stop selecting* or any other way off it ends it *(2026-11-20, wave 2b chunk 57)*; opened by a theme's *Add works*, it is selecting for that theme in the same way, and *Add to theme…* opens on it; reach every work: Hung, By year and List load a page from the server as their end nears, with *Show more* for the keyboard, and Back from a work restores the works that were up and puts the one that was opened where it was in the window. On a phone, 390 × 844, the first work's title is on the first screen without scrolling, held by `arrt/tests/browser/test_keyboard_and_phone.py` | Under the page's name, *Works*, how many ("40 works by 31 artists"; "12 works" once narrowed, since the artists are counted over everything); how many are on the page so far ("Showing 25 of 2,003.") beside *Show more*; and what narrows them, a word each |
| Work | The picture, as large as the window allows, in a room of its mat; for a work not held, the picture Wikidata found, in a neutral room that takes the picture's own colour once it is there *(2026-12-24)*, else the first an image source answers with (2026-10-06), in the neutral one | Its label, which says "This may not be a picture of the work itself." where Commons files the picture as a photograph of something else (`image_doubted`), as the caption under such a picture does wherever it hangs, and no page opens on one *(2026-12-24, `build-plan-second-walk.md` Chunk 03)*; what the museum says of it, and who said so; how big it is beside a person; when it came and how it has hung; your note; what is like it, here and elsewhere, each with why; last and closed, where it came from. For a work not held, its holder with number, and *Where a copy might be found* (2026-10-06): one line saying how it stands, only when that changes; its finds; and, opened, a row per source as a glyph and a word (◌ Asking…, ● N found, ○ Holds none, ○ Holds this work but gives no size for it; not shown, ⊘ Holds a work by this title by another artist; not shown, ▲ Could not be asked; trying again in 10 minutes, — Can't look this work up). Its finds are best first, each with its pixels, fit, source and why a Get would keep it, six and then *Show N more* | On the label: *Hang…* on a wall (*Restore* in its place on an archived work, *Keep* on one not held), *Look closely*, *Add to theme…*, and under *More* *Edit…* (its commentary), *Change the mat…* (each choice shown on the room before *Use this mat* records it; *Ask for three…* is the one paid choice, carrying its tier), *Match on Wikidata…* (change the item or say there is none) and *Archive…*; *Allow on walls again* when kept off every wall (2026-10-07); Retry a failed fetch; write a note; open any fact, any work like it, or keep one that is not yours; for a work not held, also *Get this work* into a chosen theme, and the rest of its artist's work | The walls and themes it is on, or kept off every wall since when (2026-10-07); while the acquisition queue owes it a picture, where it stands there, in the picture's place; whether the note is saved; the picture's fit under *Where it came from*; for a work not held, that it is not in your collection, and whether it is on your Wanted list |
| Search results | The one picture the words name, large; else a wall of pictures, theirs first | Each work's artist and year; whose name the words are; what of a work of theirs matched | Open any result; *Keep*; *More about it* on the one named; open their matches in Works (*All N in Collection*); in *Select* mode, tick works of theirs to hang, add to a theme or archive, and others (or *Select all*) to get; *Ask about* when nothing at all was found | How many are theirs; whether Wikidata is being asked or could not be |
| Ask | The thread, newest exchange last; before there is one, a few things to say | Each reply's steps, its words, and a card for each work, artist and topic it named; for an arrangement of the collection it proposes, how the show runs, its groups with their years, how many works Ask placed itself, and which come last *(2026-12-29)* | Type, *Ask*, *Start over*; on a card, react, *Get this work*, or open it; on a proposal, name it, *Make this theme*, then hang it on a wall and put back what was there | Whether a reply is in flight, and what each cost |
| New arrivals | One picture waiting to be looked at, as large as the window allows *(2026-12-24)* | Its label, why it is here (a link to its Get), what Arrt is unsure of, and the scan's source and size; its scans side by side when there are several, each with whose it is, its size, how its colour differs (measured from the pictures), and *Arrt would take this one* | *Keep* (**K**; *Add to Wanted* where no copy was found, the words for that everywhere), *Pass* (**P**), *Look closely* (on ⋯ where no copy came), *Previous* and *Next* (**←** **→**), a scan (**1**–**9**), *Compare them in one place* (hold or press *Swap*, or **C**, at one zoom), *All together*; on ⋯, *How it was found…*, *Pass, and say why…*, *Turn this scan down…*, *Turn the keys off*. *Undo* (**U**) for 10 s, while the decision is held here and not yet sent, since the server takes none back. *All together*: *Select*, *Select all*, *Keep* and *Pass on* the ticked | What was last done, with *Undo* while it can be; the count, on the page's link alone |
| Queue | The Gets in flight, then the images being fetched: failed fetches grouped by cause, then the works in line | What each asked for, its state in words, and when; for a failed fetch, its cause once for its group with the group's count, and inside an opened group each work by title and when it tries again; a work is never named by its id | Open a Get; open a cause's works, open a work, Retry a cause's group (*Retry 3*, asked first over five works); a failed fetch is retried on its work's page | Which state each is in; a fetch's as glyph and word (◌ queued, ↻ fetching, ▲ failed, ▲ gave up, ‖ paused; failed and gave up share the glyph for a problem, and the word and the border tell them apart, `core/glyphs.js`) |
| History | What happened, as one sentence per event | When, as a readable date and how long ago | Filter by kind; open the work, theme or Get an event names | Older pages |
| Wanted | The works wanted | Why each is wanted, its Wikidata item, the Get it came from | Get again (picking a Wikidata item first where it has none), Forget (held for Undo), Get all again | No scan found, or *n* scans turned down, in words |
| Get | The Get's own sentence, for a finished Get from words its three counts, and its works under *Asked for* and *Also offered by <museum>*, each row with its picture; for a Get of chosen works, its review cards in place of the table | The tally behind the sentence, and the gate's price broken down, to the cent | Approve, decline, cancel, open a work, go to the review; for a Get of chosen works, everything Review offers on its cards | Which state the Get is in, and whether the watch is still live |
| Settings | Its pages, in order | One line on what each holds | Open a page | — |
| Taste | The judgments, grouped by kind | Sentiment, openness, and how the claim was derived, with the model's rationale for an inferred one | Correct, forget | Which claims the product inferred rather than was told |
| Players | Each Player by name, its status, and the walls on its screens; a display it and another Player both report, as a ▲ line naming both | Its screens (as *HDMI 1* or *Samsung Frame*, size, whether a screen is detected — "none detected (off or unplugged)", since a set switched off reads as unplugged; #274); its label panels (whether answering, size, the wall it captions); in its *Edit…*, when its token was issued | *Add Player…* (issuing its token, shown once); in its *Edit…*: rename, rotate the token (asks first), issue a first token, remove (asks first, naming the walls left without a Player and the labels that stop captioning) | The last report's age in words; no token, no report yet (waiting, not a fault), an unreadable report and no screens, each said |
| Watches | Each Watch's words and the server's sentence for where it stands | Its controls' values; this month's spend of what it may spend; when it is next due; its last Get; above the list, whether unattended work may run | *Add Watch*; each Watch's *Runs*, *Look for*, *How often* and *Monthly cap*, applied when changed; *Forget…*, which asks first | An overdue Watch's sentence carries the fault treatment |
| General | Each setting's label and its value, as the control that changes it, under its section's heading (*Unattended work*) | Its description; where its value came from (the environment, or when it was changed); under *Unattended work*, whether such work may start now, or why not, and this month's spent, allowance and left | Each setting's picker (a choice) or field (dollars, a model's name, the household's time zone, which reads *Not set* while empty), applied when chosen or when the field is left | A setting the environment locks: its value as text, and the variable that sets it |
| Sources | Each plugin by name, with the sentence saying what became of it | Its package and version, state, what it provides, the interface it was written for, its place in the order | None: read-only | A declined or failed plugin's reason; an unknown package or interface, each said in words. The sightings section: its hosts with their open works, and the claiming plugins with theirs |
| Review | The candidate picture | Title, artist, the scan's pixels (*3,840 × 2,604 px*; inches on a wall dropped 2026-10-02, back with per-wall geometry in wave 4) | Accept, reject, choose scan, ask better, enlarge the picture in place; once accepted or rejected, none of these but enlarging: the card says "Accepted. It is in your collection." with *Open it in Works*, or "Rejected. It will not be proposed again.", where the controls were, and its scans offer no choice (both verdicts are final; the owner, 2026-10-06) | Verdict, provenance, resolution, fit verdict word |
| Themes | The index: one poster per theme, its cover on its own mat. One theme: its title and words in the cover's room, then its works in order, large; in *Arrange*, all of them, small | A poster's title, count and walls; a theme's count; under a work, "Too small for {walls}" naming each wall hanging the theme whose reported screen it is too small for *(2026-10-09, `build-plan-wave-4e-schedule.md` Chunk 04)*, with the minimum's badge beside it in *Arrange*; what a theme keeps itself in order by, on its facts line, and under each work the school or subject it stands in, "placed by Ask" where its own record does not say so *(2026-12-29)* | The index: open a theme, create one (*New theme…*, from a name or from pictures). One theme: walk through it, hang it and take it down (*Hang on…*), and in *Arrange* order it by hand or choose *By year*, *By school* or *By subject*, which it then keeps itself in, name it, write its words, choose its cover, add works and take a selection out; make default, take down and delete (*⋯*) | Which walls it hangs on; whether it is the default, in words ("Works you keep join it") |
| Artists | The artist: on the index, every held artist by surname, as posters or a table; on one artist's page, a large picture of theirs, then their works here, hung, then the rest of their work as pictures | Life dates, nationality, Wikidata's description and movements; each listed work's year; the collections holding their work | Open an artist; in *Select* mode, the one model every list shares, tick held works to hang on a wall (*Hang…*; only their held works with a picture are sent), add to a theme (a *New theme…* included) or archive, and listed works not held to get, or *Select all*; react (*More like this*, *Not this*, *Tell me more*); walk through all of theirs in the viewer; *Keep* a listed work; open any work; open a similar artist; change the Wikidata item or say there is none; with no item, choose one of Wikidata's people of that name (*This is them*); at `#artist/Q…`, link a library artist of that name (*Link them to this item*); with no works listed, *Ask for their work* | A listed work says when it is on the Wanted list, waiting in New arrivals or already here; whether Wikidata answered; for an artist not held, that nothing of theirs is held |
| Topics | Your topics by kind, each a picture and a name; then the centuries and movements offered whether or not held; then your artists | How many of your works are in each | Open a topic, held or offered, or an artist; find any other topic by name | Whether Wikidata is set up, said when it is not |
| Topic | A large picture of it beside its name; your works in it, then the works Wikidata lists for it | Its kind, description, how many you have and its Wikidata item; each listed work's maker and year; each artist's life and how many of their works have an image | Wander from its picture; open a held work, a listed work, a maker or an artist; *Keep* a work not held; show it as a list, where in *Select* mode, the one model every list shares, tick held works to hang, add to a theme or archive, and unheld works (or *Select all*) to *Get*, *Add to* defaulting to a theme named after the topic | Each listed work marked by § A work's mark (○ reading *No image known*); each artist ● where the library holds them; whether Wikidata answered, per section |
| Status | What needs attention (the server's troubles); each wall's display state and report; each Player's state and its outputs'; the failed fetches; sources, Watches, kept pictures, backup | — | Each trouble a link to where it is mended; *Activity › Queue* from the failed fetches | The whole screen is status |
| Spend | The month's total in the server's sentence, first; the calls whose cost is unknown, apart from the rest; what it was spent on; the Gets that spent it | Every older month | Each Get a link to its page | The whole screen is a ledger; no act, no limit to set |
| Tasks | Each job's outcome and what its last pass did | When it runs, its last run and how long it took, its next run | None: read-only | The whole screen is status |
| Logs | The newest lines, newest first | The count held and the bound; under `?debug`, each line's fields | The level links | The whole screen is a record |

**"Remove" is the wrong word for a *work*, and that control must not use it.**
`Artwork.status` is `accepted` or `archived` and restoration is permitted — **there
is no delete of a work in this product**, and `api-contract.md` § The routes the
interface design requires records why a delete route was not written. A button
labelled *Remove* promises the work is gone; the work is in fact still in the Library,
still restorable, and merely out of circulation. The label is **Archive**, its
undo is **Restore**, and the confirmation says which of the two it is doing. This
matters beyond wording: a curator who believes removal is destructive will
hesitate over an action that is cheap and reversible, and one who discovers the
work is still there will trust the next confirmation less.

> **Scoped to works deliberately, because this product does delete other things.**
> The Theme row above carries a `delete` control and `api-contract.md` designs
> `DELETE /api/themes/{id}` and `DELETE /api/affinities/{id}`
> (`DELETE /api/conversations/{id}` too, until conversations stopped being stored
> on 2026-10-09). An unscoped "there is no delete in this product" would read as
> forbidding all of them — the over-claiming shape this repo keeps a
> rule about, arrived at while fixing its mirror image.

**Archiving a work that is in the active theme takes a picture off the wall**, and
the confirmation says so.

> **Corrected 2026-08-12, while building it: it takes the picture off the wall at
> the next manifest build, not at the moment of archiving.** Nothing in the archive
> path republishes a manifest — only activation and sync do — so a work archived
> while hanging stays on the television until something rebuilds. The confirmation
> therefore says the room "loses it at the next manifest build", which is the true
> sentence and a longer one.
>
> The alternative was to make archiving republish, and it was rejected on the
> precedent that Library-side tidying does not reach across the plane boundary —
> the same reason `clear_wall` does not. **That is a defensible ruling and it
> leaves a real gap**: a curator who archives the picture they are looking at will
> still be looking at it.
>
> **The operator ruled on that gap on 2026-08-12 (Brooks): the picture may stay up,
> on the condition that some path exists to push the update, however clunky.** The
> condition is met, and by a path that is not clunky at all — **re-hanging the same
> theme on the same wall from the Walls screen.** `activate_theme` writes the
> assignment and syncs unconditionally, so hanging what is already hanging
> republishes; the sheet on Walls lists every theme including the one up, marked
> *hanging now*, so nothing filters the act out. `screens/theme.js` is the one that cannot do it: it offers a
> hang button per wall the theme is *not* on, which is right for its own screen and
> means the republish path lives on Walls alone. A later change that makes the
> sheet on Walls skip the hanging theme would silently remove the only path this
> ruling rests on.
>
> So the archive path still does not republish, and the plane boundary still holds:
> a Library edit does not drive a display, and the curator who wants the wall to
> catch up performs a display act to make it. `architecture.md` records that archiving removes a work
from the manifest and leaves it in the theme, with `archived` the first of the five
exclusion causes — and calls that silence "precisely this product's characteristic
failure". Flow 6 already requires activation to name its consequence in
those terms; archive reaches the same room by a quieter route and inherits the same
rule. `GET /api/manifest?theme_id=` evaluates a theme's exclusions without writing,
so the confirmation can state the consequence rather than predict it.

> *Superseded 2026-10-08.* The archive path republishes now. Programming's
> reconciliation (`re-architecture.md` § Seam 1, wave 2) takes a work the Library
> refuses off every published manifest that carries it as the Library announces
> the change: removals republish, additions wait (the operator's ruling of
> 2026-09-30, `tests/unit/test_reconciliation.py`). So the archive confirmations
> say the room loses the work *now*, and no longer offer re-hanging as the way to
> make it catch up. The rule that the confirmation names the rooms still holds.
> *(Additions stopped waiting on 2026-10-10, the owner: a restore or an undo puts
> the work back on every wall whose hung theme holds it as it lands, and the
> restore confirmation says so, offering no remedy.)*

**A screen states a fact once.** The Work screen carried the movement twice — as an
eyebrow above the title and as a row in the facts list three lines below — which
is not merely redundant: two copies of one fact invite the reader to look for the
difference between them, and one of the two will eventually be the one that goes
stale. Where a fact has a labelled home, that is its only home; the eyebrow slot is
for something the labelled list does not carry, or it is empty.

**An annotation must not outrank its subject.** A qualifier — a provenance mark, a
derivation note, a count — is read *after* the value it qualifies and should be
quieter than it. Where the qualifier applies to every row, it is a footnote under
the block rather than a mark on each row.

**What is recorded and what is shown are different questions**, and the Work screen
answers the second. Two consequences, decided 2026-08-10:

- **The mat shows its colour and nothing else.** `MatColor` keeps the method and
  the date it was derived, and must — that record exists so "the new model picked a
  worse colour" stays answerable and reversible, and because the engine's silent
  fallback to a darkened dominant colour would otherwise be invisible in the data.
  But that is a *diagnostic* question asked rarely, and putting its answer on every
  work's label is putting the audit trail where the label goes. **Nothing here
  reduces what is stored.**
- **Label geometry is not shown, because it is not a property of the work.**
  `data-model.md` already settles this — "panel geometry is in neither store; it is
  configuration both planes read" — and a label is rendered to whatever panel is
  asking, whenever it asks. A per-work label resolution was a fact this artifact
  invented, and it contradicted a recorded decision. Only the artwork rendition,
  which *is* a per-work artefact, remains.

**Five ways of seeing Works, each answering a question** *(2026-12-24,
`build-plan-art-first.md` Chunk 07)*. The address holds which, so a link, a reload
and Back land on it; what narrows the works, and their order, go from one to the next.

- **Hung**, the one the page opens on, at any size of collection: *what do I have?*
  Pictures at their own shapes in full rows (`core/hang.js`), a quiet caption under each.
- **True scale**: *how big are they?* One long wall that scrolls sideways, every work
  whose size is recorded drawn to one scale with its middle at 150 cm, somebody 170 cm
  tall standing in front, and each size said on the floor beneath. Big and small hang
  side by side, on purpose. A sculpture stands on the floor, or on a plinth, only where
  its medium leaves no doubt. How many works have no size recorded is said in one line.
- **By year**: *when is it from?* A heading for each decade since 1800 and each century
  before, what is missing between two of them said in a few words ("Nothing from the
  1940s"), and the works with no year last. A date that gives only a century stands
  under that century, one since 1800 before the decades it could be any of.
- **By colour**: the same works under the first colour of their palette, each colour
  hung on a ground of it, so the page shifts as it is walked down.
- **List**: a row per work, title, artist, date, medium, and what stands between it and
  a wall (archived, too small, no size known). For putting things in order.

*Until then there were three densities, `?density=`, one of which was chosen by how
many works there were; `density=table` still opens the list, and the others Hung.*

**Every library picture shows the work itself at its own aspect** — Works in every
view, the Artist and Topic pages' held works — and never a mat, which
is the wall's (ruling 7 of 2026-10-07; since wave 4g each wall's Player draws
it, so no surface on the server shows one). A tile carries a badge only where it
is news: archived, or a scan below the quality minimum; hung in Works, only
archived, its size being the list's and *Narrow*'s to say. Meeting the minimum
draws no badge anywhere (the owner, 2026-10-08).

The view, the sort and what narrows the works are part of the addressable state;
whether *Narrow* is open is kept on the entry in the browser's history, since it is
how the page is held and not which works they are.

## Screen States

Empty, loading, populated, error — assessed for every screen, because the built
surface has good error handling (`role="alert"`, announced not merely coloured) and
almost no considered empty states.

| Screen | Empty | Loading | Error |
|---|---|---|---|
| Today | No work holds a picture → one room: what Arrt is, in a sentence, "Keep one to begin, or find another." (Discover), and the day's finds as pictures to begin with, each with a *Keep*. None to show (the server is still gathering, cannot say, or Commons lets not one of them load) → the sentence stands large with *Find a first picture* (Discover), and what is being gathered arrives by itself *(second walk, 2026-12-24)*. This page is a welcome and not the shape an empty list takes (`emptyState`). One work → "Something to hang beside it" and *Look for another*. A passage with nothing in it is not on the page | "Loading…" until the day arrives, then the picture's place at its own shape before it loads. The finds load after the rest, in a place held open for them; while the server gathers them, one line says so and they arrive by themselves | The day's refusal, in the page's error banner. The finds' own → one line in their place; left out where only whoever runs the server could mend it (no registry configured, nothing to go on). A find whose file is gone from Commons is not hung, and one of the first page's, whose place is held before it loads, says *No picture* there; a part whose picture will not load is not asked about |
| Wander | No picture held and none found today → "There is no picture to start from yet", with Topics and Ask. A picture nothing leads from → "Nothing leads on from this picture yet", with *Start somewhere else* | The picture and the library's doors at once; each place left for Wikidata's says *Looking further…* until it is filled, and goes if nothing can fill it. A step draws from what its door already said | An address naming nothing held, nothing Wikidata has, or a work Wikidata did not answer about → which of the three, with *Start somewhere else*. Wikidata silent → the household's own at all five, and that said; this server unable to ask it → the same five, and that looking further did not work, with Wikidata not named. What is like it unreadable → doors from the household's works by what their labels share. Topics, artists or Ask unreadable → that part left out. A way in that Wikidata was asked to picture and did not answer about → its name in the picture's place, with "Wikidata did not answer" |
| Walls | Nothing hanging on a wall: name the reason (no active theme / empty theme / its Player has not reported or has gone silent) and offer the fix for that reason specifically. No wall at all, the first page a new household sees here → "No wall yet", what a wall is in a sentence, and *Add wall…*, in an outline where a screen would hang. No Player showing a wall → the *No Player yet* badge (a setup step, no fault's colour, and nothing on the masthead or the System badge) and "No Player shows this wall yet." beside what hangs there; the first such wall on the page says what a Player is ("A Player is the small computer behind a screen in your home that shows what hangs here."); *Choose its Player…*, which opens the wall's *Edit…*, or, with no Player added yet, so none to choose, *Add one in Settings › Players* *(second walk, 2026-12-24)*; and, when a Player holds a token and has not reported yet, one line saying it has not and that its screens can be chosen once it does. A wall whose Player has not reported, or whose report cannot be read, says that once beside a link to Status (a report that cannot be read says why, from the walls answer's `report_problem`: "{wall}'s last report cannot be read: {problem}. Nothing confirms its Player is showing it." *(audit wave 3)*) ("{Player} has not reported for {wall} yet, so nothing here can say what is on it"), never beside a second notice that says the wall shows nothing. Nothing hung → "Nothing is hanging here" in the wall, with *Hang something*; where a Player shows it, "A wall goes on showing what it was showing until a theme is hung." A display two Players report → the ▲ fault naming both, with *See Settings › Players*. No scene → the *Scene…* dialog says "Pick a work for each wall to show them together, for a while or until you release them." with each wall's search; nothing found → "Nothing held matches “{words}”."; nothing above the walls. No theme to hang → in the sheet, "No theme has been created yet." with *Create a theme*, over the single works; none found → "Nothing with a picture matches “{words}”." | The frame, then the image | The walls cannot be read → "The walls could not be read — {why} — so nothing can be said about any wall." A wall's report that cannot be read, or a status reading that says nothing of it → say that nothing here can say whether its Player is showing it; never a guess. A client listing that does not arrive → *Where it shows*, in its *Edit…* dialog, says its output and that its client's name could not be read. The scene not readable → above the walls, "This page could not read the scene, so it cannot be shown or changed here. Reload to try again.", and the walls stand; the work's picture does not come → "Its image could not be loaded just now." in the frame; the collection cannot be searched in the sheet → why, there, and its themes stand; a pick refused → the server's reason beside that pick, the wall's other pick kept. A placement in its *Edit…* the server keeps but cannot confirm (a display two Players report, or none reports now) → the server's `notice` in that section, the dialog left open to read it *(2026-10-29; Settings › Players said it until ruling 7)* |
| Works | **Three different empties.** No works at all → an invitation into Ask. No works *matching the filter* → the filter, and how to clear it. **Filtered to one artist and holding none of them** → say so as a normal state and offer the search (see flow 1). Conflating the first two tells a curator with 3,000 works that they own nothing; conflating the third with the second reports the expected result of following a suggestion as a failed query | "Loading your works…" under the page's name on arrival, and no placeholder: a work hangs at its own shape, which nobody knows until it is here. After that the works up stay up until the next are here | Partial page: show what arrived and say what did not. A choice that cannot be answered leaves the works that were up |
| Work | n/a. For a work not held: Wikidata has no such item → "Wikidata has no such work", with the QID | The room is held at the picture's own shape. **A work not held opens at once on what the picture that was pressed had on it** *(2026-12-24)*: that picture, its title, artist and year, *Keep* and *Look closely*, and a line saying that Wikidata is being asked for the rest; what comes is added, and the picture neither moves nor is drawn again. Opened by its address, with nothing known, it waits in the shape of the room, a place for the picture and one for the label. *Like it, in your collection* and *Elsewhere* each hold a row's place and say what they are doing until they answer; nothing above or beside them waits | Named per missing part, in its own place: a life, a relation or a work's neighbours that could not be read says so there, and *Elsewhere* says whether Wikidata is not set up, could not be asked, or had nothing to go on. A note that did not save says why, keeps its words and tries again; one longer than the server keeps (4,000 characters) says so and waits to be cut. A picture on record whose file is gone says that, and not that none has come. A commentary the server refuses (longer than 280 characters) is said beside *Edit…*'s *Save*, with "Nothing was changed.", and the dialog keeps the text. *Ask for three…* refused (the model offered nothing usable, or could not be reached) is said beside it, and a pick from an offer that has expired is refused beside *Use this mat*, saying to ask again. For a work not held, Wikidata not configured or not answering is said in a sentence, on the work's label where the page opened on what was pressed, and its *More by* section says so on its own. Its *Where a copy might be found* (2026-10-06) says, in its one line, "No image source holds a picture of this work now." once every source has answered with none ("No image source that answered…" when one could not be asked), that a Get is already asking when one is, that no image source is configured, or that the sources could not be asked just now; the room says *No picture* until a find arrives |
| Search results | No words → a note to type in the search box. Nothing found → "Nothing was found for "…"." with *Ask about* (fills in Ask, starts nothing); artists or topics and no work → "No work was found for "…"." | The page is hung whole if Wikidata answers in 0.9 s, or in 2.5 s where nothing of theirs is what the words name, so that the work named leads; the line under the name says meanwhile that Wikidata is being asked. If not, theirs is hung without it, the line under the name says that Wikidata is being asked, and what comes is added below: nothing already hung moves, and the foot waits, since it would only be pushed down | The library's refusal in the page's error banner; Wikidata off, down or asked for too few letters said in the line under the name, what is theirs left standing; their topics or Wikidata's, when they could not be listed, said at the foot |
| New arrivals | A work no copy came of → the picture that was pressed, as Wikidata has it, and that no copy was found; these come after every picture there is to look at *(second-walk Chunk 01)*. Nothing waiting → "Nothing new has arrived.", what would, and the ways on to Today and Discover. After the last is judged → "That is everything. Thank you for looking.", with *Undo* while it can be and *What you kept* as a small hang. Where some could not be read, or the listing left older Gets out, it says that and never that this is everything | The first Get's pictures as they come, the others joining behind; a scan strip keeps its place while it is read | The listing's refusal, in the page's error banner; a Get that could not be read, said at the end with *Try again*; scans that could not be, under the picture, which can still be judged; a decision the server refuses brings its picture back and says why; a picture that will not load says so in its place |
| Queue | No Get in flight → say so, say what would appear here, and offer Ask. Over a truncated listing it says what it checked, since an older Get may still be at the gate. No image owed → "Every accepted work holds its image". An opened cause no work holds any more → says the queue tried them again | Nothing until both listings arrive, then the headings and the tables together | The request's refusal, in the page's error banner; a paused acquisition queue is not an error, and is said above its works with its remedy |
| History | Nothing recorded → say what it records and that nothing before it began is; nothing of a kind → say so | Nothing until the listing arrives, then the heading and the list together | The request's refusal, in the page's error banner |
| Wanted | Nothing wanted → say so, and say what Wanted holds (works wanted that have no acceptable scan: a Get found none, or the scan was turned down), never the clicks that put one here *(2026-11-19)*, with a way to New arrivals | Nothing until the listing arrives, then the heading and the table together | The request's refusal, in the page's error banner; Wikidata off or not answering is said in the picker, with *Get without an item* still offered |
| Ask | No thread yet → the box, empty or holding the words *Ask about* handed over, with its line under *Ask*, and up to four things to say, made of what they hold and like, or three examples where that cannot be read or is nothing yet (`core/moods.js`, `EXAMPLES` in `core/asking.js`), each filling the box and sending nothing. No key → the box and *Ask* disabled beside one line saying Ask needs a key, and no examples; the search box offers no *Ask about* either, and a send the server refuses for want of a key (a page left open across a restart) lands on the same page, said once as a refusal *(2026-11-19)*. A reply still running when the page opens → "Still answering what you last asked", *Ask* held until it ends, then the page fills in | Per-reply, in the thread: a line per step as it starts, ✓ or ✗ as it ends, the words as they arrive | A reply that fails or reaches the step limit says so in its own place in the thread, keeping what it had written; asking again is a new reply. A thread the server has forgotten is replaced by an empty one |
| Get | n/a — a Get always has a status, and "no works yet" is a populated Get in `resolving_works` | The sentence first, then the work table filling in beneath it without moving it | **The watch says whether it is still watching.** A blip is reported and retried; after five consecutive failures it says it has given up and to reload, because a page that stopped polling silently is indistinguishable from a live one |
| Review | No candidates: which of the four kinds of nothing (Q12) | Per-card | Per-card, so one bad candidate does not blank the grid |
| Themes | No themes → "No themes yet.", and that one begins with pictures or with a name. A poster for a theme with works and no picture yet says so, beside its count; with no works, "Nothing in it yet". A theme with no works offers *Add works*, which leads to Works; with no picture among them it opens with no room and no *Walk through*; with no words it invites some. *Hang on…* with no wall → says so in the dialog | Nothing until the theme's own answer, then the page together; where it hangs is filled in when the listing arrives, which only *Arrange* waits for (the themes its works can join); a long show 60 works at a time | A refused move beside its picture, the order put back; a refused title or words beside its field, what was typed kept and *Done* not taken; a refused delete (hanging, or the default) or default beside *⋯*; a hang refused before any wall changed beside *Hang on…*, the page left as it was; one refused after a wall had changed in the failures line above the page, naming the wall it stopped at, the page repainted to what did change; a listing that failed costs the line it would have filled |
| Artists | No artists → say that accepted works bring them, and offer Ask. On one artist's page: no work in circulation → say so; **Wikidata's half has four states** (answered; the artist is not matched; no registry configured; Wikidata could not be asked), each said in a sentence in that section; not matched lists Wikidata's people of that name to choose from, unless the curator said there is none (said so instead) or Wikidata could not be asked who they might be (said so); answered with no works listed offers *Ask for their work* | An artist not held is named at once, with their years, when the link that was pressed said them *(2026-12-24)*, beside a place for the picture; opened by its address, the page waits in the shape of the room. The library half first; *Their other work* and *Similar artists* hold their places and say *Asking Wikidata…* until each answers, and nothing above them waits | The library half's refusal in the page's error banner; the registry's failure only in its own section, the library half left working. An address naming no artist → "That artist is not here", and a way to all artists. At `#artist/Q…` the registry half is the page, with the same states in its own section under the header |
| Topics | No work in a topic yet → say that a work's topics are read from Wikidata once it or its artist is matched, once, and list only the offered centuries and movements under their kinds; a kind with none held → say so under its heading, above what it offers. Wikidata not set up → say so in the household's words, naming no setting (Settings › Sources and Status name `WIKIDATA_USER_AGENT`, as the operator's pages), list what an earlier configuration recorded, and offer no search. A search finding nothing → say Wikidata has no topic by that name | Nothing until the listing arrives; each picture's place is its size from the start, and says *No picture found* or *Wikidata did not answer* where none came; a search's section, above the listing, says *Asking Wikidata…* until it answers | The listing's refusal in the page's error banner; the search's failure in its own section |
| Topic | None of your works in it → "You have nothing of it yet" beside its picture, and in *In your collection* as a list; no picture of it known → said in the picture's place; Wikidata lists no works or no artists → said in that section | The head and *In your collection* first, the picture's place saying *Finding a picture of it…* where none of theirs can stand in it; *Representative works* and *Artists* each say *Asking Wikidata…* until they answer, nothing above them waiting; *Representative works* then lists the works with *Still asking Wikidata who made them…* until the makers' answer, and a stream that ends short of it is said as Wikidata not answering | An address that is not a QID → "That is not a topic's address", and a way to all topics; Wikidata not configured, without the item, or not answering → a sentence in the head and in each registry section, the library half left standing |
| Settings | n/a — its pages are fixed | Painted at once; it reads nothing | — |
| Taste | No affinities yet → what would create some, under the help that names every way one is recorded | — | Inline |
| Players | No Player → "No Player is recorded yet.", saying a Player's wall is set in that wall's *Edit…*, with *Add Player…* in the toolbar. Per Player, each its own words: no token yet (admitted nowhere), waiting for its first report, a report that cannot be read, a report too old to speak for now, no screens reported, no label panel reported | Nothing until the listing arrives | A refused rename beside *Rename* in its dialog, the dialog left open; a token that could not be issued, or a removal refused, as a sentence above the table |
| Watches | No Watch → "No Watch is written yet." and "Write what to look for above, and Arrt looks for it on its own, leaving what it finds in New arrivals.", with *New Watch* above it | Nothing until the listing and the unattended standing arrive | Either read's failure in the page's error banner; a refused write beside its control, which returns to the value it had |
| General | No setting declared → say so, and that the server's list is empty | Nothing until the listing and the unattended standing arrive | Either read's failure in the page's error banner; a refused change beside its picker or field, which returns to the value it had |
| Sources | No plugin installed → say so, and that a package installed without its entry points is the likely cause. No open work with a page no source reads, or none a source claims → one muted line under that part of *Pages no source reads* | Nothing until the listing arrives | The listing's failure in the page's error banner; a failure of the sightings count alone leaves the plugins standing and says in the section that the count could not be read |
| Status | n/a — every observation has a value, and "has not reported yet" is one of them | Per observation, so a slow reading does not hold the other two | **A reading that cannot be had is an observation, not a failed page.** This screen's subject is failure, so rendering an error over it would hide the thing it was opened to show |
| Spend | "Nothing has been spent this month." beside the month's own "$0.00"; an earlier month listed only if it spent something | The page's name, then the months once read | The months could not be read → the server's reason in the error line, and no total is guessed |
| Tasks | "No background job runs on this server.", and that each starts when its deployment asks for it | The page's name, then the jobs once read | The jobs could not be read → the server's reason in the error line, and the page says only that it could not be shown |
| Logs | "Nothing has been logged since this server started." (or nothing at the level chosen) | The page's name, then the lines once read | The lines could not be read → the server's reason in the error line; a level the server does not know is refused by name |

**The loading state's job is to not move.** What stands in for a thing occupies its final geometry.
The built client has already been bitten by layout that reflows as images arrive
(`project-preferences.md`, the browser-suite row — every image tile taking the
shape of its own picture), and a grid
of art that jumps while it loads is the opposite of the identity.

**One state rule that is not in the table:** a poll must never move focus. This is
a recorded defect from the built surface (`project-preferences.md`, the
browser-suite row; also in `change-log.md`) — a two-second poll stole focus on the one
screen with a decision on it — and it binds every live region here, of which this
design adds several.

## Boundaries

What this interface does **not** include, stated so the absences read as decisions:

- **No accounts, login, roles, or sharing.** One operator (`data-model.md`).
- **No editing of artwork metadata.** Titles, artists and dates come from the
  source and are the label's evidence; a free-text override would make the physical
  label unfalsifiable against the Library's record it cites. **The commentary is
  not metadata** *(backlog wave 2, 2026-12-22, #126)*: it is the curator's own
  line on the label, written for the wall and fetched from nowhere, as the mat is
  their own choice (the amendment below), so the Work page's *Edit…* writes it
  and this boundary does not bar it.
- **No in-browser image editing** — no crop, no colour adjustment, nothing that
  paints on the picture. The mat engine is the product's hardest-won logic and the
  interface does not reimplement it. **What a mat may never be is unrecorded**:
  every mat the Library holds says how it was arrived at.

  > **Amended 2026-08-18, ruled by the operator, on #91.** The clause used to read
  > "no manual mat override beyond re-deriving it… a hand-placed mat would have no
  > recorded basis". That reason was false when it was written and had been since
  > before the artifact existed: `MatMethod.MANUAL` is in `records.py`'s enum and
  > `art_catalogue(action='set_mat_color')` already writes it, so a hand-picked mat
  > has always carried a recorded basis. The boundary now names the property it was
  > reaching for — a recorded method — instead of the actor. Its only actual effect
  > was to forbid the curator what an agent could already do, which is the defect
  > #91 was filed about; the presets it blocked were settled with the operator on
  > 2026-08-05 and refined on 2026-08-10 against measured evidence.
- **No mobile-native app.** Responsive web only.
- **No TV-facing or panel-facing screen here.** Those surfaces have no interface by
  requirement — they are the artwork and the label.
- **No onboarding flow.** A single expert operator who built the thing; a first-run
  wizard would be the condescension `product-brief.md` warns against. The empty
  states carry the work an onboarding flow would otherwise do.
- **No offline mode.** The server is a LAN service on the household NAS, as it
  has been since wave 3 (`re-architecture.md`); it was a loopback service on the
  wall's Pi before.

> **Direction changed 2026-09-30 — see `re-architecture.md`. One item above is
> still open**, with no wave: the server's move to the NAS has landed, and with
> it the offline-mode item's premise (above).
> - **Metadata editing.** The re-architecture sends factual corrections ("that's
>   an eel, not a snake") to the Library through this UI. That is a **facet**
>   edit, not the title, artist or date edit the metadata item forbids, and the
>   facet's `derivation` is what keeps it honest. Whether the item above should
>   say so explicitly is open for the operator. Until then, facet editing is not
>   designed.

## Status — what this artifact is waiting on

Recorded here rather than only in a session handoff file, because a handoff file is
session-scoped and these obligations are not.

**The plan exists: `build-plan-curation-ux.md`, written 2026-08-12.** This row
used to say no build plan referenced this artifact, and that the work waited on
Chunk 13A resolving. **The operator lifted that gate on 2026-08-12** and directed
that the plan be independent of the display-plane chunks. It is: 13A and 13B are
blocked on a television and a panel, this work is blocked on neither, and queuing
it behind hardware bought nothing but delay. `build-plan.md` stayed the
`active_build_plan` pointer until 2026-09-30, when it was archived as superseded
by `re-architecture.md` (`archive/build-plan.md`).

| What | Owed to | State |
|---|---|---|
| The routes this design needs: text search and facet counts, theme rename and delete, work **archive** (not delete), the conversation surface, the taste surface | `api-contract.md` | **Amended 2026-08-11** — § The routes the interface design requires. The set and the rules are fixed; field-level shapes belong to the chunk that builds each. The two decisions that section held open for the operator were both taken the same day: deleting an active theme **refuses**, and taste **does** earn an MCP tool — `art_taste`, designed in that artifact's § `art_taste`. Nothing on this row is open |
| `accessibility-spec.md` | the human-interface artifact set | **Written 2026-08-11.** It is *not* the browser-only codification this row used to describe — `design_decisions.accessibility_approach` records two surfaces with different profiles and says the important one is the physical label, so a spec scoped to this artifact's screens would have covered the lesser half |
| The revised palettes | `app.css` and `test_design_tokens.py` | **Landed 2026-08-12.** In the stylesheet, read by the test, governed. The status tokens and the scrim are the exception until a rule consumes them — see the token row in `project-preferences.md` |
| Conversation deletion's effect on derived affinities | `security-model.md` | **Closed 2026-08-12** (issue #118). Ruled: deletion does not flow to what was derived — the turns go, the affinities and the spend rows keep their judgment and lose their citation. Written in `security-model.md` § Deleting a conversation, which is the authority; two derived consequences landed in `data-model.md` and `api-contract.md` |
| Multi-display: `TvBinding.artwork_id` uniqueness, and one-active-theme-per-wall | `data-model.md` | **Closed 2026-08-12.** Both ruled — see § More than one wall for the answers and what they changed underneath. New **Wall** and **ThemeAssignment** entities; `Directive` stops being a singleton |

## Open questions

- ~~**Deleting a conversation must have a stated effect on the affinities derived
  from it.**~~ **Closed 2026-08-12 — the first of the three candidates.** The
  affinities are orphaned: they keep the judgment and lose the provenance. The rule
  is in `security-model.md` § Deleting a conversation. Kept rather than deleted
  because the *second* sharp half was found while answering the first and is not
  obvious from the outcome: `SpendRecord.conversation_turn_id` is the same
  question asked about money, where the reason to orphan is not "the judgment is
  worth keeping" but "a ledger must not change retroactively".
- **Whether Review needs its own density control.** Judging wants maximum picture;
  a run of 40 wants an overview. Deferred until a run is large enough to hurt.
- **Where the re-architecture's new objects live on the surface** *(added
  2026-09-30; see `re-architecture.md`)*. Each needs a home that satisfies the
  navigation norm: where its *arr precedent puts it, as a page inside an
  existing section rather than a section of its own:
  - **Watches** follow Radarr's Lists under Settings, and what they find goes
    to New arrivals, each card naming its Watch. *(2026-11-09: Wanted › Missing
    withdrawn, `build-plan-watches.md`, which designs Settings › Watches. Changed 2026-09-30 with the *arr
    amendment. The earlier answer was under Discover, as the standing form of a
    run.)*
  - **Programming tags** belong on Works and Work, beside the facets they
    are deliberately distinct from.
  - **Smart-theme rules** belong on the Theme screen.
  - **Watch spend** belongs on the status indicator. *(2026-11-09: built on Settings › Watches instead, each Watch's month beside its cap. The indicator names troubles only, by its own rule (`core/status.js`), so it says an overdue Watch and a spent allowance holding one, and not a figure, `build-plan-watches.md`.)*

  None is designed but Watches (Settings › Watches, 2026-11-09). The screen tables above will need rows only if one of them
  turns out to be a screen rather than a panel on an existing one, and
  `tests/preferences/test_screen_tables.py` will hold that to `app.js`.

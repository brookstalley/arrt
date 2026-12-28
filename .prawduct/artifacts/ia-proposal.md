# Information Architecture — a proposal from the scenarios

**Written 2026-10-01, at the owner's request: "Without preconceptions from what
we've already built, build a strong IA story for the app."** It is derived from
`user-scenarios.md` and from measurements, and it looks at the built screens only
in § Against what is built. **The owner ruled on all of its decisions on
2026-10-01** (§ Rulings), and the body below is revised to match.

> **Status, 2026-11-19: this is the record of a proposal, most of which is built.**
> `information-architecture.md` was amended from it, and its tables carry every
> ruling below that has been built; **where the two differ, the tables win**, and
> this file says, section by section, what superseded it (a *Superseded* note
> under the heading). The rulings tables are the owner's words and stay as ruled.
> Two names changed by the owner's rulings of 2026-11-19: a person reads **theme**,
> never *playlist* (the one `playlist` the contract carries keeps its name), and the
> household's holdings are **the Library** while the screen that lists them is
> **Artworks**; the section the map below draws as *Library* is built as *Artworks*.

## The story

**Arrt is a music library for paintings, with the walls as its rooms.**

- **The artist is the centre**, as in a music library. Of the six scenarios about
  finding something (S1–S5, S11), four are phrased by artist: S1's "the Dalí", S3,
  S5 and S11.
- **Everything that exists can be browsed for free.** Owning is a state a work is
  in, not a different part of the app.
- **There is one door that costs money: *Get*.** It is always explicit and always
  priced before you press it.
- **Walls are rooms you hang to**, the way a music app plays to a room. Hanging
  for a duration, after which each wall goes back to what it showed before, waits
  for wave 4's schedule (ruling 6).

The *arr precedent is **Lidarr, not Radarr**. A film has no creator page that
organises a body of work, so Radarr is built around single items. Lidarr's
artist page lists every album the artist made, each marked complete, missing or
unmonitored. It decides that by comparing the tracks held against the album's
total (read from Lidarr's source, `frontend/src/Artist/Details/AlbumRow.js`,
2026-10-01). Paintings are organised the way music is: by creator, with a
registry the world keeps and a Library the owner keeps.

## Principles

Each is derived from scenarios or measurements, and each is a decision the owner
can reverse.

**P1. One world; owning is a state, not a place.** Search results, artist pages
and work pages show works whether they are held or not, each marked with its
state (§ States). The scenarios that cross layers (S2, S3, S4a, S5, S11) are the
ones a two-place design serves worst: the curator has to decide which place to
look in before they know the answer. The earlier reason for splitting was cost,
and cost applies only to getting. *Exists* and *Seeable* are free:
`user-scenarios.md` § Four layers, and the 16th-century measurement below.

**P2. The artist is the hub.** An artist page answers S3, S5 and S11 in one
place. It shows what you hold, what exists, what can be seen, who is similar, and
whether you like them.

**P3. Pay at one door.** Getting is the only act that costs money or takes
minutes, so it is one control with one shape everywhere. Select works, from any
page, press **Get**, see the estimate, confirm. The open-ended intent ("American
modernists") is the same door reached by asking (§ Ask). Browsing, searching and
looking never spend.

**P4. Walls are rooms.** Hanging works like playing music to a room. It takes any
set: a theme, an artist, a selection or one work. You choose which walls (one,
some or all). **The duration half waits for wave 4** (ruling 6): until then a
hanging lasts until changed, and returning to the everyday rotation is hanging
the default theme again, one wall at a time. A wall keeps a history, which answers S6's "what was
that?".

**P5. Taste is what the curator says.** Reactions ("more like this", "not for
me") can be given on any artist or work and are recorded as taste. A Get names a
**destination**: *All works* by default, or any other theme, whose works then
**do not join the default theme** (ruling 5a). Ruling 5b said acceptances from
such a Get write no taste while reactions still count; what a destination means
for taste is plan 4's to decide, and the destination is recorded on each Get for
it. This principle matters only once something reads taste; today nothing does
(`user-scenarios.md` § Tested, the Delaunay request). *(2026-10-02: "excursion"
became a destination on every Get, `build-plan-topics-and-destinations.md`
§ The owner's rulings.)*

**P6. A thing has one page in every state.** An artist, work or topic has one
address, whether held or not, so a link never breaks when a work arrives. Where a
registry knows the thing, its registry ID is the identity (Wikidata QID, Getty
ULAN for artists). Otherwise the identity is the holding museum's object ID, and
for held works the Library's own. This depends on `user-scenarios.md` open
question 4.

## Objects

| Object | What it is | Music equivalent | Where its data comes from |
|---|---|---|---|
| **Artist** | A person or workshop with a body of work | Artist | Library; Wikidata and ULAN for life, movement and the list of works |
| **Work** | One artwork, independent of any image of it | Album | Library; Wikidata, the holding museum |
| **Image** | One instance of a work: a source, a size, a route | A specific release or rip | Museum APIs, Commons, tile assembly |
| **Topic** | A period, movement, subject or medium | Genre, decade | Wikidata (movement, inception, depicts), facets on held works |
| **Theme** | A curated, ordered set of held works | A named list of tracks | Programming; its members are works the Library holds *(the first draft said "Library only", and the owner's seam ruling of 2026-09-30 put themes in Programming, `re-architecture.md` § Seam 1)* |
| **Wall** | A display, and what it shows over time | Room or speaker | Programming |
| **Get** | One acquisition: works chosen, cost, progress, candidates to judge | A download in the queue | Discovery runs |
| **Taste** | What the curator has said they like and dislike | Likes, "not interested" | Affinities |

### States

A work's state is shown wherever the work appears, as glyph, word and colour
(`accessibility-spec.md`):

| State | Means | Offers |
|---|---|---|
| **Held** | In the library | Hang, add to a theme, archive |
| **Archived** | Held, out of rotation | Restore |
| **To review** | A Get found candidates for it; not yet judged | Review |
| **Image found** | A museum or Commons has an image of it. Whether it reaches wall resolution is not known until a Get tries | Get |
| **No image known** | It exists, and no source has an image | Want (§ Wanted) |

**Seeable-but-not-Hangable is not a state**, because nothing can know it without
trying. Promising "hangable" before a Get tries the route would be the error
corrected in `user-scenarios.md` (the Rothko the library already holds at
5,092 px). The honest label before trying is *Image found*. After a Get, the
candidates carry real sizes.

## The map

```
┌──────────────────┬───────────────────────────────────────────────┐
│ Arrt             │ [ Search artists, works, topics…            ] │
├──────────────────┼───────────────────────────────────────────────┤
│ ▣ Artworks (home)│                                               │
│     Ask          │                                               │
│     Themes       │                                               │
│     Topics       │                                               │
│     Artists      │                                               │
│ ▢ Walls          │                                               │
│ ↻ Activity    ③  │                                               │
│     To review    │                                               │
│     Queue        │                                               │
│     History      │                                               │
│     Wanted       │                                               │
│ ⚙ Settings       │                                               │
│     Taste        │                                               │
│ ♥ System         │                                               │
│     Status       │                                               │
└──────────────────┴───────────────────────────────────────────────┘
```

> **Superseded (built, `information-architecture.md` § The *arr layout).** The
> section the first draft of this map called *Library*, with a *Works* page, is
> **Artworks**, its own home page (ruling 2 of 2026-11-19: *the Library* is what the
> household holds, *Artworks* the screen). Its pages are listed in the order built:
> Ask, Themes, Topics, Artists. **Wanted** is always shown, with its count when
> something is wanted (ruling 5 of 2026-10-07), and is a section of its own, not
> under Activity. **Settings** holds Players, Sources, Watches, General and Taste,
> under an index page; the first draft's Taste alone, and its dropping of Sources
> (below), did not hold.

Sub-pages show only under the current section, as in the *arr apps. Activity's
badge counts works waiting for review, the one queue that needs the curator.
Wanted appears once something is in it.

**The sidebar keeps the ratified *arr-layout norm** (`information-architecture.md`
§ Direction; ruling 9): no new top-level section. Topics and Ask sit under
Library, where every *arr app puts Add New. Walls keeps its slot. Pages an *arr
app has keep the *arr name, so the page this proposal first called *Getting* is
**Queue**. Two pages of the first draft are dropped: *Spending*, because the spend
record already lives in System › Status, and *Sources*, because no scenario needs
it. *(Builder's call, 2026-10-01; the owner can overrule it.)*

**Home is the Library's screen, Artworks** (ruling 1; the map's *Library*). The owner chose it over Now Showing, the
builder's recommendation, which was argued from assumed weekly frequencies for
S1 and S6. The choice is evidence that browsing and acquiring is what Arrt is
opened for most, and that the walls scenarios are rarer than
`user-scenarios.md` assumed. What is on each wall now is shown on Walls.

## Pages

### Walls

What hangs on each wall, and how each wall is set up. One card per wall. Each card shows the work on the wall now, large, with its
label facts. Below it: what it is drawn from (a theme, an artist or a selection);
how long that lasts ("until changed" or "until Friday, then back to *Modern*");
and the next three works.

*(Amended by Rulings (2026-10-27): the card below is the 2026-10-01 design, and rulings 2–6 of that day change it.)*
> **Superseded** by Rulings (2026-10-27) and `information-architecture.md`'s Walls row,
> which are what is built: *Not this one again* is **Remove…**, *Change* is the theme's
> name as the picker (*Hanging*), a wall's configuration is its *Edit…* dialog, and a
> scene is a dialog. The 2026-10-01 text follows as it was.

The controls on each card are **Skip**, **Not this one again**, and **Change**.
*Not this one again* asks one question, *from this theme* or *from every wall*,
because S8 says "nothing else changed" and those are two different changes.
*Hang everywhere…*, one act for all walls, waits for wave 4 with the rest of
hanging for a duration (ruling 6). Each wall's history (what hung when, and
from what) and its configuration open from its card.

### Artist (the hub)

- **Header:** name, life dates, movements, a short note from the registry, and a
  taste control (*More like this*, *Not for me*).
- **In your library (n):** the held works, as in Artworks filtered to the
  artist. Hang and add to a theme apply to a selection.
- **Their work:** every work the registry knows, each with its state and a
  preview where one was found. Sorted by renown, with fame measured by how many
  Wikipedias cover the work. Filter by state ("Image found" only), period or
  medium. Select, then **Get**.
- **Similar artists:** from the registry's movement and influence links, then
  from Ask. Each shows how many of their works have an image found, so the
  curator does not commit to an artist nobody can supply (the Delaunay gap).
- **Holdings:** which museums hold their work, with counts.

### Work

One page in every state. It shows the image (held), the preview (image found), or
an empty frame (no image known), with title, artist, date, medium and holder
(museum and accession number). The state strip changes with the state: walls and
themes it is on (held); images found, with their sources, and **Get** with its
estimate (not held); **Want** (no image known). The rest of the artist's work
shows below, as the next thing to look at.

### Topic

A period, movement, subject or medium, browsed like a genre. It shows held works
in the topic, then **representative works** ranked by renown with their states,
then artists in the topic. Select, then **Get**, into a theme named after the
topic by default (`build-plan-topics-and-destinations.md` § The owner's rulings,
2026-10-02). This is S12's door in. Representative works are free to list: measured 2026-10-01, the
15 most-covered 16th-century paintings on Wikidata (sitelinks over 25) all have a
free image (Mona Lisa, *The Hunters in the Snow*, *The Ambassadors*, …). It also
shows the registry's messiness: *Salvator Mundi* appears twice, once for Leonardo
and once for "Leonardeschi".

### Search

**As you type** (free and instant): matches grouped by object, with Artists
first, then Works, Topics and Themes. Each row carries its state. Library matches
come first, then registry matches. Matching ignores case and accents, so `dali`
finds Dalí (`user-scenarios.md` measured that it did not; built 2026-10-01).

**On Enter:** the results page, with *All*, *In your library* and *Not held*
views. If the query names one artist, that artist is the top result and is one
key from the hub. Nothing on this page spends.

**When a registry has nothing** (contemporary or web work, `re-architecture.md`):
the results say so and offer **Ask**, which can still find and Get by intent.

### Ask

The conversation, unchanged in purpose: open intent that is not an artist, a
work or a topic ("who's like the Delaunays?", "quiet interiors"). Its suggestions
are artists, works and topics, each linking to its page and showing its state, so
the conversation is a way into the same world rather than a separate one. A
direction it settles on becomes a **Get**, in place (the seam ruling in
`information-architecture.md` § Flow 1 stands).

> **Direction changed 2026-10-08 (the owner).** Ask is the conversation and the
> only box: an agent that searches as it talks, for named work as well as open
> intent. Its suggestions as artists, works and topics, each showing its state,
> stand and become its cards. The seam ruling does not: with no separate run to
> commit to, Get is an act on a card. `build-plan-ask-agent.md`, built
> 2026-10-09.

### Theme

> **Superseded in part.** The theme page is built to Rulings (2026-10-27), rule 9: an
> index of themes, and a page that acts on a selection, with one *Hang…* dialog that
> ticks the walls hanging it. The destination and the default theme below stand as built.

A theme: held works in an order. **Hang…** takes walls (and, from wave 4, a
duration).

**The default theme is the everyday rotation, and it is an ordinary theme.**
Every Get names a **destination**, *All works* unless the curator picks another
theme, new or existing. Works sent elsewhere form that theme and are not in the
default one (ruling 5a). Nothing else marks them: when the curator is done, they
hang the default theme again, and those works stay held, in their theme, out of
the rotation. *(2026-10-02: ruling 5a's "excursion" became this destination,
`build-plan-topics-and-destinations.md` § The owner's rulings.)* *"I'm not sure
there's anything needed beyond marking them as a theme, and not being in the
default theme? Let's not overcomplicate."* (the owner, 2026-10-01).

**This already holds today, with no change.** Measured 2026-10-01: the owner's
*All works* is an ordinary theme with recorded membership (40 members, the 40
accepted works), and it is what their wall is hanging. Nothing adds a work to a
theme automatically: the only callers of `add_to_theme` are the HTTP route and
its MCP twin. So works sent elsewhere would stay out of *All works* simply by
not being added. But an ordinary acceptance joins no theme either, so every new
everyday work had to be added to *All works* by hand. **Ruling 8 makes *All
works* the default theme**: acceptances join it automatically, unless their Get
named another destination, which they join instead (built 2026-10-02).

### Activity

**To review** is the inbox: candidates from Gets, grouped by Get, judged with
explicit controls (the no-gesture ruling stands). **Queue** shows Gets in
progress, with spend so far. **History** lists finished Gets. **Wanted** holds
works marked Want (no image known, or a Get that found nothing). *(Superseded: a
Watch does not land here. Its Missing tab was withdrawn on 2026-11-09, because a Watch's
request is open-ended and has no list of works it lacks; a Watch is a page under
Settings, and what it finds goes to To review, `information-architecture.md` § Open
questions.)*

## The scenarios, walked

| # | Path in this IA | Spends? |
|---|---|---|
| S1 Put an owned work up now | Search `dali` → work → **Hang…** → wall → Now | No |
| S2 Do I have it? | Search → the row's state says Held or not | No |
| S3 More by an artist | Search → Artist → Their work, filter *Image found* → select → **Get** | At Get |
| S4a Does this work exist? | Search → Work page: holder, accession, state | No |
| S4b Get a copy | Work → **Get** | At Get |
| S5 Who's like…? | Artist → Similar artists; or Ask | No, until Get |
| S6 What's on the wall? | Walls | No |
| S7 Make a theme and hang it | Artworks → select → add to theme → Theme → **Hang…** | No |
| S8 Tired of this one | Walls → card → **Remove…** *(first drafted as "Not this one again", renamed 2026-10-27)* → this theme or every wall | No |
| S9 Clean-up | Artworks filtered by low resolution or never hung; Activity › To review | No |
| S10 Is it working? | The status indicator in the top bar → System › Status | No |
| S11 Rothko, knowing nothing | Search `rothko` → Artist: 2 held, then their work with previews and states → select → **Get** | At Get |
| S12 16th century for two days | Artworks › Topics → 16th century → representative works → **Get** into *16th century* (the destination defaults to the topic's name) → its theme → **Hang…** on each wall → when done, hang the default theme again. The works stay in their theme, out of the rotation. From wave 4: **Hang… on all walls until Sunday**, and the walls return by themselves | At Get |
| Delaunays | Search → Robert Delaunay → Similar artists (each with how much has an image) → *More like this* records taste → Ask for more | No, until Get |

S11 and S12, the two scenarios the built IA failed in `user-scenarios.md`
§ Tested, become one search and one topic page.

## Against what is built

*A snapshot of 2026-10-01, kept as written: nearly every row's proposal is built, in
the names `information-architecture.md` gives it (the first draft's* Library *section
is* Artworks*).*

| Built (as of 2026-10-01) | Proposal | Change |
|---|---|---|
| Artworks is home | Library › Works is home | **Kept** (ruling 1) |
| Library has Artworks and Themes | Library has Artists, Works, Themes, Topics, Ask | **New:** Artist page and index, Topic pages |
| Add New is a place: an intent box and conversations | Gone as a place. Get is an action on any selection; Ask is the conversation, under Library | **Removed** as a place: an owner-ruled departure from the *arr norm (ruling 3) |
| Two-scope search: library, then *Search museums* → a paid run | One world: library and registry matches with states, free | **Changed** |
| Search misses `dali` | Folds accents | **Fix**, independent of everything else |
| Hang on one wall per click; no end; no history | Walls keep a history; hanging on several walls, for a duration, with revert comes with wave 4's schedule | **New**, mostly deferred (ruling 6). *(This row said "Walls keep a history now" until 2026-10-07. They do not: `theme_assignments` holds one row per wall and is overwritten, so no past hang survives. The history is ruling 6 of 2026-10-07, below, and #293.)* |
| *All works* is an ordinary theme, kept by hand | The designated default theme: acceptances join it automatically unless their Get named another destination (2026-10-02) | **Changed** (rulings 5a and 8) |
| Archive one work at a time | Archive a selection; *Not this one again* from Walls | **Changed** |
| Taste recorded, unread | Taste read by Ask and by similar artists; what a Get's destination means for taste is plan 4's (ruling 5b, amended 2026-10-02) | **New** |
| Activity: Queue, History | Activity: To review, Queue, History, Wanted | **Added**: To review and Wanted |
| Walls as a top-level page | The same slot, now leading with what each wall shows | **Kept** (ruling 9) |

**Kept as they are:** the theme as an ordered set; review with explicit verdicts;
the conversation's in-place transformation into a run; facets with counts and no
dead ends; the health indicator in the top bar; the *arr layout of sidebar, top
bar search and toolbar.

## Dependencies and risks

- **Identity (P6) is a prerequisite.** Pages for works not held need a stable ID.
  Storing a Wikidata QID where one exists is `user-scenarios.md` open question 4,
  and the owner ruled *yes* (ruling 7). Without it, the artist page's "Their work"
  can still be built from live lookups, but *Held* cannot be matched to the
  registry reliably. Matching by title and artist is the current dedup key, which
  "Untitled" breaks (`re-architecture.md`).
- **Live lookups cost latency, not money.** Wikidata's query service is built
  for queries, not typeahead, and its latency was not measured here. Typeahead
  should hit the library and a cached registry index, not run a live query per
  keystroke. Rate limits apply
  (Wikidata asks for a descriptive User-Agent; the Art Institute asks for an
  `AIC-User-Agent` header).
- **Registry coverage is uneven, and not measured beyond four artists and one
  period.** Dalí, Rothko and both Delaunays are well covered for existence, but a
  museum can split one artist across two records (Robert Delaunay is two agent
  IDs at the Art Institute). Contemporary work may be in no registry; Search then
  falls back to Ask.
- **"Image found" is a weaker promise than it looks.** A preview proves an image
  exists, not that a Get will reach wall resolution. The label says only what is
  known.
- **P5 has no effect until taste is read.** Building the reader is its own piece
  of work.
- **Departing from the built IA costs re-work** in `static/` and its browser
  suite (16 test files). The accent fix and the Artist page stand on their
  own and could ship first. The rest follows the rulings below.

## Rulings (2026-10-01)

The owner ruled on each decision in turn, then on two the rulings raised. The wording of each option is the
builder's; the choice is the owner's.

| # | Decision | Ruling |
|---|---|---|
| 1 | Home | **Library.** The builder recommended Now Showing. |
| 2 | Search scope | **One world**: library and registry matches together, each with its state. |
| 3 | Add New | **Dissolved.** Get is an action on any selection; Ask is the conversation. Every *arr app has an Add New, so this is a ruled departure from the *arr-layout norm. |
| 4 | Artist page | **The full hub**: held works, their work, similar artists, holdings, taste. |
| 5a | When an excursion ends | **Nothing beyond a theme**: its works form a theme and are not in the default theme. The builder's options (archive, keep, ask, delete) were all declined as overcomplicated. |
| 5b | Excursions and taste | **Acceptances do not count; explicit reactions during one do.** |
| 6 | Hanging for a duration | **Wait for wave 4's schedule.** Neither the end time nor the one-act "all walls" control is built before it. |
| 7 | Registry IDs | **Store them** where one exists (Wikidata QIDs for works and artists), and keep the Library's own identity where none does. |
| 8 | A default theme | **Yes: "There should be a default 'all works' theme."** A work accepted from an ordinary Get joins it; one accepted from an excursion Get does not. Raised by ruling 5a, ruled the same day. |
| 9 | The sidebar | **Fit the norm**: no new top-level sections. Topics and Ask under Library, Walls in its slot. The builder's map had added Explore and Now Showing, which the norm allows only by an *arr precedent or an owner ruling; offered both, the owner chose the norm. |

**Ruling 8 changes one built thing.** Today nothing adds a work to a theme
automatically, so acceptance has to start doing so. The owner's existing *All
works* (40 members, all 40 accepted works) is the natural theme to designate,
and needs no backfill. How it is designated, and whether it can be renamed or
deleted, is not ruled; the build plan proposes it.

**What follows, in order.** Amend `information-architecture.md` from this
proposal. Then a build plan, whose first pieces stand on their own: the accent
fix, the default theme (ruling 8), storing registry IDs (ruling 7), and the
Artist hub (4), which needs the IDs.

## Rulings (2026-10-07)

The owner ruled on the five decisions the first UX walkthrough raised
(`ux-review-2026-10.md` § Decisions only the owner can make), one at a time, and
on a sixth their answer to the third opened. A seventh, #278's tile direction,
was confirmed later the same day. The wording of each option is the
builder's; the choice is the owner's.

| # | Decision | Ruling |
|---|---|---|
| 1 | What to build next | **The Walls and Work pages as this proposal designed them** (§ Walls, § Work): the work on the wall now, Skip, *Not this one again*, and Hang on a work. Durations and hanging everywhere stay with ruling 6 of 2026-10-01. Backlog #272. |
| 2 | Links or buttons | **Navigation is a link, an act is a button**, as a norm: `information-architecture.md` § Direction. Its migration is backlog #273. |
| 3 | Approving spend | **No approvals: a monthly budget, shown, and a cost tier on every action.** *"Asking people to approve $0.01 at a time is just a nuisance… just doing the action is the approval."* And: *"We are conscious of total spend and don't want to be wasteful, but also don't want to ask excessive permission for everything."* The sidebar shows what is left of the month; each spending action shows free, $, $$ or $$$ before it is taken; the approval gate on runs of more than 25 works goes. The provider-enforced ceiling is unchanged. This reverses the operator's decision of 2026-08-04 that the remaining balance is never shown, knowing it lags the provider by minutes. Backlog #290. |
| 4 | The spending request's name | **Get, everywhere**, as § Objects defines it. *Search* means only the free search; *run* leaves the screens. Backlog #291. |
| 5 | Wanted in the sidebar | **Always shown**, as in every *arr app, with its count when non-zero. Backlog #292. |
| 6 | History | **Events, from now on**: Gets, verdicts, archives, restores and hangs, in one log that also gives each wall its history. Past hangs are not recoverable. Backlog #293. |
| 7 | Library tiles | **The work itself, at its own aspect.** The wall render, with its mat and bars, appears only on the Work page, where it is the subject *(departed from 2026-12-23, and kept so by the owner on 2026-12-28: item 5 of the first day's entry in `owner-rulings.md`)*. Previews of works not held are real thumbnails with a badge, not hatching. Confirmed by the owner 2026-10-07. Backlog #278. |

**The builder pushed back on ruling 3 in one place, and the owner kept it.**
Without the gate, an Ask whose model proposes eighty works lands eighty cards in
To review; the gate was guarding attention as much as money. If that bites, the
remedy is a bound on works per Ask, not a cost approval.

## Rulings (2026-10-11)

The owner ruled on the three questions the second walkthrough raised
(`ux-review-2026-10.md` § Second walk, "For the owner"). The wording of each
option is the builder's; the choice is the owner's.

| # | Decision | Ruling |
|---|---|---|
| 1 | Where engineering detail lives | **A separate debug view.** The owner suggested a global `debug` query string and left the mechanism to the builder. The builder's choice: `?debug` in the page's own query (`/?debug#work/<id>`), not the route's. Every in-app link is a hash, so the flag survives navigation until the address drops it, and it shows in the address bar rather than hiding in browser storage. Without it, a Work page ends at the label and the sources a person can act on. The master's file, hash, renditions and mat hex move behind the flag, and so do Status's raw disclosures. A plugin id is shown only there; elsewhere a source is named by its museum. Findings 34 and 39. |
| 2 | Order and shuffle | **A theme has an order and is never shuffled.** *"Much like music playlists the theme has an order, but a player may be configured to shuffle."* The Theme page shows its order and lets it be edited, and nothing on it speaks of shuffle. Shuffle is a setting of what plays the theme. **The player is the wall** (the builder's reading, confirmed the same day: *"the wall and its config. Same way we assign a theme to a wall, should be an option to shuffle the theme"*). The server schedules each wall's slots and the Player only follows them (`player-contract.md`, the time-anchored `schedule`), so shuffle is part of the wall's configuration, chosen where a theme is hung on it, with the deployment default as before. This also settles where the 244 inert buttons of finding 31 went: they are no longer inert. **The interval goes with it** (ruled the same day: *"Duration is also wall config not theme"*): how long a work stays up is the wall's too, set where shuffle is. Finding 31. |
| 3 | Walls with the screen off | **Show the last-shown work.** Today the page shows a work only while the screen reports one, and its `last` covers only a Player that has stopped reporting, not a screen that is dark. The next three stay as ruled on 2026-10-07 (ruling 1). Finding 33. |

**Ruling 2 changes a stored field.** `Theme.shuffle` and `Theme.rotation_interval_seconds` (`data-model.md`,
nullable, null meaning the deployment default) move to the wall, and with it the API's
`shuffle` on a theme, the MCP `shuffle` argument, and `display.shuffles(theme)`.
A theme saved with `shuffle: false` today already has the order this ruling
keeps. A wall hanging a theme the operator set to shuffle should start
shuffled, so that the migration does not change what a wall shows.
**On the wall itself, not on the hanging** *(the owner, 2026-10-13, asked with
#370, a wall filtering its theme by aspect ratio, in view)*: both are columns on
`walls` beside `mat_mode`, so they survive hanging another theme and clearing the
wall, and #370's filter will sit with them. Built on
`feature/wall-rotation-settings` (#353).



## Rulings (2026-10-27)

The owner walked Walls on the newly deployed server and found it *"very jumbled and
haphazard"*: no way to add or rename a wall; a scene search that did not say it searched the
library; *"Drawing from All works, until changed"* with nothing to change it beside it;
*"Assigned to Living room Pi"* reading as a detail of the theme when it is the wall's
configuration; *Skip*, *History* and *Change* mixing buttons and a link; *Not showing*
weighted above what it qualifies. They asked for a pass over several pages *"to really get
a coherent design"*.

The builder answered with eleven page rules and a clickable prototype of Walls, Artworks,
Work, Themes, a theme and Settings › Players, built on the product's tokens and the owner's
real library (a private Claude artifact, not committed: it carries the library's pictures and
this repository is public). The owner reviewed it: *"Everything else looks great"*, with three
changes, then *"yes to all"* to the four questions it asked (the fourth asked again with a corrected premise, ruling 6). The wording of each option is the
builder's; the choice is the owner's.

| # | Decision | Ruling |
|---|---|---|
| 1 | How a page reads | **The page rules**, recorded in `design-direction.md` § Component Patterns: a page opens with its name, one line of facts and a toolbar; acts on its subject live in the toolbar; a thing's settings live in its *Edit…* dialog; a fact that can be changed is its own control; lists act on a selection; an exception stays quiet until it stops the page's job. The rules the patterns already held (one filled act, a link goes and a button acts, a badge only where its value varies) are pointed to, not restated. |
| 2 | *Not this one again* | **Remove…** *"Too cute and too similar to skip."* The act and its two choices are unchanged (from this theme, or from every wall); its name is. |
| 3 | *Until changed* | **Gone.** *"If it's an affordance to change it, great, but if it's just telling me I could… not useful."* A wall card reads *Hanging [All works ▾]*, and the theme's name is the control that changes it (rule 1). |
| 4 | A wall's configuration | **In the wall's *Edit…* dialog**: its name (renaming is new), the Player and screen it is on, its label panel, playback, fit and mat, and deleting it. Assigning a wall and its label move here from Settings › Clients. **Add wall…** is new, in Walls' toolbar. **No page per wall**: Walls stays one card per wall, with History a link in the card's footer. |
| 5 | Scene | **A dialog**, opened from Walls' toolbar, whose search says *Search your library*. A live scene is one line at the top of Walls, with *Release*. |
| 6 | A wall whose screen is off | **The last-shown work, dimmed, and the next work only when nothing has been logged**, under a line saying since when the screen is off. **Re-ruled the same day.** The builder first put the question with a wrong premise (that the server cannot know what was last shown), and the owner chose the next work. The server does know: `last_shown`, read from the showings log, which started with this release, so it is empty until a wall has shown something. Asked again with that fact, the owner chose the last-shown work, falling back to the next. This keeps ruling 3 of 2026-10-11 and covers the empty log. |
| 7 | *Clients* | **Players**, the device at a wall. Settings › Players is a table, one row per Player (status, its screens and the walls on them, its label panel), with rename, the token and removal in the row's *Edit…*. |
| 8 | The Work page | **No rights.** *"Good database info but not useful in the home."* Hang is its one filled act; Add to theme and Edit beside it; Archive and Match on Wikidata behind ⋯; the mat a control in its facts. |
| 9 | Themes and a theme | **An index of themes** (a picture of each, its size, where it hangs) **and a theme page that acts on a selection**: *Remove from theme* for the selected works, a drag handle for order, name and description in *Edit…*, and one *Hang…* dialog that ticks the walls hanging it, in place of *Take down*. |

**The builder departed from the prototype in one place, and the owner can overrule it.** The
prototype drew *Delete* and *Remove* in red. `design-direction.md` § Component Patterns says
*there is no destructive style*: removal is confirmed in words, because colour reaches the
reader before the label. The owner approved the prototype without being asked about that rule,
so the build keeps the rule. *(Builder's call, 2026-10-27.)*

**No *Edit…* on a work, for now** *(the owner, 2026-10-29)*. Ruling 8 put *Edit…* beside
Hang. Planning the Work page found nothing for it to open: no route changes a work's title,
date, medium, description or artist, and ruling 8 itself places the two things a work can
change elsewhere (the mat in its facts, the Wikidata match behind ⋯). Asked whether to leave
it out, build editing of a work's fields, or put the mat and the match inside it,
the owner chose to leave it out until a work has a setting. *(The work's first setting is its
commentary, and *Edit…* is in the Work page's toolbar for it: `information-architecture.md`,
the Work row.)* Editing a work's fields was put on
the backlog as #396, which the owner closed on 2026-12-22 (`owner-rulings.md`), so the IA's rule
against editing artwork metadata stands; `build-plan-ui-pass-work-artworks.md` builds the page
without it.

**No *Add a work* on a theme's page** *(the owner, 2026-10-29)*. Ruling 9 lists
a theme page's acts and does not name the picker the page had, of every work in
the library with *Add*. On *All works* it listed the whole library, and the page
rules put nothing but the name, the facts and the toolbar above the content.
Asked whether to drop it for a link to Artworks, keep adding behind an *Add
works…* dialog with a search, or offer no add at all, the owner chose the link:
*Add works* in the theme's toolbar goes to Artworks, where *Add to theme…* acts
on a selection. `build-plan-ui-pass-themes-players.md` builds the page so.

**What follows.** Three plans, one per group of pages, each its own PR: Walls first
(`build-plan-ui-pass-walls.md`), because it is where the owner's findings are and it needs the
two server changes (renaming a wall; a screen that calls the existing `POST /walls`); then the
Work and Artworks pages; then Themes, a theme and Settings › Players.

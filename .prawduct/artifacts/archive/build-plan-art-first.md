---
artifact: build-plan
version: 1
scope: art-first
branch: feature/art-first
partition: three server chunks (02, 03, 04) in parallel worktrees while the coordinator settles the design in a prototype; then the shell (05) alone, because every screen stands on it; then the screens (06 to 12) in parallel, one owner per screen file and per stylesheet; the coordinator integrates and reviews (13). Shared server files (the HTTP models, the SQLite store, the records, the API contract, the data model and the parity test) take appends, not rewrites.
depends_on:
  - artifact: experience-vision
  - artifact: information-architecture
  - artifact: design-direction
  - artifact: user-scenarios
last_validated: null
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan — Art first

## Goals

**The goal is the owner's, 2026-12-23** (`owner-rulings.md`): make this app awesome for people who love art, in
discovery, collection and presentation, and take chances. `experience-vision.md` turns that into ten needs and nine
rules, and this plan is measured against them. Confidence in the goal is high. Confidence that each screen delights is
**medium**: it is a matter of taste, so the owner's eye decides after seeing it built.

**Where the app falls short today**, from the walk of the real library (2026-10-27) and the code:

| Need (vision) | Today |
|---|---|
| 1 Show me something | Home is a file list with a filter rail. Ask is an empty box |
| 2 What is that? | A work Arrt finds itself arrives with a title and an artist. Its date, medium, size and description stay empty for ever |
| 3 What else is like it? | A Work page leads nowhere but to its artist. Topics are lists of links with no pictures |
| 4 I want that one | Get, wait, open To review, judge a scan, accept |
| 5 Put it up | Built, behind a dialog. Walls reads as a form |
| 6 Let me look properly | Enlarge shows 1,536 px. The browser cannot reach the copy the wall gets, at up to 7,680 px |
| 7 I'd forgotten I had that | The showings log knows. Only a filter asks it |
| 8 These belong together | A theme is a table with a row of buttons |
| 9 How big is it really? | The dimensions are text on a page |
| 10 It knows what I like | Taste is stored and read by Ask. No page offers anything because of it |

**Out of scope:** any change to the Player contract; paid model calls beyond those the product already makes when a work
is prepared; deploying or releasing; saved Ask conversations (retired by the owner 2026-10-08); renaming *theme*, which
the API, the MCP tools and the owner's own words all use.

### Decisions

Each is the builder's under the mandate, and the owner can veto it.

- `[DECISION: the top level is Today, Discover, Collection and Walls, in a masthead across the top, with everything else
  under Manage, where the *arr sections and names stay as they are | the sidebar spends a sixth of the width on
  machinery and gives Queue the same weight as the art]`
- `[DECISION: Keep is one act. A Get made with it accepts the best confirmed scan at or above the quality minimum by
  itself; a doubtful match or a small scan still waits in New arrivals and says why | the person has already chosen the
  picture, and choosing a scan is a question the app can answer (vision rule 4)]`
- `[DECISION: a kept work's facts come from the museum's record first, then Wikidata, and its few words from the museum,
  then Wikipedia's opening paragraph, each named with its source. Only empty fields are filled | need 2; a fact typed by
  hand always wins]`
- `[DECISION: reasons travel as a kind and a value, and the client writes the words | one vocabulary, held by
  test_client_vocabulary.py]`
- `[DECISION: 3tears is not extended here | its memory needs Postgres, it has no picture similarity, viewer or feed, and
  the SQLite store it gained after 0.65 would be a second database file. Ask keeps using it. Checked 2026-12-23 against
  0.101]`
- `[DECISION: what the household holds is *your collection* in every sentence of the client, Works and Walls included, and
  *the Library* behind Manage, in the records and to an agent | the front has a door labelled Collection, and *your
  library* beside it was a second name for one thing. This amends ruling 4 of 2026-11-25, which left those strings as
  they were]`
- `[DECISION: New arrivals carries no count in the navigation | Today says what has arrived, and a number beside a link
  asks for work on every page]`
- `[DECISION: a link carries what it was showing, in memory only, and the page it opens starts from that; a page opened by
  its address waits in the shape of its room | the picture was already on the screen, and Wikidata often takes seconds]`
- `[DECISION: Back returns to the picture that was opened by one module, core/returning.js, for every page, and stops at
  the person's first touch, key or scroll | a page's height is not known until its pictures are hung, so each page had
  been finding its own way back]`

## Shapes the client is built against

- **On every work in a list** (`WorkOut`): `year` (integer or null), `height_cm`, `width_cm`, `palette` (the words, most
  present first), `mat` (the chosen mat as `#rrggbb`, or null) and `picture` (`{width, height}` in pixels, or null).
- `GET /api/works?sort=year|unseen|size`, beside the sorts there now.
- `GET /api/works/{id}/related`: `{related: [{work, reasons: [{kind, value}]}]}`, held works only, from the catalogue
  alone. Kinds: `artist`, `movement`, `subject`, `palette`, `year`, `medium`, `surprise`.
- `GET /api/registry/works/{qid}/beyond` and `GET /api/works/{id}/beyond`: `{beyond: [{qid, title, artist, artist_qid,
  year, image, state, reasons}]}`, works not held that can be seen, from the registry's free answers.
- `GET /api/works/{id}/life`: `{added_at, first_hung_at, last_hung_at, times_hung, walls: [{wall_id, name, times}]}`.
- `GET /api/today`: `{date, lead: {work, why, wall}, detail: {work, region: {x, y, width, height}}, thread: {kind,
  value, works}, unseen: [{work, last_hung_at}], anniversary: {years, works} | null, waiting}`. The same all day, and it
  touches no network.
- `GET /api/today/finds`: `{finds: [as beyond], state: ready | gathering | unavailable}`.
- `POST /api/gets` takes `keep: true`.
- `PUT /api/works/{id}/note` `{note}`; `note` on the work's detail. `cover_work_id` on a theme.
- `GET /api/works/{id}/picture`: the largest copy the walls are given, as an image a browser can show.

## Chunks

### Chunk 01: what Arrt is for

`.prawduct/artifacts/experience-vision.md` and the mandate in `.prawduct/owner-rulings.md`. **Done when** both are
committed and `.prawduct/artifacts/product-brief.md` and `.prawduct/artifacts/user-scenarios.md` point to the vision.

### Chunk 02: keep in one act, and a kept work knows what it is

- `POST /api/gets` takes `keep`. When the run settles, each kept work's best confirmed scan at or above the quality
  minimum is accepted into the named theme. Anything else waits, with its reason.
- On acceptance, the work's date, medium, dimensions, description and its artist's years and nationality are filled from
  the accepted source's own record, then from Wikidata, then (description only) from Wikipedia's opening paragraph. Each
  description names its source, its address and its licence. Nothing already filled is changed.
- A pass fills the works already held, at a polite pace, and shows in System › Tasks.

Files: `arrt/src/arrt/library/services/discovery.py`, `arrt/src/arrt/http/routes/runs.py`,
`arrt/src/arrt/library/services/topic_sweep.py`, `arrt/src/arrt/library/registry/wikidata.py`, and new modules beside
them. **Done when** a work got by QID through the fakes ends accepted, dated, measured and described with no second act;
a doubtful match ends waiting with a reason; a hand-typed date survives the pass; and one work is checked by hand against
the live registry.

### Chunk 03: related works, today, and a work's life

The routes above for `related`, `beyond`, `life`, `today` and `today/finds`, the fields on `WorkOut` and the three
sorts, each with its MCP twin or its exemption. Finds are gathered by a daily job from the taste on record and from the
artists and movements held, and never by a page being opened. **Done when** the same day gives the same answer and the
next day another; a library of one work, and one of none, get an honest answer; every offered work carries a reason that
is true of it; `today` answers at 2,000 works in under 200 ms here; and nothing on these routes calls a model.

Files: `arrt/src/arrt/http/routes/works.py`, `arrt/src/arrt/http/models.py`, `arrt/src/arrt/persistence/sqlite.py`,
`arrt/src/arrt/services/container.py`, and new modules beside them.

### Chunk 04: a note, a cover, and the whole picture

`note`, `cover_work_id` and `GET /api/works/{id}/picture`, as shaped above, with MCP twins or exemptions. A note is
private: it is never sent to a wall, a Player, a model or Heresay. **Done when** a test proves each of those four, and
the picture answers with an ETag and a 304.

Files: `arrt/src/arrt/http/routes/works.py`, `arrt/src/arrt/http/routes/themes.py`,
`arrt/src/arrt/persistence/records.py`, `arrt/src/arrt/library/services/thumbnails.py`.

### Chunk 05: the front of the house

The masthead, the routes, *Manage*, one stylesheet per screen (each read by the token and wholeness guards), and the
shared pieces every picture page uses: the mat ground, the label, the salon rows and the full-screen viewer. The norm in
`.prawduct/artifacts/information-architecture.md` § Direction is amended, and its tables with it. Files:
`arrt/src/arrt/http/static/app.js`, `arrt/src/arrt/http/static/app.css`, `arrt/src/arrt/http/static/index.html`,
`arrt/src/arrt/http/static/core/sidebar.js`, `arrt/src/arrt/http/static/core/router.js`,
`arrt/src/arrt/http/pages.py`, `tests/preferences/test_screen_tables.py`. **Done when** every old address still opens
its screen, the keyboard reaches everything, and the screens not yet redone still work inside the new frame.

### Chunk 06: Today

New screen. The lead work on its own mat with its label, a detail to recognise, a thread through the collection, what
has not been seen lately, finds from the museums with Keep, and what is waiting, in one line.

### Chunk 07: Collection

`arrt/src/arrt/http/static/screens/artworks.js`. The salon hang by default, with the years, true scale and colour as
other ways to see the same works, and the working table kept for managing them.

### Chunk 08: the work, and looking closely

`arrt/src/arrt/http/static/screens/work.js`. The picture on its mat, a label worth reading, its size beside a person,
its life on the walls, a note, what is like it here and what is like it elsewhere. The viewer goes to the full picture.

### Chunk 09: a theme is a show

The themes index and the theme page: a title, words on the wall, a cover, the works hung in order, and *Walk through* full
screen. Arranging and removing move into a mode of their own.

### Chunk 10: walls look like walls

`arrt/src/arrt/http/static/screens/walls.js`. Each wall drawn as a wall with the work on it, matted, and its label
beside it; what is next, as pictures; hanging something else in one act.

### Chunk 11: Discover

New screen. Wander from a picture to a picture, with the path kept and keepable; doors into movements, periods, subjects
and artists that are pictures; Ask in reach on the same page.

### Chunk 12: new arrivals

To review as a viewing: one work at a time, large, on a mat, keep or pass, with the keyboard, and the reasons a scan
was doubted in plain words.

### Chunk 14: what the screens asked of the server

Seen when the first screens met real answers. `beyond` and `finds` put pictures made to hang first (paintings, prints,
drawings, photographs), since most of what Commons may share of a modern artist is a street sculpture somebody
photographed, and name no work twice. A picture not held gets a room of its own colour, by the walls' own mat rule, read by the
server from a small copy. A library with nothing in it is offered finds, so the client keeps no list of
its own. A note written on one device is not overwritten by another's older copy. A new artist's life, and a museum's
own words about a work whose scan came from Commons, arrive with the work and not a day later.

### Chunk 15: what the walk found

A person who had read none of the plan walked the built app on 2026-12-24, with an empty library and with a real one.
Wandering, comparing scans, *By colour*, *True scale* and walking through a theme worked best and stay as they are.
What was broken is fixed here, in two halves that share no file.

**15a, the server: what is offered is a real picture, and what is said of it is true.**

- **The first minute has art.** An empty library's first edition ships with the server, so Today has pictures at the
  first open, with Wikidata slow or silent. `[DECISION: the first edition is written into the server, by item, title,
  artist, year and Commons file | the first page cannot wait on a foreign service; no picture is shipped, only where
  each is]`
- **A diagram is not a painting.** A work whose only picture is a drawing of it (an `.svg`, a file named a mock-up, a
  diagram or a map of it) is not offered.
- **A reason is one a person would give.** *Same subject* is never a genre or a word as broad as *landscape*; a movement
  is said only where both works or their artists' years make it sensible, and the works that stand for a movement are
  ones it is known for.
- **What is half remembered is found.** Search answers a nationality, a culture, a movement, a subject, a medium, a
  colour and a decade among the works held, saying which it matched. A picture's colours name the vivid one the eye goes
  to, not only the largest.
- **A title in its own language** stands where there is no English one; an item number never stands as a title.
- **New arrivals says what each picture is**: its date and medium beside the scan's size, and that the work is already
  held.

Decided in the building, each with what it was measured on (`wikidata-findings.md` § What makes a reason, § A picture
that is not the work, § A title in its own language):

- `[DECISION: a subject is a reason unless it is a genre, over 1,500 works depict it, or it is a thing in a picture and
  not what it is of | how many carry a word does not tell alone: *earring* and *sunset* are carried by as many]`
- `[DECISION: a movement is said where the work itself is in it, or its artist is known for it (half as many of their
  works as in their first) and it was going when the work was made | an artist's item lists every movement they touched:
  Waterhouse 115 Pre-Raphaelite works and no Impressionist one]`
- `[DECISION: a file is left out by its type, or where "mock-up", "diagram" or "schematic" begins or ends its name and the
  work's title does not hold it; *map* and the rest are not on the list | of 812 odd names one was a mock-up, and nearly
  every other word belonged to the work]`
- `[DECISION: a vivid colour over 15% of the picture stands first where the commonest is a neutral, brown or greyish]`
- `[DECISION: the results page asks a search of its own and the listing's q stays as it was | a grid's numbers must mean
  one thing, and the page can say what matched]`
- `[DECISION: an agent's listing of what waits leaves out date and medium | they put a page past the size its client warns
  at; get_work has them]`

**15b, the pages: Keep ends on the wall.**

- **Keep finishes.** The page follows a Keep to its end and says it: it is yours, or it waits for a word from you and
  why, or no copy was found. When it is yours, the page shows it matted, as it would hang, on a wall of the house beside
  what hangs there now, with *Hang it*. `[DECISION: the offer is made once, where the Keep was pressed, and never opens
  over what the person is doing | rule 4, and nothing takes the page away]`
  `[DECISION: a work's page waits to become the held page while somebody is reading further down it, in a dialog, or on a
  control the new page has no equal of | what is under the picture is replaced with it]` `[DECISION: the offer stands
  under the facts, over the words about the work | on a phone the words put the wall out of the window]`
- **Too small is said before it hangs**, in the hang sheet and in the offer, by drawing it at the size it would be.
- **The show's order.** When a theme somebody has arranged is hung on a wall that shuffles, the page says so and one
  press plays it in order there. The default stays: whether a wall shuffles is the wall's (the owner's ruling 2 of
  2026-10-11).
- **A picture that will not load falls back** to the smaller copy it has.
- **Where a copy might be found** is one sentence, with the museums behind it for whoever asks.
- **Loose ends:** a new theme is announced with a way to it; choosing a wall is the answer, with no second question where
  the wall is in view and the act reverses `[DECISION: a theme's own page keeps its question, though it draws the walls too
  | its ticks hang on some walls and take down from others at once, which one press cannot put back, and the question is
  where the server says which works each wall cannot show]`; a single work that hangs alone is not *up next*.

**15c, the scan: what you keep is the picture you pressed.**

Found while 15b was looked at, with nine real Keeps on 2026-12-24: *The Starry Night* and *The Third of May 1808* came
back as cropped details, *The Night Watch* as a book cover with the painter's name across it, and *Whaam!* as a
photograph of its maker standing before it. Each was a confirmed match by title and maker, and large enough, which is
all a Keep asked.

- **A Keep takes only a scan that shows the picture that was pressed.** The picture on the page is the reference: the
  scan's shape and its look are compared with it, and with the work's recorded size where there is one.
- **Of those that match, the best is taken**, by the ranking there is; the reference itself is among them where it is
  large enough.
- **Where none matches, the work waits in New arrivals**, saying that the copies found may show only part of it.
- **A person choosing among scans sees the whole pictures first**, and is told which look like a detail or something
  else; nothing is hidden from them and nothing they choose is refused. The scan they chose is the one a Keep takes, and
  no later search replaces it. `[DECISION: wanting a better one gives the choice up | it says that no scan held is one
  they would accept]`
- A once-over of works kept before this, asking on Today and on the work's page about any that would fail, was built and
  taken out again before release: `keep` is new in this release, so no library holds a work it could have asked about.
  Works waiting in New arrivals from before are compared when Keep is pressed on them.
- `[DECISION: the picture pressed is the file Wikidata names for the work, and is compared from two small copies, by
  whether one can be laid over the other and whether the paint is the same | set on 509 labelled pairs, wikidata-findings.md
  § A scan that is not the picture; a model would cost money at every Keep and answer differently twice]`
- `[DECISION: what cannot be compared waits, with its own reason | nothing says it shows the picture; it costs a press in
  New arrivals, where a wrong picture costs a wall. A work Wikidata has no picture of always waits]`
- `[DECISION: where the work's recorded size and its picture disagree, neither is believed and every scan waits | sizes
  are swapped on Wikidata, and pictures are of a room; believing either one takes or refuses the wrong scan]`
- `[DECISION: another impression of a print is the picture; the maker's other version of a painting is not | the plate is
  one, the canvases are two]`
- `[DECISION: a sculpture from another side is not compared, rather than something else | the angle is honest, and nothing
  here can tell it from a different cast]`

### Chunk 13: integration

Merges, the whole suites, the walk at two scales and two widths with real pictures, the change record, the boundary
review, the pull request.

## Status

Chunk 01 is committed. State is `prawduct-hook plan status`.

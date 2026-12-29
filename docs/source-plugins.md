# Writing a source plugin

For someone writing a plugin that finds or reads images for Arrt. The contract
the plugin is held to is `.prawduct/artifacts/source-plugins.md`, and what
installing one trusts is `.prawduct/artifacts/security-model.md` § Source
plugins. This page is how to write one against them. Deploying one into the
server's image is `deploy/README.md` § A private source plugin. Which holders are
built, and which are candidates, is `docs/source-inventory.md`.

## A plugin is a distribution with one entry point

A plugin is an installable Python package that registers one entry point in the
`arrt.sources` group. The entry point's name is the plugin's name, and the
object it names is a `SourcePlugin`:

```toml
[project]
name = "arrt-gallery"
requires-python = ">=3.14"
dependencies = ["httpx"]

[project.entry-points."arrt.sources"]
gallery = "arrt_gallery:PLUGIN"
```

- **Pick a name no other installed plugin uses.** The built-ins are `commons`,
  `artic`, `cleveland`, `getty`, `met`, `navigart`, `nga`, `rijksmuseum`, `smithsonian`, `smk`, `vam`, `wikidata` and `yale`. Two distributions registering one name load neither, so
  a plugin cannot replace a built-in by taking its name.
- **The name is permanent once rows carry it.** Every image the plugin's finder
  reports is stored under it, and acquisition and the health panel name the
  plugin by it.
- **Do not list `arrt` in `[project].dependencies`.** The server's image
  provides Arrt. The name `arrt` was unclaimed on PyPI when this was written
  (2026-10-03), so a resolver that did not find it installed would fetch
  whatever someone had published under it. Put it in a development group instead
  (§ Testing).

`SOURCE_ORDER` (comma-separated plugin names) sets which plugin wins a tie, and
plugins it does not name follow by name.

## The factory

```python
PLUGIN: Final = SourcePlugin(api_major=1, create=_create, claims=claims, museum="Tate")
```

A plugin that reads pages through a browser, and needs longer than the host's
default deadline (§ Deadlines), says so and which interface it needs:

```python
PLUGIN: Final = SourcePlugin(
    api_major=1,
    api_minor=5,
    create=_create,
    claims=claims,
    museum="The Museum of Modern Art",
    deadlines={"finder": 600, "reader": 600},
)
```

**Name the museum** (1.4): `museum` is what a curator reads wherever Arrt names
your source, on every page and in every sentence. Without it, your plugin's id
stands in, and the browser shows ids only in its debug view. One line of plain
text, at most 120 characters; anything else is refused at startup
(`source.museum_refused`) and the id stands. It is read whether or not the
factory declines.
`SourcePlugin` takes `museum` only from 1.4: on an older Arrt the keyword is a
`TypeError` at import and the plugin is left out, and since 1.5 the reason says
the plugin may need a newer Arrt. A plugin that must load on both passes it only
when `"museum" in SourcePlugin.__dataclass_fields__`.
The built-ins name their museum differently, with a module-level `MUSEUM`
constant beside the plugin rather than `museum=`. Arrt reads that constant only
from its own modules, so a plugin from elsewhere passes `museum=`.

**Say which minor you need** (1.5): `api_minor` is the newest interface minor
your plugin reads, `0` when you pass nothing. A plugin needing a newer minor
than the Arrt it is installed in is refused at startup, naming both ("it needs
source interface 1.7, and this Arrt is 1.6"), rather than loaded to fault on
the first call that reads a field this Arrt does not have. A plugin passing
`museum=` needs 1.4, and one passing `deadlines=` or `api_minor=` needs 1.5. Like
`museum`, `api_minor` and `deadlines` are a `TypeError` at import on an older
Arrt; pass them only when they are in `SourcePlugin.__dataclass_fields__` if the
plugin must load on one.

Arrt imports the module and calls `create` once at startup with a
`SourceContext`. The factory answers with `SourceParts` (any of a finder, a
reader and a collection), or with `Declined(reason)` when this deployment has not
configured the plugin.

- **Read your settings from `context.environ`**, never `os.environ`, and
  document the variables you read. A test can then build the plugin for a
  deployment that is not the process's own.
- **Decline rather than raise when a setting is missing.** The reason is logged
  at startup. A factory that raises is a load failure: Arrt starts without the
  plugin and names it on the health panel. The Art Institute's plugin declines
  without `ARTIC_USER_AGENT`.
- **The module is imported even when the factory declines**, and `claims` is
  called whether it loaded or not. Keep import free of I/O.
- `context.user_agent` is this deployment's `ACQUISITION_USER_AGENT`.
  `context.preview_max_bytes` bounds a preview read. `context.registry` is
  Wikidata, or `None` when the deployment has not named itself to it.
- `context.data_dir` (1.2) is a directory of your plugin's own,
  `ART_ROOT/sources/<your plugin's name>/`, or `None` when the deployment gives
  none, and also when your plugin's name is not one plain path segment (a letter
  or digit, then letters, digits, `.`, `_` or `-`), which the startup log names
  (`source.no_directory`). Create it when you first write. Keep there only what you can fetch again:
  it is not backed up. A plugin that keeps a copy of a holder's catalogue there
  meets the bounds `source-plugins.md` § A plugin's own directory sets (gzipped
  on disk, refreshed at most daily and conditionally, in memory only while
  asked). Read it with `getattr(context, "data_dir", None)` if your plugin should
  also load on an older Arrt, and decline when you need it and it is `None`.

`api_major` is the interface major the plugin was written for. Today that is
`1` (`API_VERSION` is `(1, 12)`). Arrt refuses a plugin written for another major,
by name, and loads one written for an older minor, because a minor only adds
optional capabilities. 1.1 added `ImageQuery.pages`, 1.2 `SourceContext.data_dir`,
1.3 the IIIF parsers (§ Reading IIIF), 1.4 `SourcePlugin.museum`, 1.5
`SourcePlugin.api_minor` and `SourcePlugin.deadlines`, 1.6 `LinkGone`
(§ Answers), 1.8 `JpegTiles`, `jpeg_tiles` and a tile locator's `headers` (§ Reading IIIF), 1.9
`read_preview`, `read_image_size`, `jpeg_size`, `ImageGone`, `IMAGE_HEAD_BYTES`, `check_fetchable` and
`UrlRefused` (§ A finder), 1.10 `FoundImage.culture`, `FoundImage.from_registry` and `Finder.list_works` (§ A finder),
1.11 `FoundImage.facts`, `RecordFacts`, `TextCredit`, `maker_life`, `own_size`, `height_by_width` and `one_line` (§ A finder), 1.12
`ImageSearchFailure`'s `retry_after` keyword and the function `retry_after` (§ Answers), and 1.7
`SourceContext.transport` and `SourcePlugin.tells`: build
every `httpx.Client` you ask your holder with on `context.transport`, and the
host tells Heresay what your `tells` label marks (a `TellFetch` for a GET of one
record, a `TellSearch` for a search, `None` for anything else). A label is asked
of every request, so keep it cheap; it never marks a request whose address
carries a key or another secret, since the address is told whole.

## Import from `arrt.library.sources` and nothing else

Everything a plugin needs is re-exported there: the factory types, `Finder`,
`FoundImage`, `FoundPage`, `ImageQuery`, `Reader`, `FetchLocator`,
`CollectionBrowse`, the exceptions, the registry types, the record enums, the
IIIF parsers, the bounded image reads and the host's address check.
Anything imported from elsewhere in `arrt` is not part of the interface and may
break in any release. Each type's contract is in its own docstring.

## What a plugin provides

At most one of each, in `SourceParts`:

| Part | Answers | Depends on |
|---|---|---|
| **finder** (`Finder`) | where is an image of this work? | the holder |
| **reader** (`Reader`, with `claims`) | given this page, how are its pixels got? | the protocol or page shape |
| **collection** (`CollectionBrowse`) | what does this collection offer to browse? | the holder |

### A finder

- `provider` returns the plugin's name. A plugin whose finder names another is
  not loaded, and an image reported under another name is a fault.
- `find_images(query)` returns `FoundImage`s, and `FoundPage`s for pages it found
  and does not read. `query.qid` is the work's Wikidata item when there is one.
- **`query.pages` (1.1) are the pages the run's web search read**, in its order.
  They are about the run's intent, not this one work: a search for an artist's
  paintings cites their gallery's artist page, so a finder that recognises a
  page looks for the work on it, and ignores every page it does not recognise.
  Arrt has checked each was a public http(s) address, and nothing more: what a
  page says is outside text. Read only pages of a shape you recognise, on that
  page's own host, and treat a page that is not the one expected as could not be
  asked. Empty for a Get.
- **`title` and `artist` are the holder's own words**, because the identity check
  judges them. Dimensions are the master's, never a preview's. Rights are
  recorded, never a reason to leave an image out.
- **A record that names no maker sets `culture`** (1.10) to the place or people
  the holder prints in the maker's place ("Japan"), and leaves `artist` `None`.
  A holder that names a culture as the maker itself ("Moche") sets `artist` to it
  as it would a person's name. The identity check accepts an asked artist keyed
  equal to either, less a trailing "culture" ("Moche culture" asked, "Moche"
  recorded), as it accepts the artist's own name. At most 2,000 characters, like
  `artist`.
- **An image named by the work's Wikidata item rather than a holder's record sets
  `from_registry = True`** (1.10): a finder that reports the item's label and
  creator as `title` and `artist`, as Commons does, says so, and the review card
  then says Wikidata was compared and no museum record. A plugin built for 1.9
  sets neither field, and its images are judged and worded as before.
- **What the same record says of the work goes in `facts`** (1.11), a
  `RecordFacts`: its `date`, `medium`, `dimensions`, `description` and its maker's
  `nationality`, `born` and `died`. Arrt fills a kept work's empty fields from the
  image it is accepted on, so the holder is not asked twice. **Give a fact only
  where the record is sure of it**: each is written once and stays, so a year the
  record calls approximate, a frame's size, or the years of a master whose
  workshop made the work are left `None`. A `description` is HTML (escape plain
  text), in English, and needs its `credit`: a `TextCredit` naming the holder, the
  page's `https` address and the licence the holder states for that text. The address becomes a link in the
  curator's browser, so build it from the record's id, or check that its host is the
  holder's: never pass on an address a record gives. A description
  without a credit is not used, so give none where the holder states no licence.
  `maker_life("French, 1859–1891")` reads a maker's printed line, `own_size` picks
  the work's own size out of a list with its frame's, `height_by_width` joins two
  measurements kept apart, and `one_line` tidies a label's text; each answers
  nothing for what it cannot read for certain.
- **An image read from a page the work's Wikidata item records is identified by
  that link**, under whatever title the holder gives it; the artist is still
  checked. It holds only when the image's `url` is the page exactly as the item
  spells it (`Registry.pages_about`), so a finder working from those pages records
  that address, not one of its own spelling. Anything else falls back to the title.
- **A finder that reads a holder's page of an artist's works may list it**
  (1.10), with a method `list_works(page, artist)` answering the `FoundImage`s
  the page shows for that artist, in the holder's own words, or raising
  `ImageSearchFailure` when the page could not be read. Arrt asks it only of the
  plugin whose `claims` takes the page, and only for a page a run's search cited
  that phase 1 named as an artist's page at a gallery whose excerpt named no
  works. It takes at most 24 of them, in the page's order, proposes each by its
  title and artist (the artist it asked for, where you name none), and phase 2 then asks the finders for each as for any
  proposed work, with the page among `query.pages`, so your `find_images` should
  find a listed work on the page it was listed on. 1.10 also added this method;
  a finder without it, as one written for 1.9, is never asked.
- `fetch_preview(url)` returns the preview's bytes or `None`, and **must stop
  reading at `context.preview_max_bytes`**: the URL is a foreign service's
  choice. **Call `read_preview(client, url, max_bytes=context.preview_max_bytes,
  allowed=…, provider=…, museum=…, headers=…)`** (1.9), as every built-in does.
  `allowed` is your static host predicate, asked before any request: name the
  one image host your previews come from, and an aggregator whose images live
  on many hosts composes `check_fetchable` into it (it raises `UrlRefused` for an
  address that is not public; it resolves the name, so keep it out of an offline
  test with its `resolve=` argument). The read follows no redirect, refuses a
  body past the ceiling rather than truncating it, answers `None` for every way
  a preview does not arrive, and logs each with one set of fields
  (`phase_two.preview_failed` with a `reason`, `phase_two.preview_too_large`
  with `ceiling_bytes`), its URL cut to the address.
- **An image's pixel size from its head** is `read_image_size(client, url,
  allowed=…, headers=…)` (1.9): a ranged read of at most `IMAGE_HEAD_BYTES` that
  stops at the JPEG frame and answers its `(width, height)`, or `None` when
  there is none. It raises `ImageGone` (an `ImageSearchFailure`) for a 404 or
  410, and `ImageSearchFailure` for anything else that is not an answer.
  `jpeg_size(head)` reads the size from bytes you already hold.
- **A finder that offers only pages says so** with a class attribute
  `offers_images = False`. Arrt then never counts its answer as a source having
  answered, so a work only it answered for waits instead of being recorded as
  held by nobody. The Wikidata plugin is the example.

### A reader

- `claims(url)` is on the `SourcePlugin`, not the reader. It must be **static (no
  I/O and no settings) and narrower than a path**: check the host as well,
  because another site's `/objects/42` must not be sent to yours.
- **Claim only the URL shape your finder records.** Arrt sends a stored source to
  the first plugin that claims its URL, whoever found it. If another plugin reads
  the same holder another way (the public `met` reads the Met's API; a private
  plugin would read its web pages), two plugins claiming one shape would send one
  plugin's rows to the other's reader. So each records, and claims, its own
  (`source-plugins.md` § One holder, two plugins).
- `read(url)` returns `FetchLocator.direct(url)` (an image), `.tiles(url)` (a
  URL `dezoomify-rs` reads, such as a IIIF `info.json`, or a service's base URI
  with `jpeg`, § Reading IIIF), or `.none(reason)` (the
  page is the expected one and shows no image).
- A reader says how to fetch and never fetches the image itself.
- **A plugin with a reader declares `claims`, and one that declares `claims`
  provides a reader.** Either alone is refused at startup ("it declares claims
  and provides no reader"), since every URL it claimed would fail, or none would
  ever reach it.

### Reading IIIF

Since 1.3 the interface carries parsers for the IIIF answers a plugin has
fetched. They do no I/O: you fetch with your own bounded client, from your own
hosts, and check that a service is on a host you trust before you read it.

- `manifest_images(manifest)` gives each canvas of a Presentation 2 or 3
  manifest as a `CanvasImage`: its image service (or `None` when its image is a
  plain file), its stated size, its label and its own metadata.
  `manifest_metadata(manifest)` gives the manifest's metadata, each label with
  all its values.
- `ImageService.from_info(info)` reads an Image API 2 or 3 `info.json` into the
  original's size and any limit the service declares (`maxWidth`, `maxHeight`,
  `maxArea`).
- `service.locator(direct_max_side=…)` answers one request for the original
  (`full/full` in 2, `full/max` in 3) when nothing declared is below it and its
  long side is at most the number you give, and the tiles otherwise. The number
  is yours because servers fail large requests they never declared a limit for:
  Yale's answered HTTP 500 for a 46,800-pixel original.

- `jpeg_tiles(info)` (1.8) reads an `info.json`'s tile sizes into a `JpegTiles`, for
  `FetchLocator.tiles(service, jpeg=…)`, where `service` is the service's base URI.
  Use it only for a holder that refuses the PNG tiles it lists: the tile fetcher asks
  for PNG wherever it may, and PNG loses nothing. `artic` is the example.

Each raises `ImageSearchFailure` for a body that is not the shape expected. `yale`
is the example.

`FetchLocator.tiles(url, headers=…)` (1.8) takes headers, as pairs of a name and a
value, sent with each request for the image. They are for a holder that asks callers to say who they are in
a header of its own, so only `From` and a name ending in `-User-Agent` are taken, with
a value of one line of printable ASCII; anything else is a `ValueError`. Never put a
secret in one: the tile fetcher is handed it as an argument, and sends it on to
wherever the holder redirects. With `jpeg`, `url` is the service's base URI, and one
ending in `/info.json` or `/` is a `ValueError`. A plugin that uses either declares
`api_minor=8`.

## Answers, and the page that is not the page

| Answer | Finder | Reader |
|---|---|---|
| holds nothing | an empty list | `FetchLocator.none(reason)` |
| the page is gone (1.6) | raise `LinkGone` | raise `LinkGone` |
| could not be asked | raise `ImageSearchFailure` | raise `ImageSearchFailure` |
| cannot answer this kind of work | raise `ImageQueryUnanswerable` | `claims` returns `False` |

**The page is gone** (1.6) is the holder's own answer that it no longer has
the page: a 404 or a 410, or its "no such object". A finder raises `LinkGone`
only when *every* page the work's registry item links at its holder is gone;
one gone page beside another that answered is the other's answer. A reader
raises it when the page it was given is gone. It is an answer, not a failure
to ask: the run counts the source as having answered, holding nothing, so a
work only it might have held is settled rather than searched again for ever,
and acquisition records the source's fetch as `link_gone` and asks no more
until the work's Wikidata item changes or someone presses Retry.

**Could not be asked, and for how long** (1.12). Where the holder says when it may be
asked again, a finder passes that on: `raise ImageSearchFailure("rate limited",
retry_after=retry_after(response.headers.get("retry-after")))`. The function
`retry_after` reads both forms of the header, seconds and a date, and answers `None`
for anything else, which is the keyword's default. A work somebody pressed *Keep* on is
searched for again by itself a few times, never sooner than that, and its page says when.
A plugin that uses either declares `api_minor=12`.

`LinkGone` is a subclass of `ImageSearchFailure`, so the change is one word
where you raise for a dead link today, and your own `except
ImageSearchFailure` still catches it. An Arrt older than 1.6 has no such name:
a plugin that must load on one imports it as
`getattr(arrt.library.sources, "LinkGone", ImageSearchFailure)`, and there a
dead link is "could not be asked", as it was before. Declare `api_minor=6`
only if the plugin should refuse to load on an older Arrt instead. A plugin
written for 1.5 never raises it, and is treated exactly as it was.

**What Arrt records of a reader's answer, and when it asks again.** Each
acquisition records what its fetch said beside the coarse status (`ok`,
`partial_tiles`, `failed`), which is all an older Arrt reads; the queue retries
by it, and Activity › Queue groups failed works by it and the plugin:

| Outcome | From | Coarse status | Asked again |
|---|---|---|---|
| `ok` | the image was fetched whole | `ok` | `held` |
| `partial_tiles` | the image was fetched, a few tiles missing | `partial_tiles` | `held` |
| `none_held` | the reader's `FetchLocator.none(reason)` | `failed` | `settled` |
| `link_gone` | the reader raised `LinkGone` | `failed` | `settled` |
| `unasked` | the reader raised `ImageSearchFailure`, or did not answer in time | `failed` | `next_pass` |
| `faulted` | the reader raised anything else, or answered in a shape not allowed | `failed` | `next_load` |
| `failed` | anything else: the fetch itself failed, an address was refused | `failed` | `schedule` |

`held`: not a failure. `settled`: not again until Retry, or until the work's
Wikidata item is another. `next_pass`: on the acquisition queue's next pass,
never given up. `next_load`: once Arrt next starts and loads its plugins.
`schedule`: after each wait `RETRY_AFTER` holds
(`arrt/src/arrt/library/acquisition/queue.py`), then given up until Retry.

**A page that is not the page you expected is "could not be asked", never
"holds nothing."** A site that answers HTTP 200 with "This site is unavailable"
has told you nothing about what it holds. Check for the shape you expect, and
raise `ImageSearchFailure` when it is absent.

**What you answer is checked.** An image's `estimated_width` and
`estimated_height` are positive whole numbers or `None` (not a string, not `0`,
not `True`); its `title` is text and its `title`, `artist` and `culture` at most
2,000 characters, as is a `FetchLocator.none` reason; its `from_registry` is a bool; a preview is at most
`context.preview_max_bytes`. Anything else is a fault, as below, and a preview
past the ceiling is also the `None` of a failed preview. An image whose `facts`
are not a sound `RecordFacts` (a text past 2,000 characters, a description past
20,000, a year that is not a whole number, a credit whose page is not `https`) is
kept without them, and the journal says which plugin and what was wrong.

**What you yield before you fail is kept.** A finder whose `find_images` is a
generator that yields an image and then raises `ImageSearchFailure` (or
`ImageQueryUnanswerable`) has said that image: the run judges it beside the
other sources' answers, and the source still counts as could not be asked. What
a finder yielded before it faulted is not kept.

**Anything else you raise is a fault.** Arrt contains it to the call, logs it at
error with the traceback (`event=source.plugin_fault`), counts it on the health
panel, and records the call as could-not-be-asked. That keeps one broken plugin
from stopping a run. It is not a way to answer: a plugin that faults on every
call reads as a broken plugin on the panel.

## Deadlines

**Arrt waits for each call into your plugin for a bounded time, and a call that
misses it is "could not be asked".** By default a `find_images` or a `read` gets
60 seconds, a `fetch_preview` 30, and a collection's `browse` 120. A call past
its deadline is answered for you, as if you had raised `ImageSearchFailure`
(a preview as `None`, a browse as `CollectionBrowseFailure`); it is logged
(`event=source.plugin_deadline`), counted against your plugin on the health
panel beside its faults, and the work is asked again later. It is not a fault.

**A plugin that needs longer says so**, with `deadlines`: a mapping from any of
`"finder"`, `"reader"`, `"preview"` and `"browse"` to seconds. A kind you do not
name keeps its default. Each value is a number of seconds above zero and at most
Arrt's ceiling, 3,600 seconds; anything else (more than 3,600, zero or less, not
finite, not a number, or a kind not in that list) leaves the plugin out at
startup, named with the reason. Declare the time your own bounds allow a call at
its worst, because Arrt cuts it off at what you declare: a browser plugin whose
page may take 1,012 seconds, queue included, declares at least that.

**Arrt cannot stop your call; it stops waiting for it.** Python cannot stop a
thread, so the call goes on running, on a daemon thread of its own. When it
returns, whatever it returned or raised is discarded and logged
(`event=source.plugin_late`): the run or look that asked has already settled
without it. At most four of your calls run past their deadline at once; while
four do, a new call to your plugin is answered "could not be asked" at once,
without being made, until one of them returns. So bound your own work as well
(every read, every lock you wait for, every child process): a call that never
returns holds its thread for the life of the process.

**A run answers within a window, not at your deadline** (since wave 2b). Every
finder is asked at once; once a source of images has answered and 30 seconds have
passed (`ANSWER_WINDOW_SECONDS`, `arrt/src/arrt/library/discovery/pool.py`), the run
answers with the sources that answered, and a source still asking is *owed* an
answer for that work. If your answer comes later, it is written to the work's search
record and the work's next pass reads it, waiting for your plugin as long as its
deadline allows; so a long deadline no longer holds every other source's answer on
this pass. A run in which no source of images has answered by the window waits on
for the first that does, never past the slowest deadline. A look waits behind a run
asking your plugin, and asks it again once the run is done or has given up.

**While your plugin owes one answer, it is not asked another question** (since wave
2b; `OWED_CALLS_PER_PLUGIN`, 1, in `arrt/src/arrt/library/sources/loading.py`). A call
the run stopped waiting for, still inside its deadline, is owed. While one is, neither
a run going from work to work nor a pass of the acquisition queue starts another call
to your plugin: the work is not asked at your source, as a held-back pass leaves it (no
search recorded, its queue row unchanged, nothing counted against your plugin). The
queue asks about it when the owed call ends, whether it answered or passed its
deadline, and looks again within five minutes if that wake is lost
(`NOT_ASKED_RECHECK_SECONDS`); a run does not come back to it. A look, a preview or
Ask makes its one call and is never refused for an owed one.
So a slow museum is asked one owed question at a time, where a run going from work to
work would otherwise start one per work. The journal says so
(`event=image_pool.still_asking` for a run, `event=source.plugin_still_asking` within a
pass, each with how many calls are owed). A look, a preview and Ask, which are neither
a run nor a pass, make their call all the same.

**Within one pass, a plugin that keeps answering "could not be asked" is not asked
again until the next** (since wave 2b; `HOLD_BACK_AFTER`, 3, in
`arrt/src/arrt/library/sources/loading.py`). A pass is the acquisition queue's over
the works it owes, or phase 2's over one run's works. After three "could not be
asked" answers in a row from your plugin in one pass (an `ImageSearchFailure` or a
missed deadline), the rest of that pass does not call it: the works it would have
been asked about are **left exactly as they were**, their queue rows unchanged (no
new failure, no new `failed_at`) and no search recorded, and the next pass asks
again from a fresh count. Any other answer resets the count. Outside a pass (a look,
a preview, Ask) nothing is held back. The journal says it once per pass per plugin
held back (`event=source.plugin_held_back`, with `not_asked` and `after`). The cost
is that a plugin that fails three unrelated asks in a row waits for the next pass.

**Your calls may arrive on any thread, and several at once.** Each call runs on
a thread started for it, which is how Arrt can stop waiting for it, so no two
calls are promised the same thread, nor the thread that called `create()`; and
a run, a look and a browse can call your plugin at the same moment, a late call
still running beside them. So hold nothing that works only on the thread that
made it: no `sqlite3` connection made with its default `check_same_thread`, no
synchronous Playwright browser, page or context, no `threading.local` you expect
to find filled on the next call, nothing an event loop owns. Make such a thing
on the thread that uses it, inside the call (and close it there), or give it a
thread of its own that your calls hand work to and wait on, bounded. Whatever
your calls share (a cache, a pace, a file) is guarded by a lock of your own. An
`httpx.Client` is safe to share across threads, which is how the built-in
plugins hold theirs; NGA's open-data copy, the one other thing a built-in keeps
between calls, sits behind its own lock.

## What Arrt does for you, and what it does not

**Arrt does:**

- wait for each call no longer than its deadline (§ Deadlines);
- fetch every locator a reader returns, after its own address check (http or
  https, a public address, no `.local` name) on the URL in the locator, with the
  size bounds and the tile cache. A direct fetch re-checks every redirect hop.
  A tiled fetch hands the checked URL to `dezoomify-rs`, which fetches the tiles
  that URL names itself;
- check the address of every page in `query.pages` before your finder sees it
  (the same check: http or https, a public address, no `.local` name), and drop
  one it refuses. That is one check, of the address as cited, at that moment;
- decide a work's identity, its rights record, duplicates, review, quality,
  spending and storage, so a plugin writes no record (what it may keep in its
  own directory is a copy of what it can fetch again);
- cut the query string from every URL in its log and on the health panel,
  including in the message of anything your plugin raises.

**Arrt does not check the requests your plugin makes itself**: the search in
`find_images`, the preview in `fetch_preview`, and any page `read` asks for. Your
code runs inside Arrt, with Arrt's network. So:

- ask only the hosts your plugin is about, and in `read`, only hosts `claims`
  accepts. A page in `query.pages` widens that to the page's own host, and no
  further: a redirect from it, and anything you read after it, are your requests
  and unchecked, so keep them on that host and bound them. The host's name can also answer differently when you look it up
  than when Arrt checked it, so a plugin that must never reach the LAN checks
  the address it connects to;
- bound every read;
- send `context.user_agent`, or your own setting where the site asks callers to
  identify themselves;
- ask per work, never walk a site. robots.txt does not bar a single request for
  a work someone asked for (`source-plugins.md` § Trust), because that is not
  crawling, and a plugin that crawled would be the case it is written for;
- put no key in a URL you raise or log. The log cuts query strings, but only
  from a URL that is encoded, as an HTTP client's own error is.

## Testing

**Install Arrt beside your plugin in a development group**, from the commit your
server's image is built from:

```toml
[dependency-groups]
dev = ["arrt", "pytest"]

[tool.uv.sources]
arrt = { git = "https://github.com/brookstalley/arrt", subdirectory = "arrt", rev = "<commit>" }
```

A development group is not part of the wheel's metadata, so the built plugin
still names no `arrt` dependency.

**Test your parts directly, with the HTTP client injected.** Let each part take an
`httpx.Client` and drive it through `httpx.MockTransport`, so the code under test
is the real parser against recorded answers. Cover the gap-5 page, and a URL on
another host that `claims` must refuse. A complete reader, with its tests:

```python
"""A reader for one gallery's object pages, as an Arrt source plugin."""

from typing import Final
from urllib.parse import urlsplit

import httpx

from arrt.library.sources import FetchLocator, ImageSearchFailure, SourceContext, SourceParts, SourcePlugin

_HOST: Final = "gallery.example.org"


def claims(url: str) -> bool:
    """An object page on the gallery's own host. Static: no I/O, no settings."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (parts.hostname or "").lower() == _HOST and parts.path.startswith("/objects/")


class GalleryReader:
    def __init__(self, *, user_agent: str, client: httpx.Client | None = None) -> None:
        self._http = client or httpx.Client(timeout=20)
        self._headers = {"User-Agent": user_agent}

    def read(self, url: str) -> FetchLocator:
        try:
            response = self._http.get(url, headers=self._headers)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise ImageSearchFailure(f"The gallery could not be asked for {url}: {type(error).__name__}") from error
        page = response.text
        if 'class="object-record"' not in page:
            # Not the page this reader reads: an error page served with 200 is
            # "could not be asked", never "no image".
            raise ImageSearchFailure(f"{url} did not answer with an object record.")
        marker = 'data-iiif="'
        start = page.find(marker)
        if start == -1:
            return FetchLocator.none("The gallery's record shows no image of this object.")
        service = page[start + len(marker) : page.index('"', start + len(marker))]
        return FetchLocator.tiles(f"{service.rstrip('/')}/info.json")


def _create(context: SourceContext) -> SourceParts:
    return SourceParts(reader=GalleryReader(user_agent=context.user_agent))


PLUGIN: Final = SourcePlugin(api_major=1, create=_create, claims=claims)
```

```python
import httpx
import pytest

from arrt.library.sources import FetchLocator, ImageSearchFailure, LocatorKind
from arrt_gallery import PLUGIN, GalleryReader

PAGES = {
    "/objects/1": '<div class="object-record" data-iiif="https://iiif.example.org/1/"></div>',
    "/objects/2": '<div class="object-record"></div>',
    "/objects/3": "<p>This site is unavailable</p>",
}


def reader() -> GalleryReader:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=PAGES[request.url.path]))
    return GalleryReader(user_agent="test", client=httpx.Client(transport=transport))


def test_claims_only_the_gallerys_own_object_pages():
    assert PLUGIN.claims("https://gallery.example.org/objects/1")
    assert not PLUGIN.claims("https://elsewhere.example.com/objects/1")


def test_an_object_with_an_image_service_is_read_as_tiles():
    assert reader().read("https://gallery.example.org/objects/1") == FetchLocator.tiles("https://iiif.example.org/1/info.json")


def test_a_record_with_no_image_says_so():
    assert reader().read("https://gallery.example.org/objects/2").kind is LocatorKind.NONE


def test_a_page_that_is_not_a_record_could_not_be_asked():
    with pytest.raises(ImageSearchFailure):
        reader().read("https://gallery.example.org/objects/3")
```

**Then check that Arrt loads it**, from the entry points your installed package
registers:

```python
from arrt.library.sources import SourceContext
from arrt.library.sources.loading import load_sources

roster = load_sources(SourceContext(environ={}, user_agent="test", preview_max_bytes=1_000_000))
print([(reading.name, str(reading.state), reading.reason) for reading in roster.observe()])
```

Your plugin should read `loaded`, or `declined` with your reason. A typo in the
entry point passes every test of the parts and fails only here. (`loading` is
Arrt's, not the interface, which is why this check belongs in a script rather than
in the plugin.)

### A plugin tested as the host runs it

Testing your parts directly shows your parser is right. It cannot show what Arrt
*makes* of what your parts answer: whether a `LinkGone` settles the work or asks
it again, which outcome a reader's `none` is recorded as, whether an image of
another artist survives phase two, what a call past your deadline looks like.
`arrt.library.sources.testing` answers those by running the host's own code on
your plugin, offline, so a plugin tested with it cannot pass in your suite and
behave otherwise in a server. **Your plugin never imports it; your tests do.**
`arrt.library.sources` does not import it either.

```python
from arrt.library.sources import ImageQuery
from arrt.library.sources.testing import AskOutcome, FetchOutcome, RetryRule, host

from arrt_gallery import PLUGIN


def test_a_dead_page_settles_the_work_and_is_not_asked_again():
    gallery = host(PLUGIN, name="gallery")  # `name` is what pyproject.toml registers

    asked = gallery.ask(ImageQuery(title="Nighthawks"))
    read = gallery.read("https://gallery.example.org/objects/9")

    assert asked.outcome is AskOutcome.LINK_GONE
    assert (read.outcome, read.again) == (FetchOutcome.LINK_GONE, RetryRule.SETTLED)
```

What it does, and each answer comes from the host's code, never from a copy of
it:

- `host` loads the plugin with the loader a server uses (`load_sources`): the
  version checks, the deadlines you declared, the containment of your faults
  and the scrubbing of your words. A plugin the host refuses is refused here,
  and its `reading` says why; asking it raises `NotAvailable`. Given an entry
  point rather than a `SourcePlugin`, it loads it as the host does, so a typo in
  `pyproject.toml` fails here.
- `ask` asks your finder one question, the way a run and a look do, and says how
  the pool sorted the answer: `answered`, `declined`, `unreachable` (a fault and
  a missed deadline included, told apart by `faulted` and the counts in
  `reading`) or `link_gone`.
- `resolve` runs phase two on that answer with your plugin as the only source:
  the images kept, which gates refused the rest, and whether the work waits to be
  asked again (`waits`) or is settled. `judge` is phase two's verdict on one image
  you hold, asking your plugin nothing.
- `read` acquires a stored source whose URL your plugin claims, through the
  roster's routing, your reader under its deadline and containment, and the
  acquisition code that sorts the answer into an outcome. It stops where the
  host would fetch: `fetch` says what it would fetch, after the host's address
  check, and nothing is downloaded. `again` is the acquisition queue's own rule
  for the outcome.

It reaches no network and writes nothing outside a directory of its own. It does
not cover previews or collections. Your finder's and reader's own requests are
yours: give them the transport your tests use, as above.

**What is public.** Exactly these names, with these parameters and fields, and
nothing else in the module:

| Name | What it is |
|---|---|
| `host` | loads a plugin as the host does, and returns a `PluginHost` |
| `PluginHost` | the loaded plugin: `name`, `reading`, `ask`, `resolve`, `judge`, `read` |
| `Reading` | what the host has counted of the plugin since `host` loaded it |
| `Asked` | how the host sorted one finder answer |
| `Settled` | what phase two made of the answer, the plugin the only source |
| `JudgedInstance` | one image phase two kept, as it judged it |
| `Read` | what acquisition records of a stored source the plugin claims, and does next |
| `WouldFetch` | what the host would fetch after a reader's answer |
| `NotAvailable` | raised for a plugin that did not load or has no finder |
| `AskOutcome` | the pool's four ways to take an answer (re-exported) |
| `FetchOutcome` | the seven outcomes above (re-exported) |
| `RetryRule` | when the host asks again, the table above (re-exported) |
| `UnresolvedReason` | the gate that refused an image or a work (re-exported) |

| Callable | Parameters |
|---|---|
| `host` | `(plugin, *, name=, environ=, registry=, user_agent=, preview_max_bytes=, data_root=, wait_for=)` |
| `PluginHost.ask` | `(query)` |
| `PluginHost.resolve` | `(query, *, minimum_long_edge_px=)` |
| `PluginHost.judge` | `(query, found, *, minimum_long_edge_px=)` |
| `PluginHost.read` | `(url, *, resolve=)` |

| Result | Fields |
|---|---|
| `Reading` | `state, reason, faults, unasked, answered, last_fault, last_unasked` |
| `Asked` | `outcome, images, pages, failure, faulted` |
| `Settled` | `instances, refusals, pages, waits` |
| `JudgedInstance` | `found, confidence, meets_minimum, rationale` |
| `WouldFetch` | `method, url, jpeg, headers` |
| `Read` | `plugin, outcome, again, detail, fetch, unavailable` |

`wait_for` is the loader's own seam for how a call is waited for, so a test can
run a deadline of minutes on a clock it moves: it is given the call's
`threading.Event` and the deadline in seconds, and answers whether the event was
set. `resolve` on `read` is the address check's lookup of a name; the default
answers every name with a public address.

**When the interface moves.** The helper follows the interface's own version
rule (`API_VERSION` above, § Versioning and errors): within a major, a name, a
parameter and a field stay and keep their meaning; a minor may add a name, a
field or a keyword parameter with a default; a removal or a changed meaning is a
new major. What your test asserts about a plugin stays true across minors for
the reason the plugin does: the helper runs the host as it is, so a plugin
written for 1.5 and tested on 1.7 is tested against 1.7's rules, and gets the
outcome a 1.7 server gives it. A test that lists every member of `AskOutcome`,
`FetchOutcome` or `RetryRule` is the one that a minor can break, as it can break
any code that does: compare to the members you mean. To pin the version you test
against, pin Arrt's commit, as above.

**The built-ins are the examples**, written against the same interface and held
to it by a test:

| Plugin | Shows | Its tests (`arrt/tests/unit/`) |
|---|---|---|
| `artic` (`arrt/src/arrt/library/sources/artic.py`) | a finder, a reader and a collection; declining without its setting; `claims` checking host and path | `test_artic_client.py`, `test_artic_browse.py` |
| `met` (`met.py`) | a finder that finds by item when a registry is configured and searches otherwise; a reader; `claims` taking only the URL shape it records; an image's size read from its header | `test_met_source.py` |
| `smk` (`smk.py`) | a finder that reads the item's own pages, of several spellings, and reports each image under the page exactly as the item spells it; `claims` taking those spellings and the API's object URL; rights read from the holder's own statement, in copyright included | `test_smk_source.py` |
| `navigart` (`navigart.py`) | a finder that reads only the item's own pages, of one platform serving many collections, with a static table saying which collection is asked where; a plugin that offers its reader alone when it has no registry to find with; a holder's surname-first name put in reading order for the identity check | `test_navigart_source.py` |
| `nga` (`nga.py`) | a plugin that keeps a copy of a holder's open data in its own directory (`context.data_dir`), refreshed conditionally at most daily and released from memory when idle; a reader answering tiles for an original and a direct fetch for a capped copy; declining without a directory | `test_nga_source.py` |
| `yale` (`yale.py`) | a reader that never fetches the page it claims (a challenged one), reading the number out of it and asking the museum's IIIF manifest instead; the IIIF parsers choosing one request or the tiles; rights read from the canvas, not the manifest's licence for its record | `test_yale_source.py`, `test_iiif_helper.py` |
| `getty` (`getty.py`) | a finder asking a holder's SPARQL endpoint, mapping the item's page IDs in one question and searching by maker, then title, otherwise; outside text written into a query only inside a string literal; a holder's own title chosen to match the one asked; an attribution ("Workshop of") kept in the artist for the identity check | `test_getty_source.py` |
| `rijksmuseum` (`rijksmuseum.py`) | a finder that follows a holder's Linked Art records three hops to an image service, searching by maker and title otherwise and asking once more without accents when the holder's spelling differs; an image service whose declared area sends most originals to the tiles; evidence for an attribution ("signed by artist") dropped from the artist, and an attribution ("attributed to") kept | `test_rijksmuseum_source.py` |
| `cleveland` (`cleveland.py`) | a search whose hits are whole records, so a work costs one request; a stated image size reported as stated, with the live test holding it to the file's own; a holder's qualifier ("attributed to") kept before the maker | `test_cleveland_source.py` |
| `vam` (`vam.py`) | a loose search narrowed to the kinds of object it is about by a type vocabulary; a surname-first name put in reading order; a copy after a master written as the copyist's ("David Lucas after John Constable"); a IIIF service's declared cap deciding one request or the tiles | `test_vam_source.py` |
| `smithsonian` (`smithsonian.py`) | declining without its key, which travels in a header so no address carries it and `tells` can mark its searches; an API spanning many units, searched in the art units and each row's unit checked again; an original behind a redirect, asked for with none followed and its `Location` checked before its head is read for the size; credits read by role, a sitter and a former attribution left out and a print "after" a painter kept as its engraver's | `test_smithsonian_source.py` |
| `commons` (`commons.py`) | a finder that needs the registry and looks works up by item: the item's image and each file a statement marks as its reproduction (one search, bounded), each once; its images `from_registry` | `test_commons_source.py` |
| `wikidata` (`wikidata.py`) | a finder of pages only, with `offers_images = False` | `test_wikidata_pages.py` |

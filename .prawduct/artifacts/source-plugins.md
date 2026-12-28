# Source Plugins

Started 2026-10-03. How Arrt finds and reads images through plugins: what a
plugin is, what it may provide, what Arrt keeps for itself, and how the
interface changes over time.

**Who decided what.** The owner ruled that sources are plugins, that a plugin is
a Python package loaded inside Arrt, that the Art Institute and Commons are the
examples, and that plugins are per protocol (`re-architecture.md` § Sources are
plugins). The owner agreed the split between finding and reading below. The
rest, every name, rule and decision marked *mine*, is the agent's (2026-10-03)
and open to challenge as such.

## Finding and reading are different jobs

Getting an image of a work takes two steps, and they depend on different
things:

- **Finding** answers *where is an image of this work?* It depends on the
  **holder**: only MoMA knows what MoMA holds.
- **Reading** answers *given that page, how do I get the pixels?* It depends on
  the **protocol** or the **page's shape**: a IIIF image service, a Google Arts &
  Culture page, an Artlogic gallery page, an Art Institute object, a Commons
  file.

Every finder ends in a URL, and readers claim URLs. So a URL from any route
(a finder, a pasted link, the model's web search) reaches the same readers.

Until 2026-10-03 one protocol, `ImageSearch`, did both: the Art Institute's
client searched *and* resolved its own tiles (`tile_url`), and acquisition picked
a resolver by the provider's name (`RESOLUTION_REQUIRED`, `tile_targets`). This
contract separates them: `Finder` (`library/discovery/images.py`) only finds, and
a `Reader` (`library/sources/reading.py`) only reads.

## Three layers

| Layer | Owner | Input → output | Examples |
|---|---|---|---|
| **Finder** | a plugin, per holder; or the Wikidata finder, for every holder Wikidata records | a work → candidate images, with what the holder calls the work and the size where known; and pages it found and does not read (`FoundPage`) | the Art Institute's search API; an Artlogic site's artist page; Wikidata's holder IDs |
| **Reader** | a plugin, per protocol or page shape | a URL it claims → how to fetch the image (§ Fetch locators) | an Art Institute object (resolved to IIIF); later a IIIF manifest, a Google Arts & Culture asset |
| **Fetcher** | Arrt, never a plugin | a fetch locator → the master, on disk | direct HTTP; tiles through `dezoomify-rs` |

A plugin provides at most one finder, at most one reader (which may read many
URL shapes), and at most one collection to browse (`CollectionBrowse`,
`library/discovery/browse.py`, which the Art Institute offers today). It provides
no fetcher. *Mine:* one finder, because the images it reports are recorded under
the plugin's own name, so a stored row names the plugin that found it; one
reader, because which URLs it reads is declared once, on the plugin (§ Which
plugin reads a URL). *Mine:* plugins that serve the image's
bytes themselves (paid, local, or behind a login) are the planned next
capability, and come with the first plugin that needs one (§ Not in version 1).

### Which plugin reads a URL

A plugin declares `claims(url)`: static, with no I/O and no configuration, so
Arrt can ask it of a plugin that declined as well as one that loaded. Acquisition
routes a stored source by its URL, never by the provider that recorded it:

- **claimed by a loaded plugin:** its reader decides the fetch;
- **claimed by a plugin installed and not loaded:** a deployment fault naming the
  plugin and its own reason (`SourcePluginUnavailable`). This is the Art
  Institute without `ARTIC_USER_AGENT`;
- **claimed by none:** fetched as recorded, as before plugins. This covers the
  2024 seed's Google Arts & Culture rows and Commons' direct image URLs, which
  need no plugin.

**One exception uses the provider.** A plugin that failed before Arrt got a
`SourcePlugin` from it (an import error, an entry point naming something else, a
name two distributions share) has no `claims` to ask. A row recorded under its
name, and claimed by no other plugin, is then a deployment fault naming it.
That is stricter than for a declined plugin, whose `claims` can be asked. A row
recorded under a broken plugin that claims nothing, as Commons claims nothing,
pauses too, though it would fetch as recorded. What a broken plugin claims cannot
be known, and pausing names the fault, records nothing against the source, and
clears once the plugin loads. *Mine,* 2026-10-03, after review found an Art
Institute row going to the tile fetcher, which cannot read an object page, and
being recorded as a failed source.

A source whose provider is not installed at all cannot be told apart from a 2024
seed provider (`google_arts_culture` was never a plugin), so it is fetched as
recorded and journalled (`acquisition.unclaimed`). A claims check must be
narrower than a path: the Art Institute's checks the museum's hosts as well as
`/artworks/<id>`, because another site's `/artworks/91194` must not be sent to
the museum.

### One holder, two plugins

Added 2026-10-06, when the owner asked how a public Met plugin (its open API,
public-domain images only) and a later private one (its web pages, behind a bot
checkpoint, for in-copyright works) would live together.

**Two plugins for one holder claim disjoint URL shapes, and each records the URL
its own reader reads.** Routing is by URL, so with one shape claimed by both,
`SOURCE_ORDER` would pick one reader for both plugins' rows. The Met's API reader
would then answer "no image" for every in-copyright work the page reader found,
or the page reader would drive a browser for every public-domain one. With
disjoint shapes each row reaches the reader that recorded it, in any order.

- **`met` records and claims only the API's object URL**
  (`collectionapi.metmuseum.org/public/collection/v1/objects/<id>`). A private
  plugin reading the Met's pages claims `www.metmuseum.org` pages.
- **The Met's web page stays a sighting** while a work is open, because nothing
  installed reads it. That is true, and the count is what says when the private
  reader is worth building.
- **The cost:** `met`'s URL is not the page Wikidata records (Wikidata's preferred
  formatter for P3634 is the web page, and the registry reads best rank only),
  so its instances get no title shortcut in the identity check, which compares
  title and artist as for any search.
- **Both installed:** a public-domain work is found by both, under two provider
  names; the pool ranks them as any two sources.
- *Mine,* 2026-10-06; the owner can correct. Nothing enforces disjointness across
  plugins, since `claims` is a function and the URLs it would take cannot be
  listed. Each plugin's tests hold its own shape (`test_met_source.py` refuses the
  web page).

### Fetch locators

A reader answers with one of:

- **direct**: an image URL Arrt fetches over HTTP;
- **tiles**: a URL `dezoomify-rs` can read (a IIIF `info.json`, a Google Arts &
  Culture page, and the other formats it supports), or, with `jpeg` (1.8), an image
  service's base URI;
- **none**: the page is the one the reader expected, and it shows no image.

Arrt fetches every locator itself, through the existing guards (`check_fetchable`
in `library/acquisition/urls.py`, the size bounds, the tile cache). So a plugin
author gets the address checks and the read bounds without having to remember
them.

**A direct locator is asked for whole, and the ceiling is applied after it
arrives: a known bandwidth cost.** Arrt holds an original at most `TILE_MAX_PIXELS`
per side from either route, reducing an over-ceiling JPEG at ingest and refusing
any other format over it (`AcquisitionService._bounded`). A reader that answers
`full/max` for a large IIIF original (the Getty, Yale and the Rijksmuseum allow up
to 30,000 or 16,384 px per side) therefore costs the whole download before it is
reduced, and one over four times the ceiling's area (or Pillow's default of
about 179 million pixels, when that is more) is refused as too large rather than
held. Asking the image service for a bounded size instead (`w,` or
`,h`, under any declared `maxArea`), passed to readers through `SourceContext`,
is not built: it needs each museum measured answering a bounded request, and is
worth revisiting if a fetch is seen near the byte ceiling.

### What a finder or reader must report

The `FoundImage` rules hold unchanged for every plugin:

- `title` and `artist` are **the holder's own words**, because they are the
  evidence the identity check judges. A finder that returns only URLs leaves
  nothing to check.
- An image whose `url` is, exactly, a page the work's Wikidata item records
  (`Registry.pages_about`) passes the title comparison under the holder's own
  title; the artist comparison still runs. Added 2026-10-04 by the owner's ruling,
  for MoMA's *Composition* (`data-model.md`, the phase-2 identity notes). The
  MoMA plugin's page address is the P2014 formatter's, so it needs no change.
  On such a page, the holder's artist also passes when Wikidata records it as a
  name of the item's creator: Art UK's "Laurence Stephen Lowry" for "L. S.
  Lowry" (arrt#245, `artist-name-identity-findings.md`). So a finder reports the
  holder's name exactly as the holder writes it, and leaves recognising it to
  phase 2.
- Dimensions are the **master's**, never a preview's.
- Rights are recorded, never a reason to leave an image out.

### Pages a search read

Added 2026-10-05 for gallery works, which have no Wikidata item and so no
holder page a QID gives (`build-plan-ask-pages.md`). Ask's phase 1 searches the
web, and the search cites the pages it read; measured, a search for an artist's
paintings cites the gallery's artist page, not a page per work
(`procurement-corpus.md` § The probe: Artlogic, and what Ask's search cites).

- **The pages are the run's citations, never an address from the model's
  answer.** A structured answer can name an address nobody served, or one an
  injected page asked it to name; a citation is a page the search engine read.
- **Stored with the run** (`data-model.md` § RunCitation), so approval, a
  re-search and a restart all hand the same pages.
- **Every work the run proposed is asked with all of them**, because they are
  about the intent, not one work. A finder reads only pages of a shape it
  recognises and finds the work on them.
- **Arrt checks each page's address before a finder sees it** (`check_fetchable`:
  http(s), a public address, no `.local` name) and drops one it refuses. A
  plugin's own requests are unguarded, so this is the one check these addresses
  get (`security-model.md` § Source plugins).
- **A Get has none.** It searches nothing on the web.
- **A cited artist's page whose excerpt named no works is listed, not guessed
  from** (1.10, `Finder.list_works`, § Versioning and errors). Phase 1 names such
  a page in `galleries`, with the artist; the address there is the model's word
  for which citation it means, so a page that is not one of the run's citations
  is dropped by name (`discovery.gallery_not_cited`), and one that is still
  passes `check_fetchable` before the plugin claiming it is asked.

### Four answers, plus a fault

A plugin's call ends in one of four answers, as the pool keeps them
(`library/discovery/pool.py`, `AskOutcome`):

| Answer | Means | Raised as |
|---|---|---|
| **holds nothing** | asked, and there is nothing | an empty result |
| **the page is gone** (1.6) | the holder says the page is not there: every page the item links, for a finder; the one page, for a reader | `LinkGone`, a subclass of `ImageSearchFailure` |
| **could not be asked** | down, refused, or answered with something other than the page expected | `ImageSearchFailure` |
| **cannot answer this kind of work** | this finder cannot look up a work like this one, or this reader does not recognise the URL | `ImageQueryUnanswerable`; a reader returns *not mine* |

**The page is gone is an answer** (1.6, wave 2b). A run counts the source as
answering, holding nothing, and names it apart (`PoolAnswer.gone`), so a work
whose only MoMA or Met page is dead settles instead of being searched again
for ever (audit-4 finding 4). Acquisition records each fetch's outcome in its
own column beside the coarse status (`FetchOutcome`, `sources.last_fetch_outcome`:
`ok`, `partial_tiles`, `none_held`, `unasked`, `faulted`, `link_gone`, `failed`),
and the acquisition queue retries by it (`queue.RETRY_RULES`); the outcomes and
their rules are tabled for plugin authors in `docs/source-plugins.md` § Answers,
which a test holds to the code. A fault reaches acquisition as `PluginFaulted`,
the host's own subclass of `ImageSearchFailure`, and is recorded `faulted`, apart
from `unasked`.

**A page that is not the page expected is "could not be asked", never "holds
nothing"** (the procurement corpus's gap 5: gerhard-richter.com answers HTTP 200
with "This site is unavailable"). Every finder and reader checks for the shape it
expects and raises when it is absent.

**A fault is anything else a plugin raises.** *Mine:* Arrt contains it to the one
call, records it as "could not be asked" for that plugin, and logs it at error
with the traceback (`event=source.plugin_fault`, naming the plugin). The health
panel counts each plugin's faults since startup, so a plugin failing every call
is not read as "nobody holds these works". The catch carries the broad-except
waiver with this reason (`project-preferences.md`). Today the
pool lets any other exception propagate, which fails the run. That was right
when every source was Arrt's own code and a fault meant a bug the suite should
see. With plugins, one faulty package would otherwise stop every run. The suites
keep the old strictness by failing any test in which `source.plugin_fault` is
logged.

**A call past its deadline is "could not be asked"** (since 1.5). Arrt waits 60 s
for a finder or a reader, 30 s for a preview and 120 s for a collection's browse,
unless the plugin declares longer (`SourcePlugin.deadlines`, at most
`DEADLINE_CEILING_SECONDS`, 3,600 s). Before deadlines, one hung finder held every
Get, because the pool waits for every source, and every look at that source
waited behind it. A call past its deadline is recorded against the plugin beside
its faults (`source.plugin_deadline`) and is not a fault. Python cannot stop the
call, so it runs on, on a daemon thread: its answer, when it comes, is discarded
(`source.plugin_late`), and at most four such calls per plugin run at once,
after which a new call is "could not be asked" without being made. Since wave 2b a
run answers at its window and a call still inside its deadline is owed; while a plugin
owes one, no run or pass starts another there (`OWED_CALLS_PER_PLUGIN`,
`docs/source-plugins.md` § Deadlines). The pool has
a backstop of its own, a source's deadline and five seconds, for a finder handed
to it unwrapped. *The defaults are a plan decision (audit wave 1, 2026-11-19, vetoable by the
owner). A plugin that reads through a browser cannot keep them: its pages
measured 77-100 s each, and its measured worst cases are 1,012 s for one page and
2,044 s for a reader of Stedelijk's, so it declares its own. The ceiling is a
sanity bound on code the operator has already chosen to run in this process, not
a security boundary, which is why it is high; it was 900 s until those worst
cases were measured, and a plugin that needed more was refused at load.*

**Answers are checked beyond their type** (1.5): an image's dimensions are
positive whole numbers or `None`, its title text, its title and artist and a
locator's reason at most 2,000 characters, and a preview at most the
deployment's `preview_max_bytes`; anything else is a fault. What a finder
yielded before it raised `ImageSearchFailure` or `ImageQueryUnanswerable` is
kept, as the pool always kept it for an unwrapped finder; what it yielded before
a fault is not.

**The health panel counts "could not be asked" beside faults.** A parser that
no longer recognises a redesigned museum page answers "could not be asked" for
every work, which is no fault, so a plugin that has answered nothing else since
startup is said to have, with how many times.

## The Wikidata finder

For a work with a QID, Arrt itself finds the holders' pages, with no search:

1. Every external-identifier claim on the item whose property carries a
   formatter URL (Wikidata's P1630) gives a page: MoMA's work ID (P2014) and
   `https://www.moma.org/collection/works/$1` give MoMA's page.
2. Every "described at URL" claim (P973) gives a page.

**It offers pages, never images** (`FoundPage`, `library/discovery/images.py`).
A page is known only by its address, and whether it shows the work, how large and
under what title is what phase 2 judges, so a page with none of that cannot be an
image. Arrt gives each page to the installed plugins' `claims`: a page none
claims is a sighting (§ Sightings), and a page a plugin claims is journalled, stored
all the same, and left to that plugin, whose own finder is how its images are found. Turning a
claimed page into an image needs a reader that reports the image's size and the
holder's words, which is the paste-URL addition (§ Not in version 1).

**A finder of pages says so, and is never counted as a source that answered.**
Its class carries `offers_images = False` (a `bool`; a finder without one offers
images, so one written before this needs no change). An answer from it says
nothing about whether an image of the work exists, so a work only it answered
for waits, as when no source can be asked (`NoSourceCanAnswer`), instead of
being recorded as held by nobody. **Nor is one that could not be asked counted
as a source that might hold the image:** it holds none either way, so the image
sources' answers stand. **A roster whose only finders find pages gives phase 2
no source** (`SourceRoster.finds_images`). The wiring, the previews setting and
the startup line all read that one property, so such a deployment refuses a
re-search as one with no source does, instead of accepting work it can never
settle. *Mine,* 2026-10-03, after review found the gap: with the Art
Institute unconfigured and Commons not loaded, the Wikidata finder's answer alone
would have recorded works as held by nobody.

**The item's image (P18) stays the Commons finder's**, read as an image with its
size, as before plugins. *The owner's choice, 2026-10-03,* over two others: the
Wikidata finder taking P18, which would put Commons' size rule in two plugins
that may not import each other; and readers reporting size now, which changes
both sides of the interface. So no Commons reader exists, and stored Commons
rows, which are direct image URLs, are fetched as recorded.

*Measured 2026-10-03, on five corpus rows chosen by hand from the museum-page
rows (not a random sample):* all five carry a holder's page. MoMA (P2014) is on
rows 22, 34 and 42, the Pompidou (P6323 and P6355) on row 4, and SFMOMA (P973)
on row 48. Some items also carry pages that are not holders: the Athenaeum
(P4144, now reached only through `web.archive.org`) and HA! (P13023) are
reproduction sites, and items carry encyclopedias, catalogues raisonnés and a
Google search link (P646, from Freebase) too. A reader judges what it recognises;
the finder offers every page. So the sightings count below includes hosts that
hold nothing, and is read with that in mind.

**A page is built and checked by the registry client** (`pages_about`,
`library/registry/wikidata.py`). The identifier is percent-encoded into the
formatter as Wikibase encodes it, and the result is kept only if it is an
`http(s)` URL with a host, with no whitespace or control character and at most
2048 characters. A formatter with no `$1` names no page. That is all the checking
it gets, because it never reaches the browser.

**The registry the plugins are handed remembers that answer** (interface 1.5,
`library/registry/remembering.py`). One Get asks every finder at once and most begin
with `pages_about` for the same item, which was one identical query to the query
service per finder, and the service limits how many one client may run at once. The
answer is kept per item for ten minutes, which outlasts a run's phase 2 and is short
enough that an edit on Wikidata is seen in the same session, and finders asking for
one item at the same moment share one request. A failure is shared with those
waiting and never remembered, since an outage is not an answer about the item.
Every other registry question passes straight through.

**Pages no reader claims are recorded, not dropped** (§ Sightings).

**These URLs never reach the curator's browser.** A formatter URL is
registry-supplied, and `security-model.md` § Direction allows an outside link
only to a host this repository names or built from a checked identifier. A page
the Wikidata finder builds is kept by the server, and fetched only through a
reader and Arrt's own guarded fetch; the client is shown its host, by name.

## Sightings

A page the Wikidata finder found is a **sighting**: evidence that the holder has
a page for the work. Whether an installed reader claims it is asked when the rows
are read, so a page no plugin reads yet and one a plugin claims are stored alike.

They are stored because of the questions they answer:

1. **Which reader should be built next?** Count sightings by host, over works
   that are `wanted` or unresolved. That turns the procurement corpus's step 3
   from a hand count into a query.
2. **When a plugin is installed, which works can it reach now?** Re-offer every
   sighting the new reader claims, with no new search. Installing a plugin then
   improves the library at once, which is what the upgrade loop needs.
3. **Where else has this work been seen?** For a work's own page: other holders,
   as upgrade candidates.

The first plan stores sightings and answers question 1, with its sibling 1b below. Questions 2 and 3 are
readings the stored rows allow. Acting on question 2 waits for the upgrade loop
(the parked spike on `feature/upgrades`, #177 and #178), and for a reader that
reports an image's size (§ The Wikidata finder).
Anything a sighting stores is decided by those three, and no other column is
added for an imagined consumer.

**What is stored** (`sightings`, `data-model.md` § Sighting): the work's
Wikidata item and the page's URL, once per pair. The host, for question 1, and
whether a plugin installed since claims the page, for question 2, are both read
from the URL. *Mine:* keyed by the item, because the item is the only key the
finder that offers pages has, and a work is one item across every run that
proposed it. A page offered for a work with no item is journalled, not stored.

**Question 1, as built** (`GET /api/sightings/hosts`,
`art_review(action='sighting_hosts')`): each host, with how many open works it
has a page for, most first. *Mine:* open means wanted, or unresolved with the
verdict still pending; a work the catalogue holds is left out, and so is a page
an installed plugin claims now. A sighting is recorded from a search attempt that
answered. Phase 2 raises for one that could not be asked, and that attempt's
pages are lost with it; a later search of the work records them.

**Question 1b, as built** (the same route and action, as `claimed`): each host and
plugin with a page that plugin claims for a work still open, with how many works,
most first. *Mine:* the plugin claimed the page and the work is still open, which
is the nearest the stored rows come to "it found nothing usable". Pages a plugin
claims were dropped before this reading existed, so it fills from the runs made
since; nothing back-fills it.

## Loading

- **A plugin is a Python distribution** that registers an entry point in the
  `arrt.sources` group. The entry point names a factory: given a
  `SourceContext`, it returns the plugin's finder, reader and collection, or
  declines with a reason (an Art Institute plugin with no `ARTIC_USER_AGENT`
  declines, exactly as the source is left unwired today).
- **The built-in plugins register the same way**, from `arrt/pyproject.toml`.
  Nothing in the wiring imports them by name, so they are proof that the loader
  works, and they are the examples a plugin author copies.
- **What `SourceContext` gives a plugin:** the deployment's user agent
  (`ACQUISITION_USER_AGENT`); the
  preview size ceiling; the registry, when one is configured (the Commons and
  Wikidata finders need it); the environment, read-only, for
  the plugin's own settings; since 1.2, a directory of its own (§ A plugin's
  own directory); and, since 1.7, the host's HTTP transport (`transport`), which a
  plugin with a `tells` label builds every client it asks its holder with on, so
  the host can tell Heresay what it reads (§ Trust). A plugin documents its own
  environment variables,
  and the built-ins keep the names deployments already set (`ARTIC_USER_AGENT`,
  `WIKIDATA_USER_AGENT`); a built-in that needs a key reads its own
  (`SMITHSONIAN_API_KEY`) and declines without it.
- **Order.** Every finder is asked at once, and order only breaks ties, as the
  pool does today. The built-in order stands (Commons, then the Art Institute,
  the owner's ruling of 2026-10-01). *Mine:* `SOURCE_ORDER`, a comma-separated
  list of plugin names, sets it; plugins it does not name follow, by name.
- **Two readers claiming one URL:** the one first in that order reads it, and
  the overlap is logged once per pair, naming both (`source.claims_overlap`),
  because the second would never read a URL the first claims.
- **A plugin that fails to load does not stop Arrt.** *Mine:* an import error, a
  factory that raises, or an incompatible version is logged at error with the
  plugin's name, and Arrt starts without it. A wall that goes dark because a
  plugin broke after an upgrade is worse than a missing source, and the startup
  log already names what loaded. The health panel says so too, because panel-only
  alerting is this product's chosen channel (`observability-strategy.md`), and a
  source missing in silence would look like works nobody holds.
- **A source whose plugin is installed and not loaded** is a deployment fault at
  acquisition, not a failure of that source; one whose plugin is not installed at
  all is fetched as recorded (§ Which plugin reads a URL says why the two differ).
  Rows keep their provider names unchanged, so reinstalling a plugin reaches its
  rows again.

## A plugin's own directory

Added 2026-10-06 (interface 1.2), when the owner ruled that the NGA plugin keeps a
copy of the NGA's open data on disk (`build-plan-nga-source.md`).

- **`SourceContext.data_dir` is the plugin's own directory**,
  `ART_ROOT/sources/<plugin name>/`, or `None` when the deployment gives none.
  The loader narrows one root to each plugin's name, so no plugin is handed
  another's, and a name that is not one plain path segment is handed `None`. It
  may not exist yet; the plugin creates it when it first writes.
- **It holds only what the plugin can fetch again.** It is not backed up, and
  deleting it costs a download, never a record (`boundary-patterns.md` §
  `ART_ROOT` filesystem contract). Arrt still decides everything a record says;
  the directory is a plugin's working copy of a holder's published data.
- **A path, not a store.** A plugin is trusted code with Arrt's own access (§
  Trust), so the contract says where, and does not police what. *Mine,* the
  smallest additive change: one optional field and a minor version, which a
  plugin built for 1.0 or 1.1 never reads.
- **`nga` is the first plugin to keep a copy of a holder's catalogue**, and it
  does so under the owner's bounds (2026-10-06), which any later plugin keeping
  one should meet: the files sit on disk gzipped; each is asked for at most once
  a day, with a conditional request, so an unchanged file downloads nothing; they
  are parsed into memory only when a query asks that plugin, and released after
  six hours with no such query. A month with no searches costs no memory and no
  downloads. A failed refresh keeps the copy it has.

## Trust

**A plugin is trusted code.** It runs inside Arrt with everything Arrt can reach,
and Arrt neither vets nor sandboxes it. The owner chose this over a separate
service, which would have isolated it. What installing one trusts, what Arrt
still keeps for itself, and how a plugin's error text is scrubbed are
`security-model.md` § Source plugins, their one home.

**robots.txt does not bar a plugin's requests** (the owner's ruling,
2026-10-07). robots.txt speaks to crawlers. A plugin's requests are single ones,
each for a work a person asked for, through a tool, so a host whose robots.txt
disallows everything may still be asked: `iiif.micr.io` (the Rijksmuseum's and
the Philadelphia Museum of Art's images) disallows `/`, and `media.getty.edu`
answers its robots.txt with 503. What keeps a plugin from behaving like a crawler
is the rest of this contract: it asks only per work and bounds every
read. A plugin that walks a collection (a collection browse, a
copy of a catalogue) is the case this ruling does not cover; a holder's published
open data, which the NGA's is, is offered for exactly that.

**A plugin's reads are told to Heresay** (1.7, #451; the owner's rulings "how Arrt
tells Hearsay" in `owner-rulings.md`). Heresay is the operator's own claim store, and
Arrt is one of its readers. A plugin that declares a `tells` label and builds its
clients on `SourceContext.transport` has its requests pass through the host's tap
(`arrt.library.heresay.tap`), which sends each one unchanged and answers with the
holder's response unchanged, and copies what the label marks into a queue on disk
(`ART_ROOT/heresay/outbox.sqlite`): a record read as a fetch, a search as a search,
with its query and scope read off the request and its results off the holder's
answer. Only a text response is told, never an image, a tile or a preview, and a
request's address is told whole, so a label answers `None` for one that carries a key.
A tell never slows or fails the read: a label that raises, a response that cannot be
copied, or a queue that cannot be written leaves that request untold and the read goes
on (`observability-strategy.md` § What Arrt tells Heresay). Nothing leaves the machine
until the owner turns sending on (`operational-spec.md` § Configuration). Every
built-in plugin is labelled, and the Wikidata registry has a label of its own; the
NGA's open-data CSVs and the registry's SPARQL queries are not told. A plugin written
for 1.6 builds its own clients and is told of nothing. The tap is host code, so the
trust a plugin is given is unchanged: it could always reach anything Arrt can, and the
label only says which of its reads to copy.

## Versioning and errors

- **`arrt.library.sources.API_VERSION`** is `major.minor`, starting at `1.0`. A plugin
  declares the major it was written for; Arrt refuses to load one whose major
  differs, by name, and loads one written for an older minor. A minor release adds
  optional capabilities only. *Mine.*
- **1.1 (2026-10-05) added `ImageQuery.pages`**, the pages the run's phase-1
  web search read (§ Pages a search read).
- **1.2 (2026-10-06) added `SourceContext.data_dir`**, a directory of the
  plugin's own (§ A plugin's own directory).
- **1.3 (2026-10-07) added the IIIF parsers**: `ImageService` (an `info.json`:
  the original's size, its declared limits, and whether one request or the tiles
  fetch it), `CanvasImage`, `manifest_images` and `manifest_metadata` (a
  Presentation 2 or 3 manifest's canvases and metadata). They do no I/O, so they
  add no request a plugin did not make. Three museums reach their image services
  by three roads and share only this last step (`linked-art-findings.md`), which
  is why the shared part is IIIF and not Linked Art. *Mine*, on the owner's
  approval of a shared helper (arrt#242, 2026-10-06).
- **1.4 (2026-10-11) added `SourcePlugin.museum`**, the name a curator knows the
  source by, shown wherever Arrt names it: server sentences through
  `museum_name`, `GET /api/sources`' `museum`, and the browser, which learns the
  names from that route when it starts. Static, so a plugin that declines is
  still named by it. One line of plain text, at most 120 characters; anything
  else is refused at load with `source.museum_refused` and the plugin is named by
  its id, as one that declares nothing is. A built-in keeps its module's `MUSEUM`.
  *The owner's ruling 1 of 2026-10-11 (`ia-proposal.md`): a plugin id is shown only
  in debug, which needs every source to have a name (#355).*
- **1.5 (2026-11-19) added `SourcePlugin.api_minor` and `SourcePlugin.deadlines`.**
  `api_minor` is the newest minor a plugin reads; one needing a newer minor than
  this Arrt is refused at load naming both ("it needs source interface 1.7, and
  this Arrt is 1.6") rather than loaded to fault on its first call, and an import
  failing on a keyword `SourcePlugin` does not take says the plugin may need a
  newer Arrt. `deadlines` maps `finder`, `reader`, `preview` or `browse` to the
  seconds the host waits for that kind of call, above zero and at most 3,600; a
  value outside that, or another key, is refused at load by name (§ Four
  answers, plus a fault). A plugin built for 1.4 loads unchanged and gets the
  defaults.
- **1.6 (wave 2b) added `LinkGone`**, a finder's or reader's answer that the
  holder says the page is gone (§ Four answers, plus a fault). A subclass of
  `ImageSearchFailure`, so a plugin raising it on an older Arrt that knows no
  such name (taking `getattr(arrt.library.sources, "LinkGone",
  ImageSearchFailure)`) reads there as "could not be asked", as before. A plugin
  built for 1.5 never raises it, loads unchanged, and is treated exactly as
  before.
- **1.7 (2026-11-29, #451) added `SourceContext.transport` and `SourcePlugin.tells`**,
  with `TellFetch`, `TellSearch`, `SearchHit` and `OutgoingRequest`, for the tap § Trust
  describes. `tells` is static, like `claims`, and asked of every request the plugin
  sends on the host's transport: a `TellFetch` for a GET of one record, a `TellSearch`
  (naming the parameter that carries the query, and reading the holder's results off
  its parsed answer) for a search, `None` for anything else. A label that is not
  callable leaves the plugin out at load, by name. A plugin built for 1.6 loads
  unchanged, builds its own clients and tells nothing. How to write one is
  `docs/source-plugins.md`.
- **1.8 (2026-11-30, #109) added `JpegTiles`, `jpeg_tiles` and two defaulted keywords
  of `FetchLocator.tiles`.** `jpeg` describes a IIIF image's tiles so that they are
  asked for as JPEG, for a holder that refuses the PNG it lists, with `url` the
  service's base URI; it holds sizes and no address. `headers` are sent with each
  request for the image, for a holder with a header of its own in which a caller
  says who it is, and no other header is taken. A plugin built for 1.7 gives neither and its tiles are fetched
  exactly as before. `artic` uses both (`artic-api-findings.md`).
  *Also in wave 2b, none of it a change to the interface:* a run answers with the
  sources that answered within 30 seconds and records a later answer for the work's
  next pass (`docs/source-plugins.md` § Deadlines); within one pass a plugin that
  could not be asked three times in a row is not asked again that pass; and
  **`arrt.library.sources.testing`** is a supported helper for a plugin's own tests
  (`host(...)`, driving the real host code with no network, `docs/source-plugins.md`
  § A plugin tested as the host runs it). It is not exported from
  `arrt.library.sources`, so a plugin's import of the interface never loads the host.
  Its own version rule is the interface's: a minor may add names, fields or defaulted
  keywords to it, and a removal or a changed meaning is a new major.
- **1.9 (2026-12-22) added `read_preview`, `read_image_size`, `jpeg_size`, `ImageGone`,
  `IMAGE_HEAD_BYTES`, `check_fetchable` and `UrlRefused`**, all names and none a new
  field or keyword. `read_preview` is the bounded preview read every built-in finder's
  `fetch_preview` is one call to (`arrt/src/arrt/library/sources/previews.py`): it asks
  the plugin's own host predicate, which is required, before any request; follows no
  redirect, whatever the client's policy; refuses a body past `preview_max_bytes`
  rather than truncating it; and logs every outcome with one set of fields
  (`provider`, `museum`, `preview_url` cut to the address, a `reason` on
  `phase_two.preview_failed`, `ceiling_bytes` on `phase_two.preview_too_large`).
  Where the built-ins differed before it, each difference is gone: the Art
  Institute's preview was read with redirects followed, and its preview URL answers
  in place, so none is followed (`artic-api-findings.md` § The preview URL answers in
  place); Commons checked no host, and reads previews only on `upload.wikimedia.org`
  and `thumb.wikimedia.org`; only the Art Institute's log named the ceiling. A
  predicate rather than a declared list of hosts, so an aggregator whose images live
  on many hosts composes `check_fetchable`, the host's own check that an address is
  public, into its predicate. `read_image_size` is the Met's ranged read of an
  original's head for its JPEG frame, bounded at `IMAGE_HEAD_BYTES`, raising
  `ImageGone` (an `ImageSearchFailure`) for a 404 or 410. `arrt/tests/unit/test_preview_reads.py`
  holds it: it drives each installed built-in's `fetch_preview` through its own
  factory, and finds no `fetch_preview` reading a body itself. A plugin built for 1.8 reads its own previews and loads unchanged.
- **1.10 (2026-12-22) added two defaulted fields of `FoundImage`**, appended after the
  1.9 fields so an image built positionally still builds. `culture` is the place or
  people a record naming no maker prints in the maker's place, as the holder writes
  it ("Japan"; the Art Institute's `artist_display` first line when `artist_title` is
  null); phase 2 scores an asked artist keyed equal to it, less a trailing "culture",
  `CONFIDENT`, where a makerless record is otherwise `UNATTRIBUTED_RECORD`, and the
  rationale says "records it as Japan, with no named maker". A culture the holder
  keeps as the maker itself ("Moche", at the Art Institute) arrives as `artist`, and
  the same rule accepts "Moche culture" asked of it. No culture is minted as an
  Artist. `from_registry` says the title and artist are the work's Wikidata
  item's, not a holder's record; Commons sets it on every instance, and the rationale
  then says Wikidata's item was compared and no museum record. The loader checks both
  (`culture` text of at most 2,000 characters or `None`, `from_registry` a bool). A
  plugin built for 1.9 sets neither, loads unchanged, and its images are judged and
  worded as before (`test_a_plugin_written_for_1_9_loads_and_its_images_are_judged_and_worded_as_before`).
  1.10 also added `Finder.list_works(page, artist)`, an optional method, as
  `offers_images` is an optional attribute: a finder with it answers the
  `FoundImage`s a holder's page of an artist's works shows for that artist. Arrt
  asks it only of the plugin whose `claims` takes the page (`SourceRoster.route`,
  as acquisition routes a URL), only for a page phase 1 named in its `galleries`
  (an artist at a gallery whose cited page's excerpt named no works) and the
  search really cited, past the fetch policy, at most three pages a run and 24
  works a page (`LISTED_WORKS_PER_GALLERY`, `GALLERIES_PER_RUN` in `runner.py`).
  The call is contained as `find_images` is, under the finder's deadline. Each
  listed work is proposed by the holder's title and artist (the artist whose page
  it is, where the listing names none), source-confirmed, with
  a rationale naming the page's host, and phase 2 searches for it as for any
  proposed work. A finder without the method is never asked, and a plugin built
  for 1.9 loads unchanged (`test_a_plugin_written_for_1_9_loads_and_is_never_asked_to_list`).
  No built-in plugin lists works; the gallery plugins live outside this repository.
- **1.11 (2026-12-23) added one defaulted field of `FoundImage`, `facts`**, a
  `RecordFacts` of what the holder's record says of the work: its date, medium,
  size, description (with a `TextCredit`: source, page, licence) and its maker's
  nationality and years. The finder has just read the record, so a work accepted on
  the image is labelled without asking the holder again (`data-model.md` § Artwork,
  Filled facts). Phase 2 never reads it. `maker_life`, `own_size`,
  `height_by_width` and `one_line` read a holder's label lines, strictly: a line of
  any other shape says nothing. Every built-in but Commons, whose images are named
  from Wikidata, gives facts. A description is given only by the four whose answer
  or API states its licence: the Art Institute and the Getty (CC BY 4.0), Cleveland
  and the Rijksmuseum (CC0). Facts Arrt cannot keep are dropped with a journal line
  (`source.plugin_facts_refused`) and the image stands, since a picture is not lost
  for a label line. A plugin built for 1.10 gives none and loads unchanged.
- **1.12 (2026-12-24) added `ImageSearchFailure.retry_after`**, a defaulted keyword: how
  long the holder asked to be left alone, as a `timedelta`, and `retry_after(header)`,
  which reads one from a `Retry-After` in either of its forms. Only a Keep reads it: a
  work somebody asked to keep is searched for again by itself (`data-model.md`
  § CandidateWork, `asked_again_at`), never sooner than the longest wait any of its
  sources asked for. Commons sets it. No other built-in's holder was seen to send one
  (each `*-api-findings.md`), and a plugin built for 1.11 loads unchanged and is asked
  again after Arrt's own wait.
- **`arrt.library.sources` is the only import path a plugin may use.** It lives
  under `arrt.library` rather than at the top level because the Library/Programming
  import guard (`tests/preferences/test_seam_imports.py`) walks `arrt.library` (and
  the Library's storage modules in `arrt.persistence`, five since 2026-11-19 and
  six since 2026-12-22), and a plugin importing
  Programming must be inside what it walks. It re-exports the
  types above. Anything a plugin imports from elsewhere in `arrt` is not part of
  the interface and may break in any release. A test holds the built-in plugins to
  this, because they are what authors copy.
- **The error model** is the four answers and the fault above.

## Deploying a private plugin

On the NAS, Arrt is an image built from a commit (`arrt/Dockerfile`). A private
plugin reaches it through an image built on top of that one: `FROM arrt:<commit>`,
then the plugin installed into `/opt/venv`, constrained to Arrt's locked versions.
The plugin's dependencies must resolve beside Arrt's locked ones, which is the cost
of loading in-process; without the constraint, the installer would change Arrt's
instead. That derived image's recipe lives in the private repository, beside the
plugin. This repository's `deploy/README.md` § A private source plugin shows the
shape, and `docs/source-plugins.md` is the guide for writing one.

## Considered: 3tears scrape (2026-10-03)

The owner asked whether Arrt should use or contribute to `3tears-scrape`, in
core or in a plugin. Read at 3tears `origin/develop` `ffa128c0` (0.60.0); the
agent's verdict, for the owner to overturn: **neither, for now.**

- **It solves a different problem.** It extracts structured *records* from pages
  (its working example tracks WARN Act notices on state labour sites), using a
  model to propose and judge extraction recipes. It has no image extraction at
  all: no `og:image`, `srcset`, IIIF or tiles (searched; no matches).
- **It cannot be taken in part.** Its required dependencies include 3tears core
  (NATS client, asyncpg, SQLAlchemy), `3tears-models`, `3tears-agent-tools`,
  camoufox and Playwright, all pinned to the same 3tears minor version, and it is
  async throughout. That reverses the reasons Arrt declined 3tears core and kept
  `3tears-models` out of the default install (`3tears-integration-findings.md`
  § Consequence for this product). As a private plugin it would put all of that
  into `/opt/venv`, and break with each 3tears minor release.
- **A scrape service behind a thin plugin** would only pay off for a site that
  needs a real browser to get past a bot wall. None of the readers in view
  (Artlogic, IIIF, museum pages, Google Arts & Culture through `dezoomify-rs`)
  needs one. Revisit if a source does.

**Ideas taken from it, not code.** Its `challenge.py` keeps "the page was never
received" apart from "the page changed", which this contract's could-not-be-asked
rule already does; Arrt's check stays a cheap structural one, not a model call.
Its per-target fetch health matches what acquisition outcomes and sightings record
per host.

**What Arrt could contribute back:** scrape checks a URL's address once, then its
drivers follow redirects unchecked. Arrt's direct fetch re-checks every redirect
hop (`library/acquisition/transport.py`, `http_stream`). Offering that upstream is
the owner's call.

## Not in version 1

Each waits for the first plugin that needs it, so that it is built against a real
case:

- **A plugin serving the image's bytes itself**, for paid, local or logged-in
  sources: the `api` fetch method (`AcquisitionMethod.API`, which the code
  records as having no producer).
- **Metered spending.** A plugin that costs money per call would report its cost
  so that Arrt can *record* it. The ceiling stays with the paid service's own
  account limit, never in Arrt or the plugin, because
  `nonfunctional-requirements.md` § Direction holds that spend ceilings are
  enforced by the provider, never by application code. A plugin on a flat
  subscription needs nothing.
- **Pasting a URL.** Readers already claim URLs, so it needs a surface and one
  addition to the reader's answer: the image's size and the holder's own title
  and artist. A source a finder found already carries those; a pasted URL does
  not, and the identity check needs them. *Mine:* added with the paste surface
  (a minor version), not before, since nothing would read them.
- **Watches** following a page (`re-architecture.md` § Procurement).
- **Readers for new protocols**: IIIF in general, Google Arts & Culture,
  Artlogic. (Since 1.3 a plugin can *parse* IIIF through the interface; a reader
  claiming any IIIF URL, whoever serves it, is still not built.) Which comes first is what the sightings count. Under the owner's
  ruling, a reader for a site whose terms forbid scraping lives in the private
  repository. A IIIF reader has no such problem, because IIIF is an open
  standard served for reuse, so it can be public.

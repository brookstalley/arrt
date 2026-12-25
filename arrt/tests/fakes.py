"""A discovery engine the suite drives, standing where a paid one will stand.

**Not scaffolding.** This is the provider every test of the run lifecycle runs
against, and it stays that way once a real engine exists: the lifecycle's
interesting cases are a run that breaks, a run the provider refuses to fund, and
a run that overruns its search allowance, and none of those can be provoked
reliably — or cheaply — against a live API.

It lives under `tests/` rather than in the package on purpose. A convincing
stand-in reachable from a deployment is one somebody eventually wires up, and the
result would be invented works written into a real catalogue with nothing to
distinguish them from found ones. What the package ships instead is an engine
that refuses.
"""

from __future__ import annotations

import base64
import hashlib
import itertools
import threading
import uuid
from collections.abc import Callable, Mapping, MutableSequence, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
from PIL import Image, ImageDraw

from arrt.clock import Sources
from arrt.library.discovery.browse import BrowseQuery, CollectionBrowseFailure, OfferedGroup
from arrt.library.discovery.engine import (
    EngineFailure,
    EngineSpend,
    ProposedWork,
    WorkList,
    WorkListRequest,
)
from arrt.library.discovery.images import FoundImage, ImageQuery, ImageSearchFailure
from arrt.library.registry import RegistryArtist, RegistryTopicsOf, RegistryTopicWorksStage, RegistryUnavailable
from arrt.library.reproductions import MAY_HAVE_NO_PICTURE_FROM
from arrt.library.sources.artic import claims as artic_claims
from arrt.library.sources.loading import SourceRoster
from arrt.library.sources.reading import FetchLocator
from arrt.persistence.discovery_records import RunStatus, SpendCategory
from arrt.persistence.durable import SqliteDurableStore
from arrt.persistence.file import open_catalogue_file
from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass

#: When a catalogue file a test opens is opened: what its migrations stamp the
#: rows they write with, the seeded wall among them. In the past, so a wall a
#: test adds later is still the newer one.
OPENED_AT = datetime(2026, 1, 1, tzinfo=UTC)

#: Where the shared fixtures' clock starts (`Ticking`): after `OPENED_AT`, so
#: a record a service writes is newer than any row the file was opened with.
CLOCK_STARTS_AT = datetime(2026, 1, 1, 12, tzinfo=UTC)

#: How far the shared clock moves on each reading: small enough that a test's
#: few thousand readings pass in seconds of its time (a report stays current
#: for minutes), and a whole millisecond, so instants written at millisecond
#: precision still differ.
CLOCK_STEP = timedelta(milliseconds=1)


def _counter() -> Callable[[], int]:
    """1, 2, 3, … one number per call, safe to call from several threads at once.

    A lock rather than a bare `itertools.count` or a generator: the services draw
    from these on their worker threads, and a generator entered by two threads at
    once raises "generator already executing".
    """
    numbers = itertools.count(1)
    lock = threading.Lock()

    def next_number() -> int:
        with lock:
            return next(numbers)

    return next_number


#: The moment the suite's clock starts at, in every test. After every date a test writes
#: down as the past, and before any real run of the suite, so a file a test just wrote
#: is never older than what the clock says is stale.
PINNED_AT = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)

#: What the suite's disk answers for free space, on every path: a petabyte, far above any
#: floor a test sets for an acquisition to clear, so only a test that raises the floor past
#: it, or answers the read itself, sees the free-space guard refuse.
PINNED_FREE_BYTES = 2**50

#: The middle bits of every identity the pinned owner mints, so one never equals an id
#: `counted_ids` counts from one (a migration's wall, say) in the same table. The count
#: itself is the high bits: code names a record by the first eight characters of its id,
#: as a selection's name does, and ids that agreed there would collide.
_PINNED_ID_NAMESPACE = 0x0A11 << 64

#: Where the first eight characters of a wider fixture's ids start counting: the upper half of the
#: range, which a test's own count never reaches.
_OUTSIDE_A_TEST_HEADS = 1 << 31


def pinned_shuffler(seed: str) -> Callable[[MutableSequence[str]], None]:
    """The suite's shuffle: a fixed order for each seed and each call, made without `random`.

    Each call puts the list in the order of a hash of the seed, the call's number and
    each item, so successive cycles of one wall differ from each other as a real shuffle's
    do, and the same seed always gives the same cycles. **It is not the order a deployed
    wall plays**, which is `random.Random(seed)`'s (`arrt/clock.py`): a test that names a
    shuffled order names this one, and says so.
    """
    calls = itertools.count(1)

    def shuffle(items: MutableSequence[str]) -> None:
        call = next(calls)
        items[:] = sorted(items, key=lambda item: hashlib.sha256(f"{seed}:{call}:{item}".encode()).hexdigest())

    return shuffle


def pinned_sources(*, outside_a_test: bool = False) -> Sources:
    """The clock and the random source a test runs under: `arrt.clock`'s reads, answered without the machine.

    The moment steps one microsecond a call from `PINNED_AT`, as the real one moves
    between two acts, so two rows written one after the other are ordered by when
    they were written and never tie. Identities (shaped as a random UUID, version 4, as the code that mints one
    expects), staging names and secrets are counted, each from its own number, so none repeats within one call of this
    function. Two tests that make the same calls in the same order get the same
    values, whichever ran first. Free space is `PINNED_FREE_BYTES` on every disk.

    `outside_a_test` names the owner a fixture wider than one test draws from, which
    mints identities in a namespace of its own: a row such a fixture wrote and a row
    a test then writes beside it never share an id, **or the first eight characters of
    one**, though each owner counts from one. The heads matter because code names a record
    by them (`Themes.hang_selection`'s name carries `theme_id[:8]`, and theme names are
    unique), so the two owners count in different halves of that range.
    """
    moments, ids, tokens, secrets = _counter(), _counter(), _counter(), _counter()
    wall = PINNED_AT.timestamp()
    namespace = _PINNED_ID_NAMESPACE + (1 << 48 if outside_a_test else 0)
    head_offset = _OUTSIDE_A_TEST_HEADS if outside_a_test else 0
    return Sources(
        now=lambda: PINNED_AT + timedelta(microseconds=moments()),
        wall_seconds=lambda: wall,
        new_id=lambda: str(uuid.UUID(int=((ids() + head_offset) << 96) + namespace, version=4)),
        new_token=lambda: f"{tokens():032x}",
        new_secret=lambda: base64.urlsafe_b64encode(secrets().to_bytes(32, "big")).rstrip(b"=").decode("ascii"),
        shuffler=pinned_shuffler,
        free_bytes=lambda path: PINNED_FREE_BYTES,
    )


def counted_ids() -> Callable[[], str]:
    """Ids shaped as UUIDs, counted from one rather than drawn, never repeating within one counter.

    The count leads as well as ends the id, so two ids differ in their first
    eight characters too: a selection's name carries its theme id's head, and
    names are unique.
    """
    count = _counter()

    def mint() -> str:
        number = count()
        return str(uuid.UUID(f"{number:08x}-0000-4000-8000-{number:012x}"))

    return mint


class Ticking:
    """A clock that starts at a fixed instant and moves a fixed step forward on every reading.

    What the machine's clock gave a test and this must still give: an instant
    later than every one read before it, whichever thread reads it, so records
    ordered by time keep the order they were written in. What it gives that the
    machine's does not: the same instants on every run, so a test that reads no
    other clock can be reused from the test runner's cache. A test that needs
    time to pass (a report growing stale, a look expiring) moves it with
    `advance`.
    """

    def __init__(self, start: datetime = CLOCK_STARTS_AT, step: timedelta = CLOCK_STEP) -> None:
        if step <= timedelta(0):
            raise ValueError("a clock that does not move forward cannot order what it stamps")
        self._next = start
        self._step = step
        self._lock = threading.Lock()

    def __call__(self) -> datetime:
        with self._lock:
            instant = self._next
            self._next += self._step
            return instant

    def advance(self, by: timedelta) -> None:
        """Let `by` pass before the next reading."""
        if by < timedelta(0):
            raise ValueError("the clock does not go back")
        with self._lock:
            self._next += by


def counted_tokens() -> Callable[[], str]:
    """Names for a picture store's temporary files, counted rather than drawn, never repeating within one counter."""
    count = _counter()
    return lambda: f"{count():08x}"


def open_catalogue(path: Path | str, **given: Any) -> SqliteDurableStore:
    """`open_catalogue_file`, at `OPENED_AT` and with counted ids unless the test passes its own.

    Opening a file then reads neither the clock nor randomness, so a test that
    reads neither itself can be reused from the test runner's cache.
    """
    return open_catalogue_file(path, **{"now": lambda: OPENED_AT, "new_id": counted_ids(), **given})


#: Titles that are actually distinct works by one artist, so a run built from
#: them exercises the dedup key doing nothing rather than the key collapsing a
#: list into one row and the test passing for the wrong reason.
_TITLES = (
    "The Persistence of Memory",
    "The Elephants",
    "Swans Reflecting Elephants",
    "The Temptation of St. Anthony",
    "Galatea of the Spheres",
)


def a_work(title: str, *, artist: str | None = "Salvador Dalí") -> ProposedWork:
    return ProposedWork(title=title, artist=artist, rationale=f"{title} is a central example of what was asked for.")


def works(count: int, *, artist: str | None = "Salvador Dalí") -> tuple[ProposedWork, ...]:
    """`count` distinct works, generated past the end of the named list.

    Numbered beyond the handful of real titles rather than repeating them: a
    twenty-six-work run testing the approval gate needs twenty-six *distinct*
    works, and recycling titles would have the dedup key silently reduce it to
    five.
    """
    named = [a_work(title, artist=artist) for title in _TITLES[:count]]
    extra = [a_work(f"Untitled Study No. {index}", artist=artist) for index in range(len(named), count)]
    return tuple(named + extra)


def spent(*, tokens_usd: str = "0.08", searches: int = 1, search_usd: str = "0.005") -> tuple[EngineSpend, ...]:
    """What a run of this size costs, in the two categories phase 1 can incur.

    Web search is its own category because it bills per call rather than per
    token, and its `units` is where the search count lives — the same record that
    prices the searches is the one the cap is read from, so the two cannot
    disagree.

    The token counts are the ones a **real run measured** — 3,453 in and 1,608
    out. They were 490,000 / 30,000, which was the shipped estimate basis before
    it was re-based against that measurement; a fake echoing a figure the code no
    longer holds reads as corroborating it.
    """
    return (
        EngineSpend(
            category=SpendCategory.DISCOVERY_TOKENS,
            cost_usd=Decimal(tokens_usd),
            model_id="fake/deterministic-v1",
            input_tokens=3_453,
            output_tokens=1_608,
        ),
        EngineSpend(category=SpendCategory.WEB_SEARCH, cost_usd=Decimal(search_usd) * searches, units=searches),
    )


def a_work_list(count: int = 3, *, searches: int = 1, artist: str | None = "Salvador Dalí") -> WorkList:
    return WorkList(works=works(count, artist=artist), spend=spent(searches=searches))


#: How long `FakeEngine` waits at a closed gate before failing the run. A
#: surface that blocked on phase 1 answers no sooner than this, so a test telling
#: "answered" from "waited" bounds itself by a fraction of it, never by the
#: wall-clock speed of a round trip, which is the machine's load.
GATE_SECONDS = 20.0


@dataclass
class FakeEngine:
    """Answers with whatever it was built to answer, and records what it was asked.

    `gate` is what makes a run observably in-flight: a test that needs to see a
    run *while* it is working — to cancel it, to watch a status call hold, to
    leave it for startup reconciliation to find — has to be able to stop phase 1
    in the middle, and an engine that always returns instantly cannot be caught
    there.
    """

    result: WorkList = field(default_factory=a_work_list)
    error: EngineFailure | None = None
    reason: str | None = None
    gate: threading.Event | None = None
    requests: list[WorkListRequest] = field(default_factory=list)

    @property
    def unavailable_reason(self) -> str | None:
        return self.reason

    def enumerate_works(self, request: WorkListRequest) -> WorkList:
        self.requests.append(request)
        if self.gate is not None:
            # Bounded so a test that forgets to release the gate fails as a test
            # rather than hanging the suite.
            assert self.gate.wait(timeout=GATE_SECONDS), "the fake engine was never released"
        if self.error is not None:
            raise self.error
        return self.result

    @property
    def searched(self) -> Sequence[int]:
        """The allowance every call was given, for asserting the cap travelled."""
        return [request.search_allowance for request in self.requests]


#: A museum's response to a work it holds, at a size that clears the floor on the
#: shipped 42" geometry. Dimensions are the master's, as the real API reports
#: them on `thumbnail` — see `.prawduct/artifacts/artic-api-findings.md`.
def an_image(
    title: str,
    *,
    artist: str | None = "Salvador Dalí",
    width: int = 6949,
    height: int = 8400,
    provider: str = "artic",
    rights: RightsStatus | None = RightsStatus.PUBLIC_DOMAIN,
    url: str | None = None,
) -> FoundImage:
    """One instance a provider offers. Its URL is derived unless a test names one.

    A test about *which* instance a work ended up with has to be able to say
    which URL it expects, and a derived one it cannot write down forces the
    assertion to go through some other field instead. The derivation stays the
    default because most tests do not care, and two calls with the same title
    and size standing for the same instance is what makes "the provider offered
    it again" expressible at all.
    """
    return FoundImage(
        url=url or f"https://api.artic.edu/api/v1/artworks/{abs(hash((title, width))) % 100000}",
        provider=provider,
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        title=title,
        artist=artist,
        preview_url=f"https://www.artic.edu/iiif/2/{abs(hash(title)) % 100000}/full/843,/0/default.jpg",
        estimated_width=width,
        estimated_height=height,
        rights_status=rights,
    )


def a_decodable_jpeg(width: int = 1200, height: int = 900) -> bytes:
    """Preview bytes a museum could really have served, and that Pillow can open.

    `FakeFinder.preview_bytes` defaults to one of these: the picture store keeps
    only what decodes, so a stub would leave a review surface looking broken for
    a reason that is the fixture's.
    """
    buffer = BytesIO()
    Image.new("RGB", (width, height), (84, 66, 132)).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def a_painting(name: str = "a painting", *, width: int = 900, height: int = 700) -> Image.Image:
    """A picture with something in it: a few hundred strokes, the same ones every time for one name.

    What a flat colour cannot stand for wherever two pictures are compared. Two names
    are two pictures; a crop of one is a detail of it. The strokes come from a hash of the
    name and not from `random`: test files paint at import, where one draw keeps the
    results of every test sharing the process out of the test runner's cache.
    """
    painted = Image.new("RGB", (width, height), (96, 104, 120))
    brush = ImageDraw.Draw(painted)
    for stroke in range(400):
        drawn = hashlib.sha256(f"{name}:{stroke}".encode()).digest()
        across, down = ((0.02 + 0.16 * share / 255) * side for share, side in zip(drawn[4:6], (width, height), strict=True))
        x, y = ((int.from_bytes(two) / 65535 * 1.1 - 0.1) * side for two, side in ((drawn[0:2], width), (drawn[2:4], height)))
        brush.ellipse((x, y, x + across, y + down), fill=(drawn[6], drawn[7], drawn[8]))
    return painted


def as_jpeg(picture: Image.Image) -> bytes:
    """A picture as a source would serve it."""
    buffer = BytesIO()
    picture.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def a_detail(picture: Image.Image) -> Image.Image:
    """Part of a picture, cut out of the middle: what a search finds beside the whole."""
    width, height = picture.size
    return picture.crop((width // 4, height // 5, width // 4 + width // 2, height // 5 + height // 2))


@dataclass
class FakeFinder:
    """A museum that holds whatever it was built to hold.

    Keyed by the title asked for rather than answering one fixed list, because
    the interesting phase-2 runs are the mixed ones — some works resolved, one
    below floor, one the collection does not hold — and a provider that answered
    identically for every work could not produce them.

    Anything not in `holdings` comes back as the real API does for a work it does
    not have: plausible results for *other* works, which is what the judgement
    above the seam has to reject.
    """

    holdings: dict[str, Sequence[FoundImage]] = field(default_factory=dict)
    unreachable: bool = False
    #: How long it asks to be left alone while it cannot be reached, as a `Retry-After` says.
    asks_to_wait: timedelta | None = None
    fails_for: set[str] = field(default_factory=set)
    asked: list[str] = field(default_factory=list)
    fetched: list[str] = field(default_factory=list)
    #: A picture Pillow can open, by default: the picture store re-encodes what a
    #: source serves and refuses what is not a picture, so a stub here would leave
    #: every instance without one.
    preview_bytes: bytes | None = field(default_factory=a_decodable_jpeg)
    #: The preview of one instance, by the instance's `preview_url`, where a test gives
    #: a work's scans different pictures.
    previews: dict[str, bytes | None] = field(default_factory=dict)

    @property
    def provider(self) -> str:
        return "artic"

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        self.asked.append(query.title)
        if self.unreachable or query.title in self.fails_for:
            raise ImageSearchFailure(f"could not reach the collection for {query.title!r}", retry_after=self.asks_to_wait)
        if query.title in self.holdings:
            return self.holdings[query.title]
        # A near-match rather than an empty list, which is what the live API
        # really returns: the collection at a comfortable score, none of it the
        # work asked for.
        return (an_image("Ann-In Memory", artist="Joseph Cornell"),)

    def fetch_preview(self, url: str) -> bytes | None:
        self.fetched.append(url)
        return self.previews.get(url, self.preview_bytes)


def commons_files(
    handler: Callable[[httpx.Request], httpx.Response],
    filed: Mapping[str, Sequence[str]] | None = None,
    *,
    asked: list[str] | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    """`handler`, with Commons answering beside it what each file is filed under: nothing, unless `filed` says.

    `filed` is by the file's title ("Guernica.jpg"), as Commons spells it, and `asked` collects the titles asked for.
    """

    def answering(request: httpx.Request) -> httpx.Response:
        question = parse_qs(request.content.decode() or request.url.query.decode())
        if request.url.host != "commons.wikimedia.org" or question.get("prop") != ["categories"]:
            return handler(request)
        titles = question["titles"][0].split("|")
        if asked is not None:
            asked.extend(titles)
        pages = [
            {
                "title": title,
                "categories": [{"title": f"Category:{name}"} for name in (filed or {}).get(title.removeprefix("File:"), ())],
            }
            for title in titles
        ]
        return httpx.Response(200, json={"query": {"pages": pages}})

    return answering


class FakeCommons(FakeFinder):
    """Wikimedia Commons: a finder whose pictures come with no record of the work."""

    @property
    def provider(self) -> str:
        return "commons"


@dataclass
class FakeReader:
    """A reader that answers as the Art Institute's does: an object URL to its image service.

    Mirrors the real shape rather than echoing the argument: the whole point of a
    reader is that the URL a source records and the URL the tiles come from are
    *different strings*, and a stand-in that returned its input would make a
    caller that skipped the reading step pass. `answer` replaces the tiles locator
    when a test needs a direct image, or a page that shows none.
    """

    unreachable: bool = False
    answer: FetchLocator | None = None
    asked: list[str] = field(default_factory=list)

    def read(self, url: str) -> FetchLocator:
        self.asked.append(url)
        if self.unreachable:
            raise ImageSearchFailure(f"could not reach the collection to read {url!r}")
        return self.answer or FetchLocator.tiles(f"https://www.artic.edu/iiif/2/{abs(hash(url)) % 100000}")


def a_museum_holding(
    *titles: str,
    sizes: dict[str, tuple[int, int]] | None = None,
    held_as: dict[str, str] | None = None,
) -> FakeFinder:
    """A provider holding one instance of each named work, with showable previews.

    Sizes default to a gallery-grade scan, because most tests want a work that
    clears the resolution floor and only a few care about the one that does not.
    Pass `sizes` to make a particular work small.

    **`held_as` separates the title asked for from the title the collection files
    the work under**, which the query-keyed shape alone cannot express. Real
    collections do this constantly — a work catalogued under its full descriptive
    title, or in another language — and the identity comparison above the seam
    exists precisely to judge the difference. Without this, every fixture agreed
    with its query by construction and no test could reach the disagreement.
    """
    measured = sizes or {}
    spelled = held_as or {}
    holdings: dict[str, Sequence[FoundImage]] = {}
    for title in titles:
        width, height = measured.get(title, (6000, 4500))
        slug = title.lower().replace(" ", "-")
        holdings[title] = (an_image(spelled.get(title, title), url=f"https://artic.edu/{slug}", width=width, height=height),)
    found = FakeFinder(holdings=holdings)
    found.preview_bytes = a_decodable_jpeg()
    return found


@dataclass
class FakeCollectionBrowse:
    """A collection that holds whatever it was built to hold, keyed by artist.

    Keyed by the artist asked about, because the interesting supplement cases are
    the uneven ones — one artist with fifty works, one with two, one the
    collection has never heard of — and a browse that answered identically for
    every facet could not produce the spread the round-robin exists to make.

    `matched` is tracked apart from the works returned so a test can express "the
    collection holds four hundred and you are seeing three", which is the figure
    every offered work's rationale has to quote.
    """

    holdings: dict[str, Sequence[FoundImage]] = field(default_factory=dict)
    matched: dict[str, int] = field(default_factory=dict)
    unreachable: bool = False
    asked: list[list[str]] = field(default_factory=list)

    @property
    def provider(self) -> str:
        return "artic"

    def browse(self, queries: Sequence[BrowseQuery], *, per_query: int) -> Sequence[OfferedGroup]:
        self.asked.append([query.artist for query in queries])
        if self.unreachable:
            raise CollectionBrowseFailure("could not reach the collection to browse it")
        groups = []
        for query in queries:
            works = tuple(self.holdings.get(query.artist, ()))[:per_query]
            groups.append(
                OfferedGroup(
                    query=query,
                    matched=self.matched.get(query.artist, len(self.holdings.get(query.artist, ()))),
                    works=works,
                )
            )
        return tuple(groups)


def a_collection_holding(**by_artist: Sequence[str]) -> FakeCollectionBrowse:
    """A collection holding the named works for each artist, ready to be offered.

    Sized to clear the display floor, because a supplement's whole job is to put
    something showable in front of a curator and a fixture that quietly fell
    below the floor would test the exclusion rather than the offer.
    """
    holdings: dict[str, Sequence[FoundImage]] = {
        artist: tuple(
            an_image(title, artist=artist, url=f"https://artic.edu/{title.lower().replace(' ', '-')}", width=6000, height=4500)
            for title in titles
        )
        for artist, titles in by_artist.items()
    }
    return FakeCollectionBrowse(holdings=holdings)


class FakeRegistry:
    """A `Registry` answering from tables, which remembers what it was asked.

    `artists` maps a QID to the `RegistryArtist` `artist()` returns, and `works` a
    QID to the `RegistryWork` `work()` returns; `failing` makes every question
    raise `RegistryUnavailable`, which is how an outage reaches the page.
    """

    def __init__(
        self,
        *,
        items=None,
        creators=None,
        people=None,
        artists=None,
        extra_works=None,
        works=None,
        matches=None,
        similar=None,
        missing=None,
        failing=False,
        topics=None,
        topic_works=None,
        topic_artists=None,
        topics_found=None,
        work_topics=None,
        artist_topics=None,
        pages=None,
        image_sizes=None,
        names=None,
        work_facts=None,
        person_facts=None,
    ):
        #: QID → the `RegistryWorkFacts` or `RegistryPersonFacts` it answers; an
        #: absent QID is an item the registry does not have. `facts_asked` is
        #: every QID either was asked about, in order.
        self.facts_of_works = work_facts or {}
        self.facts_of_people = person_facts or {}
        self.facts_asked: list[str] = []
        self.items = items or {}
        #: Commons file → the `RegistryImageSize` `image_size` answers; an
        #: absent file is one Commons does not have. `sizes_failing` fails only
        #: these, as Commons can be down while the query service answers.
        self.image_sizes = image_sizes or {}
        self.sizes_asked: list[str] = []
        self.sizes_failing = False
        #: QID → the work pages `pages_about` answers; an absent QID has none.
        self.pages = pages or {}
        self.pages_asked: list[str] = []
        #: Work QID → {creator QID → the names `creator_names` answers}; an absent QID has none.
        self.names = names or {}
        self.names_asked: list[str] = []
        self.creators = creators or {}
        self.people = people or {}
        self.artists = artists or {}
        #: Works `artist()` lists only when asked to include them by QID: the
        #: held ones beyond the most renowned.
        self.extra_works = extra_works or {}
        #: QID → `RegistryWork`, what `work()` answers; an absent QID is an item
        #: the registry does not have.
        self.works = works or {}
        #: The words searched, joined by a space → the `RegistryWorkMatch`es
        #: `works_matching` answers; anything else finds nothing.
        self.matches = matches or {}
        #: QID → the `RegistrySimilar`s `similar_to` answers.
        self.similar = similar or {}
        self.similar_asked: list[str] = []
        #: QIDs `label_of` answers None for: items the registry does not have.
        #: Every other QID exists, named by whatever table here knows it.
        self.missing = set(missing or ())
        self.matched: list[tuple[str, bool]] = []
        self.limits: list[int] = []
        self.failing = failing
        self.searched: list[str] = []
        self.asked_about: list[str] = []
        self.works_asked: list[str] = []
        #: QID → the `RegistryTopic` `topic()` answers; absent is no such item.
        self.topics = topics or {}
        #: Topic QID → its `RegistryTopicWork`s, and → its `RegistrySimilar` artists.
        self.topic_works_of = topic_works or {}
        self.topic_artists_of = topic_artists or {}
        #: Typed text → the `RegistryTopic`s `topics_named` finds.
        self.topics_found = topics_found or {}
        #: Work QID, and artist QID → the `RegistryTopicRef`s `topics_of` answers.
        #: Mutable, so a test can change the registry's mind between sweeps.
        self.work_topics = work_topics or {}
        self.artist_topics = artist_topics or {}
        #: Each `topics_of` call: the work QIDs and the artist QIDs asked about.
        self.topics_asked: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
        self.topic_sections_asked: list[tuple[str, str]] = []
        #: Set to an Event to answer a topic's works in two stages, as Wikidata
        #: does: the ranked works at once, and their makers only once it is set.
        #: None answers in one complete stage.
        self.makers_gate: threading.Event | None = None

    def _check(self):
        if self.failing:
            raise RegistryUnavailable("Wikidata answered HTTP 503.")

    def works_by_identifier(self, scheme, values):
        self._check()
        return {value: frozenset(self.items[(scheme, value)]) for value in values if (scheme, value) in self.items}

    def creators_of(self, work_qids):
        self._check()
        return {qid: frozenset(self.creators[qid]) for qid in work_qids if qid in self.creators}

    def people_named(self, name):
        self._check()
        self.searched.append(name)
        return self.people.get(name, [])

    def artist(self, qid, *, works, holdings, include=()):
        """The configured artist, with any `extra_works` the caller asked to include appended."""
        self._check()
        self.asked_about.append(qid)
        known = self.artists.get(qid, RegistryArtist(qid=qid))
        listed = {entry.qid for entry in known.works}
        added = tuple(self.extra_works[extra] for extra in include if extra in self.extra_works and extra not in listed)
        return replace(known, works=known.works + added)

    def works_matching(self, words, *, prefix, limit):
        self._check()
        self.matched.append((" ".join(words), prefix))
        self.limits.append(limit)
        return self.matches.get(" ".join(words), [])[:limit]

    def label_of(self, qid):
        self._check()
        if qid in self.missing:
            return None
        known = self.artists.get(qid) or self.works.get(qid)
        return getattr(known, "name", None) or getattr(known, "title", None) or qid

    def similar_to(self, qid, *, limit):
        self._check()
        self.similar_asked.append(qid)
        return self.similar.get(qid, [])[:limit]

    def work(self, qid):
        self._check()
        self.works_asked.append(qid)
        return self.works.get(qid)

    def image_size(self, image):
        self._check()
        self.sizes_asked.append(image)
        if self.sizes_failing:
            raise RegistryUnavailable("Commons answered HTTP 503.")
        return self.image_sizes.get(image)

    def topic(self, qid):
        self._check()
        self.topic_sections_asked.append(("topic", qid))
        return self.topics.get(qid)

    def topic_works(self, topic, *, limit):
        self._check()
        self.topic_sections_asked.append(("works", topic.qid))
        return self.topic_works_of.get(topic.qid, [])[:limit]

    def topic_works_in_stages(self, topic, *, limit):
        works = tuple(self.topic_works(topic, limit=limit))
        gate = self.makers_gate
        if gate is not None and works:
            yield RegistryTopicWorksStage(works=tuple(self._not_all_known(work) for work in works), complete=False)
            # Bounded, so a test that fails before setting it cannot wedge a server worker.
            gate.wait(timeout=10)
            self._check()
        yield RegistryTopicWorksStage(works=works, complete=True)

    @staticmethod
    def _not_all_known(work):
        """A work as the first answer has it: nobody has said who made it, nor looked into the picture of a newer one."""
        unseen = work.image is not None and (work.year is None or work.year >= MAY_HAVE_NO_PICTURE_FROM)
        return replace(work, creators=(), creator_unknown=False, image_doubted=None if unseen else False)

    def topic_artists(self, topic, *, limit):
        self._check()
        self.topic_sections_asked.append(("artists", topic.qid))
        return self.topic_artists_of.get(topic.qid, [])[:limit]

    def topics_named(self, text):
        self._check()
        return self.topics_found.get(text, [])

    def topics_of(self, work_qids, artist_qids):
        """Each QID asked about that the tables give topics, as the real client answers: one with none is absent."""
        self._check()
        self.topics_asked.append((tuple(work_qids), tuple(artist_qids)))
        return RegistryTopicsOf(
            works={qid: tuple(self.work_topics[qid]) for qid in work_qids if self.work_topics.get(qid)},
            artists={qid: tuple(self.artist_topics[qid]) for qid in artist_qids if self.artist_topics.get(qid)},
        )

    def pages_about(self, qid):
        self._check()
        self.pages_asked.append(qid)
        return sorted(set(self.pages.get(qid, ())))

    def creator_names(self, qid):
        self._check()
        self.names_asked.append(qid)
        return {creator: frozenset(written) for creator, written in self.names.get(qid, {}).items()}

    def work_facts(self, qid):
        self.facts_asked.append(qid)
        self._check()
        return self.facts_of_works.get(qid)

    def person_facts(self, qid):
        self.facts_asked.append(qid)
        self._check()
        return self.facts_of_people.get(qid)


class FakeEncyclopedia:
    """An `Encyclopedia` answering from a table: article title → its `ArticleOpening`; an absent one has none."""

    def __init__(self, openings=None):
        self.openings = openings or {}
        self.asked: list[tuple[str, str]] = []
        self.failing = False

    def opening(self, article, *, about):
        self.asked.append((article, about))
        if self.failing:
            raise RegistryUnavailable("the encyclopedia is down")
        return self.openings.get(article)


class FakePictures:
    """A `SmallPictures` answering from a table: Commons file → its bytes, None, or the exception to raise."""

    def __init__(self, copies):
        self.copies = copies
        self.asked: list[str] = []
        #: When set, each copy waits here until the test opens it.
        self.gate: threading.Event | None = None

    def small_copy(self, image):
        self.asked.append(image)
        if self.gate is not None:
            self.gate.wait(30.0)
        copy = self.copies[image]
        if isinstance(copy, Exception):
            raise copy
        return copy


class NothingWanted:
    """An `AskedItems` for a test about something else: nothing is wanted, and nobody asked for anything."""

    def wanted_qids(self) -> frozenset[str]:
        return frozenset()

    def asked_for(self, qid: str) -> None:
        return None


class NothingWaiting:
    """An `AwaitingReview` for a test about something else: no proposed work waits for a verdict."""

    def works_awaiting_review(self):
        return ()


def a_roster(*finders, collection=None) -> SourceRoster:
    """The plugins a test's services are built over: these finders, this collection,
    and the Art Institute's reader, as the shared `sources` fixture has it."""
    return SourceRoster.of(finders=finders, collection=collection, readers={"artic": (artic_claims, FakeReader())})


def take_the_picture_away(art_root, preview_path: str) -> None:
    """Remove every tier of a kept picture, as a disk losing the files would.

    A row records the store's larger tier, and the smaller one answers a card on
    its own, so unlinking only the recorded path leaves the picture showing.
    """
    from pathlib import Path

    kept = Path(art_root) / preview_path
    tiers = list(kept.parent.glob(f"{kept.name.split('.')[0]}.*.jpg"))
    assert tiers, f"no kept picture at {preview_path}, so taking it away would test nothing"
    for tier in tiers:
        tier.unlink()


def stored_awaiting_approval(store, run_id: str) -> str:
    """Put a run where the retired approval gate left runs, as a file written before 2026-10-07 holds one.

    Written to the store directly, because nothing in the service puts a run
    there now; `approve` and `decline` still answer one.
    """
    run = store.get_run(run_id)
    store.update_run(replace(run, status=RunStatus.AWAITING_APPROVAL, approval_required=True, completed_at=None))
    return run_id

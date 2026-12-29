"""Catalogue operations — the only place their logic lives.

Everything above this module is a binding: the MCP tools unpack arguments,
call one method here, and format what comes back; the HTTP handlers will do
the same. Two implementations of "list the catalogue" would diverge within
weeks, and the divergence would show up as an agent and a click disagreeing
about the same catalogue, which reads as the product being untrustworthy
rather than as a bug.

**This is also where the catalogue's rules are enforced, at write time.** A rule
applied on the way out instead of on the way in is a rule the data can already
violate, and the violation is then permanent. Rules that span rows — exactly one
mat colour current, at most one primary source — are applied inside a store
transaction as a clear-then-set pair, because a pair that can be interrupted
between its halves leaves the catalogue in the state the rule forbids.

Works, artists, sources, originals, renditions and mat colours live here. Themes,
walls and the feed built from them live in `display.py`,
which holds this service; nothing here holds that one.

Methods are synchronous. The store is a local file answering point lookups in
well under a millisecond, and a synchronous core keeps this logic testable
without an event loop.
"""

import hashlib
import logging
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Final

from PIL import Image, UnidentifiedImageError

from arrt import clock as ambient
from arrt.library.acquisition.color import parse_hex, rgb_to_lab
from arrt.library.acquisition.mat import MAT_LIGHTNESS_FLOOR
from arrt.library.dates import StatedDate, stated_date
from arrt.library.events import LibraryEvents, WorkChange, WorkChanged, WorkChangedHandler
from arrt.library.ordering import STORED, WorkSort, in_order
from arrt.library.repeats import work_name
from arrt.library.services.facts import artist_with, held_facts, open_facts, without_the_items_facts, work_with
from arrt.library.services.quality import Fit, QualityProfile
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.records import (
    AcquisitionMethod,
    Artist,
    Artwork,
    ArtworkPage,
    ArtworkStatus,
    EventKind,
    EventPage,
    FacetDerivation,
    FactLookup,
    FetchOutcome,
    FetchStatus,
    HistoryEvent,
    IdentitySetBy,
    MatColor,
    MatMethod,
    Original,
    RecordFacts,
    Rendition,
    RenditionKind,
    ReplacedOriginal,
    RightsStatus,
    Source,
    SourceClass,
    VocabularyKind,
    WorkFacet,
    WorkNote,
    is_current,
)
from arrt.services.errors import NotFound, ServiceError
from arrt.services.fields import description_markup, relative_path, require_member, require_text
from arrt.services.store import ActState, store_write

log = logging.getLogger(__name__)

#: More works than one artist can have here: a page that is every one of them.
_EVERY_WORK: Final[int] = 1_000_000

#: How many works a listing returns when the caller does not say.
DEFAULT_LIST_LIMIT: Final[int] = 25

#: The most a single listing will return. A cap exists because the MCP client
#: truncates oversized tool output, and a silently truncated list is worse than
#: a short one that says how much it left behind.
MAX_LIST_LIMIT: Final[int] = 100

#: How many options one facet offers before the list is cut. **A rail is read, so
#: it has to be readable**: `artist` alone holds hundreds of values on a
#: thousands-work catalogue, and a control listing every one of them is a scroll
#: rather than a choice. The cut is by count, so what survives is what most of the
#: collection actually is — and the group reports how many values it holds, so a
#: control can say "50 of 512" rather than implying the vocabulary is fifty long.
#: **A value the curator has selected is never cut**, whatever its count: an
#: option that vanished from the rail could not be switched off again.
MAX_FACET_VALUES: Final[int] = 50

#: How many words one search may carry. Terms narrow rather than widen, so
#: dropping the surplus would silently *broaden* the result — the refusal names
#: the cap instead. The bound exists because each term adds a clause that folds
#: and scans every work's searched text, and a pasted paragraph would compose a
#: statement of dozens of them against a request nobody meant to make.
MAX_SEARCH_TERMS: Final[int] = 8

#: The longest commentary a work may carry, in characters. **The label's last
#: line, and the first a small panel drops** (`accessibility-spec.md`): it is
#: one sentence read from across the room, and at the six-inch panel's standing
#: distance it does not fit at all. A hard cap, so a paragraph pasted into the
#: field is refused by name rather than sent to every wall to be cut off there.
MAX_COMMENTARY_CHARS: Final[int] = 280

#: The longest private note on a work, in characters.
MAX_NOTE_CHARS: Final[int] = 4000


def machine_now() -> datetime:
    """This machine's clock, in UTC: what a service reads when it was handed no clock."""
    return ambient.now()


def new_id() -> str:
    """A fresh random identity: what a service mints when it was handed no id source."""
    return ambient.new_id()


@dataclass(frozen=True, slots=True)
class FacetClaim:
    """One thing a source says a work is, before it is recorded."""

    kind: VocabularyKind
    value: str
    #: The registry item the value names, where the source gave one.
    value_qid: str | None = None


@dataclass(frozen=True, slots=True)
class FacetReplacement:
    """What replacing one source's facets on a work changed."""

    #: The source's earlier rows taken away.
    withdrawn: int
    #: Its rows the work now carries. Fewer than the claims where a claim
    #: repeated another, or the work already carried it from elsewhere.
    written: int


@dataclass(frozen=True, slots=True)
class ArtworkDetail:
    """A work together with the artist record it points at, if any."""

    artwork: Artwork
    artist: Artist | None


@dataclass(frozen=True, slots=True)
class HeldWork:
    """What the catalogue holds of one work that says whether it can go on a wall, read beside many others."""

    artwork: Artwork
    artist: Artist | None
    original: Original | None
    #: In `list_renditions`'s order, which is the order a master is chosen from.
    renditions: Sequence[Rendition]
    #: The colour in force, as `current_mat_color` answers it.
    mat_color: MatColor | None


@dataclass(frozen=True, slots=True)
class CardFacts:
    """What the catalogue holds of a work that a card draws and `Artwork` does not carry."""

    original: Original | None
    #: `#rrggbb` of the mat in force, None while none is chosen.
    mat_hex: str | None
    #: Its colours in words, the most present first.
    palette: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class KnownOf:
    """What a work can be ordered or grouped by: its title, the year its date states, and what it is said to be."""

    title: str
    date: StatedDate | None
    movements: tuple[str, ...]
    subjects: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FacetOption:
    """One value a facet control offers, and what choosing it would select."""

    value: str
    #: How many works the *rest* of the filter selects that also carry this value.
    #: Computed with this facet's own selection dropped — see `WorkQuery.without`.
    count: int
    selected: bool

    @property
    def disabled(self) -> bool:
        """True for an option that would select nothing, and it is still returned.

        **Disabled, never omitted.** Hiding a zero makes the vocabulary appear to
        shrink as filters are applied, which reads as data loss rather than as an
        empty intersection — and it takes away the only on-screen evidence that
        the combination the curator is imagining does not exist.

        A *selected* value is never disabled even at zero, because the control
        that turns it off is the same control that would be greyed out. That is
        the state a shared link can arrive in, and it is the one state from which
        an empty grid has to be escapable.
        """
        return self.count == 0 and not self.selected


@dataclass(frozen=True, slots=True)
class FacetGroup:
    """One facet kind as a control renders it."""

    kind: VocabularyKind
    #: Ordered by count, commonest first, then by value. Capped at
    #: `MAX_FACET_VALUES` with every selected value kept regardless.
    options: Sequence[FacetOption]
    #: How many distinct values this kind holds across the catalogue, before the
    #: cap. Present so a control can say how much it is not showing.
    total_values: int

    @property
    def truncated(self) -> bool:
        """True when this kind holds values the options do not carry."""
        return len(self.options) < self.total_values


@dataclass(frozen=True, slots=True)
class ArtworkListing:
    """One page of works, and enough context to describe it honestly."""

    entries: Sequence[ArtworkDetail]
    total: int
    limit: int
    offset: int
    #: One group per facet kind, always all of them and always in vocabulary
    #: order, so a control does not appear and disappear as the catalogue is
    #: filtered. A kind the catalogue holds no facets of comes back with no
    #: options rather than being left out.
    facets: Sequence[FacetGroup] = ()

    @property
    def truncated(self) -> bool:
        """True when works matched the filter that this page does not carry."""
        return self.offset + len(self.entries) < self.total


@dataclass(frozen=True, slots=True)
class RenditionView:
    """A rendition and whether it still matches the image it was made from.

    Staleness is derived on every read rather than stored, so it cannot disagree
    with the original it is a statement about. The 2024 code expressed the same
    intent imperatively — clearing the television's state whenever it regenerated
    an image — which worked only at the one site that remembered to.
    """

    rendition: Rendition
    stale: bool


#: Why a write naming the `artist` facet is refused: it is no row, and the
#: work's artist is the one thing it reads.
ARTIST_FACET_REFUSAL: Final[str] = (
    "A work's artist facet is whoever the Library says made it; it is never recorded or removed as a facet. "
    "Change the work's artist instead."
)


def _work_sort(sort: str | None, last_shown: Mapping[str, datetime] | None) -> WorkSort:
    """The order `sort` names, title when it names none. Refuses a name that is no order, and `unseen` with nothing to go by."""
    if sort is None:
        return WorkSort.TITLE
    order = require_member(sort, enum=WorkSort, field="sort")
    if order is WorkSort.UNSEEN and last_shown is None:
        raise ServiceError("sort 'unseen' needs to be told when each work was last on a wall.")
    return order


def _from(facet: WorkFacet, source_note: str, derivation: FacetDerivation) -> bool:
    """Whether this row is one source's or one rule's own answer, and so what its next answer replaces."""
    return facet.derivation is derivation and facet.source_note == source_note


def _offered(options: Sequence[FacetOption]) -> Sequence[FacetOption]:
    """Order a kind's options and cut the tail, keeping every selected one.

    Commonest first, then alphabetically, because what a rail is *for* is showing
    where most of the collection is; a value the curator has already chosen
    survives the cut whatever its count, since the control that removes it is the
    option itself.
    """
    ordered = sorted(options, key=lambda option: (-option.count, option.value.casefold()))
    if len(ordered) <= MAX_FACET_VALUES:
        return ordered
    kept = list(ordered[:MAX_FACET_VALUES])
    # The tail is already in order, so appending from it keeps the whole list in
    # order — nothing is re-sorted and the kept prefix does not move.
    kept.extend(option for option in ordered[MAX_FACET_VALUES:] if option.selected)
    return kept


@dataclass(frozen=True, slots=True)
class NoteAsRead:
    """The note a caller has read and means to replace: when it was written, or None where there was none."""

    updated_at: datetime | None


class NoteChanged(ServiceError):
    """A refusal to write over a note the caller has not read. Its message never says the note's words."""

    def __init__(self, current: WorkNote | None) -> None:
        super().__init__("The note was changed somewhere else since it was read here. Nothing was replaced.")
        #: What is there now, or None where it was cleared.
        self.current = current


def _replaced_by(held: Original, *, at: datetime) -> ReplacedOriginal:
    """The image a work holds, as the one it held before."""
    return ReplacedOriginal(
        artwork_id=held.artwork_id,
        source_id=held.source_id,
        relative_path=held.relative_path,
        width=held.width,
        height=held.height,
        byte_size=held.byte_size,
        content_hash=held.content_hash,
        fetch_status=held.fetch_status,
        replaced_at=at,
    )


class CatalogueService:
    """Read and write the catalogue, and announce what changed."""

    def __init__(
        self,
        store: CatalogueStore,
        events: LibraryEvents | None = None,
        *,
        art_root: Path | None = None,
        now: Callable[[], datetime] = machine_now,
        mint_id: Callable[[], str] = new_id,
    ) -> None:
        self._store = store
        #: The clock every record this service writes is stamped by, and the
        #: source of every identity it mints. Defaults read the machine, so the
        #: container and the seed construct it as before; a test passes its own,
        #: and the records carry exactly what it said. **One act reads the clock
        #: once**: a write that records an event beside its row passes the event
        #: the row's instant rather than reading again.
        self._now = now
        self._mint_id = mint_id
        #: The Library owns its publisher, so a catalogue built without one still
        #: announces, to nobody. The container passes the one Programming is
        #: subscribed to.
        self._events = events if events is not None else LibraryEvents()
        #: Each hashed picture's pixel size, by its content hash. The hash names
        #: the bytes, so the size under it never changes, and a picture's header
        #: is read once per process rather than on every manifest build.
        self._sizes: dict[str, tuple[int, int]] = {}
        #: What `_ids_by_name` last read, and the file's mark when it did, as one value.
        self._named: tuple[tuple[int, int], Mapping[str, Sequence[tuple[str, str | None]]]] | None = None
        #: Where a render's relative path points, so its bytes can be hashed.
        #: None for a catalogue that never serves media, which records renders
        #: without a content hash and serves none.
        self._art_root = art_root
        #: The works a bulk act has changed so far, by how, announced together
        #: when its transaction commits (`announcing_together`). Seen only by
        #: the act that opened it.
        self._gathered: ActState[dict[WorkChange, list[str]]] = ActState(store)

    def subscribe(self, handler: WorkChangedHandler) -> None:
        """Be told, after each commit, which works changed and how."""
        self._events.subscribe(handler)

    def _announce(self, change: WorkChange, artwork_id: str) -> None:
        """Publish once the change is committed, and not at all if it is rolled back.

        Inside a bulk act, gathered into the one announcement the act makes.
        """
        gathered = self._gathered.current()
        if gathered is not None:
            gathered.setdefault(change, []).append(artwork_id)
            return
        event = WorkChanged(change=change, work_ids=(artwork_id,))
        self._store.after_commit(lambda: self._events.publish(event))

    @contextmanager
    def announcing_together(self) -> Iterator[None]:
        """One transaction whose works are announced as one event per kind of change, once it commits.

        A bulk act's fifty archives are one `work.archived` of fifty ids, so a
        subscriber acts once (`events.py`). Gathered only while the act's
        transaction holds the store, so no other act's announcement joins it; a
        rollback discards the gathered works with the change they describe.
        Nesting joins the outer act.
        """
        if self._gathered.current() is not None:
            yield
            return
        with self._gathered.opened({}) as gathered:
            yield
            for change, work_ids in gathered.items():
                event = WorkChanged(change=change, work_ids=tuple(dict.fromkeys(work_ids)))
                self._store.after_commit(partial(self._events.publish, event))

    # -- reads: works ---------------------------------------------------------

    def _query(
        self,
        *,
        status: str | None,
        q: str | None,
        facets: Mapping[str, Sequence[str]] | None,
        artist_id: str | None,
        within: Sequence[str] | frozenset[str] | None = None,
    ) -> WorkQuery:
        """The one place a listing's narrowings become a `WorkQuery`.

        The page, the id set a theme's count is taken over and the ordered
        ids behind *Select all* all build their query here, so a narrowing
        added to one reaches the others. The base set and the page are still
        read under separate scopes, so a write landing between them can skew a
        count by one; that is accepted at household scale.
        """
        return WorkQuery(
            status=self._parse_status(status),
            terms=self._parse_terms(q),
            facets=self._parse_facets(facets),
            artist_id=artist_id,
            within=None if within is None else frozenset(within),
        )

    def list_artworks(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        facets: Mapping[str, Sequence[str]] | None = None,
        limit: int | None = None,
        offset: int = 0,
        sort: str | None = None,
        artist_id: str | None = None,
        within: Sequence[str] | frozenset[str] | None = None,
        last_shown: Mapping[str, datetime] | None = None,
    ) -> ArtworkListing:
        """Page through the catalogue, narrowed by text and by facet.

        `status` is optional: omitting it lists accepted and archived works
        together, which is what "the whole catalogue" means.

        `q` is free text, split on whitespace; every word must appear somewhere in
        the work's own text or its artist's name. `facets` maps a facet kind to
        the values chosen for it — several values within a kind mean *either*,
        several kinds mean *both*. `sort` is a `WorkSort` value (`title`, the
        default; `artist`; `newest`; `year`; `size`; `unseen`) and changes only
        how the page is ordered, never which works the total and the facet counts
        describe. `last_shown` is when each work was last on a wall, which only
        Programming knows: `unseen` is refused without it.

        `within` restricts the listing to those work ids, and everything else
        narrows within it, counts included: it is how a theme's slice is listed
        without the Library knowing what a theme is. Empty selects nothing;
        `None` restricts nothing.

        **The facet counts come back with the page rather than from a second
        route**, because they answer the same question the grid answers — what
        does this filter select? — and two routes would give a curator two answers
        to it, which could differ by a write landing between the calls. The cost
        is that they are recomputed on page 2 of a grid that did not change them;
        that is accepted on a loopback service serving one household, and
        `api-contract.md` records the measurement and the trigger for revisiting.
        """
        resolved_order = _work_sort(sort, last_shown)
        resolved_limit = DEFAULT_LIST_LIMIT if limit is None else limit
        if not 1 <= resolved_limit <= MAX_LIST_LIMIT:
            raise ServiceError(f"limit must be between 1 and {MAX_LIST_LIMIT}, got {resolved_limit}.")
        if offset < 0:
            raise ServiceError(f"offset cannot be negative, got {offset}.")

        query = self._query(status=status, q=q, facets=facets, artist_id=artist_id, within=within)
        # **One read scope over the page, the total and every facet count.**
        # These are four statements or more, and the response asserts they agree:
        # the counts are offered as what the grid *would* hold, so a write
        # landing between the page and its counts publishes a page whose parts
        # were never simultaneously true. This is the guarantee `select_page`
        # already gave the rows and their total by taking one lock, extended to
        # a read the service composes rather than the store — and it is the
        # reason the counts can be in this response at all rather than behind a
        # second route, so it has to be true and not merely intended.
        with self._store.reading():
            page = self._ordered_page(query, resolved_order, last_shown or {}, limit=resolved_limit, offset=offset)
            groups = self._facet_groups(query)
            # Attribution is the first thing anyone judges a work by, so a
            # listing that returned a bare artist id would send every caller
            # straight back for a second read. Resolved here, in one read for the
            # page. Inside the scope with the rest: a work whose artist was
            # renamed mid-listing would otherwise be attributed to a name the
            # same response's counts were not computed against.
            entries = self._with_artists(page.artworks)
        return ArtworkListing(
            entries=entries,
            total=page.total,
            limit=resolved_limit,
            offset=offset,
            facets=groups,
        )

    def matching_ids(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        facets: Mapping[str, Sequence[str]] | None = None,
        artist_id: str | None = None,
    ) -> frozenset[str]:
        """The ids of every work these narrowings select, unpaged.

        The same narrowings `list_artworks` takes, read the same way, less the
        id restriction: this is the set a theme option's count is taken over,
        and a theme's count ignores the theme's own selection as a facet's
        ignores its own (`_facet_groups`). Programming counts each theme's
        members among these ids, so the Library never learns what a theme is.
        """
        return self._store.artwork_ids_matching(self._query(status=status, q=q, facets=facets, artist_id=artist_id))

    def matching_ids_in_order(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        facets: Mapping[str, Sequence[str]] | None = None,
        artist_id: str | None = None,
        within: Sequence[str] | frozenset[str] | None = None,
        sort: str | None = None,
        last_shown: Mapping[str, datetime] | None = None,
    ) -> Sequence[str]:
        """Every work these narrowings select, by id, in the order a listing would show them.

        For an act on a whole filter — *Select all* on Artworks, then Add to
        theme — where the works join a theme in the order the curator saw
        them, rather than in whatever order a set happens to iterate. The same
        narrowings, the same `sort` and the same `last_shown` as `list_artworks`,
        unpaged, because the act is on every work the filter matches and not on
        the ones loaded.
        """
        resolved_order = _work_sort(sort, last_shown)
        query = self._query(status=status, q=q, facets=facets, artist_id=artist_id, within=within)
        with self._store.reading():
            total = len(self._store.artwork_ids_matching(query))
            if not total:
                return []
            page = self._ordered_page(query, resolved_order, last_shown or {}, limit=total, offset=0)
        return [artwork.id for artwork in page.artworks]

    def _ordered_page(
        self, query: WorkQuery, order: WorkSort, last_shown: Mapping[str, datetime], *, limit: int, offset: int
    ) -> ArtworkPage:
        """A page in `order`: the store's own statement, or every work the query selects, ordered here and then cut."""
        if order in STORED:
            return self._store.list_artworks(query, limit=limit, offset=offset, order=STORED[order])
        every = self._store.list_artworks(query, limit=-1, offset=0)
        return ArtworkPage(artworks=in_order(every.artworks, order, last_shown)[offset : offset + limit], total=every.total)

    def original_sizes(self, artwork_ids: Sequence[str] | frozenset[str]) -> Mapping[str, tuple[int, int]]:
        """The held master's pixel width and height for each of these works that has one.

        One read for the lot, so a facet over a few thousand works costs one
        statement rather than one per work. A work with no master is absent from
        the answer, which is how a caller tells "no size known" from a size.
        """
        wanted = set(artwork_ids)
        return {work_id: size for work_id, size in self._store.original_sizes().items() if work_id in wanted}

    def archive_artworks(self, artwork_ids: Sequence[str]) -> Sequence[str]:
        """Archive each of these works that is in circulation, in one transaction.

        Returns the ids archived now. A work already archived is passed over
        rather than refused: a selection made by a filter can hold archived
        works, and refusing the whole act for one of them would make *Archive*
        on a selection unusable exactly when the curator is tidying. An id the
        catalogue does not hold refuses the whole act, in `archive_artwork`'s
        words, so nothing is half-done.
        """
        archived: list[str] = []
        # Announced as one: every wall is reconciled once for the act, not once
        # per work on the request's thread (`events.py`).
        with self.announcing_together():
            for artwork_id in dict.fromkeys(artwork_ids):
                if self._require_artwork(artwork_id).status is ArtworkStatus.ARCHIVED:
                    continue
                self.archive_artwork(artwork_id)
                archived.append(artwork_id)
        return archived

    def _facet_groups(self, query: WorkQuery) -> Sequence[FacetGroup]:
        """Every facet kind, with each value's count and whether it is chosen.

        **The rule this method exists for: a facet's counts are computed over the
        results filtered by every *other* facet, never by its own.** Including its
        own would collapse each control to the single value already chosen — the
        curator could not change their mind about Baroque without first clearing
        Baroque, which at a rail of six controls is a filter that can only be
        escaped and never adjusted.

        What it buys is the acceptance criterion: an option offered as enabled has
        a count computed against exactly the filter that would be in force once it
        is clicked, so **clicking an enabled option cannot produce an empty grid**.
        Free text is the one narrowing that can, and it explains itself.

        **The kinds nobody has filtered on are counted together, in one
        statement.** That is not an exception to the rule above — it *is* the
        rule: `without(kind)` returns the same query for every kind that is not
        narrowing anything, so those kinds all need one and the same count. Only a
        kind with a selection of its own needs a query of its own. Measured on the
        4,000-work corpus with `tools/search_latency.py`, this and the unnarrowed
        skip in `_Restriction.narrows` together took the whole listing's median
        from **57 ms to 6 ms** unfiltered and from **101 ms to 31 ms** with a
        search term.
        """
        vocabulary = self._store.facet_vocabulary(status=query.status)
        # A kind with nothing chosen has nothing to drop, so `without` leaves the
        # query as it stands and one statement answers for all of them together.
        unfiltered = [kind for kind in VocabularyKind if not query.facets.get(kind)]
        counts = dict(self._store.count_facet_values(unfiltered, query))
        for kind in VocabularyKind:
            if query.facets.get(kind):
                counts.update(self._store.count_facet_values([kind], query.without(kind)))

        groups: list[FacetGroup] = []
        for kind in VocabularyKind:
            held = list(vocabulary.get(kind, ()))
            chosen = set(query.facets.get(kind, ()))
            # A chosen value the catalogue does not hold — a shared link naming
            # a value since renamed away, or one that exists only among works the
            # status filter excludes — is still offered, at zero and selected.
            # Otherwise the filter in force would have no control to turn it off.
            values = held + [value for value in chosen if value not in set(held)]
            tallies = counts[kind]
            options = [FacetOption(value=value, count=tallies.get(value, 0), selected=value in chosen) for value in values]
            groups.append(FacetGroup(kind=kind, options=_offered(options), total_values=len(values)))
        return groups

    def get_artwork(self, artwork_id: str) -> ArtworkDetail:
        """Return one work in full, with its artist resolved."""
        artwork = self._require_artwork(artwork_id)
        return ArtworkDetail(artwork=artwork, artist=self._resolve_artist(artwork.artist_id, {}))

    def held_as(self, *, title: str, artist: str | None, qid: str | None) -> str | None:
        """The held work something found elsewhere is, by its item, else by its title and its maker's name; None where none is.

        A work in circulation before an archived one, and the oldest first. A
        title that names nothing (*Untitled*, *Composition*) is no answer on its
        own (`library/repeats.py`), and neither is one title where both works
        carry an item and the items differ: two items are two works.
        """
        if qid is not None:
            held = self._store.circulating_ids_by_qid().get(qid)
            if held:
                return held[0]
        name = work_name(title, artist)
        if name is None:
            return None
        return next((held_id for held_id, item in self._ids_by_name().get(name, ()) if None in (item, qid) or item == qid), None)

    def _ids_by_name(self) -> Mapping[str, Sequence[tuple[str, str | None]]]:
        """Every held work that its title and maker name, by that name, each with its item; read again only after a write."""
        with self._store.reading():
            mark, kept = self._store.written_mark(), self._named
            if kept is not None and kept[0] == mark:
                return kept[1]
            works = self._store.works_by_title_and_maker()
        named: dict[str, list[tuple[str, str | None]]] = {}
        for work_id, title, maker, qid in works:
            name = work_name(title, maker)
            if name is not None:
                named.setdefault(name, []).append((work_id, qid))
        if mark is not None:
            self._named = (mark, named)
        return named

    def accepted_work_ids(self) -> Sequence[str]:
        """Every work in circulation, by id, oldest first: what Programming reconciles against."""
        return self._store.accepted_artwork_ids()

    def find_artwork(self, artwork_id: str) -> ArtworkDetail | None:
        """`get_artwork` for a caller to whom an unknown id is an answer, not a mistake.

        The Library's facade is that caller: it answers for ids Programming holds
        as references that may no longer resolve. A separate method rather than
        a caught refusal, so that a refusal `get_artwork` gains later for some
        other reason cannot be misread as "not held".
        """
        artwork = self._store.get_artwork(artwork_id)
        if artwork is None:
            return None
        return ArtworkDetail(artwork=artwork, artist=self._resolve_artist(artwork.artist_id, {}))

    # -- reads: how a work can be re-acquired ---------------------------------

    def list_sources(self, artwork_id: str) -> Sequence[Source]:
        """Every place this work can be obtained from, the primary one first.

        More than one is the point: a work held by several institutions survives
        any one of them reorganising its site, which is what makes re-acquiring
        it from scratch a promise rather than a hope.
        """
        self._require_artwork(artwork_id)
        return self._store.list_sources(artwork_id)

    def get_original(self, artwork_id: str) -> Original | None:
        """The master image this work holds, or None if none has been acquired."""
        self._require_artwork(artwork_id)
        return self._store.get_original(artwork_id)

    def replaced_original(self, artwork_id: str) -> ReplacedOriginal | None:
        """The image this work held before the one it holds now, kept so the replacement can be undone; None if there is none."""
        self._require_artwork(artwork_id)
        return self._store.get_replaced_original(artwork_id)

    def pictured(self, artwork_ids: Sequence[str]) -> str | None:
        """The first of these works that holds a master image, whose thumbnail can be made; None when none does.

        What a registry row that is held pictures itself by, so a page asks for
        no thumbnail the server would refuse and says *No picture* instead. An
        id the catalogue does not hold pictures nothing rather than refusing:
        the rows were matched a moment before, and a work archived since is no
        reason to fail the page.
        """
        with self._store.reading():
            return next((artwork_id for artwork_id in artwork_ids if self._store.get_original(artwork_id) is not None), None)

    def fit(self, artwork_id: str, *, profile: QualityProfile) -> Fit:
        """Judge the work's held original against the quality profile."""
        original = self.get_original(artwork_id)
        if original is None:
            raise ServiceError(f"Artwork {artwork_id!r} has no acquired original to judge.")
        return profile.judge(width=original.width, height=original.height)

    # -- reads: what has been rendered ----------------------------------------

    def list_renditions(self, artwork_id: str) -> Sequence[RenditionView]:
        """Every derived output for this work, each with whether it is current.

        A stale rendition is one whose source image is no longer the image the
        work holds. It is regenerated rather than served, so saying which are
        stale is the whole reason the parent's hash is carried on the row.

        The verdict comes from `is_current`, which every surface that needs it
        shares — see its docstring for why one home rather than three.
        """
        self._require_artwork(artwork_id)
        original = self._store.get_original(artwork_id)
        return [
            RenditionView(rendition=rendition, stale=not is_current(rendition, original))
            for rendition in self._store.list_renditions(artwork_id)
        ]

    # -- reads: the mat -------------------------------------------------------

    def mat_color_history(self, artwork_id: str) -> Sequence[MatColor]:
        """Every mat colour ever chosen for this work, newest first.

        Superseded choices are kept because mat quality is this product's
        subjective quality bar: "the new model picked a worse colour" has to be
        both answerable and reversible.
        """
        self._require_artwork(artwork_id)
        return self._store.list_mat_colors(artwork_id)

    def current_mat_color(self, artwork_id: str) -> MatColor | None:
        """The mat colour in force, or None if none has been chosen."""
        for mat_color in self.mat_color_history(artwork_id):
            if mat_color.is_current:
                return mat_color
        return None

    def held_works(self, artwork_ids: Collection[str]) -> Mapping[str, HeldWork]:
        """Each of these works that the catalogue holds, by id, with everything `HeldWork` carries; an id not held is absent.

        **A fixed number of store reads however many works are asked about**:
        one per kind of row, under one read scope, so the set is answered as one
        instant of the catalogue rather than as each work was at its own
        moment. The reconcile asks this of every work of every hung theme while
        it holds the store's lock, and an act arriving meanwhile waits for it,
        so its cost is a handful of statements whatever the Library holds.
        """
        with self._store.reading():
            artworks = self._store.get_artworks(artwork_ids)
            if not artworks:
                return {}
            artists = self._store.get_artists({work.artist_id for work in artworks.values() if work.artist_id is not None})
            originals = self._store.get_originals(artworks.keys())
            renditions = self._store.list_renditions_of(artworks.keys())
            mats = self._store.current_mat_colors(artworks.keys())
        return {
            work_id: HeldWork(
                artwork=artwork,
                artist=None if artwork.artist_id is None else artists.get(artwork.artist_id),
                original=originals.get(work_id),
                renditions=renditions.get(work_id, ()),
                mat_color=mats.get(work_id),
            )
            for work_id, artwork in artworks.items()
        }

    def resolve_details(self, artwork_ids: Sequence[str]) -> Sequence[ArtworkDetail]:
        """Return these works in the order given, each with its artist resolved: two reads, however many works.

        An id the catalogue does not hold refuses the whole list, by name.
        """
        with self._store.reading():
            held = self._store.get_artworks(artwork_ids)
            return self._with_artists(
                [held[artwork_id] if artwork_id in held else self._require_artwork(artwork_id) for artwork_id in artwork_ids]
            )

    def _with_artists(self, artworks: Sequence[Artwork]) -> Sequence[ArtworkDetail]:
        """These works, each with its artist, in one read for them all."""
        artists = self._store.get_artists({work.artist_id for work in artworks if work.artist_id is not None})
        return [
            ArtworkDetail(artwork=work, artist=None if work.artist_id is None else artists.get(work.artist_id))
            for work in artworks
        ]

    def card_facts(self, artwork_ids: Collection[str]) -> Mapping[str, CardFacts]:
        """What a card says of each of these works beyond its own record: three reads, however many works.

        Every id asked about is answered; one the catalogue does not hold has none of it.
        """
        with self._store.reading():
            originals = self._store.get_originals(artwork_ids)
            mats = self._store.current_mat_colors(artwork_ids)
            palettes = self._store.facet_values_of(artwork_ids, [VocabularyKind.PALETTE])
        return {
            artwork_id: CardFacts(
                original=originals.get(artwork_id),
                mat_hex=mats[artwork_id].hex_rgb if artwork_id in mats else None,
                palette=tuple(value for _kind, value in palettes.get(artwork_id, ())),
            )
            for artwork_id in artwork_ids
        }

    def known_of(self, artwork_ids: Collection[str]) -> Mapping[str, KnownOf]:
        """What each of these works is known by, for the ones held: two reads, however many works."""
        with self._store.reading():
            artworks = self._store.get_artworks(artwork_ids)
            said = self._store.facet_values_of(artworks.keys(), [VocabularyKind.MOVEMENT, VocabularyKind.SUBJECT])
        return {
            work_id: KnownOf(
                title=artwork.title,
                date=stated_date(artwork.date_created),
                movements=tuple(value for kind, value in said.get(work_id, ()) if kind is VocabularyKind.MOVEMENT),
                subjects=tuple(value for kind, value in said.get(work_id, ()) if kind is VocabularyKind.SUBJECT),
            )
            for work_id, artwork in artworks.items()
        }

    # -- writes: artists and works --------------------------------------------

    def list_artists(self) -> Sequence[Artist]:
        """Every artist held, in a stable order by name."""
        return self._store.list_artists()

    def add_artist(
        self,
        *,
        name: str,
        nationality: str | None = None,
        born: int | None = None,
        died: int | None = None,
        lifespan_text: str | None = None,
        biography: str | None = None,
        family_name: str | None = None,
        given_name: str | None = None,
        display_nationality: str | None = None,
    ) -> Artist:
        """Record an artist and return it with its minted identity."""
        artist = Artist(
            id=self._mint_id(),
            name=require_text(name, field="name"),
            nationality=nationality,
            born=born,
            died=died,
            lifespan_text=lifespan_text,
            biography=biography,
            family_name=family_name,
            given_name=given_name,
            display_nationality=display_nationality,
        )
        store_write(self._store.add_artist, artist)
        return artist

    def label_facts_for(
        self,
        artist_id: str,
        *,
        family_name: str | None,
        given_name: str | None,
        display_nationality: str | None,
    ) -> Artist:
        """Say what the e-paper label needs about a stored artist and cannot derive.

        **The only edit an artist row has, and it exists because these fields
        arrived after the rows did.** Every artist in a seeded catalogue was
        written from a source that gave one undivided name string and whatever
        prose the institution printed for a nationality. The label leads with the
        family part — a fact no rule over that string can recover for "van Gogh"
        or "Frank Lloyd Wright" — and it has no room for "Born Moscow (formerly
        Russian Empire, now Russia)". Both are supplied by whoever knows, to rows
        that already exist.

        **Narrow on purpose.** A general artist edit would let a caller overwrite
        the nationality and the dates that came from the holding institution with
        whatever it happened to hold, and nothing asks for that; this touches only
        the fields no source ever supplied. `display_nationality` is one of them
        rather than an edit of `nationality`: the recorded string is the
        provenance and is not this caller's to replace.

        Passing `None` clears a field, which is what a record that turns out not
        to be a person needs, and what a nationality that needs no shortening
        means.
        """
        artist = self._store.get_artist(artist_id)
        if artist is None:
            raise NotFound(f"No artist with id {artist_id!r} is in the Library.")
        named = replace(
            artist,
            family_name=family_name,
            given_name=given_name,
            display_nationality=display_nationality,
        )
        store_write(self._store.update_artist, named)
        return named

    def add_artwork(
        self,
        *,
        title: str,
        artist_id: str | None = None,
        date_created: str | None = None,
        medium: str | None = None,
        dimensions: str | None = None,
        description: str | None = None,
        rights: str | None = None,
        commentary: str | None = None,
        wikidata_qid: str | None = None,
        at: datetime | None = None,
    ) -> Artwork:
        """Record a work in the catalogue and return it.

        `wikidata_qid` is the item the curator chose the work by, when they did,
        and is recorded as theirs so the matcher never replaces it.

        A work enters the catalogue already accepted — there is no other way
        in. Everything before acceptance is a candidate, which is a separate
        entity with its own verdict, so an artwork never carries a pending or
        rejected state of its own to drift out of step with it.

        `at` is the instant of the act this is part of (an acceptance passes its
        verdict's), so the work, its verdict and its history line agree; None
        reads this service's clock.
        """
        if artist_id is not None and self._store.get_artist(artist_id) is None:
            raise NotFound(f"No artist with id {artist_id!r} is in the Library.")
        now = self._now() if at is None else at
        artwork = Artwork(
            id=self._mint_id(),
            title=require_text(title, field="title"),
            created_at=now,
            status=ArtworkStatus.ACCEPTED,
            artist_id=artist_id,
            date_created=date_created,
            medium=medium,
            dimensions=dimensions,
            # Normalised on the way in, once, rather than by every renderer that
            # ever reads it back out.
            description=description_markup(description),
            rights=rights,
            accepted_at=now,
            # Not passed through `description_markup`: that strips a holding
            # institution's HTML paragraph down to text, and commentary is
            # written for a wall label rather than fetched from anywhere, so
            # there is no markup to take out of it.
            commentary=commentary,
            wikidata_qid=wikidata_qid,
            wikidata_qid_set_by=None if wikidata_qid is None else IdentitySetBy.CURATOR,
        )
        store_write(self._store.add_artwork, artwork)
        self._announce(WorkChange.ACCEPTED, artwork.id)
        return artwork

    def archive_artwork(self, artwork_id: str) -> Artwork:
        """Take a work out of circulation, keeping its record and its mat history."""
        artwork = self._require_artwork(artwork_id)
        if artwork.status is ArtworkStatus.ARCHIVED:
            raise ServiceError(f"Artwork {artwork_id!r} is already archived.")
        archived = replace(artwork, status=ArtworkStatus.ARCHIVED)
        # The event commits with the change it records, so the history never
        # names an archive that was rolled back, nor misses one that landed.
        with self._store.transaction():
            store_write(self._store.update_artwork, archived)
            self.record_event(EventKind.ARCHIVED, work_id=artwork_id, detail={"title": artwork.title})
        # A work out of circulation is taken off every feed by Programming,
        # which hears this and owns the feeds. The Library writes no
        # Programming table, and so needs to know nothing about walls.
        self._announce(WorkChange.ARCHIVED, artwork_id)
        return archived

    def restore_artwork(self, artwork_id: str) -> Artwork:
        """Return an archived work to circulation.

        Its renditions may have gone stale while it was away; they are checked
        against the held original's hash on every read, so nothing has to
        remember to invalidate them here.
        """
        artwork = self._require_artwork(artwork_id)
        if artwork.status is ArtworkStatus.ACCEPTED:
            raise ServiceError(f"Artwork {artwork_id!r} is not archived.")
        restored = replace(artwork, status=ArtworkStatus.ACCEPTED)
        with self._store.transaction():
            store_write(self._store.update_artwork, restored)
            self.record_event(EventKind.RESTORED, work_id=artwork_id, detail={"title": artwork.title})
        self._announce(WorkChange.ACCEPTED, artwork_id)
        return restored

    def set_commentary(self, artwork_id: str, text: str | None) -> Artwork:
        """Write the work's commentary, its label's own line, or clear it.

        **The curator's words, not the source's.** Commentary is written for the
        wall label and fetched from nowhere, so it is the one field of a work a
        person sets; the title, artist and dates stay what the source said
        (`information-architecture.md` § Boundaries).

        The text is trimmed at its ends, and nothing left after trimming clears
        it: clearing and writing are one act. **A line break inside it is kept**,
        since a label may set the line in two (the contract's label corpus holds
        such a commentary as a case a Player must measure); `\r\n` and a lone
        `\r` become `\n`, so one break has one spelling on the wire, and a break
        counts as one character. Longer than `MAX_COMMENTARY_CHARS`, counted after
        that, is refused, naming the cap. Writing what the work already carries changes nothing and
        announces nothing; anything else is journalled and announced as
        `work.label_changed`, so every wall carrying the work is sent its new
        label though its picture and mat are unchanged.
        """
        artwork = self._require_artwork(artwork_id)
        commentary = None if text is None else (text.replace("\r\n", "\n").replace("\r", "\n").strip() or None)
        if commentary is not None and len(commentary) > MAX_COMMENTARY_CHARS:
            raise ServiceError(
                f"Commentary is {len(commentary)} characters, longer than the {MAX_COMMENTARY_CHARS} a label's line may "
                "be. Shorten it to one sentence."
            )
        if commentary == artwork.commentary:
            return artwork
        updated = replace(artwork, commentary=commentary)
        store_write(self._store.update_artwork, updated)
        log.info(
            "the commentary of %s was %s",
            artwork_id,
            "cleared" if commentary is None else "set",
            extra={
                "event": "catalogue.commentary_set",
                "artwork_id": artwork_id,
                # Its length, never its words: a log line carries no curator's text.
                "characters": 0 if commentary is None else len(commentary),
            },
        )
        self._announce(WorkChange.LABEL_CHANGED, artwork_id)
        return updated

    def work_note(self, artwork_id: str) -> WorkNote | None:
        """The person's private note on this work, or None.

        **For the person's own screen only.** It is never put on a wall, a
        label, a feed, a model's prompt, an assistant's answer or anything told
        to Heresay (`security-model.md` § The private note).
        """
        self._require_artwork(artwork_id)
        return self._store.get_work_note(artwork_id)

    def set_note(self, artwork_id: str, text: str, *, replacing: NoteAsRead | None = None) -> None:
        """Write the person's private note, or clear it with blank text.

        Trimmed at its ends, line breaks kept and spelled `\n`, and refused
        past `MAX_NOTE_CHARS` counted after that. Announces and records nothing:
        no wall, history line or listener may learn of it.

        `replacing` says which note the caller last read. Where another stands
        there now it is kept and `NoteChanged` raised, unless it says the same:
        a save whose answer was lost is sent again. Left out, whatever stands
        there is replaced.
        """
        self._require_artwork(artwork_id)
        note = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if len(note) > MAX_NOTE_CHARS:
            raise ServiceError(f"The note is {len(note)} characters, longer than the {MAX_NOTE_CHARS} a note may be.")
        # Read and written as one, or two pages saving at once would both find the note they read.
        with self._store.transaction():
            current = self._store.get_work_note(artwork_id)
            if replacing is not None and replacing.updated_at != (None if current is None else current.updated_at):
                if note == ("" if current is None else current.text):
                    return
                raise NoteChanged(current)
            store_write(self._store.set_work_note, artwork_id, WorkNote(text=note, updated_at=self._now()) if note else None)
        # Never the words: a log is read by others than the note's writer.
        log.info("the note on %s was %s", artwork_id, "set" if note else "cleared", extra={"event": "catalogue.note_set"})

    # -- facts a source supplies ----------------------------------------------

    def fill_work(
        self,
        artwork_id: str,
        facts: RecordFacts | None = None,
        *,
        sources: Collection[str] = (),
        qid: str | None = None,
        through: str | None = None,
        at: datetime | None = None,
    ) -> frozenset[str]:
        """Write what one source says onto the work's empty facts, and remember who was asked; the facts written.

        `sources` or `qid` says which question this settles: the museum's record at
        those addresses, or the registry's answer about that item. Neither
        settles none, which is how a source's facts are kept while the rest of its
        question is still open. `through` is the item these facts were learned
        through, which they go with if it turns out to be the wrong one. One
        transaction with the row read inside it, so a fact a person types while the
        source is being asked is not written over, and an answer about an item they
        have corrected meanwhile is not written at all.
        """
        with self._store.transaction():
            artwork = self._require_artwork(artwork_id)
            if any(item not in (None, artwork.wikidata_qid) for item in (qid, through)):
                return frozenset()
            lookup = self._store.get_fact_lookup(artwork_id)
            filled = artwork if facts is None else work_with(artwork, facts, fillable=open_facts(artwork, lookup))
            written = held_facts(filled) - held_facts(artwork)
            if written:
                store_write(self._store.update_artwork, filled)
                self._announce(WorkChange.LABEL_CHANGED, artwork_id)
            self._remember_asked(filled, lookup, sources=sources, qid=qid, learned=written if through else (), at=at)
        if written:
            log.info(
                "filled a work's empty facts from a source's record",
                extra={"event": "facts.work_filled", "artwork_id": artwork_id, "facts": sorted(written)},
            )
        return written

    def fill_artist(
        self, artist_id: str, facts: RecordFacts | None = None, *, qid: str | None = None, at: datetime | None = None
    ) -> frozenset[str]:
        """`fill_work`, for an artist's nationality and years; every work of theirs in circulation has a new label.

        `qid` is the artist's item, which answered, and the one the facts came through.
        """
        with self._store.transaction():
            artist = self._store.get_artist(artist_id)
            if artist is None:
                raise NotFound(f"No artist with id {artist_id!r} is in the Library.")
            if qid not in (None, artist.wikidata_qid):
                return frozenset()
            lookup = self._store.get_fact_lookup(artist_id)
            filled = artist if facts is None else artist_with(artist, facts, fillable=open_facts(artist, lookup))
            written = held_facts(filled) - held_facts(artist)
            if written:
                store_write(self._store.update_artist, filled)
                self._announce_labels_of(artist_id)
            self._remember_asked(filled, lookup, sources=(), qid=qid, learned=written if qid else (), at=at)
        if written:
            log.info(
                "filled an artist's empty facts from a source's record",
                extra={"event": "facts.artist_filled", "artist_id": artist_id, "facts": sorted(written)},
            )
        return written

    def take_back_item_facts(self, subject_id: str) -> None:
        """Take off a work or an artist what its item told, for its item was the wrong one; the next is asked in its place.

        Only what still reads as it was filled in: a fact someone has changed since is
        theirs. A museum's record read because the item named its page is read again
        too, by the page the next one names.
        """
        with self._store.transaction():
            lookup = self._store.get_fact_lookup(subject_id)
            if lookup is None:
                return
            artwork = self._store.get_artwork(subject_id)
            artist = self._store.get_artist(subject_id) if artwork is None else None
            if artwork is not None:
                own = frozenset(source.url for source in self._store.list_sources(subject_id) if source.is_primary)
                cleared, lookup = without_the_items_facts(artwork, replace(lookup, sources=lookup.sources & own))
                gone = held_facts(artwork) - held_facts(cleared)
                if gone:
                    store_write(self._store.update_artwork, cleared)
                    self._announce(WorkChange.LABEL_CHANGED, subject_id)
            elif artist is not None:
                without, lookup = without_the_items_facts(artist, lookup)
                gone = held_facts(artist) - held_facts(without)
                if gone:
                    store_write(self._store.update_artist, without)
                    self._announce_labels_of(subject_id)
            else:
                return
            store_write(self._store.set_fact_lookup, lookup)
        if gone:
            log.info(
                "took back the facts that came with a corrected Wikidata item",
                extra={"event": "facts.taken_back", "subject_id": subject_id, "facts": sorted(gone)},
            )

    def _announce_labels_of(self, artist_id: str) -> None:
        """Say that the label of every work of theirs in circulation reads differently."""
        theirs = self._store.list_artworks(
            WorkQuery(artist_id=artist_id, status=ArtworkStatus.ACCEPTED), limit=_EVERY_WORK, offset=0
        )
        with self.announcing_together():
            for artwork in theirs.artworks:
                self._announce(WorkChange.LABEL_CHANGED, artwork.id)

    def forget_asked(self, subject_id: str) -> FactLookup | None:
        """Let every source be asked about this work or artist again, keeping which facts it is known to have had."""
        with self._store.transaction():
            lookup = self._store.get_fact_lookup(subject_id)
            if lookup is None:
                return None
            open_again = replace(lookup, sources=frozenset(), wikidata_qid=None)
            store_write(self._store.set_fact_lookup, open_again)
        return open_again

    def _remember_asked(
        self,
        subject: Artwork | Artist,
        lookup: FactLookup | None,
        *,
        sources: Collection[str],
        qid: str | None,
        learned: Collection[str],
        at: datetime | None,
    ) -> None:
        # Read once: the record made here and the question settled on it are one moment.
        moment = self._now() if at is None else at
        known = lookup if lookup is not None else FactLookup(subject_id=subject.id, looked_at=moment)
        asked = bool(sources) or qid is not None
        now = replace(
            known,
            looked_at=moment if asked else known.looked_at,
            sources=known.sources | frozenset(sources),
            wikidata_qid=known.wikidata_qid if qid is None else qid,
            had=known.had | held_facts(subject),
            from_item={**known.from_item, **{name: getattr(subject, name) for name in learned}},
        )
        if now != lookup:
            store_write(self._store.set_fact_lookup, now)

    # -- the history ----------------------------------------------------------

    def record_event(
        self,
        kind: EventKind | str,
        *,
        work_id: str | None = None,
        run_id: str | None = None,
        wall_id: str | None = None,
        theme_id: str | None = None,
        detail: Mapping[str, object] | None = None,
        at: datetime | None = None,
    ) -> HistoryEvent:
        """Write one act into the history, at `at` or, when None, now by this service's clock.

        **Called where the act happens, by the service that performs it**, inside
        that act's transaction where it has one, so the history and the change
        it records commit together. Nothing here checks the references: a wall or
        a theme is Programming's, and the history keeps what it was told. A caller
        that stamped its own row passes that row's instant as `at`, so the act is
        one moment in the history and in the row.
        """
        event = HistoryEvent(
            id=self._mint_id(),
            kind=require_member(kind, enum=EventKind, field="kind"),
            occurred_at=self._now() if at is None else at,
            work_id=work_id,
            run_id=run_id,
            wall_id=wall_id,
            theme_id=theme_id,
            detail=None if detail is None else dict(detail),
        )
        store_write(self._store.add_event, event)
        return event

    def list_events(
        self,
        *,
        kinds: Sequence[EventKind | str] = (),
        wall_id: str | None = None,
        work_id: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> EventPage:
        """What happened, newest first: every kind named (all of them when none is), on one wall and of one work if named.

        A wall's history is every event naming it, which today is what was hung
        there and what was kept off it from there. The wall is not checked: an
        id no wall carries has no history, which is an answer rather than a
        fault, and the Library cannot see Programming's walls to say otherwise.

        A work's history is every event naming it: its acceptance from a Get,
        its archive and restore, and what kept it off walls. Not checked
        either, for the history's own reason: it outlives what it names, so a
        work since deleted still has the history it had.
        """
        resolved = tuple(dict.fromkeys(require_member(kind, enum=EventKind, field="kind") for kind in kinds))
        resolved_limit = DEFAULT_LIST_LIMIT if limit is None else limit
        if not 1 <= resolved_limit <= MAX_LIST_LIMIT:
            raise ServiceError(f"limit must be between 1 and {MAX_LIST_LIMIT}, got {resolved_limit}.")
        if offset < 0:
            raise ServiceError(f"offset cannot be negative, got {offset}.")
        return self._store.list_events(kinds=resolved, wall_id=wall_id, work_id=work_id, limit=resolved_limit, offset=offset)

    def get_that_brought(self, artwork_id: str) -> HistoryEvent | None:
        """The acceptance that made this work one of the Library's, naming the Get it came from; None when none is recorded.

        Read from the history (`EventKind.ACCEPTED`, whose `run_id` is the
        Get's), so it is known for every work accepted since the history
        arrived and for none before it, and for no work that came some other
        way (added by hand, or seeded). The newest, should one ever be
        recorded twice.
        """
        page = self._store.list_events(kinds=(EventKind.ACCEPTED,), work_id=artwork_id, limit=1, offset=0)
        return page.events[0] if page.events else None

    # -- what a work is -------------------------------------------------------

    def facets_for(self, artwork_id: str) -> Sequence[WorkFacet]:
        """Everything this work is said to be, grouped by kind.

        Its `artist` facet among them where it has an artist: derived from the
        catalogue's record of who made it, never stored (`data-model.md` §
        WorkFacet), so a reassignment moves it with no facet written.
        """
        self._require_artwork(artwork_id)
        return self._store.list_facets(artwork_id)

    def record_facet(
        self,
        *,
        artwork_id: str,
        kind: VocabularyKind | str,
        value: str,
        derivation: FacetDerivation | str,
        source_note: str | None = None,
        value_qid: str | None = None,
    ) -> WorkFacet:
        """Say that a work is one more thing, and where that claim came from.

        `derivation` has no default, deliberately. `sourced` and `inferred` carry
        different authority — one is what a holding institution published, the
        other is what a model decided — and a default would let the caller that
        forgot claim the stronger of the two on every row it wrote. That is the
        same reason `Source.rights_status` has none.

        **Recording a facet a work already has is a no-op, not a refusal.** The
        row is a statement that the work *is* Baroque, and asserting it twice is
        the same statement; a caller re-running an inference pass would otherwise
        have to check first, and the check would be this method. What it does not
        do is overwrite the stored derivation — the first recording of a claim is
        the one whose provenance survives, and a later pass that could silently
        relabel a museum's own value as inferred is the failure the column exists
        to prevent.

        **An `artist` facet is refused**: a work's artist facet is derived from
        its artist at every read and never written (`data-model.md` § WorkFacet).
        """
        self._require_artwork(artwork_id)
        with self._saying_what_it_is_changed(artwork_id):
            return self._record_facet(
                artwork_id=artwork_id,
                kind=kind,
                value=value,
                derivation=derivation,
                source_note=source_note,
                value_qid=value_qid,
                at=self._now(),
            )

    @contextmanager
    def _saying_what_it_is_changed(self, artwork_id: str) -> Iterator[None]:
        """One transaction, announced as `FACTS_CHANGED` if the work's movements or subjects differ after it.

        Compared rather than announced with each write, because a sweep withdraws
        and writes again what it wrote last week, and a palette is written here too.
        """
        with self._store.transaction():
            before = self._known_as(artwork_id)
            yield
            if self._known_as(artwork_id) != before:
                self._announce(WorkChange.FACTS_CHANGED, artwork_id)

    def _known_as(self, artwork_id: str) -> frozenset[tuple[VocabularyKind, str]]:
        kinds = [VocabularyKind.MOVEMENT, VocabularyKind.SUBJECT]
        return frozenset(self._store.facet_values_of([artwork_id], kinds).get(artwork_id, ()))

    def _record_facet(
        self,
        *,
        artwork_id: str,
        kind: VocabularyKind | str,
        value: str,
        derivation: FacetDerivation | str,
        source_note: str | None,
        value_qid: str | None,
        at: datetime,
    ) -> WorkFacet:
        """`record_facet` for a work already checked, stamped with the act's instant."""
        resolved_kind = require_member(kind, enum=VocabularyKind, field="kind")
        if resolved_kind is VocabularyKind.ARTIST:
            # Derived from `artworks.artist_id` at every read. A row would be a
            # second copy of who made the work, and would stand beside the
            # derived one as a second claim of the same thing.
            raise ServiceError(ARTIST_FACET_REFUSAL)
        resolved_derivation = require_member(derivation, enum=FacetDerivation, field="derivation")
        resolved_value = require_text(value, field="value")
        # Compared case-insensitively, because `work_facets.value` is COLLATE
        # NOCASE and this check has to agree with the index behind it. An exact
        # comparison here would send "baroque" to a store that already holds
        # "Baroque", turning the documented no-op into a refusal for the same
        # call in different capitals — and inference, the path that will write
        # these, is the documented source of inconsistent casing.
        held = next(
            (
                facet
                for facet in self._store.list_facet_rows(artwork_id)
                if facet.kind is resolved_kind and facet.value.casefold() == resolved_value.casefold()
            ),
            None,
        )
        if held is not None:
            return held
        facet = WorkFacet(
            id=self._mint_id(),
            artwork_id=artwork_id,
            kind=resolved_kind,
            value=resolved_value,
            derivation=resolved_derivation,
            created_at=at,
            source_note=source_note,
            value_qid=value_qid,
        )
        store_write(self._store.add_facet, facet)
        return facet

    def replace_sourced_facets(self, artwork_id: str, *, source_note: str, claims: Sequence[FacetClaim]) -> FacetReplacement:
        """Make `claims` the work's whole set of `sourced` facets from this one source, in one transaction.

        **Only rows that are `sourced` and carry exactly this `source_note` are
        withdrawn**: they are the source's own earlier answer, which the new one
        supersedes. An `inferred` row is never touched, and neither is a row
        another source published. A claim the work already carries under any
        derivation (compared ignoring case, as the column compares) is left as it
        stands, which is `record_facet`'s rule: the first recording of a claim
        keeps its provenance, so an inferred value is not relabelled as sourced.
        """
        return self._replace_facets(artwork_id, source_note=source_note, derivation=FacetDerivation.SOURCED, claims=claims)

    def replace_inferred_facets(self, artwork_id: str, *, source_note: str, claims: Sequence[FacetClaim]) -> FacetReplacement:
        """Make `claims` the work's whole set of `inferred` facets from this one rule or model, in one transaction.

        `replace_sourced_facets`' rule, mirrored: only rows that are `inferred`
        and carry exactly this `source_note` are withdrawn, so a museum's row, a
        curator's own and another rule's are left alone, and a claim the work
        already carries under any derivation keeps the provenance it has.
        """
        return self._replace_facets(artwork_id, source_note=source_note, derivation=FacetDerivation.INFERRED, claims=claims)

    def _replace_facets(
        self, artwork_id: str, *, source_note: str, derivation: FacetDerivation, claims: Sequence[FacetClaim]
    ) -> FacetReplacement:
        self._require_artwork(artwork_id)
        # One replacement is one act: every claim it writes carries one instant.
        at = self._now()
        with self._saying_what_it_is_changed(artwork_id):
            withdrawn = [facet for facet in self._store.list_facet_rows(artwork_id) if _from(facet, source_note, derivation)]
            for facet in withdrawn:
                store_write(self._store.remove_facet, facet.id)
            for claim in claims:
                self._record_facet(
                    artwork_id=artwork_id,
                    kind=claim.kind,
                    value=claim.value,
                    derivation=derivation,
                    source_note=source_note,
                    value_qid=claim.value_qid,
                    at=at,
                )
            written = sum(1 for facet in self._store.list_facet_rows(artwork_id) if _from(facet, source_note, derivation))
        return FacetReplacement(withdrawn=len(withdrawn), written=written)

    def remove_facet(self, artwork_id: str, *, facet_id: str) -> None:
        """Withdraw a claim about a work.

        Takes the work as well as the facet so a caller cannot delete a row off
        another work by holding an id — the same reason `record_original` checks
        that a source belongs to the work it is being recorded against. The
        derived `artist` facet is refused by name: it is no row, and only
        changing the work's artist changes it.
        """
        self._require_artwork(artwork_id)
        held = next((facet for facet in self._store.list_facet_rows(artwork_id) if facet.id == facet_id), None)
        if held is None and any(
            facet.id == facet_id and facet.kind is VocabularyKind.ARTIST for facet in self._store.list_facets(artwork_id)
        ):
            raise ServiceError(ARTIST_FACET_REFUSAL)
        if held is None:
            raise NotFound(f"Artwork {artwork_id!r} has no facet with id {facet_id!r}.")
        with self._saying_what_it_is_changed(artwork_id):
            store_write(self._store.remove_facet, facet_id)

    # -- writes: sources ------------------------------------------------------

    def add_source(
        self,
        *,
        artwork_id: str,
        url: str,
        provider: str,
        source_class: SourceClass,
        acquisition_method: AcquisitionMethod,
        rights_status: RightsStatus,
        is_primary: bool = False,
        confidence: float | None = None,
        selection_rationale: str | None = None,
    ) -> Source:
        """Record a place this work can be obtained from.

        `rights_status` has no default on purpose. "We did not check" and "we
        checked and could not tell" are different facts, and only the second is
        honest as `unknown` — so the value is always recorded and the caller is
        always the one who decided it.
        """
        self._require_artwork(artwork_id)
        source = Source(
            id=self._mint_id(),
            artwork_id=artwork_id,
            url=require_text(url, field="url"),
            provider=require_text(provider, field="provider"),
            source_class=require_member(source_class, enum=SourceClass, field="source_class"),
            acquisition_method=require_member(acquisition_method, enum=AcquisitionMethod, field="acquisition_method"),
            rights_status=require_member(rights_status, enum=RightsStatus, field="rights_status"),
            is_primary=is_primary,
            confidence=confidence,
            selection_rationale=selection_rationale,
        )
        with self._store.transaction():
            if is_primary:
                self._demote_primary_sources(artwork_id)
            store_write(self._store.add_source, source)
        return source

    def set_primary_source(self, source_id: str) -> Source:
        """Name the source that produced the held original.

        Which source that is is a single fact about the work, so promoting one
        demotes the rest in the same breath.
        """
        source = self._store.get_source(source_id)
        if source is None:
            raise NotFound(f"No source with id {source_id!r} is in the Library.")
        promoted = replace(source, is_primary=True)
        with self._store.transaction():
            self._demote_primary_sources(source.artwork_id)
            store_write(self._store.update_source, promoted)
        return promoted

    def record_fetch(
        self, source_id: str, *, status: FetchStatus, outcome: FetchOutcome | None = None, at: datetime | None = None
    ) -> Source:
        """Record how the last fetch from this source went.

        `partial_tiles` is a normal dezoomify outcome rather than an error: a
        tile server dropping a few tiles still yields a usable master image.
        `outcome` is what the fetch said, finer than `status`, and must be one
        whose coarse status is `status`; `None` records none, and clears the
        outcome of an earlier fetch, which says nothing about this one.
        """
        source = self._store.get_source(source_id)
        if source is None:
            raise NotFound(f"No source with id {source_id!r} is in the Library.")
        status = require_member(status, enum=FetchStatus, field="status")
        if outcome is not None and FetchOutcome(outcome).fetch_status is not status:
            raise ValueError(f"A fetch whose outcome is {outcome} has status {FetchOutcome(outcome).fetch_status}, not {status}.")
        updated = replace(
            source,
            last_fetch_status=status,
            last_fetched_at=at if at is not None else self._now(),
            last_fetch_outcome=None if outcome is None else FetchOutcome(outcome),
        )
        store_write(self._store.update_source, updated)
        return updated

    # -- writes: originals and renditions -------------------------------------

    def record_original(
        self,
        *,
        artwork_id: str,
        source_id: str,
        path: str,
        width: int,
        height: int,
        byte_size: int,
        content_hash: str,
        fetch_status: FetchStatus | None,
        keep_replaced: bool = False,
    ) -> Original:
        """Record the master image acquired for this work, replacing any held before.

        Re-acquiring is an edit rather than a mistake — a source is re-fetched
        when it is reorganised or when the first attempt came back partial — so
        this replaces rather than refusing. Renditions made from the previous
        image read as stale immediately afterwards, because they carry the hash
        they were made from.

        **Whether the replacement is an improvement is not decided here.** This
        records what the caller proved; refusing a partial result that would
        overwrite a complete master is the acquisition service's judgement, made
        before any bytes are promoted, because the file on disk and the row have
        to be refused together or the two disagree.

        `fetch_status` has no default, and `None` is a real value rather than an
        omission. It says how the bytes being recorded came back; a default would
        claim `ok` on behalf of every caller that forgot, which is the reading that
        loses images. `None` is what the seed passes, honestly — it ingests files
        the 2024 pipeline left on disk, which this product never fetched and whose
        completeness nothing recorded. Readers treat unrecorded as complete, so the
        seeded corpus is protected without anything having to assert a fact about
        it that nobody checked.

        `keep_replaced` keeps the image replaced, so it can be gone back to
        (`exchange_original`), in place of the one kept until now. `path` is then
        a file of its own, never the held image's: the rows change hands in one
        transaction, and no crash leaves one naming the other's bytes. Files are
        the caller's: the one kept until now is no row's any more, and it is the
        caller, who owns the disk, that removes it.
        """
        self._require_artwork(artwork_id)
        source = self._store.get_source(source_id)
        if source is None:
            raise NotFound(f"No source with id {source_id!r} is in the Library.")
        if source.artwork_id != artwork_id:
            raise ServiceError(f"Source {source_id!r} belongs to a different artwork than {artwork_id!r}.")
        if byte_size <= 0:
            # The 2024 pipeline's known download failure: a file that exists,
            # holds nothing, and is indistinguishable from a good one by name.
            raise ServiceError(f"An original cannot be {byte_size} bytes; a zero-length file is a failed download.")
        if width <= 0 or height <= 0:
            raise ServiceError(f"An original must have a positive width and height, got {width}x{height}.")
        if fetch_status is FetchStatus.FAILED:
            # There are no bytes to record for a failed fetch, so a row claiming
            # one is a contradiction rather than an unusual case. Refused here
            # because the value would otherwise be read later as "held quality:
            # failed", against which every subsequent result looks like an
            # improvement — the reading constraint 16 exists to prevent.
            raise ServiceError("An original cannot record a failed fetch; a failed fetch produces no image to hold.")

        with self._store.transaction():
            held = self._store.get_original(artwork_id)
            original = Original(
                id=held.id if held is not None else self._mint_id(),
                artwork_id=artwork_id,
                source_id=source_id,
                relative_path=relative_path(path, field="path"),
                width=width,
                height=height,
                byte_size=byte_size,
                content_hash=require_text(content_hash, field="content_hash"),
                fetch_status=(
                    None if fetch_status is None else require_member(fetch_status, enum=FetchStatus, field="fetch_status")
                ),
            )
            if held is None:
                store_write(self._store.add_original, original)
            else:
                if keep_replaced:
                    if held.relative_path == original.relative_path:
                        raise ServiceError("An image kept beside the one that replaces it needs a file of its own.")
                    store_write(self._store.set_replaced_original, _replaced_by(held, at=self._now()))
                store_write(self._store.update_original, original)
        self._announce(WorkChange.IMAGE_CHANGED, artwork_id)
        return original

    def exchange_original(self, artwork_id: str) -> Original:
        """Hold again the image this work held before the one it holds now, keeping that one in its place.

        Going back is itself undone by going back again: the two change hands,
        rows only, and no file is touched. The source of the image held becomes
        the primary one, as it does when an image is acquired. Whether the file
        is there is the caller's to check, who can see the disk.
        """
        self._require_artwork(artwork_id)
        with self._store.transaction():
            held = self._store.get_original(artwork_id)
            before = self._store.get_replaced_original(artwork_id)
            if held is None or before is None:
                raise ServiceError("This work has no earlier picture to go back to.")
            original = Original(
                id=held.id,
                artwork_id=artwork_id,
                source_id=before.source_id,
                relative_path=before.relative_path,
                width=before.width,
                height=before.height,
                byte_size=before.byte_size,
                content_hash=before.content_hash,
                fetch_status=before.fetch_status,
            )
            store_write(self._store.set_replaced_original, _replaced_by(held, at=self._now()))
            store_write(self._store.update_original, original)
            self.set_primary_source(before.source_id)
        self._announce(WorkChange.IMAGE_CHANGED, artwork_id)
        return original

    def record_rendition(
        self,
        *,
        artwork_id: str,
        kind: RenditionKind,
        target_width: int,
        target_height: int,
        path: str,
        layout: str | None = None,
    ) -> Rendition:
        """Record a derived output, stamped with the image it was made from.

        The parent's hash is read here rather than accepted from the caller, so a
        rendition is born current and can only ever become stale by the original
        changing under it. A caller-supplied hash would let a rendition claim a
        parent it was not made from, which is the one thing this column exists to
        make impossible.
        """
        self._require_artwork(artwork_id)
        if target_width <= 0 or target_height <= 0:
            raise ServiceError(f"A rendition must have a positive target size, got {target_width}x{target_height}.")
        with self._store.transaction():
            original = self._store.get_original(artwork_id)
            if original is None:
                raise ServiceError(f"Artwork {artwork_id!r} has no acquired original to render from.")
            resolved_kind = require_member(kind, enum=RenditionKind, field="kind")
            existing = next(
                (
                    candidate
                    for candidate in self._store.list_renditions(artwork_id)
                    if candidate.kind is resolved_kind
                    and candidate.target_width == target_width
                    and candidate.target_height == target_height
                ),
                None,
            )
            rendition = Rendition(
                id=existing.id if existing is not None else self._mint_id(),
                artwork_id=artwork_id,
                kind=resolved_kind,
                target_width=target_width,
                target_height=target_height,
                relative_path=relative_path(path, field="path"),
                source_content_hash=original.content_hash,
                generated_at=self._now(),
                layout=layout,
            )
            # Hashed here from the file, never accepted from the caller, for the
            # reason the parent's hash is: the hash is what a Player checks the
            # bytes against, and a caller-supplied one could name other bytes.
            content = self._content_of(rendition.relative_path)
            if content is not None:
                rendition = replace(rendition, content_sha256=content[0], byte_size=content[1])
            if existing is None:
                store_write(self._store.add_rendition, rendition)
            else:
                store_write(self._store.update_rendition, rendition)
        self._announce(WorkChange.IMAGE_CHANGED, artwork_id)
        return rendition

    # -- media: renders served by the hash of their bytes -------------------------

    def with_content(self, rendition: Rendition) -> Rendition:
        """This rendition with its content hash, hashing and recording it if it has none.

        Renders recorded before the hash was are hashed the first time they are
        needed rather than all at once at startup: most are never served, and a
        startup pass would read every render on the card to answer a question
        nobody asked. A render whose file cannot be read is returned unhashed,
        and the caller treats it as having no media.
        """
        if rendition.content_sha256 is not None:
            return rendition
        content = self._content_of(rendition.relative_path)
        if content is None:
            return rendition
        hashed = replace(rendition, content_sha256=content[0], byte_size=content[1])
        store_write(self._store.update_rendition, hashed)
        return hashed

    def pixel_size(self, rendition: Rendition) -> tuple[int, int] | None:
        """The width and height of a rendition's file, read from its header, or None if it cannot be read.

        Only the header is decoded, so this costs a few kilobytes of the file, not
        the megabytes of the picture. A master's recorded target is its cap, so
        this is the only place its real size is known.
        """
        if self._art_root is None:
            return None
        if rendition.content_sha256 in self._sizes:
            # A stat, not a decode: a file gone since must still read as no size,
            # because nothing could serve those bytes any more.
            if not (self._art_root / rendition.relative_path).is_file():
                return None
            return self._sizes[rendition.content_sha256]
        try:
            with Image.open(self._art_root / rendition.relative_path) as image:
                size = image.size
        except FileNotFoundError:
            return None
        except (OSError, UnidentifiedImageError) as exc:
            log.warning("Could not read the size of %s: %s", rendition.relative_path, exc)
            return None
        if rendition.content_sha256 is not None:
            self._sizes[rendition.content_sha256] = size
        return size

    def read_media(self, content_sha256: str) -> tuple[Rendition, bytes] | None:
        """The bytes of the render with this hash, or None if none is held.

        **The bytes are hashed again before they are returned**, and bytes that
        no longer match are refused as not held. A re-render overwrites its file
        at the same path before its row records the new hash, and "a hash never
        serves different bytes" has to hold through that window too. What bounds
        the cost is the presentation master: a JPEG at quality 95 whose long edge
        is at most 7,680 px (`quality.py`, `acquisition/master.py`), so tens of
        megabytes read and hashed at the most, a bound from those settings rather
        than a measured size. A Player fetches each render once.
        """
        if self._art_root is None:
            return None
        for rendition in self._store.find_renditions_by_content(content_sha256):
            try:
                data = (self._art_root / rendition.relative_path).read_bytes()
            except OSError as exc:
                # Any read failure is "not held" to the Player, which skips the
                # work, rather than a 500 it would treat as the server being down.
                log.warning("Could not read the render at %s to serve it: %s", rendition.relative_path, exc)
                continue
            if hashlib.sha256(data).hexdigest() == content_sha256:
                return rendition, data
            log.warning(
                "The render at %s no longer hashes to %s; it was rewritten since it was recorded, so it is not served.",
                rendition.relative_path,
                content_sha256,
            )
        return None

    def _content_of(self, path: str) -> tuple[str, int] | None:
        """The SHA-256 and size of a render's file, or None if there is no file to read."""
        if self._art_root is None:
            return None
        digest = hashlib.sha256()
        size = 0
        try:
            with (self._art_root / path).open("rb") as stream:
                while chunk := stream.read(1 << 20):
                    digest.update(chunk)
                    size += len(chunk)
        except FileNotFoundError:
            return None
        except OSError as exc:
            # A permission or directory fault is logged, not raised: recording a
            # render must not fail because its file cannot be hashed yet, and the
            # hash is filled in the next time the render is needed.
            log.warning("Could not read the render at %s to hash it: %s", path, exc)
            return None
        return digest.hexdigest(), size

    # -- writes: the mat ------------------------------------------------------

    def record_mat_color(
        self,
        *,
        artwork_id: str,
        hex_rgb: str,
        method: MatMethod,
        lab_l: float | None = None,
        lab_a: float | None = None,
        lab_b: float | None = None,
        reason: str | None = None,
        model_id: str | None = None,
    ) -> MatColor:
        """Choose a mat colour, superseding rather than overwriting the last one.

        `method` is recorded because the fallback is otherwise invisible: the
        2024 pipeline silently substituted a darkened dominant colour whenever
        the vision model failed, so a hand-quality choice and a mechanical one
        looked identical in the data.

        **Re-choosing what is already in force is a no-op, not a new row.** The
        history exists so that "the new model picked a worse colour" is
        answerable and reversible, and a row recording that nothing changed
        answers nothing while making every real change harder to find. Anything
        that runs repeatedly — a re-seed, a re-render — would otherwise grow the
        history by a row per work per run. `method` is part of what "the same
        choice" means: the same hex arrived at by a vision model rather than by
        hand is a different fact about the colour, and worth keeping.

        **A colour darker than `MAT_LIGHTNESS_FLOOR` is refused here, whoever
        offers it** (owner, 2026-10-03): beside the screen's black it reads as the
        panel failing. Checked once, at the one write every mat goes through, so
        no new caller can forget it: the engine never answers below it, a person's
        colour is refused by name, and the seed skips a 2024 colour below it.
        """
        self._require_artwork(artwork_id)
        resolved_hex = self._require_hex(hex_rgb)
        lightness = rgb_to_lab(parse_hex(resolved_hex)).l
        if lightness < MAT_LIGHTNESS_FLOOR:
            raise ServiceError(
                f"{resolved_hex} is L* {lightness:.1f}, darker than the mat floor of L* {MAT_LIGHTNESS_FLOOR:g}: "
                "inside the screen's black, a mat that dark looks like the panel failing to show black. "
                "Choose a lighter colour."
            )
        resolved_method = require_member(method, enum=MatMethod, field="method")
        current = self.current_mat_color(artwork_id)
        if current is not None and current.hex_rgb == resolved_hex and current.method is resolved_method:
            return current
        mat_color = MatColor(
            id=self._mint_id(),
            artwork_id=artwork_id,
            hex_rgb=resolved_hex,
            method=resolved_method,
            chosen_at=self._now(),
            is_current=True,
            lab_l=lab_l,
            lab_a=lab_a,
            lab_b=lab_b,
            reason=reason,
            model_id=model_id,
        )
        with self._store.transaction():
            for previous in self._store.list_mat_colors(artwork_id):
                if previous.is_current:
                    superseded = replace(previous, is_current=False)
                    store_write(self._store.update_mat_color, superseded)
            store_write(self._store.add_mat_color, mat_color)
        self._announce(WorkChange.MAT_CHANGED, artwork_id)
        return mat_color

    # -- internals ------------------------------------------------------------

    def _demote_primary_sources(self, artwork_id: str) -> None:
        """Clear whichever source currently claims to have produced the original."""
        for other in self._store.list_sources(artwork_id):
            if other.is_primary:
                demoted = replace(other, is_primary=False)
                store_write(self._store.update_source, demoted)

    def _require_artwork(self, artwork_id: str) -> Artwork:
        artwork = self._store.get_artwork(artwork_id)
        if artwork is None:
            raise NotFound(f"No artwork with id {artwork_id!r} is in the Library.")
        return artwork

    def _resolve_artist(self, artist_id: str | None, seen: dict[str, Artist | None]) -> Artist | None:
        if artist_id is None:
            return None
        if artist_id not in seen:
            seen[artist_id] = self._store.get_artist(artist_id)
        return seen[artist_id]

    @staticmethod
    def _parse_terms(q: str | None) -> Sequence[str]:
        """Split a search box into the words that must all appear.

        Whitespace is the only separator, and nothing here is clever about
        quoting or operators: a curator typing `blue harbour` means both words,
        and a query language on a household collection is a thing to learn rather
        than a thing to use.
        """
        if q is None:
            return ()
        terms = q.split()
        if len(terms) > MAX_SEARCH_TERMS:
            raise ServiceError(f"A search takes at most {MAX_SEARCH_TERMS} words, got {len(terms)}.")
        return tuple(terms)

    @staticmethod
    def _parse_facets(facets: Mapping[str, Sequence[str]] | None) -> Mapping[VocabularyKind, Sequence[str]]:
        """Resolve the chosen facet kinds, refusing one this vocabulary does not have.

        A kind is refused rather than ignored: silently dropping an unknown filter
        returns a *wider* result than the caller asked for, which reads as the
        filter having been applied and found this many works.
        """
        if not facets:
            return {}
        parsed: dict[VocabularyKind, Sequence[str]] = {}
        for name, values in facets.items():
            try:
                kind = VocabularyKind(name)
            except ValueError as exc:
                valid = ", ".join(member.value for member in VocabularyKind)
                raise ServiceError(f"Unknown facet {name!r}. Valid facets are: {valid}.") from exc
            chosen = tuple(value for value in values if value.strip())
            if chosen:
                parsed[kind] = chosen
        return parsed

    @staticmethod
    def _parse_status(status: str | None) -> ArtworkStatus | None:
        if status is None:
            return None
        try:
            return ArtworkStatus(status)
        except ValueError as exc:
            valid = ", ".join(sorted(member.value for member in ArtworkStatus))
            raise ServiceError(f"Unknown status {status!r}. Valid values are: {valid}.") from exc

    @staticmethod
    def _require_hex(value: str) -> str:
        text = value.strip().lower()
        if (
            len(text) != len("#rrggbb")
            or not text.startswith("#")
            or any(character not in "0123456789abcdef" for character in text[1:])
        ):
            raise ServiceError(f"A mat colour must be a hex triplet like '#27285b', got {value!r}.")
        return text

"""Which registry item each held work and artist is: matched once, corrected by hand.

The owner's ruling 7, and the rules are `data-model.md` § Artwork, Registry
identity, measured into shape by `wikidata-findings.md`:

- **A work is matched only through a museum identifier** its sources carry, and
  only when every identifier it carries names the same one item.
- **An artist is the one creator of their matched works**, or failing that the
  one person a name search finds whose birth and death years agree with the
  library's. A name alone is never enough: a search for *Moche*, a culture, finds
  exactly one painter born in 1633.
- **The matcher fills only what nobody has set.** A curator's QID, and a curator's
  "there is none", both stand, so a correction survives every later pass and a
  second pass over an unchanged catalogue writes nothing.

A wrong QID marks the wrong work *Held* on an artist's page and is worse than
none, so every rule above leans towards storing nothing.

**The server runs the matcher**, on the topic sweep's thread before each topic
pass (`topic_sweep.py`), so an artist an acceptance mints is linked without
anyone running a command, and the pass that follows gives their works their
movements. It asks only about what changed: a `MatchMemory` remembers what each
unmatched work and artist was last asked with, and asks again only when that
has changed or the sweep's interval has passed. `python -m arrt.identify` runs
the same matching with no memory, for the full report of what stayed open.

**What is written is read again first, under the store's lock.** The registry is
asked with the store unlocked, so a curator may set a QID, or a source may be
added, while it answers. A record whose identity is no longer open, or whose
inputs are no longer what was asked with, is left for the next pass, and the
write is made to the record as it now stands, so nothing else it says is undone.
"""

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Final

from arrt.library.registry import QID, ItemId, MuseumIdentifier, Registry, RegistryPerson, RegistryUnavailable
from arrt.library.registry.identifiers import IdentifierScheme, museum_identifier
from arrt.persistence.catalogue import CatalogueStore, WorkQuery
from arrt.persistence.records import Artist, Artwork, IdentitySetBy
from arrt.services.errors import NotFound, ServiceError
from arrt.services.store import store_write

log = logging.getLogger(__name__)


#: How far a registry's year may sit from the library's and still agree. One,
#: because a death recorded in early January by one source is the previous year
#: in another's reckoning, and life dates are what tell two namesakes apart.
YEAR_TOLERANCE: Final[int] = 1

#: Works read per page while walking the catalogue.
_PAGE: Final[int] = 500


@dataclass(frozen=True, slots=True)
class IdentityReport:
    """What one matching pass found, worst news first when it is printed."""

    works_matched: int = 0
    #: Titles whose identifiers named more than one item.
    works_ambiguous: Sequence[str] = field(default_factory=tuple)
    #: Works whose identifiers the registry does not know.
    works_unknown: int = 0
    #: Works whose sources carry no identifier this knows, so nothing was asked.
    works_without_identifier: int = 0
    artists_matched: int = 0
    #: Names with more than one candidate left after every rule.
    artists_ambiguous: Sequence[str] = field(default_factory=tuple)
    #: Names the library holds no birth or death year for and no matched work
    #: pins, so a name search could not be trusted.
    artists_undated: Sequence[str] = field(default_factory=tuple)
    #: Names nothing in the registry matched.
    artists_unknown: Sequence[str] = field(default_factory=tuple)
    #: Unmatched works and artists not asked about again: asked earlier in this
    #: process with what they would be asked with now, within the interval
    #: (`MatchMemory`). Always 0 for a pass with no memory.
    works_unchanged: int = 0
    artists_unchanged: int = 0


#: What a work is asked about the registry with: its sources' museum identifiers.
type WorkAsk = frozenset[tuple[IdentifierScheme, str]]
#: What an artist is asked with: name, birth and death years, and their works' QIDs.
type ArtistAsk = tuple[str, int | None, int | None, frozenset[str]]


@dataclass(frozen=True, slots=True)
class _Asked[T]:
    asked_with: T
    at: float


class _Ledger[T]:
    """One kind of record's last questions, by record id."""

    def __init__(self) -> None:
        self._asked: dict[str, _Asked[T]] = {}

    def due(self, asking: Mapping[str, T], *, now: float, interval: float) -> dict[str, T]:
        """The records of `asking` never asked, asked with something else, or asked an interval ago or more."""
        return {
            record_id: asked_with
            for record_id, asked_with in asking.items()
            if (last := self._asked.get(record_id)) is None or last.asked_with != asked_with or now - last.at >= interval
        }

    def remember(self, asked: Mapping[str, T], *, still_open: Collection[str], now: float) -> None:
        """Note what was asked, forgetting records no longer open, so the memory is bounded by the catalogue."""
        for gone in self._asked.keys() - set(still_open):
            del self._asked[gone]
        self._asked.update({record_id: _Asked(asked_with, now) for record_id, asked_with in asked.items()})


class MatchMemory:
    """What this process last asked the registry about each unmatched work and artist, and when.

    The server matches before every topic pass, and a pass runs on every
    acceptance. Without this, an artist left ambiguous would cost a name search
    on each one. A record is asked again when what it would be asked with has
    changed (a work's museum identifiers; an artist's name, years, or the QIDs
    of their works) or `interval_seconds` has passed since. Nothing persists it:
    a restart asks about every open record once, and a record a pass did not get
    an answer for, because the registry failed or the pass was stopped first, is
    not remembered, so the next pass asks again.
    """

    def __init__(self, *, interval_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.interval = interval_seconds
        self.clock = clock
        self.works: _Ledger[WorkAsk] = _Ledger()
        self.artists: _Ledger[ArtistAsk] = _Ledger()


class IdentityService:
    """Match the catalogue to a registry, and let the curator say otherwise."""

    def __init__(
        self,
        store: CatalogueStore,
        registry: Registry | None,
        *,
        on_changed: Callable[[], None] = lambda: None,
        on_corrected: Callable[[str], None] = lambda _subject_id: None,
    ) -> None:
        self._store = store
        self._registry = registry
        #: Called after any QID is set, cleared or matched: what a work's topics
        #: come from has changed, and the topic sweep asks again.
        self._on_changed = on_changed
        #: Called with the work's or artist's id when a person gives it another item,
        #: inside the transaction that writes it: what the last one said goes with it.
        self._on_corrected = on_corrected

    # -- by hand --------------------------------------------------------------

    # Every rule here binds both surfaces: the browser's control shows the item
    # before offering to store it and checks only that what was typed is an item
    # id, so a click and an agent's `art_catalogue` action get the same
    # refusals, from here.

    def set_work_identity(self, artwork_id: str, qid: str | None) -> Artwork:
        """Set or clear a work's QID as the curator. Clearing records "there is none", which the matcher respects.

        A QID must name an item the registry has, when one is configured. Two
        works may share one: a duplicate the Artist page shows as *Held ×2*. What the
        label was told by another item goes with that item (`on_corrected`).
        """
        self._require_work(artwork_id)
        checked = self._existing(_require_qid(qid))
        # Read again under the store's lock: a label filled while the registry was
        # being asked above is not written over with what it read before.
        with self._store.transaction():
            current = self._require_work(artwork_id)
            store_write(
                self._store.update_artwork,
                replace(current, wikidata_qid=checked, wikidata_qid_set_by=IdentitySetBy.CURATOR),
            )
            if checked != current.wikidata_qid:
                self._on_corrected(artwork_id)
            updated = self._require_work(artwork_id)
        self._on_changed()
        return updated

    def _require_work(self, artwork_id: str) -> Artwork:
        artwork = self._store.get_artwork(artwork_id)
        if artwork is None:
            raise NotFound(f"No artwork with id {artwork_id!r} is in the Library.")
        return artwork

    def set_artist_identity(self, artist_id: str, qid: str | None) -> Artist:
        """Set or clear an artist's QID as the curator. Clearing records "there is none", which the matcher respects.

        A QID must name an item the registry has, when one is configured, and no
        other artist in the catalogue may carry it: two artists with one item
        would collapse into one on every page that finds an artist by QID.
        """
        artist = self._store.get_artist(artist_id)
        if artist is None:
            raise NotFound(f"No artist with id {artist_id!r} is in the Library.")
        wanted = _require_qid(qid)
        # Refused before the registry is asked, so a clash costs no network call.
        self._refuse_if_held(wanted, artist_id)
        checked = self._existing(wanted)
        # Asked again under the store's lock, and written under it: the matcher
        # writes artists from the sweep's thread, and while the registry was
        # being asked above it may have given this item to another artist.
        with self._store.transaction():
            self._refuse_if_held(checked, artist_id)
            current = self._store.get_artist(artist_id)
            if current is None:
                raise NotFound(f"No artist with id {artist_id!r} is in the Library.")
            updated = replace(current, wikidata_qid=checked, wikidata_qid_set_by=IdentitySetBy.CURATOR)
            store_write(self._store.update_artist, updated)
            if checked != current.wikidata_qid:
                self._on_corrected(artist_id)
                updated = self._store.get_artist(artist_id) or updated
        self._on_changed()
        return updated

    def _refuse_if_held(self, qid: str | None, artist_id: str) -> None:
        """Refuse an item another catalogue artist already carries."""
        if qid is None:
            return
        other = next((a for a in self._store.list_artists() if a.wikidata_qid == qid and a.id != artist_id), None)
        if other is not None:
            raise ServiceError(f"{other.name} already has {qid}. Correct that artist first, or merge the two.")

    def _existing(self, qid: str | None) -> str | None:
        """`qid`, once the registry has said it names something; unchecked when no registry is configured.

        With no registry the curator's word stands: there is nothing to check it
        against, and refusing would leave no way to record a known identity. A
        registry that cannot be asked is a refusal, not a pass, because an
        unchecked id is how a typo becomes an identity.
        """
        if qid is None or self._registry is None:
            return qid
        try:
            label = self._registry.label_of(qid)
        except RegistryUnavailable as exc:
            raise ServiceError(f"Wikidata could not be asked, so {qid} could not be checked. Try again.") from exc
        if label is None:
            raise ServiceError(f"Wikidata has no item {qid}.")
        return qid

    # -- by the matcher -------------------------------------------------------

    def match(self, *, memory: MatchMemory | None = None, stopping: Callable[[], bool] | None = None) -> IdentityReport:
        """Fill every identity nobody has set that the registry answers unambiguously.

        With `memory`, an unmatched record is asked about only when it is due
        (`MatchMemory`). A registry that cannot be asked raises
        `RegistryUnavailable`. If it fails in the works half, that half writes
        nothing. If it fails part way through the artists' name searches, the
        artists decided before the failure are written and remembered, so the
        next pass resumes rather than asking them all again: a registry that
        throttles at the same point every pass would otherwise never get past
        it. Either way the works matched stand and `on_changed` is called.

        `stopping` is asked before each name search, which is a network call;
        once it answers true, the artists decided so far are written and the
        pass returns, so a shutdown waits for one search at most.
        """
        registry = self._registry
        if registry is None:
            raise ServiceError("Wikidata is not set up on this server, so nothing can be matched.")
        now = memory.clock() if memory is not None else 0.0
        changed = False
        failure: RegistryUnavailable | None = None
        try:
            work_report = self._match_works(
                registry, [work for work in self._all_works() if open_to_match(work)], memory=memory, now=now
            )
            changed = work_report.works_matched > 0
            # Read again, so the artists see the works this pass just identified.
            artist_report, failure = self._match_artists(registry, self._all_works(), memory=memory, now=now, stopping=stopping)
            changed = changed or artist_report.artists_matched > 0
        finally:
            # Inside `finally`, so works matched before the artists' half failed
            # still reach the topic sweep and the acquisition queue.
            if changed:
                self._on_changed()
        # Each half fills only its own fields, so every field the works half set
        # (its name begins `works_`) is taken from it, whatever fields are added.
        report = replace(
            artist_report,
            **{spec.name: getattr(work_report, spec.name) for spec in fields(IdentityReport) if spec.name.startswith("works_")},
        )
        # At INFO on every pass, including one that matched nothing: the server
        # runs this on every topic pass, and a job that logs only when it acts
        # cannot be told from one that died.
        log.info(
            "matched the library to Wikidata",
            extra={
                "event": "identity.matched",
                "works_matched": report.works_matched,
                "works_ambiguous": len(report.works_ambiguous),
                "works_unknown": report.works_unknown,
                "works_without_identifier": report.works_without_identifier,
                "works_unchanged": report.works_unchanged,
                "artists_matched": report.artists_matched,
                "artists_ambiguous": len(report.artists_ambiguous),
                "artists_undated": len(report.artists_undated),
                "artists_unknown": len(report.artists_unknown),
                "artists_unchanged": report.artists_unchanged,
                # True when the registry failed part way through the artists:
                # the counts are what was done before it, and the caller logs
                # the failure itself.
                "interrupted": failure is not None,
            },
        )
        if failure is not None:
            raise failure
        return report

    def _identifiers_of(self, artwork_id: str) -> WorkAsk:
        return frozenset(found for source in self._store.list_sources(artwork_id) if (found := museum_identifier(source.url)))

    def _match_works(
        self, registry: Registry, works: Sequence[Artwork], *, memory: MatchMemory | None, now: float
    ) -> IdentityReport:
        asking = {work.id: identifiers for work in works if (identifiers := self._identifiers_of(work.id))}
        asked = asking if memory is None else memory.works.due(asking, now=now, interval=memory.interval)
        by_scheme: dict[IdentifierScheme, set[str]] = defaultdict(set)
        for identifiers in asked.values():
            for scheme, value in identifiers:
                by_scheme[scheme].add(value)
        answers = {scheme: registry.works_by_identifier(scheme, sorted(values)) for scheme, values in by_scheme.items()}

        matched = unknown = 0
        ambiguous: list[str] = []
        moved: set[str] = set()
        with self._store.transaction():
            for work in works:
                if work.id not in asked:
                    continue
                items = set().union(
                    *(answers[scheme].get(MuseumIdentifier(value), frozenset()) for scheme, value in asked[work.id])
                )
                if len(items) == 1:
                    (qid,) = items
                    current = self._store.get_artwork(work.id)
                    if current is None or not open_to_match(current) or self._identifiers_of(work.id) != asked[work.id]:
                        moved.add(work.id)
                        continue
                    store_write(
                        self._store.update_artwork,
                        replace(current, wikidata_qid=qid, wikidata_qid_set_by=IdentitySetBy.MATCHED),
                    )
                    matched += 1
                elif items:
                    ambiguous.append(work.title)
                else:
                    unknown += 1
        if memory is not None:
            memory.works.remember(
                {work_id: identifiers for work_id, identifiers in asked.items() if work_id not in moved},
                still_open=[work.id for work in works],
                now=now,
            )
        return IdentityReport(
            works_matched=matched,
            works_ambiguous=tuple(ambiguous),
            works_unknown=unknown,
            works_without_identifier=len(works) - len(asking),
            works_unchanged=len(asking) - len(asked),
        )

    def _match_artists(
        self,
        registry: Registry,
        works: Sequence[Artwork],
        *,
        memory: MatchMemory | None,
        now: float,
        stopping: Callable[[], bool] | None,
    ) -> tuple[IdentityReport, RegistryUnavailable | None]:
        """Match the open artists; with the registry's failure part way through, if there was one, not raised.

        What was decided before a failure or a stop is written and remembered;
        the artists not yet reached are neither, so the next pass asks them.
        """
        artists = [artist for artist in self._store.list_artists() if open_to_match(artist)]
        identified = _identified_by_artist(works)
        asking = {artist.id: artist_ask(artist, identified.get(artist.id, ())) for artist in artists}
        asked = asking if memory is None else memory.artists.due(asking, now=now, interval=memory.interval)
        due = [artist for artist in artists if artist.id in asked]
        wanted = sorted({qid for artist in due for qid in identified.get(artist.id, ())})
        try:
            creators = registry.creators_of(wanted) if wanted else {}
        except RegistryUnavailable as exc:
            # The first question failed: nothing is decided or remembered, and
            # the failure goes back to `match` like a later one, so the works
            # this pass matched are still counted in its line.
            return IdentityReport(artists_unchanged=len(asking) - len(asked)), exc

        ambiguous: list[str] = []
        undated: list[str] = []
        unknown: list[str] = []
        decided: list[tuple[Artist, str]] = []
        failure: RegistryUnavailable | None = None
        reached: set[str] = set()
        for artist in due:
            pinned = set().union(*(creators.get(ItemId(qid), frozenset()) for qid in identified.get(artist.id, ())))
            if len(pinned) == 1:
                (qid,) = pinned
            else:
                if artist.born is None and artist.died is None:
                    reached.add(artist.id)
                    undated.append(artist.name)
                    continue
                if stopping is not None and stopping():
                    break
                try:
                    people = registry.people_named(artist.name)
                except RegistryUnavailable as exc:
                    failure = exc
                    break
                candidates = [person for person in people if (not pinned or person.qid in pinned) and years_agree(artist, person)]
                if len(candidates) != 1:
                    reached.add(artist.id)
                    (ambiguous if candidates else unknown).append(artist.name)
                    continue
                qid = candidates[0].qid
            reached.add(artist.id)
            decided.append((artist, qid))

        matched, moved = self._write_artists(decided, asked, ambiguous=ambiguous)
        if memory is not None:
            # Only the artists this pass reached: one it stopped before was not
            # asked about, and is due again at the next pass.
            memory.artists.remember(
                {
                    artist_id: asked_with
                    for artist_id, asked_with in asked.items()
                    if artist_id in reached and artist_id not in moved
                },
                still_open=[artist.id for artist in artists],
                now=now,
            )
        report = IdentityReport(
            artists_matched=matched,
            artists_ambiguous=tuple(ambiguous),
            artists_undated=tuple(undated),
            artists_unknown=tuple(unknown),
            artists_unchanged=len(asking) - len(asked),
        )
        return report, failure

    def _write_artists(
        self, decided: Sequence[tuple[Artist, str]], asked: Mapping[str, ArtistAsk], *, ambiguous: list[str]
    ) -> tuple[int, set[str]]:
        """Write each decided artist still as they were asked about; how many were, and which had moved on.

        Written together once the questions this pass reached are answered, so
        the store's lock is not held across the name searches, which are network
        calls.
        """
        matched = 0
        moved: set[str] = set()
        with self._store.transaction():
            # One item, one artist: a QID another catalogue artist carries, now
            # or from earlier in this loop, is reported as ambiguous rather than
            # given twice.
            taken = {other.wikidata_qid: other.id for other in self._store.list_artists() if other.wikidata_qid}
            for artist, chosen in decided:
                current = self._store.get_artist(artist.id)
                if (
                    current is None
                    or not open_to_match(current)
                    or artist_ask(current, self._work_qids_of(artist.id)) != asked[artist.id]
                ):
                    moved.add(artist.id)
                    continue
                if taken.get(chosen, artist.id) != artist.id:
                    ambiguous.append(artist.name)
                    continue
                taken[chosen] = artist.id
                store_write(
                    self._store.update_artist,
                    replace(current, wikidata_qid=chosen, wikidata_qid_set_by=IdentitySetBy.MATCHED),
                )
                matched += 1
        return matched, moved

    def _work_qids_of(self, artist_id: str) -> set[str]:
        return {work.wikidata_qid for work in self._all_works(WorkQuery(artist_id=artist_id)) if work.wikidata_qid}

    def _all_works(self, query: WorkQuery | None = None) -> list[Artwork]:
        works: list[Artwork] = []
        while True:
            page = self._store.list_artworks(query or WorkQuery(), limit=_PAGE, offset=len(works))
            works.extend(page.artworks)
            if len(works) >= page.total or not page.artworks:
                return works


def _identified_by_artist(works: Sequence[Artwork]) -> dict[str, set[str]]:
    """Each artist's id → the QIDs of their works that have one."""
    identified: dict[str, set[str]] = defaultdict(set)
    for work in works:
        if work.artist_id and work.wikidata_qid:
            identified[work.artist_id].add(work.wikidata_qid)
    return identified


def open_to_match(record: Artwork | Artist) -> bool:
    """Whether the matcher may fill this identity: none known, and the curator has not spoken."""
    return record.wikidata_qid is None and record.wikidata_qid_set_by is not IdentitySetBy.CURATOR


def artist_ask(artist: Artist, work_qids: Collection[str]) -> ArtistAsk:
    """What an artist is asked about the registry with: change any of it and they are asked again."""
    return (artist.name, artist.born, artist.died, frozenset(work_qids))


def years_agree(artist: Artist, person: RegistryPerson) -> bool:
    """At least one year compared, and every year compared within tolerance."""
    pairs = [(mine, theirs) for mine, theirs in ((artist.born, person.born), (artist.died, person.died)) if mine and theirs]
    return bool(pairs) and all(abs(mine - theirs) <= YEAR_TOLERANCE for mine, theirs in pairs)


def _require_qid(qid: str | None) -> str | None:
    if qid is None:
        return None
    stripped = qid.strip().upper()
    if not QID.match(stripped):
        raise ServiceError(f"{qid!r} is not a Wikidata item id. An item id is Q followed by digits, as in Q160149.")
    return stripped

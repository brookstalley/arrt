"""How a run is supplemented from a collection: which artists, how far the offer spreads, what bounds it.

When phase 2 could not confirm a work, the run asks a wired collection what it
holds by that work's artist and offers some of it beside the works phase 1
named. `DiscoveryRunner` decides *when* (after phase 2, on a discovery run, with
a collection wired and a bound above zero, a browse failure swallowed to a log);
this decides *how*: which artists are asked about, the round-robin spread across
them, the per-run bound, and the declines (below the quality minimum, already in
the run, rejected before).

**After the gate, never instead of it.** By the time this runs every proposed
work has been searched and judged, and the browse is never told which work
failed, so nothing here can become the route by which a named work gets its
image. What comes back becomes its own candidate, written `OFFERED`.

It is policy over the collection seam (`browse.py`), as `PhaseTwoEngine` is over
the image sources, so it sits beside it rather than among the services a surface
calls, and it holds no threads: it is tested without building a runner.
"""

import logging
from collections.abc import Iterator, Sequence

from arrt.library.discovery.browse import OFFERED_CONFIDENCE, BrowseQuery, CollectionBrowse, OfferedGroup
from arrt.library.discovery.images import FoundImage
from arrt.library.services.discovery import DiscoveryService
from arrt.library.services.previews import PreviewCache
from arrt.persistence.discovery_records import ResolutionStatus

log = logging.getLogger(__name__)

#: Why an offered work is on the card. One sentence, true of the single work it
#: sits on, and deliberately carrying no number.
#:
#: **The facet and its match count are stored as fields now, not written into
#: here.** They describe the *query*, not this work, and the surface says them
#: once where that query's works are — `product-brief.md`'s offered-works bullet,
#: as amended. Composing them per work is what produced the defect:
#: a 19-work run printed the same thirty-word sentence twelve times, and because
#: the sentence was built before the per-run bound was applied, it advertised a
#: holdings total that no view on the page could reconcile with the cards shown.
#:
#: **It also stopped denying what the page shows.** The old wording called the
#: facet "an artist this run named but could not confirm a work for" — true only
#: under a reading of *confirm* meaning "resolved to a work the collection
#: holds", while the same page carried that artist's named works badged `not
#: held`. What the run failed to do was find an *image*; it named the works. The
#: surface says that now, in those terms, once.
OFFER_RATIONALE = "Offered by the collection, not proposed by the model."


def _round_robin(groups: Sequence[OfferedGroup]) -> Iterator[tuple[FoundImage, OfferedGroup]]:
    """Every offered work, one artist at a time round the facets, never twice.

    **The spread is the point, not the order within a facet.** One real run's
    four artists held 51, 12, 5 and 1 offerable works; taking them in any
    collection-given order would fill the whole allowance with the first artist
    and turn a supplement for the intent into a supplement for Ellsworth Kelly.
    Taking one each per pass means a bound of twelve reaches all four.

    Deduplicated by URL because facets overlap: a run naming both "Rembrandt" and
    "Rembrandt van Rijn" gets two buckets over largely the same works, and the
    same painting offered twice is two cards for one thing.

    Yields everything rather than stopping at a bound: the caller declines works
    for reasons only it knows — below the quality minimum, already in the run, suppressed —
    so a generator that counted its own yields would count the wrong thing.
    """
    queues = [list(group.works) for group in groups]
    seen: set[str] = set()
    while any(queues):
        for queue, group in zip(queues, groups, strict=True):
            while queue:
                found = queue.pop(0)
                if found.url in seen:
                    continue
                seen.add(found.url)
                yield found, group
                break


class CollectionSupplement:
    """Offer works a collection holds by the artists a run could not confirm, at most `bound` of them."""

    def __init__(self, discovery: DiscoveryService, collection: CollectionBrowse, *, bound: int) -> None:
        self._discovery = discovery
        self._collection = collection
        #: The most works one run is offered (`DISCOVERY_OFFERED_WORKS_PER_RUN`),
        #: and the most asked of each artist. The runner does not call `offer`
        #: when it is zero, which is how the supplement is switched off.
        self._bound = bound

    def offer(self, run_id: str, previews: PreviewCache) -> None:
        """Browse for each unconfirmed artist, then record an even spread of what came back.

        Takes the run's preview cache per call, as phase 2 does, so an offered
        work's preview is kept where its run's are. A collection that cannot be
        browsed raises `CollectionBrowseFailure`, for the caller to decide what
        that costs the run.
        """
        artists = self._artists_needing_a_supplement(run_id)
        if not artists:
            return
        groups = self._collection.browse([BrowseQuery(artist=artist) for artist in artists], per_query=self._bound)
        offered = 0
        for found, group in _round_robin(groups):
            if offered >= self._bound:
                break
            if self._offer_one(run_id, found, group, previews):
                offered += 1
        log.info(
            "offered works the collection holds for artists this run could not confirm",
            extra={
                "event": "browse.offered",
                "artists_asked": len(artists),
                "works_offered": offered,
                "collection_holds": sum(group.matched for group in groups),
            },
        )

    def _artists_needing_a_supplement(self, run_id: str) -> Sequence[str]:
        """Each distinct artist whose work this run failed to confirm, once.

        **The facets are the artists of the works that came back unresolved**, not
        every artist the run named. A work that resolved needs no supplement, and
        offering more of its artist would pad a successful run rather than answer
        a failed one.

        Distinct because two unresolved works by one artist are one question to
        the collection, and asking twice would spend a facet of the bound on a
        duplicate. Ordered by first appearance rather than sorted, so the spread
        is stable and a run's offer does not reshuffle for a reason nobody can see.
        """
        seen: dict[str, None] = {}
        for work in self._discovery.list_candidate_works(run_id):
            if work.resolution_status is ResolutionStatus.UNRESOLVED and work.proposed_artist:
                seen.setdefault(work.proposed_artist, None)
        return tuple(seen)

    def _offer_one(self, run_id: str, found: FoundImage, group: OfferedGroup, previews: PreviewCache) -> bool:
        """Record one offered work and the instance that is it. `False` if it was declined."""
        if not self._discovery.meets_quality_minimum(width=found.estimated_width, height=found.estimated_height):
            # Journalled like the other two declines, and for a stronger reason
            # than symmetry: this is the systemic one. A single wrong minimum
            # makes every browse result fall below it, and the
            # supplement then offers nothing for ever while reporting only
            # `works_offered: 0` — a silence indistinguishable from a collection
            # that holds nothing.
            log.info(
                "not offering a work below the quality minimum",
                extra={
                    "event": "browse.below_floor",
                    "work_title": found.title,
                    "artist": group.query.artist,
                    "estimated_width": found.estimated_width,
                    "estimated_height": found.estimated_height,
                },
            )
            return False
        work = self._discovery.offer_work(
            run_id=run_id,
            title=found.title,
            artist=found.artist,
            rationale=OFFER_RATIONALE,
            # The run's spelling of the artist, not the collection's: it is what
            # the curator asked about and what groups the offer on the review
            # surface. The work carries the collection's own attribution
            # separately, verbatim, which `product-brief.md` requires.
            offered_for_artist=group.query.artist,
            offered_artist_matched=group.matched,
            offered_by=found.provider,
        )
        if work is None:
            return False
        self._discovery.record_image(
            candidate_work_id=work.id,
            url=found.url,
            provider=found.provider,
            source_class=found.source_class,
            acquisition_method=found.acquisition_method,
            # The collection identified this image as this work: the record and
            # the picture are one row in its own catalogue. That is not the
            # textual title/artist comparison phase 2 makes against a work someone
            # else named, so it is not scored as one — there is no near-match
            # question to answer when the answer is the question.
            confidence=OFFERED_CONFIDENCE,
            preview_url=found.preview_url,
            preview_path=previews.store(found.provider, found.url, found.preview_url) if found.preview_url else None,
            estimated_width=found.estimated_width,
            estimated_height=found.estimated_height,
            rights_status=found.rights_status,
            selection_rationale="The collection's own record for this work.",
        )
        # Derived, not asserted: the same call phase 2 closes a work with, so an
        # offered work's status comes from the rows it holds rather than from
        # this path's confidence that it wrote one.
        self._discovery.record_resolution(work.id)
        return True

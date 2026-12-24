"""Works the library does not hold, as an answer offers them: each with its picture, a reason, and where it stands.

*Beyond* a work and Today's finds both lead out of the library, and an offered
work must be one a person can look at and act on. So every one has an image, a
title a person can read, and a reason that is true of it; and each says what the
household has already done about it, read fresh from the library whatever age
the registry's answer is.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final, Protocol

from arrt.library.discovery.dedup import work_dedup_key
from arrt.library.reasons import Reason, ReasonKind, shuffled
from arrt.library.registry import CommonsFile, ItemId, RegistryText
from arrt.library.services.artists import RegistryView
from arrt.library.services.topics import TopicWorksView
from arrt.library.services.twins import AwaitingReview, InReview, Twins
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.discovery_records import CandidateWork

#: How far down each list, the most renowned first, the works offered are dealt
#: from. Always the top of it would lead every Impressionist to the same three.
_DEALT_FROM: Final[int] = 24

#: More works than any household has turned down.
_DECLINED_READ: Final[int] = 10_000


class OfferState(StrEnum):
    """What the household has already done about a work it does not hold, the first of these that is so."""

    #: A run found it, and it waits in To review.
    IN_REVIEW = "in_review"
    #: A Get is looking for it now.
    GETTING = "getting"
    #: It is on Wanted.
    WANTED = "wanted"
    #: It was turned down.
    DECLINED = "declined"
    #: Nothing: there is a picture of it, and it can be got.
    IMAGE_FOUND = "image_found"


class OffersState(StrEnum):
    """What an answer of works not held is."""

    READY = "ready"
    #: Being gathered: ask again.
    GATHERING = "gathering"
    #: There is none, and `reason` says why.
    UNAVAILABLE = "unavailable"


class NoOffers(StrEnum):
    """Why there are no works to offer."""

    #: No registry is configured on this server.
    NOT_CONFIGURED = "not_configured"
    #: The registry was asked and could not answer.
    REGISTRY_UNAVAILABLE = "registry_unavailable"
    #: Nothing here is known to the registry yet, so nothing leads out.
    NOTHING_TO_GO_ON = "nothing_to_go_on"


@dataclass(frozen=True, slots=True)
class OfferedWork:
    """One work not held. Every name is registry text: show it as text."""

    qid: ItemId
    title: RegistryText
    artist: RegistryText | None
    artist_qid: ItemId | None
    year: int | None
    image: CommonsFile
    #: The strongest first; never empty.
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class Offer:
    """A work not held, and where it stands now."""

    work: OfferedWork
    state: OfferState
    #: The card to open, with `in_review`.
    in_review: InReview | None = None


class Undertakings(AwaitingReview, Protocol):
    """What the offers need from discovery: what waits, is wanted, is being got, and was turned down."""

    def wanted_qids(self) -> frozenset[str]: ...

    def items_being_got(self) -> frozenset[str]: ...

    def rejected_works(self, limit: int) -> Sequence[CandidateWork]: ...


class Standing:
    """What the library holds and has done, read once, to place offered works by."""

    def __init__(self, store: CatalogueStore, undertakings: Undertakings) -> None:
        self._twins = Twins(store, undertakings)
        self._wanted = undertakings.wanted_qids()
        self._getting = undertakings.items_being_got()
        declined = undertakings.rejected_works(_DECLINED_READ)
        self._declined_qids = {work.wikidata_qid for work in declined if work.wikidata_qid}
        self._declined_keys = {work.work_dedup_key for work in declined}

    def placed(self, works: Iterable[OfferedWork]) -> list[Offer]:
        """These works in their order, each with where it stands; the ones held are left out."""
        offers: list[Offer] = []
        for work in works:
            if self._twins.held_work(work.qid, work.title, maker=work.artist, maker_qid=work.artist_qid):
                continue
            review = self._twins.waiting_work(work.qid, work.title, maker=work.artist, maker_qid=work.artist_qid)
            offers.append(Offer(work=work, state=self._state(work, review), in_review=review))
        return offers

    def _state(self, work: OfferedWork, review: InReview | None) -> OfferState:
        if review is not None:
            return OfferState.IN_REVIEW
        if work.qid in self._getting:
            return OfferState.GETTING
        if work.qid in self._wanted:
            return OfferState.WANTED
        # By title and artist too, as a proposal is suppressed: most of what was
        # turned down was proposed by name and never matched to an item.
        if work.qid in self._declined_qids or work_dedup_key(title=work.title, artist=work.artist) in self._declined_keys:
            return OfferState.DECLINED
        return OfferState.IMAGE_FOUND


def by_artist(view: RegistryView, *, reason: Reason | None = None) -> list[OfferedWork]:
    """What the registry lists of an artist, as offers for `reason`, or for the artist's own name; the most renowned first."""
    known = view.known
    if known is None or known.name is None or not _is_named(known.name, known.qid):
        return []
    why = reason or Reason(ReasonKind.ARTIST, known.name)
    return [
        OfferedWork(
            qid=work.qid,
            title=work.title,
            artist=known.name,
            artist_qid=known.qid,
            year=work.year,
            image=work.image,
            reasons=(why,),
        )
        for work in known.works
        if work.image is not None and _is_named(work.title, work.qid)
    ]


def in_topic(view: TopicWorksView, reason: Reason) -> list[OfferedWork]:
    """What the registry lists in a topic, as offers for `reason`; the most renowned first."""
    offers: list[OfferedWork] = []
    for entry in view.works:
        work = entry.work
        if work.image is None or not _is_named(work.title, work.qid):
            continue
        maker = next((creator for creator in work.creators if _is_named(creator.name, creator.qid)), None)
        offers.append(
            OfferedWork(
                qid=work.qid,
                title=work.title,
                artist=None if maker is None else maker.name,
                artist_qid=None if maker is None else maker.qid,
                year=work.year,
                image=work.image,
                reasons=(reason,),
            )
        )
    return offers


def _is_named(name: str, qid: str) -> bool:
    """Whether a person can read the name: the registry answers with the item's id where it has none."""
    return name != qid


def dealt(works: Sequence[OfferedWork], *, seed: str) -> list[OfferedWork]:
    """The most renowned of these in an order `seed` decides, then the rest as they stood."""
    renowned = {work.qid: work for work in works[:_DEALT_FROM]}
    return [*(renowned[qid] for qid in shuffled(renowned, seed=f"dealt {seed}")), *works[_DEALT_FROM:]]


def gathered(lists: Sequence[Sequence[OfferedWork]], *, each_artist: int) -> list[OfferedWork]:
    """One of each list in turn until all are used, a work in several lists once and with every reason.

    The works with more than one reason come first: a still life by the same
    artist says more than another of either. No artist is offered more than
    `each_artist` times, so one painter of a movement does not stand for it.
    """
    reasons: dict[str, tuple[Reason, ...]] = {}
    for offers in lists:
        for work in offers:
            reasons[work.qid] = tuple(dict.fromkeys((*reasons.get(work.qid, ()), *work.reasons)))
    in_turn: dict[str, OfferedWork] = {}
    for place in range(max((len(offers) for offers in lists), default=0)):
        for offers in lists:
            if place < len(offers):
                in_turn.setdefault(offers[place].qid, replace(offers[place], reasons=reasons[offers[place].qid]))
    chosen: list[OfferedWork] = []
    by_maker: dict[str, int] = {}
    # A stable sort, so the turns taken above stand among works with as many reasons.
    for work in sorted(in_turn.values(), key=lambda each: -len(each.reasons)):
        maker = work.artist_qid or work.artist or work.qid
        if by_maker.get(maker, 0) < each_artist:
            by_maker[maker] = by_maker.get(maker, 0) + 1
            chosen.append(work)
    return chosen

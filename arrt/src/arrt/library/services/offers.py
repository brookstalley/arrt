"""Works the library does not hold, as an answer offers them: each with its picture, a reason, and where it stands.

*Beyond* a work and Today's finds both lead out of the library, and an offered
work must be one a person can look at and act on. So every one has an image, a
title a person can read, and a reason that is true of it; and each says what the
household has already done about it, read fresh from the library whatever age
the registry's answer is.

**A picture that may not be of the work is not offered as the work**
(`library/reproductions.py`): whoever is shown the street copy of *Guernica* here
has been shown the wrong picture. Its own page and a search still show it, and say so.

**Pictures made to hang come first** (`library/forms.py`), and one work is one
offer however many items the registry has for it (`library/repeats.py`). A
sculpture or a building is offered where its reason is strong, which is that it is
by the same artist, and otherwise only to bring a thin answer up to a few. Led
from a sculpture, the preference turns round.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final, NamedTuple, Protocol

from arrt.library.discovery.dedup import work_dedup_key
from arrt.library.forms import WorkForm, made_to_hang_first, standing
from arrt.library.reasons import Reason, ReasonKind, shuffled
from arrt.library.registry import CommonsFile, ItemId, RegistryText, RegistryTopicWork, RegistryWorkEntry
from arrt.library.repeats import names_nothing, one_entry_each
from arrt.library.services.artists import RegistryView
from arrt.library.services.topics import TopicWorksView
from arrt.library.services.twins import AwaitingReview, InReview, Twins
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.discovery_records import CandidateWork
from arrt.persistence.folding import search_fold

#: How far down each list, the most renowned first, the works offered are dealt
#: from. Always the top of it would lead every Impressionist to the same three.
_DEALT_FROM: Final[int] = 24

#: More works than any household has turned down.
_DECLINED_READ: Final[int] = 10_000


class OfferState(StrEnum):
    """What the household has already done about a work it does not hold, the first of these that is so."""

    #: A run found it, and it waits in New arrivals.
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
    #: The registry was asked and could not answer, or Commons could not say what the
    #: pictures it names are of.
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
    #: Whether it was made to hang.
    form: WorkForm = WorkForm.UNSAID

    @property
    def by_the_same_hand(self) -> bool:
        """Whether it is offered for its artist: the reason that is strong enough for a work of any form."""
        return any(
            reason.kind is ReasonKind.ARTIST
            or (
                reason.kind is ReasonKind.TASTE
                and self.artist is not None
                and search_fold(self.artist) == search_fold(reason.value or "")
            )
            for reason in self.reasons
        )


@dataclass(frozen=True, slots=True)
class Offer:
    """A work not held, and where it stands now."""

    work: OfferedWork
    state: OfferState
    #: The card to open, with `in_review`.
    in_review: InReview | None = None
    #: Its picture's width and height in pixels, where this server knows them.
    pixels: tuple[int, int] | None = None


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
        # Not one whose title names nothing: turning one *Untitled* down says
        # nothing of the artist's others.
        if work.qid in self._declined_qids or (
            not names_nothing(work.title) and work_dedup_key(title=work.title, artist=work.artist) in self._declined_keys
        ):
            return OfferState.DECLINED
        return OfferState.IMAGE_FOUND


class Listed(NamedTuple):
    """What the registry lists for one question, as works to offer, the most renowned first."""

    works: Sequence[OfferedWork] = ()
    #: False where a work was left out only because nobody could look into what its picture
    #: is of: Commons did not answer, and the same question a little later has more.
    whole: bool = True


def _whole(listed: Iterable[RegistryWorkEntry | RegistryTopicWork]) -> bool:
    """Whether every picture in a registry's list was looked into, or did not need it."""
    return not any(work.image is not None and work.image_doubted is None for work in listed)


def by_artist(view: RegistryView, *, reason: Reason | None = None) -> Listed:
    """What the registry lists of an artist, as offers for `reason`, or for the artist's own name."""
    known = view.known
    if known is None or known.name is None or not _is_named(known.name, known.qid):
        return Listed()
    why = reason or Reason(ReasonKind.ARTIST, known.name)
    works = [
        OfferedWork(
            qid=work.qid,
            title=work.title,
            artist=known.name,
            artist_qid=known.qid,
            year=work.year,
            image=work.image,
            reasons=(why,),
            form=work.form,
        )
        for work in known.works
        if work.image is not None and work.image_doubted is False
    ]
    return Listed(works, whole=_whole(known.works))


def in_topic(view: TopicWorksView, reason: Reason) -> Listed:
    """What the registry lists in a topic, as offers for `reason`."""
    offers: list[OfferedWork] = []
    for entry in view.works:
        work = entry.work
        if work.image is None or work.image_doubted is not False:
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
                form=work.form,
            )
        )
    return Listed(offers, whole=_whole(entry.work for entry in view.works))


def _is_named(name: str, qid: str) -> bool:
    """Whether a person can read the maker's name: the registry gives their item where it has none in the languages it tries."""
    return name != qid


def one_of_each(works: Iterable[OfferedWork], *, wanted: WorkForm = WorkForm.PICTURE) -> list[OfferedWork]:
    """These works with one entry for each, where its first stood and with every reason given for any of them.

    The entry kept is the one of the wanted form, then the first, which is the
    best known: whose file is the largest is a question to Commons for each.
    """
    entries = one_entry_each(works, title=lambda work: work.title, maker=lambda work: work.artist, image=lambda work: work.image)
    return [
        replace(
            min(entry, key=lambda work: standing(work.form, wanted)),
            reasons=tuple(dict.fromkeys(reason for work in entry for reason in work.reasons)),
        )
        for entry in entries
    ]


def dealt(works: Sequence[OfferedWork], *, seed: str, wanted: WorkForm = WorkForm.PICTURE) -> list[OfferedWork]:
    """The most renowned of the wanted form, and of the others where it has too few, in an order `seed` decides; then the rest."""
    ranked = made_to_hang_first(works, wanted=wanted)
    renowned = {work.qid: work for work in ranked[:_DEALT_FROM]}
    return [*(renowned[qid] for qid in shuffled(renowned, seed=f"dealt {seed}")), *ranked[_DEALT_FROM:]]


def gathered(
    lists: Sequence[Sequence[OfferedWork]], *, each_artist: int, wanted: WorkForm = WorkForm.PICTURE
) -> list[OfferedWork]:
    """One of each list in turn until all are used, a work in several lists once and with every reason.

    The wanted form comes first, and then the works with more than one reason: a
    still life by the same artist says more than another of either. No artist is
    offered more than `each_artist` times, so one painter of a movement does not
    stand for it.
    """
    in_turn: list[OfferedWork] = []
    for place in range(max((len(offers) for offers in lists), default=0)):
        in_turn.extend(offers[place] for offers in lists if place < len(offers))
    chosen: list[OfferedWork] = []
    by_maker: dict[str, int] = {}
    # A stable sort, so the turns taken above stand among works with as many reasons.
    for work in sorted(one_of_each(in_turn, wanted=wanted), key=lambda each: (standing(each.form, wanted), -len(each.reasons))):
        maker = work.artist_qid or work.artist or work.qid
        if by_maker.get(maker, 0) < each_artist:
            by_maker[maker] = by_maker.get(maker, 0) + 1
            chosen.append(work)
    return chosen


def worth_offering(works: Sequence[OfferedWork], *, enough: int, wanted: WorkForm = WorkForm.PICTURE) -> list[OfferedWork]:
    """The works of the wanted form or by the same hand, and of the others only what brings an answer up to `enough`.

    So a movement whose painters may not be shown still leads somewhere, and one
    whose painters may does not lead to its fountains.
    """
    strong = [work for work in works if work.form is wanted or work.by_the_same_hand]
    others = [work for work in works if work.form is not wanted and not work.by_the_same_hand]
    return [*strong, *made_to_hang_first(others, wanted=wanted)[: max(0, enough - len(strong))]]

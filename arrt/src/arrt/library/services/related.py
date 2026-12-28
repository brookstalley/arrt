"""The held works most worth going to from one of them, each with what it shares.

**What two works share is weighed by how few share it.** Two pictures of a pear
in a library with two pears are kin; two oil paintings in a library of oil
paintings are not. So each shared thing counts by its rarity (`reasons.rarity`),
and a thing much of the library carries is no reason at all and is never given
as one.

**No one reason fills the answer.** An artist with ninety works held would be the
whole of it, and the point of going on from a picture is to arrive somewhere
else: each work chosen makes the next with the same first reason, or by the same
artist, worth less, and there is a most of each.

**One or two share nothing**, chosen by the two works' ids, so the same picture
always leads to the same strangers and another leads to others.

The catalogue alone answers this: no network, and no model.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from arrt.library.reasons import Reason, ReasonKind, rarity, shuffled
from arrt.library.services.collection import Collection, CollectionService, HeldTraits
from arrt.persistence.folding import search_fold

#: How many works are offered: a dozen, two of them strangers.
OFFERED: Final[int] = 12
_SURPRISES: Final[int] = 2

#: The most reasons given for one work. The first is why it is here; more than
#: three is a list and not a reason.
_REASONS_EACH: Final[int] = 3

_BY_ONE_ARTIST: Final[int] = 3

#: And how many come for one same first reason. A library that shares nothing
#: else gives a shorter answer: seven white pictures are a filter, not a walk.
_FOR_ONE_REASON: Final[int] = 4

#: How many of the colours two works share are told.
_COLOURS_TOLD: Final[int] = 2

#: How much each kind of likeness counts, before its rarity. A shared subject is
#: the likeness a person sees first; a colour or a material is the faintest.
_WEIGHTS: Final[Mapping[ReasonKind, float]] = {
    ReasonKind.SUBJECT: 1.1,
    ReasonKind.ARTIST: 1.0,
    ReasonKind.MOVEMENT: 0.9,
    ReasonKind.YEAR: 0.7,
    ReasonKind.PALETTE: 0.6,
    ReasonKind.MEDIUM: 0.6,
}

#: The part of the library that may carry a thing and still have it be a reason.
#: An artist is always one: whose work it is, is never beside the point.
_TOO_COMMON: Final[Mapping[ReasonKind, float]] = {
    ReasonKind.SUBJECT: 0.4,
    ReasonKind.MOVEMENT: 0.4,
    ReasonKind.PALETTE: 0.3,
    ReasonKind.MEDIUM: 0.3,
}
#: Below this many works a part of the library means nothing: half of four is two.
_FEW: Final[int] = 10

#: How many years apart two works may be and be of the same years.
_SAME_YEARS: Final[int] = 5

#: What a second work for the same first reason, or by the same artist, is worth.
_SAME_REASON_AGAIN: Final[float] = 0.55
_SAME_ARTIST_AGAIN: Final[float] = 0.7


@dataclass(frozen=True, slots=True)
class RelatedWork:
    """A held work, and why it is offered from another: the strongest reason first."""

    work_id: str
    reasons: Sequence[Reason]


@dataclass(frozen=True, slots=True)
class _Likeness:
    """One thing shared, and how much it says."""

    reason: Reason
    weight: float


class RelatedService:
    """Say which held works to go to from one."""

    def __init__(self, collection: CollectionService) -> None:
        self._collection = collection

    def related(self, artwork_id: str) -> Sequence[RelatedWork]:
        """About a dozen held works, the closest first and the strangers last; an unknown id is refused."""
        collection = self._collection.read()
        return related_to(collection.works.get(artwork_id) or self._collection.traits_of(artwork_id), collection)


def related_to(work: HeldTraits, collection: Collection) -> Sequence[RelatedWork]:
    """`RelatedService.related`, over a collection already read."""
    likenesses = _likenesses(work, collection)
    chosen = _mixed(likenesses, collection, OFFERED - _SURPRISES)
    strangers = [other for other in collection.works if other != work.id and other not in likenesses]
    met = {collection.works[found.work_id].artist_id for found in chosen}
    surprises: list[RelatedWork] = []
    # A stranger by an artist already here is the less strange, so it comes after the rest.
    ordered = shuffled(strangers, seed=f"surprise {work.id}")
    for other in sorted(ordered, key=lambda each: collection.works[each].artist_id in met):
        if len(surprises) == _SURPRISES:
            break
        artist_id = collection.works[other].artist_id
        if surprises and artist_id is not None and artist_id == collection.works[surprises[0].work_id].artist_id:
            continue
        surprises.append(RelatedWork(work_id=other, reasons=(Reason(ReasonKind.SURPRISE),)))
    return [*chosen, *surprises]


def _likenesses(work: HeldTraits, collection: Collection) -> Mapping[str, Sequence[_Likeness]]:
    """Every other held work that shares something worth saying, with what, the strongest first."""
    total = len(collection.works)
    found: dict[str, list[_Likeness]] = {}
    for kind, weight in _WEIGHTS.items():
        for place, value in enumerate(work.says.get(kind, ())):
            carriers = collection.carriers(kind, value)
            if total >= _FEW and len(carriers) > _TOO_COMMON.get(kind, 1.0) * total:
                continue
            worth = weight * rarity(len(carriers), total)
            for other in carriers:
                if other == work.id:
                    continue
                theirs = [search_fold(each) for each in collection.works[other].says[kind]].index(search_fold(value))
                said = collection.works[other].says[kind][theirs]
                # A colour says more the more of both pictures it is.
                shared = worth / (1 + 0.5 * (place + theirs)) if kind is ReasonKind.PALETTE else worth
                found.setdefault(other, []).append(_Likeness(Reason(kind, said), shared))
    for other, likeness in _of_the_same_years(work, collection):
        found.setdefault(other, []).append(likeness)
    return {other: sorted(shared, key=lambda each: -each.weight) for other, shared in found.items()}


def _of_the_same_years(work: HeldTraits, collection: Collection) -> Sequence[tuple[str, _Likeness]]:
    """The works made within a few years of this one, where both dates are certain; the nearer in time, the more it says."""
    year = None if work.date is None else work.date.single_year
    if year is None:
        return []
    near = [
        (other.id, other.date.single_year)
        for other in collection.works.values()
        if other.id != work.id
        and other.date is not None
        and other.date.single_year is not None
        and abs(other.date.single_year - year) <= _SAME_YEARS
    ]
    worth = _WEIGHTS[ReasonKind.YEAR] * rarity(len(near) + 1, len(collection.works))
    return [(other, _Likeness(Reason(ReasonKind.YEAR, str(theirs)), worth / (1 + abs(theirs - year)))) for other, theirs in near]


def _mixed(likenesses: Mapping[str, Sequence[_Likeness]], collection: Collection, wanted: int) -> list[RelatedWork]:
    """Up to `wanted` of these works, the closest first, no one reason and no one artist taking the answer over."""
    # The strongest reason in full and the rest for less: three faint likenesses are not one strong one.
    worth = {
        other: shared[0].weight + 0.5 * sum(each.weight for each in shared[1:_REASONS_EACH])
        for other, shared in likenesses.items()
    }
    reasons_given: Counter[Reason | ReasonKind] = Counter()
    artists_given: Counter[str | None] = Counter()
    chosen: list[RelatedWork] = []
    left = set(likenesses)
    while left and len(chosen) < wanted:
        best = max(
            left,
            key=lambda other: (
                worth[other]
                * _SAME_REASON_AGAIN ** reasons_given[_the_same(likenesses[other][0].reason)]
                * _SAME_ARTIST_AGAIN ** artists_given[collection.works[other].artist_id],
                other,
            ),
        )
        left.discard(best)
        artist_id = collection.works[best].artist_id
        first = _the_same(likenesses[best][0].reason)
        if reasons_given[first] >= _FOR_ONE_REASON or (artist_id is not None and artists_given[artist_id] >= _BY_ONE_ARTIST):
            continue
        reasons_given[first] += 1
        artists_given[artist_id] += 1
        chosen.append(RelatedWork(work_id=best, reasons=_told(likenesses[best])))
    return chosen


def _the_same(reason: Reason) -> Reason | ReasonKind:
    """What makes two first reasons one: the thing itself, and for a year, its being about time at all."""
    return reason.kind if reason.kind is ReasonKind.YEAR else reason


def _told(shared: Sequence[_Likeness]) -> tuple[Reason, ...]:
    """The reasons worth telling: the strongest of each kind, and two of a palette, which is one likeness in two words.

    A museum's "oil on canvas" and the registry's "oil paint" are one fact, and
    saying it twice would crowd out a second one.
    """
    told: list[Reason] = []
    given: Counter[ReasonKind] = Counter()
    for each in shared:
        if given[each.reason.kind] < (_COLOURS_TOLD if each.reason.kind is ReasonKind.PALETTE else 1):
            given[each.reason.kind] += 1
            told.append(each.reason)
    return tuple(told[:_REASONS_EACH])

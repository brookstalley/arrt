"""The order a theme keeps itself in: by year, by school or by subject, worked out from what the Library knows of its works.

**Worked out afresh each time and never edited**, so a work whose year or school arrives a
minute after the work did takes its place then, and a proposal and the theme made from it
cannot differ: both come from `arranged`.

**One rule for every order.** Works stand in groups (one group, for years alone); groups
follow one another by the middle year of their works, so a show moves forward in time; a
group's works stand by year; and works that tie stand by title. What is not known goes
last: a work with no year at the end of its group, a group with no years after those that
have them, and the works no group takes after every group.

**Which group a work is in.** Its recorded school, or the subject recorded of it. Where
Ask placed the work in a group for this theme, that placing decides a subject, and
decides a school only where none is recorded: a school is a fact somebody published, and
the subjects recorded are what a picture depicts, which rarely groups anything. A work
said to be in several is put in the one most of the theme's works are in. A subject only
one work has is no group, so that work goes with those no group takes; a school with one
work in it still is one.
"""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from statistics import median_low
from typing import Final

from arrt.library.facade import OrderingFacts
from arrt.persistence.folding import search_fold
from arrt.persistence.records import ArrangedBy
from arrt.services.errors import ServiceError
from arrt.services.fields import require_text

#: How each order is said after "in order": what a theme's page and a refusal call it.
IN_WORDS: Final[Mapping[ArrangedBy, str]] = {
    ArrangedBy.YEAR: "by year",
    ArrangedBy.SCHOOL: "by school",
    ArrangedBy.SUBJECT: "by subject",
}


#: The longest name a group Ask places works in may have: a heading, not a sentence. Its
#: names are a model's words, shown wherever the theme is.
GROUP_NAME_CHARS: Final[int] = 60

#: The fewest characters of an id that stand for it in placings. An id has 36, and a model
#: copies one for every work it places: a slip in a long call costs the whole of it. By
#: eight, placing 64 works is a call of some 540 tokens (measured 2026-12-29).
REF_CHARS: Final[int] = 8


@dataclass(frozen=True, slots=True)
class Group:
    """Some works that stand together, in order."""

    #: What they share; None for the works no group takes, and for the one group an order by year has.
    name: str | None
    work_ids: tuple[str, ...]
    #: Those of them Ask placed here, whose own record does not say so.
    placed: frozenset[str]
    #: The first and last years its works state; None where none does.
    first_year: int | None
    last_year: int | None


@dataclass(frozen=True, slots=True)
class Arrangement:
    """A theme's works in the order it keeps, and how they came to it."""

    arranged_by: ArrangedBy
    groups: tuple[Group, ...]
    #: The works that state no year, in the order they stand.
    undated: tuple[str, ...]

    @property
    def order(self) -> tuple[str, ...]:
        return tuple(work_id for group in self.groups for work_id in group.work_ids)

    @property
    def unplaced(self) -> tuple[str, ...]:
        """The works no group takes; always empty for an order by year, which needs none."""
        if self.arranged_by is ArrangedBy.YEAR:
            return ()
        return tuple(work_id for group in self.groups if group.name is None for work_id in group.work_ids)


@dataclass(frozen=True, slots=True)
class Proposal:
    """An arrangement nobody has made yet, with what it takes to place more works in it and to make it."""

    arrangement: Arrangement
    #: The placings it was worked out from, as `parse_placings` reads them, each work by its whole id.
    placings: tuple[str, ...]
    #: The works still to be placed. For a school, those with none recorded. For a subject
    #: every work not placed yet, whatever its record would put it in: the recorded ones
    #: are too particular to be a show's themes.
    to_place: tuple[str, ...]
    #: The start of each work's id, which placings may use in place of the whole.
    refs: Mapping[str, str]


def proposal(arrangement: Arrangement, placed: Mapping[str, str], among: Collection[str]) -> Proposal:
    """What to answer somebody who asked how the collection would stand.

    `placed` is what it was arranged with, and `among` every work there is, for `refs`.
    """
    return Proposal(
        arrangement=arrangement,
        placings=tuple(
            f"{group}: {', '.join(work_id for work_id, name in placed.items() if name == group)}"
            for group in dict.fromkeys(placed.values())
        ),
        to_place=(
            tuple(work_id for work_id in arrangement.order if work_id not in placed)
            if arrangement.arranged_by is ArrangedBy.SUBJECT
            else arrangement.unplaced
        ),
        refs=refs(arrangement.order, among),
    )


def refs(work_ids: Collection[str], among: Collection[str]) -> dict[str, str]:
    """The opening characters of each id that tell it from the rest of `among`, as many for every one.

    `among` is what `parse_placings` will read them against: every work held, archived
    ones too, since a work can be archived between being named and being placed.
    """
    length = REF_CHARS
    while len({work_id[:length] for work_id in among}) < len(set(among)):
        length += 1
    return {work_id: work_id[:length] for work_id in work_ids}


def arranged(facts: Mapping[str, OrderingFacts], by: ArrangedBy, placed: Mapping[str, str]) -> Arrangement:
    """The works `facts` describes, in order. `placed` is the group Ask put each work in, for the ones it placed."""
    grouped = dict.fromkeys(facts) if by is ArrangedBy.YEAR else _groups_of(facts, by, placed)
    # The first spelling met names the group, so "surrealism" and "Surrealism" are one, in words a title could carry.
    names: dict[str, str] = {}
    members: dict[str | None, list[str]] = {}
    for work_id in sorted(facts, key=lambda work_id: _place(facts[work_id], work_id)):
        name = grouped[work_id]
        key = None if name is None else search_fold(name)
        if key is not None and name is not None:
            names.setdefault(key, name[:1].upper() + name[1:])
        members.setdefault(key, []).append(work_id)
    groups = [_group(None if key is None else names[key], ids, facts, by, placed) for key, ids in members.items()]
    groups.sort(key=lambda group: _group_place(group, facts))
    order = [work_id for group in groups for work_id in group.work_ids]
    return Arrangement(
        arranged_by=by,
        groups=tuple(groups),
        undated=tuple(work_id for work_id in order if facts[work_id].year is None),
    )


def parse_placings(placings: Sequence[str], among: Collection[str]) -> dict[str, str]:
    """Which group each work is placed in, from lines like `Night: <artwork_id>, <artwork_id>`.

    A work may be named by the start of its id (`refs`), which is read as the one of
    `among` it begins and refused if it begins several. A name that is none of them is
    kept as it was written, for the caller to say what it is.

    One line a group, because the caller is a model and an id written once is an id
    copied wrongly once at most. A work named in two groups is refused by name: either
    could be meant.
    """
    placed: dict[str, str] = {}
    for line in placings:
        name, colon, ids = line.rpartition(":")
        if not colon:
            raise ServiceError(f"{line!r} places no work: write the group, a colon, then the ids, as 'Night: <id>, <id>'.")
        group = require_text(name, field="placings")
        if len(group) > GROUP_NAME_CHARS:
            raise ServiceError(
                f"A group's name has at most {GROUP_NAME_CHARS} characters, and {group[:GROUP_NAME_CHARS]!r}… has more."
            )
        for work_id in (_whole(each.strip(), among) for each in ids.split(",") if each.strip()):
            if search_fold(placed.get(work_id, group)) != search_fold(group):
                raise ServiceError(f"Work {work_id} is placed in both {placed[work_id]!r} and {group!r}. Place it in one.")
            placed[work_id] = group
    return placed


def _whole(name: str, among: Collection[str]) -> str:
    """The id of the work this names."""
    if name in among or len(name) < REF_CHARS:
        return name
    meant = [work_id for work_id in among if work_id.startswith(name)]
    if len(meant) > 1:
        raise ServiceError(f"{name} is the start of {len(meant)} works' ids. Give more of the one you mean.")
    return meant[0] if meant else name


def _groups_of(facts: Mapping[str, OrderingFacts], by: ArrangedBy, placed: Mapping[str, str]) -> dict[str, str | None]:
    """The group each work is in, by name, or None for a work no group takes."""
    recorded = {work_id: _recorded(fact, by) for work_id, fact in facts.items()}
    placing = {work_id: name for work_id, name in placed.items() if work_id in facts}
    if by is ArrangedBy.SCHOOL:
        placing = {work_id: name for work_id, name in placing.items() if not recorded[work_id]}
    shared = Counter(
        search_fold(name)
        for work_id in facts
        for name in ((placing[work_id],) if work_id in placing else dict.fromkeys(recorded[work_id]))
    )
    said = {search_fold(name) for name in placing.values()}

    def chosen(work_id: str) -> str | None:
        if work_id in placing:
            return placing[work_id]
        names = [
            name
            for name in recorded[work_id]
            if by is ArrangedBy.SCHOOL or shared[search_fold(name)] > 1 or search_fold(name) in said
        ]
        return min(names, key=lambda name: (-shared[search_fold(name)], search_fold(name)), default=None)

    return {work_id: chosen(work_id) for work_id in facts}


def _recorded(fact: OrderingFacts, by: ArrangedBy) -> Sequence[str]:
    return fact.schools if by is ArrangedBy.SCHOOL else fact.subjects


def _group(
    name: str | None, work_ids: Collection[str], facts: Mapping[str, OrderingFacts], by: ArrangedBy, placed: Mapping[str, str]
) -> Group:
    years = [year for work_id in work_ids if (year := facts[work_id].year) is not None]
    return Group(
        name=name,
        work_ids=tuple(work_ids),
        placed=frozenset(
            work_id
            for work_id in work_ids
            if name is not None
            and work_id in placed
            and search_fold(placed[work_id]) == search_fold(name)
            and search_fold(name) not in {search_fold(each) for each in _recorded(facts[work_id], by)}
        ),
        first_year=min(years, default=None),
        last_year=max(years, default=None),
    )


def _place(fact: OrderingFacts, work_id: str) -> tuple[bool, int, str, str]:
    return (fact.year is None, fact.year or 0, search_fold(fact.title), work_id)


def _group_place(group: Group, facts: Mapping[str, OrderingFacts]) -> tuple[bool, bool, int, str]:
    years = [year for work_id in group.work_ids if (year := facts[work_id].year) is not None]
    return (group.name is None, not years, median_low(years) if years else 0, search_fold(group.name or ""))

"""What the first page shows on a given day: a picture and why, and a few ways on from it.

**The day chooses.** Every choice here comes of the household's date and the
works themselves, never of a random source or of when the page was opened, so a
picture seen at breakfast is there at supper and tomorrow brings others. The
exceptions are the ones the household makes: a work on a wall now leads the
page, a work archived leaves it, and either moves only what it touches.

**Nothing is said that is not so.** Each reason is a fact read from the
catalogue or from what the Players reported (`library/reasons.py`), a date a
museum was unsure of is never counted from, and a part of the page with nothing
true to show is empty rather than filled.

**No network and no model.** What Today knows of works not held is a daily job's
(`library/services/finds.py`), and is asked for separately.

It stands between the Library and Programming as `works_filter.py` does: the
walls answer in opaque ids, and here they meet the works.
"""

import heapq
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Final

from arrt.library.reasons import Reason, ReasonKind, chance, chances, rarity, shuffled, spread
from arrt.library.services.collection import Collection as Held
from arrt.library.services.collection import CollectionService, HeldTraits
from arrt.library.services.detail import DetailService, Region
from arrt.library.services.discovery import DiscoveryService
from arrt.library.services.kept_scans import KeptScans, OpenQuestion
from arrt.library.services.survey import SurveyService, WorkSurvey
from arrt.library.services.taste import TasteService
from arrt.persistence.discovery_records import AffinitySentiment
from arrt.persistence.folding import search_fold
from arrt.persistence.records import VocabularyKind
from arrt.programming.display import DisplayService

# -- the lead ------------------------------------------------------------------

#: How many works a day's lead is chosen from, the most telling leading: one in a
#: small library, where the few superlatives would otherwise lead every week, and
#: one more for each hundred works.
_LEADS_MOST: Final[int] = 4
_LEADS_PER: Final[int] = 100

#: The longest round of days no work is chosen twice in, and how many works a
#: page may weigh to keep to it: a large library repeats rarely by itself, so
#: its rounds are as long as is quick.
_LONGEST_ROUND: Final[int] = 64
_WEIGHED: Final[int] = 16_000
#: Rounds run through before this one, so its first days know what the last
#: one's were whatever day it is asked on.
_ROUNDS_BEFORE: Final[int] = 4
#: Below this many works they simply take turns.
_TURNS_BELOW: Final[int] = 16

#: How much each reason to lead with is worth. Chance adds up to one to each
#: (`_lead_of`), so the best usually leads and does not always.
_TELLING: Final[Mapping[ReasonKind, float]] = {
    ReasonKind.ANNIVERSARY: 1.0,
    ReasonKind.OLDEST: 0.9,
    ReasonKind.LARGEST: 0.9,
    ReasonKind.SMALLEST: 0.9,
    ReasonKind.NEW: 0.8,
    ReasonKind.TASTE: 0.7,
    ReasonKind.ONLY_MEDIUM: 0.7,
    ReasonKind.ONLY_DECADE: 0.6,
    ReasonKind.UNSEEN: 0.5,
    ReasonKind.NEVER_HUNG: 0.4,
    ReasonKind.ONLY_BY: 0.3,
    ReasonKind.ONE_OF: 0.3,
    ReasonKind.CHOSEN: 0.0,
}

#: Below this many works, a superlative or an "only" is no distinction.
_ENOUGH_TO_COMPARE: Final[int] = 10
#: The part of the library that must say a thing before "the only one" or "the
#: largest" can be said of it: where half the works have no medium or size
#: recorded, one of them may be the second bronze, or larger.
_KNOWN_OF: Final[float] = 0.9

#: How long a work is new.
_NEW_FOR: Final[timedelta] = timedelta(days=14)
#: How long off the walls before it is worth saying: a season.
_LONG_UNSEEN: Final[timedelta] = timedelta(days=90)

# -- the rest ------------------------------------------------------------------

#: How many works are looked at for a detail before the day goes without one.
_DETAILS_TRIED: Final[int] = 8

_THREAD_LEAST: Final[int] = 3
_THREAD_MOST: Final[int] = 6
#: The most by one artist in a thread, while others can fill it: six by one
#: artist share that artist, whatever else is said of them.
_THREAD_EACH_ARTIST: Final[int] = 2
#: How many of the best threads of each kind take turns.
_THREADS_EACH_KIND: Final[int] = 8
#: The part of the library a thing may be true of and still be a thread.
_THREAD_TOO_COMMON: Final[float] = 0.4
#: How telling each kind of thread is, before its rarity.
_THREADS: Final[Mapping[ReasonKind, float]] = {
    ReasonKind.SUBJECT: 1.0,
    ReasonKind.MOVEMENT: 0.8,
    ReasonKind.DECADE: 0.8,
    ReasonKind.PALETTE: 0.7,
    ReasonKind.MEDIUM: 0.6,
}

_UNSEEN_MOST: Final[int] = 6
#: The works longest off the walls the day's six are dealt from, as a part of
#: those that have hung: the same six every day until one hangs is a list of chores.
_UNSEEN_FROM: Final[float] = 0.25

_ANNIVERSARY_MOST: Final[int] = 4
#: The fewest days before one anniversary is said again.
_ANNIVERSARY_EVERY: Final[int] = 7


@dataclass(frozen=True, slots=True)
class OnWall:
    """The wall a work is on now."""

    wall_id: str
    name: str


@dataclass(frozen=True, slots=True)
class Lead:
    work_id: str
    why: Reason
    #: Set only for a work on a wall now.
    wall: OnWall | None = None


@dataclass(frozen=True, slots=True)
class Detail:
    work_id: str
    region: Region


@dataclass(frozen=True, slots=True)
class Thread:
    """Three to six works sharing one thing, the earliest made first."""

    shared: Reason
    work_ids: Sequence[str]


@dataclass(frozen=True, slots=True)
class LongUnseen:
    work_id: str
    #: When it was last on a wall; None for a work no wall has shown.
    last_hung_at: datetime | None


@dataclass(frozen=True, slots=True)
class Anniversary:
    """Works made this many years ago this year."""

    years: int
    work_ids: Sequence[str]


@dataclass(frozen=True, slots=True)
class Today:
    """One day's page. Every part is empty where there is nothing true to put in it."""

    date: date
    lead: Lead | None = None
    detail: Detail | None = None
    thread: Thread | None = None
    unseen: Sequence[LongUnseen] = ()
    anniversary: Anniversary | None = None
    #: The works in New arrivals.
    waiting: int = 0
    #: Held works whose scan may show something else, for a person to say.
    scans_to_check: Sequence[OpenQuestion] = ()
    #: The card of every work named above.
    cards: Mapping[str, WorkSurvey] = field(default_factory=dict)


class TodayService:
    """Choose what a day shows, from what is held and what the walls report."""

    def __init__(
        self,
        *,
        collection: CollectionService,
        display: DisplayService,
        discovery: DiscoveryService,
        kept_scans: KeptScans,
        taste: TasteService,
        details: DetailService,
        survey: SurveyService,
        now: Callable[[], datetime],
        time_zone: Callable[[], tzinfo],
    ) -> None:
        self._collection = collection
        self._display = display
        self._discovery = discovery
        self._kept_scans = kept_scans
        self._taste = taste
        self._details = details
        self._survey = survey
        self._now = now
        self._time_zone = time_zone

    def day(self) -> date:
        """The household's date, in its own time zone."""
        return self._now().astimezone(self._time_zone()).date()

    def today(self) -> Today:
        day, zone = self.day(), self._time_zone()
        held = self._collection.read()
        waiting = len(self._discovery.works_awaiting_review())
        scans_to_check = self._kept_scans.questions()
        if not held.works:
            return Today(date=day, waiting=waiting, scans_to_check=scans_to_check)
        # As the day began, so a work a wall takes up at noon does not deal the
        # rest of the page again.
        began = datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)
        last_hung = self._display.last_shown_before(began)
        choosing = _Choosing(
            day=day,
            held=held,
            last_hung=last_hung,
            loved=self._loved(),
            zone=zone,
            superlatives=_superlatives(list(held.works.values())),
            well_known=_well_known(list(held.works.values())),
            recorded_from=min(last_hung.values(), default=None),
        )
        on_wall = self._on_a_wall(day, held)
        lead = choosing.lead()
        if on_wall is not None:
            # The day's own lead is set aside with it: it would otherwise turn up
            # lower down while a wall is showing something, and move back after.
            lead = on_wall
            choosing.used.add(on_wall.work_id)
        anniversary = choosing.anniversary()
        thread = choosing.thread()
        detail = self._detail(choosing)
        unseen = choosing.unseen(on_walls=self._on_walls_now())
        named = [lead.work_id]
        if detail is not None:
            named.append(detail.work_id)
        for works in (thread, anniversary):
            if works is not None:
                named.extend(works.work_ids)
        named.extend(each.work_id for each in unseen)
        cards = {card.detail.artwork.id: card for card in self._survey.survey_works(list(dict.fromkeys(named)))}
        return Today(
            date=day,
            lead=lead,
            detail=detail,
            thread=thread,
            unseen=unseen,
            anniversary=anniversary,
            waiting=waiting,
            scans_to_check=scans_to_check,
            cards=cards,
        )

    def _loved(self) -> Mapping[tuple[VocabularyKind, str], str]:
        """What the household loves or likes, by kind and folded name, to the name as it was said."""
        warm = (AffinitySentiment.LOVES, AffinitySentiment.LIKES)
        return {
            (each.kind, search_fold(each.value)): each.value for each in self._taste.list_affinities() if each.sentiment in warm
        }

    def _on_a_wall(self, day: date, held: Held) -> Lead | None:
        """The held work a wall is showing now; where several walls are, the day chooses which leads."""
        # A wall names a work only while it is showing it (`DisplayState.work_id`).
        for seen in sorted(self._display.survey_wall_status(), key=lambda each: chance(f"{day} wall", each.wall.id)):
            if seen.state.work_id is not None and seen.state.work_id in held.works:
                return Lead(
                    work_id=seen.state.work_id,
                    why=Reason(ReasonKind.ON_WALL, seen.wall.name),
                    wall=OnWall(wall_id=seen.wall.id, name=seen.wall.name),
                )
        return None

    def _on_walls_now(self) -> Collection[str]:
        return self._display.work_ids_on_walls()

    def _detail(self, choosing: _Choosing) -> Detail | None:
        for work_id in choosing.dealt("detail")[:_DETAILS_TRIED]:
            region = self._details.region_of(work_id)
            if region is not None:
                choosing.used.add(work_id)
                return Detail(work_id=work_id, region=region)
        return None


@dataclass(frozen=True, slots=True)
class _Choosing:
    """One day's choices, each leaving out what an earlier one took."""

    day: date
    held: Held
    last_hung: Mapping[str, datetime]
    loved: Mapping[tuple[VocabularyKind, str], str]
    zone: tzinfo
    superlatives: Mapping[str, Sequence[Reason]]
    #: The kinds nearly every work says something in, so that "the only one" can be said.
    well_known: frozenset[ReasonKind]
    #: The earliest any wall is known to have shown anything; None while none has.
    recorded_from: datetime | None
    used: set[str] = field(default_factory=set)

    def _day_of(self, moment: datetime) -> date:
        """The household's date at `moment`."""
        return moment.astimezone(self.zone).date()

    def left(self) -> list[str]:
        return [work_id for work_id in self.held.works if work_id not in self.used]

    def dealt(self, what: str) -> list[str]:
        """The works left, in this day's order for `what`: the day's own first, those of its round's days before it last."""
        works = list(self.held.works)
        so_far = _picks_to(self.day, works, lambda day, among: _first(among, f"{day} {what}"))
        order = shuffled(works, seed=f"{self.day} {what}")
        before = set(so_far[:-1])
        ranked = [so_far[-1], *(each for each in order if each not in before), *so_far[-2::-1]]
        return [work_id for work_id in dict.fromkeys(ranked) if work_id not in self.used]

    # -- the lead --------------------------------------------------------------

    def lead(self) -> Lead:
        """The work of the day, and the most telling true thing about it."""
        chosen = _picks_to(self.day, list(self.held.works), self._lead_of)[-1]
        self.used.add(chosen)
        return Lead(work_id=chosen, why=self._why(self.held.works[chosen], self.day))

    def _lead_of(self, day: date, among: Sequence[str]) -> str:
        several = min(_LEADS_MOST, 1 + len(among) // _LEADS_PER)
        if several == 1:
            return _first(among, f"{day} lead")
        return max(
            heapq.nsmallest(several, among, key=chances(f"{day} lead")),
            key=lambda work_id: _TELLING[self._why(self.held.works[work_id], day).kind] + chance(f"{day} telling", work_id),
        )

    def _why(self, work: HeldTraits, day: date) -> Reason:
        """The most telling true thing about a work on `day`."""
        true = [*self.superlatives.get(work.id, ()), *self._history(work, day), *self._only(work)]
        years = _years_since(work, day)
        if years is not None and _is_round(years):
            true.append(Reason(ReasonKind.ANNIVERSARY, str(years)))
        for kind, values in work.says.items():
            vocabulary = _VOCABULARY.get(kind)
            if vocabulary is not None:
                named = [self.loved.get((vocabulary, search_fold(value))) for value in values]
                true.extend(Reason(ReasonKind.TASTE, said) for said in named if said is not None)
        return max(true, key=lambda reason: _TELLING[reason.kind], default=Reason(ReasonKind.CHOSEN))

    def _only(self, work: HeldTraits) -> list[Reason]:
        total = len(self.held.works)
        if total < _ENOUGH_TO_COMPARE:
            return []
        true: list[Reason] = []
        for artist in work.says.get(ReasonKind.ARTIST, ()):
            theirs = len(self.held.carriers(ReasonKind.ARTIST, artist))
            true.append(Reason(ReasonKind.ONLY_BY, artist) if theirs == 1 else Reason(ReasonKind.ONE_OF, str(theirs)))
        for kind, said in _ONLY.items():
            if kind in self.well_known:
                true.extend(Reason(said, value) for value in work.says.get(kind, ()) if len(self.held.carriers(kind, value)) == 1)
        return true

    def _history(self, work: HeldTraits, day: date) -> list[Reason]:
        true: list[Reason] = []
        arrived = self._day_of(work.added_at)
        if timedelta(0) <= day - arrived <= _NEW_FOR:
            true.append(Reason(ReasonKind.NEW, arrived.isoformat()))
        last = self.last_hung.get(work.id)
        if last is not None:
            if day - self._day_of(last) >= _LONG_UNSEEN:
                true.append(Reason(ReasonKind.UNSEEN, self._day_of(last).isoformat()))
        elif self.recorded_from is not None and work.added_at >= self.recorded_from:
            # Said only of a work that arrived after the walls were first heard
            # from: what an earlier one did before that, nobody recorded.
            true.append(Reason(ReasonKind.NEVER_HUNG))
        return true

    # -- the rest --------------------------------------------------------------

    def thread(self) -> Thread | None:
        """One thing several works share, the best of the library's taking turns, never the same two days running."""
        in_turn = self._threads_in_turn()
        for shared in in_turn:
            works = self._along(shared)
            if len(works) >= _THREAD_LEAST:
                self.used.update(works)
                return Thread(shared=shared, work_ids=works)
        return None

    def _threads_in_turn(self) -> list[Reason]:
        """The library's threads, this day's first."""
        total = len(self.held.works)
        found: list[tuple[float, _Shared]] = []
        for (kind, folded), carriers in self.held.carrying.items():
            weight = _THREADS.get(kind)
            if weight is None or len(carriers) < _THREAD_LEAST:
                continue
            if total >= _ENOUGH_TO_COMPARE and len(carriers) > _THREAD_TOO_COMMON * total:
                continue
            works = [self.held.works[work_id] for work_id in carriers]
            artists = {work.artist_id or work.id for work in works}
            if len(artists) == 1:
                continue
            # The further apart the works are in time, the more surprising it is
            # that they share something; a decade's are near by its own nature.
            years = [work.date.first for work in works if work.date is not None]
            apart = 0.0 if kind is ReasonKind.DECADE or not years else min(1.0, (max(years) - min(years)) / 200)
            worth = weight * rarity(len(carriers), total) + 0.2 * apart + 0.2 * min(1.0, len(artists) / _THREAD_MOST)
            found.append((worth, _Shared(kind=kind, folded=folded)))
        if not found:
            return []
        ranked = [shared for _, shared in sorted(found, key=lambda each: (-each[0], each[1].folded))]
        best = [shared for kind in _THREADS for shared in [each for each in ranked if each.kind is kind][:_THREADS_EACH_KIND]]
        keyed = {f"{shared.kind} {shared.folded}": shared for shared in best}
        order = spread([keyed[key] for key in shuffled(keyed, seed="threads")], "kind")
        turn = self.day.toordinal() % len(order)
        # Where today's has too few works left to show, the one whose turn is
        # furthest off stands in: the next in line is tomorrow's.
        furthest = (turn + len(order) // 2) % len(order)
        return [self._named(shared) for shared in (order[turn], *order[furthest:], *order[:furthest])]

    def _named(self, shared: _Shared) -> Reason:
        """The thing itself, by the name most of its works write it with."""
        names = [
            value
            for work_id in self.held.carrying[shared.kind, shared.folded]
            for value in self.held.works[work_id].says[shared.kind]
            if search_fold(value) == shared.folded
        ]
        return Reason(shared.kind, max(sorted(set(names)), key=names.count))

    def _along(self, shared: Reason) -> list[str]:
        """The day's works on one thread: up to six, no artist more than twice while others are left, earliest first."""
        value = shared.value or ""
        dealt = shuffled(
            [work_id for work_id in self.held.carriers(shared.kind, value) if work_id not in self.used],
            seed=f"{self.day} thread",
        )
        chosen: list[str] = []
        by_artist: dict[str, int] = {}
        for work_id in dealt:
            artist = self.held.works[work_id].artist_id or work_id
            if by_artist.get(artist, 0) < _THREAD_EACH_ARTIST:
                by_artist[artist] = by_artist.get(artist, 0) + 1
                chosen.append(work_id)
        chosen = [*chosen, *(work_id for work_id in dealt if work_id not in chosen)][:_THREAD_MOST]
        return sorted(chosen, key=self._made)

    def _made(self, work_id: str) -> tuple[bool, int, str]:
        """Where a work stands in time: the undated last."""
        dated = self.held.works[work_id].date
        return (dated is None, 0 if dated is None else dated.first, work_id)

    def unseen(self, *, on_walls: Collection[str]) -> Sequence[LongUnseen]:
        """Up to six works off the walls: those no wall has shown, then some of the longest gone, the longest first.

        Nothing while no wall has ever reported showing anything: every work is
        then unseen, which says something about the walls and nothing of the work.
        """
        if not self.last_hung:
            return ()
        off = [work_id for work_id in self.left() if work_id not in on_walls]
        never = shuffled([work_id for work_id in off if work_id not in self.last_hung], seed=f"{self.day} unseen")
        gone = sorted((work_id for work_id in off if work_id in self.last_hung), key=lambda each: (self.last_hung[each], each))
        # Some of each where there are both, so a hundred never hung do not hide
        # the one that was on the wall three years ago.
        fresh = never[: _UNSEEN_MOST if not gone else max(_UNSEEN_MOST // 2, _UNSEEN_MOST - len(gone))]
        longest = gone[: max(_UNSEEN_MOST, round(len(gone) * _UNSEEN_FROM))]
        some = shuffled(longest, seed=f"{self.day} unseen")[: _UNSEEN_MOST - len(fresh)]
        chosen = [*fresh, *sorted(some, key=lambda each: (self.last_hung[each], each))]
        self.used.update(chosen)
        return [LongUnseen(work_id=work_id, last_hung_at=self.last_hung.get(work_id)) for work_id in chosen]

    def anniversary(self) -> Anniversary | None:
        """The works made a round number of years ago this year, one such number a day, each about once a week.

        Not every day it could be said: a year has one 1952, and the same picture
        under the same words from January to December stops being seen.
        """
        by_years: dict[int, list[str]] = {}
        for work_id in self.left():
            years = _years_since(self.held.works[work_id], self.day)
            if years is not None and _is_round(years):
                by_years.setdefault(years, []).append(work_id)
        if not by_years:
            return None
        turn = self.day.toordinal() % max(_ANNIVERSARY_EVERY, len(by_years))
        if turn >= len(by_years):
            return None
        years = sorted(by_years)[turn]
        works = shuffled(by_years[years], seed=f"{self.day} anniversary")[:_ANNIVERSARY_MOST]
        self.used.update(works)
        return Anniversary(years=years, work_ids=works)


@dataclass(frozen=True, slots=True)
class _Shared:
    kind: ReasonKind
    folded: str


#: How far off an unsure date may be before one work is called older than another.
_UNSURE_BY: Final[int] = 25

#: The words the household's taste is kept in, for the kinds a work is compared by.
_VOCABULARY: Final[Mapping[ReasonKind, VocabularyKind]] = {
    ReasonKind.ARTIST: VocabularyKind.ARTIST,
    ReasonKind.MOVEMENT: VocabularyKind.MOVEMENT,
    ReasonKind.SUBJECT: VocabularyKind.SUBJECT,
    ReasonKind.MEDIUM: VocabularyKind.MEDIUM,
    ReasonKind.PALETTE: VocabularyKind.PALETTE,
}


#: What can be the only one of its kind here, and the reason that says so.
_ONLY: Final[Mapping[ReasonKind, ReasonKind]] = {
    ReasonKind.DECADE: ReasonKind.ONLY_DECADE,
    ReasonKind.MEDIUM: ReasonKind.ONLY_MEDIUM,
}


def _well_known(works: Sequence[HeldTraits]) -> frozenset[ReasonKind]:
    return frozenset(kind for kind in _ONLY if sum(kind in work.says for work in works) >= _KNOWN_OF * len(works))


def _superlatives(works: Sequence[HeldTraits]) -> Mapping[str, Sequence[Reason]]:
    """The one oldest, largest and smallest work, by id, each only where it is so beyond doubt."""
    true: dict[str, list[Reason]] = {}
    enough = max(_ENOUGH_TO_COMPARE, _KNOWN_OF * len(works))
    # "3rd century BCE" states no year, and may well be the oldest of all.
    in_other_words = any(work.date is None and work.date_text for work in works)
    dated = sorted(((work.date, work) for work in works if work.date is not None), key=lambda each: each[0].last)
    if len(dated) >= enough and not in_other_words:
        (date_, oldest), others = dated[0], dated[1:]
        # Older whatever each date leaves open: "c. 1500" is not surely older
        # than "1510", nor "1840/50" than "1849".
        others_first = min(other.first - (0 if other.exact else _UNSURE_BY) for other, _ in others)
        if date_.last + (0 if date_.exact else _UNSURE_BY) < others_first:
            true.setdefault(oldest.id, []).append(Reason(ReasonKind.OLDEST, oldest.date_text))
    sized = sorted(
        ((work.size.area, work.size, work) for work in works if work.size is not None and work.size.area is not None),
        key=lambda each: each[0],
    )
    if len(sized) >= enough:
        for (area, size, work), (next_area, _, _), kind in (
            (sized[-1], sized[-2], ReasonKind.LARGEST),
            (sized[0], sized[1], ReasonKind.SMALLEST),
        ):
            if area != next_area:
                true.setdefault(work.id, []).append(Reason(kind, f"{size.height_cm:g} × {size.width_cm:g} cm"))
    return true


def _picks_to(day: date, work_ids: Sequence[str], pick: Callable[[date, Sequence[str]], str]) -> list[str]:
    """What `pick` chooses on each day of `day`'s round up to it, none twice; `day`'s own is the last.

    Each day chooses among the works its round has not used, by that day's own
    order, so a work accepted at noon changes today's choice only by being it,
    or by freeing it: about one time in as many as are held.

    A handful of works take turns instead. Left to chance, one of three would
    come up two days running a day in three.
    """
    if len(work_ids) < _TURNS_BELOW:
        turns = shuffled(work_ids, seed="turns")
        return [turns[day.toordinal() % len(turns)]]
    days = _TURNS_BELOW // 2
    while days * 2 <= min(len(work_ids), _LONGEST_ROUND, _WEIGHED // len(work_ids)):
        days *= 2
    turn = day.toordinal() % days
    begins = day - timedelta(days=turn)
    before = min(_ROUNDS_BEFORE, max(1, _WEIGHED // (days * len(work_ids))))
    picks: list[str] = []
    for back in range(before, -1, -1):
        out = picks[-(days // 2) :]
        picks = []
        for step in range(days if back else turn + 1):
            barred = {*picks, *out[step:]}
            among = [work_id for work_id in work_ids if work_id not in barred]
            picks.append(pick(begins - timedelta(days=back * days - step), among))
    return picks


def _first(work_ids: Sequence[str], seed: str) -> str:
    return min(work_ids, key=chances(seed))


def _years_since(work: HeldTraits, day: date) -> int | None:
    """How many years ago this year the work was made; None unless its one year is certain."""
    year = None if work.date is None else work.date.single_year
    return None if year is None else day.year - year


#: The years people mark that are not a whole fifty.
_ALSO_MARKED: Final[int] = 75
_FIFTY: Final[int] = 50


def _is_round(years: int) -> bool:
    """Whether people mark it: 50, 75, 100, and every fifty after."""
    return years == _ALSO_MARKED or (years >= _FIFTY and years % _FIFTY == 0)

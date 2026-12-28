"""A wall's schedule: which work is on it, from when until when, over the next three days.

Major 2 replaces the Player's own rotation with this (`player-contract.md`
§ Major 2). The Player shows whichever slot covers its clock and replays the
horizon if no fresh schedule arrives, so everything that used to be decided at the
wall — the order, the shuffle, how long a work stays — is decided here, once,
where every wall can be seen at the same moment.

**Pure.** Walls, works, the last published slots and *now* go in, slots come out.
No store, no clock, no Library: the household rule and the stability rule are
invariants over every set of walls, and a function with no I/O is what lets the
suite state them as properties rather than sampling them.

**Stability: a republish keeps the slot on the wall now** (`Keep`). Editing a
theme or rolling the horizon forward must not swap the picture mid-slot, so the
slot covering *now* in the last published schedule is carried over, its work and
its start unchanged, and the new schedule starts where it ends (a household pass
may run it on a little; below). The acts that *mean* "change what is on the
wall" — showing a work now, skipping on, hanging a theme — start fresh at *now*
instead (`StartFresh`).

**A wall's place in its cycle** (`standing`) is its published slot covering
*now* or, when none does because the wall is dark, the next one to start: the
work it opens on. Every rebuild and every act reads the place from there, so a
wall rebuilt in the night loses nothing by it:

- **A republish carries on from the place.** On a dark wall the work it was
  going to open on opens it, and the cycle goes on from there. It is not on a
  screen yet, so it gives way to the household rule as any work to come does,
  and then comes up at the next slot it fits. With no slot to come, the cycle
  goes on after the last one shown. (The slot to come is read first because a
  feed rebuilt in the night starts at *now* and holds nothing already shown.)
- **A dark wall opens only on a member of its theme, or on a work asked for by
  name** (`build`'s `asked_for`). A slot of any other work is passed over for the
  one after it, a work taken out of the theme included. On a lit wall such a
  work, still showable, finishes the slot it is in (`also_showable`): somebody
  is looking at it.
- **A work asked for by name opens a dark wall** whatever another wall shows
  then, through every build of that act (`again`), as it starts a lit one at
  once. A later republish that night carries on from it, as above, and where it
  then gives way to another wall it is the next work up that fits. The caller
  remembers that it was asked for, which the slots do not say.
- **Skipping on moves one past the place**: a dark wall opens on the work after
  the one it would have opened on.

**The household rule: no work on two walls at the same moment** (the owner,
2026-10-08, `re-architecture.md` § Order of work). One wall is built at a time,
against the slots every other wall has published: never choose a work whose span
overlaps that work's span on another wall, if any other work is available. When
none is, as with one work hanging on two walls, the wall shows it anyway and the
clash is returned by name. A wall left dark to satisfy a rule about variety would
be the worse failure, and a clash nobody hears about would be the silent one.

**A wall sharing works with the one republished is rebuilt with it** (the owner,
2026-10-13). Built against the other walls' whole schedules, two walls sharing
two works lock: one shows the first throughout because the other shows the
second throughout, and each rebuild of either answers the other with its mirror
image. So the caller rebuilds them as a pass, one wall at a time in the order
`household_pass` gives: the slowest walls first, since a quicker wall can step
aside within a slower one's slot and not the other way round; then, at one
pace, the walls with fewest works to go to, since one with a work to spare can
leave a shared work to one without. `run_household_pass` makes those builds,
for the service and the suite alike. Each is built against the walls already
rebuilt whole, and against only the place (`standing`) of each wall still to
come that has room to step aside (`movable`, chosen by `movable_walls`); the
wall republished, when it is still to come, counts by its first slot. Each
neighbour keeps its slot now, run on until the slots after it are in step with
the wall it lines up with, where that is cheap (`align_to`, `_lengthened`);
the wall republished, built again after walls put before it, lines up with
the last of them, which may be one that could not be rebuilt. Two
walls whose slots start seconds apart could otherwise not alternate two works
at all: every slot of one would overlap one of each on the other. Nothing on
any screen changes: the slot covering now keeps its work and its start, and may
stay up under one interval longer (the owner, 2026-10-14).

**What a pass cannot do.** It lines walls up only where one interval is a
multiple of the other. Two walls each with two works to go to, one's interval
dividing the other's, it keeps apart from either side: the suite states that as
a property over their works, paces and offsets, which is evidence, not proof. With
three walls or more coupled through shared works it can still clash where some
schedule would not: each wall is built looking no further ahead than the slot
now on the walls still to come, so it can take a work a wall built after it
needed, and that wall's clash is named. Ruling that out needs the walls'
schedules searched together, not built one at a time.

**A wall's dark hours are gaps** (`DarkHours`). The one local time a schedule
keeps: each night's span is placed at its local times in the household's zone on
that night, so the night the clocks go back it is an hour longer and the night
they go forward an hour shorter, and a Player, which keeps no zone, is given
instants. A slot that would run into a span ends at its start, and the cycle
carries on after it with the next work, never the one cut short. While the wall
is dark no slot is kept, only its place, and a kept slot runs no further than
the next dark start. A scene is cut by the same spans (`DarkHours.lit`).
"""

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Collection, Mapping, MutableSequence, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from arrt import clock as ambient

#: How far ahead a home wall's schedule reaches (`player-contract.md` § Settled
#: before wave 4: the owner, 2026-10-08). Long enough to ride out a weekend with
#: the server down before the Player's replay takes over. The contract requires
#: whole days, because replay shifts by whole horizons and each slot has to keep
#: its time of day.
HORIZON: Final[timedelta] = timedelta(days=3)


@dataclass(frozen=True, slots=True)
class Slot:
    """One work on one wall over a half-open span: shown from `start`, gone at `until`."""

    work_id: str
    start: datetime
    until: datetime

    def covers(self, instant: datetime) -> bool:
        return self.start <= instant < self.until

    def overlaps(self, start: datetime, until: datetime) -> bool:
        return self.start < until and start < self.until


def standing(slots: Sequence[Slot], now: datetime) -> Slot | None:
    """A wall's place in its published schedule: the slot covering `now` or, while it is dark, the one it opens on.

    None when no slot is still to end (an empty schedule, or a horizon run out).
    """
    return next((slot for slot in slots if slot.until > now), None)


@dataclass(frozen=True, slots=True)
class DarkHours:
    """A wall's daily dark span, in the household's local time: dark from `starts`, lit again at `ends`.

    A start after its end crosses midnight (21:00 to 07:00). The two are never
    equal: the service refuses that, since it says neither "always dark" nor
    "never" plainly.
    """

    starts: time
    ends: time
    zone: ZoneInfo

    def spans(self, start: datetime, until: datetime) -> tuple[tuple[datetime, datetime], ...]:
        """Every dark span reaching into [start, until), as absolute instants in UTC, in order.

        **Each night's edges are read in the zone on that night's own dates**,
        so a night the clocks change on is an hour longer or shorter than the
        others, with both its local edges right. An edge is the first instant
        whose local time on its date is that time or later (`_first_instant_at`):
        where the clocks go back over it, its first occurrence; where they go
        forward past it, the moment they do. A night whose two edges meet (dark
        02:00 to 02:30 on the night the clocks skip both) has no dark span.
        """
        found: list[tuple[datetime, datetime]] = []
        crosses_midnight = self.starts > self.ends
        # A day either side: a span begun the evening before `start` in local
        # time reaches into it, and local dates run up to a day from UTC's.
        day = start.astimezone(self.zone).date() - timedelta(days=1)
        last = until.astimezone(self.zone).date()
        while day <= last:
            begins = _first_instant_at(datetime.combine(day, self.starts), self.zone)
            morning = day + timedelta(days=1) if crosses_midnight else day
            ends = _first_instant_at(datetime.combine(morning, self.ends), self.zone)
            if begins < ends and begins < until and start < ends:
                found.append((begins, ends))
            day += timedelta(days=1)
        return tuple(found)

    def dark_at(self, instant: datetime) -> tuple[datetime, datetime] | None:
        """The dark span covering `instant`, or None while the wall is lit then."""
        return next((span for span in self.spans(instant, instant + _INSTANT) if span[0] <= instant < span[1]), None)

    def lit(self, start: datetime, until: datetime | None, *, after: datetime) -> tuple[datetime, datetime | None] | None:
        """The first stretch of [start, until) outside the dark hours that is not over by `after`, or None.

        What a scene on this wall is cut to (`player-contract.md` § Scenes): it
        begins where the span begins, or where the dark hours covering that end,
        and ends at the next dark start or at its own end, whichever is sooner.
        An open end (a held scene) always meets a dark start within a day. The
        stretch is the one under way at `after`, or the next, so a feed built
        on the second evening of a held scene carries that evening's, never the
        first's.
        """
        at = start
        while until is None or at < until:
            dark = self.dark_at(at)
            if dark is not None:
                at = dark[1]
                continue
            following = self.spans(at, at + timedelta(days=2))
            next_dark = next((begins for begins, _ in following if begins > at), None)
            ends = next_dark if until is None else min(until, next_dark) if next_dark is not None else until
            if ends is None or ends > after:
                return (at, ends)
            at = ends
        return None


def _first_instant_at(local: datetime, zone: ZoneInfo) -> datetime:
    """The first instant whose local time in `zone` is `local` or later, in UTC.

    A local time the clocks pass once is that instant; one they pass twice (they
    go back) is its first, which is what `fold=0` reads. One they never show
    (they go forward past it) is the moment they go forward: the instant the
    zone's two readings of it bracket, found by halving, since the database
    says when a transition is only through the offsets either side of it.
    """
    first = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if first.astimezone(zone).replace(tzinfo=None) == local:
        return first
    # Skipped: `fold=1` reads it by the offset after the change, an instant
    # before the clocks go forward; `fold=0`, by the one before, an instant after.
    lo, hi = local.replace(tzinfo=zone, fold=1).astimezone(UTC), first
    while hi - lo > _INSTANT:
        mid = lo + (hi - lo) / 2
        if mid.astimezone(zone).replace(tzinfo=None) >= local:
            hi = mid
        else:
            lo = mid
    return hi.replace(microsecond=0)


@dataclass(frozen=True, slots=True)
class Keep:
    """Carry the slot on the wall now over, and schedule from its end; on a dark wall, carry on from its place."""


@dataclass(frozen=True, slots=True)
class StartFresh:
    """Start the schedule at *now*, with this work first when one is named.

    The named work need not be one of the wall's works: showing a work that is not
    in the theme is allowed (`DisplayService.show_work_now`), and the document
    carries it because the schedule names it.
    """

    first_work_id: str | None = None


Start = Keep | StartFresh


@dataclass(frozen=True, slots=True)
class Clash:
    """A slot that shows a work while another wall shows it too, because nothing else could go there."""

    work_id: str
    start: datetime
    until: datetime
    #: The wall already showing it then.
    other_wall_id: str


@dataclass(frozen=True, slots=True)
class Schedule:
    horizon_from: datetime
    horizon_until: datetime
    slots: tuple[Slot, ...]
    clashes: tuple[Clash, ...]


def again(start: Start, first: Schedule, mine: Sequence[Slot]) -> tuple[Start, Sequence[Slot]]:
    """How one act builds a wall a second time, after its `first` build: the start, and the wall's slots.

    `mine` is the wall's published slots, which the first build read. A work
    asked for by name is asked for again, so it still comes first. Otherwise a lit
    wall keeps the slot its first build put on it now, whether that was the
    published one or, its work having left the wall, the next: only a kept slot
    runs on into step with another wall (`build`'s `align_to`). A start naming no
    work keeps the one its first build chose, on a dark wall too, and a dark wall
    otherwise carries on from the same place in what was published.
    """
    if isinstance(start, StartFresh):
        return (start, mine) if start.first_work_id is not None else (Keep(), first.slots[:1])
    # A first slot after the horizon's start is a dark wall's: nothing is on it now.
    lit = bool(first.slots) and first.slots[0].start <= first.horizon_from
    return start, first.slots[:1] if lit else mine


def build(
    *,
    wall_id: str,
    work_ids: Sequence[str],
    slot_seconds: int,
    shuffle: bool,
    now: datetime,
    start: Start,
    published: Mapping[str, Sequence[Slot]],
    seed: str,
    also_showable: Collection[str] = (),
    asked_for: str | None = None,
    movable: Collection[str] = (),
    align_to: Sequence[datetime] = (),
    dark: DarkHours | None = None,
) -> Schedule:
    """One wall's schedule from `now` (or from the kept slot) to the end of the horizon.

    `work_ids` is the wall's works in the theme's order, each once. `published`
    is every wall's published slots by wall id, this wall's included: this wall's
    are what `Keep` carries on from, and every other wall's are what the household
    rule is checked against. One map rather than two, so a caller cannot hand a
    wall its own slots as another wall's and have it clash with itself.
    `also_showable` names works that may finish the slot they are in now although
    the cycle does not hold them (a work shown now from outside the theme, or one
    just taken out of it), so a theme edit does not cut one short. `asked_for` is
    the one work outside the cycle that a dark wall may open on, while it is
    still to come: one somebody asked for by name. `seed` makes the shuffle
    reproducible, so a test and a rebuild from the same inputs agree.

    `movable` names other walls about to be rebuilt after this one, so only the
    place of each (`standing`) counts against this wall. `align_to` is the slot
    starts of the wall this one lines up with (`household_pass`): a kept slot,
    or the slot of a work asked for by name, runs on, by under one slot, until
    the slots after it are in step with that wall's (`_lengthened` says when it
    does not).

    The last slot ends at the horizon even when that cuts it short: every slot
    must lie inside the horizon (`player-contract.md` § Rules a schema cannot
    state), and a replayed horizon starts again from its first slot anyway.

    **`dark` is the wall's dark hours**, and each night's span is left with no
    slot: a slot that would run into one ends at its start, and the cycle
    carries on at its end, from the work after the last one shown, so a
    morning does not always open on the same work. A kept slot is cut at the
    next dark start. While the wall is dark, the work `Keep` carries on with
    and the one a `StartFresh` names both go up when it is lit again.
    """
    _refuse_a_callers_bug(work_ids, slot_seconds, now)
    # Whole seconds: the document is compared by its bytes, and microseconds would
    # make two builds of the same schedule differ.
    now = now.replace(microsecond=0)
    length = timedelta(seconds=slot_seconds)
    busy = _Busy(
        {
            other: slots if other not in movable else [place] if (place := standing(slots, now)) is not None else []
            for other, slots in published.items()
            if other != wall_id
        }
    )

    slots: list[Slot] = []
    clashes: list[Clash] = []
    mine = published.get(wall_id, ())
    first = _kept_now(mine, now, {*work_ids, *also_showable}, dark) if isinstance(start, Keep) else None
    horizon_from = now if first is None else first.start
    horizon_until = horizon_from + HORIZON
    lit = _Lit(() if dark is None else dark.spans(horizon_from, horizon_until))
    if isinstance(start, StartFresh) and start.first_work_id is not None:
        # Nights run together only where the clocks skip the lit stretch between
        # them, so the wall is lit again inside the horizon.
        begins = lit.from_(now)
        first = Slot(start.first_work_id, begins, min(begins + length, horizon_until))

    order = _Order(work_ids, shuffle=shuffle, seed=seed)
    if first is not None:
        first = _cut_at_dark(_lengthened(first, align_to, length, busy), dark)
        slots.append(first)
        # Checked again, not trusted: the other walls may have been rebuilt since
        # a kept slot was published, and a clash the last build named is still one.
        clashes.extend(busy.clashes(first.work_id, first.start, first.until))
        order.after(first.work_id)
    elif isinstance(start, Keep):
        _carry_on(order, mine, now, work_ids, asked_for)

    cursor = slots[-1].until if slots else horizon_from
    while order.has_more and (cursor := lit.from_(cursor)) < horizon_until:
        until = min(cursor + length, horizon_until, lit.next_dark(cursor))

        # The slot's bounds are bound as defaults, now: the loop moves both on. A `def`
        # rather than a lambda only so the defaults can be annotated, which mypy
        # cannot infer for a lambda that takes more than the one argument `take` passes.
        def fits(candidate: str, s: datetime = cursor, u: datetime = until) -> bool:
            return not busy.clashes(candidate, s, u)

        work_id = order.take(fits)
        slots.append(Slot(work_id, cursor, until))
        clashes.extend(busy.clashes(work_id, cursor, until))
        cursor = until
    return Schedule(horizon_from, horizon_until, tuple(slots), tuple(clashes))


def _refuse_a_callers_bug(work_ids: Sequence[str], slot_seconds: int, now: datetime) -> None:
    """What `build` refuses before it builds anything, each a caller's bug rather than a household's state."""
    if slot_seconds <= 0:
        raise ValueError(f"A slot must last a positive number of seconds, not {slot_seconds}.")
    if now.tzinfo is None:
        raise ValueError("The schedule's instants are absolute, so now must carry a time zone.")
    if len(set(work_ids)) != len(work_ids):
        # A theme holds a work once (its memberships' key), so a repeat here is a
        # caller's bug, and a cycle built from it would show that work twice a turn.
        raise ValueError("A wall's works are each named once.")


def leaves_dark(slots: Sequence[Slot], now: datetime, dark: DarkHours | None) -> bool:
    """Whether a published schedule, from `now` to its last slot's end, has no slot in exactly these dark hours.

    False when its nights were placed by other hours, or read in another time
    zone: a slot to come reaches into the dark, or a gap is not a night's. What
    follows the last slot is not read, since a schedule may end with nothing
    more to show.
    """
    coming = [slot for slot in slots if slot.until > now]
    if not coming:
        return True
    lit = _Lit(() if dark is None else dark.spans(now, coming[-1].until))
    at = now
    for slot in coming:
        begins = max(slot.start, now)
        if lit.from_(at) != begins or lit.next_dark(begins) < slot.until:
            return False
        at = slot.until
    return True


def movable_walls(wall_id: str, neighbours: Collection[str], works: Mapping[str, Collection[str]]) -> frozenset[str]:
    """Which of a republished wall's neighbours have room to step aside, so only their slot now counts against it.

    A neighbour moves aside by showing another work, so it is movable only if
    it holds at least two works that no fixed wall holds: one wall with a single
    work, or whose others another wall always shows, has nowhere to go, and
    discounting its slots to come would send the republished wall onto the one
    work it can show and leave the two clashing. Fixed is every wall outside
    the pass, and any neighbour found not movable, asked again until nothing
    changes. Held is any work a wall's feed carries, at any time; that is coarse
    in the safe direction, since a wall wrongly thought fixed is built as it
    was before a pass existed.
    """
    movable = set(neighbours)
    while True:
        still = {neighbour for neighbour in movable if _room(neighbour, wall_id, movable, works) > 1}
        if still == movable:
            return frozenset(movable)
        movable = still


def _room(wall: str, wall_id: str, movable: Collection[str], works: Mapping[str, Collection[str]]) -> int:
    """How many of a wall's works no fixed wall holds: its works to go to, `movable_walls`'s measure.

    Fixed is every wall but this one and the wall republished (`wall_id`) that
    is not in `movable`. The one measure both `movable_walls` and
    `household_pass` count by, so the walls a pass lets step aside and the
    order it builds them in cannot be judged two ways.
    """
    fixed = {
        work_id for other, held in works.items() if other not in (wall_id, wall) and other not in movable for work_id in held
    }
    return len(set(works.get(wall, ())) - fixed)


@dataclass(frozen=True, slots=True)
class PassStep:
    """One wall's build in a household pass, in the order `household_pass` gives."""

    wall_id: str
    #: The walls still to come, after this one, whose slot now alone counts against it.
    movable: frozenset[str]
    #: The wall whose slot starts this one's kept slot steps into line with (`align_to`), or None.
    align_with: str | None


def household_pass(
    wall_id: str,
    neighbours: Collection[str],
    *,
    movable: Collection[str],
    slot_seconds: Mapping[str, int],
    works: Mapping[str, Collection[str]],
) -> tuple[PassStep, ...]:
    """The order a republish builds `wall_id` and its neighbours in: slowest first, then fewest works to go to.

    **Slowest first.** A wall built against another wall's shorter slots can
    step aside within each of its own; built first, its long slot spans two of
    the quicker wall's and may meet both works the two share.

    **Then fewest works to go to.** Among walls at one pace, one with a work to
    spare can leave a shared work to one without, but only if it is built after
    it. A wall's works to go to are `movable_walls`'s measure: those of its
    works no fixed wall other than itself holds. A tie goes to the wall
    republished, so walls at one pace and as free as each other are built as
    they were before a pass had an order.

    `works` is what each wall's feed names, as `movable_walls` counts it, with
    the wall republished's own works to come. A neighbour is rebuilt from its
    hung theme, which may hold more works than one horizon names; such a wall
    is counted short, and so built earlier than its works would put it. That
    is the safe side: built earlier, it is built against fewer walls whole, so
    it can only find more room than it was counted as having, and the order is
    a preference among walls the rule already lets step aside, never a rule
    itself. A clash it leads to is named like any other.

    A wall put before the wall republished is built against its first slot
    alone, and the wall republished is built after it, keeping that slot,
    against it whole (`run_household_pass`). That needs room to step aside, two
    works to go to; without it the wall republished is built first, as one wall
    with nowhere else to go must be, and the others step aside from it.

    Each wall built before the wall republished lines up with the wall built
    just before it (the first, with the wall republished's first build), so a
    slower wall's boundaries fall on the next slower one's; the wall
    republished, built again, lines up with the last of them, which matters
    when that one could not be rebuilt and kept its published slots (its
    step names none: `run_household_pass` lines it up); each built after it
    lines up with it. `movable` is `movable_walls`'s answer; each step's own
    is those of them still to come.
    """

    room = {wall: _room(wall, wall_id, movable, works) for wall in (wall_id, *neighbours)}

    def rank(wall: str) -> tuple[int, int, bool, str]:
        return (-slot_seconds[wall], room[wall], wall != wall_id, wall)

    order = sorted((wall_id, *neighbours), key=rank)
    if room[wall_id] <= 1:
        order = [wall_id, *(wall for wall in order if wall != wall_id)]
    mine = order.index(wall_id)
    steps = []
    for at, wall in enumerate(order):
        if wall == wall_id:
            align_with = None
        elif at < mine:
            align_with = order[at - 1] if at else wall_id
        else:
            align_with = wall_id
        steps.append(PassStep(wall, frozenset(order[at + 1 :]) & frozenset(movable), align_with))
    return tuple(steps)


@dataclass(frozen=True, slots=True)
class PassView:
    """What one wall's build in a household pass is built against."""

    #: Every wall's slots as the pass has them so far, by wall id: the new ones
    #: of each wall already rebuilt, the first slot alone of the wall republished
    #: while it is still to come, and every other wall's published ones.
    published: Mapping[str, Sequence[Slot]]
    #: The walls still to come whose slot now alone counts (`build`'s `movable`).
    movable: frozenset[str]
    #: The slot starts this wall's kept slot steps into line with (`build`'s `align_to`).
    align_to: tuple[datetime, ...]


def run_household_pass(
    wall_id: str,
    neighbours: Collection[str],
    *,
    start: Start,
    slot_seconds: Mapping[str, int],
    works: Mapping[str, Collection[str]],
    published: Mapping[str, Sequence[Slot]],
    build_republished: Callable[[PassView, Start], Schedule],
    build_neighbour: Callable[[str, PassView], Schedule | None],
) -> dict[str, Schedule]:
    """Build a household pass in `household_pass`'s order, and return each wall's schedule in the order to write them.

    The one sequence of builds a pass makes, so the service and the suite run
    the same steps: the caller says only how one wall is built.
    `build_republished(view, start)` builds the wall republished;
    `build_neighbour(wall, view)` builds a neighbour keeping its slot now, or
    returns None when it cannot be rebuilt, and that wall then counts by its
    published slots. Which neighbours are movable is chosen here, once, from
    `works` (`movable_walls`), and every step is counted by that one answer.

    The wall republished is built first against only the place of each movable
    neighbour, which fixes its first slot: the one on it now, or the one a dark
    wall opens on. When `household_pass` puts walls before it, each is built
    against that first slot alone, and the wall republished is built again,
    keeping that first slot (`again`), lined up with the wall built just before
    it: a no-op where that wall was rebuilt in step with it, and otherwise
    the first slot runs on to that wall's next boundary, as a neighbour's
    slot now does (`_lengthened`). Nothing is written here: the wall republished
    comes first in what is returned, so a caller that writes in this order
    writes no neighbour around a first slot that was never published.
    """
    movable = movable_walls(wall_id, neighbours, works)
    steps = household_pass(wall_id, neighbours, movable=movable, slot_seconds=slot_seconds, works=works)
    current = dict(published)
    first_build = build_republished(PassView(dict(current), frozenset(movable), ()), start)
    shown: dict[str, Sequence[Slot]] = {wall_id: first_build.slots}
    built: dict[str, Schedule] = {}

    def neighbour(step: PassStep) -> None:
        # Every neighbour's step names a wall built before it, the wall
        # republished or a neighbour, so its slots are known by now.
        assert step.align_with is not None  # noqa: S101 -- only the wall republished's step names none
        view = PassView(dict(current), step.movable, tuple(slot.start for slot in shown[step.align_with]))
        schedule = build_neighbour(step.wall_id, view)
        if schedule is not None:
            built[step.wall_id] = schedule
            current[step.wall_id] = schedule.slots
        shown[step.wall_id] = current.get(step.wall_id, ())

    mine = next(at for at, step in enumerate(steps) if step.wall_id == wall_id)
    republished = first_build
    if mine:
        first = first_build.slots[0]
        current[wall_id] = (first,)
        for step in steps[:mine]:
            neighbour(step)
        # Lined up with the wall built just before it, as each wall before it
        # was. Where that wall was rebuilt and lined up with this one's first
        # slot, this moves nothing. Where it could not be rebuilt it keeps its
        # published slots, which start wherever its last publish fell, and a
        # slot here out of step with them meets both of two shared works.
        before = tuple(slot.start for slot in shown[steps[mine - 1].wall_id])
        start, own = again(start, first_build, published.get(wall_id, ()))
        republished = build_republished(PassView({**current, wall_id: own}, steps[mine].movable, before), start)
    current[wall_id] = shown[wall_id] = republished.slots
    for step in steps[mine + 1 :]:
        neighbour(step)
    return {wall_id: republished, **{step.wall_id: built[step.wall_id] for step in steps if step.wall_id in built}}


class _Lit:
    """The dark spans over one horizon, for the two questions the build asks: when is it lit next, and dark next."""

    def __init__(self, spans: Sequence[tuple[datetime, datetime]]) -> None:
        self._spans = list(spans)
        self._starts = [begins for begins, _ in self._spans]

    def from_(self, instant: datetime) -> datetime:
        """`instant`, or the end of the dark spans covering it.

        Spans, plural: where the clocks skip a night's whole lit stretch (lit
        02:00 to 02:15 the night they go forward from 02:00 to 03:00), one
        night's end is the next night's start, and the wall is lit only after both.
        """
        at = bisect_right(self._starts, instant)
        while at and self._spans[at - 1][1] > instant:
            instant = self._spans[at - 1][1]
            at = bisect_right(self._starts, instant)
        return instant

    def next_dark(self, instant: datetime) -> datetime:
        """The first dark start after `instant`, or the far future when there is none."""
        at = bisect_right(self._starts, instant)
        return self._starts[at] if at < len(self._starts) else datetime.max.replace(tzinfo=UTC)


def _kept_now(previous: Sequence[Slot], now: datetime, held: Collection[str], dark: DarkHours | None) -> Slot | None:
    """The slot on the wall now, if `Keep` keeps it there, or None.

    Not one whose work has left the wall's works (taken out of the theme,
    refused by the Library): keeping it would publish a schedule naming a work
    the rebuild no longer carries. Nor any while the wall is dark now, or one
    that spans a night already past: a slot published before these dark hours
    were set can run across a night, and one begun before last night's, cut at
    its dark start, ends before now.
    """
    kept = standing(previous, now)
    if kept is None or not kept.covers(now) or kept.work_id not in held:
        return None
    if dark is not None and (dark.dark_at(now) is not None or _cut_at_dark(kept, dark).until <= now):
        return None
    return kept


def _carry_on(order: _Order, previous: Sequence[Slot], now: datetime, works: Collection[str], asked_for: str | None) -> None:
    """Put the cycle at the wall's place when no slot is kept: at the next slot to start, else after the last to begin.

    A work asked for by name comes before any other still to come, one the
    household rule put ahead of it included. Of the rest only the slots of the
    wall's `works` are read, so one withdrawn from the wall or taken out of its
    theme gives its place to the one after it.
    """
    coming = [slot.work_id for slot in previous if slot.start > now]
    if asked_for is not None and asked_for in coming:
        order.opening_on(asked_for)
        return
    due = next((work_id for work_id in coming if work_id in works), None)
    if due is not None:
        order.opening_on(due)
        return
    shown = [slot.work_id for slot in previous if slot.work_id in works]
    if shown:
        order.after(shown[-1])


def _cut_at_dark(kept: Slot, dark: DarkHours | None) -> Slot:
    """A kept slot, ended at the first dark start inside it, if one is."""
    if dark is None:
        return kept
    starts = [begins for begins, _ in dark.spans(kept.start, kept.until) if kept.start < begins < kept.until]
    return kept if not starts else Slot(kept.work_id, kept.start, starts[0])


def _lengthened(kept: Slot, align_to: Sequence[datetime], length: timedelta, busy: _Busy) -> Slot:
    """The kept slot, run on until the slots after it are in step with the other wall's, where that is cheap.

    In step: the slots after it end on that wall's boundaries, the first boundary
    at or after its end being reached a whole number of this wall's slots on. So
    it moves by less than one slot, and walls whose intervals are equal, or one a
    multiple of the other, change pictures together. Cheap is the whole slot
    staying under two of this wall's intervals. Bounded by its start rather than
    by how far it moves: a pass comes with every step on the other wall, and
    each could otherwise lengthen the same slot again.

    It clashes with no wall it was not already clashing with as it ended. One
    it was is a clash nothing could have avoided (two walls kept on the one
    work both could show), and running it on under one slot is the lesser
    failure: left out of step, the next slot would overlap both of that wall's
    works when the two walls share only two.
    """
    boundary = next((at for at in sorted(align_to) if at >= kept.until), None)
    if boundary is None:
        return kept
    until = kept.until + (boundary - kept.until) % length
    if until - kept.start >= 2 * length:
        return kept
    already = {clash.other_wall_id for clash in busy.clashes(kept.work_id, kept.until - _INSTANT, kept.until)}
    if {clash.other_wall_id for clash in busy.clashes(kept.work_id, kept.until, until)} - already:
        return kept
    return Slot(kept.work_id, kept.start, until)


#: The smallest span the schedule names: its instants are whole seconds.
_INSTANT: Final[timedelta] = timedelta(seconds=1)


class _Busy:
    """Every other wall's slots, by work, for the one question the rule asks: is this work shown elsewhere then?

    Each wall's slots for one work are disjoint and in order, so of those starting
    before a span ends only the last can reach into it. One bisection per wall
    answers the question, where a scan would cost every slot of a three-day
    horizon at every slot of another.
    """

    def __init__(self, elsewhere: Mapping[str, Sequence[Slot]]) -> None:
        by_work: dict[str, dict[str, list[Slot]]] = {}
        for wall_id in sorted(elsewhere):
            for slot in sorted(elsewhere[wall_id], key=lambda s: s.start):
                by_work.setdefault(slot.work_id, {}).setdefault(wall_id, []).append(slot)
        self._by_work = {
            work_id: [(wall_id, [s.start for s in slots], slots) for wall_id, slots in walls.items()]
            for work_id, walls in by_work.items()
        }

    def clashes(self, work_id: str, start: datetime, until: datetime) -> list[Clash]:
        found = []
        for wall_id, starts, slots in self._by_work.get(work_id, ()):
            at = bisect_left(starts, until)
            if at and slots[at - 1].until > start:
                found.append(Clash(work_id, start, until, other_wall_id=wall_id))
        return found


class _Order:
    """The order works come up in: every work once per cycle, never the same work twice running.

    In the theme's order, or a fresh shuffle per cycle. A work the household rule
    passes over keeps its place in the cycle and comes up at the next slot it fits.
    Both preferences hold exactly on a wall that shares no work with another; where
    the household rule needs it, they bend (`take`).
    """

    def __init__(self, work_ids: Sequence[str], *, shuffle: bool, seed: str) -> None:
        self._works = list(work_ids)
        self._shuffle = shuffle
        self._seed = seed
        #: Made when the first cycle is shuffled, so a wall that keeps its theme's
        #: order never starts a generator. Nothing is drawn before then, so the
        #: order is what a generator made at the start would give.
        self._shuffler: Callable[[MutableSequence[str]], None] | None = None
        self._remaining: list[str] = []
        self._last: str | None = None

    def after(self, work_id: str) -> None:
        """Begin the cycle as if `work_id` had just been shown."""
        self._last = work_id
        if not self._shuffle and work_id in self._works:
            # A rotation carries on from where it is, rather than going back to the
            # top of the theme each time the schedule is rebuilt.
            at = self._works.index(work_id)
            self._remaining = self._works[at + 1 :]
        else:
            self._remaining = [w for w in self._cycle() if w != work_id] if self._shuffle else []

    def opening_on(self, work_id: str) -> None:
        """Begin the cycle with `work_id` the next to come up, whether or not the cycle holds it."""
        self.after(work_id)
        self._last = None
        self._remaining.insert(0, work_id)

    @property
    def has_more(self) -> bool:
        """Whether there is any work to take."""
        return bool(self._remaining or self._works)

    def take(self, fits: Callable[[str], bool]) -> str:
        """The next work, giving way to the household rule first and to this order's own preferences after.

        In order of preference: the next work in the cycle that is not the one just
        shown; then the one just shown, if only it fits; then a work from outside
        the cycle, which comes up early, the one just shown last of all. Only when
        no work at all fits does the cycle's next work go up anyway, and the caller
        names the clash. The owner
        ruled the household rule; the cycle and the no-repeat are this module's own
        choices, so they are the ones that bend.
        """
        if not self._remaining:
            self._remaining = self._cycle()
        candidates = [w for w in self._remaining if w != self._last] or self._remaining
        for pool in (candidates, self._remaining):
            chosen = next((w for w in pool if fits(w)), None)
            if chosen is not None:
                self._remaining.remove(chosen)
                break
        else:
            outside = [w for w in self._works if w not in self._remaining]
            outside.sort(key=lambda w: w == self._last)
            early = next((w for w in outside if fits(w)), None)
            if early is not None:
                chosen = early
            else:
                chosen = candidates[0]
                self._remaining.remove(chosen)
        self._last = chosen
        return chosen

    def _cycle(self) -> list[str]:
        cycle = list(self._works)
        if self._shuffle:
            # The owner's shuffler: `random.Random(seed)` in production, so a deployed wall
            # plays the order it always has, and a fixed one under the suite.
            if self._shuffler is None:
                self._shuffler = ambient.shuffler(self._seed)
            self._shuffler(cycle)
        return cycle

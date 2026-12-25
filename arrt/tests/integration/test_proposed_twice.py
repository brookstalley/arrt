"""What a page, a Get and a *Keep* of an item mean, where it was proposed twice and where its search ends as it is pressed.

**Proposed twice.** It comes about because a work nothing was found for, and nobody asked to keep, does not
stop the item from being chosen again. Two proposals of one picture then stand side by side,
and either can be looked for again later. What is said of the item and what is kept of it
must hold for every pair, so every pair is made here, and the rules are written out below
as a person would put them rather than as the code ranks them.

**As it is pressed.** A search runs beside the press, and its curator may be on another screen,
so an item can change between any two things the press reads. Everything that can happen to it
is made to happen at each of those moments in turn, in every state it can be in, and the press
must end as if the one had simply come before the other.
"""

import threading
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from itertools import count

import pytest
from fakes import FakeFinder, FakeRegistry, a_roster

from arrt.library.registry import ItemId, RegistryCreator, RegistryText, RegistryWork
from arrt.library.services.discovery import ChosenWork
from arrt.persistence.discovery_records import InitiatedBy, RunStatus, Verdict
from arrt.persistence.records import AcquisitionMethod, SourceClass
from arrt.services.errors import ServiceError

PAINTER = RegistryCreator(name=RegistryText("A Painter"), qid=ItemId("Q7000"))


@dataclass(frozen=True)
class State:
    """How one proposal stands: what is on record for it, and what search is under way."""

    #: `nothing` was found; `promised` is the same for one asked to be kept; `doubt` is a scan
    #: of another picture, `sure` one of the picture, and `chosen` one in doubt a person chose.
    found: str
    #: `none`; its first Get is `asking` for it; its Get `goes on` for another work; or it is looked for `again`.
    search: str

    @property
    def is_open(self) -> bool:
        """Whether anything can still come of it: not one turned down, nor one that found nothing and was let go."""
        return self.found != "turned down" and not (self.found == "nothing" and self.search == "none")

    @property
    def has_a_scan(self) -> bool:
        return self.found in ("doubt", "sure", "chosen")

    @property
    def is_looked_for(self) -> bool:
        return self.search in ("asking", "again") and not self.has_a_scan


STATES = (
    State("not yet", "asking"),
    *(
        State(found, search)
        for found in ("nothing", "promised", "doubt", "sure", "chosen")
        for search in ("none", "goes on", "again")
    ),
    *(State("turned down", search) for search in ("none", "goes on")),
)


def meant(older: State, newer: State, *whether) -> str | None:
    """The proposal the first of these holds for, and the newer of the two where it holds for both."""
    for holds in whether:
        for name, state in (("newer", newer), ("older", older)):
            if state.is_open and holds(state):
                return name
    return None


def said_of(older: State, newer: State) -> str | None:
    """Which one a page about the item follows."""
    return meant(
        older,
        newer,
        lambda state: state.found == "chosen",
        lambda state: state.is_looked_for,
        lambda state: state.has_a_scan,
        lambda state: True,
    )


def taken_of(older: State, newer: State) -> str | None:
    """Which one a *Keep* puts in the collection at once: a scan they chose, or else one that surely shows the picture."""
    return meant(older, newer, lambda state: state.found == "chosen", lambda state: state.found == "sure")


@pytest.fixture(autouse=True)
def the_disk_is_not_waited_for(quiet_catalogue_file) -> None:
    """Some 2,500 writes to a case, none of which has to outlive a power cut: on Linux, waiting for each took minutes."""
    quiet_catalogue_file._connection.execute("PRAGMA synchronous = OFF")


@pytest.fixture
def registry() -> FakeRegistry:
    names = {ItemId(f"Q{9000 + n}"): f"Picture number {n}" for n in range(len(STATES))}
    return FakeRegistry(
        works={
            qid: RegistryWork(qid=qid, title=RegistryText(title), sitelinks=1, creators=(PAINTER,))
            for qid, title in names.items()
        }
    )


@pytest.fixture
def sources():
    """A museum, so that a Get can be begun; nothing here lets one ask it."""
    return a_roster(FakeFinder())


class Proposals:
    """Makes proposals of an item, and leaves each in a state."""

    def __init__(self, services) -> None:
        self.discovery = services.discovery
        self.others = 0

    def scanned(self, work_id: str, found: str) -> None:
        scan = self.discovery.record_image(
            candidate_work_id=work_id,
            url=f"https://museum.test/{work_id}",
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            confidence=1.0,
            estimated_width=9000,
            estimated_height=7000,
            shows_picture=found == "sure",
        )
        if found == "chosen":
            self.discovery.select_image(scan.id)

    def settled(self, work_id: str, found: str) -> None:
        """The search under way over it ends, having found that: as the runner records it."""
        with self.discovery.one_act():
            if found != "nothing":
                self.scanned(work_id, found)
            self.discovery.record_resolution(work_id)
        self.discovery.complete_run(self.discovery.search_about(work_id).run_id)

    def made(self, qid: str, title: str, state: State) -> str:
        self.others += 1
        run = self.discovery.start_get_run(
            works=[
                ChosenWork(qid=ItemId(qid), title=title, artist="A Painter"),
                ChosenWork(qid=ItemId(f"Q{8000 + self.others}"), title=f"Another, {self.others}", artist="A Painter"),
            ],
            initiated_by=InitiatedBy.WEB_UI,
            keep=state.found == "promised",
        )
        (work_id,) = [work.id for work in self.discovery.list_candidate_works(run.id) if work.wikidata_qid == qid]
        if state.search == "asking":
            return work_id
        if state.has_a_scan:
            self.scanned(work_id, state.found)
        self.discovery.record_resolution(work_id)
        if state.found == "turned down":
            self.discovery.set_verdict(work_id, Verdict.REJECTED)
        if state.search != "goes on":
            self.discovery.complete_run(run.id)
        if state.search == "again":
            self.discovery.start_resolve_run(candidate_work_ids=[work_id], initiated_by=InitiatedBy.WEB_UI)
        return work_id


@pytest.mark.parametrize("older", STATES, ids=lambda state: f"{state.found}, {state.search}")
def test_the_page_a_get_and_a_keep_mean_the_same_one_and_lose_nothing(services, older):
    services.runner._spawn = lambda _search: None
    proposals = Proposals(services)
    wrong = {}
    for n, newer in enumerate(STATES):
        qid = f"Q{9000 + n}"
        ids = {name: proposals.made(qid, f"Picture number {n}", state) for name, state in (("older", older), ("newer", newer))}
        names = {work_id: name for name, work_id in ids.items()}
        follows, taken = said_of(older, newer), taken_of(older, newer)
        searched = any(state.is_open and state.search != "none" for state in (older, newer))

        def pressed(qid=qid, names=names, *, keep: bool) -> tuple:
            outcome = services.get.start([qid], initiated_by=InitiatedBy.WEB_UI, keep=keep)
            if outcome.run is not None:
                return "begun", None
            (skipped,) = outcome.skipped
            return str(skipped.reason), names[skipped.asked.candidate_work_id]

        page = services.discovery.asked_for(qid)
        saw = {
            "page": page and names[page.candidate_work_id],
            "being got": qid in services.discovery.items_being_got(),
            "got": pressed(keep=False) if follows else None,
            "kept": pressed(keep=True),
        }
        after = {name: services.discovery.get_candidate_work(work_id) for name, work_id in ids.items()}
        saw["accepted"] = [name for name, work in after.items() if work.verdict is Verdict.ACCEPTED]
        saw["asked to be kept"] = follows is None or taken is not None or after[follows].keep

        if follows is None:
            kept = ("begun", None)
        elif taken is not None:
            kept = ("kept", taken)
        elif {"older": older, "newer": newer}[follows].has_a_scan or not searched:
            kept = ("in_review", follows)
        else:
            kept = ("being_got", follows)
        due = {
            "page": follows,
            "being got": searched,
            "got": ("being_got" if searched else "in_review", follows) if follows else None,
            "kept": kept,
            "accepted": [taken] if taken else [],
            "asked to be kept": True,
        }
        if saw != due:
            wrong[f"{newer.found}, {newer.search}"] = {key: (saw[key], due[key]) for key in due if saw[key] != due[key]}

    assert wrong == {}, "by the newer proposal's state: (what it did, what was due)"


#: More moments than any press here has. One that has more is reading what an earlier press left.
MOST_MOMENTS = 200


class Beside:
    """Has something happen beside a press, just before the nth time it takes hold of the file, reads it or asks the registry.

    On a thread of its own, as a search is, and done before the press goes on. Moments at which the
    press holds the file still are passed over: what happens then waits until it lets go.
    """

    def __init__(self, pool: ThreadPoolExecutor, file) -> None:
        self._press = threading.current_thread()
        self._pool = pool
        self._file = file
        self._countdown = iter(())
        self._happens = None
        self._happened = None

    def noticing(self, does):
        def _does(*args, **kwargs):
            if (
                threading.current_thread() is self._press
                and self._happened is None
                and not self._file._lock._is_owned()
                and next(self._countdown, None) == 0
            ):
                self._happened = self._pool.submit(self._happens)
                wait([self._happened])
            return does(*args, **kwargs)

        return _does

    def at(self, n: int, happens, press) -> tuple:
        """What the press answered, and whether it lasted as long as its nth moment; what happens has happened either way."""
        self._countdown, self._happens, self._happened = iter(range(n, -1, -1)), happens, None
        answer = press()
        self._countdown = iter(())
        came = self._happened is not None
        (self._happened if came else self._pool.submit(happens)).result()
        return answer, came


@pytest.fixture
def beside(quiet_catalogue_file, registry, monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        noticed = Beside(pool, quiet_catalogue_file)
        for owner, reads in (
            (quiet_catalogue_file, ("reading", "transaction", "fetch_one", "scan", "select_page", "select_rows")),
            (registry, ("work",)),
        ):
            for name in reads:
                monkeypatch.setattr(owner, name, noticed.noticing(getattr(owner, name)))
        yield noticed


@pytest.mark.parametrize("promised", [False, True], ids=["got", "kept before"])
@pytest.mark.parametrize("found", ["sure", "doubt", "nothing"])
def test_whenever_its_search_ends_a_keep_is_done_or_on_record(services, store, registry, beside, found, promised):
    """Pressed with another item before it, so that its search may end while the registry is asked about that one."""
    services.runner._spawn = lambda _search: None
    discovery, proposals = services.discovery, Proposals(services)
    for n in range(MOST_MOMENTS):
        first, qid, title = ItemId(f"Q{20000 + n}"), ItemId(f"Q{30000 + n}"), f"Pressed at moment {n}"
        for item, called in ((first, f"Pressed before it, {n}"), (qid, title)):
            registry.works[item] = RegistryWork(qid=item, title=RegistryText(called), sitelinks=1, creators=(PAINTER,))
        work_id = proposals.made(qid, title, State("not yet", "asking"))
        if promised:
            discovery.keep(work_id)

        outcome, came = beside.at(
            n,
            lambda work_id=work_id: proposals.settled(work_id, found),
            lambda first=first, qid=qid: services.get.start([first, qid], initiated_by=InitiatedBy.WEB_UI, keep=True),
        )

        begun = [work.wikidata_qid for work in discovery.list_candidate_works(outcome.run.id)]
        held = store.circulating_ids_by_qid().get(qid, ())
        if found == "sure":
            assert (len(held), begun) == (1, [first]), f"at moment {n}: held once, and not looked for again"
        else:
            on_record = [work for work in discovery.proposals_of(qid) if discovery.get_candidate_work(work.work_id).keep]
            assert (len(held), len(on_record)) == (0, 1), f"at moment {n}: one promise of it stands"
        # Or every press after this one would have one search more to read, and never come to its last moment.
        discovery.complete_run(outcome.run.id)
        if not came:
            break
    assert 5 < n < MOST_MOMENTS - 1, "it was hardly pressed, or never at its last moment"


@dataclass(frozen=True)
class Item:
    qid: str
    title: str
    #: Its first proposal, or None where it was never proposed.
    work_id: str | None

    def which(self, work_id: str) -> str:
        return "it" if work_id == self.work_id else "a new one"


def ends(found: str):
    return lambda services, item: Proposals(services).settled(item.work_id, found)


def on_its_search(does: str, **how):
    return lambda services, item: getattr(services.discovery, does)(services.discovery.search_about(item.work_id).run_id, **how)


def on_it(does: str, *how):
    return lambda services, item: getattr(services.discovery, does)(item.work_id, *how)


def looked_for_again(services, item: Item):
    services.discovery.start_resolve_run(candidate_work_ids=[item.work_id], initiated_by=InitiatedBy.WEB_UI)


def pressed_elsewhere(*, keep: bool):
    return lambda services, item: services.get.start([item.qid], initiated_by=InitiatedBy.WEB_UI, keep=keep)


def added_by_hand(services, item: Item):
    services.catalogue.add_artwork(title=item.title, wikidata_qid=item.qid)


#: What else may happen to an item, and the states it can happen in: only a search under way can end, and only a
#: proposal be judged. None is an item never proposed.
LOOKED_FOR = tuple(state for state in STATES if state.search in ("asking", "again"))
UNDER_WAY = tuple(state for state in STATES if state.search != "none")
HAPPENS = {
    "its search ends on a sure scan": (ends("sure"), LOOKED_FOR),
    "its search ends in doubt": (ends("doubt"), LOOKED_FOR),
    "its search ends on nothing": (ends("nothing"), LOOKED_FOR),
    "its search breaks": (on_its_search("fail_run", reason="The museum closed."), UNDER_WAY),
    "its search is stopped": (on_its_search("cancel_run"), UNDER_WAY),
    "it is accepted": (on_it("set_verdict", Verdict.ACCEPTED), STATES),
    "it is turned down": (on_it("set_verdict", Verdict.REJECTED), STATES),
    "it is wanted": (on_it("want"), STATES),
    "it is looked for again": (looked_for_again, STATES),
    "it is got elsewhere": (pressed_elsewhere(keep=False), (None, *STATES)),
    "it is kept elsewhere": (pressed_elsewhere(keep=True), (None, *STATES)),
    "it is added by hand": (added_by_hand, (None, *STATES)),
}


class Screen:
    """Presses items one after another, each new and in a state asked for, with something happening to it on another screen."""

    def __init__(self, services, store, registry, *, happens, keep: bool) -> None:
        self.services, self.store, self.registry = services, store, registry
        self.happens, self.keep = happens, keep
        self.proposals, self.serial = Proposals(services), count(20000)

    def item(self, state: State | None) -> Item:
        n = next(self.serial)
        qid, title = ItemId(f"Q{n}"), f"Picture number {n}"
        self.registry.works[qid] = RegistryWork(qid=qid, title=RegistryText(title), sitelinks=1, creators=(PAINTER,))
        return Item(qid, title, None if state is None else self.proposals.made(qid, title, state))

    def press(self, item: Item) -> tuple:
        """What the press of it said: whether it was asked for, or else why not and which proposal is meant."""
        outcome = self.services.get.start([self.item(None).qid, item.qid], initiated_by=InitiatedBy.WEB_UI, keep=self.keep)
        begun = [work.wikidata_qid for work in self.services.discovery.list_candidate_works(outcome.run.id)]
        return begun.count(item.qid), [
            (str(left_out.reason), left_out.asked and item.which(left_out.asked.candidate_work_id))
            for left_out in outcome.skipped
        ]

    def happen(self, item: Item) -> str:
        try:
            self.happens(self.services, item)
        except ServiceError:
            return "refused"
        return "done"

    def left(self, item: Item) -> tuple:
        """All that is on record for it, which is then cleared away: the next item would be read among everything left."""
        discovery = self.services.discovery
        on_record = (
            len(self.store.circulating_ids_by_qid().get(item.qid, ())),
            sorted((item.which(work.id), str(work.verdict), work.keep) for work in discovery._store.list_works_of_item(item.qid)),
            [(item.which(one.work_id), one.under_way, one.to_judge) for one in discovery.proposals_of(item.qid)],
        )
        for run in discovery.list_runs(status=RunStatus.RESOLVING_IMAGES):
            discovery.cancel_run(run.id)
        for work in discovery.works_awaiting_review():
            discovery.set_verdict(work.id, Verdict.REJECTED)
        return on_record

    def one_after_the_other(self, state: State | None) -> tuple[tuple, tuple]:
        """What happens, what the press says and what is on record: with it happening first, and with the press first."""
        first = self.item(state)
        before = self.happen(first), self.press(first), self.left(first)
        then = self.item(state)
        said = self.press(then)
        return before, (self.happen(then), said, self.left(then))


@pytest.mark.parametrize("keep", [True, False], ids=["keep", "get"])
@pytest.mark.parametrize("happening", HAPPENS)
def test_either_order(services, store, registry, beside, happening, keep):
    """A press ends as if what happens beside it came before it or after, whatever the item's state and whenever it happens.

    Another item is pressed before it. The name is short for pytest's sake: a test's folder is
    called by the first 30 letters, and cases that share them all compete for one.
    """
    services.runner._spawn = lambda _search: None
    happens, states = HAPPENS[happening]
    screen = Screen(services, store, registry, happens=happens, keep=keep)
    wrong = []
    for state in states:
        due = screen.one_after_the_other(state)
        for n in range(MOST_MOMENTS):
            item, happened = screen.item(state), []
            said, came = beside.at(
                n,
                lambda item=item, happened=happened: happened.append(screen.happen(item)),
                lambda item=item: screen.press(item),
            )
            saw = *happened, said, screen.left(item)
            if saw not in due:
                wrong.append((state, n, saw, due))
            if not came:
                break
        assert 2 < n < MOST_MOMENTS - 1, "it was hardly pressed, or never at its last moment"
    assert wrong == []


def test_a_scan_found_while_another_item_was_looked_up_is_taken(services, registry, monkeypatch):
    """The newer proposal is still looked for; the older one's search ends on a sure scan as the item before it is asked about."""
    services.runner._spawn = lambda _search: None
    proposals = Proposals(services)
    before, qid, title = ItemId("Q9001"), "Q9000", "Picture number 0"
    older = proposals.made(qid, title, State("nothing", "again"))
    proposals.made(qid, title, State("not yet", "asking"))
    asked = registry.work

    def _work(item):
        if item == before:
            proposals.settled(older, "sure")
        return asked(item)

    monkeypatch.setattr(registry, "work", _work)

    (left_out,) = services.get.start([before, qid], initiated_by=InitiatedBy.WEB_UI, keep=True).skipped

    assert (str(left_out.reason), left_out.asked.candidate_work_id) == ("kept", older)


def test_a_page_never_finds_it_neither_looked_for_nor_waiting(services, beside):
    """Its search ends on a sure scan as the page is read: it was asked for before that, and waits after it."""
    proposals = Proposals(services)
    for n in range(MOST_MOMENTS):
        qid = f"Q{40000 + n}"
        work_id = proposals.made(qid, f"Read at moment {n}", State("not yet", "asking"))

        page, came = beside.at(
            n, lambda work_id=work_id: proposals.settled(work_id, "sure"), lambda qid=qid: services.discovery.asked_for(qid)
        )

        assert page is not None, f"at moment {n}"
        assert page.candidate_work_id == work_id
        if not came:
            break
    assert 0 < n < MOST_MOMENTS - 1, "it was never read, or never at its last moment"


def test_wikidata_need_not_answer_for_what_is_held_or_on_its_way(services, registry):
    """A selection is refused as a whole when it cannot be asked, so one it has nothing to say of must not ask it."""
    services.runner._spawn = lambda _search: None
    proposals = Proposals(services)
    on_its_way = proposals.made("Q9000", "Picture number 0", State("not yet", "asking"))
    services.catalogue.add_artwork(title="Picture number 1", wikidata_qid="Q9001")
    registry.failing = True

    outcome = services.get.start(["Q9000", "Q9001"], initiated_by=InitiatedBy.WEB_UI, keep=True)

    assert [(left_out.qid, str(left_out.reason)) for left_out in outcome.skipped] == [("Q9000", "being_got"), ("Q9001", "held")]
    assert services.discovery.get_candidate_work(on_its_way).keep

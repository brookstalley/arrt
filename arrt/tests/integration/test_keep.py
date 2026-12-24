"""Keeping a work as it is chosen: `POST /api/gets` with `keep`, and `art_discovery` get's twin of it.

A curator who sees a picture and says "I want that one" is done: a Get that asks
to keep accepts what it finds with no second act. What these tests hold is the
two halves of that promise. What Arrt is sure of arrives exactly as an Accept
would have brought it: the same work, history, theme and taste. What it is not
sure of waits in New arrivals, with a reason a client can word, and nothing is ever
kept twice.

Driven through the surfaces, because the claim is about what one press does: a
service-level test would pass with the binding dropping `keep` on the floor.
"""

import contextlib
import json
import threading
import time
from dataclasses import replace

import httpx
import pytest
from fakes import FakeFinder, FakePictures, FakeRegistry, a_detail, a_painting, a_roster, an_image, as_jpeg, take_the_picture_away
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.registry.pictures import SMALL_WIDTH, small_copy_address
from arrt.library.services.kept_scans import KEPT_SCANS_TASK, KEPT_SCANS_THREAD_NAME, LookedOver, start_kept_scans
from arrt.library.services.witness import PictureWitness
from arrt.persistence.discovery_records import InitiatedBy, NotKept, RunKind, RunStatus, Verdict
from arrt.persistence.records import EventKind
from arrt.services.container import Services
from arrt.services.errors import ServiceError
from arrt.services.tasks import TaskBoard

DALI = RegistryCreator(qid=ItemId("Q5577"), name=RegistryText("Salvador Dalí"))
ELEPHANTS = ItemId("Q1003")
SWANS = ItemId("Q1004")
SLEEP = ItemId("Q1005")
NOWHERE = ItemId("Q1006")


#: What every work here looks like, on its page and in the scans the museum holds.
THE_PICTURE = a_painting()
THE_WHOLE = as_jpeg(THE_PICTURE)
A_DETAIL = as_jpeg(a_detail(THE_PICTURE))


def the_file(qid: str) -> CommonsFile:
    """The picture Wikidata names for a work, which its page shows."""
    return CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg")


class EveryPicture(FakePictures):
    """Commons, answering with the one picture for every file but those a test says otherwise of."""

    def __init__(self) -> None:
        super().__init__({})

    def small_copy(self, image):
        self.copies.setdefault(image, THE_WHOLE)
        return super().small_copy(image)


def a_registry_work(qid: str, title: str) -> RegistryWork:
    return RegistryWork(
        qid=ItemId(qid),
        title=RegistryText(title),
        sitelinks=10,
        image=the_file(qid),
        creators=(DALI,),
    )


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(
        works={
            ELEPHANTS: a_registry_work(ELEPHANTS, "The Elephants"),
            SWANS: a_registry_work(SWANS, "Swans Reflecting Elephants"),
            SLEEP: a_registry_work(SLEEP, "Sleep"),
            NOWHERE: a_registry_work(NOWHERE, "A Painting Nobody Has"),
        }
    )


@pytest.fixture
def museum() -> FakeFinder:
    """Holds *The Elephants* surely, *Swans* under nobody's name, and *Sleep* small."""
    return FakeFinder(
        holdings={
            "The Elephants": (an_image("The Elephants"),),
            "Swans Reflecting Elephants": (an_image("Swans Reflecting Elephants", artist=None),),
            "Sleep": (an_image("Sleep", width=300, height=240),),
        },
        preview_bytes=THE_WHOLE,
    )


@pytest.fixture
def commons() -> EveryPicture:
    return EveryPicture()


@pytest.fixture
def bind(
    store,
    discovery_store,
    wall_settings,
    thumbnail_settings,
    settings,
    engine,
    registry,
    museum,
    commons,
    shared_clock,
    shared_ids,
):
    """Build the server over this test's catalogue, again if asked: a second is the process after a restart."""

    def _bind() -> Services:
        bound = Services.bind(
            catalogue=store,
            discovery=discovery_store,
            display_settings=wall_settings,
            thumbnails=thumbnail_settings,
            quality_profile=settings.quality_profile,
            engine=engine,
            discovery_settings=settings.discovery_settings,
            sources=a_roster(museum),
            registry=registry,
            small_pictures=commons,
            now=shared_clock,
            mint_id=shared_ids,
        )
        # Phase 2 on the request's own thread, so a Get has settled by the time
        # the response arrives and each test reads as the curator's one press.
        bound.runner._spawn = lambda work: work()
        return bound

    return _bind


@pytest.fixture
def services(bind) -> Services:
    return bind()


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def press(http, *qids: str, keep: bool = True, theme_id: str | None = None) -> dict:
    return http.post("/api/gets", json={"qids": list(qids), "keep": keep, "theme_id": theme_id}).raise_for_status().json()


def works_of(http, run: dict) -> dict[str, dict]:
    page = http.get(f"/api/runs/{run['run_id']}/candidates").raise_for_status().json()
    return {card["work"]["wikidata_qid"]: card["work"] for card in page["works"]}


def holding(services: Services, qid: str) -> list[str]:
    """Every work in circulation carrying this item."""
    return [
        entry.artwork.id for entry in services.catalogue.list_artworks(limit=100).entries if entry.artwork.wikidata_qid == qid
    ]


class TestAConfirmedFindIsKept:
    def test_one_press_ends_with_the_work_accepted_in_the_theme_its_get_named(self, http, services):
        display = services.display
        display.make_default(display.add_theme(name="All works").id)
        winter = display.add_theme(name="Winter")

        body = press(http, ELEPHANTS, theme_id=winter.id)

        work = works_of(http, body["run"])[ELEPHANTS]
        assert (work["verdict"], work["keep"], work["not_kept_because"]) == ("accepted", True, None)
        assert holding(services, ELEPHANTS) == [work["artwork_id"]]
        assert list(display.theme_work_ids(winter.id)) == [work["artwork_id"]]

    def test_it_leaves_what_an_accept_leaves(self, http, services):
        """The history line, the source to acquire from and the announcement: one acceptance, not a second kind."""
        body = press(http, ELEPHANTS)

        artwork_id = works_of(http, body["run"])[ELEPHANTS]["artwork_id"]
        (event,) = [e for e in services.catalogue.list_events(kinds=[EventKind.ACCEPTED]).events if e.work_id == artwork_id]
        assert (event.run_id, event.detail["kept"]) == (body["run"]["run_id"], True)
        (source,) = services.catalogue.list_sources(artwork_id)
        assert source.is_primary

    def test_a_get_that_does_not_ask_to_keep_waits_for_its_verdict(self, http, services):
        body = press(http, ELEPHANTS, keep=False)

        work = works_of(http, body["run"])[ELEPHANTS]
        assert (work["verdict"], work["keep"], work["not_kept_because"]) == ("pending", False, None)
        assert holding(services, ELEPHANTS) == []


class TestWhatItIsNotSureOfWaitsWithAReason:
    @pytest.mark.parametrize(
        ("qid", "because"),
        [
            pytest.param(SWANS, "doubtful_match", id="the record names no artist"),
            pytest.param(SLEEP, "below_minimum", id="the only scan is small"),
            pytest.param(NOWHERE, "not_found", id="nobody holds it"),
        ],
    )
    def test_it_is_left_in_to_review(self, http, services, qid, because):
        body = press(http, qid)

        work = works_of(http, body["run"])[qid]
        assert (work["verdict"], work["not_kept_because"]) == ("pending", because)
        assert holding(services, qid) == []
        waiting = http.get("/api/runs", params={"awaiting": True}).json()
        assert waiting["awaiting"] == {body["run"]["run_id"]: 1}, "a work promised and not kept is one to tell of"

    def test_a_museum_that_cannot_be_reached_is_said_and_asked_again_at_the_next_start(self, http, services, bind, museum):
        museum.unreachable = True
        body = press(http, ELEPHANTS)
        assert works_of(http, body["run"])[ELEPHANTS]["not_kept_because"] == "not_asked"

        museum.unreachable = False
        bind().reconcile()

        assert works_of(http, body["run"])[ELEPHANTS]["verdict"] == "accepted"

    def test_a_scan_the_curator_turned_down_makes_the_next_one_theirs_to_see(self, http, services, museum):
        body = press(http, SWANS)
        work_id = works_of(http, body["run"])[SWANS]["work_id"]
        (image,) = services.discovery.list_candidate_images(work_id)
        services.discovery.reject_image(image.id)
        museum.holdings["Swans Reflecting Elephants"] = (an_image("Swans Reflecting Elephants", width=6000, height=5000),)

        services.runner.resolve_images(candidate_work_ids=[work_id], initiated_by=InitiatedBy.WEB_UI)

        work = works_of(http, body["run"])[SWANS]
        assert (work["verdict"], work["not_kept_because"]) == ("pending", "turned_down")

    def test_a_curator_accepting_it_by_hand_leaves_no_reason_behind(self, http, services):
        body = press(http, SWANS)
        work_id = works_of(http, body["run"])[SWANS]["work_id"]

        http.post(f"/api/candidates/{work_id}/verdict", json={"verdict": "accepted"}).raise_for_status()

        work = works_of(http, body["run"])[SWANS]
        assert (work["verdict"], work["not_kept_because"]) == ("accepted", None)


class TestItKeepsThePictureThatWasPressed:
    """A detail, a book's cover and a photograph of the room are all confirmed by title and maker, and all large.

    Four of nine real Keeps came back as one of them on 2026-12-24.
    """

    @pytest.fixture
    def scans(self, museum):
        """Give *The Elephants* these scans, each a preview and its size, the best by the old ranking first."""

        def _scans(*given: tuple[bytes | None, int, int]) -> list[str]:
            held = [
                an_image("The Elephants", width=w, height=h, url=f"https://museum.test/{n}") for n, (_, w, h) in enumerate(given)
            ]
            held = [replace(image, preview_url=f"{image.url}/small") for image in held]
            museum.holdings["The Elephants"] = tuple(held)
            museum.previews = {str(image.preview_url): given[n][0] for n, image in enumerate(held)}
            return [image.url for image in held]

        return _scans

    @pytest.fixture
    def pressed(self, http):
        def _pressed() -> dict:
            return works_of(http, press(http, ELEPHANTS)["run"])[ELEPHANTS]

        return _pressed

    def the_scan_taken(self, services, work: dict) -> str:
        (source,) = [source for source in services.catalogue.list_sources(work["artwork_id"]) if source.is_primary]
        return source.url

    def test_a_larger_detail_does_not_win_over_the_whole(self, services, scans, pressed):
        _detail, whole = scans((A_DETAIL, 9000, 7600), (THE_WHOLE, 4500, 3500))

        work = pressed()

        assert work["verdict"] == "accepted"
        assert self.the_scan_taken(services, work) == whole

    def test_among_the_wholes_the_best_is_taken(self, services, scans, pressed):
        _detail, _small, best = scans((A_DETAIL, 9000, 7600), (THE_WHOLE, 2200, 1700), (THE_WHOLE, 9000, 7000))

        assert self.the_scan_taken(services, pressed()) == best

    @pytest.mark.parametrize(
        "other", [pytest.param(A_DETAIL, id="a detail"), pytest.param(as_jpeg(a_painting("the room")), id="something else")]
    )
    def test_with_nothing_but_another_picture_it_waits(self, http, services, scans, pressed, other):
        scans((other, 9000, 7600))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "another_picture")
        assert holding(services, ELEPHANTS) == []

    def test_what_waits_can_be_accepted_by_a_person_who_has_seen_it(self, http, services, scans, pressed):
        scans((A_DETAIL, 9000, 7600))
        work = pressed()

        http.post(f"/api/candidates/{work['work_id']}/verdict", json={"verdict": "accepted"}).raise_for_status()

        assert len(holding(services, ELEPHANTS)) == 1

    def test_a_whole_too_small_does_not_vouch_for_a_large_detail(self, scans, pressed):
        scans((A_DETAIL, 9000, 7600), (THE_WHOLE, 400, 320))

        assert pressed()["not_kept_because"] == "another_picture"

    def test_a_scan_whose_preview_will_not_come_is_not_taken_for_a_match(self, services, scans, pressed):
        scans((None, 9000, 7000))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "not_compared")

    def test_a_picture_commons_will_not_give_leaves_every_scan_to_the_person(self, commons, scans, pressed):
        commons.copies[the_file(ELEPHANTS)] = RegistryUnavailable("down")
        scans((THE_WHOLE, 9000, 7000))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "not_compared")

    def test_a_work_wikidata_has_no_picture_of_is_left_to_the_person(self, registry, scans, pressed):
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], image=None)
        scans((THE_WHOLE, 9000, 7000))

        assert pressed()["not_kept_because"] == "not_compared"

    def test_a_picture_of_the_wrong_shape_for_the_work_vouches_for_nothing(self, registry, scans, pressed):
        """*Whaam!* is recorded 4.06 m wide, and Wikidata's picture of it is of Lichtenstein standing before it."""
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=170.0, width_cm=400.0)
        scans((THE_WHOLE, 9000, 7000))

        assert pressed()["not_kept_because"] == "another_picture"

    def test_a_sculpture_seen_from_elsewhere_is_neither_taken_nor_doubted(self, http, registry, scans, pressed):
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], form=WorkForm.OBJECT, height_cm=180.0, width_cm=60.0)
        scans((as_jpeg(a_painting("from behind")), 9000, 7000))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "not_compared")

    def test_a_sculpture_is_kept_as_it_was_pictured(self, services, registry, scans, pressed):
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], form=WorkForm.OBJECT, height_cm=180.0, width_cm=60.0)
        _elsewhere, as_shown = scans((as_jpeg(a_painting("from behind")), 9000, 7000), (THE_WHOLE, 4500, 3500))

        assert self.the_scan_taken(services, pressed()) == as_shown

    def test_the_picture_is_read_once_for_all_its_scans(self, commons, scans, pressed):
        scans(*[(THE_WHOLE, 9000 - n, 7000) for n in range(5)])

        pressed()

        assert commons.asked == [the_file(ELEPHANTS)]


class TestAWorkWaitingFromBeforeScansWereCompared:
    @pytest.fixture
    def waiting(self, http, services, bind, museum, commons) -> dict:
        """Two scans on record with nothing said of what they show, the detail on offer."""
        detail, whole = (
            replace(an_image("The Elephants", width=w, height=h, url=url), preview_url=f"{url}/small")
            for url, w, h in (("https://museum.test/detail", 9000, 7600), ("https://museum.test/whole", 4500, 3500))
        )
        museum.holdings["The Elephants"] = (detail, whole)
        museum.previews = {str(detail.preview_url): A_DETAIL, str(whole.preview_url): THE_WHOLE}
        commons.copies[the_file(ELEPHANTS)] = RegistryUnavailable("as if nothing compared them")
        run = press(http, ELEPHANTS, keep=False)["run"]
        work = works_of(http, run)[ELEPHANTS]
        assert {image.shows_picture for image in services.discovery.list_candidate_images(work["work_id"])} == {None}
        commons.copies[the_file(ELEPHANTS)] = THE_WHOLE
        services.runner._witness._refused.clear()
        return run

    def test_keep_takes_the_scan_of_the_picture_pressed(self, http, services, waiting):
        assert press(http, ELEPHANTS)["skipped"] == [{"qid": ELEPHANTS, "reason": "kept"}]

        work = works_of(http, waiting)[ELEPHANTS]
        (taken,) = [source.url for source in services.catalogue.list_sources(work["artwork_id"]) if source.is_primary]
        assert taken == "https://museum.test/whole"

    def test_with_the_whole_turned_down_it_goes_on_waiting(self, http, services, waiting):
        work_id = works_of(http, waiting)[ELEPHANTS]["work_id"]
        (whole,) = [image for image in services.discovery.list_candidate_images(work_id) if image.url.endswith("whole")]
        services.discovery.reject_image(whole.id)

        assert press(http, ELEPHANTS)["skipped"] == [{"qid": ELEPHANTS, "reason": "in_review"}]
        assert works_of(http, waiting)[ELEPHANTS]["not_kept_because"] == "another_picture"


class TestAWorkKeptBeforeScansWereCompared:
    """Looked over once in the background, and asked about where its scan seems another picture (`kept_scans.py`)."""

    DETAIL, WHOLE = "https://museum.test/detail", "https://museum.test/whole"

    @pytest.fixture(autouse=True)
    def no_pause(self, services):
        services.kept_scans._pause = 0

    @pytest.fixture
    def kept(self, http, services, museum, commons, monkeypatch):
        """Keep *The Elephants* as an older release did, from the first of these scans, and forget what was compared."""

        def _kept(*pictures: tuple[str, bytes]) -> str:
            scans = [
                replace(an_image("The Elephants", width=9000 - 1000 * n, height=7000, url=url), preview_url=f"{url}/small")
                for n, (url, _) in enumerate(pictures)
            ]
            museum.holdings["The Elephants"] = tuple(scans)
            museum.previews = {f"{url}/small": picture for url, picture in pictures}
            with monkeypatch.context() as before:
                before.setattr(PictureWitness, "shows", lambda *_args, **_kwargs: True)
                work = works_of(http, press(http, ELEPHANTS)["run"])[ELEPHANTS]
            for image in services.discovery.list_candidate_images(work["work_id"]):
                services.kept_scans._store.update_candidate_image(replace(image, shows_picture=None))
            commons.asked.clear()
            return work["artwork_id"]

        return _kept

    def look_over(self, services) -> LookedOver:
        return services.kept_scans.look_over(threading.Event())

    def asked(self, http) -> list[dict]:
        return http.get("/api/today").raise_for_status().json()["scans_to_check"]

    def scans(self, http, artwork_id: str) -> dict[str, dict]:
        question = http.get(f"/api/works/{artwork_id}").raise_for_status().json()["scan_question"]
        listing = http.get(f"/api/candidates/{question['work_id']}/images").raise_for_status().json()
        return {scan["url"]: scan for scan in listing["instances"]}

    def answer(self, http, artwork_id: str, scan: dict) -> dict:
        return http.post(f"/api/works/{artwork_id}/scan", json={"image_id": scan["image_id"]}).raise_for_status().json()

    def test_a_detail_is_asked_about_beside_the_other_scans(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        assert self.asked(http) == []

        assert self.look_over(services) == LookedOver(compared=1, asked=1)

        assert self.asked(http) == [{"artwork_id": artwork_id, "title": "The Elephants"}]
        scans = self.scans(http, artwork_id)
        assert {url: (scan["is_selected"], scan["shows_picture"]) for url, scan in scans.items()} == {
            self.DETAIL: (True, False),
            self.WHOLE: (False, True),
        }
        (primary,) = [source.url for source in services.catalogue.list_sources(artwork_id) if source.is_primary]
        assert primary == self.DETAIL, "asking changes nothing"

    def test_the_whole_picture_is_not_asked_about(self, http, services, kept):
        artwork_id = kept((self.WHOLE, THE_WHOLE))

        assert self.look_over(services) == LookedOver(compared=1)

        assert self.asked(http) == []
        assert http.get(f"/api/works/{artwork_id}").json()["scan_question"] is None

    def test_a_second_pass_asks_commons_nothing_and_the_person_nothing_new(self, http, services, commons, kept):
        kept((self.DETAIL, A_DETAIL))
        self.look_over(services)
        commons.asked.clear()

        assert self.look_over(services) == LookedOver()
        assert commons.asked == []
        assert len(self.asked(http)) == 1

    def test_one_that_could_not_be_compared_is_tried_again_and_not_asked_about(self, http, services, commons, kept):
        kept((self.DETAIL, A_DETAIL))
        # Kept before there was anything to compare with, so its picture was never fetched.
        services.runner._witness._read.clear()
        fetched = services.pictures.find_for("commons", small_copy_address(the_file(ELEPHANTS)), max_edge=SMALL_WIDTH)
        take_the_picture_away(services.pictures.art_root, services.pictures.relative(fetched))
        commons.copies[the_file(ELEPHANTS)] = RegistryUnavailable("down")

        assert self.look_over(services) == LookedOver(waiting=1)
        assert self.asked(http) == []
        commons.copies[the_file(ELEPHANTS)] = THE_WHOLE
        services.runner._witness._refused.clear()
        assert self.look_over(services) == LookedOver(compared=1, asked=1)

    def test_saying_it_is_the_right_one_ends_it(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        self.look_over(services)

        after = self.answer(http, artwork_id, self.scans(http, artwork_id)[self.DETAIL])

        assert after["scan_question"] is None
        assert self.asked(http) == []
        assert self.look_over(services) == LookedOver(), "nor is it asked again"
        assert services.kept_scans._store.list_kept_works_with_a_doubtful_scan() == ()

    def test_another_scan_is_fetched_in_its_place_and_the_question_is_over(self, http, services, kept, monkeypatch):
        asked_for = []
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        self.look_over(services)
        monkeypatch.setattr(
            services.acquisition_queue, "retry", lambda artwork_id, *, source_id: asked_for.append((artwork_id, source_id))
        )

        after = self.answer(http, artwork_id, self.scans(http, artwork_id)[self.WHOLE])

        (whole,) = [source.id for source in services.catalogue.list_sources(artwork_id) if source.url == self.WHOLE]
        assert asked_for == [(artwork_id, whole)]
        assert after["scan_question"] is None

    def test_an_answer_that_cannot_be_acted_on_leaves_the_question(self, http, services, kept, monkeypatch):
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        self.look_over(services)

        def being_fetched(*_args, **_kwargs):
            raise ServiceError("It is being fetched now.")

        monkeypatch.setattr(services.acquisition_queue, "retry", being_fetched)
        whole = self.scans(http, artwork_id)[self.WHOLE]

        assert http.post(f"/api/works/{artwork_id}/scan", json={"image_id": whole["image_id"]}).status_code == 400
        assert len(self.asked(http)) == 1

    def test_a_scan_of_another_work_and_a_work_nobody_asks_about_are_refused(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL))
        early = http.post(f"/api/works/{artwork_id}/scan", json={"image_id": "x"})
        self.look_over(services)
        press(http, SWANS)
        strange = http.post(f"/api/works/{artwork_id}/scan", json={"image_id": "x"})

        assert (early.status_code, strange.status_code) == (400, 404)
        assert len(self.asked(http)) == 1

    def test_a_work_a_person_accepted_after_seeing_it_is_never_asked_about(self, http, services, commons, museum):
        """It waited because nothing could be compared, and they chose the scan by eye."""
        museum.previews = {str(an_image("The Elephants").preview_url): A_DETAIL}
        commons.copies[the_file(ELEPHANTS)] = RegistryUnavailable("down")
        work = works_of(http, press(http, ELEPHANTS)["run"])[ELEPHANTS]
        assert work["not_kept_because"] == "not_compared"
        http.post(f"/api/candidates/{work['work_id']}/verdict", json={"verdict": "accepted"}).raise_for_status()
        commons.copies[the_file(ELEPHANTS)] = THE_WHOLE
        services.runner._witness._refused.clear()

        assert self.look_over(services) == LookedOver()
        assert self.asked(http) == []

    def test_a_pass_cut_short_before_it_asked_is_finished_by_the_next(self, http, services, commons, kept):
        """What a scan shows is written before the question is, so the next pass asks from the record."""
        artwork_id = kept((self.DETAIL, A_DETAIL))
        store = services.kept_scans._store
        (work,) = store.list_kept_works_with_a_doubtful_scan()
        (image,) = store.list_candidate_images(work.id)
        store.update_candidate_image(replace(image, shows_picture=False))

        assert self.look_over(services) == LookedOver(compared=0, asked=1)
        assert [question["artwork_id"] for question in self.asked(http)] == [artwork_id]
        assert commons.asked == []

    def test_a_work_nobody_pressed_keep_on_is_never_looked_over(self, services, kept):
        """It was accepted in New arrivals by a person who saw its scan, before that was written down."""
        kept((self.DETAIL, A_DETAIL))
        store = services.kept_scans._store
        (work,) = store.list_kept_works_with_a_doubtful_scan()
        store.update_candidate_work(replace(work, keep=False))

        assert self.look_over(services) == LookedOver()

    def test_a_scan_that_was_turned_down_cannot_be_chosen(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        self.look_over(services)
        whole = self.scans(http, artwork_id)[self.WHOLE]
        store = services.kept_scans._store
        (image,) = [one for one in store.list_candidate_images(whole["work_id"]) if one.id == whole["image_id"]]
        store.update_candidate_image(replace(image, rejected_at=services.now()))

        assert http.post(f"/api/works/{artwork_id}/scan", json={"image_id": whole["image_id"]}).status_code == 404
        assert len(self.asked(http)) == 1

    def test_an_archived_work_is_not_asked_about(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL))
        self.look_over(services)

        services.catalogue.archive_artwork(artwork_id)

        assert self.asked(http) == []

    def test_a_work_whose_picture_now_comes_from_elsewhere_is_not_asked_about(self, http, services, kept):
        artwork_id = kept((self.DETAIL, A_DETAIL), (self.WHOLE, THE_WHOLE))
        self.look_over(services)
        (whole,) = [source.id for source in services.catalogue.list_sources(artwork_id) if source.url == self.WHOLE]

        services.catalogue.set_primary_source(whole)

        assert self.asked(http) == []

    def test_a_shutdown_stops_the_pass_between_works(self, services, kept):
        kept((self.DETAIL, A_DETAIL))
        stopping = threading.Event()
        stopping.set()

        assert services.kept_scans.look_over(stopping) == LookedOver()

    def test_the_job_runs_reports_to_the_board_and_stops(self, services, kept):
        kept((self.DETAIL, A_DETAIL))
        board = TaskBoard()

        halt = start_kept_scans(services.kept_scans, board=board)
        try:
            deadline = time.monotonic() + 10
            while not services.kept_scans.questions():
                assert time.monotonic() < deadline, "the pass never ran"
                time.sleep(0.01)
        finally:
            halt()

        (reading,) = [reading for reading in board.readings() if reading.task == KEPT_SCANS_TASK]
        assert (reading.title, reading.schedule) == ("Scans already kept", "Every day")
        assert KEPT_SCANS_THREAD_NAME not in {thread.name for thread in threading.enumerate()}


class TestPressedAgain:
    def test_a_held_work_is_skipped(self, http, services):
        press(http, ELEPHANTS)

        assert press(http, ELEPHANTS) == {"run": None, "skipped": [{"qid": ELEPHANTS, "reason": "held"}]}
        assert len(holding(services, ELEPHANTS)) == 1

    def test_a_work_on_its_way_is_kept_when_it_is_found(self, http, services):
        """Pressed first without `keep` and then with it, while the search is still running."""
        searches = []
        services.runner._spawn = searches.append
        first = press(http, ELEPHANTS, SWANS, keep=False)

        again = press(http, ELEPHANTS)
        for search in searches:
            search()

        assert again == {"run": None, "skipped": [{"qid": ELEPHANTS, "reason": "being_got"}]}
        works = works_of(http, first["run"])
        assert {qid: (work["verdict"], work["keep"]) for qid, work in works.items()} == {
            ELEPHANTS: ("accepted", True),
            SWANS: ("pending", False),
        }, "only the work the press was on"
        assert len(holding(services, ELEPHANTS)) == 1

    def test_a_work_waiting_on_a_sure_scan_is_accepted_there(self, http, services):
        first = press(http, ELEPHANTS, keep=False)

        assert press(http, ELEPHANTS) == {"run": None, "skipped": [{"qid": ELEPHANTS, "reason": "kept"}]}
        assert works_of(http, first["run"])[ELEPHANTS]["verdict"] == "accepted"
        assert len(holding(services, ELEPHANTS)) == 1

    def test_a_work_waiting_on_a_doubtful_scan_goes_on_waiting(self, http, services):
        first = press(http, SWANS, keep=False)

        assert press(http, SWANS) == {"run": None, "skipped": [{"qid": SWANS, "reason": "in_review"}]}
        work = works_of(http, first["run"])[SWANS]
        assert (work["verdict"], work["not_kept_because"]) == ("pending", "doubtful_match")

    def test_a_work_waiting_by_name_only_is_left_for_the_curator(self, http, services, propose, add_image):
        """Its title and artist read the same, which is not the curator choosing it: *Untitled* reads the same as *Untitled*."""
        named = propose("The Elephants", proposed_artist="Salvador Dalí")
        add_image(named, confidence=0.95, estimated_width=6000, estimated_height=5000)
        services.discovery.record_resolution(named.id)

        assert press(http, ELEPHANTS)["skipped"] == [{"qid": ELEPHANTS, "reason": "in_review"}]
        assert services.discovery.get_candidate_work(named.id).verdict is Verdict.PENDING

    def test_a_work_the_library_came_to_hold_meanwhile_is_not_held_twice(self, http, services):
        searches = []
        services.runner._spawn = searches.append
        body = press(http, ELEPHANTS)
        services.catalogue.add_artwork(title="The Elephants", wikidata_qid=ELEPHANTS)

        for search in searches:
            search()

        assert works_of(http, body["run"])[ELEPHANTS]["not_kept_because"] == "already_held"
        assert len(holding(services, ELEPHANTS)) == 1


class TestARestartInBetween:
    @pytest.fixture
    def pressed(self, services) -> str:
        """A press whose process died before its search began."""
        services.runner._spawn = lambda _work: None
        return services.get.start([ELEPHANTS, SWANS], initiated_by=InitiatedBy.WEB_UI, keep=True).run.id

    def test_the_next_start_finishes_what_was_asked(self, services, bind, pressed):
        after = bind()

        after.reconcile()

        assert after.discovery.get_run(pressed).status is RunStatus.INTERRUPTED
        works = {work.wikidata_qid: work for work in after.discovery.list_candidate_works(pressed)}
        assert works[ELEPHANTS].verdict is Verdict.ACCEPTED
        assert works[SWANS].not_kept_because is NotKept.DOUBTFUL_MATCH
        (again,) = after.discovery.list_runs(kind=RunKind.RESOLVE)
        assert (again.parent_run_id, again.status) == (pressed, RunStatus.COMPLETED)

    def test_a_press_during_that_second_search_starts_no_third(self, services, bind, pressed):
        after = bind()
        after.runner._spawn = lambda _work: None
        after.reconcile()

        outcome = after.get.start([ELEPHANTS], initiated_by=InitiatedBy.WEB_UI, keep=True)

        assert (outcome.run, [str(skipped.reason) for skipped in outcome.skipped]) == (None, ["being_got"])

    def test_what_was_not_asked_to_be_kept_is_not_searched_again(self, services, bind, museum):
        services.runner._spawn = lambda _work: None
        services.get.start([ELEPHANTS], initiated_by=InitiatedBy.WEB_UI)

        bind().reconcile()

        assert museum.asked == []

    def test_a_get_the_curator_cancelled_is_not_searched_again(self, services, bind, museum, pressed):
        services.runner.cancel(pressed)

        bind().reconcile()

        assert museum.asked == []


def test_taste_counts_a_kept_work_as_one_the_curator_accepted_and_says_how(services, registry, museum):
    """Five paintings chosen by name are five the curator wants; the account of it does not say they reviewed them."""
    titles = {ItemId(f"Q20{n}"): f"Study {n}" for n in range(5)}
    registry.works.update({qid: a_registry_work(qid, title) for qid, title in titles.items()})
    museum.holdings.update({title: (an_image(title),) for title in titles.values()})

    services.get.start(list(titles), initiated_by=InitiatedBy.WEB_UI, keep=True)

    (judgment,) = services.taste.list_affinities()
    assert (judgment.value, str(judgment.sentiment)) == ("Salvador Dalí", "likes")
    assert judgment.rationale == "Accepted 5 of the 5 works by Salvador Dalí decided in review or chosen to keep."


async def test_an_agent_keeps_a_work_as_it_gets_it(server_url, services):
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        started = await session.call_tool("art_discovery", {"action": "get", "qids": [ELEPHANTS, SWANS], "keep": True})
        run_id = json.loads(started.content[0].text)["run_id"]
        status = await session.call_tool("art_discovery", {"action": "status", "run_id": run_id})

    rows = json.loads(status.content[0].text)["works"]["each"]
    assert {row["wikidata_qid"]: (row["verdict"], row["not_kept_because"]) for row in rows} == {
        ELEPHANTS: ("accepted", None),
        SWANS: ("pending", "doubtful_match"),
    }


def test_two_presses_at_once_look_for_the_work_once(services, registry):
    """The second press waits for the first to have started its Get, so it finds the item being got."""
    asked = registry.work
    both = threading.Barrier(2)

    def slow(qid):
        # Lets the two presses meet here if nothing keeps them apart; alone, the first gives up waiting.
        with contextlib.suppress(threading.BrokenBarrierError):
            both.wait(timeout=0.5)
        return asked(qid)

    registry.work = slow
    services.runner._spawn = lambda _work: None
    outcomes = []
    presses = [
        threading.Thread(
            target=lambda: outcomes.append(services.get.start([ELEPHANTS], initiated_by=InitiatedBy.WEB_UI, keep=True))
        )
        for _ in range(2)
    ]
    for thread in presses:
        thread.start()
    for thread in presses:
        thread.join()

    assert len(services.discovery.list_runs(kind=RunKind.GET)) == 1
    assert sorted(len(outcome.skipped) for outcome in outcomes) == [0, 1]


class TestAPageComeBackToSaysHowTheKeepStands:
    """`asked` on the work's page: a Get goes on after the page that started it is left."""

    @staticmethod
    def page(http, qid: str) -> dict:
        return http.get(f"/api/registry/works/{qid}").raise_for_status().json()

    def test_nobody_has_asked(self, http, services):
        assert self.page(http, ELEPHANTS)["asked"] is None

    def test_while_it_is_looked_for_it_names_the_run_and_the_work_in_it(self, http, services):
        held_back = []
        services.runner._spawn = held_back.append
        run = press(http, ELEPHANTS)["run"]

        asked = self.page(http, ELEPHANTS)["asked"]

        followed = http.get(f"/api/runs/{asked['run_id']}").raise_for_status().json()
        assert asked["run_id"] == run["run_id"]
        assert [work["wikidata_qid"] for work in followed["works"] if work["work_id"] == asked["work_id"]] == [ELEPHANTS]
        assert followed["run"]["is_terminal"] is False

    @pytest.mark.parametrize(("qid", "because"), [(SWANS, "doubtful_match"), (NOWHERE, "not_found")])
    def test_what_could_not_be_kept_is_still_named_and_its_run_says_why(self, http, services, qid, because):
        press(http, qid)

        asked = self.page(http, qid)["asked"]

        works = http.get(f"/api/runs/{asked['run_id']}").raise_for_status().json()["works"]
        assert [work["not_kept_because"] for work in works if work["work_id"] == asked["work_id"]] == [because]

    def test_a_second_search_is_the_one_named_while_it_goes_on(self, http, services):
        """A re-search of a Get's work is a run of its own, and the first has ended."""
        first = press(http, NOWHERE)["run"]["run_id"]
        asked = self.page(http, NOWHERE)["asked"]
        services.runner._spawn = lambda work: None
        again = services.runner.resolve_images(candidate_work_ids=[asked["work_id"]], initiated_by=InitiatedBy.WEB_UI)

        assert self.page(http, NOWHERE)["asked"] == {"run_id": again.id, "work_id": asked["work_id"]}
        assert again.id != first

    def test_a_work_kept_is_held_and_no_longer_asked_for(self, http, services):
        press(http, ELEPHANTS)

        page = self.page(http, ELEPHANTS)

        assert (page["held_artwork_ids"], page["asked"]) == (holding(services, ELEPHANTS), None)

    def test_one_the_curator_turned_down_is_not_asked_for(self, http, services):
        press(http, SWANS)
        services.discovery.set_verdict(self.page(http, SWANS)["asked"]["work_id"], Verdict.REJECTED)

        assert self.page(http, SWANS)["asked"] is None

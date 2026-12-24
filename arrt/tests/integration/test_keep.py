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
import logging
import threading
from dataclasses import replace
from datetime import datetime, timedelta

import httpx
import pytest
from fakes import FakeCommons, FakeFinder, FakePictures, FakeRegistry, a_detail, a_painting, a_roster, an_image, as_jpeg
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arrt.library.forms import WorkForm
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryUnavailable, RegistryWork
from arrt.library.services.discovery import ASKED_AGAIN_AFTER
from arrt.library.services.scheduler import ASKED_AGAIN_PER_PASS, PassResult
from arrt.persistence.discovery_records import InitiatedBy, NotKept, ResolutionStatus, RunKind, RunStatus, Verdict
from arrt.persistence.records import EventKind
from arrt.services.container import Services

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
def finders(museum) -> tuple[FakeFinder, ...]:
    """The museums asked."""
    return (museum,)


@pytest.fixture
def bind(
    store,
    discovery_store,
    wall_settings,
    thumbnail_settings,
    settings,
    engine,
    registry,
    finders,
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
            sources=a_roster(*finders),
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

    def test_a_whole_too_small_does_not_vouch_for_a_large_detail(self, http, services, scans, pressed):
        """The best copy of the picture is small, which is said; the large detail is not taken for it."""
        _detail, whole = scans((A_DETAIL, 9000, 7600), (THE_WHOLE, 400, 320))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "below_minimum")
        assert holding(services, ELEPHANTS) == []
        card = http.get(f"/api/candidates/{work['work_id']}").raise_for_status().json()
        assert (card["shown"]["url"], card["shown_is_on_offer"]) == (whole, False), "the picture that the words are about"

    @pytest.mark.parametrize(
        ("small", "because"),
        [
            pytest.param(THE_WHOLE, "below_minimum", id="the picture"),
            pytest.param(A_DETAIL, "another_picture", id="a detail of it"),
            pytest.param(None, "not_compared", id="nobody could look"),
        ],
    )
    def test_a_small_copy_is_the_best_there_is_only_where_it_shows_the_picture(self, scans, pressed, small, because):
        scans((small, 400, 320))

        assert pressed()["not_kept_because"] == because

    def test_a_large_scan_nobody_could_compare_may_be_the_picture_so_the_small_one_is_not_the_best(self, scans, pressed):
        scans((None, 9000, 7000), (THE_WHOLE, 400, 320))

        assert pressed()["not_kept_because"] == "not_compared"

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
        """*Whaam!* is recorded 4.06 m wide, and Wikidata's picture of it is of Lichtenstein standing before it.

        Or the size is the wrong one of the two, so the scan is not called another picture either.
        """
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=170.0, width_cm=400.0)
        scans((THE_WHOLE, 9000, 7000))

        work = pressed()

        assert (work["verdict"], work["not_kept_because"]) == ("pending", "not_compared")

    def test_with_its_sides_swapped_on_wikidata_a_detail_is_not_put_before_the_whole(self, http, registry, scans, pressed):
        """A tall detail has the shape the size gives, and the whole has not: neither says anything, and the larger leads."""
        registry.works[ELEPHANTS] = replace(registry.works[ELEPHANTS], height_cm=90.0, width_cm=70.0)
        whole, _detail = scans((THE_WHOLE, 9000, 7000), (as_jpeg(a_painting().crop((0, 0, 544, 700))), 5440, 7000))

        work = pressed()

        listed = http.get(f"/api/candidates/{work['work_id']}/images").json()["instances"]
        assert [scan["shows_picture"] for scan in listed] == [None, None]
        assert listed[0]["url"] == whole

    def test_what_settled_each_scan_is_in_the_log(self, scans, pressed, caplog):
        whole, detail, unseen = scans((THE_WHOLE, 9000, 7000), (A_DETAIL, 9000, 7600), (None, 9000, 7000))

        with caplog.at_level(logging.INFO):
            pressed()

        lines = [record for record in caplog.records if getattr(record, "event", None) == "likeness.compared"]
        assert {line.image_url: (line.qid, line.shows_picture, line.reason) for line in lines} == {
            whole: (ELEPHANTS, True, "lies_over"),
            detail: (ELEPHANTS, False, "unlike"),
            unseen: (ELEPHANTS, None, "no_preview"),
        }
        assert len(lines) == 3, "once a scan"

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

    @pytest.mark.parametrize(("turned_down", "became"), [(False, None), (True, NotKept.ANOTHER_PICTURE)])
    def test_what_became_of_it_is_in_the_log(self, http, services, waiting, caplog, turned_down, became):
        work_id = works_of(http, waiting)[ELEPHANTS]["work_id"]
        if turned_down:
            (whole,) = [image for image in services.discovery.list_candidate_images(work_id) if image.url.endswith("whole")]
            services.discovery.reject_image(whole.id)

        with caplog.at_level(logging.INFO):
            press(http, ELEPHANTS)

        settled = [record for record in caplog.records if getattr(record, "event", None) == "keep.settled"]
        assert [(line.work_title, line.not_kept_because) for line in settled] == [("The Elephants", became)]


class TestAScanAPersonChose:
    """Choosing a scan and keeping its work are both the person's acts, so nothing swaps the one or holds back the other."""

    SCANS = {  # noqa: RUF012 -- read, never written
        "whole": (THE_WHOLE, 9000, 7000),
        "detail": (A_DETAIL, 5000, 4200),
        "unseen": (None, 5000, 3900),
        "small": (THE_WHOLE, 400, 311),
    }

    @pytest.fixture
    def waiting(self, http, museum):
        """*The Elephants* in New arrivals on these scans, the first of them on offer."""

        def _waiting(*names: str) -> str:
            held = [self.scan(name) for name in names]
            museum.holdings["The Elephants"] = tuple(held)
            museum.previews |= {str(image.preview_url): self.SCANS[name][0] for name, image in zip(names, held, strict=True)}
            return works_of(http, press(http, ELEPHANTS, keep=False)["run"])[ELEPHANTS]["work_id"]

        return _waiting

    def scan(self, name: str):
        _, width, height = self.SCANS[name]
        url = f"https://museum.test/{name}"
        return replace(an_image("The Elephants", width=width, height=height, url=url), preview_url=f"{url}/small")

    def scans(self, http, work_id: str) -> dict[str, dict]:
        listing = http.get(f"/api/candidates/{work_id}/images").raise_for_status().json()
        return {scan["url"].rsplit("/", 1)[1]: scan for scan in listing["instances"]}

    def on_offer(self, http, work_id: str) -> str:
        (name,) = [name for name, scan in self.scans(http, work_id).items() if scan["is_selected"]]
        return name

    def choose(self, http, work_id: str, name: str, **body: object) -> None:
        image_id = self.scans(http, work_id)[name]["image_id"]
        http.post(f"/api/candidate-images/{image_id}/select", json=body).raise_for_status()

    def taken(self, services, work_id: str) -> str | None:
        artwork_id = services.discovery.get_candidate_work(work_id).artwork_id
        if artwork_id is None:
            return None
        (source,) = [source for source in services.catalogue.list_sources(artwork_id) if source.is_primary]
        return source.url.rsplit("/", 1)[1]

    @pytest.mark.parametrize("chosen", ["detail", "unseen", "small"])
    def test_keep_takes_the_scan_they_chose_and_no_other(self, http, services, waiting, chosen):
        work_id = waiting("whole", chosen)
        assert self.on_offer(http, work_id) == "whole"
        self.choose(http, work_id, chosen)

        assert press(http, ELEPHANTS)["skipped"] == [{"qid": ELEPHANTS, "reason": "kept"}]

        assert self.taken(services, work_id) == chosen

    async def test_a_scan_chosen_through_an_agent_is_as_much_theirs(self, http, server_url, services, waiting):
        work_id = waiting("whole", "detail")
        image_id = self.scans(http, work_id)["detail"]["image_id"]

        async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()
            await session.call_tool("art_review", {"action": "set_canonical", "image_id": image_id})
            await session.call_tool("art_discovery", {"action": "get", "qids": [ELEPHANTS], "keep": True})

        assert self.taken(services, work_id) == "detail"

    def test_a_second_search_leaves_their_choice_on_offer(self, http, services, museum, waiting):
        work_id = waiting("detail", "unseen")
        self.choose(http, work_id, "unseen")
        museum.holdings["The Elephants"] = (self.scan("whole"),)

        services.runner.resolve_images(candidate_work_ids=[work_id], initiated_by=InitiatedBy.WEB_UI)

        assert set(self.scans(http, work_id)) == {"detail", "unseen", "whole"}, "what it found is there to choose"
        assert self.on_offer(http, work_id) == "unseen"

    def test_a_search_under_way_when_they_keep_it_ends_on_the_scan_they_chose(self, http, services, museum, waiting):
        work_id = waiting("detail", "unseen")
        self.choose(http, work_id, "unseen")
        museum.holdings["The Elephants"] = (self.scan("whole"),)
        searches = []
        services.runner._spawn = searches.append
        services.runner.resolve_images(candidate_work_ids=[work_id], initiated_by=InitiatedBy.WEB_UI)
        services.discovery._store.update_candidate_work(
            replace(services.discovery.get_candidate_work(work_id), keep=True, resolution_status=ResolutionStatus.PENDING)
        )

        for search in searches:
            search()

        assert self.taken(services, work_id) == "unseen"

    def test_wanting_a_better_one_gives_the_choice_up(self, http, services, museum, waiting):
        """`wanted` says that no scan held is one they would accept, so the search asked for next offers the best there is."""
        work_id = waiting("detail", "unseen")
        self.choose(http, work_id, "unseen")
        http.post(f"/api/candidates/{work_id}/want", json={}).raise_for_status()
        museum.holdings["The Elephants"] = (self.scan("detail"),)

        services.runner.resolve_images(candidate_work_ids=[work_id], initiated_by=InitiatedBy.WEB_UI)

        assert self.on_offer(http, work_id) == "unseen", "not compared goes before one that seems a detail"
        assert press(http, ELEPHANTS)["skipped"] == [{"qid": ELEPHANTS, "reason": "in_review"}]
        assert services.discovery.get_candidate_work(work_id).not_kept_because is NotKept.NOT_COMPARED

    def test_what_is_offered_after_theirs_is_turned_down_is_not_theirs(self, http, services, waiting):
        work_id = waiting("detail", "unseen")
        self.choose(http, work_id, "unseen")
        chosen = services.discovery.get_candidate_image(self.scans(http, work_id)["unseen"]["image_id"])
        assert chosen.selected_by_person

        http.post(f"/api/candidate-images/{chosen.id}/reject").raise_for_status()

        (offered,) = [image for image in services.discovery.list_candidate_images(work_id) if image.is_selected]
        assert (offered.url, offered.selected_by_person) == ("https://museum.test/detail", False)

    @pytest.mark.parametrize(("chosen_first", "kept"), [(False, None), (True, "detail")])
    def test_a_scan_put_back_is_theirs_only_if_it_was_before(self, http, services, waiting, chosen_first, kept):
        """Taking back a Keep of another scan in New arrivals selects the one that was there: that is not choosing it."""
        work_id = waiting("detail", "unseen")
        if chosen_first:
            self.choose(http, work_id, "detail")
        self.choose(http, work_id, "unseen")
        self.choose(http, work_id, "detail", put_back=True)
        assert self.on_offer(http, work_id) == "detail"

        press(http, ELEPHANTS)

        assert self.taken(services, work_id) == kept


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


class TestAMuseumThatCouldNotBeAsked:
    """It may hold what the others lack, so the work is not settled; the person is told what is known and what happens next."""

    @pytest.fixture
    def busy(self) -> FakeCommons:
        return FakeCommons(unreachable=True, preview_bytes=THE_WHOLE)

    @pytest.fixture
    def finders(self, museum, busy):
        return (museum, busy)

    @pytest.fixture
    def pressed(self, http):
        def _pressed(qid: str = NOWHERE) -> str:
            return press(http, qid)["run"]["run_id"]

        return _pressed

    def work(self, http, run_id: str) -> dict:
        (work,) = works_of(http, {"run_id": run_id}).values()
        return work

    def passes(self, services, clock, after: timedelta) -> PassResult:
        """The scheduler's next pass once so much time has gone by."""
        clock.advance(after)
        return services.scheduler.run_pass()["keeps"]

    def test_a_small_copy_of_the_picture_is_told_of_though_it_could_not_be_asked(self, http, services, pressed):
        run_id = pressed(SLEEP)

        work = self.work(http, run_id)
        assert (work["verdict"], work["not_kept_because"]) == ("pending", "below_minimum")
        card = http.get(f"/api/candidates/{work['work_id']}").raise_for_status().json()
        assert (card["shown"]["width"], card["shown"]["height"], card["shown"]["shows_picture"]) == (300, 240, True)
        run = http.get(f"/api/runs/{run_id}").raise_for_status().json()["run"]
        assert run["status"] == "completed", "something is known of whether it exists"

    def test_that_copy_can_be_kept_anyway(self, http, services, pressed):
        work = self.work(http, pressed(SLEEP))
        card = http.get(f"/api/candidates/{work['work_id']}").raise_for_status().json()

        http.post(f"/api/candidate-images/{card['shown']['image_id']}/select", json={}).raise_for_status()
        http.post(f"/api/candidates/{work['work_id']}/verdict", json={"verdict": "accepted"}).raise_for_status()

        (artwork_id,) = holding(services, SLEEP)
        (source,) = services.catalogue.list_sources(artwork_id)
        assert source.is_primary
        assert not services.discovery.kept_works_unsettled(), "nothing goes on looking for it"

    @pytest.mark.parametrize("small", [A_DETAIL, None], ids=["a detail", "one nobody could compare"])
    def test_a_small_scan_not_known_to_show_the_picture_is_not_a_copy_found(self, http, services, museum, pressed, small):
        """So the work waits with no scan, and is one the busy museum is asked about again."""
        museum.preview_bytes = small

        work = self.work(http, pressed(SLEEP))

        assert (work["not_kept_because"], work["not_asked_of"]) == ("not_asked", ["commons"])
        assert work["asked_again_at"] is not None
        assert not services.discovery.list_candidate_images(work["work_id"])

    @pytest.mark.parametrize(
        ("file", "said"),
        [
            pytest.param("Sleep%2C_by_Dal%C3%AD.jpg", "below_minimum", id="the very file"),
            pytest.param("Sleep_in_its_room.jpg", "not_asked", id="another file"),
        ],
    )
    def test_the_small_file_the_page_showed_is_a_copy_though_the_recorded_size_disagrees(
        self, http, registry, museum, pressed, file, said
    ):
        """Its sides are entered the wrong way round, as *The Badminton Game*'s are, so no scan can be measured by it."""
        registry.works[SLEEP] = replace(
            registry.works[SLEEP],
            image=CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Sleep%2C%20by%20Dal%C3%AD.jpg"),
            height_cm=183.5,
            width_cm=122.0,
        )
        address = f"https://upload.wikimedia.org/wikipedia/commons/0/02/{file}"
        beside = replace(an_image("Sleep", width=320, height=256), url="https://example.org/a-larger-one.jpg")
        museum.holdings["Sleep"] = (beside, replace(an_image("Sleep", width=300, height=240), url=address))

        work = self.work(http, pressed(SLEEP))

        assert (work["not_kept_because"], work["verdict"]) == (said, "pending")
        if said == "below_minimum":
            shown = http.get(f"/api/candidates/{work['work_id']}").raise_for_status().json()["shown"]
            assert (shown["url"], shown["shows_picture"]) == (
                address,
                None,
            ), "the copy spoken of, and still no scan to accept unseen"

    def test_it_is_named_and_so_is_when_it_is_asked_again(self, http, services, pressed, shared_clock):
        before = shared_clock()

        work = self.work(http, pressed())

        assert (work["not_kept_because"], work["not_asked_of"]) == ("not_asked", ["commons"])
        due = datetime.fromisoformat(work["asked_again_at"]) - before
        assert timedelta(minutes=10) <= due < timedelta(minutes=11)

    def test_a_museum_that_said_how_long_to_leave_it_is_left_so_long(self, http, services, busy, pressed, shared_clock):
        busy.asks_to_wait = timedelta(minutes=45)
        before = shared_clock()

        due = datetime.fromisoformat(self.work(http, pressed())["asked_again_at"]) - before

        assert timedelta(minutes=45) <= due < timedelta(minutes=46)
        assert self.passes(services, shared_clock, timedelta(minutes=40)) == PassResult()

    def test_one_that_wants_longer_than_can_be_promised_is_left_to_the_person(self, http, busy, pressed):
        busy.asks_to_wait = timedelta(days=2)

        work = self.work(http, pressed())

        assert (work["not_asked_of"], work["asked_again_at"]) == (["commons"], None)

    def test_it_is_asked_again_when_it_was_said_to_be_and_what_it_has_is_kept(self, http, services, busy, pressed, shared_clock):
        run_id = pressed()
        asked = list(busy.asked)
        assert self.passes(services, shared_clock, timedelta(minutes=8)) == PassResult()
        assert busy.asked == asked, "not before"
        busy.unreachable = False
        busy.holdings["A Painting Nobody Has"] = (an_image("A Painting Nobody Has", provider="commons"),)

        assert self.passes(services, shared_clock, timedelta(minutes=3)) == PassResult(due=1, started=1)

        work = self.work(http, run_id)
        assert (work["verdict"], work["not_asked_of"], work["asked_again_at"]) == ("accepted", [], None)

    def test_one_that_waits_with_a_small_copy_is_theirs_to_judge_and_is_not_searched_for_again(
        self, http, bind, services, busy, pressed, shared_clock
    ):
        """Not by the server's own clock, nor when it starts: what they are looking at is not taken from under them."""
        run_id = pressed(SLEEP)
        assert self.work(http, run_id)["asked_again_at"] is None
        busy.unreachable = False
        busy.holdings["Sleep"] = (an_image("Sleep", provider="commons", url="https://museum.test/large"),)
        asked = list(busy.asked)

        assert self.passes(services, shared_clock, timedelta(hours=7)) == PassResult()
        bind().reconcile()

        assert busy.asked == asked
        assert self.work(http, run_id)["not_kept_because"] == "below_minimum"

    def test_it_is_asked_so_many_times_and_then_no_more_is_promised(self, http, services, busy, pressed, shared_clock):
        run_id = pressed()
        for _ in range(len(ASKED_AGAIN_AFTER)):
            assert self.work(http, run_id)["asked_again_at"] is not None
            assert self.passes(services, shared_clock, timedelta(hours=7)).started == 1

        assert self.work(http, run_id)["asked_again_at"] is None
        assert len(ASKED_AGAIN_AFTER) == 3
        work = self.work(http, run_id)
        assert (work["not_kept_because"], work["not_asked_of"]) == ("not_asked", ["commons"])
        assert self.passes(services, shared_clock, timedelta(days=30)) == PassResult()

    def test_a_museum_that_has_answered_since_is_no_longer_named(self, http, services, busy, pressed, shared_clock):
        run_id = pressed()
        busy.unreachable, busy.holdings = False, {"A Painting Nobody Has": ()}

        self.passes(services, shared_clock, timedelta(minutes=11))

        work = self.work(http, run_id)
        assert (work["not_kept_because"], work["not_asked_of"], work["asked_again_at"]) == ("not_found", [], None)

    def test_a_person_who_has_it_looked_for_again_starts_the_count_afresh(self, http, services, pressed, shared_clock):
        run_id = pressed()
        for _ in range(len(ASKED_AGAIN_AFTER)):
            self.passes(services, shared_clock, timedelta(hours=7))
        assert self.work(http, run_id)["asked_again_at"] is None

        http.post("/api/runs/resolve", json={"work_ids": [self.work(http, run_id)["work_id"]]}).raise_for_status()

        assert self.work(http, run_id)["asked_again_at"] is not None

    def test_while_it_is_asked_again_nothing_is_promised_for_later(self, http, services, pressed, shared_clock):
        run_id = pressed()
        services.runner._spawn = lambda _work: None

        assert self.passes(services, shared_clock, timedelta(minutes=11)).started == 1

        assert self.work(http, run_id)["asked_again_at"] is None
        assert self.passes(services, shared_clock, timedelta(hours=1)) == PassResult(), "one search of it at a time"

    @pytest.mark.parametrize("act", ["want", "verdict"])
    def test_once_the_person_has_answered_nobody_asks_again(self, http, services, busy, pressed, shared_clock, act):
        run_id = pressed()
        work_id = self.work(http, run_id)["work_id"]
        body = {"verdict": "rejected"} if act == "verdict" else {}
        http.post(f"/api/candidates/{work_id}/{act}", json=body).raise_for_status()
        asked = list(busy.asked)

        assert self.work(http, run_id)["asked_again_at"] is None
        assert self.passes(services, shared_clock, timedelta(hours=1)) == PassResult()
        assert busy.asked == asked

    @pytest.mark.parametrize("qid", [NOWHERE, SLEEP])
    def test_a_get_that_does_not_ask_to_keep_promises_nothing(self, http, services, shared_clock, qid):
        run_id = press(http, qid, keep=False)["run"]["run_id"]

        work = self.work(http, run_id)
        assert (work["not_kept_because"], work["not_asked_of"], work["asked_again_at"]) == (None, [], None)
        assert not services.discovery.list_candidate_images(work["work_id"])
        assert self.passes(services, shared_clock, timedelta(hours=1)) == PassResult()

    def test_many_that_wait_for_it_are_asked_about_a_few_at_a_time(self, http, services, registry, busy, shared_clock):
        """A museum that has just asked to be left alone is not met by everything at once when it is back."""
        qids = [ItemId(f"Q30{n}") for n in range(ASKED_AGAIN_PER_PASS + 1)]
        registry.works.update({qid: a_registry_work(qid, f"Study {qid}") for qid in qids})
        for qid in qids:
            press(http, qid)

        first = self.passes(services, shared_clock, timedelta(minutes=11))
        second = self.passes(services, shared_clock, timedelta(minutes=5))

        assert (first.due, first.started) == (ASKED_AGAIN_PER_PASS + 1, ASKED_AGAIN_PER_PASS)
        assert (second.due, second.started) == (1, 1)

    async def test_an_agent_is_told_which_museum_and_when(self, server_url, services):
        async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()
            started = await session.call_tool("art_discovery", {"action": "get", "qids": [NOWHERE], "keep": True})
            run_id = json.loads(started.content[0].text)["run_id"]
            status = await session.call_tool("art_discovery", {"action": "status", "run_id": run_id})

        (row,) = json.loads(status.content[0].text)["works"]["each"]
        (work,) = services.discovery.list_candidate_works(run_id)
        assert row["not_asked_of"] == ["commons"]
        assert datetime.fromisoformat(row["asked_again_at"]) == work.asked_again_at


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

"""A better scan of a work already held, through the running server: looked for, compared, taken, gone back from.

The museums are fakes that hold what a test gives them, their previews are painted
pictures, so the comparing is the real one, and what they serve is fetched by the real
acquisition service through the container's own queue. The queue's passes are run by the
test, one at a time, so nothing is waited for but the search's own threads.
"""

import json
import time
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from async_http import request
from fakes import FakeRegistry, a_detail, a_painting, a_roster, an_image, as_jpeg
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

from arrt.library.discovery.images import FoundImage, ImageQuery, ImageSearchFailure
from arrt.library.facade import PlayableWork
from arrt.library.registry import ItemId, RegistryCreator, RegistryText, RegistryWork
from arrt.library.services import better_scans as module
from arrt.persistence.records import AcquisitionMethod, FetchStatus, MatMethod, RightsStatus, SourceClass
from arrt.services.container import Services

SWANS = ItemId("Q1006")
BILLE = RegistryCreator(qid=ItemId("Q5001"), name=RegistryText("Ejler Bille"))

#: The one picture every honest scan here is of.
PICTURE = a_painting("swans", width=1200, height=900)


def _scan(width: int, picture: Image.Image = PICTURE) -> bytes:
    return as_jpeg(picture.resize((width, round(width * picture.height / picture.width))))


class Museum:
    """An image source holding what it is given, with a painted preview of each."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.holds: list[FoundImage] = []
        self.previews: dict[str, bytes] = {}
        self.asked = 0
        self.fails = False

    def offer(self, width: int, *, preview: bytes | None = None, from_registry: bool = False, name: str = "swans") -> FoundImage:
        found = an_image(
            "Swans",
            artist="Ejler Bille",
            width=width,
            height=round(width * 0.75),
            provider=self.provider,
            url=f"https://{self.provider}.example/{name}/{width}.jpg",
        )
        found = replace(
            found,
            from_registry=from_registry,
            acquisition_method=AcquisitionMethod.DIRECT_HTTP,
            preview_url=f"https://{self.provider}.example/{name}/{width}/preview.jpg",
        )
        self.holds.append(found)
        self.previews[found.preview_url or ""] = _scan(600) if preview is None else preview
        return found

    def find_images(self, query: ImageQuery) -> Sequence[FoundImage]:
        self.asked += 1
        if self.fails:
            raise ImageSearchFailure(f"{self.provider} is down")
        return tuple(self.holds)

    def fetch_preview(self, url: str) -> bytes | None:
        return self.previews.get(url)


@pytest.fixture
def registry() -> FakeRegistry:
    return FakeRegistry(works={SWANS: RegistryWork(qid=SWANS, title=RegistryText("Swans"), sitelinks=3, creators=(BILLE,))})


@pytest.fixture
def smk() -> Museum:
    return Museum("smk")


@pytest.fixture
def commons() -> Museum:
    return Museum("commons")


@pytest.fixture
def served() -> dict[str, bytes]:
    """What each address serves when it is fetched; one that is not here refuses."""
    return {}


@pytest.fixture
def clock():
    class Clock:
        at = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

        def __call__(self) -> datetime:
            Clock.at += timedelta(seconds=1)
            return Clock.at

    return Clock()


@pytest.fixture
def services(
    store, discovery_store, wall_settings, thumbnail_settings, settings, engine, registry, kept, smk, commons, served, clock,
    shared_ids,
):  # fmt: skip
    from arrt.library.acquisition.direct import HttpRefused

    @contextmanager
    def open_stream(url: str):
        if url not in served:
            raise HttpRefused(404, "gone")
        yield iter([served[url]])

    return Services.bind(
        catalogue=store,
        discovery=discovery_store,
        display_settings=wall_settings,
        thumbnails=thumbnail_settings,
        quality_profile=settings.quality_profile,
        engine=engine,
        discovery_settings=settings.discovery_settings,
        sources=a_roster(smk, commons),
        registry=registry,
        kept=kept,
        open_stream=open_stream,
        resolve=lambda _host: ["93.184.216.34"],
        now=clock,
        mint_id=shared_ids,
    )


@pytest.fixture
def held(services, settings):
    """Swans, held at 1000 px from a gallery, matched to Wikidata, with a mat somebody chose."""
    return hold(services, settings)


def hold(
    services, settings, *, width: int = 1000, status: FetchStatus | None = FetchStatus.OK, qid: ItemId | None = SWANS
) -> str:
    catalogue = services.catalogue
    work = catalogue.add_artwork(title="Swans", artist_id=catalogue.add_artist(name="Ejler Bille").id, wikidata_qid=qid)
    source = catalogue.add_source(
        artwork_id=work.id,
        url="https://gallery.example/swans.jpg",
        provider="gallery",
        source_class=SourceClass.CONTEMPORARY_WEB,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP,
        rights_status=RightsStatus.UNKNOWN,
        is_primary=True,
    )
    path = settings.art_root / "raw" / f"{work.id}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_scan(width))
    catalogue.record_original(
        artwork_id=work.id,
        source_id=source.id,
        path=str(path.relative_to(settings.art_root)),
        width=width,
        height=round(width * 0.75),
        byte_size=path.stat().st_size,
        content_hash="the-first",
        fetch_status=status,
    )
    catalogue.record_mat_color(artwork_id=work.id, hex_rgb="#c8b08a", method=MatMethod.MANUAL)
    services.preparation.prepare(work.id)
    return work.id


async def call(server_url: str, tool: str, **arguments) -> tuple[dict, bool]:
    async with streamable_http_client(f"{server_url}/mcp") as (read, write, _), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(tool, arguments)
    return json.loads(result.content[0].text), bool(result.isError)


async def _ask(server_url: str, method: str, path: str, **kwargs) -> httpx.Response:
    return await request(method, f"{server_url}/api/works/{path}", **kwargs)


async def _looked(server_url: str, artwork_id: str) -> dict:
    """The search, begun and waited for."""
    (await _ask(server_url, "POST", f"{artwork_id}/better-scans")).raise_for_status()
    deadline = time.monotonic() + 15
    while True:
        said = (await _ask(server_url, "GET", f"{artwork_id}/better-scans")).json()
        if said["state"] != "looking":
            return said
        assert time.monotonic() < deadline, "the search never ended"


# -- looking ---------------------------------------------------------------------------


async def test_a_museums_bigger_scan_of_the_same_picture_can_be_taken_on_one_press(server_url, held, smk):
    smk.offer(3000)

    said = await _looked(server_url, held)

    assert said["state"] == "looked"
    (scan,) = said["scans"]
    assert (scan["provider"], scan["width"], scan["same_picture"], scan["needs_comparing"]) == ("smk", 3000, True, False)
    assert scan["progress"] == "offered"


async def test_a_file_found_through_the_works_item_waits_for_the_curators_eye(server_url, held, commons):
    """Anybody can put one there, and its record is the item's own words, so nothing compared a holder's."""
    commons.offer(3000, from_registry=True)

    (scan,) = (await _looked(server_url, held))["scans"]

    assert (scan["same_picture"], scan["needs_comparing"]) == (True, True)


async def test_a_scan_not_a_fifth_bigger_is_not_offered_and_one_just_over_is(server_url, held, smk):
    smk.offer(1199)
    smk.offer(1200)

    said = await _looked(server_url, held)

    assert [scan["width"] for scan in said["scans"]] == [1200]
    assert said["left_out"] == 0


@pytest.mark.parametrize(
    ("method", "size"),
    [(AcquisitionMethod.DEZOOMIFY, (4521, 3391)), (AcquisitionMethod.DIRECT_HTTP, (8192, 6144))],
    ids=["tiles halve", "a file is reduced"],
)
async def test_a_scan_past_the_ceiling_is_offered_at_the_size_it_would_come_at(server_url, held, smk, method, size):
    smk.holds.append(replace(smk.offer(9043), acquisition_method=method))
    smk.holds.pop(0)

    (scan,) = (await _looked(server_url, held))["scans"]

    assert (scan["width"], scan["height"]) == size


async def test_a_scan_is_worth_taking_by_the_size_it_would_come_at(server_url, services, settings, smk):
    """9,043 px of tiles come at 4,521: a fifth more than 3,700, and not than 3,800."""
    smk.holds.append(replace(smk.offer(9043), acquisition_method=AcquisitionMethod.DEZOOMIFY))
    smk.holds.pop(0)

    offered = {width: (await _looked(server_url, hold(services, settings, width=width)))["scans"] for width in (3700, 3800)}

    assert [len(offered[3700]), len(offered[3800])] == [1, 0]


async def test_a_bigger_picture_of_something_else_is_left_out_and_counted(server_url, held, smk):
    smk.offer(5000, preview=as_jpeg(a_detail(PICTURE)), name="a-detail")
    smk.offer(4000, preview=as_jpeg(a_painting("another picture", width=1200, height=900)), name="another")
    smk.offer(3000)

    said = await _looked(server_url, held)

    assert [scan["width"] for scan in said["scans"]] == [3000]
    assert said["left_out"] == 2


async def test_a_museum_that_did_not_answer_is_named(server_url, held, smk, commons):
    commons.fails = True

    said = await _looked(server_url, held)

    assert (said["state"], said["scans"], said["silent"]) == ("looked", [], ["commons"])


async def test_what_the_wall_would_never_be_given_does_not_count_as_better(server_url, services, settings, smk):
    """A master is made at 7,680 px at most, so 20,000 px of a work held at 7,000 is worth nothing."""
    artwork_id = hold(services, settings, width=1000)
    held = services.catalogue.get_original(artwork_id)
    services.catalogue.record_original(
        artwork_id=artwork_id, source_id=held.source_id, path=held.relative_path, width=7000, height=5250,
        byte_size=held.byte_size, content_hash="wide", fetch_status=FetchStatus.OK,
    )  # fmt: skip
    smk.offer(20000)

    assert (await _looked(server_url, artwork_id))["scans"] == []


async def test_the_address_the_picture_came_from_is_offered_only_where_an_older_fetch_may_have_asked_for_less(
    server_url, services, settings, smk
):
    found = smk.offer(3000)
    artwork_id = hold(services, settings)
    source = services.catalogue.add_source(
        artwork_id=artwork_id, url=found.url, provider="smk", source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DIRECT_HTTP, rights_status=RightsStatus.UNKNOWN,
    )  # fmt: skip
    held = services.catalogue.get_original(artwork_id)

    def came_from_it(status: FetchStatus | None) -> None:
        services.catalogue.record_original(
            artwork_id=artwork_id, source_id=source.id, path=held.relative_path, width=1000, height=750,
            byte_size=held.byte_size, content_hash="the-first", fetch_status=status,
        )  # fmt: skip

    came_from_it(FetchStatus.OK)
    assert (await _looked(server_url, artwork_id))["scans"] == []
    came_from_it(None)
    assert [scan["width"] for scan in (await _looked(server_url, artwork_id))["scans"]] == [3000]


async def test_a_work_with_no_item_cannot_be_asked_for_and_says_what_to_do(server_url, services, settings, smk):
    unmatched = hold(services, settings, qid=None)

    said = (await _ask(server_url, "POST", f"{unmatched}/better-scans")).json()

    assert said["state"] == "cannot"
    assert said["note"] == "Not matched to Wikidata, so the museums cannot be asked. Match on Wikidata, then look again."
    assert smk.asked == 0


async def test_nothing_is_asked_until_somebody_asks(server_url, held, smk):
    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()

    assert (said["state"], said["scans"], said["earlier"]) == ("not_looked", [], None)
    assert smk.asked == 0


async def test_a_found_scan_is_served_by_its_key_and_by_no_other(server_url, held, smk):
    smk.offer(3000)
    (scan,) = (await _looked(server_url, held))["scans"]

    served = await _ask(server_url, "GET", f"{held}/better-scans/{scan['key']}/picture")
    assert (served.status_code, served.headers["content-type"]) == (200, "image/jpeg")
    assert (await _ask(server_url, "GET", f"{held}/better-scans/{'0' * 64}/picture")).status_code == 404


async def test_a_search_that_breaks_says_so_and_can_be_asked_for_again(server_url, services, held, smk, monkeypatch):
    smk.offer(3000)
    monkeypatch.setattr(module, "compare", lambda *_: 1 / 0)
    assert (await _looked(server_url, held))["state"] == "broke"
    monkeypatch.undo()

    assert len((await _looked(server_url, held))["scans"]) == 1


# -- taking one ---------------------------------------------------------------------------


async def test_a_taken_scan_replaces_the_picture_keeps_the_old_one_and_the_mat(server_url, services, settings, held, smk, served):
    found = smk.offer(3000)
    served[found.url] = _scan(3000)
    before = services.catalogue.get_original(held)
    old_bytes = (settings.art_root / before.relative_path).read_bytes()
    (scan,) = (await _looked(server_url, held))["scans"]

    taken = (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).json()
    assert taken["scans"][0]["progress"] == "coming"
    assert services.catalogue.get_original(held) == before, "nothing is replaced before the fetch"
    services.acquisition_queue.run()

    now = services.catalogue.get_original(held)
    assert (now.width, now.height) == (3000, 2250)
    assert (settings.art_root / before.relative_path).read_bytes() == old_bytes, "the picture replaced keeps its file"
    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()
    assert (said["width"], said["earlier"]["width"], said["scans"]) == (3000, 1000, [])
    assert services.catalogue.current_mat_color(held).hex_rgb == "#c8b08a"
    (master,) = [view for view in services.catalogue.list_renditions(held) if str(view.rendition.kind) == "presentation_master"]
    assert not master.stale, "the walls' copy is made from the new picture"
    primary = next(source for source in services.catalogue.list_sources(held) if source.is_primary)
    assert (primary.provider, primary.url) == ("smk", found.url)


async def test_a_scan_that_needs_comparing_is_refused_until_the_curator_has(server_url, services, held, commons, served):
    found = commons.offer(3000, from_registry=True)
    served[found.url] = _scan(3000)
    (scan,) = (await _looked(server_url, held))["scans"]
    path = f"{held}/better-scans/{scan['key']}"

    refused = await _ask(server_url, "POST", path, json={})
    assert refused.status_code == 400
    assert "compared with the one you have" in refused.json()["error"]
    assert services.acquisition_queue.state_of([held]) == {}, "nothing was put in line"
    assert len(services.catalogue.list_sources(held)) == 1, "and nothing was recorded"

    (await _ask(server_url, "POST", path, json={"compared": True})).raise_for_status()
    services.acquisition_queue.run()
    assert services.catalogue.get_original(held).width == 3000


@pytest.mark.parametrize("came", [900, 1000])
async def test_a_scan_that_comes_back_no_bigger_replaces_nothing_and_says_so(server_url, services, held, smk, served, came):
    """The source said 3000 px; what counts is what arrived."""
    found = smk.offer(3000)
    served[found.url] = _scan(came)
    before = services.catalogue.get_original(held)
    (scan,) = (await _looked(server_url, held))["scans"]

    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()

    assert services.catalogue.get_original(held) == before
    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()
    assert (said["scans"][0]["progress"], said["earlier"]) == ("not_better", None)


async def test_a_fetch_that_fails_changes_nothing_and_is_tried_again_the_same_way(server_url, services, held, smk, served, clock):
    found = smk.offer(3000)
    before = services.catalogue.get_original(held)
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()

    assert services.catalogue.get_original(held) == before
    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()
    assert said["scans"][0]["progress"] == "coming"
    assert said["scans"][0]["detail"], "it says why it has not come yet"

    # The next try is still for a better scan: a smaller one does not get in by failing first.
    served[found.url] = _scan(900)
    type(clock).at += timedelta(days=30)
    services.acquisition_queue.run()
    assert services.catalogue.get_original(held) == before


async def test_a_retry_in_activity_fetches_the_scan_it_was_pressed_for(server_url, services, held, smk, served):
    found = smk.offer(3000)
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()

    served[found.url] = _scan(3000)
    (await _ask(server_url, "POST", f"{held}/acquisition/retry")).raise_for_status()
    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()
    assert said["scans"][0]["progress"] == "coming"
    services.acquisition_queue.run()

    assert services.catalogue.get_original(held).width == 3000


async def test_a_scan_that_never_came_is_not_said_to_have_come_back_no_bigger(server_url, services, held, smk):
    """The queue may owe the work nothing more, as when a start put a preparation in its place."""
    smk.offer(3000)
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()

    services.acquisition_queue.prepare_again(held)
    services.acquisition_queue.run()

    said = (await _ask(server_url, "GET", f"{held}/better-scans")).json()
    assert said["scans"][0]["progress"] == "failed"


async def test_a_work_gone_back_and_forward_on_is_on_the_walls_while_its_scan_cannot_be_had(
    server_url, services, held, smk, served
):
    found = smk.offer(3000)
    served[found.url] = _scan(3000)
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()
    (await _ask(server_url, "POST", f"{held}/earlier-image")).raise_for_status()

    del served[found.url]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    assert services.acquisition_queue.run().failed == 1

    assert isinstance(services.library.playable([held])[held], PlayableWork)


async def test_a_scan_no_search_found_cannot_be_taken(server_url, held):
    refused = await _ask(server_url, "POST", f"{held}/better-scans/{'0' * 64}", json={"compared": True})

    assert refused.status_code == 404
    assert "Look again" in refused.json()["error"]


# -- going back ------------------------------------------------------------------------------


async def test_going_back_restores_the_very_bytes_and_going_back_again_undoes_it(
    server_url, services, settings, held, smk, served
):
    found = smk.offer(3000)
    served[found.url] = _scan(3000)
    first = services.catalogue.get_original(held)
    first_bytes = (settings.art_root / first.relative_path).read_bytes()
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()
    second = services.catalogue.get_original(held)

    back = (await _ask(server_url, "POST", f"{held}/earlier-image")).json()
    services.acquisition_queue.run()

    now = services.catalogue.get_original(held)
    assert (now.relative_path, now.content_hash, now.width) == (first.relative_path, first.content_hash, 1000)
    assert (settings.art_root / now.relative_path).read_bytes() == first_bytes
    assert (back["width"], back["earlier"]["width"]) == (1000, 3000)
    assert [scan["progress"] for scan in back["scans"]] == ["offered"], "it is better than what is held again"
    assert not [v for v in services.catalogue.list_renditions(held) if v.stale and str(v.rendition.kind) == "presentation_master"]
    assert services.catalogue.current_mat_color(held).hex_rgb == "#c8b08a"
    assert next(s for s in services.catalogue.list_sources(held) if s.is_primary).provider == "gallery"

    (await _ask(server_url, "POST", f"{held}/earlier-image")).raise_for_status()
    assert services.catalogue.get_original(held).content_hash == second.content_hash


async def test_only_the_last_picture_replaced_is_kept(server_url, services, settings, held, smk, served):
    first = services.catalogue.get_original(held)
    for width in (2000, 4000):
        found = smk.offer(width)
        served[found.url] = _scan(width)
        scans = (await _looked(server_url, held))["scans"]
        key = next(scan["key"] for scan in scans if scan["width"] == width)
        (await _ask(server_url, "POST", f"{held}/better-scans/{key}", json={})).raise_for_status()
        services.acquisition_queue.run()
        # Before the next search, or the look would answer it from what it kept.
        services.look._looks.clear()

    assert services.catalogue.get_original(held).width == 4000
    assert services.catalogue.replaced_original(held).width == 2000
    assert not (settings.art_root / first.relative_path).exists(), "the first picture's file went when its row did"
    assert len(list((settings.art_root / "raw").glob(f"{held}*"))) == 2


async def test_going_back_is_refused_with_nothing_to_go_back_to_and_with_its_file_gone(
    server_url, services, settings, held, smk, served
):
    assert (await _ask(server_url, "POST", f"{held}/earlier-image")).status_code == 400

    found = smk.offer(3000)
    served[found.url] = _scan(3000)
    (scan,) = (await _looked(server_url, held))["scans"]
    (await _ask(server_url, "POST", f"{held}/better-scans/{scan['key']}", json={})).raise_for_status()
    services.acquisition_queue.run()
    (settings.art_root / services.catalogue.replaced_original(held).relative_path).unlink()

    assert (await _ask(server_url, "GET", f"{held}/better-scans")).json()["earlier"] is None
    refused = await _ask(server_url, "POST", f"{held}/earlier-image")
    assert refused.status_code == 400
    assert "no longer on the disk" in refused.json()["error"]
    assert services.catalogue.get_original(held).width == 3000


# -- as an assistant does it ----------------------------------------------------------------------


async def test_the_tool_does_the_same_four_acts_in_the_routes_own_fields(server_url, services, held, smk, served):
    found = smk.offer(3000)
    served[found.url] = _scan(3000)

    async def scans(action: str, **arguments) -> dict:
        payload, errored = await call(server_url, "art_scans", action=action, **arguments)
        assert errored is False, payload
        return payload

    none_yet = await scans("status")
    assert (none_yet["better_scans"], none_yet["notice"]) == ([], "No work has been searched for yet: action='look' starts.")
    (begun,) = (await scans("look", artwork_ids=[held]))["better_scans"]
    assert begun["title"] == "Swans"
    page = await _looked(server_url, held)
    (told,) = (await scans("status", artwork_ids=[held]))["better_scans"]
    assert told == page
    assert [work["artwork_id"] for work in (await scans("status"))["better_scans"]] == [held]

    taken = await scans("take", artwork_id=held, key=page["scans"][0]["key"])
    assert taken["work"]["scans"][0]["progress"] == "coming"
    services.acquisition_queue.run()
    assert services.catalogue.get_original(held).width == 3000

    back = await scans("go_back", artwork_id=held)
    assert (back["work"]["width"], back["work"]["earlier"]["width"]) == (1000, 3000)


async def test_an_assistant_is_refused_a_scan_nobody_has_compared(server_url, services, held, commons):
    commons.offer(3000, from_registry=True)
    (scan,) = (await _looked(server_url, held))["scans"]

    payload, errored = await call(server_url, "art_scans", action="take", artwork_id=held, key=scan["key"])

    assert errored is True
    assert "compared with the one you have" in payload["error"]
    assert services.acquisition_queue.state_of([held]) == {}


async def test_one_request_asks_about_so_many_works_and_no_more(server_url, held):
    payload, errored = await call(server_url, "art_scans", action="look", artwork_ids=[f"work-{n}" for n in range(101)])

    assert errored is True
    assert payload["error"] == "At most 100 works can be named at once, and 101 were."


async def test_several_works_are_read_at_once_in_the_order_named(server_url, services, settings, held):
    other = hold(services, settings, qid=None)

    async def read(*named: str) -> httpx.Response:
        return await request("GET", f"{server_url}/api/better-scans", params=[("artwork_id", each) for each in named])

    said = (await read(other, held, other)).json()["works"]
    assert [(work["artwork_id"], work["state"]) for work in said] == [(other, "cannot"), (held, "not_looked")]
    back = (await read(held, other)).json()["works"]
    assert [work["artwork_id"] for work in back] == [held, other]
    assert said[1] == (await _ask(server_url, "GET", f"{held}/better-scans")).json()

    assert (await read(held, "nothing-here")).status_code == 404
    assert (await read()).status_code == 422
    refused = await read(*(f"work-{n}" for n in range(101)))
    assert refused.is_client_error
    assert "At most 100 works can be named at once" in refused.text

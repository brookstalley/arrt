"""Hang… on any selection: Works, an Artist's works, the search results, a Topic.

`information-architecture.md` § Flow 6 and § One selection model on every list:
the IA gives *Hang…* to any set of works, so hanging an artist's works never
means building a theme first.

**The claim is the request.** Each test reads what the page sent to
`POST /api/walls/<id>/selection` and what the server then holds on the wall:
a button that opened the right dialog and sent the wrong works would pass a
check of the dialog alone.

Only held works with a picture are sent. A work a wall cannot show (no picture
yet, or archived) would hang the wall dark, as the Work page's disabled *Hang…*
says; a work Wikidata lists and the library does not hold has no id to send.
"""

import json
import re

import httpx
import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from hang_sheet import hung_words, the_walls, wall_to_press
from playwright.sync_api import expect

from arrt.library.registry import (
    CommonsFile,
    ItemId,
    RegistryArtist,
    RegistryCreator,
    RegistryText,
    RegistryTopic,
    RegistryTopicRef,
    RegistryTopicWork,
    RegistryWorkEntry,
    RegistryWorkMatch,
    TopicKind,
)
from arrt.persistence.records import (
    AcquisitionMethod,
    FetchStatus,
    MatMethod,
    RenditionKind,
    RightsStatus,
    SourceClass,
)

ROTHKO = "Q160149"
HUNTERS = "Q500985"
HERD = "Q500986"
SIXTEENTH = "Q7017"
HARVESTERS = "Q1170284"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg"
BY = RegistryCreator(qid=ItemId("Q43270"), name=RegistryText("Pieter Brueghel the Elder"))

SELECTION = re.compile(r"/api/walls/[^/]+/selection$")


@pytest.fixture
def registry():
    century = RegistryTopicRef(qid=ItemId(SIXTEENTH), label=RegistryText("16th century"), kind=TopicKind.PERIOD)
    return FakeRegistry(
        artists={
            ROTHKO: RegistryArtist(
                qid=ROTHKO,
                name="Mark Rothko",
                works=(
                    RegistryWorkEntry(qid="Q2956755", title="Rothko Chapel", sitelinks=13, image=COMMONS),
                    RegistryWorkEntry(qid="Q17038023", title="No 1", sitelinks=6),
                ),
                works_total=2,
            )
        },
        matches={
            "snow": [
                RegistryWorkMatch(qid=HUNTERS, title="Hunters in the Snow", sitelinks=25, creator=BY),
                RegistryWorkMatch(qid=HERD, title="Return of the Herd in the Snow", sitelinks=12, creator=BY),
            ]
        },
        work_topics={HUNTERS: [century], HERD: [century]},
        topics={
            SIXTEENTH: RegistryTopic(
                qid=ItemId(SIXTEENTH), label=RegistryText("16th century"), kinds=(TopicKind.PERIOD,), start=1501, end=1600
            )
        },
        topic_works={
            SIXTEENTH: [
                RegistryTopicWork(
                    qid=ItemId(HARVESTERS),
                    title=RegistryText("The Harvesters"),
                    sitelinks=25,
                    year=1565,
                    image=CommonsFile(COMMONS),
                    creators=(BY,),
                )
            ]
        },
    )


@pytest.fixture
def hangable(service, settings, decodable_jpeg):
    """A work a wall can show: its image on disk, a mat and a presentation master.

    `work_with_an_image` (`conftest.py`) makes the image and not the artist or the item, which an
    Artist's page and a Topic's need; this is its body with the two, and the mat and master the
    build wants.
    """

    def _hangable(title, *, artist=None, qid=None):
        work = service.add_artwork(
            title=title, date_created="1942", medium="Oil on canvas", artist_id=artist.id if artist else None, wikidata_qid=qid
        )
        source = service.add_source(
            artwork_id=work.id,
            url=f"https://museum.example/{work.id}",
            provider="artic",
            source_class=SourceClass.INSTITUTIONAL,
            acquisition_method=AcquisitionMethod.DEZOOMIFY,
            rights_status=RightsStatus.PUBLIC_DOMAIN,
            is_primary=True,
        )
        raw = f"raw/{work.id}.jpg"
        decodable_jpeg(settings.art_root / raw, width=1600, height=1200)
        service.record_original(
            artwork_id=work.id,
            source_id=source.id,
            path=raw,
            width=1600,
            height=1200,
            byte_size=(settings.art_root / raw).stat().st_size,
            content_hash=f"hash-{work.id}",
            fetch_status=FetchStatus.OK,
        )
        service.record_mat_color(artwork_id=work.id, hex_rgb="#27285b", method=MatMethod.VISION_MODEL)
        decodable_jpeg(settings.art_root / f"presentation/{work.id}.jpg", width=400, height=300)
        service.record_rendition(
            artwork_id=work.id,
            kind=RenditionKind.PRESENTATION_MASTER,
            target_width=7680,
            target_height=7680,
            path=f"presentation/{work.id}.jpg",
        )
        return work

    return _hangable


@pytest.fixture
def api(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


def the_wall(services):
    return services.display.survey_walls()[0].wall


def hanging_on(api, wall_id):
    """The works the server says hang on a wall, in order, or none."""
    wall = next(wall for wall in api.get("/api/walls").json()["walls"] if wall["wall_id"] == wall_id)
    if wall["theme"] is None:
        return []
    return [work["artwork_id"] for work in api.get(f"/api/themes/{wall['theme']['theme_id']}").json()["works"]]


# -- the four lists, each with two works that can hang -------------------------


@pytest.fixture
def two_on(request, services, service, hangable):
    """The list named by the parameter: its address and the two works on it a wall can show."""
    if request.param == "artworks":
        return "#collection", [hangable("Study A"), hangable("Study B")]
    if request.param == "artist":
        artist = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        services.identity.set_artist_identity(artist.id, ROTHKO)
        return f"#artist/{artist.id}", [hangable("Untitled A", artist=artist), hangable("Untitled B", artist=artist)]
    if request.param == "search":
        return "#search?q=harvest", [hangable("Harvest at Dusk"), hangable("Harvest Moon")]
    works = [hangable("The Hunters in the Snow", qid=HUNTERS), hangable("The Return of the Herd", qid=HERD)]
    services.topic_sweep.run()
    return f"#topic/{SIXTEENTH}?as=list", works


def selection_posts(ui):
    """Every request the page made to hang a selection on a wall (the client's own file of the same name is not one)."""
    return [url for url in ui.requests if SELECTION.search(url)]


def open_selecting(ui, address):
    ui.open(address)
    ui.page.locator("#view button.select-toggle:visible").wait_for()
    ui.page.click("#view button.select-toggle")
    expect(ui.page.locator("#view button.select-toggle")).to_have_text("Stop selecting", use_inner_text=True)


def tick(ui, work):
    ui.page.check(f"#view [data-artwork='{work.id}'] input[type='checkbox']")


def hang_from(ui, wall):
    """Press Hang…, press the wall, and return the body the page sent. Nothing is asked after the wall."""
    ui.page.click("#view .selection button.selection-hang")
    with ui.page.expect_request(lambda request: bool(SELECTION.search(request.url)) and request.method == "POST") as sent:
        wall_to_press(ui, wall.name).click()
    return json.loads(sent.value.post_data)  # one-shot: the body of the request just matched


@pytest.mark.parametrize("two_on", ["artworks", "artist", "search", "topic"], indirect=True)
def test_hang_sends_the_ticked_works_and_the_wall_shows_them(ui, api, services, two_on):
    address, works = two_on
    wall = the_wall(services)
    open_selecting(ui, address)
    for work in works:
        tick(ui, work)

    body = hang_from(ui, wall)

    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("2 works", wall.name), use_inner_text=True)
    assert body == {"artwork_ids": [work.id for work in works]}
    assert hanging_on(api, wall.id) == [work.id for work in works]
    # The ticks are spent, as after every other act, and the mode stays on.
    expect(ui.page.locator("#view input[type='checkbox']:checked")).to_have_count(0)
    expect(ui.page.locator("#view button.select-toggle")).to_have_text("Stop selecting", use_inner_text=True)


@pytest.mark.parametrize("two_on", ["artworks", "artist", "search", "topic"], indirect=True)
def test_hang_waits_for_a_tick_and_shows_the_wall_naming_it_and_the_works(ui, services, two_on):
    address, works = two_on
    wall = the_wall(services)
    open_selecting(ui, address)
    hang = ui.page.locator("#view .selection button.selection-hang")

    expect(hang).to_have_text("Hang…", use_inner_text=True)
    expect(hang).to_be_disabled()
    tick(ui, works[0])
    expect(hang).to_be_enabled()
    hang.click()

    sheet = the_walls(ui)
    expect(sheet.locator(".confirm-title")).to_have_text(f"Hang 1 work on {wall.name}", use_inner_text=True)
    expect(sheet).to_contain_text("Press a wall to hang it there. One more press puts back what was there.")
    # The work itself, in the wall's frame, and what is there now.
    expect(sheet.locator(".wall-frame img")).to_have_attribute("src", re.compile(works[0].id))
    expect(wall_to_press(ui, wall.name)).to_contain_text("Nothing hangs there now.")


@pytest.mark.parametrize("two_on", ["artworks"], indirect=True)
def test_the_sheet_opens_on_the_wall_with_the_whole_of_its_ring(ui, api, services, two_on):
    """The keyboard starts where the act is, and the ring round it is all there."""
    address, works = two_on
    wall = the_wall(services)
    open_selecting(ui, address)
    tick(ui, works[0])
    ui.page.locator("#view .selection button.selection-hang").focus()
    ui.page.keyboard.press("Enter")

    press = wall_to_press(ui, wall.name)
    expect(press).to_be_focused()
    room = press.evaluate("""(node) => {
          const style = getComputedStyle(node);
          const ring = parseFloat(style.outlineWidth) + parseFloat(style.outlineOffset);
          const [on, clip] = [node, node.closest(".panel-dialog-body")].map((each) => each.getBoundingClientRect());
          return { ring, above: on.top - clip.top, left: on.left - clip.left };
        }""")  # one-shot: geometry, read once the sheet stands
    assert room["ring"] > 0, "no ring is drawn, so this measures nothing"
    assert min(room["above"], room["left"]) >= room["ring"]

    ui.page.keyboard.down("Enter")
    ui.page.keyboard.up("Enter")
    expect(the_walls(ui)).to_have_count(0)
    assert hanging_on(api, wall.id) == [works[0].id]


@pytest.mark.parametrize("two_on", ["artworks"], indirect=True)
def test_a_key_still_held_from_opening_the_sheet_hangs_nothing(ui, api, services, two_on):
    address, works = two_on
    wall = the_wall(services)
    open_selecting(ui, address)
    tick(ui, works[0])
    ui.page.locator("#view .selection button.selection-hang").focus()
    ui.page.keyboard.down("Enter")
    expect(wall_to_press(ui, wall.name)).to_be_focused()

    for _ in range(3):
        ui.page.keyboard.down("Enter")
    ui.page.keyboard.up("Enter")

    ui.page.keyboard.press("Escape")
    expect(the_walls(ui)).to_have_count(0)
    assert selection_posts(ui) == []
    assert hanging_on(api, wall.id) == []


@pytest.mark.parametrize("two_on", ["artworks"], indirect=True)
def test_works_hung_by_themselves_are_named_alone_and_counted_together(ui, services, two_on):
    address, works = two_on
    wall = the_wall(services)
    services.display.hang_selection([works[1].id], wall_id=wall.id)
    open_selecting(ui, address)
    tick(ui, works[0])
    ui.page.click("#view .selection button.selection-hang")
    expect(wall_to_press(ui, wall.name)).to_contain_text(f"Hanging there now: {works[1].title}.")
    ui.page.keyboard.press("Escape")

    services.display.hang_selection([work.id for work in works], wall_id=wall.id)
    ui.page.click("#view .selection button.selection-hang")
    expect(wall_to_press(ui, wall.name)).to_contain_text("Hanging there now: a selection of 2 works.")


@pytest.mark.parametrize("two_on", ["artworks"], indirect=True)
def test_a_selection_hung_on_a_wall_whose_player_has_no_token_says_it_waits_and_hangs(ui, api, services, two_on):
    """Through a list's *Hang…*: the server's words for the wait on the wall itself, before it is pressed; it still hangs."""
    address, works = two_on
    wall = the_wall(services)
    hall = services.clients.add_client(name="Hall Pi")
    services.clients.assign_wall(wall.id, client_id=hall.id, output="hdmi-a-1")
    words = services.health.observe_walls().waiting[wall.id].words
    open_selecting(ui, address)
    tick(ui, works[0])
    ui.page.click("#view .selection button.selection-hang")

    expect(wall_to_press(ui, wall.name)).to_contain_text(f"{words}.", use_inner_text=True)
    assert words == f"{wall.name} waits for Hall Pi, which has no token yet"
    expect(the_walls(ui)).not_to_contain_text("Everyone in the house", use_inner_text=True)
    wall_to_press(ui, wall.name).click()
    # Said again after, in place of when the wall changes, which it does not.
    said = ui.page.locator(".selection-status")
    expect(said).to_have_text(hung_words("1 work", wall.name), use_inner_text=True)
    expect(said).to_contain_text(f"{words}.", use_inner_text=True)
    expect(said).not_to_contain_text("The wall changes when", use_inner_text=True)
    assert hanging_on(api, wall.id) == [works[0].id]


def test_closing_the_sheet_of_walls_sends_nothing(ui, api, services, two_on_artworks):
    address, works = two_on_artworks
    wall = the_wall(services)
    open_selecting(ui, address)
    tick(ui, works[0])

    ui.page.click("#view .selection button.selection-hang")
    the_walls(ui).get_by_role("button", name="Cancel").click()

    expect(ui.page.locator("dialog")).to_have_count(0)
    assert selection_posts(ui) == []
    assert hanging_on(api, wall.id) == []
    # Still selected, and the keyboard is back on the control that asked.
    expect(ui.page.locator(".selection-status")).to_have_text("1 selected.", use_inner_text=True)
    assert ui.focused() == "Hang…"


@pytest.fixture
def two_on_artworks(hangable):
    return "#collection", [hangable("Study A"), hangable("Study B")]


def test_with_two_walls_both_are_shown_and_it_hangs_only_where_it_was_pressed(ui, api, services, two_on_artworks):
    address, works = two_on_artworks
    hall = the_wall(services)
    study = services.display.add_wall(name="Study")
    open_selecting(ui, address)
    for work in works:
        tick(ui, work)

    ui.page.click("#view .selection button.selection-hang")
    expect(the_walls(ui).locator(".confirm-title")).to_have_text("Hang 2 works on…", use_inner_text=True)
    expect(the_walls(ui).locator(".wall-choices button")).to_have_count(2)
    expect(the_walls(ui)).to_contain_text("Each is drawn with the first of the 2 works.")
    wall_to_press(ui, "Study").click()

    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("2 works", "Study"), use_inner_text=True)
    assert hanging_on(api, study.id) == [work.id for work in works]
    assert hanging_on(api, hall.id) == []


# -- what is not sent ----------------------------------------------------------


@pytest.fixture
def a_rothko_page(services, service, hangable):
    """An artist's page: two works a wall can show, 26 it cannot (no picture yet), Wikidata's two not held.

    The two are named to sort last, past the server's first page of twenty-five: *Select all* here
    reads the works across pages, and the first page alone holds neither.
    """
    artist = service.add_artist(name="Mark Rothko", born=1903, died=1970)
    services.identity.set_artist_identity(artist.id, ROTHKO)
    pictureless = [service.add_artwork(title=f"Sketch {number:02d}", artist_id=artist.id) for number in range(26)]
    first, second = hangable("Zed Untitled A", artist=artist), hangable("Zed Untitled B", artist=artist)
    return artist, [first, second], pictureless


def test_select_all_on_an_artist_sends_only_the_held_works_a_wall_can_show(ui, api, services, a_rothko_page):
    artist, hung, pictureless = a_rothko_page
    wall = the_wall(services)
    open_selecting(ui, f"#artist/{artist.id}")
    # Wikidata's two works are on the page to tick, so Select all ticks them too:
    # they have no id to send, and none is sent.
    expect(
        ui.page.locator("#view .get-control, #view input[type='checkbox'][aria-label^='Select Rothko Chapel']").first
    ).to_be_attached()

    ui.page.click("#view .selection button.select-all")
    # The 28 held works and the 2 listed ones, all ticked, so the ticked listed works are what must not be sent.
    expect(ui.page.locator(".selection-status")).to_have_text("30 selected.", use_inner_text=True)
    body = hang_leaving_out(ui, wall, left_out=len(pictureless))

    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("2 works", wall.name), use_inner_text=True)
    assert sorted(body["artwork_ids"]) == sorted(work.id for work in hung)
    assert set(body) == {"artwork_ids"}
    assert sorted(hanging_on(api, wall.id)) == sorted(work.id for work in hung)


def hang_leaving_out(ui, wall, *, left_out):
    ui.page.click("#view .selection button.selection-hang")
    noun = "work" if left_out == 1 else "works"
    expect(the_walls(ui).locator(".panel-dialog-lead")).to_contain_text(
        f"Left out, as they cannot be shown (no picture yet, or archived): {left_out} {noun}."
    )
    with ui.page.expect_request(lambda request: bool(SELECTION.search(request.url)) and request.method == "POST") as sent:
        wall_to_press(ui, wall.name).click()
    return json.loads(sent.value.post_data)  # one-shot: the body of the request just matched


def test_a_work_unticked_after_select_all_is_not_hung(ui, api, services, a_rothko_page):
    artist, hung, pictureless = a_rothko_page
    wall = the_wall(services)
    open_selecting(ui, f"#artist/{artist.id}")
    ui.page.click("#view .selection button.select-all")
    expect(ui.page.locator("#view input[type='checkbox']:checked").first).to_be_attached()
    ui.page.uncheck(f"#view [data-artwork='{hung[0].id}'] input[type='checkbox']")

    body = hang_leaving_out(ui, wall, left_out=len(pictureless))

    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("1 work", wall.name), use_inner_text=True)
    assert body == {"artwork_ids": [hung[1].id]}
    assert hanging_on(api, wall.id) == [hung[1].id]


def test_a_selection_with_nothing_a_wall_can_show_says_so_and_sends_nothing(ui, api, services, service):
    nothing = [service.add_artwork(title=f"Study {number}") for number in range(2)]
    wall = the_wall(services)
    open_selecting(ui, "#collection?q=study")
    for work in nothing:
        tick(ui, work)

    ui.page.click("#view .selection button.selection-hang")

    expect(ui.page.locator("dialog.panel-dialog[open] .panel-dialog-lead")).to_have_text(
        "Those 2 works have no picture yet or are archived, so there is nothing to show on a wall.",
        use_inner_text=True,
    )
    expect(ui.page.locator("dialog.confirm")).to_have_count(0)
    assert selection_posts(ui) == []
    assert hanging_on(api, wall.id) == []


def test_an_archived_work_is_left_out_with_the_ones_without_a_picture(ui, api, services, service, hangable):
    shown, gone = hangable("Study A"), hangable("Study B")
    service.archive_artworks([gone.id])
    wall = the_wall(services)
    open_selecting(ui, "#collection?q=study")
    tick(ui, shown)
    tick(ui, gone)

    ui.page.click("#view .selection button.selection-hang")

    expect(the_walls(ui).locator(".confirm-title")).to_have_text(f"Hang 1 work on {wall.name}", use_inner_text=True)
    expect(the_walls(ui)).to_contain_text("Left out, as they cannot be shown")
    wall_to_press(ui, wall.name).click()
    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("1 work", wall.name), use_inner_text=True)
    assert hanging_on(api, wall.id) == [shown.id]


def test_a_refused_hang_is_said_beside_the_wall_pressed_and_keeps_the_selection(ui, services, two_on_artworks):
    address, works = two_on_artworks
    wall = the_wall(services)
    ui.serve("**/api/walls/*/selection", (400, {"error": "The wall is not taking a hang just now."}))
    open_selecting(ui, address)
    for work in works:
        tick(ui, work)

    ui.page.click("#view .selection button.selection-hang")
    wall_to_press(ui, wall.name).click()

    # The sheet stays, so another wall, or the same one again, is one more press.
    said = ui.said_beside(wall_to_press(ui, wall.name))
    assert said == f"Couldn't hang 2 works on {wall.name}: The wall is not taking a hang just now. Nothing was changed."
    expect(ui.page.locator(".selection-status")).to_have_text("2 selected.", use_inner_text=True)


def test_a_held_work_wikidata_finds_hangs_only_when_it_has_a_picture(ui, api, services, service, hangable):
    """The search folds in held works by Wikidata's item, named in their own words so the library's
    own listing does not find them: those rows know a picture only by `pictured_artwork_id`."""
    pictured = hangable("Jagers in de sneeuw", qid=HUNTERS)
    bare = service.add_artwork(title="Terugkeer van de kudde", wikidata_qid=HERD)
    wall = the_wall(services)
    open_selecting(ui, "#search?q=snow")
    tick(ui, pictured)
    tick(ui, bare)

    body = hang_leaving_out(ui, wall, left_out=1)

    expect(ui.page.locator(".selection-status")).to_have_text(hung_words("1 work", wall.name), use_inner_text=True)
    assert body == {"artwork_ids": [pictured.id]}
    assert hanging_on(api, wall.id) == [pictured.id]


def test_a_theme_s_page_keeps_one_hang_and_it_hangs_the_theme(ui, services, hangable):
    """A theme's *Arrange* asks for a selection too, and the theme is hung from its own page, by *Hang on…*: a
    *Hang…* in the selection's acts would name two acts alike. The selection offers it only where the page asks."""
    work = hangable("Study A")
    theme = services.display.add_theme(name="Studies")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    ui.open(f"#theme/{theme.id}")
    expect(ui.page.locator("#view button:has-text('Hang')")).to_have_text(["Hang on…"], use_inner_text=True)

    ui.open(f"#theme/{theme.id}?arrange=order")
    ui.page.locator("#view input.table-box").check()
    expect(ui.page.locator("#view .selection button.selection-remove")).to_be_visible()
    expect(ui.page.locator("#view .selection button.selection-hang")).to_have_count(0)
    expect(ui.page.locator("#view button:has-text('Hang')")).to_have_count(0)

"""A better scan of a work, on its page: looked for, taken or compared first, and gone back from.

What the server answers is chosen by the test, since a museum cannot be asked to hold a
bigger scan on purpose, but for going back, which is a real server and real files: there
the question is whether the picture on the page is the one the work now holds.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_jpeg, a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import a_better_scan, ask_again, better_scans, serve_a_work

SCANS = re.compile(r"/api/works/swans/better-scans$")
A_PICTURE = re.compile(r"/api/works/swans/better-scans/\w+/picture")
COMPARED = "b" * 64


@pytest.fixture
def swans() -> dict:
    return a_pictured_work("swans", 1000, 750, title="Swans", wikidata_qid="Q1006")


class Museums:
    """What the server says of better scans, a payload at a time, and what the page posts."""

    def __init__(self, ui, before: dict):
        self.says = before
        #: What each act is answered with, in turn, and said from then on.
        self.then: list[dict | tuple[int, dict]] = []
        self.sent: list[tuple[str, dict | None]] = []
        ui.page.route(re.compile(r"/api/works/swans/(better-scans|earlier-image)"), self._answer)
        ui.page.route(A_PICTURE, lambda route: route.fulfill(status=200, content_type="image/jpeg", body=a_jpeg(1200, 900)))

    def _answer(self, route) -> None:
        if route.request.method == "POST":
            self.sent.append((route.request.url.rpartition("/works/swans/")[2], json.loads(route.request.post_data or "null")))
            answer = self.then.pop(0)
            if isinstance(answer, tuple):
                route.fulfill(status=answer[0], content_type="application/json", body=json.dumps(answer[1]))
                return
            self.says = answer
        route.fulfill(status=200, content_type="application/json", body=json.dumps(self.says))


@pytest.fixture
def open_it(ui, swans):
    def _open(before: dict | None = None) -> Museums:
        serve_a_work(ui, swans)
        serve_pictures(ui, [swans])
        museums = Museums(ui, before or better_scans(swans, state="not_looked"))
        ui.page.clock.install()
        ui.open("#work/swans")
        expect(ui.page.get_by_role("heading", level=1)).to_contain_text("Swans")
        return museums

    return _open


def part(ui):
    return ui.page.get_by_role("region", name="A better scan")


def look(ui) -> None:
    ui.page.get_by_role("button", name="More acts on Swans").click()
    ui.page.get_by_role("menuitem", name="Look for a better scan").click()


def test_nothing_is_said_of_better_scans_until_somebody_looks(ui, open_it):
    museums = open_it()

    expect(ui.page.get_by_role("heading", name="With you")).to_be_visible()
    expect(part(ui)).to_have_count(0)
    assert museums.sent == []


def test_looking_waits_with_words_and_then_shows_what_was_found(ui, open_it, swans):
    museums = open_it()
    museums.then = [better_scans(swans, state="looking")]
    look(ui)

    status = part(ui).get_by_role("status")
    expect(status).to_have_text("Asking the museums for a bigger scan…")
    assert museums.sent == [("better-scans", None)]

    museums.says = better_scans(swans, a_better_scan(), left_out=2, silent=["met"])
    ask_again(ui)
    expect(status).to_have_text(
        "Found 1 bigger scan. Yours is 1,000 × 750 px. 2 bigger pictures left out, for showing something else or not opening. "
        "Metropolitan Museum of Art could not be asked."
    )
    find = part(ui).get_by_role("listitem")
    expect(find).to_contain_text("9,000 × 6,750 px")
    expect(find).to_contain_text("SMK, National Gallery of Denmark")
    expect(
        find.get_by_role("button", name="Take the scan from SMK, National Gallery of Denmark, 9,000 × 6,750 px")
    ).to_be_visible()


def test_finding_nothing_says_so_and_how_big_yours_is(ui, open_it, swans):
    museums = open_it()
    museums.then = [better_scans(swans)]
    look(ui)

    expect(part(ui).get_by_role("status")).to_have_text("No scan much bigger than yours was found. Yours is 1,000 × 750 px.")
    expect(part(ui).get_by_role("listitem")).to_have_count(0)


def test_a_work_that_cannot_be_asked_for_says_why(ui, open_it, swans):
    note = "Not matched to Wikidata, so the museums cannot be asked. Match on Wikidata, then look again."
    # The server says so of such a work whether or not anybody has looked, and the page waits to be asked.
    cannot = better_scans(swans, state="cannot", note=note)
    museums = open_it(cannot)
    expect(ui.page.get_by_role("heading", name="With you")).to_be_visible()
    # Asked again behind the page's own asking, so by now the page has had its answer.
    ui.page.evaluate("() => fetch('/api/works/swans/better-scans').then((answer) => answer.json())")
    expect(part(ui)).to_have_count(0)

    museums.then = [cannot]
    look(ui)

    expect(part(ui).get_by_role("status")).to_have_text(note)


def test_a_museums_scan_is_taken_on_one_press_and_followed_to_its_end(ui, open_it, swans):
    scan = a_better_scan()
    museums = open_it(better_scans(swans, scan))
    coming = a_better_scan(progress="coming")
    museums.then = [better_scans(swans, coming)]
    part(ui).get_by_role("button", name=re.compile("^Take the scan")).click()

    expect(part(ui).get_by_role("listitem")).to_contain_text("On its way. It replaces yours if it comes back whole and bigger.")
    expect(part(ui).get_by_role("button", name=re.compile("^Take the scan"))).to_have_count(0)
    # The button that was pressed is gone, and the keyboard is still in this part of the page.
    expect(part(ui).get_by_role("heading", name="A better scan")).to_be_focused()
    assert museums.sent == [(f"better-scans/{scan['key']}", {"compared": False})]

    museums.says = better_scans(swans, width=9000, height=6750, earlier=(1000, 750))
    ask_again(ui)
    expect(part(ui).get_by_role("status")).to_have_text("Its new picture is here, 9,000 × 6,750 px.")
    expect(part(ui).get_by_role("button", name="Go back to the picture it had before, 1,000 × 750 px")).to_be_visible()


@pytest.mark.parametrize(
    ("same_picture", "why"),
    [
        (True, "Anybody can put a picture there, so compare it before you take it."),
        (None, "Arrt can't tell if it is the same picture, so compare it before you take it."),
    ],
)
def test_a_scan_that_needs_an_eye_offers_only_the_comparison(ui, open_it, swans, same_picture, why):
    scan = a_better_scan(COMPARED, provider="commons", same_picture=same_picture, needs_comparing=True)
    museums = open_it(better_scans(swans, scan))
    find = part(ui).get_by_role("listitem")
    expect(find).to_contain_text(why)
    expect(find.get_by_role("button")).to_have_count(1)

    museums.then = [better_scans(swans, {**scan, "progress": "coming"})]
    find.get_by_role("button", name="Compare the scan from Wikimedia Commons with yours").click()
    comparing = ui.page.locator("dialog.comparing[open]")
    expect(comparing.locator(".comparing-whose")).to_have_text("Wikimedia Commons")
    # The other of the two is the picture the work has.
    comparing.get_by_role("button", name="Swap with the other scan").press("Enter")
    expect(comparing.locator(".comparing-whose")).to_have_text("Yours")
    expect(comparing.locator(".comparing-layer[data-shown]")).to_have_attribute("src", re.compile("/api/works/swans/thumbnail"))
    comparing.get_by_role("button", name="Take the bigger one").click()

    expect(find).to_contain_text("On its way")
    assert museums.sent == [(f"better-scans/{COMPARED}", {"compared": True})]


def test_leaving_the_comparison_takes_nothing(ui, open_it, swans):
    museums = open_it(better_scans(swans, a_better_scan(needs_comparing=True, same_picture=None)))
    part(ui).get_by_role("button", name=re.compile("^Compare the scan")).click()
    ui.page.locator("dialog.comparing[open]").get_by_role("button", name="Close", exact=True).click()

    expect(ui.page.locator("dialog.comparing")).to_have_count(0)
    expect(part(ui).get_by_role("button", name=re.compile("^Compare the scan"))).to_be_focused()
    assert museums.sent == []


@pytest.mark.parametrize(
    ("progress", "detail", "said", "acts"),
    [
        ("coming", "smk answered 503.", "Not here yet: smk answered 503.", 0),
        ("failed", "smk answered 404.", "It could not be fetched: smk answered 404.", 2),
        ("not_better", None, "It came back no bigger than yours, or not whole, so nothing was changed.", 0),
    ],
)
def test_what_became_of_a_taken_scan_is_said_with_what_can_still_be_done(
    ui, open_it, swans, progress, detail, said, acts
):  # fmt: skip
    open_it(better_scans(swans, a_better_scan(progress=progress, detail=detail)))

    find = part(ui).get_by_role("listitem")
    expect(find).to_contain_text(said)
    expect(find.get_by_role("button")).to_have_count(acts)


def test_a_refused_press_says_so_beside_it_and_leaves_it_there(ui, open_it, swans):
    museums = open_it(better_scans(swans, a_better_scan()))
    museums.then = [(400, {"error": "That scan is not one the last search for this work found. Look again."})]
    take = part(ui).get_by_role("button", name=re.compile("^Take the scan"))
    take.click()

    expect(part(ui).get_by_role("listitem")).to_contain_text("Look again.")
    expect(take).to_be_visible()


def test_a_poll_with_nothing_new_leaves_the_keyboard_where_it_is(ui, open_it, swans):
    museums = open_it(better_scans(swans, a_better_scan(progress="coming"), a_better_scan(COMPARED)))
    take = part(ui).get_by_role("button", name=re.compile("^Take the scan"))
    take.focus()
    take.evaluate("(node) => (window.stoodOn = node)")
    for _ in range(2):
        with ui.page.expect_response(SCANS):
            ask_again(ui)

    expect(take).to_be_focused()
    assert ui.page.evaluate("() => window.stoodOn.isConnected"), "the same button, and not another in its place"
    assert museums.sent == []


def test_a_picture_that_arrives_leaves_somebody_writing_where_they_were(ui, open_it, swans):
    """The page is drawn again around the new picture, and the note is what they are in the middle of."""
    museums = open_it(better_scans(swans, a_better_scan(progress="coming")))
    note = ui.page.get_by_role("textbox", name="Your note on Swans")
    note.press_sequentially("I kept this for the light")
    for _ in range(len("the light")):
        note.press("ArrowLeft")

    museums.says = better_scans(swans, width=9000, height=6750, earlier=(1000, 750))
    ask_again(ui)
    expect(part(ui).get_by_role("status")).to_have_text("Its new picture is here, 9,000 × 6,750 px.")
    expect(note).to_be_focused()
    ui.page.keyboard.type("all ")

    expect(note).to_have_value("I kept this for all the light")


def test_a_search_the_server_has_lost_is_not_said_to_have_found_nothing(ui, open_it, swans):
    museums = open_it(better_scans(swans, state="looking"))
    expect(part(ui).get_by_role("status")).to_have_text("Asking the museums for a bigger scan…")

    museums.says = better_scans(swans, state="not_looked")
    ask_again(ui)

    expect(part(ui).get_by_role("status")).to_have_text(
        "The search was lost, as happens when Arrt restarts. Look again to ask the museums."
    )


@pytest.mark.parametrize("newer_size", [(3200, 2400), (1600, 1200)], ids=["bigger", "of the same size"])
def test_going_back_puts_the_earlier_picture_on_the_page(
    ui, services, service, shown, settings, decodable_jpeg, newer_size
):  # fmt: skip
    """A real server: the page's picture is another one at the same address, which a browser may keep."""
    width, height = newer_size
    work = shown(title="Swans", width=1600, height=1200)
    held = service.get_original(work.id)
    newer = f"raw/{work.id}-newer.jpg"
    decodable_jpeg(settings.art_root / newer, width=width, height=height, color=(20, 160, 60))
    service.record_original(
        artwork_id=work.id, source_id=held.source_id, path=newer, width=width, height=height,
        byte_size=(settings.art_root / newer).stat().st_size, content_hash="newer", fetch_status=held.fetch_status,
        keep_replaced=True,
    )  # fmt: skip
    ui.open(f"#work/{work.id}")

    def is_drawn(green: bool) -> None:
        ui.page.wait_for_function(
            """(green) => {
              const image = document.querySelector('.work-room .picture img:not(.picture-under)');
              if (!image || !image.complete || !image.naturalWidth) return false;
              const canvas = Object.assign(document.createElement('canvas'), { width: 1, height: 1 });
              const context = canvas.getContext('2d');
              context.drawImage(image, 0, 0, 1, 1);
              const [red, over] = context.getImageData(0, 0, 1, 1).data;
              return (over > red) === green;
            }""",
            arg=green,
        )

    is_drawn(green=True)
    part(ui).get_by_role("button", name="Go back to the picture it had before, 1,600 × 1,200 px").click()

    expect(part(ui).get_by_role("status")).to_contain_text("The picture it had before is back, 1,600 × 1,200 px.")
    is_drawn(green=False)
    expect(
        part(ui).get_by_role("button", name=f"Go back to the picture it had before, {width:,} × {height:,} px")
    ).to_be_visible()
    assert service.get_original(work.id).content_hash == held.content_hash

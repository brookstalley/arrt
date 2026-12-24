"""Today, the page the product opens on, in a real browser.

The server chooses a day's pictures (`services/today.py`, whose own tests hold the
choosing); what is held here is what a person is shown of them, and what they are not: a
part with nothing true in it, a name given away, a wait for somebody else's server.

Every answer is built from the API's models (`payloads.py`), and every picture has the
size it says it has (`pictures.py`).
"""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

import itertools

from hang_sheet import hung_words, the_walls, wall_to_press
from payloads import a_day, a_finds_answer, a_run, a_theme, an_artist, an_offered_work
from pictures import a_jpeg, a_pictured_work, serve_pictures
from playwright.sync_api import expect

from arrt.http.models import ExclusionOut, GetOut, LastShownOut, ManifestOut
from arrt.library.services.first_edition import FIRST_EDITION, pixels_of

WIDE = {"width": 1440, "height": 900}
PHONE = {"width": 390, "height": 844}

HOPPER = an_artist(name="Edward Hopper", nationality="American", born=1882, died=1967)
LEAD = a_pictured_work("lead", 3000, 2000, title="Nighthawks", artist=HOPPER, date_created="1942", mat="#203028")
HIDDEN = a_pictured_work("hidden", 6000, 4500, title="Gas Station at Dusk", artist=HOPPER, date_created="1940", mat="#d9cfb8")
THREAD = [a_pictured_work(f"t{at}", 1600, 1200 + 300 * at, medium="Oil on canvas") for at in range(4)]

#: A square a third of the shorter side, as the server cuts one.
REGION = {"x": 0.3, "y": 0.35, "width": 0.255, "height": 0.34}

NO_FINDS = a_finds_answer(state="unavailable", reason="nothing_to_go_on")


def a_lead(work=LEAD, kind="only_by", value="Edward Hopper", wall=None) -> dict:
    return {"work": work, "why": {"kind": kind, "value": value}, "wall": wall}


def open_today(ui, day: dict, finds=NO_FINDS, *, size=WIDE, commons=None) -> None:
    """Open the page on this day; `commons` answers the museums' pictures, all of them by default."""
    works = [part["work"] for part in (day["lead"], day["detail"]) if part]
    works += [*(day["thread"] or {"works": []})["works"], *(day["anniversary"] or {"works": []})["works"]]
    works += [each["work"] for each in day["unseen"]]
    serve_pictures(ui, works)
    ui.page.route("https://commons.wikimedia.org/**", commons or a_commons_picture)
    ui.serve("**/api/today", day)
    ui.serve("**/api/today/finds", finds)
    ui.page.set_viewport_size(size)
    ui.open("#today")
    ui.page.locator("#view .room").first.wait_for()


def a_commons_picture(route) -> None:
    route.fulfill(status=200, content_type="image/jpeg", body=a_jpeg(500, 400))


def held_requests():
    """A route's handler that answers nothing, and what it is holding."""
    held = []

    def hold(route):
        held.append(route)

    return held, hold


def section(ui, name: str):
    return ui.page.locator("#view section.passage", has=ui.page.get_by_role("heading", name=name, exact=True))


def headings(ui):
    return ui.page.locator("#view h2")


# -- the picture of the day --------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, PHONE], ids=["wide", "phone"])
def test_a_picture_is_what_the_page_opens_on(ui, size):
    """In its own room, whole and within the first screenful, its label with it."""
    open_today(ui, a_day(lead=a_lead()), size=size)

    first = ui.page.locator("#view > :first-child")
    expect(first).to_have_class(re.compile(r"\broom\b"))
    expect(ui.page.locator("header.masthead.in-room")).to_have_count(1)
    shown = first.locator(".picture img")
    expect(shown).to_have_attribute("alt", "Nighthawks, Edward Hopper")
    # Whole on the first screen, and most of the width the window has to give it.
    box = shown.bounding_box()  # one-shot: laid out from its known shape before it loads
    assert box["y"] >= 0
    assert box["y"] + box["height"] <= size["height"]
    assert box["width"] >= 0.55 * size["width"], box
    expect(first.locator(".label-title")).to_have_text("Nighthawks", use_inner_text=True)


@pytest.mark.parametrize(
    ("kind", "value", "said"),
    [
        ("only_by", "Edward Hopper", "Your only work by Edward Hopper."),
        ("never_hung", None, "It has never been on a wall."),
        ("chosen", None, "Chosen for today."),
        # From a server newer than the page: still a picture for today, and no blank.
        ("a_new_kind", "x", "Chosen for today."),
    ],
)
def test_it_says_the_day_and_why(ui, kind, value, said):
    open_today(ui, a_day(lead=a_lead(kind=kind, value=value)))

    kicker = ui.page.locator("#view .label-kicker")
    expect(kicker).to_contain_text(re.compile(r"Thursday,? .*24"), use_inner_text=True)
    expect(kicker.locator(".today-because")).to_have_text(said, use_inner_text=True)


def test_it_can_be_looked_at_closely_and_read_about(ui):
    open_today(ui, a_day(lead=a_lead()))
    room = ui.page.locator("#view .room-work")

    expect(room.get_by_role("link", name="More about it")).to_have_attribute("href", "#work/lead?from=today")
    closely = room.get_by_role("button", name="Look closely")
    closely.click()
    expect(ui.page.locator("dialog.looking[open] .label-title")).to_have_text("Nighthawks", use_inner_text=True)
    ui.page.keyboard.press("Escape")
    expect(closely).to_be_focused()
    # Pressing the picture is the same act for a hand on a mouse.
    room.locator(".picture").click()
    expect(ui.page.locator("dialog.looking[open]")).to_have_count(1)


def a_wall_answer(ui, last_shown: LastShownOut | None) -> dict:
    """The server's own walls, the first of them having last shown this."""
    answer = ui.page.request.get(f"{ui.base_url}/api/walls").json()
    answer["walls"][0]["last_shown"] = last_shown and last_shown.model_dump(mode="json")
    return answer


def on_the_first_wall(answer: dict) -> dict:
    return a_lead(kind="on_wall", value="The hall", wall={"wall_id": answer["walls"][0]["wall_id"], "name": "The hall"})


def went_up(work_id: str, *, ago: timedelta, ended: bool = False) -> LastShownOut:
    now = datetime.now(UTC)
    return LastShownOut(work_id=work_id, started_at=(now - ago).isoformat(), until=now.isoformat(), ended=ended)


@pytest.mark.parametrize(
    ("last", "said"),
    [
        # A time when it is today's, a day when it is not.
        (lambda: went_up("lead", ago=timedelta(0)), r"^On The hall now, since \d{1,2}[:.]\d{2}.*\.$"),
        (lambda: went_up("lead", ago=timedelta(days=3)), r"^On The hall now, since [^:]*\d[^:]*\.$"),
        # The wall's record is of another work, or of this one until it came down: neither says when this went up.
        (lambda: went_up("another", ago=timedelta(0)), r"^On The hall now\.$"),
        (lambda: went_up("lead", ago=timedelta(0), ended=True), r"^On The hall now\.$"),
        (lambda: None, r"^On The hall now\.$"),
    ],
    ids=["today", "days-ago", "another-work", "since-taken-down", "no-record"],
)
def test_one_on_a_wall_now_says_which_and_since_when(ui, seeded_service, last, said):
    answer = a_wall_answer(ui, last())
    ui.serve("**/api/walls", answer)
    with ui.page.expect_response("**/api/walls"):
        open_today(ui, a_day(lead=on_the_first_wall(answer)))

    because = ui.page.locator("#view .label-kicker .today-because")
    expect(because).to_have_text(re.compile(said), use_inner_text=True)
    wall_id = answer["walls"][0]["wall_id"]
    expect(because.get_by_role("link", name="The hall")).to_have_attribute("href", f"#walls?wall={wall_id}")


def test_the_wall_is_named_though_the_walls_cannot_be_read(ui, seeded_service):
    answer = a_wall_answer(ui, None)
    ui.serve("**/api/walls", (500, {"error": "the walls could not be read"}))
    with ui.page.expect_response("**/api/walls"):
        open_today(ui, a_day(lead=on_the_first_wall(answer)))

    expect(ui.page.locator("#view .today-because")).to_have_text("On The hall now.", use_inner_text=True)
    expect(ui.page.locator("#error")).to_be_hidden()


# -- some that share something ---------------------------------------------------------------


def a_thread(works=THREAD) -> dict:
    return {"kind": "subject", "value": "sunset", "works": works}


def test_a_thread_is_hung_on_one_line_under_what_it_shares(ui):
    open_today(ui, a_day(lead=a_lead(), thread=a_thread()))
    thread = section(ui, "Four at sunset")

    expect(thread.locator("li .hang-title")).to_have_text([f"Study t{at}" for at in range(4)], use_inner_text=True)
    ui.page.wait_for_function("() => document.querySelector('.today-thread li').style.width")
    middles = thread.locator("li .picture").evaluate_all(
        "(all) => all.map((n) => n.getBoundingClientRect()).map((b) => [Math.round(b.top + b.height / 2), Math.round(b.height)])"
    )
    # Two, for a whole pixel's rounding; and of different heights, or one line of tops would pass.
    assert len({middle for middle, _ in middles}) <= 2, middles
    assert len({height for _, height in middles}) > 1, middles


def test_a_thread_can_be_walked_through_from_its_first(ui):
    open_today(ui, a_day(lead=a_lead(), thread=a_thread()))
    section(ui, "Four at sunset").get_by_role("button", name="Walk through").click()

    viewer = ui.page.locator("dialog.looking[open]")
    expect(viewer).to_have_attribute("aria-label", "Four at sunset")
    expect(viewer.locator(".label-title")).to_have_text("Study t0", use_inner_text=True)
    ui.page.keyboard.press("ArrowRight")
    expect(viewer.locator(".label-title")).to_have_text("Study t1", use_inner_text=True)


@pytest.mark.parametrize("stuck", [0, 1], ids=["all-of-it", "one-left-off"])
def test_a_thread_is_hung_together_on_a_wall(ui, seeded_service, stuck):
    """The walls with the works on them, then the works sent in their order, then said where they are, and which are not."""
    wall = ui.page.request.get(f"{ui.base_url}/api/walls").json()["walls"][0]
    left_off = ExclusionOut(artwork_id="t0", title="Study t0", reason="no_image", detail="It has no picture yet.")
    built = ManifestOut(
        wall_id=wall["wall_id"],
        wall_name=wall["name"],
        theme=a_theme(),
        entries=[],
        exclusions=[left_off] * stuck,
        considered=4,
        rotation_interval_seconds=300,
        shuffle=False,
        arranged=False,
        summary="4 works.",
    )
    ui.serve("**/api/walls/*/selection", built.model_dump(mode="json"))
    open_today(ui, a_day(lead=a_lead(), thread=a_thread()))
    thread = section(ui, "Four at sunset")

    thread.get_by_role("button", name="Hang these together").click()
    expect(the_walls(ui)).to_contain_text(f"Hang these 4 works on {wall['name']}", use_inner_text=True)
    with ui.page.expect_request("**/api/walls/*/selection") as sent:
        wall_to_press(ui, wall["name"]).click()

    assert json.loads(sent.value.post_data) == {"artwork_ids": ["t0", "t1", "t2", "t3"]}
    said = thread.get_by_role("status")
    expect(said).to_have_text(hung_words("These 4 works", wall["name"]), use_inner_text=True)
    if stuck:
        expect(said).to_contain_text("1 of the 4 cannot be shown yet: It has no picture yet.", use_inner_text=True)
    expect(thread.get_by_role("button", name=f"Take these 4 works down from {wall['name']}")).to_be_visible()


# -- do you know this one? ----------------------------------------------------------------------


def the_part(ui, work=HIDDEN, **options):
    open_today(ui, a_day(lead=a_lead(), detail={"work": work, "region": REGION}), **options)
    band = section(ui, "Do you know this one?")
    band.scroll_into_view_if_needed()
    ui.page.wait_for_function(
        "() => document.querySelector('.part img').naturalWidth && document.querySelector('.part img').style.transform"
    )
    return band


def test_nothing_gives_the_picture_away_until_it_is_asked_for(ui):
    """Not in words, a name for a screen reader, a title, an address, or anything else on the page."""
    band = the_part(ui)

    page = ui.page.content()
    for giveaway in ("Gas Station", "at Dusk", "1940", "#work/hidden"):
        assert giveaway not in page, f"{giveaway!r} is on the page"
    expect(band.locator("img")).to_have_attribute("alt", "A part of a picture in your collection")

    band.get_by_role("button", name="Show me the whole").click()

    expect(band.get_by_role("heading", level=3)).to_have_text("Gas Station at Dusk", use_inner_text=True)
    expect(band.locator("[aria-live='polite']")).to_contain_text("Edward Hopper", use_inner_text=True)
    expect(band.locator("img")).to_have_attribute("alt", "Gas Station at Dusk, Edward Hopper")
    expect(band.get_by_role("link", name="More about it")).to_have_attribute("href", "#work/hidden?from=today")


def test_the_keyboard_stays_where_it_was_and_can_go_back(ui):
    band = the_part(ui)
    band.get_by_role("button", name="Show me the whole").focus()
    ui.page.keyboard.press("Enter")

    back = band.get_by_role("button", name="Back to the part")
    expect(back).to_be_focused()
    ui.page.keyboard.press("Enter")
    expect(band.get_by_role("button", name="Show me the whole")).to_be_focused()
    # It has been named, and is not unnamed.
    expect(band.get_by_role("heading", level=3)).to_have_text("Gas Station at Dusk", use_inner_text=True)


#: The picture against the band it is seen through.
WHERE = """() => { const [p, b] = ['.part img', '.part-stage'].map((at) => document.querySelector(at).getBoundingClientRect());
  return { across: p.width / b.width,
           covers: p.left <= b.left + 1 && p.top <= b.top + 1 && p.right >= b.right - 1 && p.bottom >= b.bottom - 1,
           within: p.left >= b.left && p.top >= b.top && p.right <= b.right && p.bottom <= b.bottom }; }"""


@pytest.mark.parametrize("size", [WIDE, PHONE], ids=["wide", "phone"])
@pytest.mark.parametrize("shape", [(6000, 4500), (6000, 2000), (2000, 4400)], ids=["usual", "three-to-one", "scroll"])
def test_the_part_fills_the_band_and_then_the_whole_stands_in_it(ui, size, shape):
    ui.page.emulate_media(reduced_motion="reduce")
    band = the_part(ui, a_pictured_work("hidden", *shape, title="Gas Station at Dusk"), size=size)

    part = ui.page.evaluate(WHERE)
    assert part["covers"], part
    assert part["across"] > 1.5, part

    band.get_by_role("button", name="Show me the whole").click()
    # No movement was asked for, so there is none to wait for: this is where it is.
    whole = ui.page.evaluate(WHERE)
    assert whole["within"], whole
    card = band.locator(".part-card").bounding_box()  # one-shot: nothing moves it
    picture = band.locator("img").bounding_box()  # one-shot: nothing moves it
    apart = picture["x"] >= card["x"] + card["width"] or picture["y"] + picture["height"] <= card["y"] + 1
    assert apart, f"the card is over the picture: {card}, {picture}"


@pytest.mark.parametrize(("motion", "moves"), [("no-preference", True), ("reduce", False)])
def test_it_draws_back_in_one_movement_or_in_none(ui, motion, moves):
    ui.page.emulate_media(reduced_motion=motion)
    band = the_part(ui)
    ui.page.evaluate("""() => { window.moved = [];
      document.querySelector('.part img').addEventListener('transitionrun', (e) => window.moved.push(e.propertyName)); }""")

    band.get_by_role("button", name="Show me the whole").click()

    if moves:
        ui.page.wait_for_function("() => window.moved.length")
        assert ui.page.evaluate("() => window.moved") == ["transform"]
    ui.page.wait_for_function(f"() => ({WHERE})().within")
    if not moves:
        assert ui.page.evaluate("() => window.moved") == []


@pytest.mark.parametrize(("pixels", "full"), [((6000, 4500), True), ((1200, 900), False)], ids=["a-large-scan", "a-small-one"])
def test_the_full_picture_is_fetched_only_where_the_band_can_show_it(ui, pixels, full):
    """The large copy is 1,536 across: a part of it stretched over a wide window is a smear, and
    a picture with no more pixels than that has nothing to add."""
    band = the_part(ui, a_pictured_work("hidden", *pixels, title="Gas Station at Dusk"))

    if full:
        expect(band.locator("img")).to_have_attribute("src", "/api/works/hidden/picture")
    else:
        ui.page.wait_for_load_state("networkidle")
        expect(band.locator("img")).to_have_attribute("src", "/api/works/hidden/thumbnail?size=large")
        assert not ui.requests_matching("/api/works/hidden/picture")


def test_a_part_of_a_picture_that_will_not_load_is_no_question(ui):
    asked = []

    def gone(route):
        asked.append(route.request.url)
        route.fulfill(status=404, body="")

    open_today(ui, a_day(lead=a_lead(), detail={"work": HIDDEN, "region": REGION}, waiting=1))
    ui.page.route("**/api/works/hidden/**", gone)
    ui.page.reload()

    ui.page.locator("#view .today-waiting").scroll_into_view_if_needed()
    expect(section(ui, "Do you know this one?")).to_have_count(0)
    assert asked, "the part left the page before its picture had been asked for"


# -- from the museums -------------------------------------------------------------------------------


def test_the_finds_are_hung_with_their_reasons_and_a_keep(ui):
    offers = [
        an_offered_work("Q1", title="Irises"),
        an_offered_work(
            "Q2", title="The Sower", reasons=[{"kind": "movement", "value": "Realism"}, {"kind": "surprise", "value": None}]
        ),
        an_offered_work("Q3", title="Sunflowers", state="getting"),
    ]
    open_today(ui, a_day(lead=a_lead()), a_finds_answer(*offers))
    finds = section(ui, "From the museums")

    expect(finds.locator(".hang-title")).to_have_text(["Irises", "The Sower", "Sunflowers"], use_inner_text=True)
    # Against what is held, and not against one picture, which is how a work's own page says it.
    expect(finds.locator(".hang-why")).to_have_text(
        ["You have work by Vincent van Gogh", "You have some Realism", "You have work by Vincent van Gogh"], use_inner_text=True
    )
    expect(finds.get_by_role("link", name=re.compile("Irises"))).to_have_attribute("href", "#work/Q1?from=today")
    expect(finds.get_by_role("button", name=re.compile("^Keep"))).to_have_count(2)

    ui.serve("**/api/gets", GetOut(run=a_run(), skipped=[]).model_dump(mode="json"))
    with ui.page.expect_request("**/api/gets") as sent:
        finds.get_by_role("button", name="Keep Irises").click()
    assert json.loads(sent.value.post_data) == {"qids": ["Q1"], "keep": True}


def test_the_page_does_not_wait_for_the_museums(ui):
    """Everything else is there while they are asked, and what is under them has been given its place."""
    held, hold = held_requests()
    ui.serve("**/api/today", a_day(lead=a_lead(), thread=a_thread(), waiting=2))
    serve_pictures(ui, [LEAD, *THREAD])
    ui.page.route("https://commons.wikimedia.org/**", a_commons_picture)
    ui.page.route("**/api/today/finds", hold)
    ui.open("#today")

    expect(headings(ui)).to_have_text(["Nighthawks", "Four at sunset", "From the museums"], use_inner_text=True)
    expect(ui.page.locator("#view .today-waiting")).to_be_visible()
    finds = section(ui, "From the museums")
    assert finds.bounding_box()["height"] > 300  # one-shot: held open, whose size nothing is changing

    held[0].fulfill(
        status=200, content_type="application/json", body=json.dumps(a_finds_answer(an_offered_work("Q1", title="Irises")))
    )
    expect(finds.locator(".hang-title")).to_have_text(["Irises"], use_inner_text=True)


def test_a_file_commons_no_longer_has_is_not_offered(ui):
    def one_is_gone(route):
        if "Q2" in route.request.url:
            route.fulfill(status=404, body="")
        else:
            a_commons_picture(route)

    offers = [an_offered_work(f"Q{at}", title=f"Offered {at}") for at in (1, 2, 3)]
    open_today(ui, a_day(lead=a_lead()), a_finds_answer(*offers), commons=one_is_gone)

    finds = section(ui, "From the museums")
    expect(finds.locator(".hang-title")).to_have_text(["Offered 1", "Offered 3"], use_inner_text=True)
    expect(finds.locator(".picture-absent")).to_have_count(0)


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (a_finds_answer(state="gathering"), "They will be here in a little while."),
        (a_finds_answer(state="unavailable", reason="registry_unavailable"), "The museums cannot be reached just now"),
        ((500, {"error": "the finds could not be read"}), "could not be read just now"),
    ],
    ids=["gathering", "out-of-reach", "refused"],
)
def test_with_no_finds_the_page_says_why_in_a_line(ui, answer, said):
    open_today(ui, a_day(lead=a_lead(), waiting=1), answer)

    finds = section(ui, "From the museums")
    expect(finds.locator("[aria-live='polite']")).to_contain_text(said, use_inner_text=True)
    expect(finds.locator("li")).to_have_count(0)
    expect(ui.page.locator("#error"), "a part that failed was made the page's failure").to_be_hidden()


@pytest.mark.parametrize("reason", ["not_configured", "nothing_to_go_on"])
def test_finds_nobody_here_can_do_anything_about_are_left_out(ui, reason):
    open_today(ui, a_day(lead=a_lead(), thread=a_thread()), a_finds_answer(state="unavailable", reason=reason))

    expect(headings(ui)).to_have_text(["Nighthawks", "Four at sunset"], use_inner_text=True)


def test_finds_still_being_gathered_arrive_by_themselves(ui):
    ui.page.clock.install()
    open_today(
        ui, a_day(lead=a_lead()), [a_finds_answer(state="gathering"), a_finds_answer(an_offered_work("Q1", title="Irises"))]
    )
    finds = section(ui, "From the museums")
    expect(finds).to_contain_text("in a little while", use_inner_text=True)

    ui.page.clock.run_for(20_000)

    expect(finds.locator(".hang-title")).to_have_text(["Irises"], use_inner_text=True)
    expect(finds.locator("header [aria-live='polite']")).to_have_text(
        "None of these is yours yet. Looking is free.", use_inner_text=True
    )


# -- a birthday, what has not been seen, and what is waiting --------------------------------------------


def test_an_anniversary_is_said_in_words(ui):
    open_today(ui, a_day(lead=a_lead(), anniversary={"years": 75, "works": THREAD[:2]}))

    # Its hyphen is one a line does not break at.
    birthday = section(ui, "Seventy\u2011five years old this year")
    expect(birthday.locator(".hang-title")).to_have_text(["Study t0", "Study t1"], use_inner_text=True)


def test_what_has_not_been_seen_says_when_it_last_was_where_that_is_known(ui):
    long_gone = [{"work": THREAD[0], "last_hung_at": None}, {"work": THREAD[1], "last_hung_at": "2026-03-04T10:00:00+00:00"}]
    open_today(ui, a_day(lead=a_lead(), unseen=long_gone))

    unseen = section(ui, "Not seen for a while")
    expect(unseen.locator("li")).to_have_count(2)
    expect(unseen.locator("li").nth(0).locator(".hang-why")).to_have_count(0)
    expect(unseen.locator("li").nth(1).locator(".hang-why")).to_have_text(
        re.compile(r"^Last on a wall on .*\d"), use_inner_text=True
    )


@pytest.mark.parametrize(
    ("waiting", "said"),
    [
        (1, "One new arrival is waiting, whenever you like. See it"),
        (4, "Four new arrivals are waiting, whenever you like. See them"),
        (1200, "1,200 new arrivals are waiting, whenever you like. See them"),
    ],
)
def test_what_is_waiting_is_one_line_at_the_end(ui, waiting, said):
    open_today(ui, a_day(lead=a_lead(), thread=a_thread(), waiting=waiting))

    last = ui.page.locator("#view > :last-child")
    expect(last).to_have_text(said, use_inner_text=True)
    expect(last.get_by_role("link")).to_have_attribute("href", "#to_review")


@pytest.mark.parametrize(
    ("titles", "said"),
    [
        (["The Night Watch"], "Your scan of The Night Watch may show only part of the picture."),
        (["The Night Watch", "Whaam!"], "Your scans of The Night Watch and Whaam! may show only part of the picture."),
        (["A", "B", "C", "D"], "Your scans of A, B and C may show only part of the picture."),
    ],
)
def test_a_scan_in_question_is_named_and_leads_to_its_page(ui, titles, said):
    works = [{"artwork_id": f"work-{n}", "title": title} for n, title in enumerate(titles)]
    open_today(ui, a_day(lead=a_lead(), waiting=1, scans_to_check=works))

    last = ui.page.locator("#view > :last-child")
    expect(last).to_have_text(said, use_inner_text=True)
    expect(last.get_by_role("link").first).to_have_attribute("href", "#work/work-0?from=today")
    expect(ui.page.locator("#view .today-waiting")).to_have_count(2)


# -- days with less on them ----------------------------------------------------------------------------------


def test_a_part_with_nothing_in_it_is_not_there(ui):
    """No name over nothing and no line saying so: the page closes over the place."""
    open_today(ui, a_day(lead=a_lead(), thread=a_thread()))

    expect(headings(ui)).to_have_text(["Nighthawks", "Four at sunset"], use_inner_text=True)
    expect(ui.page.locator("#view .today-waiting")).to_have_count(0)


def test_a_collection_of_one_has_a_way_to_a_second(ui):
    open_today(ui, a_day(lead=a_lead()))

    onward = section(ui, "Something to hang beside it")
    expect(onward.get_by_role("link", name="Look for another")).to_have_attribute("href", "#discover")


def test_the_way_to_a_second_gives_way_to_pictures(ui):
    open_today(ui, a_day(lead=a_lead()), a_finds_answer(an_offered_work("Q1", title="Irises")))

    expect(section(ui, "From the museums").locator("li")).to_have_count(1)
    expect(headings(ui)).to_have_text(["Nighthawks", "From the museums"], use_inner_text=True)


#: What the server carries for a first page: known works, and how large each picture is.
FIRST = [
    an_offered_work(
        work.qid,
        title=work.title,
        artist=work.artist,
        year=work.year,
        image=work.image,
        reasons=[{"kind": "chosen", "value": None}],
        picture={"width": pixels_of(work)[0], "height": pixels_of(work)[1]},
    )
    for work in FIRST_EDITION[:8]
]


def beginnings(ui):
    return ui.page.get_by_role("list", name="Pictures to begin with")


def in_their_shapes(route) -> None:
    """Commons, answering each of `FIRST` in its own shape."""
    [work] = [work for work in FIRST if route.request.url.startswith(work.image)]
    route.fulfill(status=200, content_type="image/jpeg", body=a_jpeg(500, round(500 * work.picture.height / work.picture.width)))


def test_an_empty_collection_is_told_what_arrt_is_and_shown_pictures(ui):
    chosen = [{"kind": "chosen", "value": None}]
    offered = [an_offered_work(qid, title=title, reasons=chosen) for qid, title in (("Q1", "Irises"), ("Q2", "The Sower"))]
    open_today(ui, a_day(), a_finds_answer(*offered))

    # One place: the pictures, under a sentence saying what this is and the other way to begin.
    welcome = ui.page.locator("#view > .room")
    expect(welcome).to_contain_text("hangs them on the walls of your home", use_inner_text=True)
    elsewhere = welcome.locator(".welcome-words").get_by_role("link")
    expect(elsewhere).to_have_count(1)
    expect(elsewhere).to_have_attribute("href", "#discover")
    expect(beginnings(ui).locator(".hang-title")).to_have_text(["Irises", "The Sower"], use_inner_text=True)
    expect(welcome.get_by_role("button", name=re.compile("^Keep"))).to_have_count(2)
    # The server chooses them: the page names no work of its own to ask about.
    assert not ui.requests_matching("/beyond")


@pytest.mark.parametrize(("size", "abreast"), [(WIDE, 4), (PHONE, 2)], ids=["wide", "phone"])
def test_an_empty_collection_s_first_screen_is_pictures_in_their_places_before_they_come(ui, size, abreast):
    """The first row whole, each at its own shape, with its Keep; and not one of them moves as they arrive."""
    held, hold = held_requests()
    open_today(ui, a_day(), a_finds_answer(*FIRST), size=size, commons=hold)
    expect(beginnings(ui).locator("li")).to_have_count(len(FIRST))
    ui.page.evaluate("() => document.fonts.ready.then(() => true)")

    measure = """(list) => {
      const bar = document.querySelector('.front').getBoundingClientRect();
      const foot = bar.top > innerHeight / 2 ? bar.top : innerHeight;
      return [...list.querySelectorAll('li')].map((item) => {
        const [all, picture] = [item, item.querySelector('.picture')].map((node) => node.getBoundingClientRect());
        return { top: Math.round(all.top), shape: picture.width / picture.height, matted: item.hasAttribute('data-matted'),
                 whole: all.bottom <= foot, image: picture.bottom <= foot, wide: Math.round(picture.width) };
      });
    }"""
    before = beginnings(ui).evaluate(measure)
    first = [each for each in before if each["top"] == before[0]["top"]]
    assert len(first) >= abreast, before
    assert all(each["whole"] for each in first), before
    # Whole, never cut to fit: a frame has its picture's shape, or holds it whole on a mat.
    for each, work in zip(before, FIRST, strict=True):
        assert each["matted"] or each["shape"] == pytest.approx(work.picture.width / work.picture.height, rel=0.02), work.title

    ui.page.route("https://commons.wikimedia.org/**", in_their_shapes)
    for route in held:
        in_their_shapes(route)
    ui.page.wait_for_function(
        "(many) => [...document.querySelectorAll('#view .hang img')].filter((image) => image.naturalWidth).length >= many",
        arg=abreast,
    )
    assert beginnings(ui).evaluate(measure) == before


def test_an_empty_collection_s_pictures_arrive_by_themselves_once_gathered(ui):
    """A new server is still gathering its first when the page it opens on is first seen."""
    ui.page.clock.install()
    open_today(ui, a_day(), [a_finds_answer(state="gathering"), a_finds_answer(an_offered_work("Q1", title="Irises"))])
    expect(ui.page.get_by_role("link", name="Find a first picture")).to_be_visible()
    expect(beginnings(ui)).to_have_count(0)

    ui.page.clock.run_for(20_000)

    expect(beginnings(ui).locator(".hang-title")).to_have_text(["Irises"], use_inner_text=True)


@pytest.mark.parametrize("answer", [a_finds_answer(state="unavailable", reason="not_configured"), (500, {"error": "no"})])
def test_an_empty_collection_with_no_pictures_to_show_is_still_a_page(ui, answer):
    failures = []
    ui.page.on("pageerror", lambda error: failures.append(str(error)))
    with ui.page.expect_response("**/api/today/finds"):
        open_today(ui, a_day(waiting=1), answer)

    expect(ui.page.get_by_role("link", name="Find a first picture")).to_be_visible()
    expect(ui.page.locator("#view .today-waiting")).to_be_visible()
    expect(headings(ui)).to_have_count(0)
    expect(ui.page.locator("#error")).to_be_hidden()
    assert not failures, failures


@pytest.mark.parametrize("sized", [True, False], ids=["sizes known", "sizes not known"])
def test_with_commons_out_of_reach_the_words_are_the_page_and_no_empty_frame_is(ui, sized):
    finds = FIRST if sized else [an_offered_work("Q1", title="Irises")]
    open_today(ui, a_day(), a_finds_answer(*finds), commons=lambda route: route.abort())

    expect(ui.page.get_by_role("link", name="Find a first picture")).to_be_visible()
    expect(ui.page.locator("#view .hang")).to_have_count(0)


# -- the awkward ones -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, PHONE], ids=["wide", "phone"])
def test_nothing_known_of_a_picture_but_a_long_name(ui, size):
    """No mat, maker, date, medium or size: no trace of any, and nothing past the window's edge."""
    title = "A View Toward the Harbour in the Winter of the Great Storm, with Fishermen Mending Nets, from the East Side at Dawn"
    bare = a_pictured_work("lead", 3000, 2000, mat=None, title=title, date_created=None, year=None)
    open_today(ui, a_day(lead=a_lead(bare, "chosen", None), thread=a_thread()), size=size)

    label = ui.page.locator("#view .room-work .wall-label")
    expect(label.locator(".label-title")).to_have_text(title, use_inner_text=True)
    expect(label.locator("> *")).to_have_count(3)
    assert ui.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")


def test_the_page_s_headings_nest(ui):
    day = a_day(lead=a_lead(), thread=a_thread(), detail={"work": HIDDEN, "region": REGION})
    open_today(ui, day)
    section(ui, "Do you know this one?").get_by_role("button", name="Show me the whole").click()
    expect(ui.page.get_by_role("heading", level=3)).to_have_count(1)

    levels = ui.page.locator("#view :is(h1, h2, h3, h4)").evaluate_all("(all) => all.map((n) => Number(n.tagName[1]))")
    assert levels[0] == 1
    assert levels.count(1) == 1
    assert all(after <= before + 1 for before, after in itertools.pairwise(levels)), levels


def test_leaving_while_the_museums_are_asked_leaves_them_behind(ui, seeded_service):
    """What arrives late is this page's, and is not drawn on another."""
    held, hold = held_requests()
    ui.serve("**/api/today", a_day(lead=a_lead()))
    serve_pictures(ui, [LEAD])
    ui.page.route("https://commons.wikimedia.org/**", a_commons_picture)
    ui.page.route("**/api/today/finds", hold)
    ui.open("#today")
    expect(section(ui, "From the museums")).to_have_count(1)
    ui.page.click("#front a[data-view='walls']")
    expect(ui.page.locator("#view h1")).to_have_text("Walls", use_inner_text=True)

    with ui.page.expect_response("**/api/today/finds"):
        held[0].fulfill(status=200, content_type="application/json", body=json.dumps(NO_FINDS))
    ui.page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    expect(ui.page.locator("#view .today-onward")).to_have_count(0)

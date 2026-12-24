"""Get in the client, in a real browser against a real server.

Ruling 3: Get is an action on a selection of works the library does not hold, on
the Artist page's *Their work* and the results page, and on a work's own page.
The page stays where it is and says what started, with a link to the run.

The registry is a fake installed where the entry point builds Wikidata's. `POST
/api/gets` is answered by the test, which records what the client sent: what is
under test here is which items the client asks for, into which theme, and what it
says afterwards. The server side of a Get is `tests/integration/test_get_surface.py`'s
and `tests/integration/test_get_destination.py`'s. Themes are the real server's,
so a theme the control creates is one the catalogue holds.

Every Get names its destination, and every Get but a work card's in Ask offers the choice (the owner,
2026-10-09; that card is `test_asking.py`'s): *Add to*, the default theme first and selected, which sends no `theme_id`;
any other theme, which sends its id; or *New theme…*, created by `POST
/api/themes` before the Get starts. A name that is already a theme joins it.
"""

import json
import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from payloads import a_candidate, a_candidate_page, a_card, a_run, a_run_view, a_spend
from playwright.sync_api import expect

from arrt.library.registry import (
    RegistryArtist,
    RegistryCreator,
    RegistryWork,
    RegistryWorkEntry,
    RegistryWorkMatch,
)
from arrt.library.services.get import MAX_ITEMS_PER_GET
from arrt.persistence.discovery_records import ResolutionStatus, RunStatus, WorkProvenance

BRUEGEL = "Q43270"
HUNTERS = "Q500985"
HARVESTERS = "Q1170284"
CORN = "Q1170285"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg"
BY = RegistryCreator(qid=BRUEGEL, name="Pieter Brueghel the Elder")
GET_ID = "get-1"


@pytest.fixture
def registry():
    return FakeRegistry(
        works={
            HUNTERS: RegistryWork(qid=HUNTERS, title="The Hunters in the Snow", sitelinks=39, image=COMMONS, creators=(BY,)),
        },
        artists={
            BRUEGEL: RegistryArtist(
                qid=BRUEGEL,
                name="Pieter Brueghel the Elder",
                works=(
                    RegistryWorkEntry(qid=HUNTERS, title="The Hunters in the Snow", sitelinks=39, image=COMMONS),
                    RegistryWorkEntry(qid=HARVESTERS, title="The Harvesters", sitelinks=25),
                    RegistryWorkEntry(qid=CORN, title="The Corn Harvest", sitelinks=12, image=COMMONS),
                ),
                works_total=3,
            ),
        },
        matches={
            "harvest": [
                RegistryWorkMatch(qid=HARVESTERS, title="The Harvesters", sitelinks=25, creator=BY),
                RegistryWorkMatch(qid=CORN, title="The Corn Harvest", sitelinks=12, image=COMMONS, creator=BY),
            ]
        },
    )


@pytest.fixture
def hunters_held(services, service):
    """The Hunters in the Snow in the library, matched to its item."""
    work = service.add_artwork(title="The Hunters in the Snow")
    services.identity.set_work_identity(work.id, HUNTERS)
    return work


@pytest.fixture
def all_works(services):
    """The default theme, named as the owner's catalogue names it."""
    theme = services.display.add_theme(name="All works")
    services.display.make_default(theme.id)
    return theme


@pytest.fixture
def winter(services):
    """A theme that is not the default."""
    return services.display.add_theme(name="Winter")


def theme_names(services) -> list[str]:
    return sorted(placement.theme.name for placement in services.display.survey_themes())


def a_get(skipped=(), *, started=True) -> dict:
    run = a_run(run_id=GET_ID, kind="get", intent=None, status=RunStatus.RESOLVING_IMAGES.value)
    return {"run": run.model_dump(mode="json") if started else None, "skipped": list(skipped)}


def answer_gets(ui, answer) -> list[list[str]]:
    """Answer every Get with `answer`, and return what each one asked for."""
    sent: list[list[str]] = []

    def handler(route):
        sent.append(json.loads(route.request.post_data)["qids"])
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))

    ui.page.route("**/api/gets", handler)
    return sent


def record_gets(ui, answer) -> list[dict]:
    """Answer every Get with `answer`, and return each request's whole body."""
    bodies: list[dict] = []

    def handler(route):
        bodies.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))

    ui.page.route("**/api/gets", handler)
    return bodies


def record_writes(ui) -> list[str]:
    """Every POST the page makes, by path, in the order it made them."""
    writes: list[str] = []
    ui.page.on("request", lambda request: writes.append(request.url.split("/", 3)[3]) if request.method == "POST" else None)
    return writes


def themes_read(ui) -> None:
    """Wait for *Add to* to hold the themes rather than say it is reading them."""
    ui.page.wait_for_selector("dialog .get-into option[value='new']", state="attached")


def open_get(ui, scope="#view") -> None:
    """Open the dialog *Get N works…* opens, where *Add to* and the Get are: the
    selection's acts are in the page's toolbar, and a destination's picker is
    chosen in a dialog rather than there (ruling 1 of 2026-10-27)."""
    ui.page.click(f"{scope} button.get-open")
    themes_read(ui)


def press_get(ui) -> None:
    ui.page.click("dialog button.get-confirm")


def get_ticked(ui, scope="#view") -> None:
    """Get what is ticked, into whatever *Add to* holds."""
    if not ui.page.locator("dialog[open]").count():  # one-shot: opens the dialog only when no step before it has
        open_get(ui, scope)
    press_get(ui)


def select_mode(ui):
    """Turn *Select* on. A list's ticks and its Get live in the selection model
    every list shares (`core/selecting.js`), shown only in *Select* mode, so a
    tick is reached the way a curator reaches it."""
    ui.page.click("#view button.select-toggle")
    ui.page.wait_for_selector("#view .selection", state="visible")


def add_to(ui):
    return ui.page.locator("dialog").get_by_label("Add to", exact=True)


def new_name(ui):
    return ui.page.locator("dialog").get_by_label("New theme's name")


def tick_the_harvesters_and_get(ui):
    """Tick a work and open the Get's dialog, ready to choose where it goes."""
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']").check()
    open_get(ui)


def reopen_with(ui, row: str) -> None:
    """Tick another work and open the dialog again: a Get clears the ticks and
    closes the dialog, so what it left chosen is read in the next one."""
    ui.page.locator(f"section[aria-labelledby='their-work'] li:has-text('{row}') input[type='checkbox']").check()
    open_get(ui)


def get_status(ui):
    """The sentence a Get leaves beside its control."""
    return ui.page.locator("#view .get-status")


def into_cell(ui):
    """The first run's *Into* cell in Queue, found by its heading."""
    headings = ui.page.locator("#view thead th").all_text_contents()  # one-shot: the column's place, read once the table is drawn
    return ui.page.locator("#view tbody tr").first.locator("td").nth(headings.index("Into"))


# -- the Artist page ---------------------------------------------------------------


def test_their_work_gets_exactly_the_ticked_works_the_library_does_not_hold(ui, hunters_held, all_works):
    sent = answer_gets(ui, a_get())
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    theirs = ui.page.locator("section[aria-labelledby='their-work']")

    # A box is there on a work the library does not hold, so the works have drawn
    # when the held one is found to have none.
    expect(theirs.locator("li:has-text('The Harvesters') input[type='checkbox']")).to_have_count(1)
    expect(
        theirs.locator("li:has-text('The Hunters in the Snow') input[type='checkbox']"), "a held work has no box"
    ).to_have_count(0)
    # In the toolbar, *Get…* opens the choice; the dialog's button is the Get.
    button = ui.page.locator("#view button.get-open")
    expect(button).to_have_text("Get…", use_inner_text=True)
    expect(button).to_be_disabled()
    theirs.locator("li:has-text('The Harvesters') input[type='checkbox']").check()
    theirs.locator("li:has-text('The Corn Harvest') input[type='checkbox']").check()
    expect(button).to_have_text("Get 2 works…", use_inner_text=True)
    open_get(ui)
    expect(ui.page.locator("dialog button.get-confirm")).to_have_text("Get 2 works", use_inner_text=True)
    press_get(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert sent == [[HARVESTERS, CORN]]
    expect(get_status(ui)).to_have_text("Getting 2 works into All works. Open the Get", use_inner_text=True)
    # The dialog closed before the sentence took the keyboard, or its close would
    # have handed focus back to *Get…* over it.
    expect(ui.page.locator("dialog[open]")).to_have_count(0)
    assert ui.page.evaluate("() => document.activeElement.classList.contains('get-status')")
    expect(theirs.locator("input[type='checkbox']:checked"), "the ticks are cleared once got").to_have_count(0)
    expect(button).to_be_disabled()


@pytest.mark.parametrize("leave", ["Escape", "Cancel"])
def test_leaving_the_get_dialog_gets_nothing_and_returns_to_get(ui, all_works, leave):
    """Asserted from what was sent: a dialog that closed after starting a Get
    would pass a check of the page alone."""
    bodies = record_gets(ui, a_get())
    tick_the_harvesters_and_get(ui)

    if leave == "Escape":
        ui.page.keyboard.press("Escape")
    else:
        ui.page.click("dialog button:text-is('Cancel')")

    ui.page.wait_for_selector("dialog", state="detached")
    assert bodies == []
    assert ui.page.evaluate("() => document.activeElement.classList.contains('get-open')")
    expect(
        ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']")
    ).to_be_checked()


def test_unticking_the_last_work_disables_get_again(ui):
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    box = ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']")
    box.wait_for()
    button = ui.page.locator("#view button.get-open")

    box.check()
    # The state it returns to is the one it began in, so say the tick took.
    expect(button).to_have_text("Get 1 work…", use_inner_text=True)
    box.uncheck()

    expect(button).to_have_text("Get…", use_inner_text=True)
    expect(button).to_be_disabled()


def test_the_announcement_opens_the_run(ui):
    answer_gets(ui, a_get())
    ui.serve(f"**/api/runs/{GET_ID}", a_run_view(a_run(run_id=GET_ID, kind="get", intent=None)))
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']").check()
    get_ticked(ui)

    ui.page.click("#view .get-status a:text-is('Open the Get')")

    ui.page.wait_for_function(f"() => window.location.hash.startsWith('#get/{GET_ID}')")


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        pytest.param(
            a_get([{"qid": CORN, "reason": "being_got"}]),
            "Getting 1 work into All works. Left out: 1 is already being got. Open the Get",
            id="one left out",
        ),
        pytest.param(
            a_get([{"qid": HARVESTERS, "reason": "not_found"}, {"qid": CORN, "reason": "not_found"}], started=False),
            "Nothing was started. Left out: 2 are not works Wikidata has.",
            id="everything left out",
        ),
    ],
)
def test_what_a_get_left_out_is_said(ui, answer, said, all_works):
    answer_gets(ui, answer)
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    theirs = ui.page.locator("section[aria-labelledby='their-work']")
    theirs.locator("li:has-text('The Harvesters') input[type='checkbox']").check()
    theirs.locator("li:has-text('The Corn Harvest') input[type='checkbox']").check()

    get_ticked(ui)

    ui.page.wait_for_function("() => document.querySelector('#view .get-status').textContent.length > 0")
    expect(get_status(ui)).to_have_text(said, use_inner_text=True)


def test_a_refused_get_is_said_beside_get_and_keeps_the_ticks(ui):
    """The refusal sits after the Get it refused, naming the act, and the ticks
    and the button stay so that trying again is one press (`core/acting.js`)."""
    ui.serve(
        "**/api/gets",
        (400, {"error": "A Get names its works by their Wikidata items, and Wikidata is not configured on this server."}),
    )
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    box = ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']")
    box.check()
    open_get(ui)
    # The dialog's Get, which stays open on a refusal so trying again is one press.
    get = ui.page.locator("dialog button.get-confirm")

    get.click()

    assert ui.said_beside(get) == (
        "Couldn't get 1 work: A Get names its works by their Wikidata items, and Wikidata is not configured on this server. "
        "Nothing was changed."
    )
    expect(box).to_be_checked()
    expect(get).to_be_enabled()
    expect(ui.page.locator("dialog[open]"), "the dialog stays open, so trying again is one press").to_have_count(1)


# -- more works than one Get may ask for -----------------------------------------------

#: The longest list the registry gives an artist or a topic: fifty, and those with a picture put in among them.
MANY = 74


@pytest.fixture
def all_ticked(ui, registry, all_works):
    """An artist's page with every work of a list of 74 chosen by *Select all*."""
    registry.artists[BRUEGEL] = RegistryArtist(
        qid=BRUEGEL,
        name="Pieter Brueghel the Elder",
        works=tuple(RegistryWorkEntry(qid=f"Q{at}", title=f"Village {at}", sitelinks=MANY - at) for at in range(1, MANY + 1)),
        works_total=MANY,
    )
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    ui.page.click("#view button.select-all")
    expect(ui.page.locator("#view button.get-open")).to_have_text(f"Get {MANY} works…", use_inner_text=True)


def gets_as_the_server(ui, unaskable: set[str]) -> list[list[str]]:
    """Every Get answered as `GetService.start` answers it, and what each asked for: one too
    long, or that names one of `unaskable`, starts nothing."""
    sent: list[list[str]] = []

    def handler(route):
        qids = json.loads(route.request.post_data)["qids"]
        sent.append(qids)
        if len(qids) > MAX_ITEMS_PER_GET:
            route.fulfill(status=400, json={"error": f"A Get asks for at most {MAX_ITEMS_PER_GET} works."})
        elif unaskable.intersection(qids):
            route.fulfill(status=400, json={"error": "Wikidata could not be asked just now. Try again."})
        else:
            run = a_run(run_id=f"get-{len(sent)}", kind="get", intent=None, status=RunStatus.RESOLVING_IMAGES.value)
            route.fulfill(json={"run": run.model_dump(mode="json"), "skipped": []})

    ui.page.route("**/api/gets", handler)
    return sent


def test_everything_on_a_long_list_is_got(ui, all_ticked):
    sent = gets_as_the_server(ui, set())
    get_ticked(ui)

    expect(get_status(ui)).to_have_text(
        f"Getting {MANY} works into All works. Open Get 1 of 2 Open Get 2 of 2", use_inner_text=True
    )
    assert [len(qids) for qids in sent] == [MAX_ITEMS_PER_GET, MANY - MAX_ITEMS_PER_GET]
    assert sorted(qid for qids in sent for qid in qids) == sorted(f"Q{at}" for at in range(1, MANY + 1))
    expect(ui.page.locator("#view input[type='checkbox']:checked")).to_have_count(0)
    ui.serve("**/api/runs/get-2", a_run_view(a_run(run_id="get-2", kind="get", intent=None)))
    get_status(ui).get_by_role("link", name="Open Get 2 of 2").click()
    ui.page.wait_for_function("() => window.location.hash.startsWith('#get/get-2')")


def test_the_part_of_a_long_list_that_was_refused_is_said_and_stays_ticked(ui, all_ticked):
    """The first part is refused, and the second is asked for all the same."""
    unaskable = {"Q1"}
    sent = gets_as_the_server(ui, unaskable)
    get_ticked(ui)

    expect(get_status(ui)).to_have_text(
        "Getting 24 works into All works. 50 works were not asked for: Wikidata could not be asked just now. Try again. "
        "Open the Get",
        use_inner_text=True,
    )
    expect(ui.page.locator("#view input[type='checkbox']:checked")).to_have_count(MAX_ITEMS_PER_GET)
    expect(ui.page.locator("#view button.get-open")).to_have_text("Get 50 works…", use_inner_text=True)

    unaskable.clear()
    get_ticked(ui)
    expect(get_status(ui)).to_have_text("Getting 50 works into All works. Open the Get", use_inner_text=True)
    assert sent[2] == sent[0]


def test_a_long_list_no_part_of_which_was_answered_claims_nothing_of_either(ui, all_ticked):
    """Refused, and then cut off: the second may have been taken, so nothing says that nothing changed."""
    unaskable = {"Q1"}
    sent = gets_as_the_server(ui, unaskable)
    ui.page.route("**/api/gets", lambda route: route.abort() if sent else route.fallback())
    open_get(ui)
    get = ui.page.locator("dialog button.get-confirm")
    get.click()

    assert ui.said_beside(get) == "Couldn't get 74 works: the server didn't answer."
    expect(ui.page.locator("#view input[type='checkbox']:checked")).to_have_count(MANY)


# -- the results page ----------------------------------------------------------------


def test_the_results_page_gets_the_ticked_wikidata_works(ui):
    sent = answer_gets(ui, a_get())
    ui.open("#search?q=harvest")
    select_mode(ui)
    box = ui.page.locator("#view .results-list li:has-text('The Corn Harvest') input[type='checkbox']")
    box.wait_for()

    box.check()
    get_ticked(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert sent == [[CORN]]


def tick_the_corn_harvest_in_the_results(ui) -> None:
    """Search results hold both halves of a selection, so both dialogs' openers
    share its toolbar; tick a work Wikidata has and open the Get's."""
    ui.open("#search?q=harvest")
    select_mode(ui)
    box = ui.page.locator("#view .results-list li:has-text('The Corn Harvest') input[type='checkbox']")
    box.wait_for()
    box.check()
    open_get(ui)


def test_the_results_page_gets_into_a_chosen_theme(ui, winter, all_works):
    bodies = record_gets(ui, a_get())
    tick_the_corn_harvest_in_the_results(ui)

    add_to(ui).select_option(label="Winter")
    press_get(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert bodies == [{"qids": [CORN], "theme_id": winter.id}]
    expect(get_status(ui)).to_have_text("Getting 1 work into Winter. Open the Get", use_inner_text=True)


def test_the_results_page_gets_into_a_new_theme_it_makes_first(ui, services, all_works):
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    tick_the_corn_harvest_in_the_results(ui)

    add_to(ui).select_option(label="New theme…")
    new_name(ui).fill("Harvests")
    press_get(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    created = next(p.theme for p in services.display.survey_themes() if p.theme.name == "Harvests")
    assert writes == ["api/themes", "api/gets"], "the theme exists before the Get that names it starts"
    assert bodies == [{"qids": [CORN], "theme_id": created.id}]
    expect(get_status(ui)).to_have_text("Getting 1 work into Harvests. Open the Get", use_inner_text=True)


# -- one work's page -----------------------------------------------------------------


def test_a_work_not_held_is_got_from_its_own_page(ui, all_works):
    sent = answer_gets(ui, a_get())
    ui.open(f"#work/{HUNTERS}")
    button = ui.page.locator("#view button:text-is('Get this work')")

    button.click()

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert sent == [[HUNTERS]]
    expect(get_status(ui)).to_have_text("Getting 1 work into All works. Open the Get", use_inner_text=True)
    expect(button, "got once, a second press would only be left out").to_be_disabled()
    expect(ui.page.locator("#view button:has-text('Search museums'), #view :is(a, button):has-text('Ask about')")).to_have_count(
        0
    )


# -- where the works go: Add to ----------------------------------------------------


def test_add_to_is_a_labelled_select_with_the_default_first_and_selected(ui, winter, all_works):
    """The default first whatever order the themes were made in, then the others, then New theme…."""
    tick_the_harvesters_and_get(ui)

    picker = add_to(ui)
    assert picker.evaluate("node => node.tagName") == "SELECT"
    expect(picker.locator("option")).to_have_text(["All works", "Winter", "New theme…"], use_inner_text=True)
    assert picker.evaluate("node => node.selectedOptions[0].textContent") == "All works"
    expect(new_name(ui), "no name is asked for until New theme… is").to_be_hidden()


def test_the_default_sends_no_theme_id_and_the_confirmation_names_it(ui, winter, all_works):
    bodies = record_gets(ui, a_get())
    tick_the_harvesters_and_get(ui)

    get_ticked(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert bodies == [{"qids": [HARVESTERS]}], "the default is the absence of a theme_id, never a null or the default's id"
    expect(get_status(ui)).to_have_text("Getting 1 work into All works. Open the Get", use_inner_text=True)


def test_picking_a_theme_sends_its_id_and_the_confirmation_names_it(ui, winter, all_works):
    bodies = record_gets(ui, a_get())
    tick_the_harvesters_and_get(ui)

    add_to(ui).select_option(label="Winter")
    get_ticked(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert bodies == [{"qids": [HARVESTERS], "theme_id": winter.id}]
    expect(get_status(ui)).to_have_text("Getting 1 work into Winter. Open the Get", use_inner_text=True)


def test_a_new_name_creates_the_theme_first_and_sends_its_id(ui, services, all_works):
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    tick_the_harvesters_and_get(ui)

    add_to(ui).select_option(label="New theme…")
    new_name(ui).fill("16th century")
    press_get(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    created = next(p.theme for p in services.display.survey_themes() if p.theme.name == "16th century")
    assert writes == ["api/themes", "api/gets"], "the theme exists before the Get that names it starts"
    assert bodies == [{"qids": [HARVESTERS], "theme_id": created.id}]
    expect(get_status(ui)).to_have_text("Getting 1 work into 16th century. Open the Get", use_inner_text=True)
    reopen_with(ui, "The Corn Harvest")
    assert add_to(ui).evaluate("node => node.selectedOptions[0].textContent") == "16th century", "the new theme stays chosen"
    expect(new_name(ui)).to_be_hidden()


def test_a_second_get_into_a_new_theme_joins_it_rather_than_making_another(ui, services, all_works):
    bodies = record_gets(ui, a_get())
    tick_the_harvesters_and_get(ui)
    add_to(ui).select_option(label="New theme…")
    new_name(ui).fill("16th century")
    press_get(ui)
    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")

    reopen_with(ui, "The Corn Harvest")
    with ui.page.expect_response("**/api/gets"):
        press_get(ui)

    assert theme_names(services) == ["16th century", "All works"]
    assert len(bodies) == 2
    assert bodies[0]["theme_id"] == bodies[1]["theme_id"]


def test_a_typed_name_that_is_already_a_theme_joins_it(ui, services, winter, all_works):
    """The owner's ruling, a taken name joins, holds for a typed name as for a given one."""
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    tick_the_harvesters_and_get(ui)

    add_to(ui).select_option(label="New theme…")
    new_name(ui).fill(" winter ")
    get_ticked(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert writes == ["api/gets"]
    assert bodies == [{"qids": [HARVESTERS], "theme_id": winter.id}]
    assert theme_names(services) == ["All works", "Winter"]
    expect(get_status(ui)).to_have_text("Getting 1 work into Winter. Open the Get", use_inner_text=True)


def test_with_no_default_the_first_choice_says_the_works_join_no_theme(ui, winter):
    bodies = record_gets(ui, a_get())
    tick_the_harvesters_and_get(ui)

    assert add_to(ui).evaluate("node => node.selectedOptions[0].textContent") == "No theme (none is the default)"
    get_ticked(ui)

    ui.page.wait_for_selector("#view .get-status a:text-is('Open the Get')")
    assert bodies == [{"qids": [HARVESTERS]}]
    expect(get_status(ui)).to_have_text("Getting 1 work into no theme. Open the Get", use_inner_text=True)


def test_themes_that_cannot_be_read_start_nothing_and_say_why(ui, all_works):
    """A Get must not quietly go to the default because the choice could not be offered."""
    bodies = record_gets(ui, a_get())
    ui.serve("**/api/themes", (500, {"error": "The theme listing failed."}))
    ui.open(f"#artist/{BRUEGEL}")
    select_mode(ui)
    ui.page.locator("section[aria-labelledby='their-work'] li:has-text('The Harvesters') input[type='checkbox']").check()
    ui.page.click("#view button.get-open")
    ui.page.wait_for_selector("dialog .get-into option:text-is('The themes could not be read')", state="attached")

    press_get(ui)

    ui.page.wait_for_selector("text=The theme listing failed.")
    assert bodies == []


# -- a caller's default name ---------------------------------------------------------
#
# A Topic page passes its topic's name (`test_topics.py`). These mount the control
# themselves, from the module every screen imports it from, so each case is one
# the Topic page's fixtures need not be arranged to reach.


def mount_with_a_default_name(ui, default_name: str) -> None:
    ui.open("#queue")
    ui.page.evaluate(
        """async ([name, qid]) => {
            const { getSelection } = await import("/static/core/getting.js");
            const getting = getSelection({ defaultName: name });
            const host = document.createElement("section");
            host.id = "harness";
            host.append(getting.box(qid, "The Harvesters"), getting.node);
            document.body.append(host);
        }""",
        [default_name, HARVESTERS],
    )
    ui.page.check("#harness input[type='checkbox']")
    open_get(ui, "#harness")


def harness_status(ui):
    return ui.page.locator("#harness .get-status")


def harness_get(ui) -> None:
    press_get(ui)
    ui.page.wait_for_selector("#harness .get-status a:text-is('Open the Get')")


def test_a_default_name_that_is_already_a_theme_selects_it_rather_than_creating_a_second(ui, services, winter, all_works):
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    mount_with_a_default_name(ui, "WINTER")

    expect(add_to(ui).locator("option"), "a name that is a theme is not offered again as a new one").to_have_text(
        ["All works", "Winter", "New theme…"], use_inner_text=True
    )
    assert add_to(ui).evaluate("node => node.selectedOptions[0].textContent") == "Winter"
    expect(new_name(ui)).to_be_hidden()
    harness_get(ui)

    assert writes == ["api/gets"]
    assert bodies == [{"qids": [HARVESTERS], "theme_id": winter.id}]
    assert theme_names(services) == ["All works", "Winter"]
    expect(harness_status(ui)).to_have_text("Getting 1 work into Winter. Open the Get", use_inner_text=True)


def test_a_default_name_that_is_the_default_theme_sends_no_theme_id(ui, all_works):
    bodies = record_gets(ui, a_get())
    mount_with_a_default_name(ui, "All works")

    expect(add_to(ui).locator("option")).to_have_text(["All works", "New theme…"], use_inner_text=True)
    harness_get(ui)

    assert bodies == [{"qids": [HARVESTERS]}]


def test_a_default_name_that_is_no_theme_yet_is_offered_as_a_new_one(ui, services, winter, all_works):
    """The name is its own option, chosen, and Get makes the theme before the Get that names it.

    The owner's review: the
    default reads as the name, and no field is shown while nothing needs typing.
    *Winter* is here so the option's place, after every theme and before *New
    theme…*, is an order three themes could get wrong."""
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    mount_with_a_default_name(ui, "16th century")

    picker = add_to(ui)
    expect(picker.locator("option")).to_have_text(
        ["All works", "Winter", "16th century (new theme)", "New theme…"], use_inner_text=True
    )
    assert picker.evaluate("node => node.selectedOptions[0].textContent") == "16th century (new theme)"
    expect(new_name(ui), "nothing is typed, so nothing is asked").to_be_hidden()
    assert theme_names(services) == ["All works", "Winter"], "offering the name makes no theme"
    harness_get(ui)

    created = next(p.theme for p in services.display.survey_themes() if p.theme.name == "16th century")
    assert writes == ["api/themes", "api/gets"], "the theme exists before the Get that names it starts"
    assert bodies == [{"qids": [HARVESTERS], "theme_id": created.id}]
    expect(harness_status(ui)).to_have_text("Getting 1 work into 16th century. Open the Get", use_inner_text=True)
    # Read in the dialog a second Get opens, since the first closed it.
    ui.page.check("#harness input[type='checkbox']")
    open_get(ui, "#harness")
    expect(picker.locator("option"), "made, the name is a theme like any other and is no longer offered as new").to_have_text(
        ["All works", "Winter", "16th century", "New theme…"], use_inner_text=True
    )
    assert picker.evaluate("node => node.selectedOptions[0].textContent") == "16th century"


def test_a_second_get_from_a_default_name_joins_the_theme_the_first_made(ui, services, all_works):
    bodies = record_gets(ui, a_get())
    writes = record_writes(ui)
    mount_with_a_default_name(ui, "16th century")
    harness_get(ui)

    ui.page.check("#harness input[type='checkbox']")
    open_get(ui, "#harness")
    with ui.page.expect_response("**/api/gets"):
        press_get(ui)

    assert theme_names(services) == ["16th century", "All works"]
    assert writes == ["api/themes", "api/gets", "api/gets"]
    assert len(bodies) == 2
    assert bodies[0]["theme_id"] == bodies[1]["theme_id"]


def test_new_theme_beside_a_default_name_asks_for_a_name_of_its_own(ui, services, all_works):
    """*New theme…* is for a name other than the one offered, so its field starts empty,
    and it goes again when the offered name is chosen back."""
    bodies = record_gets(ui, a_get())
    mount_with_a_default_name(ui, "16th century")
    picker = add_to(ui)
    name = new_name(ui)

    picker.select_option(label="New theme…")
    expect(name).to_be_visible()
    expect(name).to_have_value("")

    picker.select_option(label="16th century (new theme)")
    expect(name).to_be_hidden()

    picker.select_option(label="New theme…")
    name.fill("Snow")
    harness_get(ui)

    created = next(p.theme for p in services.display.survey_themes() if p.theme.name == "Snow")
    assert bodies == [{"qids": [HARVESTERS], "theme_id": created.id}]
    assert theme_names(services) == ["All works", "Snow"], "the offered name is made only when it is the one chosen"
    expect(harness_status(ui)).to_have_text("Getting 1 work into Snow. Open the Get", use_inner_text=True)


# -- the run, in Queue and on its own screen ------------------------------------------


def test_queue_lists_a_get_as_one(ui):
    ui.serve(
        "**/api/runs",
        {
            "runs": [a_run(run_id=GET_ID, kind="get", intent=None).model_dump(mode="json")],
            "count": 1,
            "total": 1,
            "truncated": False,
        },
    )
    ui.open("#queue")
    ui.page.wait_for_selector("#view table")

    expect(ui.page.locator("#view tbody tr").first).to_have_text(re.compile(r"^Works you chose\s+Get\s+\S"), use_inner_text=True)


@pytest.mark.parametrize(
    ("status", "said"),
    [
        pytest.param(RunStatus.RESOLVING_IMAGES.value, "Looking for images of the 2 works you chose.", id="running"),
        pytest.param(RunStatus.COMPLETED.value, "This Get finished: 1 of the 2 works you chose has an image.", id="finished"),
    ],
)
def test_the_run_screen_words_a_get_as_one(ui, status, said):
    works = [
        a_candidate(work_id="w1", provenance=WorkProvenance.CHOSEN.value, wikidata_qid=HARVESTERS),
        a_candidate(
            work_id="w2",
            provenance=WorkProvenance.CHOSEN.value,
            wikidata_qid=CORN,
            resolution_status=ResolutionStatus.UNRESOLVED.value,
            unresolved_reason="not_held",
        ),
    ]
    ui.serve(f"**/api/runs/{GET_ID}", a_run_view(a_run(run_id=GET_ID, kind="get", intent=None, status=status), works))
    ui.serve(f"**/api/runs/{GET_ID}/spend*", a_spend(scope="run", cost_usd="0", run_id=GET_ID))
    ui.open(f"#get/{GET_ID}")
    ui.page.wait_for_selector("#view h1:text-is('Get')")

    expect(ui.view).to_contain_text(said, use_inner_text=True)
    expect(ui.view).to_contain_text("2 works you chose.", use_inner_text=True)
    expect(ui.view).not_to_contain_text("asked for", use_inner_text=True)


def test_a_chosen_work_in_review_links_the_item_it_was_got_by(ui):
    card = a_card(work=a_candidate(provenance=WorkProvenance.CHOSEN.value, wikidata_qid=HUNTERS))
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([card], run=a_run(run_id=GET_ID, kind="get", intent=None)))
    ui.open(f"#review/{GET_ID}")
    ui.page.wait_for_selector("li.card")

    expect(ui.page.locator("#view h1").first).to_have_text("Get", use_inner_text=True)
    expect(ui.page.locator("#view a:text-is('← Get')")).to_have_count(1)
    ui.page.click(f"li.card .card-meta a:text-is('{HUNTERS}')")

    ui.page.wait_for_function(f"() => window.location.hash.startsWith('#work/{HUNTERS}')")


# -- where a run's works go, in Queue, on the run's page and in Review ---------------

GONE = "a-theme-id-nothing-holds"


@pytest.fixture
def destinations(winter, all_works):
    """Each case: the run's `destination_theme_id`, the Queue cell, and the sentence."""
    return {
        "named": (winter.id, "Winter", "Works you accept from this Get join Winter."),
        "default": (None, "All works", "Works you accept from this Get join All works."),
        "deleted": (
            GONE,
            "a theme that has been deleted",
            "Works you accept from this Get were to join a theme that has been deleted, so they join no theme.",
        ),
    }


CASES = ["named", "default", "deleted"]


def a_get_into(theme_id, **overrides):
    return a_run(run_id=GET_ID, kind="get", intent=None, destination_theme_id=theme_id, **overrides)


@pytest.mark.parametrize("case", CASES)
def test_queue_says_where_a_gets_works_go(ui, destinations, case):
    theme_id, cell, _ = destinations[case]
    ui.serve(
        "**/api/runs",
        {"runs": [a_get_into(theme_id).model_dump(mode="json")], "count": 1, "total": 1, "truncated": False},
    )
    ui.open("#queue")
    ui.page.wait_for_selector("#view table")

    expect(into_cell(ui)).to_have_text(cell)


@pytest.mark.parametrize("case", CASES)
def test_the_run_page_says_where_a_gets_works_go(ui, destinations, case):
    theme_id, _, sentence = destinations[case]
    ui.serve(f"**/api/runs/{GET_ID}", a_run_view(a_get_into(theme_id)))
    ui.open(f"#get/{GET_ID}")
    ui.page.wait_for_selector("#view h1:text-is('Get')")

    expect(ui.page.locator("#view .run-destination")).to_have_text(sentence, use_inner_text=True)


@pytest.mark.parametrize("case", CASES)
def test_review_names_the_destination(ui, destinations, case):
    theme_id, _, sentence = destinations[case]
    card = a_card(work=a_candidate(provenance=WorkProvenance.CHOSEN.value, wikidata_qid=HUNTERS))
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([card], run=a_get_into(theme_id)))
    ui.open(f"#review/{GET_ID}")
    ui.page.wait_for_selector("li.card")

    expect(ui.page.locator("#view .run-destination")).to_have_text(sentence, use_inner_text=True)


def test_a_run_page_that_could_not_name_the_theme_tries_again_at_the_next_poll(ui):
    """The run is unchanged, so a page recorded as painted would keep the failure on screen."""
    listing = {
        "themes": [
            {
                "theme": {
                    "theme_id": "t-all",
                    "name": "All works",
                    "description": None,
                    "created_at": "2026-10-02T10:00:00+00:00",
                    "is_default": True,
                },
                "hanging_on": [],
            }
        ]
    }
    ui.serve("**/api/themes", [(500, {"error": "The theme listing failed."}), listing])
    running = a_get_into(None, status=RunStatus.RESOLVING_IMAGES.value)
    ui.serve(f"**/api/runs/{GET_ID}", a_run_view(running))
    ui.open(f"#get/{GET_ID}")
    sentence = ui.page.locator("#view .run-destination")
    sentence.wait_for()
    expect(sentence).to_have_text(
        "Which theme works you accept from this Get join could not be looked up just now.", use_inner_text=True
    )

    ui.page.wait_for_selector("#view .run-destination:text-is('Works you accept from this Get join All works.')")


def test_a_re_search_defers_to_the_run_it_re_searches(ui, winter, all_works):
    """A re-search's works are its parent's candidates, so they go where the parent sends them.

    Its own destination is always null, and reading that null as the default
    would tell a curator re-searching a Get into Winter that its works join All works.
    """
    re_search = a_run(run_id="r-again", kind="resolve", intent=None, parent_run_id=GET_ID, destination_theme_id=None)
    ui.serve("**/api/runs", {"runs": [re_search.model_dump(mode="json")], "count": 1, "total": 1, "truncated": False})
    ui.serve("**/api/runs/r-again", a_run_view(re_search))
    ui.open("#queue")
    ui.page.wait_for_selector("#view table")
    expect(into_cell(ui)).to_have_text("the same theme as the earlier Get")

    ui.open("#get/r-again")
    ui.page.wait_for_selector("#view .run-destination")
    expect(ui.page.locator("#view .run-destination")).to_have_text(
        "Works you accept from this Get join the theme the earlier Get they came from sends its works to.",
        use_inner_text=True,
    )


def test_review_with_no_default_says_accepted_works_join_no_theme(ui, winter):
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([a_card()], run=a_get_into(None)))
    ui.open(f"#review/{GET_ID}")
    ui.page.wait_for_selector("li.card")

    expect(ui.page.locator("#view .run-destination")).to_have_text(
        "Works you accept from this Get join no theme, because no theme is the default.", use_inner_text=True
    )


def test_review_still_opens_when_the_themes_cannot_be_read(ui):
    ui.serve("**/api/themes", (500, {"error": "The theme listing failed."}))
    ui.serve_image("**/api/candidate-images/*/preview")
    ui.serve(f"**/api/runs/{GET_ID}/candidates*", a_candidate_page([a_card()], run=a_get_into(GONE)))
    ui.open(f"#review/{GET_ID}")
    ui.page.wait_for_selector("li.card")

    expect(ui.page.locator("#view .run-destination")).to_have_text(
        "Which theme works you accept from this Get join could not be looked up just now.", use_inner_text=True
    )


def test_an_artist_with_no_description_shows_nothing_in_its_place(ui):
    """An absent description was passed to the page as `null` and printed as the word."""
    ui.open(f"#artist/{BRUEGEL}")
    ui.page.locator("section[aria-labelledby='their-work'] .hang").wait_for()

    expect(ui.view).not_to_contain_text("null", use_inner_text=True)

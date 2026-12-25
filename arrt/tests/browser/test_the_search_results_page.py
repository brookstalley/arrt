"""The search results page, in a real browser against a real server.

Somebody half remembers a picture and types what they remember of it. The work their
words name comes first and large; the rest is one wall of pictures, theirs first and then
the best known, each with its artist, its year and *Keep*; what nobody has a picture of
follows as words; and the artists and topics the words found stay one press away. What is
theirs is drawn without waiting on Wikidata, and nothing that comes later moves it. The
registry is a fake installed where the entry point builds Wikidata's.
"""

import json
import re
from datetime import UTC, datetime
from itertools import pairwise

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from playwright.sync_api import expect

from arrt.library.acquisition.palette import PALETTE_RULE
from arrt.library.registry import RegistryCreator, RegistryPerson, RegistryTopic, RegistryWorkMatch, TopicKind
from arrt.library.services.catalogue import FacetClaim
from arrt.persistence.records import VocabularyKind

DALI = "Q5577"
PERSISTENCE = "Q25729"
GIRAFFE = "Q1062364"
CREATION = "Q500242"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/"

WALL = "#view .search-pictures .hang li"
WORDS = "#view .search-words .unseen li"
LEAD = "#view .search-lead"


def _dali_works():
    by = RegistryCreator(qid=DALI, name="Salvador Dalí")
    return [
        RegistryWorkMatch(qid="Q99", title="Crucifixion", sitelinks=7, year=1954, creator=by),
        RegistryWorkMatch(qid=GIRAFFE, title="The Burning Giraffe", sitelinks=9, year=1937, image=f"{COMMONS}G.jpg", creator=by),
        RegistryWorkMatch(qid=PERSISTENCE, title="The Persistence of Memory", sitelinks=48, year=1931, creator=by),
    ]


def _adams():
    """As the registry answers them but for the order: which one the words name, the server says."""
    michelangelo = RegistryCreator(qid="Q5592", name="Michelangelo")
    return [
        RegistryWorkMatch(
            qid="Q1", title="The Creation of Adam after a Match", sitelinks=900, year=2004, image=f"{COMMONS}Match.jpg"
        ),
        RegistryWorkMatch(qid="Q2", title="Sketch for the Creation of Adam", sitelinks=2, image=f"{COMMONS}Sketch.jpg"),
        RegistryWorkMatch(
            qid=CREATION,
            title="The Creation of Adam",
            sitelinks=60,
            named=True,
            year=1511,
            image=f"{COMMONS}Adam.jpg",
            creator=michelangelo,
        ),
    ]


@pytest.fixture
def registry():
    dali = RegistryPerson(qid=DALI, label="Salvador Dalí", born=1904, died=1989)
    return FakeRegistry(
        people={
            "dali": [
                dali,
                RegistryPerson(qid="Q4", label="Gala Dalí", born=1894, died=1982),
                RegistryPerson(qid="Q9", label="Dalibor Chatrný", born=1925, died=2012),
            ],
            "salvador dali": [dali],
            "markup": [RegistryPerson(qid="Q6", label='Eve <img src=x onerror="window.pwned=1">')],
        },
        matches={
            "dali": _dali_works(),
            "salvador dali": _dali_works()[2:],
            "giraffe": _dali_works()[1:2],
            "creation of adam": _adams(),
            "guernica": [
                RegistryWorkMatch(
                    qid="Q175036",
                    title="Guernica",
                    sitelinks=79,
                    named=True,
                    year=1937,
                    image=f"{COMMONS}Street.jpg",
                    image_doubted=True,
                )
            ],
            "markup": [
                RegistryWorkMatch(qid="Q7", title='<img src=x onerror="window.pwned=1">', sitelinks=1, image=f"{COMMONS}M.jpg")
            ],
        },
        topics_found={
            "dali": [RegistryTopic(qid="Q39427", label="Surrealism", kinds=(TopicKind.MOVEMENT,), description="art movement")]
        },
    )


@pytest.fixture
def matched(services, seeded_service):
    """The seeded Dalí and his work, matched to the QIDs the fake registry finds."""
    dali = next(artist for artist in seeded_service.list_artists() if artist.name == "Salvador Dalí")
    work = next(e.artwork for e in seeded_service.list_artworks().entries if e.artwork.title == "The Persistence of Memory")
    services.identity.set_artist_identity(dali.id, DALI)
    services.identity.set_work_identity(work.id, PERSISTENCE)
    return dali, work


@pytest.fixture
def give_a_picture(give_a_master, settings, decodable_jpeg):
    """A master on record and on disk: a work of theirs hangs only when its file is there."""

    def _give(work):
        give_a_master(work)
        decodable_jpeg(settings.art_root / f"raw/{work.id}.tif", width=600, height=400)

    return _give


def _results(ui, query):
    ui.open(f"#search?q={query}")
    ui.page.wait_for_selector("#view h1:has-text('Results for')")


def _said(ui):
    """The one line that says what was found, or what is being waited for."""
    return ui.page.locator("#view .search-head .page-facts")


def _answered(ui):
    ui.page.wait_for_function(
        "() => { const said = document.querySelector('#view .search-head .page-facts');"
        " return said !== null && said.textContent !== '' && !said.textContent.includes('Asking'); }"
    )


def _titles(ui):
    return ui.page.locator(f"{WALL} .hang-title")


def _found(ui, kind):
    """The rows at the foot, `kind` being `artists` or `topics`."""
    return ui.page.locator(f"section[aria-labelledby='results-{kind}'] li")


def _held_back(ui, glob):
    """Requests for `glob`, kept until the test lets each go."""
    waiting = []
    ui.page.route(glob, lambda route: waiting.append(route))  # noqa: PLW0108 -- Playwright passes a builtin method two arguments
    return waiting


# -- the way to it ---------------------------------------------------------------------


def test_the_dropdowns_last_row_opens_it(ui, matched):
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")
    ui.page.click("#search")
    ui.page.keyboard.type("dali")
    ui.page.click("#search-suggestions [role='option']:has-text('All results for “dali”')")

    ui.page.wait_for_selector("#view h1:text-is('Results for “dali”')")
    assert ui.page.evaluate("() => window.location.hash").startswith("#search?")
    # Contextual: it returns to the page it was opened from, not to Works.
    assert "from=walls" in ui.page.evaluate("() => window.location.hash")
    expect(ui.page.locator("#view p a").first).to_have_text("← Walls", use_inner_text=True)


def test_enter_in_the_search_box_opens_it_and_it_returns_where_it_was_opened(ui, matched):
    """The owner's ruling of 2026-10-06: Enter opens the results page, not Works."""
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")
    ui.page.click("#search")
    ui.page.keyboard.type("dali")
    ui.page.wait_for_selector("#search-suggestions:not([hidden]) [role='option']")
    # Anchored by the dropdown's options, which have just appeared.
    expect(ui.page.locator("#search"), "nothing highlighted, or Enter opens that row").not_to_have_attribute(
        "aria-activedescendant"
    )
    ui.page.keyboard.press("Enter")

    ui.page.wait_for_selector("#view h1:text-is('Results for “dali”')")
    hash_now = ui.page.evaluate("() => window.location.hash")
    assert hash_now.startswith("#search?")
    assert "q=dali" in hash_now
    assert "from=walls" in hash_now
    expect(ui.page.locator("#search-suggestions")).to_be_hidden()
    ui.page.click("#view p a:text-is('← Walls')")
    ui.page.wait_for_selector("#view h1:has-text('Walls')")


# -- the pictures ----------------------------------------------------------------------


def test_the_work_the_words_name_comes_first_and_large_before_a_better_known_parody(ui, seeded_service, pictures_load):
    _results(ui, "creation%20of%20adam")
    _answered(ui)

    lead = ui.page.locator(LEAD)
    expect(lead.locator(".label-title")).to_have_text("The Creation of Adam")
    expect(lead.locator(".label-artist")).to_have_text("Michelangelo")
    expect(lead.locator(".label-facts")).to_have_text("1511")
    expect(lead.get_by_role("button", name="Keep The Creation of Adam")).to_be_visible()
    expect(_titles(ui)).to_have_text(["The Creation of Adam after a Match", "Sketch for the Creation of Adam"])
    area = "(nodes) => nodes.map((node) => node.offsetWidth * node.offsetHeight)"
    [first] = lead.locator(".picture").evaluate_all(area)
    assert first > 2 * max(
        ui.page.locator(f"{WALL} .picture").evaluate_all(area)
    ), "the one they meant is no larger than the rest"

    lead.locator("a:has(img)").click()
    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#work/${qid}`", arg=CREATION)


def test_words_that_name_no_work_hang_one_wall_with_nothing_set_apart(ui, matched, pictures_load):
    _results(ui, "dali")
    _answered(ui)

    expect(_titles(ui)).to_have_text(["The Burning Giraffe"])
    expect(ui.page.locator(LEAD)).to_have_count(0)


def test_theirs_come_first_then_the_best_known_and_nothing_twice(ui, matched, give_a_picture, pictures_load):
    _dali, work = matched
    give_a_picture(work)
    _results(ui, "dali")
    _answered(ui)

    tiles = ui.page.locator(WALL)
    expect(_titles(ui)).to_have_text(["The Persistence of Memory", "The Burning Giraffe"])
    expect(tiles.nth(0).locator(".hang-byline")).to_have_text("Salvador Dalí, 1931")
    expect(tiles.nth(0).locator(".hang-why")).to_have_text("In your collection")
    expect(tiles.nth(0).locator("button:visible")).to_have_count(0)
    expect(tiles.nth(1).locator(".hang-byline")).to_have_text("Salvador Dalí, 1937")
    expect(tiles.nth(1).get_by_role("button", name="Keep The Burning Giraffe")).to_be_visible()
    expect(_said(ui)).to_have_text("1 in your collection, then the best known elsewhere.")
    # Theirs is the library's own picture, not Wikidata's.
    expect(tiles.nth(0).locator("img")).to_have_attribute("src", f"/api/works/{work.id}/thumbnail")


def test_a_work_of_theirs_the_words_name_leads_and_is_not_offered_to_keep(ui, matched, give_a_picture, pictures_load):
    _dali, work = matched
    give_a_picture(work)
    _results(ui, "the%20persistence%20of%20memory")

    lead = ui.page.locator(LEAD)
    expect(lead.locator(".label-title")).to_have_text("The Persistence of Memory")
    expect(lead.locator(".label-kicker")).to_have_text("In your collection")
    expect(lead.locator("button:visible")).to_have_count(0)
    lead.locator("a:text-is('More about it')").click()
    ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#work/${id}`)", arg=work.id)


def test_theirs_leads_when_the_words_are_only_the_start_of_its_famous_title(ui, matched, registry, give_a_picture, pictures_load):
    """How well a work is known is Wikidata's to say, of one of theirs too: *The Great Wave* is *off Kanagawa*."""
    _dali, work = matched
    give_a_picture(work)
    registry.matches["the persistence"] = [
        RegistryWorkMatch(qid="Q8", title="The Persistence", sitelinks=0, named=True, image=f"{COMMONS}P.jpg"),
        RegistryWorkMatch(qid=PERSISTENCE, title="The Persistence of Memory", sitelinks=48, named=True),
    ]
    _results(ui, "the%20persistence")

    expect(ui.page.locator(f"{LEAD} .label-title")).to_have_text("The Persistence of Memory")
    expect(_titles(ui)).to_have_text(["The Persistence"])


def test_what_nobody_has_a_picture_of_follows_the_pictures_as_words(ui, matched, pictures_load):
    _results(ui, "dali")
    _answered(ui)

    expect(ui.page.locator(WORDS)).to_have_text(
        ["The Persistence of Memory, Salvador Dalí, 1931 · In your collection", "Crucifixion, Salvador Dalí, 1954"],
        use_inner_text=True,
    )
    expect(ui.page.locator("#view .unseen h3")).to_have_text("And 2 with no picture")
    # One of theirs with no picture asks for none: it would be refused.
    assert ui.requests_matching("/thumbnail") == []
    ui.page.click(f"{WORDS} a:text-is('Crucifixion')")
    ui.page.wait_for_function("() => window.location.hash.startsWith('#work/Q99')")


def test_no_badge_and_no_heading_sorts_them(ui, matched, pictures_load):
    """*Held*, *Not held*, *Image found*: a catalogue's words, and the picture says the last."""
    _results(ui, "dali")
    _answered(ui)

    expect(ui.page.locator("#view h2")).to_have_text(["Artists", "Topics"])
    expect(ui.page.locator("#view .badge")).to_have_count(0)
    for words in ("Held", "Not held", "Image found", "No image known"):
        expect(ui.view).not_to_contain_text(words)


def test_a_picture_that_may_not_be_of_the_work_says_so(ui, seeded_service, pictures_load):
    _results(ui, "guernica")
    _answered(ui)

    expect(ui.page.locator(LEAD)).to_contain_text("This may not be a picture of the work itself.")


def test_a_result_opens_its_page_here(ui, matched, pictures_load):
    _results(ui, "dali")
    _answered(ui)
    ui.page.click(f"{WALL} a:has-text('The Burning Giraffe')")

    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#work/${qid}`", arg=GIRAFFE)


def test_a_held_match_the_librarys_search_did_not_make_is_still_theirs(ui, matched, give_a_picture, pictures_load):
    """Wikidata can find a held work by a name the library does not know it by."""
    _dali, work = matched
    give_a_picture(work)
    ui.page.route(
        "**/api/search?q=*",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"works": [], "total": 0, "by_words": 0}'),
    )
    _results(ui, "dali")
    _answered(ui)

    expect(_titles(ui)).to_have_text(["The Persistence of Memory", "The Burning Giraffe"])
    expect(ui.page.locator(WALL).nth(0).locator(".hang-why")).to_have_text("In your collection")
    expect(_said(ui)).to_have_text("1 in your collection, then the best known elsewhere.")
    ui.page.click(f"{WALL} a:has-text('The Persistence of Memory')")
    ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#work/${id}`)", arg=work.id)


def test_nothing_of_theirs_is_one_line(ui, matched, pictures_load):
    _results(ui, "giraffe")
    _answered(ui)

    expect(_said(ui)).to_have_text("It is not in your collection yet.")
    expect(_titles(ui)).to_have_text(["The Burning Giraffe"])


# -- while Wikidata is asked -----------------------------------------------------------


def test_theirs_is_hung_while_wikidata_is_slow_and_stays_where_it_is_when_it_answers(ui, matched, give_a_picture, pictures_load):
    _dali, work = matched
    give_a_picture(work)
    waiting = _held_back(ui, "**/api/registry/search?*")
    _results(ui, "dali")

    theirs = ui.page.locator(WALL).first
    expect(theirs.locator(".hang-title")).to_have_text("The Persistence of Memory")
    expect(_said(ui)).to_have_text("1 in your collection. Asking Wikidata for more…")
    # The foot would only be pushed down.
    expect(_found(ui, "artists")).to_have_count(0)
    before = theirs.bounding_box()  # one-shot: geometry, read once it hangs, to compare with where it is after

    waiting[0].continue_()
    _answered(ui)

    expect(_titles(ui)).to_have_text(["The Persistence of Memory", "The Burning Giraffe"])
    after = theirs.bounding_box()  # one-shot: geometry, read once the rest hangs beside it
    assert (after["x"], after["y"]) == (before["x"], before["y"])
    expect(_found(ui, "artists")).to_have_count(2)


def test_whoever_is_meant_is_at_the_foot_when_wikidata_names_them_after_pictures_hang(
    ui, services, seeded_service, registry, give_a_picture, pictures_load
):
    """The line over the wall is for a page still bare: put there later it would push every picture down."""
    give_a_picture(services.catalogue.add_artwork(title="Vermeer's Hat"))
    registry.people["vermeer"] = [RegistryPerson(qid="Q41264", label="Johannes Vermeer", born=1632, died=1675)]
    registry.matches["vermeer"] = [
        RegistryWorkMatch(
            qid="Q185372",
            title="Girl with a Pearl Earring",
            sitelinks=72,
            image=f"{COMMONS}Girl.jpg",
            creator=RegistryCreator(qid="Q41264", name="Johannes Vermeer"),
        )
    ]
    waiting = _held_back(ui, "**/api/registry/search?*")
    _results(ui, "vermeer")
    expect(_titles(ui)).to_have_text(["Vermeer's Hat"])

    waiting[0].continue_()
    _answered(ui)

    expect(_found(ui, "artists")).to_have_text(["Johannes Vermeer 1632–1675"], use_inner_text=True)
    expect(ui.page.locator("#view .search-meant p")).to_have_count(0)


@pytest.fixture
def an_adam_of_theirs(services, seeded_service, give_a_picture):
    """A picture with an Adam in it, which is not *The Creation of Adam*."""
    garden = services.catalogue.add_artwork(title="The Garden of Earthly Delights")
    claims = [FacetClaim(kind=VocabularyKind.SUBJECT, value=value) for value in ("creation", "Adam")]
    services.catalogue.replace_inferred_facets(garden.id, source_note="a test", claims=claims)
    give_a_picture(garden)
    return garden


def _searched_for(ui, words: str, *, ms: int) -> list:
    """Search, Wikidata not answering, and let so long go by on the page's own clock, whatever the machine takes.

    Gives what Wikidata was asked, each to be let go on.
    """
    ui.page.clock.install(time=datetime(2026, 12, 24, 9, tzinfo=UTC))
    waiting = _held_back(ui, "**/api/registry/search?*")
    ui.page.clock.pause_at(datetime(2026, 12, 24, 10, tzinfo=UTC))
    with ui.page.expect_request("**/api/registry/search?*"):
        ui.open(f"#search?q={words}")
    ui.page.clock.run_for(ms)
    ui.page.wait_for_selector("#view h1:has-text('Results for')")
    return waiting


def test_theirs_waits_a_little_where_the_words_are_only_in_it(ui, an_adam_of_theirs, pictures_load):
    """Hung at once, it would stand over the work the words name for good, since nothing moves once it hangs."""
    waiting = _searched_for(ui, "creation%20of%20adam", ms=1500)
    expect(_said(ui)).to_have_text("1 in your collection. Asking Wikidata for more…")
    expect(_titles(ui)).to_have_count(0)

    waiting[0].continue_()

    expect(ui.page.locator(f"{LEAD} .label-title")).to_have_text("The Creation of Adam")
    expect(_titles(ui).first).to_have_text("The Garden of Earthly Delights")
    below = ui.page.locator("#view .search-pictures > *").first
    expect(below).to_have_class(re.compile("search-lead"))


def test_theirs_does_not_wait_for_a_wikidata_that_does_not_answer(ui, an_adam_of_theirs, pictures_load):
    _searched_for(ui, "creation%20of%20adam", ms=3000)

    expect(_titles(ui)).to_have_text(["The Garden of Earthly Delights"])
    expect(_said(ui)).to_have_text("1 in your collection. Asking Wikidata for more…")


def test_theirs_does_not_wait_where_it_is_what_the_words_name(ui, services, seeded_service, give_a_picture, pictures_load):
    give_a_picture(services.catalogue.add_artwork(title="The Creation of Adam"))
    _searched_for(ui, "creation%20of%20adam", ms=1000)

    expect(ui.page.locator(f"{LEAD} .label-title")).to_have_text("The Creation of Adam")


def test_the_work_the_words_name_leads_though_it_came_late(ui, seeded_service, pictures_load):
    waiting = _held_back(ui, "**/api/registry/search?*")
    _results(ui, "creation%20of%20adam")
    expect(_said(ui)).to_have_text("Asking Wikidata…")

    waiting[0].continue_()

    expect(ui.page.locator(f"{LEAD} .label-title")).to_have_text("The Creation of Adam")
    expect(_titles(ui)).to_have_count(2)


def test_an_outage_leaves_what_is_theirs_and_says_so(ui, matched, registry, give_a_picture, pictures_load):
    _dali, work = matched
    give_a_picture(work)
    registry.failing = True
    _results(ui, "dali")
    _answered(ui)

    expect(_said(ui)).to_have_text("1 in your collection. Wikidata could not be searched just now.")
    expect(_titles(ui)).to_have_text(["The Persistence of Memory"])
    expect(ui.page.locator("#view .search-meant")).to_contain_text("Salvador Dalí")
    # An outage is not an answer of nothing.
    expect(ui.page.locator("#view a:has-text('Ask about')")).to_have_count(0)


def test_too_few_letters_says_why_wikidata_was_not_asked(ui, seeded_service, registry):
    _results(ui, "da")
    _answered(ui)

    expect(_said(ui)).to_contain_text("Wikidata is searched from three letters.")
    assert registry.searched == []


def test_when_there_is_nothing_at_all_it_says_so_and_offers_ask(ui, seeded_service):
    _results(ui, "vermeer")
    _answered(ui)

    expect(_said(ui)).to_have_text("Nothing was found for “vermeer”.")
    ui.page.click("#view a:has-text('Ask about “vermeer”')")
    ui.page.wait_for_function("() => window.location.hash.startsWith('#ask')")


def test_only_theirs_is_said_and_asks_nothing(ui, matched):
    _results(ui, "salvador%20dali")
    _answered(ui)

    expect(_said(ui)).to_have_text("1 in your collection, and nothing more was found.")
    expect(ui.page.locator("#view a:has-text('Ask about')")).to_have_count(0)


class TestWithNoRegistryConfigured:
    @pytest.fixture
    def registry(self):
        return None

    def test_it_says_only_the_library_was_searched(self, ui, seeded_service):
        _results(ui, "dali")
        _answered(ui)

        expect(_said(ui)).to_contain_text("only your collection is searched")
        expect(ui.page.locator(WORDS)).to_have_count(1)


def test_a_failed_library_search_is_an_error_not_an_empty_page(ui, seeded_service):
    ui.page.route(
        "**/api/search?q=*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "boom"}')
    )
    ui.open("#search?q=dali")

    ui.page.wait_for_selector("#error:not([hidden])")
    # The library's own words, which say what failed, not a generic apology.
    expect(ui.page.locator("#error")).to_have_text("boom", use_inner_text=True)


# -- whoever, or whatever, has that name -----------------------------------------------


def test_the_artist_the_words_mean_is_the_first_line_and_opens_their_page(ui, matched, pictures_load):
    """Three carry the word, and one of them made what was found."""
    dali, _work = matched
    _results(ui, "dali")
    _answered(ui)

    meant = ui.page.locator("#view .search-meant p")
    expect(meant).to_have_text("Salvador Dalí 1904–1989 · in your collection", use_inner_text=True)
    order = "([line, tile]) => line.getBoundingClientRect().bottom <= tile.getBoundingClientRect().top"
    assert ui.page.evaluate(f"() => ({order})(['#view .search-meant p', '{WALL}'].map((at) => document.querySelector(at)))")
    # Said there, and so not again at the foot.
    expect(_found(ui, "artists")).to_have_text(["Gala Dalí 1894–1982", "Dalibor Chatrný 1925–2012"], use_inner_text=True)
    meant.locator("a").click()
    ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#artist/${id}`)", arg=dali.id)


def test_words_that_are_only_part_of_a_name_mean_nobody(ui, matched, pictures_load):
    """*Giraffe* finds a picture by Dalí and is nobody's name."""
    _results(ui, "giraffe")
    _answered(ui)

    expect(_titles(ui)).to_have_count(1)
    expect(ui.page.locator("#view .search-meant p")).to_have_count(0)


def test_the_topics_the_words_find_are_at_the_foot(ui, matched, pictures_load):
    _results(ui, "dali")
    _answered(ui)

    expect(_found(ui, "topics")).to_have_text(["Surrealism movement · art movement"], use_inner_text=True)
    ui.page.click("section[aria-labelledby='results-topics'] a:text-is('Surrealism')")
    ui.page.wait_for_function("() => window.location.hash.startsWith('#topic/Q39427')")


def test_a_failed_topic_listing_leaves_the_pictures_standing_and_says_so(ui, matched, pictures_load):
    ui.page.route(
        "**/api/topics", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "boom"}')
    )
    _results(ui, "giraffe")
    _answered(ui)

    expect(_titles(ui)).to_have_count(1)
    expect(ui.page.locator("section[aria-labelledby='results-topics'] p")).to_have_text(
        "Your topics could not be listed just now."
    )
    # After the page's own words are in, so a banner raised along the way would be up.
    expect(ui.page.locator("#error")).to_be_hidden()


def test_the_topic_failure_line_is_absent_when_topics_answer(ui, matched):
    _results(ui, "giraffe")
    _answered(ui)

    expect(ui.view).not_to_contain_text("could not be listed")


def test_registry_text_arrives_as_words_not_markup(ui, seeded_service, pictures_load):
    _results(ui, "markup")
    _answered(ui)

    expect(_titles(ui)).to_have_text(['<img src=x onerror="window.pwned=1">'])
    expect(ui.page.locator("#view .search-foot, #view .search-meant").filter(has_text="Eve <img")).to_have_count(1)
    expect(ui.page.locator("#view :is(.search-foot, .search-meant, .hang-title) img")).to_have_count(0)
    assert ui.page.evaluate("() => window.pwned") is None


# -- the way on into Collection ---------------------------------------------------------


def test_the_librarys_matches_open_in_collection(ui, matched):
    _results(ui, "dali")
    ui.page.click("#view a:text-is('Open in Collection')")

    ui.page.wait_for_function("() => window.location.hash === '#collection?q=dali'")


def test_more_library_matches_than_hang_here_are_all_one_press_away(ui, matched):
    def more_than_listed(route):
        answer = route.fetch()
        body = answer.json()
        body["total"] = body["by_words"] = 120
        route.fulfill(response=answer, body=json.dumps(body))

    ui.page.route("**/api/search?q=*", more_than_listed)
    _results(ui, "dali")
    _answered(ui)

    expect(_said(ui)).to_have_text("120 in your collection, then the best known elsewhere.")
    expect(ui.page.locator("#view .search-into")).to_contain_text(
        "Your collection has 120 matching works; the first 1 are here.", use_inner_text=True
    )
    ui.page.click("#view a:text-is('All 120 in Collection')")
    ui.page.wait_for_function("() => window.location.hash === '#collection?q=dali'")


@pytest.fixture
def remembered(services, seeded_service):
    """A Japanese print, all orange, beside the seeded works, and a work called *Orange*."""
    hokusai = services.catalogue.add_artist(name="Katsushika Hokusai", nationality="Japanese")
    cranes = services.catalogue.add_artwork(title="Cranes", artist_id=hokusai.id, date_created="c. 1834")
    services.catalogue.add_artwork(title="Orange")
    services.catalogue.add_artwork(title="Told Of", description="An orange seller.")
    services.catalogue.replace_inferred_facets(
        cranes.id, source_note=PALETTE_RULE, claims=[FacetClaim(kind=VocabularyKind.PALETTE, value="Orange")]
    )
    return cranes


def test_a_nationality_finds_the_work_and_says_what_matched(ui, remembered):
    _results(ui, "japanese%201830s")
    _answered(ui)

    expect(ui.page.locator(WORDS)).to_have_text(
        ["Cranes, Katsushika Hokusai, c. 1834 · In your collection · Japanese · 1830s"], use_inner_text=True
    )
    # Collection reads names and text alone, and would show nothing for these words.
    expect(ui.page.locator("#view .search-into")).to_have_count(0)


def test_a_colour_comes_after_a_title_and_a_description_says_it_is_one(ui, remembered):
    _results(ui, "orange")
    _answered(ui)

    expect(ui.page.locator(WORDS)).to_have_text(
        [
            "Orange · In your collection",
            "Cranes, Katsushika Hokusai, c. 1834 · In your collection · Orange",
            "Told Of · In your collection · “orange” in its description",
        ],
        use_inner_text=True,
    )
    ui.page.click("#view a:text-is('2 by their words in Collection')")
    ui.page.wait_for_function("() => window.location.hash === '#collection?q=orange'")


def test_more_of_a_colour_than_is_listed_is_one_click_away_by_the_colour(ui, remembered):
    def more_than_listed(route):
        answer = route.fetch()
        body = answer.json()
        body["total"] = 120
        route.fulfill(response=answer, body=json.dumps(body))

    ui.page.route("**/api/search?q=*", more_than_listed)
    _results(ui, "orange")

    ui.page.click("#view a:text-is('Orange in Collection')")
    ui.page.wait_for_function("() => window.location.hash.startsWith('#collection?')")
    ui.page.wait_for_selector("#view a:has-text('Cranes')")
    # Anchored by the one orange work: a colour narrows to what is that colour, whatever is called it.
    expect(ui.page.locator("#view a:has-text('Told Of')")).to_have_count(0)


def test_a_work_written_about_in_those_words_hangs_after_the_worlds(
    ui, services, seeded_service, registry, give_a_picture, pictures_load
):
    told = services.catalogue.add_artwork(title="Told Of", description="Beside a giraffe.")
    give_a_picture(told)
    _results(ui, "giraffe")
    _answered(ui)

    expect(_titles(ui)).to_have_text(["The Burning Giraffe", "Told Of"])
    # Its name does not say why it is here, so it does.
    expect(ui.page.locator(WALL).nth(1).locator(".hang-why")).to_have_text("In your collection · “giraffe” in its description")


# -- choosing among them, and small screens ---------------------------------------------


def test_what_is_archived_from_here_comes_down(ui, matched, give_a_picture, pictures_load):
    _dali, work = matched
    give_a_picture(work)
    _results(ui, "dali")
    _answered(ui)
    ui.page.click("#view button.select-toggle")
    ui.page.locator(WALL).filter(has_text="The Persistence of Memory").locator("input[type='checkbox']").check()
    ui.page.click("#view .selection button.selection-archive")
    ui.page.locator("dialog.confirm button:has-text('Archive')").click()

    expect(_titles(ui)).to_have_text(["The Burning Giraffe"])
    expect(_said(ui)).to_have_text("None of these is in your collection yet.")


def test_every_result_s_name_is_a_finger_s_height_and_its_own_place(ui_in_a_hand, matched):
    ui = ui_in_a_hand
    ui.open("#search?q=dali")
    ui.page.wait_for_selector("section[aria-labelledby=results-topics] a.row-title")

    names = ui.page.locator("#view :is(.results-list, .unseen) a.row-title:visible").evaluate_all(
        """(links) => links.map((link) => {
          const { top, bottom, height } = link.getBoundingClientRect();
          return { name: link.textContent, top, bottom, height };
        })"""
    )
    assert len(names) > 3
    assert [one for one in names if one["height"] < 43.5] == []
    assert [
        (one["name"], after["name"]) for one, after in pairwise(names) if 0 <= after["top"] - one["top"] < one["height"] - 1
    ] == []
    assert ui.page.evaluate("() => document.documentElement.scrollWidth") <= 390

"""Discover › Topics and the Topic page, in a real browser against a real server.

The index shows the topics the library's works are in, by kind, each by a picture with
its count; a Topic page draws the topic and *In your collection* at once and fills
*Representative works* and *Artists* after, each saying when Wikidata did not answer,
as the Artist page's *Their work* does. It is shown as pictures, each work not held
with Keep, or as a list (`?as=list`), every work with its state in a table, where a
selection is made. A Get from that list goes, by default, into a new theme named after
the topic.

The registry is a fake installed where the entry point builds Wikidata's, and
the facet rows are written by the real topic sweep, run here by hand, so the
library's half is the server's own answer rather than a stub. `POST /api/gets`
is answered by the test, as in `test_getting.py`: the server side of a Get is
not what is under test here.
"""

import json
import re
import threading
from dataclasses import replace

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakePictures, FakeRegistry
from payloads import a_run
from pictures import a_jpeg, a_pictured_work, serve_pictures
from playwright.sync_api import expect
from scripted_model import ScriptedModel

from arrt.library.acquisition.mat import derived_from
from arrt.library.registry import (
    UNTITLED,
    CommonsFile,
    ItemId,
    RegistryCreator,
    RegistrySimilar,
    RegistryText,
    RegistryTopic,
    RegistryTopicRef,
    RegistryTopicWork,
    RegistryWork,
    TopicKind,
)
from arrt.persistence.discovery_records import RunStatus

SIXTEENTH = "Q7017"
WINTER = "Q1311"
BRUEGEL = "Q43270"
HUNTERS = "Q500985"
HARVESTERS = "Q1170284"
CORN = "Q1170285"
FLAMMARION = "Q1060878"
NAMELESS = "Q99999999"
IMPRESSIONISM = "Q40415"
BAROQUE = "Q37853"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg"
BY_BRUEGEL = RegistryCreator(qid=ItemId(BRUEGEL), name=RegistryText("Pieter Bruegel the Elder"))

WORKS = "section[aria-labelledby='representative-works']"
#: The selection's acts in the page's toolbar (`core/selecting.js`), where a Get from the topic's
#: works lives since every list shares one selection model.
BAR = "#view .selection"
ARTISTS = "section[aria-labelledby='topic-artists']"
HELD = "section[aria-labelledby='in-your-collection']"
LISTBOX = "#search-suggestions"
#: The topics at the foot of the search results page.
RESULT_TOPICS = "section[aria-labelledby='results-topics'] li"


def ref(qid: str, label: str, kind: TopicKind) -> RegistryTopicRef:
    return RegistryTopicRef(qid=ItemId(qid), label=RegistryText(label), kind=kind)


def topic(qid: str, label: str, *kinds: TopicKind, **fields) -> RegistryTopic:
    return RegistryTopic(qid=ItemId(qid), label=RegistryText(label), kinds=kinds, **fields)


@pytest.fixture
def small_pictures():
    return FakePictures({CommonsFile(COMMONS): None})


@pytest.fixture
def ask_model():
    """A server with a key: the dropdown offers Ask only where Ask can answer."""
    return ScriptedModel(replies=[])


@pytest.fixture
def registry():
    century = ref(SIXTEENTH, "16th century", TopicKind.PERIOD)
    return FakeRegistry(
        work_topics={HUNTERS: [century, ref(WINTER, "winter", TopicKind.SUBJECT)], CORN: [century]},
        topics={
            SIXTEENTH: topic(
                SIXTEENTH,
                "16th century",
                TopicKind.PERIOD,
                description=RegistryText('century <img src=x onerror="window.pwned=1">'),
                start=1501,
                end=1600,
            ),
            # A subject: its works are not matched by date, so it claims no years.
            WINTER: topic(WINTER, "winter", TopicKind.SUBJECT, description=RegistryText("season")),
            # A movement first and a period second, with years: its works are
            # its artists', found by the movement, so the years claim nothing.
            BAROQUE: topic(BAROQUE, "Baroque", TopicKind.MOVEMENT, TopicKind.PERIOD, start=1600, end=1750),
            # Known to Wikidata and in none of your works.
            IMPRESSIONISM: topic(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT, description=RegistryText("art movement")),
        },
        topic_works={
            SIXTEENTH: [
                RegistryTopicWork(
                    qid=ItemId(HUNTERS),
                    title=RegistryText("The Hunters in the Snow"),
                    sitelinks=39,
                    year=1565,
                    image=CommonsFile(COMMONS),
                    creators=(BY_BRUEGEL,),
                ),
                RegistryTopicWork(
                    qid=ItemId(HARVESTERS),
                    title=RegistryText("The Harvesters"),
                    sitelinks=25,
                    year=1565,
                    image=CommonsFile(COMMONS),
                    creators=(BY_BRUEGEL,),
                ),
                # Somebody made it and nobody knows who; and Wikidata has no picture of it.
                RegistryTopicWork(
                    qid=ItemId(FLAMMARION), title=RegistryText("Flammarion engraving"), sitelinks=20, creator_unknown=True
                ),
                # One nobody has written a title for in any language.
                RegistryTopicWork(qid=ItemId(NAMELESS), title=UNTITLED, sitelinks=2, year=1520),
            ],
            WINTER: [
                RegistryTopicWork(
                    qid=ItemId(HUNTERS), title=RegistryText("The Hunters in the Snow"), sitelinks=39, creators=(BY_BRUEGEL,)
                )
            ],
            BAROQUE: [RegistryTopicWork(qid=ItemId("Q219831"), title=RegistryText("The Night Watch"), sitelinks=80)],
        },
        topic_artists={
            SIXTEENTH: [
                RegistrySimilar(
                    qid=ItemId(BRUEGEL),
                    name=RegistryText("Pieter Bruegel the Elder"),
                    sitelinks=90,
                    born=1525,
                    died=1569,
                    images=40,
                ),
                RegistrySimilar(
                    qid=ItemId("Q5598"), name=RegistryText("Rembrandt"), sitelinks=150, born=1606, died=1669, images=1
                ),
            ]
        },
        topics_found={
            "16th": [topic(SIXTEENTH, "16th century", TopicKind.PERIOD, start=1501, end=1600)],
            # The library's 16th century by a name the library's own label does not hold.
            "cinquecento": [topic(SIXTEENTH, "16th century", TopicKind.PERIOD, description=RegistryText("Italian 1500s"))],
            "impressionism": [
                topic(IMPRESSIONISM, "Impressionism", TopicKind.MOVEMENT, description=RegistryText("art movement")),
                topic(ItemId("Q1145287"), "Impressionism", TopicKind.MOVEMENT, description=RegistryText("music movement")),
            ],
        },
    )


@pytest.fixture
def held(services, service, give_a_master):
    """Bruegel and two works of his in the library, identified, with their topics swept.

    Two works in the 16th century, so its count is not the 1 every topic would
    show by default; one of them, *The Hunters*, is also among the works
    Wikidata lists, which is the case that marks it held, and holds a master, so
    its row has a picture to draw (`pictured_artwork_id`); *The Corn Harvest*
    holds none.
    """
    bruegel = service.add_artist(name="Pieter Bruegel the Elder", born=1525, died=1569)
    services.identity.set_artist_identity(bruegel.id, BRUEGEL)
    hunters = service.add_artwork(
        title="The Hunters in the Snow", artist_id=bruegel.id, date_created="1565", wikidata_qid=HUNTERS
    )
    corn = service.add_artwork(title="The Corn Harvest", artist_id=bruegel.id, date_created="1565", wikidata_qid=CORN)
    give_a_master(hunters)
    services.topic_sweep.run()
    return bruegel, hunters, corn


@pytest.fixture
def all_works(services):
    theme = services.display.add_theme(name="All works")
    services.display.make_default(theme.id)
    return theme


@pytest.fixture
def held_and_pictured(service, held, work_with_an_image):
    """A third work in the 16th century, *The Tower of Babel*, whose picture is on disk."""
    tower = work_with_an_image(title="The Tower of Babel")
    service.record_facet(artwork_id=tower.id, kind="era", value="16th century", derivation="sourced", value_qid=SIXTEENTH)
    return tower


def open_topic(ui, qid=SIXTEENTH):
    """A topic as a list: every work with its state, and *Select*."""
    ui.open(f"#topic/{qid}?as=list")
    ui.page.wait_for_selector(f"{HELD} h2")


def holding(waiting: list):
    """A route handler that keeps each request in `waiting` for the test to answer."""

    def keep(route) -> None:
        waiting.append(route)

    return keep


def open_pictures(ui, qid=SIXTEENTH):
    """A topic as it opens."""
    ui.open(f"#topic/{qid}")
    ui.page.wait_for_selector("#view .topic-room h1")


def ways(ui, section):
    """The ways in a section of the index: each topic's or artist's name and count."""
    return ui.page.locator(f"section[aria-labelledby='{section}'] ul.ways li")


def works_answered(ui):
    ui.page.wait_for_selector(f"{WORKS} table, {WORKS} p.note, {WORKS} p.muted:not([aria-live])")


def _whole(text):
    """A pattern for a cell whose words are `text` and nothing else, set in any whitespace."""
    return re.compile(rf"^\s*{re.escape(text)}\s*$")


def work_row(ui, title):
    """The row of *Representative works* whose title link says `title`.

    By the link's whole words rather than the row's text, which holds the state
    and the maker as well, so "The Harvesters" is not taken for a longer title.
    A title that is not listed matches no row, and what is asserted of it fails.
    """
    link = ui.page.locator("td.work-title a.row-title", has_text=_whole(title))
    return ui.page.locator(f"{WORKS} tbody tr").filter(has=link)


def mark(ui, title):
    """A work's state cell: the fifth, after Get, title, maker and year."""
    return work_row(ui, title).locator("td").nth(4)


def record_gets(ui) -> list[dict]:
    bodies: list[dict] = []
    answer = {
        "run": a_run(run_id="get-1", kind="get", intent=None, status=RunStatus.RESOLVING_IMAGES.value).model_dump(mode="json"),
        "skipped": [],
    }

    def handler(route):
        bodies.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))

    ui.page.route("**/api/gets", handler)
    return bodies


# -- Library › Topics -------------------------------------------------------------


class TestTheIndex:
    def test_it_lists_every_kind_and_each_topic_with_its_count(self, ui, held):
        ui.open("#topics")
        ui.page.wait_for_selector("#view h1:text-is('Topics')")

        expect(ui.page.locator("#view section h2")).to_have_text(
            ["Periods", "Movements", "Subjects", "Media", "Artists"], use_inner_text=True
        )
        # Each a link whose name is the topic's and its count, whatever its picture came to.
        periods = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-held")
        expect(periods.get_by_role("listitem")).to_have_count(1)
        expect(periods.get_by_role("link", name="16th century 2 works", exact=True)).to_have_count(1)
        subjects = ui.page.locator("section[aria-labelledby='topics-subject']")
        expect(subjects.get_by_role("listitem")).to_have_count(1)
        # A name on its own starts with a capital (`topicName`).
        expect(subjects.get_by_role("link", name="Winter 1 work", exact=True)).to_have_count(1)
        expect(ways(ui, "topics-artist").locator(".way-name")).to_have_text(
            ["Pieter Bruegel the Elder", "Salvador Dalí", "Charles Demuth"], use_inner_text=True
        )  # the most of your works first
        expect(ui.page.locator("section[aria-labelledby='topics-movement'] p")).to_have_text(
            "None of your works is in a movement.", use_inner_text=True
        )

    @staticmethod
    def thirty_subjects(ui):
        subjects = [{"qid": f"Q{1000 + n}", "label": f"subject number {n:02d}", "works": n % 4 + 1} for n in range(30)]
        ui.serve(
            "**/api/topics",
            {
                "state": "known",
                "note": None,
                "kinds": [
                    {"kind": "period", "topics": []},
                    {"kind": "movement", "topics": []},
                    {"kind": "subject", "topics": subjects},
                    {"kind": "medium", "topics": []},
                ],
            },
        )

    def test_no_picture_is_shown_twice_while_another_work_would_do(self, ui, services, service, work_with_an_image):
        """Three topics, and as many works to show them by: the one with a single work gets it."""
        works = [work_with_an_image(title=title) for title in ("The Raft", "The Wave", "The Harbour")]
        for value, qid, kind, among in [
            ("16th century", SIXTEENTH, "era", works[:2]),
            ("Baroque", BAROQUE, "movement", works[:1]),
            ("winter", WINTER, "subject", works),
        ]:
            for work in among:
                service.record_facet(artwork_id=work.id, kind=kind, value=value, derivation="sourced", value_qid=qid)
        services.topic_sweep.run()
        # All of the page in the window, so that every picture is asked for.
        ui.page.set_viewport_size({"width": 1280, "height": 3000})
        ui.open("#topics")

        shown = ui.page.locator("ul.topic-held .way-picture img")
        expect(shown).to_have_count(3)
        sources = shown.evaluate_all("(all) => all.map((one) => one.getAttribute('src'))")
        assert sorted(sources) == sorted(f"/api/works/{work.id}/thumbnail" for work in works)

    @pytest.mark.parametrize(("width", "to_a_row"), [(1280, 5), (390, 2)], ids=["desktop", "phone"])
    def test_a_kind_of_thirty_uses_the_width(self, ui, width, to_a_row):
        """The owner's ruling: by name, and set across the page, so a long kind uses the width."""
        self.thirty_subjects(ui)
        ui.page.set_viewport_size({"width": width, "height": 900})
        ui.open("#topics")
        expect(ways(ui, "topics-subject")).to_have_count(30)

        lefts = ways(ui, "topics-subject").evaluate_all("(all) => all.map((li) => Math.round(li.getBoundingClientRect().left))")
        assert len(set(lefts)) == to_a_row
        assert ui.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
        # Each count stays with its name.
        first = ways(ui, "topics-subject").first
        expect(first.locator(".way-name")).to_have_text("Subject number 00", use_inner_text=True)
        expect(first.locator(".way-count")).to_have_text("1 work", use_inner_text=True)

    def test_each_is_shown_by_a_work_of_yours_or_by_one_wikidata_knows(self, ui, held_and_pictured, pictures_load):
        ui.open("#topics")

        expect(ways(ui, "topics-period").first.locator("img")).to_have_attribute(
            "src", re.compile(f"^/api/works/{held_and_pictured.id}/")
        )
        # A century none of yours is in: Wikidata knows none of its works here, and it says so.
        ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered").scroll_into_view_if_needed()
        none = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li").first
        expect(none).to_contain_text("No picture found")
        # Which is said of the picture, and is no part of what the link is called.
        expect(none.get_by_role("link")).to_have_accessible_name("13th century")

    @pytest.mark.parametrize("doubted", [True, None], ids=["it may not be", "Commons did not say"])
    def test_none_is_shown_by_a_picture_that_may_not_be_of_the_work(self, ui, registry, pictures_load, doubted):
        """Nor by one of the first answer, which comes before the newer pictures have been looked into."""
        meninas = "https://commons.wikimedia.org/wiki/Special:FilePath/Meninas.jpg"
        street = RegistryTopicWork(
            qid=ItemId("Q175036"),
            title=RegistryText("Guernica"),
            sitelinks=79,
            year=1937,
            image=CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Street.jpg"),
            image_doubted=doubted,
        )
        registry.topic_works_of[SIXTEENTH] = [
            street,
            replace(street, qid=ItemId("Q125499"), title=RegistryText("Swans"), image=CommonsFile(meninas), image_doubted=False),
        ]
        registry.makers_gate = threading.Event()
        way = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li", has_text="16th century")
        try:
            with ui.page.expect_request(f"**/api/topics/{SIXTEENTH}/works"):
                ui.open("#topics")
                way.scroll_into_view_if_needed()
        finally:
            registry.makers_gate.set()

        expect(way.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(meninas)))

    @pytest.mark.parametrize(("older", "waits"), [(3, True), (4, False)], ids=["a few", "enough"])
    def test_the_few_old_pictures_of_a_newer_topic_do_not_stand_for_it_at_once(self, ui, registry, pictures_load, older, waits):
        """The first answer clears those nobody need look into, and one of a few put up then would stand for the best known."""

        def one(name: str, *, year: int | None) -> RegistryTopicWork:
            file = CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{name}.jpg")
            return RegistryTopicWork(
                qid=ItemId(f"Q9{len(name)}{name[-1]}"), title=RegistryText(name), sitelinks=79, year=year, image=file
            )

        registry.topic_works_of[SIXTEENTH] = [one("Famous", year=1937), *(one(f"Older{n}", year=1565) for n in range(older))]
        registry.makers_gate = threading.Event()
        way = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li", has_text="16th century")
        try:
            with ui.page.expect_response(f"**/api/topics/{SIXTEENTH}/works"):
                ui.open("#topics")
                way.scroll_into_view_if_needed()
            if not waits:
                expect(way.locator("img")).to_have_attribute("src", re.compile("/Older0.jpg"))
        finally:
            registry.makers_gate.set()

        expect(way.locator("img")).to_have_attribute("src", re.compile("/Famous.jpg" if waits else "/Older0.jpg"))

    @pytest.mark.parametrize("cut_off", ["said", "broken"])
    def test_the_few_it_had_named_are_shown_where_the_rest_never_came(self, ui, pictures_load, cut_off):
        """Wikidata named one that may stand for it, and then could not be asked who made the others."""
        work = {"qid": "Q125499", "title": "Swans", "image": COMMONS, "creators": [], "held_artwork_ids": []}
        first = {"state": "known", "note": None, "complete": False, "works": [{**work, "image_doubted": False}]}
        last = {"state": "unavailable", "note": "Wikidata did not answer.", "complete": True, "works": []}
        lines = [json.dumps(first), json.dumps(last) if cut_off == "said" else '{"state": "kno']
        ui.page.route(
            f"**/api/topics/{SIXTEENTH}/works",
            lambda route: route.fulfill(content_type="application/x-ndjson", body="\n".join(lines) + "\n"),
        )
        way = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li", has_text="16th century")

        ui.open("#topics")
        way.scroll_into_view_if_needed()

        expect(way.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))

    def test_one_commons_could_say_nothing_of_is_asked_for_again_on_the_next_visit(self, ui, pictures_load):
        """Not left without a picture for as long as the app is open."""
        work = {"qid": "Q125499", "title": "Swans", "image": COMMONS, "creators": [], "held_artwork_ids": []}
        answer = {"state": "known", "note": None, "complete": True}
        ui.serve(
            f"**/api/topics/{SIXTEENTH}/works",
            [{**answer, "works": [{**work, "image_doubted": doubted}]} for doubted in (None, False)],
        )
        way = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li", has_text="16th century")
        ui.open("#topics")
        way.scroll_into_view_if_needed()
        expect(way).to_contain_text("No picture found")

        ui.navigate("#walls")
        ui.page.wait_for_selector("#view h1:text-is('Walls')")
        ui.navigate("#topics")
        way.scroll_into_view_if_needed()

        expect(way.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))

    def test_the_page_is_whole_while_wikidata_is_slow_and_nothing_moves_when_it_answers(self, ui, held):
        waiting = []
        ui.page.route("**/api/topics/*/works", holding(waiting))
        ui.open("#topics")
        offered = ui.page.locator("section[aria-labelledby='topics-period'] ul.topic-offered li")
        expect(offered).to_have_count(8)
        offered.first.scroll_into_view_if_needed()
        while len(waiting) < 3:
            ui.page.wait_for_timeout(50)  # sleep: pumps events until the routes arrive; the loop ends on that
        tall = ui.page.evaluate("() => document.querySelector('#view').offsetHeight")
        # Three at a time, however many places are in sight.
        ui.page.evaluate("() => fetch('/api/health')")
        assert len(waiting) == 3

        waiting[0].abort()

        expect(offered.filter(has_text="Wikidata did not answer")).to_have_count(1)
        assert ui.page.evaluate("() => document.querySelector('#view').offsetHeight") == tall
        for route in waiting[1:]:
            route.abort()

    def test_a_topic_opens_its_page(self, ui, held):
        ui.open("#topics")
        ui.page.locator("section[aria-labelledby='topics-period']").get_by_role("link", name="16th century").click()

        ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=SIXTEENTH)
        ui.page.wait_for_selector(f"{HELD} h2")
        expect(ui.page.locator("#view a", has_text="←").first).to_have_text("← Topics", use_inner_text=True)

    def test_topics_is_a_page_of_discover(self, ui, held):
        ui.open("#discover")
        ui.page.wait_for_selector("#view h1")

        ui.page.locator(".section-line").get_by_role("link", name="Topics").click()
        ui.page.wait_for_selector("#view h1:text-is('Topics')")

    def test_find_a_topic_asks_wikidata_and_tells_like_names_apart(self, ui, held):
        ui.open("#topics")
        ui.page.get_by_label("Find a topic", exact=True).fill("impressionism")
        ui.page.click("#view button:text-is('Find')")

        ui.page.wait_for_selector("section[aria-labelledby='topic-search'] ul")
        assert "find=impressionism" in ui.page.evaluate("() => window.location.hash")
        # Not the masthead's `q`: its box would then claim the artworks were searched.
        expect(ui.page.locator("#search")).to_have_value("")
        expect(ui.page.locator("section[aria-labelledby='topic-search'] li")).to_have_text(
            ["Impressionism — movement art movement", "Impressionism — movement music movement"], use_inner_text=True
        )
        ui.page.click("section[aria-labelledby='topic-search'] li:has-text('art movement') a")
        ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=IMPRESSIONISM)

    def test_a_search_finding_nothing_says_so(self, ui, held):
        ui.open("#topics?find=nothing")

        ui.page.wait_for_selector("section[aria-labelledby='topic-search'] p.muted:not([aria-live])")
        expect(ui.view).to_contain_text(
            "Wikidata has no period, movement, subject or medium called “nothing”.", use_inner_text=True
        )


# -- one topic ---------------------------------------------------------------------


class TestTheTopicPage:
    def test_the_library_half_is_drawn_before_wikidata_answers(self, ui, held):
        """*Representative works* and *Artists* are asked after the page, and hold nothing back."""
        _bruegel, hunters, corn = held
        waiting = []
        for section in ("works", "artists"):
            ui.page.route(
                f"**/api/topics/{SIXTEENTH}/{section}",
                lambda route: waiting.append(route),  # noqa: PLW0108 -- Playwright passes a builtin method two arguments
            )
        open_topic(ui)

        expect(ui.page.locator(f"{HELD} h2")).to_have_text("In your collection", use_inner_text=True)
        # The two as a set, since the order they are listed in is not the claim:
        # two cards, and each title is one of them.
        cards = ui.page.locator(f"{HELD} .card-title")
        expect(cards).to_have_count(2)
        for held_title in (hunters.title, corn.title):
            expect(cards.filter(has_text=_whole(held_title))).to_have_count(1)
        expect(ui.page.locator(f"{WORKS} [aria-live]")).to_have_text("Asking Wikidata…", use_inner_text=True)
        expect(ui.page.locator(f"{ARTISTS} [aria-live]")).to_have_text("Asking Wikidata…", use_inner_text=True)
        # The head is Wikidata's too, and is not held back by the slow sections.
        ui.page.wait_for_selector("#view h1:text-is('16th century')")
        expect(ui.page.locator("#view .topic-kind")).to_have_text(re.compile("^Period"), use_inner_text=True)

        # A poll on the list the handlers fill, which only this loop's pauses let Playwright's events reach.
        while len(waiting) < 2:
            ui.page.wait_for_timeout(50)  # sleep: pumps events until both routes arrive; the loop ends on that
        for route in waiting:
            route.continue_()
        works_answered(ui)
        ui.page.wait_for_selector(f"{ARTISTS} ul")
        expect(ui.page.locator(f"{WORKS} tbody tr")).to_have_count(4)

    def test_a_periods_works_are_headed_with_its_years(self, ui, held):
        open_topic(ui)
        works_answered(ui)

        expect(ui.page.locator(f"{WORKS} h2")).to_have_text("Works from 1501–1600", use_inner_text=True)

    @pytest.mark.parametrize("qid", [WINTER, BAROQUE], ids=["a subject", "a movement that is also a period"])
    def test_works_found_by_anything_but_a_period_claim_no_years(self, ui, held, qid):
        open_topic(ui, qid)
        works_answered(ui)

        expect(ui.page.locator(f"{WORKS} h2")).to_have_text("Representative works", use_inner_text=True)

    def test_each_work_carries_its_state_as_glyph_and_word(self, ui, held):
        open_topic(ui)
        works_answered(ui)

        # Exactly these four works, each with its state, whitespace-normalised as the join over `split()` was.
        expect(ui.page.locator(f"{WORKS} tbody tr")).to_have_count(4)
        for title, state in {
            "The Hunters in the Snow": "● Held",
            "The Harvesters": "◐ Not held · Image found",
            "Flammarion engraving": "○ No image known",
            "Untitled": "○ No image known",
        }.items():
            expect(mark(ui, title)).to_have_text(state, use_inner_text=True)
        # No glyph is read out: none lacks the attribute. The states above are the badges having painted.
        expect(ui.page.locator(f"{WORKS} .badge .glyph:not([aria-hidden='true'])")).to_have_count(0)

    def test_on_a_phone_each_picture_shows_and_the_list_fits(self, ui, held, pictures_load):
        """The Topic page's list has a *By* column the Artist page's lacks, so it is the likeliest to run wide."""
        ui.page.set_viewport_size({"width": 390, "height": 900})
        open_topic(ui)
        works_answered(ui)

        for style in ("held", "not-held"):
            expect(ui.page.locator(f"{WORKS} .work-pic-{style}").first, f"the {style} picture is not drawn").to_be_visible()
            box = ui.page.locator(
                f"{WORKS} .work-pic-{style}"
            ).first.bounding_box()  # one-shot: geometry, measured once it is visible
            assert box is not None, f"the {style} picture is not drawn"
            assert min(box["width"], box["height"]) >= 48
        fits = ui.page.evaluate(
            "(s) => { const c = document.querySelector(`${s} .artist-works`); return c.scrollWidth <= c.clientWidth; }", WORKS
        )
        assert fits, "the list scrolls sideways"
        # Titles can break anywhere, so the table would squeeze them first; they keep a readable width.
        title_cell = ui.page.locator(f"{WORKS} td.work-title").first
        expect(title_cell).to_be_visible()
        assert title_cell.bounding_box()["width"] >= 112  # one-shot: geometry, measured once the cell is visible
        # Who made it folds under the title rather than being lost.
        flammarion = ui.page.locator(f"{WORKS} tbody tr", has_text="Flammarion engraving")
        expect(flammarion.locator(".by-under")).to_have_text("Unknown maker", use_inner_text=True)
        expect(flammarion.locator("td.by-col")).to_be_hidden()
        harvesters = ui.page.locator(f"{WORKS} tbody tr", has_text="The Harvesters")
        harvesters.locator(".by-under a:text-is('Pieter Bruegel the Elder')").click()
        ui.page.wait_for_selector("#view h1:has-text('Pieter Bruegel the Elder')")

    def test_held_wanted_and_not_held_each_draw_their_picture_in_their_own_style(self, ui, held, want_item, pictures_load):
        """The owner's ruling: held and image found were told apart by a picture only one of them had.

        Held draws the library's own thumbnail; not held draws Wikidata's, plain
        and marked by its badge; wanted (here with no picture known) says so in
        glyph and word. The not-held style is on the not-held picture only.
        """
        want_item(NAMELESS, "An untitled work")
        open_topic(ui)
        works_answered(ui)

        hunters = mark(ui, "The Hunters in the Snow")
        expect(hunters.locator(".work-pic-held img")).to_have_attribute("src", re.compile(r"^/api/works/"))
        expect(hunters).to_have_text("● Held", use_inner_text=True)
        harvesters = mark(ui, "The Harvesters")
        expect(harvesters.locator(".work-pic-not-held img")).to_have_attribute(
            "src", re.compile(r"^https://commons\.wikimedia\.org/")
        )
        nameless = mark(ui, "Untitled")
        expect(nameless).to_have_text("◑ Wanted", use_inner_text=True)
        expect(nameless.locator(".work-pic")).to_have_count(0)
        expect(mark(ui, "Flammarion engraving").locator(".work-pic")).to_have_count(0)
        expect(ui.page.locator(f"{WORKS} .work-pic-not-held")).to_have_count(1)
        expect(ui.page.locator(f"{WORKS} .work-pic-held")).to_have_count(1)

    def test_a_not_held_preview_is_a_real_picture_marked_by_its_badge(self, ui, held, pictures_load):
        """Ruling 7: legible at a glance, whole, and not hatched over; the badge says not held.

        Measured against the held picture in the same list, so a rule that
        shrank or hatched every picture alike would fail here too.
        """
        open_topic(ui)
        works_answered(ui)
        # The state is worded first, which is the badge having painted; the frames are measured after it.
        expect(mark(ui, "The Harvesters")).to_contain_text("Image found", use_inner_text=True)
        expect(mark(ui, "The Hunters in the Snow")).to_contain_text("Held", use_inner_text=True)
        style = (
            "(f) => { const img = f.querySelector('img'); const after = getComputedStyle(f, '::after');"
            " return { after: after.content, background: after.backgroundImage, fit: getComputedStyle(img).objectFit,"
            " edge: f.getBoundingClientRect().width }; }"
        )
        found = mark(ui, "The Harvesters").locator(".work-pic-not-held").evaluate(style)
        assert found["after"] in ("none", "normal"), "the preview is still hatched"
        assert found["background"] == "none", "the preview is still hatched"
        assert found["fit"] == "contain", "the preview is cropped to a square"
        assert found["edge"] >= 64, "the preview is too small to judge before spending"
        held_pic = mark(ui, "The Hunters in the Snow").locator(".work-pic-held").evaluate(style)
        assert held_pic["fit"] == "contain"
        assert held_pic["edge"] == found["edge"]

    def test_a_wanted_work_with_a_picture_draws_it_wanted_not_as_not_held(self, ui, held, want_item, pictures_load):
        want_item(HARVESTERS, "The Harvesters")
        open_topic(ui)
        works_answered(ui)
        harvesters = mark(ui, "The Harvesters")

        expect(harvesters).to_have_text("◑ Wanted", use_inner_text=True)
        expect(harvesters.locator(".work-pic-wanted img")).to_have_count(1)
        expect(harvesters.locator(".work-pic-not-held")).to_have_count(0)

    def test_a_held_work_that_is_also_wanted_reads_held(self, ui, held, want_item, pictures_load):
        """A wanted work since acquired: the server reports both, and held wins on the page."""
        want_item(HUNTERS, "The Hunters in the Snow")
        open_topic(ui)
        works_answered(ui)
        hunters = mark(ui, "The Hunters in the Snow")

        expect(hunters).to_have_text("● Held", use_inner_text=True)
        expect(hunters.locator(".work-pic-held")).to_have_count(1)
        expect(hunters.locator(".work-pic-wanted")).to_have_count(0)

    @pytest.mark.parametrize("width", [1280, 390], ids=["desktop", "phone"])
    def test_with_every_picture_failing_the_states_still_read_apart(self, ui, held, want_item, width):
        """Glyph and word carry the state; the picture is a second signal (`accessibility-spec.md`)."""
        ui.page.set_viewport_size({"width": width, "height": 900})
        want_item(NAMELESS, "An untitled work")
        ui.page.route("**/thumbnail*", lambda route: route.abort())
        ui.page.route("https://commons.wikimedia.org/**", lambda route: route.abort())
        open_topic(ui)
        works_answered(ui)
        # A picture that fails takes its frame with it: no broken-image icon in a styled box.
        ui.page.wait_for_function("(section) => document.querySelectorAll(`${section} .work-pic`).length === 0", arg=WORKS)

        expect(ui.page.locator(f"{WORKS} tbody tr")).to_have_count(4)
        for title, state in {
            "The Hunters in the Snow": "● Held",
            "The Harvesters": "◐ Not held · Image found",
            "Flammarion engraving": "○ No image known",
            "Untitled": "◑ Wanted",
        }.items():
            expect(mark(ui, title)).to_have_text(state, use_inner_text=True)

    def test_makers_are_named_and_an_unknown_one_is_said(self, ui, held):
        open_topic(ui)
        works_answered(ui)

        expect(work_row(ui, "Flammarion engraving").locator("td").nth(2)).to_have_text("Unknown maker", use_inner_text=True)
        expect(work_row(ui, "Untitled").locator("td").nth(2)).to_have_text("—", use_inner_text=True)
        # The By column's own link: the row also carries a copy under the title, shown only on a phone.
        ui.page.click(f"{WORKS} tr:has-text('The Harvesters') td.by-col a:text-is('Pieter Bruegel the Elder')")
        ui.page.wait_for_selector("#view h1:has-text('Pieter Bruegel the Elder')")

    def test_a_held_work_offers_no_tick_box(self, ui, held):
        open_topic(ui)
        works_answered(ui)

        expect(ui.page.locator(f"{WORKS} tbody tr")).to_have_count(4)
        for title in ("The Harvesters", "Flammarion engraving", "Untitled"):
            expect(work_row(ui, title).locator("input[type='checkbox']")).to_have_count(1)
        # The held one, once the others show the boxes have been drawn, and its row is there.
        expect(work_row(ui, "The Hunters in the Snow")).to_have_count(1)
        expect(work_row(ui, "The Hunters in the Snow").locator("input[type='checkbox']")).to_have_count(0)

    def test_artists_are_listed_and_open_their_page(self, ui, held):
        bruegel, _hunters, _corn = held
        open_topic(ui)
        ui.page.wait_for_selector(f"{ARTISTS} ul")

        expect(ui.page.locator(f"{ARTISTS} li")).to_have_text(
            [
                "Pieter Bruegel the Elder 1525–1569 · 40 works with an image ● In your collection",
                "Rembrandt 1606–1669 · 1 work with an image ○ Not held",
            ],
            use_inner_text=True,
        )
        ui.page.click(f"{ARTISTS} a:text-is('Pieter Bruegel the Elder')")
        ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#artist/${id}`)", arg=bruegel.id)

    def test_registry_text_arrives_as_words_and_the_link_is_built_from_the_qid(self, ui, held):
        open_topic(ui)
        ui.page.wait_for_selector("#view h1:text-is('16th century')")
        # The heading can paint before the description does, so the description
        # is waited for in its own right before it is counted.
        escaped = ui.page.get_by_text('century <img src=x onerror="window.pwned=1">')
        escaped.wait_for()

        expect(escaped).to_have_count(1)
        assert ui.page.evaluate("() => window.pwned") is None
        # Worded, with the item as the link's target (no bare item on the page).
        link = ui.page.locator("#view a:text-is('On Wikidata')")
        expect(link).to_have_attribute("href", f"https://www.wikidata.org/wiki/{SIXTEENTH}")

    def test_an_outage_leaves_the_library_half_standing(self, ui, held, registry):
        _bruegel, _hunters, _corn = held
        registry.failing = True
        open_topic(ui)
        works_answered(ui)
        ui.page.wait_for_selector(f"{ARTISTS} p.note")

        expect(ui.page.locator(f"{WORKS} p.note")).to_contain_text("could not be asked", use_inner_text=True)
        expect(ui.page.locator(f"{ARTISTS} p.note")).to_contain_text("could not be asked", use_inner_text=True)
        expect(ui.page.locator(f"{HELD} .card-title")).to_have_count(2)

    def test_a_topic_none_of_your_works_is_in_still_has_its_page_named_by_wikidata(self, ui, held):
        """The facets hold no name for it, so the head's name is Wikidata's, written in once it answers."""
        open_topic(ui, IMPRESSIONISM)

        expect(ui.page.locator(f"{HELD} p")).to_have_text(
            "None of your works in circulation is in this topic.", use_inner_text=True
        )
        expect(ui.page.locator("#view .topic-count")).to_have_text("You have nothing of it yet.", use_inner_text=True)
        ui.page.wait_for_selector("#view h1:text-is('Impressionism')")
        expect(ui.page.locator("#view .topic-kind")).to_have_text("Movement", use_inner_text=True)

    def test_an_address_that_is_not_a_qid_says_so(self, ui):
        ui.open("#topic/nonsense")
        ui.page.wait_for_selector('#view h1:text-is("That is not a topic\'s address")')
        ui.page.click("#view .not-found a:text-is('Topics')")
        ui.page.wait_for_selector("#view h1:text-is('Topics')")


# -- one topic, as pictures --------------------------------------------------------


class TestATopicAsPictures:
    """How a topic opens: a large picture of it, what is yours, and what is not with Keep."""

    def test_it_opens_on_a_picture_of_yours_its_sentence_and_what_you_have(self, ui, held_and_pictured):
        open_pictures(ui)

        opening = ui.page.locator("#view .topic-room")
        expect(opening.get_by_role("heading", level=1)).to_have_text("16th century")
        expect(opening.locator(".topic-picture img")).to_have_attribute("src", re.compile(f"^/api/works/{held_and_pictured.id}/"))
        expect(opening.locator(".topic-kind")).to_have_text("Period, 1501–1600")
        # Wikidata writes a phrase, and it is set as a sentence.
        expect(opening.locator(".topic-about p")).to_have_text('Century <img src=x onerror="window.pwned=1">.')
        expect(opening).to_contain_text("You have 3 works of it.")
        opening.get_by_role("link", name="Wander from here").click()
        expect(ui.page).to_have_url(re.compile(rf"#discover\?at={held_and_pictured.id}"))

    def test_with_nothing_of_it_yours_the_worlds_picture_opens_it(self, ui, registry, pictures_load):
        registry.makers_gate = threading.Event()
        try:
            open_pictures(ui)
            shown = ui.page.locator("#view .topic-shown a")
            expect(shown).to_have_text("The Hunters in the Snow")
            expect(ui.page.locator("#view .topic-picture img")).to_have_attribute("src", re.compile("^https://commons"))
        finally:
            registry.makers_gate.set()
        # Who made it is said once Wikidata has said it.
        expect(shown).to_have_text("The Hunters in the Snow, Pieter Bruegel the Elder")
        # Said in the room, and not again under a heading over nothing.
        expect(ui.page.locator("#view .topic-count")).to_have_text("You have nothing of it yet.")
        expect(ui.page.locator(HELD)).to_have_count(0)

    def test_it_never_opens_on_a_picture_that_may_not_be_of_the_work(self, ui, registry, pictures_load):
        street, other = "https://commons.wikimedia.org/wiki/Special:FilePath/Street.jpg", CommonsFile(COMMONS)
        registry.topic_works_of[IMPRESSIONISM] = [
            RegistryTopicWork(
                qid=ItemId("Q175036"), title=RegistryText("Guernica"), sitelinks=79, image=CommonsFile(street), image_doubted=True
            ),
            RegistryTopicWork(qid=ItemId("Q3"), title=RegistryText("Impression, Sunrise"), sitelinks=60, image=other),
        ]
        ui.open(f"#topic/{IMPRESSIONISM}")
        ui.page.wait_for_selector(f"{WORKS} .hang")

        expect(ui.page.locator("#view .topic-room .picture img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))
        expect(ui.page.locator(f"{WORKS} .hang li", has_text="Guernica")).to_contain_text(
            "This may not be a picture of the work itself.", use_inner_text=True
        )

    @pytest.mark.parametrize("doubted", [True, None], ids=["it may not be", "Commons did not say"])
    def test_it_waits_to_hear_what_the_newer_pictures_are_of(self, ui, registry, pictures_load, doubted):
        """The first answer comes before anybody has looked into them, and what the page opens on stays."""
        street = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Street.jpg")
        guernica = RegistryTopicWork(
            qid=ItemId("Q175036"),
            title=RegistryText("Guernica"),
            sitelinks=79,
            year=1937,
            image=street,
            image_doubted=doubted,
            creators=(BY_BRUEGEL,),
        )
        swans = replace(guernica, qid=ItemId("Q3"), title=RegistryText("Swans"), image=CommonsFile(COMMONS), image_doubted=False)
        registry.topic_works_of[IMPRESSIONISM] = [guernica, swans]
        registry.makers_gate = threading.Event()
        place = ui.page.locator("#view .topic-picture")
        try:
            ui.open(f"#topic/{IMPRESSIONISM}")
            expect(ui.page.locator(f"{WORKS} .hang-title")).to_have_text(["Guernica", "Swans"])
            expect(place).to_have_text("Finding a picture of it…")
            expect(ui.page.locator(WORKS), "nothing is known against it yet").not_to_contain_text("may not be a picture")
        finally:
            registry.makers_gate.set()

        expect(place.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))
        expect(ui.page.locator("#view .topic-shown a")).to_contain_text("Swans")
        said = ui.page.locator(f"{WORKS} .hang li", has_text="Guernica").get_by_text(
            "This may not be a picture of the work itself."
        )
        expect(said).to_have_count(1 if doubted else 0)

    def test_an_older_picture_opens_it_at_once_and_stays(self, ui, registry, pictures_load):
        """Nobody asks about one that old, so nothing is waited for, and a better known one does not take its place later."""
        newer = RegistryTopicWork(
            qid=ItemId("Q3"),
            title=RegistryText("Swans"),
            sitelinks=79,
            year=1937,
            image=CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Swans.jpg"),
            creators=(BY_BRUEGEL,),
        )
        older = replace(newer, qid=ItemId(HUNTERS), title=RegistryText("Hunters"), year=1565, image=CommonsFile(COMMONS))
        registry.topic_works_of[IMPRESSIONISM] = [newer, older]
        registry.makers_gate = threading.Event()
        shown = ui.page.locator("#view .topic-shown a")
        try:
            ui.open(f"#topic/{IMPRESSIONISM}")
            expect(shown).to_have_text("Hunters")
        finally:
            registry.makers_gate.set()

        expect(shown).to_have_text("Hunters, Pieter Bruegel the Elder")
        expect(ui.page.locator("#view .topic-picture img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))

    def test_with_every_picture_in_doubt_it_says_that_none_was_found(self, ui, registry, pictures_load):
        registry.topic_works_of[IMPRESSIONISM] = [
            RegistryTopicWork(
                qid=ItemId("Q3"), title=RegistryText("Swans"), sitelinks=9, image=CommonsFile(COMMONS), image_doubted=None
            )
        ]
        ui.open(f"#topic/{IMPRESSIONISM}")

        expect(ui.page.locator("#view .topic-picture")).to_have_text("No picture of it was found.")
        expect(ui.page.locator(f"{WORKS} .hang-title")).to_have_text(["Swans"])

    def test_the_worlds_picture_sets_the_room_it_opens_in(self, ui, registry, small_pictures, pictures_load):
        registry.works[HUNTERS] = RegistryWork(
            qid=ItemId(HUNTERS), title=RegistryText("The Hunters in the Snow"), sitelinks=39, image=CommonsFile(COMMONS)
        )
        small_pictures.copies[COMMONS] = a_jpeg(330, 240)
        open_pictures(ui)

        ground = ui.page.evaluate(
            "async (mat) => (await import('/static/core/room.js')).roomFor(mat).ground", derived_from(a_jpeg(330, 240))
        )
        expect(ui.page.locator("#view .topic-room")).to_have_attribute("style", re.compile(re.escape(f"--ground: {ground};")))

    def test_its_place_is_kept_while_the_picture_is_found_and_says_when_there_is_none(self, ui, registry):
        registry.topic_works_of[SIXTEENTH] = [
            RegistryTopicWork(qid=ItemId(FLAMMARION), title=RegistryText("Flammarion engraving"), sitelinks=20)
        ]
        waiting = []
        ui.page.route(f"**/api/topics/{SIXTEENTH}/works", holding(waiting))
        open_pictures(ui)
        place = ui.page.locator("#view .topic-picture")
        expect(place).to_have_text("Finding a picture of it…")
        height = ui.page.locator("#view .topic-room").evaluate("(node) => node.offsetHeight")
        while not waiting:
            ui.page.wait_for_timeout(50)  # sleep: pumps events until the route arrives; the loop ends on that

        waiting.pop().continue_()

        expect(place).to_have_text("No picture of it was found.")
        assert ui.page.locator("#view .topic-room").evaluate("(node) => node.offsetHeight") == height

    def test_what_is_not_yours_is_hung_each_with_keep_and_one_kept_says_so(self, ui, held, want_item):
        want_item(HARVESTERS, "The Harvesters")
        bodies = record_gets(ui)
        open_pictures(ui)
        works = ui.page.locator(WORKS)

        # The one of the four that is yours is above, and is counted here and not offered.
        expect(works).to_contain_text("1 more of its best known works is yours already.")
        expect(works.locator(".hang-title")).to_have_text(["The Harvesters"])
        expect(works.locator(".hang-why")).to_have_text("On your Wanted list")
        # Those nobody has a picture of are named, and can be kept all the same.
        expect(works.get_by_role("heading", name="No picture known")).to_be_visible()
        expect(works.locator(".topic-unseen li")).to_have_count(2)
        expect(works.get_by_role("button", name="Keep Untitled")).to_have_count(1)
        works.get_by_role("button", name="Keep The Harvesters").click()
        expect(works.locator(".keep-status").first).to_contain_text("Keeping it.")
        assert bodies == [{"qids": [HARVESTERS], "keep": True}]

    def test_there_is_no_keep_to_lose_while_the_works_are_still_arriving(self, ui, registry):
        registry.makers_gate = threading.Event()
        try:
            open_pictures(ui)
            works = ui.page.locator(WORKS)
            expect(works.locator(".hang-title")).to_have_count(2)
            expect(works.locator("[aria-live]").first).to_have_text("Still asking Wikidata who made them…")
            expect(works.get_by_role("button", name=re.compile("^Keep"))).to_have_count(0)
            # Somebody already reading along them keeps their place when it is drawn again.
            works.get_by_role("link", name=re.compile("The Harvesters")).focus()
        finally:
            registry.makers_gate.set()
        expect(works.get_by_role("button", name=re.compile("^Keep"))).to_have_count(4)
        expect(works.get_by_role("link", name=re.compile("The Harvesters"))).to_be_focused()

    def test_a_medium_every_work_is_in_shows_some_and_then_all(self, ui):
        works = [a_pictured_work(f"w{n}", title=f"Study {n:02d}") for n in range(30)]
        serve_pictures(ui, works)
        topic = {"state": "known", "note": None, "qid": WINTER, "label": "winter", "kinds": ["subject"], "works": works}
        ui.serve(f"**/api/topics/{WINTER}", topic)
        open_pictures(ui, WINTER)
        hung = ui.page.locator(f"{HELD} a.hang-link")
        expect(hung).to_have_count(24)

        ui.page.get_by_role("button", name="Show all 30").click()

        expect(hung).to_have_count(30)
        # The button is gone from under the keyboard, which goes on to the first that came.
        expect(hung.nth(24)).to_be_focused()

    def test_the_list_is_one_press_away_and_keeps_the_place(self, ui, held):
        open_pictures(ui)
        expect(ui.page.locator("#view button.select-toggle")).to_have_count(0)

        ui.page.get_by_role("link", name="Show as a list").click()

        expect(ui.page.locator(f"{WORKS} tbody tr")).to_have_count(4)
        expect(ui.page.locator("#view button.select-toggle")).to_be_visible()
        back = ui.page.get_by_role("link", name="Show as pictures")
        expect(back).to_be_focused()
        back.click()
        expect(ui.page.locator(f"{WORKS} .hang-title")).to_have_count(1)

    def test_on_a_phone_nothing_scrolls_sideways(self, ui, held):
        ui.page.set_viewport_size({"width": 390, "height": 844})
        open_pictures(ui)
        expect(ui.page.locator(f"{WORKS} .hang-title")).to_have_count(1)
        expect(ui.page.locator(f"{ARTISTS} li")).to_have_count(2)

        assert ui.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")


# -- Get, into a theme named after the topic ---------------------------------------


def test_get_from_a_topic_defaults_to_a_new_theme_named_after_it(ui, services, held, all_works):
    """The default reads as the topic's name, with no field to fill, and Get makes the theme.

    The owner's review of the screens, on the *winter* page with no theme named *winter*."""
    bodies = record_gets(ui)
    open_topic(ui)
    works_answered(ui)
    ui.page.click("#view button.select-toggle")
    ui.page.check(f"{WORKS} tr:has-text('The Harvesters') input[type='checkbox']")
    # *Add to* is in the dialog *Get…* opens (ruling 1 of 2026-10-27).
    ui.page.click(f"{BAR} button.get-open")
    ui.page.wait_for_selector("dialog .get-into option[value='new']", state="attached")

    picker = ui.page.locator("dialog").get_by_label("Add to", exact=True)
    expect(picker).to_be_visible()
    assert picker.evaluate("node => node.selectedOptions[0].textContent") == "16th century (new theme)"
    expect(ui.page.locator("dialog").get_by_label("New theme's name")).to_be_hidden()
    ui.page.click("dialog button.get-confirm")

    ui.page.wait_for_selector(f"{BAR} .get-status a:text-is('Open the Get')")
    created = next(p.theme for p in services.display.survey_themes() if p.theme.name == "16th century")
    assert bodies == [{"qids": [HARVESTERS], "theme_id": created.id}]
    expect(ui.page.locator(f"{BAR} .get-status")).to_have_text(
        "Getting 1 work into 16th century. Open the Get", use_inner_text=True
    )


def test_get_from_a_topic_whose_name_is_a_theme_joins_it(ui, services, held, all_works):
    theme = services.display.add_theme(name="16th Century")
    bodies = record_gets(ui)
    open_topic(ui)
    works_answered(ui)
    ui.page.click("#view button.select-toggle")
    ui.page.check(f"{WORKS} tr:has-text('The Harvesters') input[type='checkbox']")
    ui.page.click(f"{BAR} button.get-open")
    ui.page.wait_for_selector("dialog .get-into option[value='new']", state="attached")
    ui.page.click("dialog button.get-confirm")

    ui.page.wait_for_selector(f"{BAR} .get-status a:text-is('Open the Get')")
    assert bodies == [{"qids": [HARVESTERS], "theme_id": theme.id}]


# -- the masthead's dropdown --------------------------------------------------------


def _type(ui, words):
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")
    ui.page.click("#search")
    ui.page.keyboard.type(words)
    # The answer to all the words, not to where typing paused on a loaded machine.
    ui.page.wait_for_selector(f"{LISTBOX}:not([hidden]) [role='option']:text-is('All results for “{words}”')")


def _expect_options(ui, group, options):
    """The listbox's `group` offers `options`, in order, whitespace-normalised."""
    listbox = ui.page.get_by_role("listbox", name="Suggestions")
    expect(listbox.get_by_role("group", name=group, exact=True).get_by_role("option")).to_have_text(options, use_inner_text=True)


def _announced(ui):
    ui.page.wait_for_function(
        "() => document.querySelector('#search-suggestions + [aria-live]').textContent.startsWith('Wikidata')"
    )


def test_the_dropdown_has_a_topics_group_after_works(ui, service, held):
    service.add_artwork(title="A 16th-century copy")
    _type(ui, "16th")
    _announced(ui)

    _expect_options(ui, "In your collection: topics", ["16th century — period"])
    # Wikidata's 16th century is the library's, already shown, so not offered twice.
    expect(ui.page.locator(f"{LISTBOX} [aria-labelledby='suggestions-registry-topics']")).to_have_count(0)
    expect(ui.page.locator(f"{LISTBOX} .search-suggestions-label")).to_have_text(
        ["In your collection: works", "In your collection: topics", "Ask", "Search"]
    )

    ui.page.click(f"{LISTBOX} [role='option']:has-text('16th century — period')")
    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=SIXTEENTH)


def test_the_dropdown_offers_wikidatas_topics_with_their_descriptions(ui, held):
    _type(ui, "impressionism")
    _announced(ui)

    _expect_options(
        ui,
        "Everywhere else: topics",
        ["Impressionism — movement · art movement", "Impressionism — movement · music movement"],
    )
    # The last three of the group labels, whatever stands before them.
    labels = ui.page.locator(f"{LISTBOX} .search-suggestions-label")
    expect(labels.nth(-3)).to_have_text("Everywhere else: topics")
    expect(labels.nth(-2)).to_have_text("Ask")
    expect(labels.nth(-1)).to_have_text("Search")
    ui.page.click(f"{LISTBOX} [role='option']:has-text('art movement')")
    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=IMPRESSIONISM)


def test_wikidatas_topic_the_library_is_in_is_held_though_its_name_differs(ui, held):
    """A topic is theirs when their works are in it, whatever the words matched it by."""
    _type(ui, "cinquecento")
    _announced(ui)

    _expect_options(ui, "In your collection: topics", ["16th century — period · Italian 1500s"])
    expect(ui.page.locator(f"{LISTBOX} [aria-labelledby='suggestions-registry-topics']")).to_have_count(0)


# -- the search results page ---------------------------------------------------------


def _results(ui, query):
    ui.open(f"#search?q={query}")
    ui.page.wait_for_selector("#view h1:has-text('Results for')")


def test_the_results_page_lists_a_topic_both_know_once_and_as_theirs(ui, held):
    _results(ui, "16th")

    expect(ui.page.locator(RESULT_TOPICS)).to_have_text(["16th century period · in your collection"], use_inner_text=True)
    ui.page.click(f"{RESULT_TOPICS} a:has-text('16th century')")
    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=SIXTEENTH)


def test_the_topic_the_words_are_the_name_of_is_the_first_line_and_its_namesake_is_at_the_foot(ui, held):
    _results(ui, "impressionism")

    meant = ui.page.locator("#view .search-meant p")
    expect(meant).to_have_text("Impressionism movement", use_inner_text=True)
    expect(ui.page.locator(RESULT_TOPICS)).to_have_text(["Impressionism movement · music movement"], use_inner_text=True)
    meant.locator("a").click()
    ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#topic/${qid}`", arg=IMPRESSIONISM)


def test_the_results_page_says_a_topic_the_librarys_works_are_in_is_theirs_by_another_name(ui, held):
    _results(ui, "cinquecento")

    expect(ui.page.locator(RESULT_TOPICS)).to_have_text(
        ["16th century period · Italian 1500s · in your collection"], use_inner_text=True
    )


# -- with no User-Agent ------------------------------------------------------------


class TestWithNoRegistryConfigured:
    @pytest.fixture
    def registry(self):
        return None

    def test_library_topics_says_topics_need_it_and_offers_no_search(self, ui):
        ui.open("#topics")
        ui.page.wait_for_selector("#view h1:text-is('Topics')")

        note = ui.page.locator("#view p.note").first
        expect(note).to_contain_text("not set up", use_inner_text=True)
        expect(note).not_to_contain_text("WIKIDATA_USER_AGENT", use_inner_text=True)
        expect(ui.page.locator("#view").get_by_label("Find a topic", exact=True)).to_have_count(0)

    def test_a_topic_page_says_topics_need_it(self, ui):
        open_topic(ui)
        works_answered(ui)
        ui.page.wait_for_selector(f"{ARTISTS} p.note")

        # The head is the topic's room, and says it in its own words, not a section's.
        head = ui.page.locator("#view .topic-room")
        # No name to give it, so the route's own word, never the bare item.
        expect(head.locator("h1")).to_have_text("Topic", use_inner_text=True)
        expect(head.locator("p.note")).to_contain_text("not set up", use_inner_text=True)
        expect(head.locator("p.note")).not_to_contain_text("WIKIDATA_USER_AGENT", use_inner_text=True)
        for where in (WORKS, ARTISTS):
            expect(ui.page.locator(f"{where} p.note")).to_contain_text("not set up", use_inner_text=True)
            expect(ui.page.locator(f"{where} p.note")).not_to_contain_text("WIKIDATA_USER_AGENT", use_inner_text=True)

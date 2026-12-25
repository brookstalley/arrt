"""Pages for works and artists the library does not hold, in a real browser against a real server.

Ruling 2 puts the library and the registry in one world: a work or artist that
Wikidata knows has a page here, at `#work/Q…` or `#artist/Q…`, and the library's
own page replaces it, in place, when the library holds them. The registry is a
fake installed where the entry point builds Wikidata's.

**Registry text is written by anyone**, so a title carrying markup is shown to
arrive as words.
"""

import re
from dataclasses import replace

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakePictures, FakeRegistry
from pictures import a_jpeg
from playwright.sync_api import expect

from arrt.library.acquisition.mat import derived_from
from arrt.library.registry import (
    RegistryArtist,
    RegistryCreator,
    RegistryHolder,
    RegistryImageSize,
    RegistryWork,
    RegistryWorkEntry,
)

ROTHKO = "Q160149"
BRUEGEL = "Q43270"
HUNTERS = "Q500985"
HARVESTERS = "Q1170284"
HELD_ROTHKO = "Q20270685"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Hunters.jpg"
UNSIZED = "https://commons.wikimedia.org/wiki/Special:FilePath/Unsized.jpg"
POSTCARD = "https://commons.wikimedia.org/wiki/Special:FilePath/Postcard.jpg"
GUERNICA = "Q175036"
PICASSO = "Q5593"
STREET = "https://commons.wikimedia.org/wiki/Special:FilePath/Street.jpg"
PICASSO_MADE = RegistryCreator(qid=PICASSO, name="Pablo Picasso")
NOT_IT = "This may not be a picture of the work itself."


def _hunters(**changes):
    work = {
        "qid": HUNTERS,
        "title": "The Hunters in the Snow",
        "sitelinks": 39,
        "year": 1565,
        "image": COMMONS,
        "creators": (RegistryCreator(qid=BRUEGEL, name="Pieter Brueghel the Elder"),),
        "media": ("oil paint", "panel"),
        "holders": (RegistryHolder(qid="Q95569", name="Kunsthistorisches Museum", inventory="GG_1838"),),
        "height_cm": 117.0,
        "width_cm": 162.0,
    }
    return RegistryWork(**(work | changes))


@pytest.fixture
def registry():
    return FakeRegistry(
        works={
            HUNTERS: _hunters(),
            "Q7": _hunters(qid="Q7", title='Snow <img src=x onerror="window.pwned=1">', image=None),
            "Q8": _hunters(qid="Q8", title="A Rothko of theirs", creators=(RegistryCreator(qid=ROTHKO, name="Mark Rothko"),)),
            # Measured by Wikidata in one dimension only, with a picture Commons cannot size.
            "Q9": _hunters(qid="Q9", title="Half measured", image=UNSIZED, width_cm=None),
            "Q10": _hunters(qid="Q10", title="A postcard of it", image=POSTCARD, height_cm=None, width_cm=None),
            GUERNICA: _hunters(
                qid=GUERNICA, title="Guernica", year=1937, image=STREET, image_doubted=True, creators=(PICASSO_MADE,)
            ),
        },
        image_sizes={COMMONS: RegistryImageSize(width=6000, height=4400), POSTCARD: RegistryImageSize(width=300, height=200)},
        artists={
            BRUEGEL: RegistryArtist(
                qid=BRUEGEL,
                name="Pieter Brueghel the Elder",
                born=1525,
                died=1569,
                description="Flemish painter",
                movements=("Northern Renaissance",),
                works=(
                    RegistryWorkEntry(qid=HUNTERS, title="The Hunters in the Snow", sitelinks=39, year=1565, image=COMMONS),
                    RegistryWorkEntry(qid=HARVESTERS, title="The Harvesters", sitelinks=25, year=1565),
                ),
                works_total=125,
            ),
            ROTHKO: RegistryArtist(qid=ROTHKO, name="Mark Rothko"),
            # His best known is shown by a photograph of a copy in a street.
            PICASSO: RegistryArtist(
                qid=PICASSO,
                name="Pablo Picasso",
                works=(
                    RegistryWorkEntry(qid=GUERNICA, title="Guernica", sitelinks=79, year=1937, image=STREET, image_doubted=True),
                    RegistryWorkEntry(qid="Q910199", title="Les Demoiselles d'Avignon", sitelinks=57, year=1907, image=COMMONS),
                ),
                works_total=2,
            ),
        },
    )


@pytest.fixture
def rothko(services, service):
    """Rothko in the library, matched, with one held work carrying a QID."""
    artist = service.add_artist(name="Mark Rothko", born=1903, died=1970)
    work = service.add_artwork(title="Untitled (Purple, White, and Red)", artist_id=artist.id, date_created="1953")
    services.identity.set_work_identity(work.id, HELD_ROTHKO)
    services.identity.set_artist_identity(artist.id, ROTHKO)
    return artist, work


@pytest.fixture
def small_pictures():
    return FakePictures({COMMONS: a_jpeg(330, 240)})


def _fact(ui, term):
    """The value beside `term` in the page's facts: a page that states no such fact has none, and an assertion on it waits."""
    terms = ui.page.locator("#view dl.facts dt", has_text=term)
    return terms.first.locator("xpath=following-sibling::dd[1]")


class TestAWorkNotHeld:
    def test_a_picture_that_may_not_be_of_it_is_shown_and_said_so(self, ui, pictures_load):
        ui.open(f"#work/{GUERNICA}")
        ui.page.wait_for_selector("#view h1:text-is('Guernica')")

        expect(ui.page.locator(".work-room .wall-label")).to_contain_text(NOT_IT, use_inner_text=True)
        expect(ui.page.locator(".work-room > .picture img")).to_have_attribute("src", re.compile("^" + re.escape(STREET)))

        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view h1:text-is('The Hunters in the Snow')")
        expect(ui.page.locator(".work-room .wall-label")).to_contain_text("Oil paint, panel", use_inner_text=True)
        expect(ui.view).not_to_contain_text(NOT_IT)

    def test_it_shows_what_wikidata_says_and_how_to_find_it(self, ui, pictures_load):
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view h1:text-is('The Hunters in the Snow')")

        # Who, when and in what are on its label, as on a held work's page; who
        # holds it, in the facts below.
        line = ui.page.locator(".work-room .wall-label")
        expect(line).to_contain_text("Pieter Brueghel the Elder", use_inner_text=True)
        expect(line).to_contain_text("1565", use_inner_text=True)
        expect(line).to_contain_text("Oil paint, panel", use_inner_text=True)
        expect(_fact(ui, "Held by")).to_have_text("Kunsthistorisches Museum (GG_1838)", use_inner_text=True)
        expect(ui.page.locator(".work-room .label-kicker")).to_have_text("Not in your collection", use_inner_text=True)
        image = ui.page.locator(".work-room > .picture img")
        expect(image).to_have_attribute("src", re.compile("^" + re.escape(f"{COMMONS}?width=")))
        expect(image).to_have_attribute("referrerpolicy", "no-referrer")
        expect(ui.page.locator(f"#view a[href='https://www.wikidata.org/wiki/{HUNTERS}']")).to_have_count(1)

    def test_its_room_takes_its_colour_from_the_picture_once_that_is_there(self, ui, small_pictures):
        """The mat the library would take from the same picture, asked for only when there is a picture on the page."""
        waiting = []

        def hold(route):
            waiting.append(route)

        ui.page.route("https://commons.wikimedia.org/**", hold)
        ground = "async (mat) => `--ground: ${(await import('/static/core/room.js')).roomFor(mat).ground};`"
        room = ui.page.locator("#view .work-room")

        with ui.page.expect_request("https://commons.wikimedia.org/**"):
            ui.open(f"#work/{HUNTERS}")
        # Everything else on the page has come, and the picture has not.
        expect(ui.page.locator("#more-by")).to_have_count(1)
        expect(room).to_have_attribute("style", re.compile(re.escape(ui.page.evaluate(ground, None))))
        assert small_pictures.asked == []

        for route in waiting:
            route.fulfill(content_type="image/jpeg", body=a_jpeg(330, 240))

        mat = derived_from(a_jpeg(330, 240))
        assert mat is not None
        expect(room).to_have_attribute("style", re.compile(re.escape(ui.page.evaluate(ground, mat))))
        assert small_pictures.asked == [COMMONS]

    def test_keep_is_the_one_filled_act_and_get_is_the_slower_way(self, ui):
        """Keep is the page's one filled act, on its label. *Get this work*, which lets a
        person choose the theme and judge the copy, is with the scans it is judged by,
        quiet, and its cost on the button's line, not the middle of the field and its
        label, as a photograph found it."""
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view .look button:text-is('Get this work')")

        expect(ui.page.locator("#view .action:not(.quiet):visible")).to_have_text(["Keep"], use_inner_text=True)
        expect(ui.page.locator(".work-room .label-acts button:text-is('Keep')")).to_have_count(1)
        button, tier = ui.page.evaluate("""() => {
            const box = (node) => { const b = node.getBoundingClientRect(); return [b.top, b.bottom]; };
            const get = [...document.querySelectorAll('.look button')].find((one) => one.textContent === 'Get this work');
            return [box(get), box(document.querySelector('.look .badge-tier'))];
        }""")
        assert abs((button[0] + button[1]) / 2 - (tier[0] + tier[1]) / 2) <= 3

    def test_it_says_how_big_the_work_is_and_how_big_its_picture_is(self, ui):
        """Size on the label, as a museum gives it, and drawn beside a visitor in the
        household's units; the picture's pixels and fit with the scans, as a review card
        gives a scan's."""
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view .picture-size")

        expect(ui.page.locator(".work-room .label-facts span").last).to_have_text("46.1 × 63.8 in")
        expect(ui.page.locator(".work-size .size-words")).to_have_text("46.1 × 63.8 in")
        size = ui.page.locator("#view .picture-size")
        # Meeting the minimum is not news, so no badge follows the pixels.
        expect(size).to_have_text("The picture above is the one Wikidata names, 6,000 × 4,400 px.", use_inner_text=True)

    def test_a_picture_too_small_for_the_wall_says_so(self, ui):
        ui.open("#work/Q10")
        ui.page.wait_for_selector("#view .picture-size")

        expect(ui.page.locator("#view .picture-size")).to_have_text(
            "The picture above is the one Wikidata names, 300 × 200 px. ▲ below minimum", use_inner_text=True
        )
        # The label is drawn with the size line, which has just shown: nobody knows how big
        # the work is, so nothing says, in either unit, and nothing is drawn. A pattern, so the leading space is kept.
        expect(ui.page.locator(".work-room .label-facts")).not_to_contain_text(re.compile(r"\d (cm|in)\b"), use_inner_text=True)
        expect(ui.page.locator(".work-size")).to_have_count(0)

    def test_with_one_dimension_and_no_picture_size_it_says_only_what_it_knows(self, ui):
        ui.open("#work/Q9")
        ui.page.wait_for_selector("#view h1:text-is('Half measured')")

        # In words, with nothing drawn: a drawing would have to invent the other side.
        expect(ui.page.locator(".work-size .size-words")).to_have_text("46.1 in high")
        expect(ui.page.locator(".work-size svg")).to_have_count(0)
        # No pixels are given for a picture nobody has measured.
        expect(ui.page.locator("#view .picture-size")).to_have_text(
            "The picture above is the one Wikidata names.", use_inner_text=True
        )

    def test_it_says_whose_picture_this_is_and_what_get_asks(self, ui):
        """The picture is Wikidata's choice, not necessarily what a Get will bring back."""
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view button:text-is('Get this work')")

        expect(ui.page.locator("#view .picture-size", has_text="the one Wikidata names")).to_have_count(1)
        expect(ui.page.locator("#view .look p", has_text="Keep finds the best copy by itself.")).to_have_count(1)
        expect(ui.page.locator("#view .look p", has_text="what the sources hold now")).to_have_count(1)

    def test_it_offers_get_rather_than_a_museum_search(self, ui):
        """Ruling 3 replaced the seeded museum search with Get; `test_getting.py` drives it."""
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view button:text-is('Get this work')")

        # Neither the old wording nor today's for a search in words: this page gets.
        expect(
            ui.page.locator("#view button:has-text('Search museums'), #view :is(a, button):has-text('Ask about')")
        ).to_have_count(0)

    def test_the_rest_of_their_work_follows_without_this_one(self, ui):
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("section[aria-labelledby='more-by'] .unseen a")

        expect(ui.page.locator("#more-by")).to_have_text("More by Pieter Brueghel the Elder", use_inner_text=True)
        # By name, since nobody has a free picture of it, and nothing hangs in its place.
        titles = ui.page.locator("section[aria-labelledby='more-by'] a")
        expect(titles).to_have_text(["The Harvesters"], use_inner_text=True)

        ui.page.click("section[aria-labelledby='more-by'] a:has-text('The Harvesters')")
        ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#work/${qid}`", arg=HARVESTERS)

    def test_a_wanted_work_says_so_on_its_page_and_in_the_rest_of_their_work(self, ui, want_item):
        want_item(HUNTERS, "The Hunters in the Snow")
        want_item(HARVESTERS, "The Harvesters")
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("section[aria-labelledby='more-by'] .unseen a")

        expect(ui.page.locator(".work-room .label-kicker")).to_have_text(
            "Not in your collection. It is on your Wanted list.", use_inner_text=True
        )
        row = ui.page.locator("section[aria-labelledby='more-by'] .unseen li", has_text="The Harvesters")
        expect(row).to_have_text("The Harvesters, 1565 · On your Wanted list", use_inner_text=True)

    def test_its_unheld_artist_opens_their_page_here(self, ui):
        ui.open(f"#work/{HUNTERS}")
        ui.page.click(".work-room .label-artist a:has-text('Pieter Brueghel the Elder')")

        ui.page.wait_for_selector("#view h1:text-is('Pieter Brueghel the Elder')")
        expect(ui.page).to_have_url(re.compile(re.escape(f"#artist/{BRUEGEL}") + r"(\?[^#]*)?$"))

    def test_a_held_artist_opens_the_library_page(self, ui, rothko):
        artist, _work = rothko
        ui.open("#work/Q8")
        ui.page.click(".work-room .label-artist a:has-text('Mark Rothko')")

        ui.page.wait_for_function("(id) => window.location.hash.split('?')[0] === `#artist/${id}`", arg=artist.id)

    def test_registry_text_arrives_as_words_not_markup(self, ui):
        ui.open("#work/Q7")
        ui.page.wait_for_selector("#view h1")

        expect(ui.page.locator("#view h1")).to_contain_text("<img", use_inner_text=True)
        expect(ui.page.locator("#view h1 img")).to_have_count(0)
        assert ui.page.evaluate("() => window.pwned") is None
        expect(ui.page.locator(".work-room .label-kicker")).to_have_text("Not in your collection", use_inner_text=True)

    def test_an_item_wikidata_does_not_have_says_so(self, ui):
        ui.open("#work/Q999999")
        ui.page.wait_for_selector("#view h1:text-is('Wikidata has no such work')")

        expect(ui.page.locator("#view p.note")).to_contain_text("Q999999", use_inner_text=True)

    def test_an_outage_says_so(self, ui, registry):
        registry.failing = True
        ui.open(f"#work/{HUNTERS}")
        ui.page.wait_for_selector("#view p.note")

        expect(ui.page.locator("#view p.note")).to_contain_text("could not be asked", use_inner_text=True)


class TestAWorkHeld:
    def test_its_qid_is_replaced_by_the_librarys_page_and_back_skips_it(self, ui, rothko):
        _artist, work = rothko
        ui.open("#collection")
        ui.page.evaluate("(qid) => { window.location.hash = `#work/${qid}`; }", HELD_ROTHKO)

        ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#work/${id}`)", arg=work.id)
        ui.page.wait_for_selector(f"#view h1:text-is('{work.title}')")
        ui.page.go_back()
        ui.page.wait_for_function("() => window.location.hash.startsWith('#collection')")

    def test_their_work_on_the_artist_page_opens_the_unheld_ones_here(self, ui):
        ui.open(f"#artist/{BRUEGEL}")
        ui.page.click("section[aria-labelledby='their-work'] a:has-text('The Harvesters')")

        ui.page.wait_for_function("(qid) => window.location.hash.split('?')[0] === `#work/${qid}`", arg=HARVESTERS)


class TestAnArtistNotHeld:
    def test_it_shows_the_registry_half_and_says_nothing_is_held(self, ui, pictures_load):
        ui.open(f"#artist/{BRUEGEL}")
        ui.page.wait_for_selector("#view h1:text-is('Pieter Brueghel the Elder')")
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] .hang")

        head = ui.page.locator(".work-room .artist-label")
        expect(head).to_contain_text("1525–1569", use_inner_text=True)
        expect(head.locator("p:text-is('Nothing of theirs is in your collection.')")).to_have_count(1)
        expect(head).to_contain_text("Flemish painter", use_inner_text=True)
        # The one with a picture hangs, and the other is named under it.
        expect(ui.page.locator("section[aria-labelledby='their-work'] .hang-title")).to_have_text(["The Hunters in the Snow"])
        expect(ui.page.locator("section[aria-labelledby='their-work'] .unseen a")).to_have_text(["The Harvesters"])
        # And the page opens on the picture there is.
        expect(ui.page.locator(".work-room > .picture img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))

    def test_a_picture_that_may_not_be_of_the_work_is_hung_and_said_so_and_never_opens_the_page(self, ui, pictures_load):
        ui.open(f"#artist/{PICASSO}")
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] .hang")

        expect(ui.page.locator(".work-room > .picture img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))
        works = ui.page.locator(
            "section[aria-labelledby='their-work'] li[data-artwork], section[aria-labelledby='their-work'] .hang li"
        )
        expect(works.filter(has_text="Guernica")).to_contain_text(NOT_IT, use_inner_text=True)
        expect(works.filter(has_text="Demoiselles")).not_to_contain_text(NOT_IT)

    def test_nor_does_one_nobody_could_look_into(self, ui, registry, pictures_load):
        """Commons did not say what it is of: it hangs with the rest, nothing is said of it, and the page opens on another."""
        picasso = registry.artists[PICASSO]
        guernica, demoiselles = picasso.works
        registry.artists[PICASSO] = replace(picasso, works=(replace(guernica, image_doubted=None), demoiselles))
        ui.open(f"#artist/{PICASSO}")
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] .hang")

        expect(ui.page.locator(".work-room > .picture img")).to_have_attribute("src", re.compile("^" + re.escape(COMMONS)))
        expect(ui.page.locator("section[aria-labelledby='their-work'] .hang-title")).to_have_text(
            ["Guernica", "Les Demoiselles d'Avignon"]
        )
        expect(ui.view).not_to_contain_text(NOT_IT)

    def test_it_says_where_held_work_is_filed_rather_than_that_none_is_held(self, ui, services, service):
        """A library work Wikidata lists under this artist, filed under a library artist with no item."""
        unmatched = service.add_artist(name="Bruegel, Pieter")
        work = service.add_artwork(title="The Hunters in the Snow", artist_id=unmatched.id)
        services.identity.set_work_identity(work.id, HUNTERS)
        ui.open(f"#artist/{BRUEGEL}")
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] .unseen")

        expect(ui.view).to_contain_text("You have some of their work, filed under another artist.", use_inner_text=True)
        expect(ui.view).not_to_contain_text("Nothing of theirs", use_inner_text=True)
        row = ui.page.locator("section[aria-labelledby='their-work'] .unseen li", has_text="The Hunters in the Snow")
        expect(row).to_contain_text("In your collection", use_inner_text=True)

    def test_a_held_artists_qid_is_replaced_by_their_library_page(self, ui, rothko):
        artist, _work = rothko
        ui.open(f"#artist/{ROTHKO}")

        ui.page.wait_for_function("(id) => window.location.hash.startsWith(`#artist/${id}`)", arg=artist.id)
        ui.page.wait_for_selector("#view h2:has-text('In your collection')")

    def test_an_outage_says_so_under_the_header(self, ui, registry):
        registry.failing = True
        ui.open(f"#artist/{BRUEGEL}")
        expect(ui.page.locator("section[aria-labelledby='their-work'] .passage-said")).to_contain_text(
            "could not be asked", use_inner_text=True
        )

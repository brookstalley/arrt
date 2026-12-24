"""Library › Artists and the Artist page, in a real browser against a real server.

The hub (ruling 4): who the artist is, what the library holds of theirs, what
Wikidata lists with the held ones marked, and which collections hold their work.
The registry is a fake installed where the entry point builds Wikidata's, so
every state its half can be in is reachable: answering, down, and silent about
an artist the library has not matched.

**Registry text is written by anyone**, so one test hands the page a description
carrying markup and asserts it arrives as words, not as an element.
"""

import re
from dataclasses import replace

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from fakes import FakeRegistry
from playwright.sync_api import expect

from arrt.library.registry import ItemId, RegistryArtist, RegistryHolding, RegistryPerson, RegistryText, RegistryWorkEntry

ROTHKO = "Q160149"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/Rothko%20chapel.jpg"


@pytest.fixture
def registry():
    return FakeRegistry(
        artists={
            ROTHKO: RegistryArtist(
                qid=ROTHKO,
                description='American painter <img src=x onerror="window.pwned=1">',
                movements=("abstract expressionism",),
                works=(
                    RegistryWorkEntry(qid="Q2956755", title="Rothko Chapel", sitelinks=13, year=1971, image=COMMONS),
                    RegistryWorkEntry(qid="Q17038023", title="No 1", sitelinks=6, year=1954),
                    # What the label service returns for an item with no label it can read.
                    RegistryWorkEntry(qid="Q16682090", title="Q16682090", sitelinks=1, year=1964),
                ),
                works_total=1276,
                holdings=(RegistryHolding(qid="Q214867", name="National Gallery of Art", works=1128),),
            )
        },
        # Not among the most renowned, as none of the owner's Rothkos is: it is
        # listed because the library holds it, which is the case that matters.
        extra_works={
            "Q20270685": RegistryWorkEntry(qid="Q20270685", title="Untitled (Purple, White, and Red)", sitelinks=2, year=1953)
        },
    )


@pytest.fixture
def rothko(services, service):
    """Rothko, matched, with one work whose QID Wikidata lists, and a theme to put it in."""
    artist = service.add_artist(name="Mark Rothko", born=1903, died=1970)
    work = service.add_artwork(title="Untitled (Purple, White, and Red)", artist_id=artist.id, date_created="1953")
    services.identity.set_work_identity(work.id, "Q20270685")
    services.identity.set_artist_identity(artist.id, ROTHKO)
    services.display.add_theme(name="Colour fields")
    return artist, work


@pytest.fixture
def give_a_picture(give_a_master, settings, decodable_jpeg):
    """A master on record with its file behind it, so the work is one there is a picture of."""

    def _give(work):
        give_a_master(work)
        decodable_jpeg(settings.art_root / f"raw/{work.id}.tif", width=400, height=300)

    return _give


def _page(ui, artist):
    ui.open(f"#artist/{artist.id}")
    ui.page.wait_for_selector(f"#view h1:has-text('{artist.name}')")


def _registry_answered(ui):
    expect(ui.page.locator("#their-work")).to_be_visible()
    expect(ui.page.locator("section[aria-labelledby='their-work']")).not_to_have_attribute("data-waiting", "")


class TestTheIndex:
    # Library › Artists became Lidarr's poster index, in surname order (the
    # owner's ruling). The table it was is the second view, so the old
    # "listed with counts" test is replaced by one per view rather than dropped.

    def test_held_artists_are_posters_in_surname_order_and_open_their_page(self, ui, rothko, seeded_service, give_a_master):
        artist, work = rothko
        # Only a work holding a master pictures its artist (2026-10-14).
        give_a_master(work)
        ui.serve_image(f"**/api/works/{work.id}/thumbnail*")
        ui.open("#artist")
        ui.page.wait_for_selector("ul.artist-posters li.card")

        expect(ui.page.locator("ul.artist-posters .card-title")).to_have_text(
            ["Salvador Dalí", "Charles Demuth", "Mark Rothko"], use_inner_text=True
        )
        rothko_card = ui.page.locator(f"li.card[data-artist='{artist.id}']")
        expect(rothko_card.locator(".card-meta")).to_have_text("1903–1970 · 1 work", use_inner_text=True)
        expect(rothko_card.locator("img")).to_have_attribute("src", f"/api/works/{work.id}/thumbnail")

        ui.page.click("ul.artist-posters a:has-text('Mark Rothko')")
        ui.page.wait_for_selector("#view h1:has-text('Mark Rothko')")
        assert ui.page.evaluate("() => window.location.hash") == f"#artist/{artist.id}"

    def test_the_table_view_is_the_same_order_and_is_kept_in_the_address(self, ui, rothko, seeded_service):
        ui.open("#artist")
        ui.page.wait_for_selector("ul.artist-posters")
        ui.page.click("button.menu-button-trigger:has-text('View')")
        ui.page.click("[role='menuitemradio']:has-text('Table')")
        ui.page.wait_for_selector("#view table tbody tr")

        assert ui.page.evaluate("() => window.location.hash") == "#artist?view=table"
        expect(ui.page.locator("button.menu-button-trigger", has_text="View")).to_have_text(
            re.compile(r"^View: Table"), use_inner_text=True
        )
        expect(ui.page.locator("#view tbody td:first-child")).to_have_text(
            ["Salvador Dalí", "Charles Demuth", "Mark Rothko"], use_inner_text=True
        )
        ui.page.reload()
        ui.page.wait_for_selector("#view table tbody tr")
        expect(ui.page.locator("#view table tbody tr")).to_have_count(3)
        expect(ui.page.locator("ul.artist-posters")).to_have_count(0)

    def test_every_artist_is_reached_by_keyboard(self, ui, rothko, seeded_service):
        """The picture is a pointer's shortcut; the name is the control, and Tab reaches each one."""
        ui.open("#artist")
        ui.page.wait_for_selector("ul.artist-posters li.card")
        ui.page.focus("button.menu-button-trigger")

        reached = []
        for _ in range(6):
            ui.page.keyboard.press("Tab")
            reached.append(ui.page.evaluate("() => document.activeElement.textContent"))

        assert reached[:3] == ["Salvador Dalí", "Charles Demuth", "Mark Rothko"]

    @pytest.mark.parametrize(("width", "fewest", "most"), [(1280, 5, 99), (390, 2, 2)], ids=["desktop", "phone"])
    def test_the_posters_fill_the_width_and_pair_on_a_phone(self, ui, rothko, seeded_service, width, fewest, most):
        """Several to a row on a desktop, two on a phone (Lidarr's poster index), never past the page edge."""
        ui.page.set_viewport_size({"width": width, "height": 900})
        ui.open("#artist")
        ui.page.wait_for_selector("ul.artist-posters li.card")

        tracks = ui.page.evaluate(
            "() => getComputedStyle(document.querySelector('ul.artist-posters')).gridTemplateColumns.split(' ').length"
        )
        assert fewest <= tracks <= most
        expect(ui.page.locator("ul.artist-posters")).to_be_visible()
        grid = ui.page.locator("ul.artist-posters").bounding_box()  # one-shot: geometry, measured once the posters are visible
        assert grid["x"] + grid["width"] <= width, "the grid runs past the page"

    def test_a_picture_that_fails_to_load_says_so_and_keeps_the_card(self, ui, rothko, seeded_service):
        """The case the owner's catalogue meets: a pictured work whose master has not arrived, so its thumbnail fails."""
        artist, work = rothko
        ui.serve(f"**/api/works/{work.id}/thumbnail*", (404, {"error": "No image yet."}))
        ui.open("#artist")
        ui.page.wait_for_selector(f"li.card[data-artist='{artist.id}'] .card-image-absent")

        card = ui.page.locator(f"li.card[data-artist='{artist.id}']")
        expect(card.locator(".card-image-absent")).to_have_text("No picture", use_inner_text=True)
        expect(card.locator(".card-title")).to_have_text("Mark Rothko", use_inner_text=True)
        expect(card.locator(".card-meta")).to_have_text("1903–1970 · 1 work", use_inner_text=True)
        expect(card.locator("img"), "a broken image was left in the card").to_have_count(0)

    def test_the_sidebar_offers_artists_under_artworks(self, ui, rothko):
        ui.open("#collection")
        ui.page.wait_for_selector("#view h1")

        ui.page.get_by_role("link", name="Artists").click()
        ui.page.wait_for_selector("#view h1:has-text('Artists')")


class TestTheArtistPage:
    def test_the_held_works_are_shown_and_only_theirs_in_circulation(self, ui, service, rothko):
        """An archived Rothko and another painter's work are both in the catalogue; neither belongs here."""
        artist, work = rothko
        gone = service.add_artwork(title="Rothko, archived", artist_id=artist.id)
        service.archive_artwork(gone.id)
        other = service.add_artist(name="Someone Else")
        service.add_artwork(title="Not a Rothko", artist_id=other.id)
        _page(ui, artist)

        # The count is beside the section's name, which names it only.
        section = ui.page.locator("section[aria-labelledby='in-your-collection']")
        expect(section.locator(".page-facts")).to_have_text("1 work", use_inner_text=True)
        expect(ui.page.locator("#in-your-collection")).to_have_text("In your collection", use_inner_text=True)
        expect(section.locator(".hang-title")).to_have_text([work.title], use_inner_text=True)

    def test_the_page_opens_on_a_picture_of_theirs_in_its_own_room(self, ui, rothko, give_a_picture, pictures_load):
        """The picture the Artists index knows them by, large, on its own mat, saying which
        it is and opening it; pressing the picture walks through all that has one."""
        artist, work = rothko
        give_a_picture(work)
        _page(ui, artist)

        room = ui.page.locator(".work-room")
        expect(room.locator(":scope > .picture img")).to_have_attribute(
            "src", re.compile("^" + re.escape(f"/api/works/{work.id}/thumbnail"))
        )
        expect(room.locator("h1")).to_have_text("Mark Rothko")
        expect(room.locator(".label-life").first).to_have_text("1903–1970")
        expect(room.locator(".artist-shown a")).to_have_text(work.title)
        expect(room.locator(".artist-shown a")).to_have_attribute("href", re.compile("^" + re.escape(f"#work/{work.id}")))
        room.locator(":scope > .picture").click()
        expect(ui.page.locator("dialog.looking[open]")).to_be_visible()

    def test_an_artist_with_no_picture_here_opens_on_their_name(self, ui, rothko):
        artist, _work = rothko
        _page(ui, artist)

        expect(ui.page.locator("#view .artist-head h1")).to_have_text("Mark Rothko")
        expect(ui.page.locator("#view .work-room")).to_have_count(0)

    def test_two_held_works_naming_one_item_are_shown_as_a_duplicate(self, ui, services, service, rothko):
        """The duplicate a curator should see: said in a sentence, with a way to each."""
        artist, work = rothko
        twin = service.add_artwork(title="Untitled (Purple, White, and Red), again", artist_id=artist.id)
        services.identity.set_work_identity(twin.id, "Q20270685")
        _page(ui, artist)
        _registry_answered(ui)

        said = ui.page.locator(".held-twice p")
        expect(said).to_contain_text("You have one work twice: ", use_inner_text=True)
        # Two works and a way to each, in whichever order: a set has no retrying form.
        expect(said.locator("a")).to_have_count(2)
        ways = said.locator("a").evaluate_all(
            "(links) => links.map((a) => a.hash.split('?')[0])"
        )  # one-shot: once both links are drawn
        assert set(ways) == {f"#work/{work.id}", f"#work/{twin.id}"}

    def test_their_other_work_says_a_wanted_one_is_wanted_and_leaves_out_what_is_already_hung(
        self, ui, rothko, want_item, pictures_load
    ):
        """The held Rothko is on Wikidata's list too; it is hung above, and not twice."""
        artist, work = rothko
        want_item("Q17038023", "No 1")
        _page(ui, artist)
        _registry_answered(ui)

        expect(_their_line(ui, "No 1")).to_have_text("No 1, 1954 · On your Wanted list", use_inner_text=True)
        expect(_their_work(ui).locator(".hang-title")).to_have_text(["Rothko Chapel"])
        expect(_their_work(ui)).not_to_contain_text(work.title, use_inner_text=True)

    def test_a_held_work_with_no_master_asks_for_no_thumbnail(self, ui, rothko, give_a_picture, pictures_load):
        """A work with no master is asked for no picture, here or at the head of the page.

        Red when the client asks for the first held work's thumbnail whatever the
        server says: the first load requests one the server would refuse.
        """
        artist, work = rothko
        _page(ui, artist)
        _registry_answered(ui)
        tile = ui.page.locator("section[aria-labelledby='in-your-collection'] .hang li")
        expect(tile).to_have_count(1)
        expect(tile.locator("img")).to_have_count(0)
        assert not [url for url in ui.requests if "/thumbnail" in url], "a work with no master was asked for a picture"

        give_a_picture(work)
        _page(ui, artist)
        _registry_answered(ui)
        expect(tile.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(f"/api/works/{work.id}/thumbnail")))

    def test_their_other_work_hangs_what_can_be_seen_with_keep_and_names_the_rest(self, ui, rothko, pictures_load):
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        chapel = _their_work(ui).locator(".hang li")
        expect(chapel.locator(".hang-title")).to_have_text(["Rothko Chapel"])
        expect(chapel.locator(".hang-byline")).to_have_text("1971")
        expect(chapel.get_by_role("button", name="Keep Rothko Chapel")).to_be_visible()
        # The rest by name, and one with no name we can read says so.
        expect(_their_work(ui).locator(".unseen li")).to_have_text(
            ["No 1, 1954", "No English title (Q16682090), 1964"], use_inner_text=True
        )
        expect(_their_work(ui).locator(".unseen button")).to_have_count(0)
        expect(_their_work(ui)).to_contain_text("The best known of the 1,276 works Wikidata lists.", use_inner_text=True)

    def test_a_long_list_of_works_nobody_has_a_picture_of_waits_behind_its_heading(self, ui, rothko, registry, pictures_load):
        """Past a dozen they fold, with how many there are, so a page of pictures does not
        end in a page of names; in *Select* mode each can still be ticked."""
        listed = registry.artists[ROTHKO]
        more = tuple(RegistryWorkEntry(qid=f"Q{n}", title=f"Drawing {n}", sitelinks=0) for n in range(1, 14))
        registry.artists[ROTHKO] = replace(listed, works=(listed.works[0], *more))
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        fold = _their_work(ui).locator("details.unseen")
        expect(fold.locator("summary")).to_have_text("And 13 with no picture anyone may share", use_inner_text=True)
        expect(fold.locator("li").first).to_be_hidden()
        ui.page.click("#view button.select-toggle")
        fold.locator("summary").click()
        expect(fold.get_by_role("checkbox", name=re.compile("Drawing 13"))).to_be_visible()

    @pytest.mark.parametrize("width", [1280, 390], ids=["desktop", "phone"])
    def test_their_work_shows_each_picture_large_enough_to_choose_by(self, ui, rothko, registry, pictures_load, width):
        """The picture is what a curator picks a work by, on a phone too, and nothing runs
        past the window: with a title longer than a phone is wide, as Dalí has, and a year
        before the common era."""
        listed = registry.artists[ROTHKO]
        registry.artists[ROTHKO] = replace(
            listed,
            works=(
                *listed.works,
                RegistryWorkEntry(qid="Q1", title="Galacidalacidesoxyribonucleicacid", sitelinks=0, year=1963),
                RegistryWorkEntry(qid="Q2", title="A fresco", sitelinks=0, year=-50),
            ),
        )
        ui.page.set_viewport_size({"width": width, "height": 900})
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        image = _their_work(ui).locator(".hang img")
        image.scroll_into_view_if_needed()
        expect(image).to_be_visible()
        box = image.bounding_box()  # one-shot: geometry, measured once it is visible
        assert min(box["width"], box["height"]) >= 100, "the picture is too small to tell works apart"
        assert ui.page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"), "the page scrolls sideways"
        expect(_their_line(ui, "A fresco")).to_have_text("A fresco, 50 BCE", use_inner_text=True)

    def test_an_image_found_is_a_commons_thumbnail_that_sends_no_referrer(self, pictures_load, rothko):
        # The picture has to load to stay on the page, and Commons is not asked.
        ui = pictures_load
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        found = _their_work(ui).locator(".hang img")
        expect(found).to_have_attribute("src", re.compile("^" + re.escape(f"{COMMONS}?width=") + r"\d+$"))
        expect(found).to_have_attribute("referrerpolicy", "no-referrer")

    def test_registry_text_arrives_as_words_not_markup(self, ui, rothko):
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        expect(ui.page.get_by_text('American painter <img src=x onerror="window.pwned=1">')).to_have_count(1)
        assert ui.page.evaluate("() => window.pwned") is None

    def test_holdings_and_movements_are_shown(self, ui, rothko):
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        expect(ui.page.get_by_text("National Gallery of Art: 1,128")).to_have_count(1)
        expect(ui.page.get_by_text("abstract expressionism")).to_have_count(1)

    def test_a_registry_outage_leaves_the_library_half_working(self, ui, rothko, registry):
        artist, work = rothko
        registry.failing = True
        _page(ui, artist)
        _registry_answered(ui)

        expect(ui.page.locator("section[aria-labelledby='their-work'] .passage-said")).to_contain_text(
            "could not be asked", use_inner_text=True
        )
        expect(ui.page.locator("section[aria-labelledby='in-your-collection'] .hang-title")).to_have_text(
            [work.title], use_inner_text=True
        )

    def test_an_unmatched_artist_says_so(self, ui, services, service):
        painter = service.add_artist(name="Unmatched Painter")
        service.add_artwork(title="Something", artist_id=painter.id)
        _page(ui, painter)
        _registry_answered(ui)

        expect(ui.page.locator("section[aria-labelledby='their-work'] .passage-said")).to_contain_text(
            "not matched to Wikidata", use_inner_text=True
        )

    def test_more_like_this_writes_an_artist_affinity(self, ui, services, rothko):
        artist, _work = rothko
        _page(ui, artist)

        ui.page.click("button:has-text('More like this')")
        ui.page.wait_for_selector("text=Recorded: more like this for Mark Rothko.")

        affinities = {(affinity.kind, affinity.value): affinity for affinity in services.taste.list_affinities()}
        recorded = affinities[("artist", "Mark Rothko")]
        assert (str(recorded.sentiment), recorded.open_to_more) == ("loves", True)

    def test_the_reactions_stand_quietly_by_the_name_and_select_with_the_works(self, ui, rothko, give_a_picture):
        """The three reactions are about the artist, so they are under the name, as words
        and not as drawn buttons beside the page's one act; *Select* is about the works,
        so its toolbar is with them. What was recorded is said beside the reactions."""
        artist, work = rothko
        give_a_picture(work)
        _page(ui, artist)

        taste = ui.page.get_by_role("group", name="What you think of Mark Rothko")
        expect(taste.locator("button")).to_have_text(["More like this", "Not this", "Tell me more"])
        expect(taste.locator("button.action")).to_have_count(0)
        expect(ui.page.locator("#view .action:not(.quiet):visible")).to_have_count(1)
        toolbar = ui.page.locator("section[aria-labelledby='in-your-collection'] .page-toolbar")
        expect(ui.page.locator("#view .page-toolbar")).to_have_count(1)
        expect(toolbar.locator("button:visible")).to_have_text(["Select"])

        taste.get_by_role("button", name="Not this").click()
        expect(taste.locator("p[aria-live]")).to_have_text("Recorded: not this for Mark Rothko.")

    def test_tell_me_more_writes_cool_and_still_open(self, ui, services, rothko):
        """The one place an artist with no judgment yet can be given it, since Ask's cards carry two."""
        artist, _work = rothko
        _page(ui, artist)

        ui.page.click("button:has-text('Tell me more')")
        ui.page.wait_for_selector("text=Recorded: tell me more for Mark Rothko.")

        affinities = {(affinity.kind, affinity.value): affinity for affinity in services.taste.list_affinities()}
        recorded = affinities[("artist", "Mark Rothko")]
        assert (str(recorded.sentiment), recorded.open_to_more) == ("cool", True)

    def test_a_selection_is_added_to_a_theme(self, ui, services, rothko):
        artist, work = rothko
        _page(ui, artist)

        # In *Select* mode, whose acts in the toolbar hold *Add to theme…* for
        # every list (`core/selecting.js`); the theme is chosen in its dialog.
        ui.page.click("#view button.select-toggle")
        ui.page.check(f"input[aria-label^='Select {work.title},']")
        ui.page.click("#view .selection button.selection-add")
        ui.page.click("dialog button.add-confirm")
        ui.page.wait_for_selector("text=Added 1 work to Colour fields.")

        theme = next(t for t in services.display.list_themes() if t.name == "Colour fields")
        assert list(services.display.theme_work_ids(theme.id)) == [work.id]

    def test_a_server_fault_is_an_error_not_an_absent_artist(self, ui, rothko):
        """Only the catalogue's refusal means nobody is here; a 500 is the error banner's."""
        artist, _work = rothko
        ui.page.route(
            f"**/api/artists/{artist.id}",
            lambda route: route.fulfill(status=500, content_type="application/json", body="{}"),
        )
        ui.open(f"#artist/{artist.id}")

        ui.page.wait_for_selector("#error:not([hidden])")
        expect(ui.page.locator("#error")).to_contain_text("500", use_inner_text=True)
        expect(ui.page.locator("#view h1:has-text('That artist is not here')")).to_have_count(0)

    def test_an_address_naming_nobody_says_so(self, ui):
        ui.open("#artist/nobody")
        ui.page.wait_for_selector("#view h1:has-text('That artist is not here')")


class TestTheWaysIn:
    def test_an_artist_name_in_the_list_of_works_opens_their_page(self, ui, rothko):
        """In the list, where a work's facts are columns. Hung, a work is one link, to itself."""
        _artist, _work = rothko
        ui.open("#collection?view=list")
        ui.page.wait_for_selector("table.work-table")

        ui.page.locator("table.work-table a", has_text="Mark Rothko").first.click()
        ui.page.wait_for_selector("#view h1:has-text('Mark Rothko')")

    def test_the_artist_on_a_work_page_opens_their_page(self, ui, rothko):
        _artist, work = rothko
        ui.open(f"#work/{work.id}")
        ui.page.wait_for_selector(f"#view h1:has-text('{work.title}')")

        ui.page.click(".work-room .label-artist a:has-text('Mark Rothko')")
        ui.page.wait_for_selector("#view h1:has-text('Mark Rothko')")


LUCY_BULL = "Q123365005"


def _their_work(ui):
    return ui.page.locator("section[aria-labelledby='their-work']")


def _their_line(ui, title):
    """The line naming `title`, among those of their works nobody has a picture of.

    Chosen by its link's words in full, since a substring would take "No 1" for any
    title that holds it. A title that is not there matches no line, and the
    assertion on it fails.
    """
    return _their_work(ui).locator(".unseen li").filter(has=ui.page.get_by_role("link", name=title, exact=True))


class TestAnUnlinkedArtist:
    """An artist the library holds with no Wikidata item: who they might be, and a click to say which.

    The owner's case: the library's Franz Kline was never matched, so his page
    listed nothing of Wikidata's, while search showed Wikidata's Kline beside him.
    """

    @pytest.fixture
    def unlinked(self, service, registry):
        painter = service.add_artist(name="Mark Rothko", born=1903, died=1970)
        service.add_artwork(title="Untitled (Purple, White, and Red)", artist_id=painter.id)
        registry.people["Mark Rothko"] = [
            RegistryPerson(qid=ItemId("Q900001"), label=RegistryText("Mark Rothko"), born=1850, died=1900),
            RegistryPerson(qid=ItemId(ROTHKO), label=RegistryText("Mark Rothko"), born=1903, died=1970),
        ]
        return painter

    def test_the_candidates_are_named_and_this_is_them_lists_their_work(self, ui, unlinked):
        _page(ui, unlinked)
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] button:text-is('This is them')")

        expect(_their_work(ui).locator("li")).to_have_text(
            [
                # The item is each link's target, not words in the row.
                "Mark Rothko 1903–1970 · on Wikidata · their years agree This is them",
                "Mark Rothko 1850–1900 · on Wikidata This is them",
            ],
            use_inner_text=True,
        )
        targets = _their_work(ui).locator("li a:text-is('on Wikidata')").evaluate_all("(links) => links.map((a) => a.href)")
        assert [target.rsplit("/", 1)[-1] for target in targets] == [ROTHKO, "Q900001"]
        # Said once: where people are offered, their list asks the question and
        # the server's "not matched" note is not said beside it.
        expect(_their_work(ui)).to_contain_text("Is it one of these?", use_inner_text=True)
        expect(_their_work(ui).locator(".passage-said")).to_have_text("")
        expect(ui.view).not_to_contain_text("not matched", use_inner_text=True)
        _their_work(ui).locator("li").first.locator("button").click()
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] .hang")

        expect(_their_work(ui)).to_contain_text("Rothko Chapel", use_inner_text=True)
        expect(_their_work(ui).locator("button:text-is('This is them')")).to_have_count(0)
        expect(ui.page.locator(".identity-now")).to_contain_text("set by you", use_inner_text=True)

    def test_a_candidate_taken_since_the_page_was_drawn_is_refused_and_nothing_is_stored(self, ui, services, service, unlinked):
        """The list is read once; another artist may take the item before the click. The route refuses it, and says why."""
        _page(ui, unlinked)
        ui.page.wait_for_selector("section[aria-labelledby='their-work'] button:text-is('This is them')")
        other = service.add_artist(name="Someone Else")
        services.identity.set_artist_identity(other.id, ROTHKO)

        this_is_them = _their_work(ui).locator("li").first.locator("button")
        this_is_them.click()

        assert "already" in ui.said_beside(this_is_them)
        assert services.artists.get(unlinked.id).artist.wikidata_qid is None

    def test_linking_a_namesake_to_a_taken_item_is_refused_and_stays_on_the_page(self, ui, registry, services, service, unlinked):
        registry.artists[ROTHKO] = replace(registry.artists[ROTHKO], name="Mark Rothko", born=1903, died=1970)
        ui.open(f"#artist/{ROTHKO}")
        ui.page.wait_for_selector("#view .namesake")
        other = service.add_artist(name="Someone Else")
        services.identity.set_artist_identity(other.id, ROTHKO)

        link_them = ui.page.locator("#view button:text-is('Link them to this item')")
        link_them.click()
        assert "already" in ui.said_beside(link_them)

        assert ui.page.evaluate("() => window.location.hash") == f"#artist/{ROTHKO}"
        assert services.artists.get(unlinked.id).artist.wikidata_qid is None

    def test_after_there_is_none_nobody_is_offered(self, ui, services, unlinked):
        services.identity.set_artist_identity(unlinked.id, None)
        _page(ui, unlinked)
        _registry_answered(ui)

        expect(_their_work(ui).locator(".passage-said")).to_contain_text("You said Wikidata has no item", use_inner_text=True)
        expect(_their_work(ui).locator("button:text-is('This is them')")).to_have_count(0)

    def test_their_page_by_qid_offers_to_link_them_and_then_is_theirs(self, ui, registry, unlinked):
        registry.artists[ROTHKO] = replace(registry.artists[ROTHKO], name="Mark Rothko", born=1903, died=1970)
        ui.open(f"#artist/{ROTHKO}")
        ui.page.wait_for_selector("#view .namesake")

        expect(ui.page.locator(".namesake")).to_contain_text(
            "Your collection has Mark Rothko (1903–1970), not linked to Wikidata.", use_inner_text=True
        )
        ui.page.click("#view button:text-is('Link them to this item')")
        ui.page.wait_for_function("(id) => window.location.hash === `#artist/${id}`", arg=unlinked.id)
        # The hash changes before the artist's own page replaces the registry
        # page, which also hangs their work; wait for the new page (no namesake
        # offer) and for its Wikidata answer, not for any hang.
        ui.page.wait_for_function("""() => {
              const section = document.querySelector("section[aria-labelledby='their-work']");
              return !document.querySelector("#view .namesake") && section && section.querySelector(".hang")
                && !section.innerText.includes("Asking Wikidata");
            }""")

        expect(_their_work(ui)).to_contain_text("Rothko Chapel", use_inner_text=True)

    def test_a_linked_artists_namesake_page_offers_no_link(self, ui, registry, rothko):
        """The paired negative: the page by QID of someone the library holds linked forwards, and offers nothing."""
        ui.open(f"#artist/{ROTHKO}")
        ui.page.wait_for_selector("#view h1:has-text('Mark Rothko')")
        _registry_answered(ui)

        expect(ui.page.locator("#view .namesake")).to_have_count(0)


class TestWhenWikidataListsNoWorks:
    """Lucy Bull: Wikidata knows her, and lists no works, holdings or similar painters.

    The page said so and stopped. Ask is how a living painter's work is found.
    """

    @pytest.fixture
    def lucy_bull(self, registry):
        registry.artists[LUCY_BULL] = RegistryArtist(qid=LUCY_BULL, name="Lucy Bull", born=1990)

    def test_her_page_by_qid_offers_ask_filled_in_and_not_started(self, ui, lucy_bull):
        ui.open(f"#artist/{LUCY_BULL}")
        ui.page.wait_for_selector("#view a:text-is('Ask for their work')")

        ui.page.click("#view a:text-is('Ask for their work')")
        ui.page.wait_for_selector("#view textarea#ask-words")

        assert ui.page.evaluate("() => window.location.hash") == "#ask?term=Paintings%20by%20Lucy%20Bull"
        expect(ui.page.locator("#ask-words")).to_have_value("Paintings by Lucy Bull")

    def test_a_held_artist_wikidata_lists_nothing_for_offers_it_too(self, ui, services, service, lucy_bull):
        painter = service.add_artist(name="Lucy Bull", born=1990)
        service.add_artwork(title="The Bottoms", artist_id=painter.id)
        services.identity.set_artist_identity(painter.id, LUCY_BULL)
        _page(ui, painter)

        ui.page.wait_for_selector("section[aria-labelledby='their-work'] a:text-is('Ask for their work')")

    def test_an_artist_wikidata_lists_works_for_is_not_offered_it(self, ui, rothko):
        """The paired negative: Ask is the way on from nothing, not a button on every page."""
        artist, _work = rothko
        _page(ui, artist)
        _registry_answered(ui)

        expect(ui.page.locator("#view a:text-is('Ask for their work')")).to_have_count(0)


def test_an_empty_artist_index_offers_ask(ui):
    """With no artists yet, the index sends the curator where works come from."""
    ui.serve("**/api/artists", {"artists": []})
    ui.open("#artist")
    button = ui.page.locator("#view a:text-is('Ask')")

    button.click()

    ui.page.wait_for_selector("#view h1:text-is('Ask')")

"""The list pages share one toolbar, and a way back is a link.

`design-direction.md` § Component Patterns, "How a page reads" (ruling 1 of
2026-10-27): acts on the left; View, Sort, Narrow and Select on the right; the
count in the page's line of facts; a detail page's way back a breadcrumb link
above the name, never a button. Two list pages that disagree, and a back link drawn
as a button, are what they prevent.

**Read from the pages, not from a list copied here.** Each control is named by
the words on its face ("View: Posters" is View), which is what a reader goes
by and what no screen's markup chose, and the pages are held to each other: a
pair of controls two pages both show stands in one order on both. A copied list
would agree with whichever page it was copied from.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect


@pytest.fixture
def dali(seeded_service):
    artist = next(artist for artist in seeded_service.list_artists() if artist.name == "Salvador Dalí")
    work = next(e.artwork for e in seeded_service.list_artworks().entries if e.artwork.title == "The Persistence of Memory")
    return artist, work


#: Each list page, and what it has painted once its toolbar is whole.
def list_pages(dali):
    artist, _work = dali
    return {
        "Works": ("#collection", ".hang li"),
        "Artists": ("#artist", "ul.artist-posters li"),
        "Search": ("#search?q=persistence", "#view button.select-toggle:visible"),
        "Artist": (f"#artist/{artist.id}", "#view button.select-toggle:visible"),
    }


#: What a control is, from the words on its face.
NAME_OF = """(button) => {
  const words = button.textContent.trim();
  if (words.startsWith('View:')) return 'view';
  if (words.startsWith('Sort:')) return 'sort';
  if (words === 'Narrow') return 'filters';
  if (words === 'Select' || words === 'Stop selecting') return 'select';
  return `act: ${words}`;
}"""


def sides(ui, *, selecting=False):
    """The names of the visible controls on each side of the page's toolbar, in order.

    The acts on what is ticked live in the toolbar's `.selection` bar, hidden until *Select* is
    on: they are read only when `selecting`, so each of a page's two reads is whole (*Hang…* is
    in the second).
    """
    skip = ".toolbar-menu" if selecting else ".selection, .toolbar-menu"
    return ui.page.locator("#view .page-toolbar").evaluate(f"""(bar) => {{
          const name = {NAME_OF};
          const read = (side) => [...side.querySelectorAll('button')]
            .filter((button) => button.offsetParent !== null && !button.closest('{skip}'))
            .map(name);
          return {{
            left: read(bar.querySelector('.page-toolbar-actions')),
            right: read(bar.querySelector('.page-toolbar-controls')),
          }};
        }}""")


def open_list(ui, address, painted):
    ui.open(address)
    expect(ui.page.locator(painted).first).to_be_visible()
    expect(ui.page.locator("#view .page-toolbar")).to_have_count(1)


def test_the_list_pages_hold_their_controls_in_one_order_on_the_right(ui, dali):
    read = {}
    for page, (address, painted) in list_pages(dali).items():
        open_list(ui, address, painted)
        read[page] = sides(ui)

    controls = {"view", "sort", "filters", "select"}
    for page, side in read.items():
        assert not controls & set(side["left"]), f"{page} has a control among its acts: {side}"
        assert all(name in controls for name in side["right"]), f"{page} has an act among its controls: {side}"
        if "select" in side["right"]:
            assert side["right"][-1] == "select", f"{page}'s Select is not last on the right: {side}"

    # The pages agree with each other: no two controls in one order on one page
    # and the other order on another.
    before = {}
    for page, side in read.items():
        for at, first in enumerate(side["right"]):
            for second in side["right"][at + 1 :]:
                before.setdefault((first, second), page)
    clashes = [(pair, page, before[pair[::-1]]) for pair, page in before.items() if pair[::-1] in before]
    assert not clashes, f"two pages order the same controls two ways: {clashes}"
    # Enough to compare: the pages between them show every control, and Select on three.
    assert set().union(*(side["right"] for side in read.values())) == controls
    assert sum("select" in side["right"] for side in read.values()) == 3


def test_every_list_at_the_front_is_named_alike_and_its_controls_are_words(ui, dali):
    """One head for all of them: the name in one size and weight, with the count on its line, and
    how a list is shown in words without a box, so only an act on it looks like a button."""
    themes_and_topics = {"Themes": ("#theme", "#view .page-facts"), "Topics": ("#topics", "#view h1")}
    named = {}
    for page, (address, painted) in (list_pages(dali) | themes_and_topics).items():
        if page == "Artist":  # not a list's name but a person's, on the label of their room
            continue
        ui.open(address)
        expect(ui.page.locator(painted).first).to_be_visible()
        named[page] = ui.page.locator("#view h1").evaluate("""(name) => {
              const { fontSize, fontWeight, fontFamily } = getComputedStyle(name);
              return [fontSize, fontWeight, fontFamily];
            }""")
        boxes = ui.page.locator("#view .page-toolbar-controls button:visible").evaluate_all("""(all) => all
              .filter((one) => getComputedStyle(one).borderTopColor !== 'rgba(0, 0, 0, 0)')
              .map((one) => one.textContent)""")
        assert boxes == [], f"{page} draws a control as a button"
    assert len({tuple(look) for look in named.values()}) == 1, f"the lists' names are set differently: {named}"


#: The lists that have a selection to act on (the Artists index has none).
SELECTING = ("Works", "Search", "Artist")


def test_hang_is_among_every_selection_s_acts_on_the_left_and_select_stays_last(ui, dali):
    """Ruling 6 of 2026-11-19: *Select* is last on the right; what it selects acts on the left.
    *Hang…* is one of those acts (the IA gives it to any selection), so it stands
    on the left of each list, before *Add to theme…*, never among the controls after *Select*.

    Read from the pages in *Select* mode and held to each other: a page that put *Hang…* after
    *Select*, on the right, or in another place among the acts, fails by name."""
    read = {}
    for page, (address, painted) in list_pages(dali).items():
        if page not in SELECTING:
            continue
        open_list(ui, address, painted)
        ui.page.click("#view button.select-toggle")
        expect(ui.page.locator("#view button.select-toggle"), page).to_have_text("Stop selecting", use_inner_text=True)
        expect(ui.page.locator("#view .selection button.selection-hang"), page).to_be_visible()
        read[page] = sides(ui, selecting=True)
        before = ui.page.locator("#view button.selection-hang").evaluate(
            "(hang) => Boolean(hang.compareDocumentPosition(document.querySelector('#view [data-control=select]'))"
            " & Node.DOCUMENT_POSITION_FOLLOWING)"
        )
        assert before, f"{page}'s Hang… does not come before Select"

    assert set(read) == set(SELECTING)
    for page, side in read.items():
        assert "act: Hang…" in side["left"], f"{page}'s Hang… is not among its acts on the left: {side}"
        assert "act: Hang…" not in side["right"], f"{page}'s Hang… is among its controls: {side}"
        assert side["right"][-1] == "select", f"{page}'s Select is not last on the right: {side}"
    # One place among the acts: ahead of Add to theme…, on every page.
    places = {page: side["left"].index("act: Hang…") - side["left"].index("act: Add to theme…") for page, side in read.items()}
    assert set(places.values()) == {-1}, f"the pages place Hang… differently among their acts: {places}"


def test_each_list_page_says_its_count_once_above_its_toolbar(ui, dali):
    """The count in one place: the line of facts under the page's name, before
    its toolbar, and not again in the toolbar or beside the list."""
    for page, (address, painted) in list_pages(dali).items():
        open_list(ui, address, painted)
        facts = ui.page.locator("#view .page-facts")
        expect(facts, page).to_have_count(1)
        expect(facts, page).to_have_text(re.compile(r"^\d"))
        precedes = facts.evaluate(
            "(line) => Boolean(line.compareDocumentPosition(document.querySelector('#view .page-toolbar'))"
            " & Node.DOCUMENT_POSITION_FOLLOWING)"
        )
        assert precedes, f"{page}'s count is not above its toolbar"


@pytest.mark.parametrize(
    "opened",
    ["work from Works", "artist from Artists", "results from Walls"],
)
def test_no_way_back_is_drawn_as_a_button(ui, dali, opened):
    """The "← Works" way back and its kin must not be links in the act's
    bordered shape. Read from what is drawn as well as from the class, since a
    border is what makes a link look like a button."""
    artist, work = dali
    address = {
        "work from Works": f"#work/{work.id}",
        "artist from Artists": f"#artist/{artist.id}",
        "results from Walls": "#search?q=persistence&from=walls",
    }[opened]
    ui.open(address)
    back = ui.page.locator("#view > p:first-child a, #view > .room:first-child > p:first-child a")
    expect(back).to_have_text(re.compile(r"^← "))
    expect(back).to_have_class("back-link")
    expect(back).to_have_css("border-top-width", "0px")
    expect(back).not_to_have_css("text-decoration-line", "underline")
    # A breadcrumb: the page's first thing, above its name.
    expect(
        ui.page.locator("#view > p.breadcrumb:first-child, #view > .room:first-child > p.breadcrumb:first-child")
    ).to_have_count(1)
    above = back.evaluate(
        "(link) => Boolean(link.compareDocumentPosition(document.querySelector('#view h1'))"
        " & Node.DOCUMENT_POSITION_FOLLOWING)"
    )
    assert above, "the way back is not above the page's name"

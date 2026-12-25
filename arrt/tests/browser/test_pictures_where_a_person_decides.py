"""Pictures where a person decides what to hang.

What went wrong, and is pinned here:
- Two works whose master the museum refuses read as text everywhere, in three
  wordings of the server's exception across four screens, with thumbnails
  asked for and refused.
- The search dropdown pictured strangers' works and not the library's own.
- Result pictures sat small inside the state's badge.
- The Work page's picture could not be looked at closely.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

PLACEHOLDER = "No picture"
WINTER = "Q1311"


@pytest.fixture
def ekster(service):
    return service.add_artist(name="Aleksandra Ekster", born=1882, died=1949)


@pytest.fixture
def masterless(service, ekster):
    """A held work whose museum refuses its master: in circulation, with no image."""
    work = service.add_artwork(title="Crak!", artist_id=ekster.id, date_created="1915")
    service.record_facet(artwork_id=work.id, kind="subject", value="winter", derivation="sourced", value_qid=WINTER)
    return work


def placeholder_for(ui, work):
    """The work's placeholder, once drawn: the locator, for the caller to assert its words on."""
    card = ui.page.locator(
        f"#view li:has([href^='#work/{work.id}'], [data-artwork='{work.id}']) :is(.card-image-absent, .no-picture)"
    ).first
    card.wait_for()
    return card


@pytest.mark.parametrize(
    "where",
    ["#collection", "#artist/{artist}", f"#topic/{WINTER}?as=list"],
    ids=["artworks", "artist", "topic"],
)
def test_a_work_with_no_master_reads_the_same_on_every_screen_and_asks_for_nothing(ui, ekster, masterless, where):
    ui.open(where.format(artist=ekster.id))
    expect(placeholder_for(ui, masterless)).to_have_text(PLACEHOLDER, use_inner_text=True)
    ui.page.wait_for_load_state("networkidle")
    assert ui.requests_matching(f"/api/works/{masterless.id}/thumbnail") == []


def test_the_work_page_draws_the_same_placeholder(ui, masterless):
    ui.open(f"#work/{masterless.id}")
    hero = ui.page.locator(".work-room .picture-awaited .card-image-absent")
    hero.wait_for()
    expect(hero).to_have_text(PLACEHOLDER, use_inner_text=True)
    ui.page.wait_for_load_state("networkidle")
    assert ui.requests_matching(f"/api/works/{masterless.id}/thumbnail") == []
    assert ui.requests_matching(f"/api/works/{masterless.id}/wall-preview") == []


def test_the_artists_index_pictures_an_artist_with_no_master_by_the_placeholder(ui, ekster, masterless):
    ui.open("#artist")
    poster = ui.page.locator(f"#view li.card[data-artist='{ekster.id}'] .card-image-absent")
    poster.wait_for()
    expect(poster).to_have_text(PLACEHOLDER, use_inner_text=True)
    ui.page.wait_for_load_state("networkidle")
    assert [url for url in ui.requests_matching("/thumbnail") if masterless.id in url] == []


def test_the_servers_reason_is_shown_only_to_debug(ui, masterless):
    ui.open("#collection")
    ui.page.locator(f"#view [data-artwork='{masterless.id}'] .no-picture").first.wait_for()
    expect(ui.page.locator(f"#view [data-artwork='{masterless.id}'] .no-picture-note")).to_have_count(0)

    ui.page.goto(f"{ui.base_url}/?debug#collection")
    ui.page.locator(f"#view [data-artwork='{masterless.id}'] .no-picture").first.wait_for()
    note = ui.page.locator(f"#view [data-artwork='{masterless.id}'] .no-picture-note")
    expect(note).to_have_count(1)
    expect(note).to_have_text(re.compile(r"\S"), use_inner_text=True)  # any words: the reason is the server's, not this test's


# -- search --------------------------------------------------------------------------------


def type_in_search(ui, words):
    ui.open("#collection")
    ui.page.fill("#search", words)
    ui.page.wait_for_selector("#search-suggestions [role='option']")


def test_a_held_work_in_the_dropdown_carries_its_picture(ui, work_with_an_image):
    work = work_with_an_image(title="Nighthawks at the diner")
    type_in_search(ui, "Nighthawks at")
    option = ui.page.locator("#search-suggestions [role='option']", has_text="Nighthawks at the diner").first
    picture = option.locator("img")
    picture.wait_for()
    expect(picture).to_have_attribute("src", re.compile(re.escape(f"/api/works/{work.id}/thumbnail")))
    # Beside the name, not inside a badge.
    expect(option.locator(".badge img")).to_have_count(0)


def test_a_held_work_with_no_master_in_the_dropdown_asks_for_no_picture(ui, masterless):
    type_in_search(ui, "Crak")
    option = ui.page.locator("#search-suggestions [role='option']", has_text="Crak!").first
    option.wait_for()
    expect(option.locator("img")).to_have_count(0)
    assert ui.requests_matching(f"/api/works/{masterless.id}/thumbnail") == []


def test_a_search_result_leads_with_its_picture_large_enough_to_judge(ui, work_with_an_image):
    work = work_with_an_image(title="Nighthawks at the diner")
    ui.open("#search?q=Nighthawks")
    row = ui.page.locator("#view li.row-pictured", has=ui.page.locator(f"a[href^='#work/{work.id}']")).first
    row.wait_for()
    # First of what is drawn: the row's tick comes before it and is hidden
    # outside Select mode, which takes it out of the layout as well.
    first, size, in_badge = row.evaluate("""(li) => {
          const pic = li.querySelector('.work-pic');
          const shown = [...li.children].find((child) => !child.hidden);
          return [shown === pic, pic.getBoundingClientRect().width, !!pic.closest('.badge')];
        }""")
    assert first
    assert size >= 64
    assert not in_badge


# -- the Work page's picture ----------------------------------------------------------------


def test_the_work_pages_picture_opens_large_and_closes_by_keyboard(ui, work_with_an_image):
    """In the viewer every picture opens in, from the button that says so."""
    work = work_with_an_image(title="Nighthawks")
    ui.open(f"#work/{work.id}")
    button = ui.page.locator(".work-room button:text-is('Look closely')")
    button.wait_for()

    button.focus()
    ui.page.keyboard.press("Enter")
    dialog = ui.page.locator("dialog.looking[open]")
    dialog.wait_for()
    expect(dialog.locator("img")).to_have_attribute("src", re.compile("^" + re.escape(f"/api/works/{work.id}/")))

    ui.page.keyboard.press("Escape")
    ui.page.wait_for_selector("dialog.looking[open]", state="detached")
    expect(button).to_be_focused()

"""Every way of seeing the works shows the work itself, and so does the Work page, larger.

The owner's ruling on tiles (`ia-proposal.md` § Rulings 2026-10-07, ruling 7):
a tile is the work at its own aspect, with no mat. The Work page's picture is
the same work, drawn from the master too, since each wall's Player draws its
own mat. Every work here is a **portrait master**, so a picture in a screen's
16:9 shape cannot be mistaken for the work — the picture the browser actually
decoded is what is measured, not the address it asked for.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect


@pytest.fixture
def composed(work_with_an_image):
    """A held work whose master is portrait."""

    def _composed(title="Nighthawks"):
        # Well over the quality minimum, so its fit draws no badge.
        return work_with_an_image(title, width=3000, height=4000)

    return _composed


def _decoded_shape(locator):
    locator.wait_for()
    locator.evaluate(
        "img => img.complete && img.naturalWidth ? null : new Promise(r => img.addEventListener('load', r, { once: true }))"
    )
    return locator.evaluate("img => [img.naturalWidth, img.naturalHeight]")


@pytest.mark.parametrize("view", ["hung", "years", "colours"])
def test_a_hung_work_is_the_work_at_its_own_aspect(ui, composed, view):
    work = composed()
    ui.open(f"#collection?view={view}")
    width, height = _decoded_shape(ui.page.locator(f".hang li[data-artwork='{work.id}'] .picture img"))
    assert height > width, "the picture is not the portrait work"


def test_the_work_page_shows_the_work_at_its_own_aspect_larger_than_a_tile(ui, composed):
    work = composed()
    ui.open(f"#work/{work.id}")
    width, height = _decoded_shape(ui.page.locator(".work-hero img.work-picture"))
    assert height / width == pytest.approx(4000 / 3000, abs=0.02), "the Work page is not the portrait work"
    assert width > 480, "the Work page draws a tile-sized picture across its column"


def test_no_badge_that_says_nothing_and_a_fit_that_is_news_is_in_the_list(ui, composed, work_with_an_image):
    """Meeting the minimum and the picture's source are said nowhere; a fit that is news is in the list.

    Two works, so the absence is not the badges failing to draw: the small one (below the
    minimum at 400 px) has its fit badge in the same table. Hung, neither is said of a
    work: *Narrow* gathers them by size, and the wall is for looking.
    """
    big = composed("Nighthawks")
    small = work_with_an_image("Automat", width=400, height=300)
    ui.open("#collection?view=list")
    news = ui.page.locator(f"tr[data-artwork='{small.id}'] .badge")
    expect(news, "a fit worth saying went with the ones that say nothing").to_contain_text("below minimum", use_inner_text=True)

    verdict = ui.page.evaluate(f"() => fetch('/api/works/{big.id}').then(r => r.json()).then(d => d.work.fit.verdict)")
    assert verdict == "meets_minimum", "the fixture no longer makes the case this test is about"
    row = ui.page.locator(f"tr[data-artwork='{big.id}']")
    expect(row).to_contain_text("Nighthawks", use_inner_text=True)
    expect(row.locator(".badge")).to_have_count(0)
    for word in ("minimum", "wall render", "master"):
        expect(row, f"the list still says {word!r}").not_to_contain_text(word, use_inner_text=True)

    ui.open("#collection")
    expect(ui.page.locator(f".hang li[data-artwork='{small.id}'] img")).to_be_visible()
    expect(ui.page.locator(".hang .badge")).to_have_count(0)

"""The Work page fits a phone, whatever its tables hold, and every link on it a finger.

A source's URL and a rendition's file path are single unbroken words, and a
table sizes itself to its widest word. On a 375 px screen the owner's held
Rothko made the whole page 333 px wider than the screen (measured 2026-10-01
against a copy of their catalogue), so every line of the page scrolled sideways
rather than one table. The tables now scroll inside their own place.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import an_artist
from pictures import a_pictured_work, serve_pictures
from work_page import an_offer, beyond, serve_a_work

from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass

#: As long as a real museum URL with a title slug in it, and unbroken.
LONG_URL = "https://www.artic.edu/artworks/100472/untitled-purple-white-and-red-" + "x" * 60


def test_a_long_source_url_does_not_widen_the_page(ui, service):
    work = service.add_artwork(title="Untitled (Purple, White, and Red)", date_created="1953")
    service.add_source(
        artwork_id=work.id,
        url=LONG_URL,
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.PUBLIC_DOMAIN,
        is_primary=True,
    )
    ui.page.set_viewport_size({"width": 375, "height": 740})
    ui.open(f"#work/{work.id}")
    ui.page.click(".work-record > summary")
    ui.page.wait_for_selector(f"#view td:has-text('{LONG_URL[:40]}')")

    assert ui.page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0


#: Each link's box as a finger finds it, by its name: a link that wraps has one for each line.
LINKS = """() => [...document.querySelectorAll('header.masthead a, #view a[href]')]
  .filter((link) => link.checkVisibility() && !link.closest('.hang'))
  .map((link) => {
    const box = link.getBoundingClientRect();
    const { left, right, top, bottom } = box;
    return { name: link.textContent.trim(), page: !link.closest('header'), left, right, top, bottom };
  })"""


def test_every_link_in_a_line_of_words_is_a_fingers_height_and_its_own_place(ui_in_a_hand):
    """The artist on the label, the way back, each fact, and a line of them under each other."""
    ui = ui_in_a_hand
    work = a_pictured_work("w1", title="Nighthawks", artist=an_artist(name="Edward Hopper"))
    facets = [
        {"kind": kind, "value": value, "derivation": "inferred", "source_note": None, "value_qid": None}
        for kind, value in [
            ("movement", "Realism"),
            ("era", "1940s"),
            ("subject", "Night"),
            ("subject", "Diner"),
            ("medium", "Oil"),
        ]
    ]
    serve_a_work(ui, work, detail={"facets": facets}, leads_to=beyond(an_offer("Q1", "Automat")))
    serve_pictures(ui, [work])
    ui.open("#work/w1")
    ui.page.wait_for_selector("#view .filed-under a")

    links = ui.page.evaluate(LINKS)
    named = {link["name"] for link in links}
    assert {"Arrt", "← Works", "Edward Hopper", "Realism", "Diner", "What has happened to it"} <= named
    assert [link for link in links if link["bottom"] - link["top"] < 43.5] == []
    # The bar at the window's foot stays there and the page goes under it.
    links = [link for link in links if link["page"]]
    over = [
        (one["name"], other["name"])
        for at, one in enumerate(links)
        for other in links[at + 1 :]
        if min(one["right"], other["right"]) - max(one["left"], other["left"]) > 0
        and min(one["bottom"], other["bottom"]) - max(one["top"], other["top"]) > 4
    ]
    assert over == [], "two links share a place under a finger"

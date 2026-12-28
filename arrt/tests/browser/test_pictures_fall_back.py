"""A copy of a picture that will not load, in a real browser.

The app holds each picture in more than one size, so one that fails is stood in for by one
that does not, wherever a large picture is drawn, and is tried again later. "The picture
could not be loaded" is for when no copy of it loads.
"""

import re

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect
from wall_page import open_walls, report

GONE = "The picture could not be loaded"
#: Past the first time a copy that failed is asked for again.
AGAIN = 6_000


@pytest.fixture
def the_wall(services, a_player_shows):
    wall = services.display.survey_walls()[0].wall
    a_player_shows(wall.id)
    return services.display.get_wall(wall.id)


def a_server_without(ui, copies):
    """The server refuses these copies until told otherwise. Answers the switch."""
    refusing = {"now": True, "asked": 0}

    def answer(route):
        refusing["asked"] += 1
        if refusing["now"]:
            route.fulfill(status=503, body="busy")
        else:
            route.continue_()

    ui.page.route(re.compile(copies), answer)
    return refusing


def drawn(image):
    """The address of the copy on the page, once one has been drawn."""
    expect(image).to_be_visible()
    image.page.wait_for_function("(image) => image.complete && image.naturalWidth > 0", arg=image.element_handle())
    return image.evaluate("(image) => image.currentSrc")


def test_a_work_s_page_shows_the_smaller_copy_and_the_large_one_when_it_comes(ui, shown):
    work = shown("Gas")
    server = a_server_without(ui, r"/thumbnail\?size=large|/image")
    ui.page.clock.install()
    ui.open(f"#work/{work.id}")
    image = ui.page.locator(".work-room > .picture img:not(.picture-under)")
    assert not drawn(image).endswith("size=large")
    expect(ui.page.get_by_text(GONE)).to_have_count(0)
    frame = ui.page.locator(".work-room > .picture").bounding_box()  # one-shot: its picture is drawn

    image.evaluate("""(image) => {
          window.blanks = 0;
          new MutationObserver(() => { if (!image.complete || !image.naturalWidth) window.blanks += 1; })
            .observe(image.parentNode, { childList: true });
        }""")
    server["now"] = False
    ui.page.clock.fast_forward(AGAIN)

    expect(image).to_have_attribute("src", re.compile("thumbnail"))
    ui.page.wait_for_function("(image) => /size=large/.test(image.currentSrc)", arg=image.element_handle())
    drawn(image)
    after = ui.page.locator(".work-room > .picture").bounding_box()  # one-shot: the larger one is drawn
    assert after == frame
    assert ui.page.evaluate("() => window.blanks") == 0, "the picture went away before the larger one was here"


def test_only_when_no_copy_loads_is_it_said_and_it_comes_back(ui, shown):
    work = shown("Gas")
    server = a_server_without(ui, r"/thumbnail|/image")
    ui.page.clock.install()
    ui.open(f"#work/{work.id}")
    expect(ui.page.locator(".work-room > .picture")).to_have_text(GONE)

    server["now"] = False
    ui.page.clock.fast_forward(AGAIN)

    expect(ui.page.get_by_text(GONE)).to_have_count(0)
    drawn(ui.page.locator(".work-room > .picture img:not(.picture-under)"))


def test_one_that_never_comes_is_not_asked_for_for_ever(ui, shown):
    work = shown("Gas")
    server = a_server_without(ui, r"/thumbnail\?size=large|/image")
    ui.page.clock.install()
    ui.open(f"#work/{work.id}")
    drawn(ui.page.locator(".work-room > .picture img:not(.picture-under)"))
    for _ in range(4):
        with_none_owed = server["asked"]
        ui.page.clock.fast_forward(200_000)
        ui.page.evaluate("() => fetch('/api/health').then((answer) => answer.ok)")
    assert server["asked"] == with_none_owed


def test_the_picture_on_a_wall_and_the_one_looked_at_closely_fall_back_too(ui, services, the_wall, shown):
    work = shown("Gas")
    services.display.hang_selection([work.id], wall_id=the_wall.id)
    report(services, the_wall, "showing_art", work)
    a_server_without(ui, r"/thumbnail\?size=large|/image")
    open_walls(ui)
    assert not drawn(ui.page.locator("section.wall .wall-now-picture img").first).endswith("size=large")

    ui.navigate(f"#work/{work.id}")
    ui.page.get_by_role("button", name="Look closely").click()
    looked_at = ui.page.locator("dialog[open] img").first
    assert not re.search("size=large|/image", drawn(looked_at))
    expect(ui.page.get_by_text(GONE)).to_have_count(0)

"""The product's name in the masthead goes home.

`information-architecture.md` § The *arr layout: the home page is Today, and the
name in the masthead is a link to it. A link rather than a button (§ Direction,
navigation is a link), so it opens in a new tab and copies as an address. Pressed
on the home page itself it still arrives there afresh, as every link to the page
showing does.
"""

import sys
from pathlib import Path

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import ux_walk  # tools/ is not a package; the path is inserted above

#: The route table as `app.js` declares it, read from the file, so a screen
#: routed tomorrow is in these tests the day it is routed.
ROUTES = ux_walk.declared_routes(ux_walk.APP_JS.read_text(encoding="utf-8"))

#: The home page: the first listed page in the table, which is where the
#: router decides it.
HOME = next(key for key, route in ROUTES.items() if route.page)

BRAND = ".masthead .brand a"


def address(route):
    """An address that opens `route`: a placeholder id where one is required."""
    return f"#{route.key}/not-a-real-id" if route.detail == "required" else f"#{route.key}"


def test_home_is_today():
    """The test's own premise, so a reordered table fails here by name."""
    assert HOME == "today"


def test_the_name_is_a_link_to_the_home_page(ui, seeded_service):
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")

    brand = ui.page.locator(BRAND)
    expect(brand).to_have_text("Arrt", use_inner_text=True)
    expect(brand).to_have_attribute("href", f"#{HOME}")
    # Still not a heading: each screen's own heading is the page's one h1.
    # (After the brand itself is read, so the bar has been painted.)
    expect(ui.page.locator(".masthead h1")).to_have_count(0)


@pytest.mark.parametrize("route", list(ROUTES.values()), ids=list(ROUTES))
def test_the_name_goes_home_from_every_route(ui, seeded_service, route):
    ui.open(address(route))
    ui.page.wait_for_selector("#view h1")

    ui.page.click(BRAND)

    ui.page.wait_for_function("(home) => window.location.hash === home", arg=f"#{HOME}")
    ui.page.wait_for_function("() => document.title === 'Today - Arrt'")
    ui.page.wait_for_selector("#view h1:text-is('Today')", state="attached")
    # Focus on the view, as for any route change: left on the name, the next
    # Tab would start in the masthead rather than in the page arrived at.
    ui.page.wait_for_function("() => document.activeElement && document.activeElement.id === 'view'")


def test_pressed_on_home_with_something_in_its_address_it_clears_it(ui, seeded_service):
    ui.open(f"#{HOME}?from=walls")
    ui.page.wait_for_selector("#view h1:text-is('Today')", state="attached")

    ui.page.click(BRAND)

    ui.page.wait_for_function("(home) => window.location.hash === home", arg=f"#{HOME}")


def test_a_modified_click_is_left_to_the_browser(ui, seeded_service):
    """Ctrl- or Cmd-click is a new tab: the handler must not take it in place."""
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")

    for modifier in ("ctrlKey", "metaKey", "shiftKey"):
        taken = ui.page.evaluate(
            """([selector, modifier]) => {
                const link = document.querySelector(selector);
                let prevented = null;
                // Registered after the router's handler, so it runs after it: it
                // reads what that handler did, then keeps the browser from
                // following the link, which would open a tab mid-test.
                link.addEventListener('click', (e) => { prevented = e.defaultPrevented; e.preventDefault(); }, { once: true });
                link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, [modifier]: true }));
                return prevented;
            }""",
            [BRAND, modifier],
        )
        assert taken is False, modifier
    assert ui.page.evaluate("() => location.hash") == "#walls"


def test_on_a_phone_the_name_is_still_the_way_home(ui, seeded_service):
    ui.page.set_viewport_size({"width": 390, "height": 844})
    ui.open("#walls")
    ui.page.wait_for_selector("#view h1")

    expect(ui.page.locator(BRAND)).to_be_visible()
    ui.page.click(BRAND)
    ui.page.wait_for_function("(home) => window.location.hash === home", arg=f"#{HOME}")


def test_pressed_on_the_home_page_itself_it_arrives_afresh(ui, seeded_service):
    """The address does not change, so no `hashchange` fires and only the click
    handler's `go` can repaint. A page arrived at afresh reads its works again; one
    left alone would keep showing what was there."""
    ui.open(f"#{HOME}")
    ui.page.wait_for_selector("#view h1:text-is('Today')", state="attached")

    with ui.page.expect_request("**/api/works?sort=newest*"):
        ui.page.click(BRAND)

    assert ui.page.evaluate("() => location.hash") == f"#{HOME}"

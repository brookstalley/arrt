"""The shared component rules: one heading scale, one empty page, a disabled
act that looks disabled, and a hover that leaves a full-card link whole.

`design-direction.md` § Component Patterns names each rule. Five heading treatments and four
empty-page patterns across the screens, and disabled acts drawn as if they
were ready, are what they prevent. These checks run on every page the sidebar reaches, read from the
route table, so a page added later is held to the same rules.
"""

import re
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
from payloads import a_listing

ROUTES = ux_walk.declared_routes(ux_walk.APP_JS.read_text(encoding="utf-8"))
PAGES = {key: route for key, route in ROUTES.items() if route.page}

#: The listed pages that open on their empty state in the suite's library,
#: which holds three works by two artists and nothing else. The others say
#: something else first: Works and Artists list what is held, Ask opens on
#: its intent box, Walls on its wall, Sources on the built-in plugins, Status
#: on its readings. Today is not one either: with no picture held it is a page to
#: arrive at (`test_today.py`). Their empty pages are checked below with the listing
#: stubbed empty, because the suite's server always holds its three works.
EMPTY_WHEN_NOTHING_IS_HELD = {
    "discover",
    "theme",
    "topics",
    "to_review",
    "queue",
    "history",
    "wanted",
    "taste",
    "clients",
    "watches",
    # Empty on this suite's server, which keeps no log ring and starts no background job.
    "logs",
    "tasks",
}


def test_the_empty_pages_named_here_are_listed_pages():
    # A renamed route would otherwise leave its key here, unchecked.
    assert PAGES.keys() >= EMPTY_WHEN_NOTHING_IS_HELD


#: The pages at the front that list, whose name is a `.page-head`, large at the head of what they list.
FRONT_NAMES = {"artist", "ask", "collection", "theme", "topics"}


@pytest.mark.parametrize("key", sorted(PAGES))
def test_every_page_heading_has_the_one_h1_treatment(ui, key):
    """Every page names itself at the same size: Walls included, which once had
    a heading twice the others' as "the product's home".

    A page at the front that lists (`FRONT_NAMES`) has the larger one, the same on each of them.
    """
    ui.open(f"#{key}")
    ui.page.wait_for_selector("#view h1")
    size, expected = ui.page.evaluate(
        """(wanted) => {
          const probe = document.createElement('span');
          probe.style.fontSize = wanted;
          document.body.append(probe);
          const expected = getComputedStyle(probe).fontSize;
          probe.remove();
          return [getComputedStyle(document.querySelector('#view h1')).fontSize, expected];
        }""",
        "clamp(2.6rem, 5vw, 4rem)" if key in FRONT_NAMES else "var(--text-3xl)",
    )
    assert size == expected
    expect(ui.page.locator("#view .page-head h1")).to_have_count(1 if key in FRONT_NAMES else 0)


#: Headings that are deliberately not a section's: a tile's or card's title
#: (the work's name, in the tile's own type), a filter rail's group name (a
#: label in small capitals), and the screen-reader-only headings.
NOT_SECTION_HEADINGS = ".card *, .rail *, .visually-hidden, .search-suggestions *"

#: The sidebar pages whose suite library gives them at least one section.
#: Named, so a page that silently lost its sections fails rather than passing
#: with nothing to check. Ask is not one: it is a single thread under its title.
#: Nor is Players: since ruling 7 of 2026-10-27 it is one table under its title,
#: and its sections are in each row's Edit… dialog.
PAGES_WITH_SECTIONS = {"general", "health", "sources", "walls", "watches"}


def test_the_pages_named_with_sections_are_sidebar_pages():
    assert PAGES.keys() >= PAGES_WITH_SECTIONS


@pytest.mark.parametrize("key", sorted(PAGES))
def test_every_section_heading_has_the_one_h2_treatment(ui, key):
    """A section's heading is the second level everywhere: `--text-xl` in the
    label serif, whichever rank (h2, h3, h4) the document needs there. The
    headings are taken from the page, not from the stylesheet's selectors, so a
    heading nothing styles is caught rather than skipped. A passage's, over pictures,
    is the larger one every `.passage-head` has."""
    ui.open(f"#{key}")
    ui.page.wait_for_selector("#view h1")
    ui.page.wait_for_load_state("networkidle")
    found, expected = ui.page.evaluate(
        """(excluded) => {
          const measured = (size) => {
            const probe = document.createElement('span');
            probe.style.fontSize = size;
            document.body.append(probe);
            const measure = getComputedStyle(probe).fontSize;
            probe.remove();
            return measure;
          };
          const [section, passage] = [measured('var(--text-xl)'), measured('clamp(1.7rem, 3vw, 2.5rem)')];
          const headings = [...document.querySelectorAll('#view :is(h2, h3, h4)')]
            .filter((h) => !h.matches(excluded) && h.offsetParent !== null);
          const wanted = (h) => (h.matches('.passage-head h2') ? passage : section);
          return [headings.map((h) => [h.textContent.trim(), getComputedStyle(h).fontSize, wanted(h)]), section];
        }""",
        NOT_SECTION_HEADINGS,
    )
    if key in PAGES_WITH_SECTIONS:
        assert found, f"{key} drew no section heading to check"
    wrong = [(text, size, wanted) for text, size, wanted in found if size != wanted]
    assert not wrong, f"expected {expected}, or a passage's: {wrong}"


def test_no_rule_is_drawn_above_a_page_s_name(ui, service):
    """A section's rule separates the page's parts; the page's name heads them.
    An artist's page keeps its name inside a section, which drew a rule over it."""
    artist = service.add_artist(name="Charles Demuth", born=1883, died=1935)
    ui.open(f"#artist/{artist.id}")
    ui.page.wait_for_selector("#view h1")
    ruled = ui.page.evaluate("""() => {
          const section = document.querySelector('#view h1').closest('.panel');
          return section ? getComputedStyle(section).borderTopStyle : 'none';
        }""")
    assert ruled == "none"


@pytest.mark.parametrize("key", sorted(PAGES))
def test_an_empty_page_uses_the_one_empty_state(ui, key):
    """An empty page leads with a sentence, not a heading, in the shared shape;
    and a page that is not empty does not show one."""
    ui.open(f"#{key}")
    ui.page.wait_for_selector("#view h1")
    if key in EMPTY_WHEN_NOTHING_IS_HELD:
        lead = ui.page.locator("#view .empty > p.empty-lead")
        lead.first.wait_for()
        expect(lead).to_have_count(1)
        expect(lead).to_have_text(re.compile(r"\S"), use_inner_text=True)
        # The page's name outranks what the page says about itself.
        sizes = ui.page.evaluate(
            "() => ['#view h1', '#view .empty-lead'].map((s) => parseFloat(getComputedStyle(document.querySelector(s)).fontSize))"
        )
        assert sizes[1] < sizes[0]
    else:
        ui.page.wait_for_load_state("networkidle")
        expect(ui.page.locator("#view .empty")).to_have_count(0)
    # The shapes the shared one replaced.
    expect(ui.page.locator("#view .empty :is(h2, h3), #view .panel.empty, #view .stack.empty")).to_have_count(0)


@pytest.mark.parametrize(
    ("key", "listing", "lead"),
    [
        pytest.param("collection", "**/api/works?*", "Nothing here yet.", id="collection"),
        pytest.param("artist", "**/api/artists", "No artists yet.", id="artist"),
    ],
)
def test_the_lists_of_what_is_held_use_the_one_empty_state_when_empty(ui, key, listing, lead):
    ui.serve(listing, a_listing([]) if key == "collection" else {"artists": []})
    ui.open(f"#{key}")
    shown = ui.page.locator("#view .empty > p.empty-lead")
    shown.wait_for()
    expect(shown).to_have_text(lead, use_inner_text=True)


def _probe(ui, markup: str):
    ui.open("#collection")
    ui.page.wait_for_selector("#view h1")
    # Into the body, not the view: the view is repainted when the page's works
    # arrive, which would take a probe placed in it away mid-test.
    ui.page.evaluate("(markup) => document.body.insertAdjacentHTML('beforeend', markup)", markup)


def _look(ui, selector: str) -> dict:
    return ui.page.eval_on_selector(
        selector,
        """(node) => {
          const s = getComputedStyle(node);
          return { background: s.backgroundColor, color: s.color, cursor: s.cursor, shadow: s.boxShadow };
        }""",
    )


@pytest.mark.parametrize("variant", ["action", "action quiet"])
def test_a_disabled_act_does_not_look_ready(ui, variant):
    _probe(
        ui,
        f'<button id="ready" class="{variant}">Go</button><button id="off" class="{variant}" disabled>Go</button>',
    )
    ready, off = _look(ui, "#ready"), _look(ui, "#off")
    assert off["background"] != ready["background"]
    assert off["color"] != ready["color"]
    assert off["cursor"] == "not-allowed"
    ui.page.hover("#off", force=True)
    assert _look(ui, "#off")["shadow"] == "none", "a disabled act answers the pointer as if it would act"


def test_hovering_an_act_leaves_a_full_card_link_covering_the_card(ui):
    """A link drawn as an act may cover its whole card. Hovering it must not
    shrink that cover to the link: a press on the card would then miss.

    A `filter` on hover did exactly that, because a filter makes the element the
    box its absolutely positioned children are placed in.
    """
    _probe(
        ui,
        '<div id="card" style="position: relative; width: 400px; height: 300px">'
        '<a id="act" class="action" href="#collection" style="position: static">Open'
        '<span id="cover" style="position: absolute; inset: 0"></span></a></div>',
    )
    ui.page.hover("#act")
    expect(ui.page.locator("#cover")).to_be_attached()
    card = ui.page.locator("#card").bounding_box()  # one-shot: geometry, measured once the probe is in the page
    cover = ui.page.locator("#cover").bounding_box()  # one-shot: geometry, measured once the probe is in the page
    assert (cover["width"], cover["height"]) == (card["width"], card["height"])

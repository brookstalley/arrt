"""The Work page shows the work inside its mat, as a wall shows it.

The owner's ruling of 2026-10-07: the Work page shows the work as a wall does,
mat and all. The server composes no canvas, so the browser draws the mat by
the rule every Player draws by (`player-contract.md` § Layout), from
`core/mat.js`. The rule's numbers are not copied here: the module is run
against the contract's own vectors, and the page is measured against what
those vectors require of a screen with no known density.
"""

import json
import math

import pytest
from arrt_contract import root

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

from arrt.library.acquisition.mat import MAT_PRESETS, derive
from arrt.persistence.records import MatMethod

VECTORS = json.loads((root() / "vectors" / "mat-geometry.json").read_text(encoding="utf-8"))

#: The colour current on the work, and the older one it superseded.
CURRENT = "#27285b"
OLDER = "#5a3d2b"


def run_layout(ui, vector):
    """One vector's input through the browser's own module."""
    given = vector["input"]
    return ui.page.evaluate(
        """async (given) => {
            const { matLayout } = await import('/static/core/mat.js');
            return matLayout({
              screen: { width: given.screen.width_px, height: given.screen.height_px },
              work: { width: given.work.width_px, height: given.work.height_px },
              mode: given.mat_mode,
              pixelsPerInch: given.pixels_per_inch,
              matWidthInches: given.mat_width_inches,
              bottomWeight: given.bottom_weight,
            });
        }""",
        given,
    )


@pytest.mark.parametrize("vector", VECTORS["vectors"], ids=[v["name"] for v in VECTORS["vectors"]])
def test_the_module_draws_every_contract_vector(ui, seeded_service, vector):
    """Exact, though the contract allows a Player one pixel: this is a port of
    the reference Player's arithmetic, so a pixel off is a porting fault."""
    ui.open("#walls")
    assert run_layout(ui, vector) == vector["expect"]


def test_the_modules_constants_are_the_contracts(ui, seeded_service):
    ui.open("#walls")
    width, weight = ui.page.evaluate(
        "async () => { const m = await import('/static/core/mat.js'); return [m.RELATIVE_MAT_WIDTH, m.BOTTOM_WEIGHT]; }"
    )
    assert width == VECTORS["relative_width"]
    no_density = [v["input"] for v in VECTORS["vectors"] if v["input"]["pixels_per_inch"] is None]
    assert no_density, "the vectors no longer hold a screen of unknown density"
    assert {given["bottom_weight"] for given in no_density} == {weight}


@pytest.fixture
def matted(work_with_an_image, service):
    """A work with a current mat colour that superseded another."""

    def _matted(width, height):
        work = work_with_an_image(f"A work {width} by {height}", width=width, height=height)
        service.record_mat_color(artwork_id=work.id, hex_rgb=OLDER, method=MatMethod.VISION_MODEL)
        service.record_mat_color(artwork_id=work.id, hex_rgb=CURRENT, method=MatMethod.MANUAL)
        return work

    return _matted


def current_listed_second(ui, work):
    """The server lists the newest mat first, so the current one is first; a page
    taking the first row would pass. Reordered, it must find the current one."""

    def reorder(route):
        response = route.fetch()
        body = response.json()
        body["mat_colors"] = sorted(body["mat_colors"], key=lambda mat: mat["is_current"])
        route.fulfill(response=response, json=body)

    ui.page.route(f"**/api/works/{work.id}", reorder)


def open_matted(ui, work):
    ui.open(f"#work/{work.id}")
    ui.page.wait_for_selector(".work-hero .matted[data-layout]")


def measured(ui):
    """The mat's four margins around the picture, and the screen it was laid out for."""
    return ui.page.evaluate("""() => {
            const frame = document.querySelector('.work-hero .matted');
            const mat = frame.querySelector('.mat-surround').getBoundingClientRect();
            const work = frame.querySelector('img.work-picture').getBoundingClientRect();
            return {
              left: work.left - mat.left,
              top: work.top - mat.top,
              right: mat.right - work.right,
              bottom: mat.bottom - work.bottom,
              matWidth: mat.width,
              frameWidth: frame.clientWidth,
              screenHeight: Math.floor(window.innerHeight * 0.75),
              colour: getComputedStyle(frame.querySelector('.mat-surround')).backgroundColor,
            };
        }""")


def rgb(hex_rgb):
    return f"rgb({int(hex_rgb[1:3], 16)}, {int(hex_rgb[3:5], 16)}, {int(hex_rgb[5:7], 16)})"


def test_the_mat_is_the_works_current_colour(ui, matted):
    work = matted(1600, 1200)
    current_listed_second(ui, work)
    open_matted(ui, work)

    assert measured(ui)["colour"] == rgb(CURRENT)


@pytest.mark.parametrize("shape", [(1600, 1200), (1200, 1800), (1500, 1500)], ids=["landscape", "portrait", "square"])
def test_the_mats_margins_are_the_contracts(ui, matted, shape):
    """6% of the screen's shorter side on the sides and top, that times 1.15 at
    the bottom, each rounded half up; within a pixel, for the browser's own
    rounding of a laid-out box."""
    open_matted(ui, matted(*shape))
    seen = measured(ui)

    side = math.floor(0.06 * min(seen["frameWidth"], seen["screenHeight"]) + 0.5)
    bottom = math.floor(side * 1.15 + 0.5)
    for edge in ("left", "top", "right"):
        assert seen[edge] == pytest.approx(side, abs=1), edge
    assert seen["bottom"] == pytest.approx(bottom, abs=1)
    assert bottom > side, "the bottom is not weighted"


def test_the_mat_follows_the_picture_not_the_column(ui, matted):
    """A portrait work in a wide column: the mat hugs the picture, so it is
    narrower than the column, with its margins the same on every side."""
    open_matted(ui, matted(1200, 1800))
    seen = measured(ui)

    assert seen["matWidth"] < seen["frameWidth"] * 0.9
    assert seen["left"] == pytest.approx(seen["right"], abs=1)


def test_a_work_with_no_mat_is_shown_without_one_and_says_so(ui, work_with_an_image):
    work = work_with_an_image("Not yet prepared")
    ui.open(f"#work/{work.id}")
    ui.page.wait_for_selector(".work-hero .matted[data-layout]")

    expect(ui.page.locator(".work-hero .mat-surround")).to_be_hidden()
    expect(ui.page.locator(".work-hero .no-mat")).to_have_text(
        "No mat has been chosen for it yet, so it is shown without one.", use_inner_text=True
    )


def test_a_work_with_a_mat_says_nothing_about_one(ui, matted):
    open_matted(ui, matted(1600, 1200))

    expect(ui.page.locator(".work-hero .mat-surround")).to_be_visible()
    expect(ui.page.locator(".work-hero .no-mat")).to_have_count(0)


def detail_rewritten(ui, work, change):
    """The work's detail as the server sends it, changed by `change` in the browser."""

    def rewrite(route):
        response = route.fetch()
        body = response.json()
        change(body)
        route.fulfill(response=response, json=body)

    ui.page.route(f"**/api/works/{work.id}", rewrite)


def mat_shape(ui):
    return ui.page.evaluate(
        "() => { const box = document.querySelector('.work-hero .mat-surround').getBoundingClientRect();"
        " return [box.width, box.height]; }"
    )


def test_a_master_recorded_on_its_side_is_drawn_the_right_way_up(ui, matted):
    """The catalogue can record a master's size as stored, sideways to the
    picture served: the mat follows the picture's orientation, not the record's."""
    work = matted(1200, 1800)
    detail_rewritten(ui, work, lambda body: body["original"].update(width=1800, height=1200))
    open_matted(ui, work)

    width, height = mat_shape(ui)
    assert height > width, "a portrait work was matted as a landscape"


def test_a_work_with_no_recorded_master_is_matted_at_its_pictures_shape(ui, matted):
    work = matted(1200, 1800)
    detail_rewritten(ui, work, lambda body: body.update(original=None))
    open_matted(ui, work)

    width, height = mat_shape(ui)
    assert height > width
    expect(ui.page.locator(".work-hero .mat-surround")).to_be_visible()


# -- the mat control --------------------------------------------------------


def open_control(ui, work):
    """Open the folded control, as a curator does, once it has read the mat."""
    open_matted(ui, work)
    expect(ui.page.locator(MAT).first).to_be_enabled()
    expect(ui.page.locator(".mat-control"), "the choices start open").to_be_hidden()
    expect(ui.page.locator(MAT).first).to_have_attribute("aria-expanded", "false")
    ui.page.click(MAT)
    ui.page.wait_for_selector(".mat-control .mat-option")


# The mat is a fact that is its own control, in the line of facts under the
# title (ruling 8 of 2026-10-27); its value opens the choices.
MAT = ".work-facts button.mat-trigger"


def expect_mat_fact(ui, words):
    """The mat's fact says `words`, once it has read the mat: its accessible name.

    It returned the name read once, as soon as the control was enabled, and the
    callers compared it; the name is now asserted, retried, as each caller did.
    """
    trigger = ui.page.locator(MAT).first
    expect(trigger).to_be_enabled()
    expect(trigger).to_have_attribute("aria-label", words)


def option(ui, label):
    return ui.page.locator(".mat-control button.mat-option", has_text=label)


def hero_colour(ui):
    return ui.page.evaluate("() => getComputedStyle(document.querySelector('.work-hero .mat-surround')).backgroundColor")


def test_a_preset_is_previewed_on_the_picture_and_recorded_only_when_used(ui, service, matted):
    work = matted(1600, 1200)
    second = MAT_PRESETS[1]
    open_control(ui, work)

    option(ui, second.label).click()

    assert hero_colour(ui) == rgb(second.hex_rgb)
    expect(ui.page.locator(".mat-confirm")).to_be_visible()
    assert service.current_mat_color(work.id).hex_rgb == CURRENT, "a preview recorded the colour"

    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(f".mat-status:has-text('The mat is now {second.label.lower()}.')")

    assert service.current_mat_color(work.id).hex_rgb == second.hex_rgb
    assert hero_colour(ui) == rgb(second.hex_rgb)
    expect(option(ui, f"{second.label} (current)")).to_be_disabled()
    # Kept: the choices fold, and the fact, now naming the new mat, has the keyboard.
    expect(ui.page.locator(".mat-control")).to_be_hidden()
    expect_mat_fact(ui, f"Mat: {second.label}")
    assert ui.page.evaluate("() => document.activeElement.classList.contains('mat-trigger')")


def test_keeping_the_current_mat_puts_the_picture_back(ui, service, matted):
    work = matted(1600, 1200)
    open_control(ui, work)

    option(ui, MAT_PRESETS[0].label).click()
    ui.page.click(".mat-confirm button.mat-keep")

    assert hero_colour(ui) == rgb(CURRENT)
    expect(ui.page.locator(".mat-confirm")).to_be_hidden()
    assert service.current_mat_color(work.id).hex_rgb == CURRENT


def test_a_refused_choice_is_said_beside_the_control(ui, service, matted):
    work = matted(1600, 1200)
    ui.page.route(
        f"**/api/works/{work.id}/mat",
        lambda route: (
            route.fulfill(status=400, json={"error": "That colour is darker than the mat floor."})
            if route.request.method == "POST"
            else route.continue_()
        ),
    )
    open_control(ui, work)

    option(ui, MAT_PRESETS[0].label).click()
    ui.page.click(".mat-confirm button.mat-use")

    failure = ui.page.locator(".mat-confirm button.mat-use + .act-failure")
    failure.wait_for()
    expect(failure).to_contain_text("darker than the mat floor", use_inner_text=True)
    expect(failure).to_contain_text("Nothing was changed.", use_inner_text=True)


def test_the_derivation_is_offered_when_it_would_change_the_mat(ui, matted):
    open_control(ui, matted(1600, 1200))

    expect(option(ui, "From the picture")).to_have_count(1)


def test_the_derivation_is_not_offered_when_it_is_already_the_mat(ui, service, settings, matted):
    work = matted(1600, 1200)
    original = service.get_original(work.id)
    service.record_mat_color(
        artwork_id=work.id,
        hex_rgb=derive(settings.art_root / original.relative_path).hex_rgb,
        method=MatMethod.DERIVED,
    )
    open_control(ui, work)

    expect(option(ui, "From the picture")).to_have_count(0)
    expect_mat_fact(ui, "Mat: From the picture")


def test_from_the_picture_is_recorded_as_derived_when_used(ui, service, settings, matted):
    """The page's own request for the derivation, end to end: a typo in what it
    sends would leave every other test green while the server refused it."""
    work = matted(1600, 1200)
    original = service.get_original(work.id)
    derived = derive(settings.art_root / original.relative_path).hex_rgb
    open_control(ui, work)

    option(ui, "From the picture").click()
    assert hero_colour(ui) == rgb(derived)
    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(".mat-status:has-text('The mat is now from the picture.')")

    current = service.current_mat_color(work.id)
    assert (current.hex_rgb, current.method) == (derived, MatMethod.DERIVED)
    expect_mat_fact(ui, "Mat: From the picture")


def test_a_works_first_mat_takes_away_the_line_saying_it_has_none(ui, service, work_with_an_image):
    work = work_with_an_image("Not yet prepared")
    ui.open(f"#work/{work.id}")
    ui.page.wait_for_selector(".work-hero .no-mat")
    expect_mat_fact(ui, "Mat: None chosen yet")
    ui.page.click(MAT)

    option(ui, MAT_PRESETS[0].label).click()
    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(".mat-status:has-text('The mat is now')")

    expect(ui.page.locator(".work-hero .no-mat")).to_have_count(0)
    expect(ui.page.locator(".work-hero .mat-surround")).to_be_visible()
    assert service.current_mat_color(work.id).hex_rgb == MAT_PRESETS[0].hex_rgb


def test_a_control_that_cannot_read_its_choices_says_so_in_place(ui, matted):
    work = matted(1600, 1200)
    ui.page.route(
        f"**/api/works/{work.id}/mat",
        lambda route: route.fulfill(status=500, json={"error": "boom"}) if route.request.method == "GET" else route.continue_(),
    )
    open_matted(ui, work)
    expect_mat_fact(ui, "Mat: unknown")
    ui.page.click(MAT)

    ui.page.wait_for_selector(".mat-control .note:has-text('could not be read just now')")
    expect(ui.page.locator(".work-facts").first).not_to_contain_text("Reading", use_inner_text=True)
    expect(ui.page.locator("#error"), "the page's banner is another act's").to_be_hidden()


def test_a_mat_set_by_hand_is_named_so(ui, service, work_with_an_image):
    work = work_with_an_image("Hand-matted")
    service.record_mat_color(artwork_id=work.id, hex_rgb="#3a5f7d", method=MatMethod.MANUAL)
    open_matted(ui, work)

    expect_mat_fact(ui, "Mat: Set by hand")


def test_a_method_the_client_does_not_know_is_not_passed_off_as_a_persons(ui, matted):
    work = matted(1600, 1200)

    def unknown(route):
        response = route.fetch()
        body = response.json()
        body["current"]["method"] = "a_method_from_the_future"
        route.fulfill(response=response, json=body)

    ui.page.route(
        f"**/api/works/{work.id}/mat", lambda route: unknown(route) if route.request.method == "GET" else route.continue_()
    )
    open_matted(ui, work)

    expect_mat_fact(ui, "Mat: Chosen another way")


# -- asking the vision model for three --------------------------------------

#: What the stand-in model answers: three colours, the second below the mat
#: floor so the page shows a lifted one, the third's reason carrying markup that
#: must reach the page as text.
OFFERED = [
    {"hex_rgb": "#3b2a22", "reason": "The brown of the counter, warm against the green."},
    {"hex_rgb": "#0a0a0a", "reason": "Near black, as the night outside is."},
    {"hex_rgb": "#2e3a33", "reason": "<b>Green</b> from the diner's walls <img src=x>."},
]


def _stand_in_engine(*answers):
    """The real engine and client over `httpx.MockTransport`: each call gets the next answer, and nothing is sent."""
    import httpx

    from arrt.library.acquisition.mat import MatEngine
    from arrt.library.discovery.openrouter import OpenRouterClient

    remaining = [
        {
            "model": "qwen/qwen3.7-flash",
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"candidates": answer})}}],
            "usage": {"prompt_tokens": 412, "completion_tokens": 240, "cost": 0.00041},
        }
        for answer in answers
    ]

    def handle(request):
        return httpx.Response(200, json=remaining.pop(0))

    client = OpenRouterClient(
        "test-key", model="qwen/qwen3.7-flash", max_output_tokens=2000, client=httpx.Client(transport=httpx.MockTransport(handle))
    )
    return MatEngine(client, image_max_edge=256)


@pytest.fixture
def mat_engine(request):
    """No model, the keyless server, unless a test names what the stand-in answers."""
    answers = getattr(request, "param", None)
    return None if answers is None else _stand_in_engine(*answers)


def answering(*answers):
    return pytest.mark.parametrize("mat_engine", [answers], indirect=True, ids=["a stand-in model"])


ASK = ".mat-control button.mat-ask"


def test_on_a_keyless_server_ask_for_three_is_shown_disabled_with_why(ui, matted):
    from arrt.library.acquisition.preparation import NO_VISION_MODEL

    open_control(ui, matted(1600, 1200))

    ask = ui.page.locator(ASK)
    expect(ask).to_have_text("Ask for three…")
    expect(ask).to_be_disabled()
    expect(ui.page.locator(".mat-control .mat-ask-line")).to_have_text(NO_VISION_MODEL)
    expect(ui.page.locator(".mat-control #mat-ask-cost")).to_have_text("Cost: $")


@answering(OFFERED)
def test_three_offered_colours_join_the_choices_and_preview_on_the_picture(ui, service, matted, discovery_store):
    work = matted(1600, 1200)
    open_control(ui, work)
    ask = ui.page.locator(ASK)
    expect(ask).to_be_enabled()
    expect(ask).to_have_attribute("aria-describedby", "mat-ask-cost mat-ask-line")
    expect(ui.page.locator(".mat-control #mat-ask-cost")).to_have_text("Cost: $")

    ask.click()

    expect(option(ui, "Model's first colour")).to_be_visible()
    expect(option(ui, "Model's second colour")).to_be_visible()
    expect(option(ui, "Model's third colour")).to_be_visible()
    assert ui.page.evaluate("() => document.activeElement.textContent") == "Model's first colour"
    expect(ui.page.locator(".mat-status")).to_have_text(
        "The vision model offered 3 colours. Choose one to see it on the picture."
    )
    assert service.current_mat_color(work.id).hex_rgb == CURRENT, "asking recorded a colour"
    assert [row.cost_status.value for row in discovery_store.list_spend_records()] == ["known"]

    option(ui, "Model's first colour").click()

    assert hero_colour(ui) == rgb("#3b2a22")
    expect(ui.page.locator(".mat-previewing")).to_have_text(
        "Showing the model's first colour on the picture. The brown of the counter, warm against the green."
    )
    assert service.current_mat_color(work.id).hex_rgb == CURRENT, "a preview recorded the colour"


@answering(OFFERED)
def test_an_offered_colour_used_is_recorded_as_the_models_with_its_reason(ui, service, matted):
    work = matted(1600, 1200)
    open_control(ui, work)
    ui.page.click(ASK)

    option(ui, "Model's first colour").click()
    ui.page.click(".mat-confirm button.mat-use")

    ui.page.wait_for_selector(".mat-status:has-text('The mat is now the model')")
    mat = service.current_mat_color(work.id)
    assert (mat.hex_rgb, mat.method, mat.reason, mat.model_id) == (
        "#3b2a22",
        MatMethod.VISION_MODEL,
        OFFERED[0]["reason"],
        "qwen/qwen3.7-flash",
    )
    expect_mat_fact(ui, "Mat: Chosen by the vision model")
    ui.page.click(MAT)
    expect(option(ui, "Model's first colour (current)")).to_be_disabled()
    expect(option(ui, "Model's third colour"), "the offer's other colours stay to choose from").to_be_enabled()


@answering(OFFERED)
def test_a_lifted_colour_says_so_and_the_models_words_are_shown_as_text(ui, matted):
    work = matted(1600, 1200)
    open_control(ui, work)
    ui.page.click(ASK)

    option(ui, "Model's second colour").click()
    expect(ui.page.locator(".mat-previewing")).to_contain_text("The model chose darker; this is the darkest mat the walls show.")
    assert hero_colour(ui) != rgb("#0a0a0a")

    option(ui, "Model's third colour").click()
    previewing = ui.page.locator(".mat-previewing")
    expect(previewing).to_contain_text("<b>Green</b> from the diner's walls <img src=x>.")
    expect(previewing.locator("b, img")).to_have_count(0)


@answering(OFFERED, OFFERED)
def test_ask_for_three_is_reached_and_pressed_from_the_keyboard(ui, matted):
    work = matted(1600, 1200)
    open_control(ui, work)
    ask = ui.page.locator(ASK)

    ask.focus()
    ui.page.keyboard.press("Enter")

    expect(option(ui, "Model's first colour")).to_be_focused()
    expect(ui.page.locator(".mat-control .mat-ask-line")).to_contain_text("Asking again is a new call.")


def test_a_refused_ask_is_said_beside_it(ui, service, matted):
    work = matted(1600, 1200)
    ui.page.route(
        f"**/api/works/{work.id}/mat",
        lambda route: route.fulfill(
            json={
                **route.fetch().json(),
                "candidates_estimate": {"estimated_cost_usd": "0.002", "tier": "$", "basis": "", "available": True, "note": None},
            }
        ),
    )
    ui.page.route(
        f"**/api/works/{work.id}/mat/candidates",
        lambda route: route.fulfill(status=400, json={"error": "The vision model offered no colour that could be used."}),
    )
    open_control(ui, work)

    ui.page.click(ASK)

    failure = ui.page.locator(f"{ASK} + .act-failure")
    failure.wait_for()
    expect(failure).to_contain_text("offered no colour that could be used", use_inner_text=True)
    assert service.current_mat_color(work.id).hex_rgb == CURRENT

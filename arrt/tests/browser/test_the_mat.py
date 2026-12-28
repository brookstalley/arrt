"""A work's page stands in the work's own mat, and the mat is chosen on it.

The whole room is the mat's colour, so a choice is tried on the room, at once, with the
picture in it. `core/mat.js` also holds the rule every Player lays a mat out by
(`player-contract.md` § Layout); its numbers are not copied here, and the module is run
against the contract's own vectors.
"""

import json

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
    ui.page.wait_for_selector(".work-room > .picture img")


def rgb(hex_rgb):
    return f"rgb({int(hex_rgb[1:3], 16)}, {int(hex_rgb[3:5], 16)}, {int(hex_rgb[5:7], 16)})"


def expect_room(ui, hex_rgb):
    """The room stands in `hex_rgb`, and so does the masthead over it. A change eases, so it is waited for."""
    for part in (".work-room", ".masthead"):
        expect(ui.page.locator(part)).to_have_css("background-color", rgb(hex_rgb))


def test_the_room_is_the_works_current_mat(ui, matted):
    work = matted(1600, 1200)
    current_listed_second(ui, work)
    open_matted(ui, work)

    expect_room(ui, CURRENT)


def test_a_work_with_no_mat_has_a_room_all_the_same(ui, work_with_an_image):
    """Its picture stands in the room every work without one has, and the page makes no
    remark about it: a mat is chosen under More, where it says there is none."""
    work = work_with_an_image("Not yet prepared")
    open_matted(ui, work)

    ground = ui.page.evaluate("async () => (await import('/static/core/room.js')).roomFor(null).ground")
    expect_room(ui, ground)
    expect(ui.view).not_to_contain_text("mat", use_inner_text=True)


# -- the mat control --------------------------------------------------------


def open_control(ui, work):
    """Open the choices from More, as a curator does, once the mat has been read."""
    open_matted(ui, work)
    expect(ui.page.locator(".mat-control"), "the choices start open").to_be_hidden()
    choose_a_mat(ui)
    ui.page.wait_for_selector(".mat-control .mat-option")


MORE = ".work-room .action-menu-trigger"


def choose_a_mat(ui):
    ui.page.click(MORE)
    ui.page.click(".toolbar-menu [role='menuitem']:text-is('Change the mat…')")


def expect_mat_now(ui, words):
    """The choices, open, name the mat the work has now."""
    expect(ui.page.locator(".mat-control .mat-now")).to_have_text(f"Its mat now: {words}.")


def option(ui, label):
    return ui.page.locator(".mat-control button.mat-option", has_text=label)


def test_the_choices_open_where_the_picture_can_still_be_seen(ui, matted):
    """Opening them moves the keyboard to the first choice, and the whole picture they are
    tried on is in the window with them."""
    ui.page.set_viewport_size({"width": 1440, "height": 900})
    open_control(ui, matted(1600, 1200))

    expect(ui.page.locator(".mat-control .mat-option:not(:disabled)").first).to_be_focused()
    top, bottom = ui.page.evaluate("""() => [
        document.querySelector('.work-room > .picture').getBoundingClientRect().top,
        document.querySelector('.mat-options').getBoundingClientRect().bottom]""")
    assert top >= 0, "the picture's head is out of the window"
    assert bottom <= 900, "the choices are out of the window"


def test_on_a_phone_the_choices_open_with_the_picture_still_in_sight(ui, service, matted):
    """The colour is tried on the picture. In a phone's one column a label worth reading
    would come between them, and its acts are below the picture, off the top of the window."""
    ui.page.set_viewport_size({"width": 390, "height": 844})
    work = matted(1200, 1600)
    service.set_commentary(work.id, "Read from across the room, and long enough to be a label. " * 4)
    open_control(ui, work)
    expect(option(ui, MAT_PRESETS[0].label)).to_be_visible()

    # Scrolled to once they have been read, so waited for.
    ui.page.wait_for_function("""() => {
        const box = (one) => one.getBoundingClientRect();
        const choices = [...document.querySelectorAll('.mat-option')].map((one) => box(one).bottom);
        return box(document.querySelector('.work-room > .picture')).top >= -1 && Math.max(...choices) < innerHeight;
    }""")


@pytest.mark.parametrize("close", ["Close", "Escape"])
def test_closing_while_a_colour_is_tried_puts_the_room_back(ui, service, matted, close):
    work = matted(1600, 1200)
    open_control(ui, work)
    option(ui, MAT_PRESETS[0].label).click()
    expect_room(ui, MAT_PRESETS[0].hex_rgb)

    if close == "Escape":
        ui.page.keyboard.press("Escape")
    else:
        ui.page.click(".mat-control .mat-close")

    expect(ui.page.locator(".mat-control")).to_be_hidden()
    expect_room(ui, CURRENT)
    expect(ui.page.locator(MORE)).to_be_focused()
    assert service.current_mat_color(work.id).hex_rgb == CURRENT


def test_a_preset_is_previewed_on_the_picture_and_recorded_only_when_used(ui, service, matted):
    work = matted(1600, 1200)
    second = MAT_PRESETS[1]
    open_control(ui, work)

    option(ui, second.label).click()

    expect_room(ui, second.hex_rgb)
    expect(ui.page.locator(".mat-confirm")).to_be_visible()
    assert service.current_mat_color(work.id).hex_rgb == CURRENT, "a preview recorded the colour"

    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(f".mat-status:has-text('The mat is now {second.label.lower()}.')")

    assert service.current_mat_color(work.id).hex_rgb == second.hex_rgb
    expect_room(ui, second.hex_rgb)
    # Kept: the choices fold, and More, which opened them, has the keyboard.
    expect(ui.page.locator(".mat-control")).to_be_hidden()
    expect(ui.page.locator(MORE)).to_be_focused()
    choose_a_mat(ui)
    expect_mat_now(ui, second.label)
    expect(option(ui, f"{second.label} (current)")).to_be_disabled()


def test_keeping_the_current_mat_puts_the_picture_back(ui, service, matted):
    work = matted(1600, 1200)
    open_control(ui, work)

    option(ui, MAT_PRESETS[0].label).click()
    ui.page.click(".mat-confirm button.mat-keep")

    expect_room(ui, CURRENT)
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
    expect_mat_now(ui, "From the picture")


def test_from_the_picture_is_recorded_as_derived_when_used(ui, service, settings, matted):
    """The page's own request for the derivation, end to end: a typo in what it
    sends would leave every other test green while the server refused it."""
    work = matted(1600, 1200)
    original = service.get_original(work.id)
    derived = derive(settings.art_root / original.relative_path).hex_rgb
    open_control(ui, work)

    option(ui, "From the picture").click()
    expect_room(ui, derived)
    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(".mat-status:has-text('The mat is now from the picture.')")

    current = service.current_mat_color(work.id)
    assert (current.hex_rgb, current.method) == (derived, MatMethod.DERIVED)
    choose_a_mat(ui)
    expect_mat_now(ui, "From the picture")


def test_a_works_first_mat_is_chosen_where_it_says_it_has_none(ui, service, work_with_an_image):
    work = work_with_an_image("Not yet prepared")
    open_control(ui, work)
    expect(ui.page.locator(".mat-now")).to_have_text("No mat has been chosen for it yet.")

    option(ui, MAT_PRESETS[0].label).click()
    ui.page.click(".mat-confirm button.mat-use")
    ui.page.wait_for_selector(".mat-status:has-text('The mat is now')")

    expect_room(ui, MAT_PRESETS[0].hex_rgb)
    choose_a_mat(ui)
    expect_mat_now(ui, MAT_PRESETS[0].label)
    assert service.current_mat_color(work.id).hex_rgb == MAT_PRESETS[0].hex_rgb


def test_a_control_that_cannot_read_its_choices_says_so_in_place(ui, matted):
    work = matted(1600, 1200)
    ui.page.route(
        f"**/api/works/{work.id}/mat",
        lambda route: route.fulfill(status=500, json={"error": "boom"}) if route.request.method == "GET" else route.continue_(),
    )
    open_matted(ui, work)
    choose_a_mat(ui)

    ui.page.wait_for_selector(".mat-control .mat-now:has-text('could not be read just now')")
    expect(ui.page.locator(".mat-control")).not_to_contain_text("Reading", use_inner_text=True)
    expect_room(ui, CURRENT)
    expect(ui.page.locator("#error"), "the page's banner is another act's").to_be_hidden()


def test_a_mat_set_by_hand_is_named_so(ui, service, work_with_an_image):
    work = work_with_an_image("Hand-matted")
    service.record_mat_color(artwork_id=work.id, hex_rgb="#3a5f7d", method=MatMethod.MANUAL)
    open_control(ui, work)

    expect_mat_now(ui, "Set by hand")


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
    open_control(ui, work)

    expect_mat_now(ui, "Chosen another way")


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
        "The vision model offered 3 colours. Choose one to see it round the picture."
    )
    assert service.current_mat_color(work.id).hex_rgb == CURRENT, "asking recorded a colour"
    assert [row.cost_status.value for row in discovery_store.list_spend_records()] == ["known"]

    option(ui, "Model's first colour").click()

    expect_room(ui, "#3b2a22")
    expect(ui.page.locator(".mat-previewing")).to_have_text(
        "Showing the model's first colour. The brown of the counter, warm against the green."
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
    choose_a_mat(ui)
    expect_mat_now(ui, "Chosen by the vision model")
    expect(option(ui, "Model's first colour (current)")).to_be_disabled()
    expect(option(ui, "Model's third colour"), "the offer's other colours stay to choose from").to_be_enabled()


@answering(OFFERED)
def test_a_lifted_colour_says_so_and_the_models_words_are_shown_as_text(ui, matted):
    work = matted(1600, 1200)
    open_control(ui, work)
    ui.page.click(ASK)

    option(ui, "Model's second colour").click()
    expect(ui.page.locator(".mat-previewing")).to_contain_text("The model chose darker; this is the darkest mat the walls show.")
    # The colour the server lifted it to, never the one below the floor.
    expect(ui.page.locator(".mat-option[aria-pressed='true']")).to_have_text("Model's second colour")
    lifted = ui.page.locator(".mat-option[aria-pressed='true'] .mat-swatch").get_attribute(
        "style"
    )  # one-shot: the swatch's own colour, read once its option is pressed
    assert "#0a0a0a" not in lifted
    expect_room(ui, lifted.split()[-1].rstrip(";"))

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

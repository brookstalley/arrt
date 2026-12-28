"""What a work is to the person looking at it: how big it is, its life here, and their note.

The page is drawn from answers the test chooses (`work_page.serve_a_work`), but for the
note, whose every promise is about what the server ends up holding: those run against the
real one, and read the note back from it.
"""

from datetime import UTC, datetime

import httpx
import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from pictures import a_pictured_work, serve_pictures
from playwright.sync_api import expect
from work_page import serve_a_work

NOTE = "#work-note"
SAID = ".work-note .note-status"
#: The note from somewhere else, and the choice between it and this one.
OTHER = ".work-note .note-other"


def open_the_page(ui, work, **answers):
    serve_a_work(ui, work, **answers)
    serve_pictures(ui, [work])
    ui.open(f"#work/{work['artwork_id']}")
    ui.page.wait_for_selector(".work-yours")


# -- how big it is ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("units", "size", "words", "visitor"),
    [
        ("metric", (84.1, 152.4), "84.1 × 152.4 cm", "Beside a visitor 1.7 m tall."),
        ("imperial", (84.1, 152.4), "33.1 × 60 in", "Beside a visitor 5 ft 7 in tall."),
        ("metric", (349.3, 776.6), "349.3 × 776.6 cm", "Beside a visitor 1.7 m tall."),
        ("metric", (6, 5), "6 × 5 cm", "Beside a visitor 1.7 m tall."),
    ],
    ids=["a canvas", "a canvas in inches", "a mural", "a miniature"],
)
def test_the_drawing_is_true_to_scale_beside_a_visitor(ui, units, size, words, visitor):
    """The work and the person beside it are measured where they are drawn: 170 cm of
    visitor to so many centimetres of picture, whatever its size, and both inside the wall."""
    height, width = size
    open_the_page(ui, a_pictured_work("w1", height_cm=height, width_cm=width), units=units)

    expect(ui.page.locator(".work-size .size-words")).to_have_text(words)
    expect(ui.page.locator(".work-room .label-facts span").last).to_have_text(words)
    expect(ui.page.locator(".work-size .size-visitor")).to_have_text(visitor)
    drawn = ui.page.evaluate("""() => {
        const box = (at) => {
            const b = document.querySelector(at).getBoundingClientRect();
            return [b.left, b.top, b.right, b.bottom];
        };
        return { wall: box('.size-drawing'), work: box('.size-work'), person: box('.size-person'), floor: box('.size-floor')[1] };
    }""")
    left, top, right, foot = drawn["work"]
    centimetre = (drawn["person"][3] - drawn["person"][1]) / 170
    assert (foot - top) / centimetre == pytest.approx(height, rel=0.03)
    assert (right - left) / centimetre == pytest.approx(width, rel=0.03)
    assert left > drawn["person"][2], "the visitor stands in front of the work"
    assert drawn["wall"][0] <= left < right <= drawn["wall"][2], "the work runs off the wall"
    assert top >= drawn["wall"][1], "the work runs off the top of the wall"
    assert foot <= drawn["floor"], "the work goes through the floor"


@pytest.mark.parametrize(
    ("known", "words"), [({"height_cm": 117.0}, "117 cm high"), ({"width_cm": 40.0}, "40 cm wide")], ids=["height", "width"]
)
def test_a_work_with_one_side_known_is_said_and_not_drawn(ui, known, words):
    open_the_page(ui, a_pictured_work("w1", **known))

    expect(ui.page.locator(".work-size .size-words")).to_have_text(words)
    expect(ui.page.locator(".work-size svg")).to_have_count(0)


def test_a_work_of_unknown_size_has_no_size_part(ui):
    open_the_page(ui, a_pictured_work("w1", dimensions="dimensions unrecorded"))

    expect(ui.page.locator("#how-big")).to_have_count(0)


# -- its life here ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("life", "sentences"),
    [
        ({}, ["Yours since May 2, 2024.", "It has not had its turn on a wall yet."]),
        (
            {"counted_since": "2024-09-14T12:00:00Z"},
            [
                "Yours since May 2, 2024.",
                "It has not had its turn on a wall since September 14, 2024, when Arrt began to count.",
            ],
        ),
        (
            {"times_hung": 1, "last_hung_at": "2024-10-03T12:00:00Z", "walls": [("Hall", 1)]},
            ["Yours since May 2, 2024.", "Hung once on Hall. That was on October 3, 2024."],
        ),
        (
            {
                "times_hung": 6,
                "last_hung_at": "2024-10-03T12:00:00Z",
                "walls": [("Hall", 4), (None, 2)],
                "counted_since": "2024-09-14T12:00:00Z",
            },
            [
                "Yours since May 2, 2024.",
                (
                    "Hung 6 times since September 14, 2024, when Arrt began to count: 4 times on Hall and twice on"
                    " a wall since taken away. The last was on October 3, 2024."
                ),
            ],
        ),
    ],
    ids=["never", "never, that is known", "once", "on two walls, one gone, counted from a day"],
)
def test_its_life_is_said_in_sentences_that_claim_only_what_was_counted(ui, life, sentences):
    walls = [{"wall_id": f"wall-{at}", "name": name, "times": times} for at, (name, times) in enumerate(life.pop("walls", []))]
    open_the_page(ui, a_pictured_work("w1"), life={"added_at": "2024-05-02T12:00:00Z", **life, "walls": walls})

    expect(ui.page.locator(".work-life p")).to_have_text(sentences)


def test_a_life_that_cannot_be_read_says_so_and_holds_up_nothing(ui):
    work = a_pictured_work("w1")
    path = serve_a_work(ui, work)
    ui.serve(f"{path}/life", (500, {"error": "The history could not be read."}))
    serve_pictures(ui, [work])
    ui.open("#work/w1")

    expect(ui.page.locator(".work-life")).to_contain_text("could not be read just now")
    expect(ui.page.locator(NOTE)).to_be_editable()
    expect(ui.page.locator(".state-strip .in-themes")).to_be_visible()


# -- the note -------------------------------------------------------------------------


@pytest.fixture
def held(ui, service):
    """A work of the real library's, its page open, and what the server holds of its note."""

    class Held:
        work = service.add_artwork(title="Nighthawks")

        def note(self):
            return httpx.get(f"{ui.base_url}/api/works/{self.work.id}").json()["note"]

        def open(self):
            ui.open(f"#work/{self.work.id}")
            ui.page.wait_for_selector(NOTE)

    held = Held()
    held.open()
    return held


@pytest.fixture
def failing(services, monkeypatch):
    """The server cannot write a note until the function given back is called.

    Broken in the server and not at the browser's edge: a save sent as a page is left is
    kept alive past it, and nothing in the browser's own machinery can answer that one.
    """

    def unwritable(artwork_id, text, *, replacing):
        raise OSError("the disk is full")

    monkeypatch.setattr(services.catalogue, "set_note", unwritable)
    return monkeypatch.undo


def test_a_note_saves_itself_when_the_typing_stops(ui, held):
    """With the field still held: resting is enough, and it says so when it is so."""
    field = ui.page.locator(NOTE)
    expect(ui.page.locator(SAID)).to_have_text("")
    field.press_sequentially("The light on the counter.")

    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    expect(field).to_be_focused()
    assert held.note() == "The light on the counter."
    # One save for the sentence, not one a letter.
    assert len(ui.requests_matching("/note")) <= 2

    # And it does not go on saying so over words that are not.
    field.press_sequentially(" And")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "The light on the counter. And"


def test_leaving_the_field_saves_at_once(ui, held):
    """Red when only the rest saves: the clock is stopped, so no rest ever ends."""
    ui.page.clock.install(time=datetime(2026, 12, 24, 9, tzinfo=UTC))
    held.open()
    ui.page.clock.pause_at(datetime(2026, 12, 24, 10, tzinfo=UTC))
    ui.page.fill(NOTE, "Ask where it was painted.")
    ui.page.locator(NOTE).blur()

    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "Ask where it was painted."


def test_a_note_cleared_is_no_note(ui, held):
    ui.page.fill(NOTE, "Not this.")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    ui.page.fill(NOTE, "")
    ui.page.locator(NOTE).blur()

    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() is None


def test_a_save_that_fails_loses_no_word_and_is_tried_again(ui, held, failing):
    ui.page.fill(NOTE, "What the server never had.")

    expect(ui.page.locator(SAID)).to_have_text(
        "Not saved yet: the server had a problem. Your words are kept here, and it will try again."
    )
    expect(ui.page.locator(NOTE)).to_have_value("What the server never had.")
    assert held.note() is None

    # By itself, once the server answers: nobody touches the field again.
    failing()
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "What the server never had."


def test_words_the_server_never_had_are_there_after_a_reload_and_then_saved(ui, held, failing):
    ui.page.fill(NOTE, "Kept through a reload.")
    expect(ui.page.locator(SAID)).to_contain_text("Not saved yet")
    held.open()

    expect(ui.page.locator(NOTE)).to_have_value("Kept through a reload.")
    expect(ui.page.locator(SAID)).to_contain_text("Not saved yet")
    assert held.note() is None
    failing()
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "Kept through a reload."


def test_a_note_written_elsewhere_since_is_kept_beside_the_words_that_failed(ui, held, service, failing):
    """Two browsers: opened again, the page has both, and neither replaces the other."""
    ui.page.fill(NOTE, "From this room.")
    expect(ui.page.locator(SAID)).to_contain_text("Not saved yet")
    # By the operation itself, past the broken one this browser's saves meet.
    type(service).set_note(service, held.work.id, "From the other room.")
    held.open()

    both = "From the other room.\n\nFrom this room."
    expect(ui.page.locator(NOTE)).to_have_value(both)
    failing()
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == both


def close_the_page(ui, held, *, once):
    """The tab is closed, and not opened again until the server holds `once`: the last save
    lands with nobody here to be told that it did."""
    ui.page.goto("about:blank")
    wait_for(ui, lambda: held.note() == once)


def wait_for(ui, holds):
    """Until `holds()`, which asks the server, so there is nothing on the page for `expect` to watch."""
    for _ in range(100):
        if holds():
            return
        ui.page.wait_for_timeout(50)  # sleep: paces a poll of the server, which nothing on the page tells of
    raise AssertionError("it never came to hold")


def drafts(ui):
    """What this browser still keeps of any note."""
    return ui.page.evaluate("Object.keys(localStorage).filter((key) => key.startsWith('arrt.note.'))")


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Bought in Lisbon ", "Bought in Lisbon"),
        ("  Bought in Lisbon", "Bought in Lisbon"),
        ("Bought in Lisbon\n", "Bought in Lisbon"),
        ("Bought in Lisbon\n\nby the river\n \n", "Bought in Lisbon\n\nby the river"),
    ],
    ids=["a space after", "a space before", "a new line after", "two paragraphs"],
)
def test_a_note_whose_last_save_landed_unheard_comes_back_once(ui, held, typed, stored):
    """The server keeps a note without the space round it, and the page keeps what was typed:
    the two are one note, never two to be put together."""
    ui.page.locator(NOTE).press_sequentially(typed)
    close_the_page(ui, held, once=stored)
    held.open()

    expect(ui.page.locator(NOTE)).to_have_value(stored)
    # Settled: nothing is left in this browser to be saved over the note later.
    assert drafts(ui) == []
    ui.page.locator(NOTE).focus()
    ui.page.locator(NOTE).blur()
    assert held.note() == stored


def open_on_a_draft(ui, held, text):
    """The page opened on words this browser kept, typed before there was a note."""
    ui.navigate("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.evaluate(
        "([at, text]) => localStorage.setItem(at, JSON.stringify({ text, over: null }))", [f"arrt.note.{held.work.id}", text]
    )
    ui.page.goto("about:blank")
    held.open()


def test_a_draft_in_windows_line_breaks_is_the_note_it_was_kept_as(ui, held, service):
    service.set_note(held.work.id, "Bought in Lisbon\r\nby the river\r\n")
    open_on_a_draft(ui, held, "Bought in Lisbon\r\nby the river\r\n")

    expect(ui.page.locator(NOTE)).to_have_value("Bought in Lisbon\nby the river")
    assert drafts(ui) == []
    assert held.note() == "Bought in Lisbon\nby the river"


@pytest.mark.parametrize("draft", ["Painted in Lisbon ", "bought in Lisbon", "Bought in  Lisbon", "Bought in"])
def test_a_draft_that_says_anything_else_is_kept_beside_the_note(ui, held, service, draft):
    """Only the space at its ends and the spelling of its line breaks make no difference."""
    service.set_note(held.work.id, "Bought in Lisbon")
    open_on_a_draft(ui, held, draft)

    expect(ui.page.locator(NOTE)).to_have_value(f"Bought in Lisbon\n\n{draft}")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == f"Bought in Lisbon\n\n{draft.strip()}"


def test_the_page_trims_a_note_as_the_server_does(ui, held, service):
    """Every character Python calls space, and the one only JavaScript does, round a note and in it."""
    spaces = [chr(code) for code in range(0x10000) if chr(code).isspace()]
    assert len(spaces) > 20
    given = [f"{space}a{space}b{space}" for space in [*spaces, "\ufeff", "\r\n"]]
    stored = []
    for words in given:
        service.set_note(held.work.id, words)
        stored.append(held.note())
    said = ui.page.evaluate('async (given) => given.map((await import("/static/core/note.js")).asStored)', given)
    assert said == stored


def test_a_page_left_earlier_throws_no_later_word_away(ui, held, failing):
    """The first page of a work, long left and with nothing unsaved, is told of the tab closing too."""
    ui.navigate("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.go_back()
    ui.page.locator(NOTE).press_sequentially("Written on the second visit.")
    expect(ui.page.locator(SAID)).to_contain_text("Not saved yet")
    ui.page.goto("about:blank")
    held.open()

    expect(ui.page.locator(NOTE)).to_have_value("Written on the second visit.")
    failing()
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "Written on the second visit."


def test_words_typed_on_while_a_save_was_on_its_way_are_the_same_note(ui, held):
    """Closed before that save is answered: what the server then holds is the beginning of
    this note, so none of it is lost by opening on these words alone."""
    ui.page.route("**/note", lambda route: route.fetch(), times=1)
    ui.page.fill(NOTE, "Bought in Lis")
    ui.page.locator(NOTE).blur()
    wait_for(ui, lambda: held.note() == "Bought in Lis")
    ui.page.locator(NOTE).press_sequentially("bon")
    close_the_page(ui, held, once="Bought in Lis")
    held.open()

    expect(ui.page.locator(NOTE)).to_have_value("Bought in Lisbon")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "Bought in Lisbon"


@pytest.fixture
def two_notes(ui, held, service):
    """This page's words refused, because another screen wrote since they were begun: both are here and nothing is chosen."""
    service.set_note(held.work.id, "From the other room.\nTwo lines of it.")
    ui.page.fill(NOTE, "From this room.")
    expect(ui.page.locator(OTHER)).to_be_visible()
    return held


def test_a_note_changed_on_another_screen_is_not_written_over_and_both_are_in_sight(ui, two_notes):
    expect(ui.page.locator(SAID)).to_have_text("Not saved: this note was changed somewhere else. Yours is as you left it.")
    expect(ui.page.locator(NOTE)).to_have_value("From this room.")
    expect(ui.page.locator(f"{OTHER} blockquote")).to_have_text("From the other room.\nTwo lines of it.", use_inner_text=True)
    assert two_notes.note() == "From the other room.\nTwo lines of it."

    # Neither resting nor leaving the field decides it, and what is written meanwhile stays.
    saves = len(ui.requests_matching("/note"))
    ui.page.locator(NOTE).press_sequentially(" And on.")
    ui.page.locator(NOTE).blur()
    expect(ui.page.locator(OTHER)).to_be_visible()
    expect(ui.page.locator(NOTE)).to_have_value("From this room. And on.")
    assert len(ui.requests_matching("/note")) == saves
    assert two_notes.note() == "From the other room.\nTwo lines of it."


@pytest.mark.parametrize(
    ("choice", "words"),
    [
        ("Keep both", "From the other room.\nTwo lines of it.\n\nFrom this room. And on."),
        ("Keep mine", "From this room. And on."),
        ("Keep the other", "From the other room.\nTwo lines of it."),
    ],
)
def test_the_person_says_which_note_stays(ui, two_notes, choice, words):
    ui.page.locator(NOTE).press_sequentially(" And on.")
    ui.page.locator(OTHER).get_by_role("button", name=choice, exact=True).click()

    expect(ui.page.locator(NOTE)).to_have_value(words)
    expect(ui.page.locator(NOTE)).to_be_focused()
    expect(ui.page.locator(OTHER)).to_have_count(0)
    if choice != "Keep the other":
        expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert two_notes.note() == words
    # And it saves by itself again from there.
    ui.page.locator(NOTE).press_sequentially("!")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert two_notes.note() == f"{words}!"


def test_a_note_cleared_on_another_screen_is_said_to_be(ui, held, service):
    ui.page.fill(NOTE, "Both had this.")
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    service.set_note(held.work.id, "")
    ui.page.locator(NOTE).press_sequentially(" And more.")

    other = ui.page.locator(OTHER)
    expect(other).to_contain_text("It was cleared somewhere else.")
    expect(other.get_by_role("button")).to_have_text(["Keep mine", "Leave it cleared"])
    other.get_by_role("button", name="Keep mine").click()
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert held.note() == "Both had this. And more."


def test_two_notes_undecided_are_both_there_when_the_page_is_opened_again(ui, two_notes):
    two_notes.open()

    both = "From the other room.\nTwo lines of it.\n\nFrom this room."
    expect(ui.page.locator(NOTE)).to_have_value(both)
    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    assert two_notes.note() == both


def test_a_save_whose_answer_was_lost_is_not_taken_for_somebody_else_s(ui, held):
    """It landed, and the page cannot know: what it reads there next is its own words."""

    def lost(route):
        route.fetch()
        route.abort()

    ui.page.route("**/note", lost, times=1)
    ui.page.fill(NOTE, "Landed unheard.")
    expect(ui.page.locator(SAID)).to_contain_text("Not saved yet")
    assert held.note() == "Landed unheard."

    ui.page.locator(NOTE).press_sequentially(" And on.")

    expect(ui.page.locator(SAID)).to_have_text("Saved.")
    expect(ui.page.locator(OTHER)).to_have_count(0)
    assert held.note() == "Landed unheard. And on."


def test_leaving_the_page_mid_sentence_keeps_the_sentence(ui, held):
    """Straight to another screen and back, before the typing has rested."""
    ui.page.fill(NOTE, "Half a thou")
    ui.navigate("#settings")
    ui.page.wait_for_selector("ul.settings-index")
    ui.page.go_back()

    expect(ui.page.locator(NOTE)).to_have_value("Half a thou")


def test_a_note_too_long_says_so_and_is_not_sent_again(ui, held):
    """A refusal for what it says is not a failure to retry; the words stay to be cut."""
    answer = httpx.put(f"{ui.base_url}/api/works/{held.work.id}/note", json={"note": "a" * 4001})
    assert 400 <= answer.status_code < 500
    ui.page.fill(NOTE, "a" * 4001)
    ui.page.locator(NOTE).blur()

    expect(ui.page.locator(SAID)).to_have_text(f"Not saved. {answer.json()['error']} Your words are still here.")
    expect(ui.page.locator(NOTE)).to_have_value("a" * 4001)


def test_the_note_says_who_sees_it(ui, held):
    field = ui.page.locator(NOTE)
    expect(field).to_have_accessible_name("Your note on Nighthawks")
    expect(field).to_have_accessible_description("Only this page shows it. No wall, label or assistant ever does.")
    expect(ui.page.locator("#work-note-help")).to_be_visible()


def test_an_act_that_repaints_the_page_leaves_the_note_alone(ui, held):
    """The same field, not one drawn again with the same words, which would lose the place in it."""
    ui.page.fill(NOTE, "Not yet saved")
    ui.page.evaluate("(at) => { document.querySelector(at).dataset.same = 'yes'; }", NOTE)
    ui.page.click(".work-room .action-menu-trigger")
    ui.page.click(".toolbar-menu [role='menuitem']:text-is('Edit…')")
    ui.page.fill("dialog[open] textarea", "Someone is always awake.")
    ui.page.click("dialog[open] button:text-is('Save')")

    expect(ui.page.locator(".work-commentary .commentary-text")).to_have_text("Someone is always awake.")
    expect(ui.page.locator(NOTE)).to_have_value("Not yet saved")
    expect(ui.page.locator(NOTE)).to_have_attribute("data-same", "yes")

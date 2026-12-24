"""The Work page's *Edit…*: the commentary, the curator's own line on the work's label.

Read back from the service, not from the page: a dialog that repainted from what
it sent would agree with itself whatever the server kept.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

from arrt.library.services.catalogue import MAX_COMMENTARY_CHARS

LINE = "Painted the winter he moved to the coast."
MORE = ".work-room .action-menu-trigger"
EDIT = ".toolbar-menu [role='menuitem']:text-is('Edit…')"


def open_work(ui, work):
    ui.open(f"#work/{work.id}")
    ui.page.wait_for_selector(".state-strip .in-themes")


def open_edit(ui, work):
    open_work(ui, work)
    ui.page.click(MORE)
    ui.page.click(EDIT)
    dialog = ui.page.get_by_role("dialog", name=f"Edit {work.title}")
    expect(dialog).to_be_visible()
    return dialog


def commentary(ui):
    """The household's own line, in the page's account of the work and apart from the museum's."""
    return ui.page.locator(".work-story .work-commentary .commentary-text")


def test_a_commentary_is_written_saved_and_shown_under_the_label(ui, service, work_with_an_image):
    work = work_with_an_image("Automat")
    dialog = open_edit(ui, work)
    field = dialog.get_by_label("Commentary", exact=True)

    expect(dialog).to_contain_text("One sentence, read from across the room.", use_inner_text=True)
    expect(dialog.locator(".commentary-count")).to_have_text(f"0 of {MAX_COMMENTARY_CHARS} characters.")
    field.fill(f"  {LINE}  ")
    expect(dialog.locator(".commentary-count")).to_have_text(f"{len(LINE)} of {MAX_COMMENTARY_CHARS} characters.")
    dialog.get_by_role("button", name=f"Save the commentary on {work.title}").click()

    expect(dialog).to_have_count(0)
    expect(commentary(ui)).to_have_text(LINE)
    assert service.get_artwork(work.id).artwork.commentary == LINE
    # It is what the label beside the picture says, too.
    expect(ui.page.locator(".work-room .label-words")).to_have_text(LINE)
    # Back on More, which opened it, on the repainted page.
    expect(ui.page.locator(MORE)).to_be_focused()


def test_a_commentary_is_revised_and_cleared_from_the_same_field(ui, service, work_with_an_image):
    work = work_with_an_image("Automat")
    service.set_commentary(work.id, LINE)
    dialog = open_edit(ui, work)
    field = dialog.get_by_label("Commentary", exact=True)

    expect(field).to_have_value(LINE)
    field.fill("")
    dialog.get_by_role("button", name=f"Save the commentary on {work.title}").click()

    expect(dialog).to_have_count(0)
    expect(commentary(ui)).to_have_count(0)
    assert service.get_artwork(work.id).artwork.commentary is None


def test_past_the_cap_the_count_says_so_and_the_servers_refusal_is_said_beside_save(ui, service, work_with_an_image):
    work = work_with_an_image("Automat")
    service.set_commentary(work.id, LINE)
    dialog = open_edit(ui, work)

    dialog.get_by_label("Commentary", exact=True).fill("a" * (MAX_COMMENTARY_CHARS + 1))
    expect(dialog.locator(".commentary-count")).to_have_text(
        f"{MAX_COMMENTARY_CHARS + 1} of {MAX_COMMENTARY_CHARS} characters: too long to save."
    )
    dialog.get_by_role("button", name=f"Save the commentary on {work.title}").click()

    failure = dialog.locator(".act-failure")
    failure.wait_for()
    expect(failure).to_contain_text(f"longer than the {MAX_COMMENTARY_CHARS}", use_inner_text=True)
    expect(failure).to_contain_text("Nothing was changed.", use_inner_text=True)
    assert service.get_artwork(work.id).artwork.commentary == LINE


def test_cancel_writes_nothing(ui, service, work_with_an_image):
    work = work_with_an_image("Automat")
    service.set_commentary(work.id, LINE)
    dialog = open_edit(ui, work)

    dialog.get_by_label("Commentary", exact=True).fill("Something else entirely.")
    dialog.get_by_role("button", name="Cancel").click()

    expect(dialog).to_have_count(0)
    assert service.get_artwork(work.id).artwork.commentary == LINE
    expect(commentary(ui)).to_have_text(LINE)


def test_edit_and_its_field_are_reached_by_the_keyboard(ui, work_with_an_image):
    work = work_with_an_image("Automat")
    open_work(ui, work)

    ui.page.get_by_role("button", name=f"More acts on {work.title}").focus()
    ui.page.keyboard.press("Enter")
    expect(ui.page.locator(EDIT)).to_be_focused()
    ui.page.keyboard.press("Enter")
    dialog = ui.page.get_by_role("dialog", name=f"Edit {work.title}")
    expect(dialog).to_be_visible()
    # Cancel first, as every panel starts; then the field, then Save.
    expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
    field = dialog.get_by_label("Commentary", exact=True)
    field.focus()
    expect(field).to_have_attribute("aria-describedby", "work-commentary-help work-commentary-count")
    ui.page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_a_commentary_reaches_the_page_as_text(ui, service, work_with_an_image):
    """The curator's words, set as text: markup in them is shown, never run."""
    work = work_with_an_image("Automat")
    service.set_commentary(work.id, "<b>Bold</b> & <img src=x onerror=alert(1)>")
    open_work(ui, work)

    expect(commentary(ui)).to_have_text("<b>Bold</b> & <img src=x onerror=alert(1)>")
    expect(commentary(ui).locator("b, img")).to_have_count(0)


def test_a_two_line_commentary_keeps_its_break_and_shows_it(ui, service, work_with_an_image):
    """The field is a multi-line box: Enter makes a break, the server keeps it, and the page shows it as a break."""
    work = work_with_an_image("Automat")
    dialog = open_edit(ui, work)
    field = dialog.get_by_label("Commentary", exact=True)

    field.click()
    ui.page.keyboard.type("Painted the winter he moved to the coast.")
    ui.page.keyboard.press("Enter")
    ui.page.keyboard.type("Bought by his sister in 1931.")
    dialog.get_by_role("button", name=f"Save the commentary on {work.title}").click()

    expect(dialog).to_have_count(0)
    assert service.get_artwork(work.id).artwork.commentary == (
        "Painted the winter he moved to the coast.\nBought by his sister in 1931."
    )
    shown = commentary(ui).evaluate("node => node.innerText")
    assert shown == "Painted the winter he moved to the coast.\nBought by his sister in 1931."

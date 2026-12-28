"""Hanging, as a person does it: open a wall's sheet and press a picture, or open a picture's sheet and press a wall.

The two ways everything but a theme's own page hangs something, so the controls and the
sheets are named here alone.
"""

import re

from playwright.sync_api import expect


def hang_button(ui, wall_name):
    """The wall's own act: *Hang something else*, or *Hang something* on a wall with nothing."""
    return ui.page.get_by_role("button", name=re.compile(rf"^Hang something( else)? on {re.escape(wall_name)}$"))


def open_sheet(ui, wall_name):
    """The sheet of what could hang on that wall, opened from the wall."""
    hang_button(ui, wall_name).click()
    sheet = ui.page.locator("dialog.hang-sheet[open]")
    expect(sheet.locator(".confirm-title")).to_have_text(f"Hang on {wall_name}", use_inner_text=True)
    return sheet


def choice(sheet, title):
    """The picture in the sheet that hangs `title`."""
    return sheet.get_by_role("button", name=re.compile(rf"^Hang {re.escape(title)} on "))


def hang(ui, wall_name, title):
    """Hang `title` on the wall: one press in its sheet, which closes."""
    choice(open_sheet(ui, wall_name), title).click()
    expect(ui.page.locator("dialog")).to_have_count(0)


def the_walls(ui):
    """The sheet of walls that *Hang…* on a work or a selection opens."""
    return ui.page.locator("dialog.hang-sheet[open]")


def wall_to_press(ui, wall_name):
    """The wall in that sheet, by its name; pressing it is the whole act."""
    return the_walls(ui).get_by_role("button", name=re.compile(rf"^Hang .* on {re.escape(wall_name)}\.( |$)"))


def hung_words(works, wall_name):
    """What is said once `works` ("2 works", "Automat") hang on the wall: the first sentence, whatever follows it."""
    are = "are" if works.endswith("works") else "is"
    return re.compile(rf"^{re.escape(works)} {are} hung on {re.escape(wall_name)}\.")

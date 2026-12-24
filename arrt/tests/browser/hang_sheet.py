"""*Hang something else* on a wall, as a person does it: open the wall's sheet, press a picture.

The one way every test on Walls hangs something, so the control and the sheet are
named here alone.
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

"""A theme's page as a person meets it: the show, and *Arrange*, where the show is made.

For every test that opens a theme. The show has the works in order and no control on any
of them; *Arrange* has each as a tile with one checkbox, the title and the words in two
fields, and a tray of what can be done with what is chosen.
"""

import json
import re

from page_ui import Ui
from payloads import a_theme, a_theme_detail
from playwright.sync_api import Locator, expect

SHOWN = "#view .show-works .hang li"
TILE = "#view .light-table .table-tile"


def open_show(ui: Ui, theme_id: str) -> None:
    """The show. Its works are drawn with its title, in one paint."""
    ui.open(f"#theme/{theme_id}")
    ui.page.locator("#view h1").wait_for()


def expect_shown(ui: Ui, titles) -> None:
    """The show hangs these works, in this order."""
    expect(ui.page.locator(f"{SHOWN} .hang-title")).to_have_text(list(titles), use_inner_text=True)


def expect_count(ui: Ui, words: str) -> None:
    """The show's facts open with `words`, and run on after them or end."""
    expect(ui.page.locator("#view .theme-facts")).to_have_text(re.compile(rf"^{re.escape(words)}(?: · |$)"), use_inner_text=True)


def open_arrange(ui: Ui, theme_id: str, beginning: str = "order") -> None:
    ui.open(f"#theme/{theme_id}?arrange={beginning}")
    ui.page.locator("#view .tray").wait_for()


def expect_table(ui: Ui, titles) -> None:
    """*Arrange* has these works on its table, in this order, numbered from one."""
    tiles = ui.page.locator(TILE)
    expect(tiles.locator(".table-title")).to_have_text(list(titles), use_inner_text=True)
    expect(tiles.locator(".table-place")).to_have_text([str(at) for at in range(1, len(titles) + 1)], use_inner_text=True)


def tile(ui: Ui, title: str) -> Locator:
    return ui.page.locator(TILE).filter(has=ui.page.locator(f".table-title:text-is({json.dumps(title)})"))


def box(ui: Ui, title: str) -> Locator:
    """The one control on a work's tile: ticked it chooses the work, and its keys move it."""
    return tile(ui, title).locator("input.table-box")


def said(ui: Ui) -> Locator:
    """What *Arrange* announces: where a work now is, or what is now the cover."""
    return ui.page.locator("#view .tray [aria-live='polite'].tray-said")


def remove(ui: Ui, *titles: str) -> None:
    """Choose these works in *Arrange* and take them out of the theme."""
    for title in titles:
        box(ui, title).check()
    ui.page.click("#view .tray button.selection-remove")
    for title in titles:
        expect(box(ui, title)).to_have_count(0)


def done(ui: Ui) -> None:
    """*Done*: from *Arrange* to the show."""
    ui.page.locator("#view .tray").get_by_role("link", name="Done").click()
    ui.page.locator("#view h1.show-title").wait_for()


def write(ui: Ui, *, title: str | None = None, words: str | None = None) -> None:
    """Write over the title or the words in *Arrange*, leave the field, and wait to be told it is kept."""
    for label, value in (("Title", title), ("Words on the wall", words)):
        if value is None:
            continue
        field = ui.page.get_by_label(label, exact=True)
        field.fill(value)
        field.blur()
        expect(ui.page.locator("#view .arrange-saved")).to_have_text("Saved.", use_inner_text=True)


def more_acts(ui: Ui) -> Locator:
    """The *⋯* beside the show's acts."""
    return ui.page.locator("#view .show-acts button.action-menu-trigger")


def choose_act(ui: Ui, words: str) -> None:
    more_acts(ui).click()
    ui.page.locator("#view .show-acts").get_by_role("menuitem", name=words).click()


def hang_control(ui: Ui) -> Locator:
    return ui.page.locator("#view .show-acts").get_by_role("button", name="Hang on…")


def open_walls(ui: Ui) -> Locator:
    """*Hang on…*, where there is a choice of walls or something to take down: the dialog of walls."""
    hang_control(ui).click()
    dialog = ui.page.locator("dialog.panel-dialog[open]")
    dialog.wait_for()
    return dialog


def confirm(ui: Ui, label: str) -> None:
    ui.page.wait_for_selector("dialog.confirm[open]")
    ui.page.click(f"dialog.confirm .confirm-actions button:has-text('{label}')")


def serve_theme(ui: Ui, works: list[dict], **facts) -> str:
    """Answer one theme holding these works (`pictures.a_pictured_work`), and its place in the listing.

    For shapes, colours and numbers no seeded catalogue has. Answers the theme's id.
    """
    theme = a_theme(**({"theme_id": "a-show", "name": "Winter"} | facts))
    detail = {**a_theme_detail(theme=theme), "works": works}
    ui.serve(re.compile(rf"/api/themes/{theme.theme_id}$"), detail)
    placement = {
        "theme": theme.model_dump(mode="json"),
        "hanging_on": [],
        "work_count": len(works),
        "picture_ids": [work["artwork_id"] for work in works[:4]],
    }
    ui.serve(re.compile(r"/api/themes$"), {"themes": [placement]})
    return theme.theme_id


def choice(dialog: Locator, title: str) -> Locator:
    """One work offered in *New theme…* or *Add works…*, whose whole picture is its checkbox's label."""
    return dialog.locator(".choice").filter(has=dialog.page.locator(f".choice-title:text-is({json.dumps(title)})"))

"""A theme is a show: its acts, in a real browser against a real server.

`#theme/<id>` opens as the way in to an exhibition does, and offers three acts on it,
*Walk through*, *Hang on…* and *Arrange*, with the rarer ones behind *⋯* (make it the
default, take it down, delete it). *Arrange* (`?arrange=…`) is where it is made: the
order, by keyboard, by buttons, by number and by dragging; what is in it; its cover; its
title and its words, written in place. How it looks and how it is walked through is
`test_the_theme_page_shows_its_art.py`.

**The reorder tests are a pair and neither is redundant.** One drives the real
server and proves the new order survives a reload; the other hands the client an
answer no catalogue would produce and proves the table shows *that*. A screen
that repainted optimistically and never looked at the answer, or that threw it away and
read the order back, passes the first and fails the second — and the first alone is what
"the reorder works" usually means.
"""

import re

import pytest

# At import time, not in a fixture. A marker deselection still *collects* this
# module, so the default run — which does not install the browser group — has to
# skip here rather than fail on the missing plugin.
pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from payloads import a_catalogue_work, a_theme_detail
from playwright.sync_api import expect
from theme_page import (
    box,
    choose_act,
    confirm,
    done,
    expect_count,
    expect_shown,
    expect_table,
    hang_control,
    more_acts,
    open_arrange,
    open_show,
    open_walls,
    remove,
    said,
    write,
)

#: Titles chosen so curated order and alphabetical order agree at the start —
#: which is what lets a moved row be told from an unmoved one by reading.
POLLOCKS = ("Autumn Rhythm", "Blue Poles", "Convergence")


@pytest.fixture
def winter(services, service):
    """A theme holding three works in a known order, hanging nowhere."""
    theme = services.display.add_theme(name="Winter")
    for position, title in enumerate(POLLOCKS):
        work = service.add_artwork(title=title)
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id, position=position)
    return theme


class TestReordering:
    def test_a_move_takes_effect_and_survives_a_reload(self, ui, winter):
        """The order is the theme's, so it has to be the catalogue's and not the page's.

        The reload is the half that matters: a table that reordered itself and
        told nobody looks identical until the curator comes back to it. The show is
        read too, since its order is what a wall takes.
        """
        open_arrange(ui, winter.id)
        expect_table(ui, POLLOCKS)

        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
        expect(said(ui)).to_have_text("Autumn Rhythm, now second of three.", use_inner_text=True)
        expect_table(ui, ["Blue Poles", "Autumn Rhythm", "Convergence"])

        open_arrange(ui, winter.id)
        expect_table(ui, ["Blue Poles", "Autumn Rhythm", "Convergence"])
        open_show(ui, winter.id)
        expect_shown(ui, ["Blue Poles", "Autumn Rhythm", "Convergence"])

    def test_a_work_added_through_artworks_can_then_be_moved(self, ui, winter, service):
        """The whole round trip through the doors a curator actually uses.

        Every other test here starts from a fixture that hands `add_to_theme` an
        explicit dense position, and an add from a browser posts an artwork and
        nothing else — so the shape those fixtures build is one no browser can
        produce. While an add left the work unplaced, the list this table renders
        and the list the service renumbered were different lists, and a move
        against a theme built this way either did nothing or sent the work the
        wrong way. Adding first is what makes this test able to see that. The add
        is the route Works' *Add to theme…* sends
        (`POST .../works/bulk`).
        """
        number_1 = service.add_artwork(title="Number 1")
        open_arrange(ui, winter.id)
        expect_table(ui, POLLOCKS)
        ui.page.evaluate(
            "([theme, work]) => fetch(`/api/themes/${theme}/works/bulk`, {method: 'POST',"
            " headers: {'Content-Type': 'application/json'}, body: JSON.stringify({artwork_ids: [work]})})",
            [winter.id, number_1.id],
        )
        open_arrange(ui, winter.id)
        expect_table(ui, [*POLLOCKS, "Number 1"])

        box(ui, "Number 1").press("Shift+ArrowLeft")
        expect(said(ui)).to_have_text("Number 1, now third of four.", use_inner_text=True)
        expect_table(ui, ["Autumn Rhythm", "Blue Poles", "Number 1", "Convergence"])

        # And back down, which is the direction that had never worked.
        box(ui, "Number 1").press("Shift+End")
        expect(said(ui)).to_have_text("Number 1, now fourth of four.", use_inner_text=True)
        expect_table(ui, ["Autumn Rhythm", "Blue Poles", "Convergence", "Number 1"])

    def test_the_table_is_painted_from_the_answer_and_not_from_the_move_it_sent(self, ui, winter):
        """`POST .../position` answers with the resulting order precisely so this is possible.

        A move shows at once and settles into what the server says it came to. The stub
        answers with a list no catalogue on this server holds, so three different
        implementations are told apart in one assertion: a client that kept the rows as it
        had moved them would show the three Pollocks reordered, one that threw the answer
        away and read the order back would show them unmoved, and only one that repaints
        from the response shows what is below.

        Which is not a quibble about round trips. The service clamps and
        renumbers a position, so where a work actually lands is its answer to
        give — a screen that predicts it is right until the day it is not, and
        wrong silently.
        """
        open_arrange(ui, winter.id)
        expect_table(ui, POLLOCKS)

        ui.serve(
            "**/api/themes/*/works/*/position",
            a_theme_detail([a_catalogue_work(artwork_id="only-1", title="Only what the answer said")]),
        )
        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")

        expect_table(ui, ["Only what the answer said"])

    def test_the_ends_of_the_order_offer_no_move_that_would_do_nothing(self, ui, winter):
        """A move to where a work already is sends nothing, by the keys or by the buttons."""
        open_arrange(ui, winter.id)
        expect_table(ui, POLLOCKS)

        for title, keys, button in (
            ("Autumn Rhythm", ("Shift+ArrowLeft", "Shift+Home"), "Move Autumn Rhythm earlier"),
            ("Convergence", ("Shift+ArrowRight", "Shift+End"), "Move Convergence later"),
        ):
            for key in keys:
                box(ui, title).press(key)
            box(ui, title).check()
            act = ui.page.get_by_role("button", name=button)
            expect(act).to_have_attribute("aria-disabled", "true")
            act.click(force=True)
            box(ui, title).uncheck()
        ui.page.wait_for_timeout(300)  # sleep: nothing is sent, so only waiting shows it
        assert ui.requests_matching("/position") == []
        expect_table(ui, POLLOCKS)

    def test_the_chosen_work_is_moved_by_buttons_and_by_number(self, ui, winter):
        """The two ways that need neither a drag nor a chord, one of them the way across a long show."""
        open_arrange(ui, winter.id)
        box(ui, "Autumn Rhythm").check()
        chosen = ui.page.get_by_role("group", name="Chosen work")
        expect(chosen).to_contain_text("Autumn Rhythm, first of three", use_inner_text=True)

        chosen.get_by_role("button", name="Move Autumn Rhythm later").click()
        expect(said(ui)).to_have_text("Autumn Rhythm, now second of three.")
        expect_table(ui, ["Blue Poles", "Autumn Rhythm", "Convergence"])

        place = chosen.get_by_label("Move to", exact=True)
        expect(place).to_have_value("2")
        place.fill("3")
        chosen.get_by_role("button", name="Move", exact=True).click()
        expect(said(ui)).to_have_text("Autumn Rhythm, now third of three.")
        expect_table(ui, ["Blue Poles", "Convergence", "Autumn Rhythm"])
        expect(chosen).to_contain_text("Autumn Rhythm, third of three", use_inner_text=True)

        # Past the end is the end, which is where it is.
        place.fill("90")
        place.press("Enter")
        chosen.get_by_role("button", name="Move Autumn Rhythm earlier").click()
        expect(said(ui)).to_have_text("Autumn Rhythm, now second of three.")
        assert len(ui.requests_matching("/position")) == 3

    def test_moves_made_quickly_are_sent_in_turn_and_said_once(self, ui, winter):
        """Two presses before the first is answered: each is a place in the order the one before left."""
        held = []

        def hold(route):
            held.append(route)

        ui.page.route("**/api/themes/*/works/*/position", hold)
        open_arrange(ui, winter.id)

        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
        expect_table(ui, ["Blue Poles", "Convergence", "Autumn Rhythm"])
        ui.page.wait_for_timeout(200)  # sleep: the second is not sent while the first is out, which only waiting shows
        assert [route.request.post_data_json for route in held] == [{"position": 1}]
        expect(said(ui)).to_have_text("")

        with ui.page.expect_request("**/position") as second:
            held[0].continue_()
        assert second.value.post_data_json == {"position": 2}
        expect(said(ui)).to_have_text("")
        held[1].continue_()
        expect(said(ui)).to_have_text("Autumn Rhythm, now third of three.")
        expect_table(ui, ["Blue Poles", "Convergence", "Autumn Rhythm"])


class TestTheMembershipControl:
    def test_it_names_the_theme_the_work_is_leaving_rather_than_saying_remove(self, ui, winter):
        """ "Remove" alone promises the work is gone, and it is not.

        `information-architecture.md` rules the bare word out for a work: there
        is no delete of one, the work stays catalogued and stays in every other
        theme, and a curator who believes removal is destructive hesitates over
        something cheap. Naming the theme is the fix that stays true — borrowing
        "Archive" would say something false about the catalogue instead. It is one act
        on what is chosen, and no picture has a button of its own.
        """
        open_arrange(ui, winter.id)
        expect_table(ui, POLLOCKS)
        expect(ui.page.locator("#view .light-table button")).to_have_count(0)

        box(ui, "Blue Poles").check()
        box(ui, "Convergence").check()

        expect(ui.page.locator("button.selection-remove")).to_have_text("Remove 2 works from Winter", use_inner_text=True)
        # Nothing anywhere on the screen says the bare word.
        expect(ui.page.locator("button:text-is('Remove')")).to_have_count(0)

    def test_removing_a_work_leaves_the_rest_in_order(self, ui, winter):
        """And repaints from the answer, which is the same shape a move gets back."""
        open_arrange(ui, winter.id)

        remove(ui, "Blue Poles")

        expect_table(ui, ["Autumn Rhythm", "Convergence"])

    def test_the_theme_says_how_many_works_it_holds(self, ui, winter):
        """The count `information-architecture.md` makes this screen's secondary content.

        A curator deciding whether a theme is worth hanging wants the size stated. It
        follows a removal: one painted once would be wrong on the second glance rather
        than absent.
        """
        open_show(ui, winter.id)
        expect_count(ui, "3 works")

        ui.page.get_by_role("link", name="Arrange", exact=True).click()
        remove(ui, "Blue Poles")
        done(ui)

        expect_count(ui, "2 works")
        expect_shown(ui, ["Autumn Rhythm", "Convergence"])

    def test_one_work_is_not_one_works(self, ui, winter):
        """The count is read, so it is written the way it is read."""
        open_arrange(ui, winter.id)
        remove(ui, "Blue Poles", "Convergence")
        done(ui)

        expect_count(ui, "1 work")

    def test_everything_taken_out_leaves_a_way_to_begin_again(self, ui, winter):
        open_arrange(ui, winter.id)
        ui.page.get_by_role("button", name="Select all 3 works").click()
        ui.page.click("#view .tray button.selection-remove")

        expect(ui.page.locator("#view .arrange")).to_contain_text("There is nothing in it yet.", use_inner_text=True)
        done(ui)
        expect_count(ui, "Nothing in it yet")
        expect(ui.page.locator("#view .show-acts").get_by_role("link", name="Add works", exact=True)).to_be_visible()


class TestTheActsOnAShow:
    """The show has its own few acts and the rest behind *⋯*, and *Arrange* has the acts on its works."""

    def test_the_show_offers_its_acts_and_no_control_on_a_work(self, ui, winter):
        open_show(ui, winter.id)
        expect_shown(ui, POLLOCKS)

        # No *Walk through*, since nothing here has a picture to walk past.
        expect(ui.page.locator("#view .show-acts :is(a, button)")).to_have_text(["Hang on…", "Arrange", "⋯"], use_inner_text=True)
        expect(ui.page.locator("#view .show-works :is(button, input, select)")).to_have_count(0)

    def test_nothing_is_offered_for_a_work_until_one_is_chosen(self, ui, winter):
        """And with two, nothing that is only for one."""
        open_arrange(ui, winter.id)
        chosen = ui.page.get_by_role("group", name="Chosen work")
        taking_out = ui.page.locator("#view .tray button.selection-remove")
        expect(taking_out).to_be_disabled()
        expect(chosen).to_be_hidden()

        box(ui, "Blue Poles").check()
        expect(chosen).to_be_visible()
        expect(taking_out).to_be_enabled()
        box(ui, "Convergence").check()
        expect(chosen).to_be_hidden()
        expect(taking_out).to_be_enabled()

    @pytest.mark.parametrize(("width", "folded"), [(390, True), (1280, False)])
    def test_on_a_phone_a_selection_s_acts_are_a_press_away_and_leave_the_table_in_sight(self, ui, winter, width, folded):
        ui.page.set_viewport_size({"width": width, "height": 800})
        open_arrange(ui, winter.id)
        box(ui, "Blue Poles").check()
        tray = ui.page.locator("#view .tray")
        taking_out = tray.locator("button.selection-remove")
        more = tray.get_by_role("button", name="More", exact=True)

        expect(tray.get_by_role("button", name="Move Blue Poles later")).to_be_visible()
        expect(tray.get_by_role("link", name="Done")).to_be_visible()
        if folded:
            expect(taking_out).to_be_hidden()
            assert tray.evaluate("(node) => node.offsetHeight < window.innerHeight / 3")
            more.click()
            expect(more).to_have_attribute("aria-expanded", "true")
        else:
            expect(more).to_be_hidden()
        expect(taking_out).to_be_visible()


class TestRenaming:
    def test_the_controls_that_act_on_a_theme_say_which_theme(self, ui, winter, services):
        """Two themes, two identical pages, and one of these acts destroys something.

        `accessibility-spec.md` asks a control to name what it acts on. Somebody moving
        through the controls one at a time hears *Hang on…*, *Arrange* and *More acts*,
        and which theme each is about. Two themes rather than one, because with one every
        naming scheme including no scheme at all announces unambiguously.
        """
        late = services.display.add_theme(name="Late night")
        for theme in (winter, late):
            open_show(ui, theme.id)
            expect(hang_control(ui)).to_have_accessible_description(theme.name)
            # *Add works* is offered on the one with nothing in it.
            named = ["Arrange"] if theme is winter else ["Add works", "Arrange"]
            links = ui.page.locator("#view .show-acts a")
            expect(links).to_have_text(named)
            for at in range(len(named)):
                expect(links.nth(at)).to_have_accessible_description(theme.name)
            expect(more_acts(ui)).to_have_accessible_name(f"More acts on {theme.name}")
            choose_act(ui, "Delete…")
            expect(ui.page.locator("dialog.confirm[open] .confirm-title")).to_have_text(f"Delete {theme.name}?")
            ui.page.keyboard.press("Escape")

    def test_the_accessible_names_follow_the_new_name_too(self, ui, winter):
        """A control announcing a theme by its old name is worse than one naming none."""
        open_arrange(ui, winter.id)
        write(ui, title="Late night")
        done(ui)

        expect(hang_control(ui)).to_have_accessible_description("Late night")
        expect(more_acts(ui)).to_have_accessible_name("More acts on Late night")

    def test_the_heading_and_the_membership_controls_both_follow_the_new_name(self, ui, winter):
        """Two places name the theme, and a rename that moved one is worse than neither.

        A tray still offering "Remove from Winter" under a title reading
        "Late night" leaves a curator working out which of the two to believe.
        """
        open_arrange(ui, winter.id)
        write(ui, title="Late night")

        expect(ui.page.locator("#view h1")).to_have_text("Arrange Late night")
        expect(ui.page.locator("button.selection-remove")).to_have_text("Remove from Late night", use_inner_text=True)
        expect(ui.page).to_have_title(re.compile(r"^Late night"))
        done(ui)
        expect(ui.page.locator("#view h1")).to_have_text("Late night", use_inner_text=True)

    def test_the_field_shows_the_name_the_catalogue_stored_rather_than_the_one_typed(self, ui, winter):
        """The service trims, so the two differ — and the field is where it shows."""
        open_arrange(ui, winter.id)

        write(ui, title="  Late night  ")

        expect(ui.page.get_by_label("Title", exact=True)).to_have_value("Late night")

    def test_a_name_with_nothing_in_it_leaves_the_one_there_was(self, ui, winter, services):
        """And says so. Nothing is sent: there is no name in it to keep."""
        open_arrange(ui, winter.id)
        field = ui.page.get_by_label("Title", exact=True)

        field.fill("   ")
        field.blur()

        expect(ui.page.locator("#view .arrange-saved")).to_have_text("A theme needs a title, so it is still Winter.")
        expect(field).to_have_value("Winter")
        done(ui)
        expect(ui.page.locator("#view h1")).to_have_text("Winter", use_inner_text=True)
        assert services.display.get_theme(winter.id).name == "Winter"

    def test_a_title_is_one_line_and_enter_keeps_it(self, ui, winter, services):
        ui.open("#theme")
        ui.navigate(f"#theme/{winter.id}?arrange=title")
        field = ui.page.get_by_label("Title", exact=True)
        # Opened to name it, so it is where the keyboard is.
        expect(field).to_be_focused()

        field.fill("Late night")
        field.press("Enter")

        expect(ui.page.locator("#view .arrange-saved")).to_have_text("Saved.")
        assert services.display.get_theme(winter.id).name == "Late night"

    def test_a_refused_title_is_said_and_what_was_typed_is_kept(self, ui, winter):
        """In the server's words, and *Done* does not leave with it unsaved."""
        ui.page.route(
            f"**/api/themes/{winter.id}",
            lambda route: (
                route.fulfill(status=409, json={"error": "There is a theme called that."})
                if route.request.method == "POST"
                else route.continue_()
            ),
        )
        open_arrange(ui, winter.id)
        field = ui.page.get_by_label("Title", exact=True)
        field.fill("Late night")
        ui.page.locator("#view .tray").get_by_role("link", name="Done").click()

        assert ui.said_beside(field) == "Couldn't save the title: There is a theme called that. Nothing was changed."
        expect(field).to_have_value("Late night")
        expect(ui.page).to_have_url(re.compile("arrange=order$"))

    @pytest.mark.parametrize("take_back", ["Escape", "Clear"])
    def test_done_leaves_once_a_refused_title_is_taken_back(self, ui, winter, services, take_back):
        """Nothing is unsaved then, whatever became of the last save: by Escape, or by clearing
        the field, which gives back the title there was."""
        services.display.add_theme(name="Late night")
        open_arrange(ui, winter.id)
        field = ui.page.get_by_label("Title", exact=True)
        field.fill("Late night")
        field.press("Enter")
        ui.said_beside(field)

        if take_back == "Escape":
            field.press("Escape")
        else:
            field.fill("")
            field.blur()
        expect(field).to_have_value("Winter")

        done(ui)
        expect(ui.page.locator("#view h1")).to_have_text("Winter", use_inner_text=True)


class TestHanging:
    def test_the_room_is_not_changed_until_the_question_has_been_answered(self, ui, winter, services, a_player_shows):
        """Flow 6's one confirmation, on the screen that had none at all.

        The dialog names the theme *and* the wall, even in a house with one wall:
        a question that reads correctly today only because there is one possible
        target is the last place a mistake could have been caught.

        The wall is given a Player: the question promises
        "Everyone in the house sees" only of a wall a Player shows, and the wall
        with no Player is `test_setting_up_a_wall.py`'s case. The Player has its token
        and has reported: one with no token shows nothing yet, the next test.
        """
        wall = services.display.survey_walls()[0].wall
        a_player_shows(wall.id)
        open_show(ui, winter.id)

        hang_control(ui).click()
        ui.page.wait_for_selector("dialog.confirm[open]")

        expect(ui.page.locator("dialog.confirm .confirm-title").first).to_have_text(
            f"Hang Winter on {wall.name}?", use_inner_text=True
        )
        expect(ui.page.locator("dialog.confirm .confirm-consequence").first).to_contain_text(
            f"Everyone in the house sees {wall.name} change.", use_inner_text=True
        )
        assert services.display.hanging_on(wall.id) is None

    def test_a_wall_whose_player_has_no_token_is_said_to_wait_in_the_servers_words(self, ui, winter, services):
        """Through a theme's *Hang on…*: nothing shows the wall until its Player is set up, so nobody sees it change."""
        wall = services.display.survey_walls()[0].wall
        hall = services.clients.add_client(name="Hall Pi")
        services.clients.assign_wall(wall.id, client_id=hall.id, output="hdmi-a-1")
        words = services.health.observe_walls().waiting[wall.id].words
        open_show(ui, winter.id)

        hang_control(ui).click()
        consequence = ui.page.locator("dialog.confirm[open] .confirm-consequence").first
        expect(consequence).to_contain_text(f"{words}.", use_inner_text=True)
        assert words == f"{wall.name} waits for Hall Pi, which has no token yet"
        expect(consequence).not_to_contain_text("Everyone in the house", use_inner_text=True)
        expect(consequence).not_to_contain_text("No Player shows", use_inner_text=True)

    def test_the_consequence_is_the_builds_own_summary_rather_than_a_guess(self, ui, winter, services):
        """Evaluated with `GET /api/manifest`, which answers without writing.

        The works here hold no images, so the honest answer is that none of them
        would reach the wall — which is exactly what a curator wants to be told
        before pressing the button rather than after. A sentence composed on the
        client could only have said "3 works".
        """
        wall = services.display.survey_walls()[0].wall
        preview = services.display.build_manifest(wall.id, winter.id)

        open_show(ui, winter.id)
        hang_control(ui).click()
        ui.page.wait_for_selector("dialog.confirm[open]")

        # One wall's question, worded as Walls' is (`core/hanging.js`): the title
        # names the wall, and the build's own summary leads the consequence.
        expect(ui.page.locator("dialog.confirm .confirm-consequence").first).to_have_text(
            re.compile("^" + re.escape(preview.summarise())), use_inner_text=True
        )

    def test_declining_leaves_the_wall_alone(self, ui, winter, services):
        """Escape is a no, and a no here means nothing was published."""
        wall = services.display.survey_walls()[0].wall
        open_show(ui, winter.id)

        hang_control(ui).click()
        ui.page.wait_for_selector("dialog.confirm[open]")
        ui.page.keyboard.press("Escape")
        ui.page.wait_for_selector("dialog.confirm", state="detached")

        assert services.display.hanging_on(wall.id) is None
        # Still offered, so declining left the screen able to try again.
        expect(hang_control(ui)).to_be_enabled()

    def test_confirming_hangs_it_and_the_facts_say_where(self, ui, winter, services):
        """The page stays, and its facts say where the theme now hangs, read again
        from the server; the wall the act changed is a link there."""
        wall = services.display.survey_walls()[0].wall
        open_show(ui, winter.id)

        hang_control(ui).click()
        confirm(ui, "Hang")
        ui.page.wait_for_selector(f"#view .theme-facts a:text-is('{wall.name}')")

        assert services.display.hanging_on(wall.id).id == winter.id
        assert ui.page.evaluate("() => window.location.hash") == f"#theme/{winter.id}"

    def test_with_no_wall_to_hang_it_on_it_says_so(self, ui, winter):
        ui.serve(re.compile(r"/api/walls$"), {"walls": []})
        open_show(ui, winter.id)

        dialog = open_walls(ui)

        expect(dialog).to_contain_text("There are no walls, so nothing can be hung.", use_inner_text=True)
        expect(dialog.get_by_role("button", name="Hang", exact=True)).to_have_count(0)


class TestDeleting:
    def test_the_question_says_the_works_survive_and_the_grouping_does_not(self, ui, winter):
        """Which is the fact a curator needs and cannot infer from the word "Delete".

        One who believes they are about to lose three paintings will hesitate
        over something cheap; one who does not know the grouping is gone for good
        will do it without reading.
        """
        open_show(ui, winter.id)

        choose_act(ui, "Delete…")
        ui.page.wait_for_selector("dialog.confirm[open]")

        expect(ui.page.locator("dialog.confirm .confirm-title").first).to_have_text("Delete Winter?", use_inner_text=True)
        expect(ui.page.locator("dialog.confirm .confirm-consequence").first).to_have_text(
            "The 3 works it holds stay in your collection. Only the grouping goes, and it cannot be brought back.",
            use_inner_text=True,
        )

    @pytest.mark.parametrize("leave", ["Cancel", "Escape"])
    def test_declining_leaves_the_theme_where_it_was(self, ui, winter, services, leave):
        open_show(ui, winter.id)

        choose_act(ui, "Delete…")
        ui.page.wait_for_selector("dialog.confirm[open]")
        if leave == "Escape":
            ui.page.keyboard.press("Escape")
        else:
            ui.page.click("dialog.confirm .confirm-actions button:has-text('Cancel')")
        ui.page.wait_for_selector("dialog.confirm", state="detached")

        assert winter.id in [theme.id for theme in services.display.list_themes()]
        expect(ui.page.locator("h1", has_text="Winter")).to_have_count(1)
        expect_shown(ui, POLLOCKS)

    def test_confirming_lands_on_the_index_with_the_theme_gone(self, ui, winter, services):
        """A deleted theme's page is an address naming nothing, so the delete goes to the index."""
        open_show(ui, winter.id)

        choose_act(ui, "Delete…")
        confirm(ui, "Delete")
        ui.page.wait_for_selector("text=No themes yet.")

        expect(ui.page.locator("li.poster")).to_have_count(0)
        assert [theme.name for theme in services.display.list_themes()] == []

    def test_the_themes_that_are_left_are_the_ones_the_index_shows(self, ui, winter, services):
        """The half of landing on the index that can be wrong: which themes are there.

        With one theme, "the index after the delete" and "an index of nothing"
        are the identical empty screen, so the test above passes against an index
        that lost every theme. Two themes is the smallest state that tells them
        apart: the one that survives has to be there, and the one deleted not.
        """
        late = services.display.add_theme(name="Late night")
        open_show(ui, winter.id)

        choose_act(ui, "Delete…")
        confirm(ui, "Delete")
        ui.page.wait_for_selector("#view h1:has-text('Themes')")
        ui.page.wait_for_selector("li.poster")

        expect(ui.page.locator("li.poster h2")).to_have_text(["Late night"], use_inner_text=True)
        expect(ui.page.locator(f"li.poster[data-theme='{late.id}']")).to_have_count(1)
        expect(ui.page.locator("text=No themes yet.")).to_have_count(0)

    def test_a_theme_hanging_in_two_rooms_refuses_and_says_what_to_do_about_it(self, ui, winter, services):
        """The acceptance criterion, met where a curator actually meets it.

        Two walls rather than one, because that is the case a single wall cannot
        tell apart: a message naming only the first room, or a guard counting
        themes rather than assignments, reads as correct against one wall and
        loses a room against two. The sentence is the server's own — nothing on
        this screen predicts the refusal from what it knows about hanging, which
        would be a second copy of the rule and would be wrong about a theme hung
        from another tab a moment ago.
        """
        the_wall = services.display.survey_walls()[0].wall
        study = services.display.add_wall(name="The study")
        services.display.activate_theme(winter.id, wall_id=the_wall.id)
        services.display.activate_theme(winter.id, wall_id=study.id)

        open_show(ui, winter.id)

        choose_act(ui, "Delete…")
        confirm(ui, "Delete")

        assert ui.said_beside(more_acts(ui)) == (
            "Couldn't delete Winter: Theme 'Winter' is hanging on 'The study', 'The wall'. Hang another theme "
            "there first, or take this one down, so that what those walls show next is a choice rather than "
            "whatever was on them before. Nothing was changed."
        )
        # Refused, not partly done: the theme is still there and still hanging in
        # both rooms.
        expect(ui.page.locator("h1", has_text="Winter")).to_have_count(1)
        assert [wall.name for wall in services.display.walls_hanging(winter.id)] == ["The study", "The wall"]


class TestOneThemeHasItsOwnAddress:
    """`#theme/<id>` — the address a theme had no way to be given.

    `information-architecture.md` § Navigation Structure requires that every
    screen and every consequential state be addressable, and one theme is one:
    it is what a wall's theme control is about, what a curator bookmarks, and
    what an agent has to be able to link to. The built screen was a themes
    *index* and offered no such address, which the rule had no enforcement to
    catch.

    **Two themes in every test here, not one.** With a single theme, "opened the
    theme I asked for" and "opened the only theme there is" produce the same
    page, and the first is what these are about.
    """

    @pytest.fixture
    def two_themes(self, ui, winter, services):
        """Winter, holding three works, beside a theme that must not appear."""
        services.display.add_theme(name="Late night")
        return winter

    def test_an_addressed_theme_shows_that_theme_and_no_other(self, ui, two_themes):
        open_show(ui, two_themes.id)

        expect(ui.page.locator("h1", has_text="Winter")).to_have_count(1)
        expect_shown(ui, POLLOCKS)
        expect(ui.page.locator("text=Late night")).to_have_count(0)

    def test_the_index_still_shows_every_theme(self, ui, two_themes):
        """The paired negative: an addressable detail must not cost the index.

        Creating a theme and managing the set of them have no other home — the
        rail in Collection is a filter over the grid — so the index surviving is
        the whole reason the id is optional rather than required.
        """
        ui.open("#theme")

        expect(ui.page.locator("li.poster h2")).to_have_text(["Late night", "Winter"], use_inner_text=True)
        expect(ui.page.get_by_role("button", name="New theme…")).to_have_count(1)

    def test_every_act_is_offered_from_the_addressed_view(self, ui, two_themes):
        """Every act on a theme is on its own page, which is the only place they are.

        Asserted as the controls rather than by performing each: the acts
        themselves are exercised in the classes above, and what a route into
        the page can lose is a control, not a behaviour.
        """
        open_show(ui, two_themes.id)

        expect(hang_control(ui)).to_be_visible()
        more_acts(ui).click()
        expect(ui.page.locator("#view .show-acts [role='menuitem']")).to_have_text(["Make this the default", "Delete…"])
        ui.page.keyboard.press("Escape")
        ui.page.locator("#view .show-acts").get_by_role("link", name="Arrange").click()
        # Moving, adding, taking out, naming and describing.
        box(ui, "Autumn Rhythm").check()
        expect(ui.page.get_by_role("link", name="Add works", exact=True)).to_be_visible()
        expect(ui.page.locator("#view .tray button.selection-remove")).to_be_visible()
        expect(ui.page.get_by_label("Title", exact=True)).to_have_value("Winter")
        expect(ui.page.get_by_label("Words on the wall", exact=True)).to_have_value("")

    def test_arranging_has_an_address_and_done_and_back_both_leave_it(self, ui, two_themes):
        """A mode of the page and a consequential state, so the address has it."""
        open_show(ui, two_themes.id)
        ui.page.locator("#view .show-acts").get_by_role("link", name="Arrange").click()
        expect_table(ui, POLLOCKS)
        expect(ui.page).to_have_url(re.compile(re.escape(f"#theme/{two_themes.id}?arrange=order") + "$"))

        done(ui)
        expect(ui.page).to_have_url(re.compile(re.escape(f"#theme/{two_themes.id}") + "$"))
        # On the control that opens it again, not at the top of the page.
        expect(ui.page.locator("#view .show-acts").get_by_role("link", name="Arrange")).to_be_focused()

        ui.page.go_back()
        expect_table(ui, POLLOCKS)
        ui.page.go_back()
        expect_shown(ui, POLLOCKS)

    def test_reordering_works_from_the_addressed_view(self, ui, two_themes):
        """One act driven end to end, because "the control is there" is not "it works".

        Reorder is the one chosen: it is the act the IA gives this screen alone,
        it repaints from the server's answer rather than from the move it sent,
        and it is the one whose subject is the theme rather than a work.
        """
        open_arrange(ui, two_themes.id)

        box(ui, "Autumn Rhythm").press("Shift+ArrowRight")
        done(ui)

        expect_shown(ui, ["Blue Poles", "Autumn Rhythm", "Convergence"])

    def test_deleting_the_addressed_theme_lands_on_the_index(self, ui, two_themes):
        """The screen cannot stay pointed at what it just destroyed.

        So this path navigates, and it navigates to the list where the survivors
        are rather than leaving a curator on an address that now resolves to
        nothing.
        """
        open_show(ui, two_themes.id)

        choose_act(ui, "Delete…")
        confirm(ui, "Delete")
        ui.page.wait_for_selector("li.poster h2:has-text('Late night')")

        expect(ui.page.locator("h1", has_text="Themes")).to_have_count(1)
        expect(ui.page.locator("text=Winter")).to_have_count(0)

    def test_an_address_whose_theme_is_gone_says_so_rather_than_going_home(self, ui, two_themes):
        """A bookmark outlives the theme it names, and that is an ordinary state.

        Falling back to the product's home would put the curator somewhere with
        no account of why — which is the failure the path fallback was added to
        stop for `/discover`, arriving here by a different route.
        """
        ui.open("#theme/theme-that-never-existed")
        ui.page.wait_for_selector("h1:has-text('That theme is not here')")

        expect(ui.view).to_contain_text("most likely deleted", use_inner_text=True)
        ui.page.click("#view .not-found a:text-is('Themes')")
        ui.page.wait_for_selector("li.poster h2:has-text('Winter')")

    def test_a_selection_hanging_on_a_wall_is_not_a_theme_anybody_can_open(self, ui, two_themes, work_with_an_image, services):
        """It is kept as a hidden theme (`display.hang_selection`), and its address is nobody's to make a show of."""
        wall = services.display.survey_walls()[0].wall
        services.display.hang_selection([work_with_an_image("Number 1").id], wall_id=wall.id)
        selection = services.display.hanging_on(wall.id)
        assert selection.hidden
        ui.open(f"#theme/{selection.id}")

        ui.page.wait_for_selector("h1:has-text('That theme is not here')")
        ui.open("#theme")
        expect(ui.page.locator("li.poster h2")).to_have_text(["Late night", "Winter"], use_inner_text=True)

    def test_the_address_survives_a_reload(self, ui, two_themes):
        """Bookmarkable is the requirement, and it is not the same as reachable.

        A screen that only ever arrives through a click can be produced by state
        the address does not carry, which is exactly the shape the navigation
        rule forbids.
        """
        open_show(ui, two_themes.id)

        ui.page.reload()

        expect(ui.page.locator("h1", has_text="Winter")).to_have_count(1)
        expect_shown(ui, POLLOCKS)


class TestTheDefaultTheme:
    """The theme new works join: said in words, and movable from any other theme's page.

    Said on the default's poster in the index and on its own page; the act that moves it
    is behind each other theme's *⋯*.
    """

    JOINS = "Works you keep join it"

    @pytest.fixture
    def all_works(self, services, winter):
        theme = services.display.add_theme(name="All works")
        services.display.make_default(theme.id)
        return theme

    @staticmethod
    def _entry(ui, theme):
        return ui.page.locator(f"#view [data-theme='{theme.id}']")

    def test_the_default_says_so_in_words_and_the_others_offer_to_become_it(self, ui, all_works, winter):
        ui.open("#theme")
        expect(self._entry(ui, all_works)).to_contain_text(self.JOINS, use_inner_text=True)
        expect(self._entry(ui, winter)).not_to_contain_text(self.JOINS, use_inner_text=True)

        # The default's own page says so too, and offers no act to become what it is.
        open_show(ui, all_works.id)
        expect(ui.page.locator("#view .theme-facts")).to_contain_text(self.JOINS, use_inner_text=True)
        more_acts(ui).click()
        expect(ui.page.locator("#view .show-acts [role='menuitem']")).to_have_text(["Delete…"])
        ui.page.keyboard.press("Escape")

        open_show(ui, winter.id)
        expect_count(ui, "3 works")
        expect(ui.page.locator("#view .theme-facts")).not_to_contain_text(self.JOINS, use_inner_text=True)
        more_acts(ui).click()
        expect(ui.page.get_by_role("menu", name="More acts on Winter").get_by_role("menuitem").first).to_have_text(
            "Make this the default"
        )

    def test_making_another_the_default_moves_the_mark(self, ui, services, all_works, winter):
        open_show(ui, winter.id)

        choose_act(ui, "Make this the default")
        expect(ui.page.locator("#view .theme-facts")).to_contain_text(self.JOINS, use_inner_text=True)

        assert services.display.default_theme().id == winter.id
        # And it moved rather than being added: the index says it of one theme.
        ui.open("#theme")
        expect(self._entry(ui, winter)).to_contain_text(self.JOINS, use_inner_text=True)
        expect(self._entry(ui, all_works)).not_to_contain_text(self.JOINS, use_inner_text=True)

    def test_with_no_default_the_screen_says_where_acceptances_go(self, ui, winter):
        """On the index a quiet line after the posters (the exception rule of 2026-10-27:
        it does not stop the index's job), and said once."""
        ui.open("#theme")
        ui.page.wait_for_selector("li.poster")

        line = ui.page.locator("#view p.no-default")
        expect(line).to_have_count(1)
        expect(line).to_contain_text("No theme is the default", use_inner_text=True)
        expect(line).to_have_class(re.compile(r"(^|\s)muted(\s|$)"))
        # The facts line names a default only when there is one.
        expect(ui.page.locator("#view .page-facts")).not_to_contain_text("default", use_inner_text=True)
        assert line.evaluate("(node) => !!node.previousElementSibling.matches('ul.posters')")

    def test_one_themes_own_page_says_it_too(self, ui, winter):
        """The note is about where acceptances go, not about the index, so both paths carry it,
        quiet on each since ruling 1 of 2026-10-27 (it does not stop either page's job)."""
        open_show(ui, winter.id)

        line = ui.page.locator("#view p.no-default")
        expect(line).to_have_count(1)
        expect(line).to_contain_text("No theme is the default", use_inner_text=True)
        expect(line).to_have_class(re.compile(r"(^|\s)muted(\s|$)"))

    def test_the_note_is_absent_once_a_theme_is_the_default(self, ui, all_works):
        ui.open("#theme")

        expect(ui.page.locator("#view .page-facts")).to_have_text(
            re.compile(r"All works is the default\s*$"), use_inner_text=True
        )
        expect(ui.page.locator("#view p.no-default")).to_have_count(0)

    def test_deleting_the_default_shows_the_servers_reason(self, ui, all_works):
        open_show(ui, all_works.id)

        choose_act(ui, "Delete…")
        confirm(ui, "Delete")

        assert "Make another theme the default first" in ui.said_beside(more_acts(ui))


class TestTheWordsOnTheWall:
    """A theme's description, written in *Arrange* beside its title and read back from the server.

    A save sends the name and the description together, so a rename keeps the
    description only because its field holds it: the second test is the one that
    fails if that stopped being filled from the theme.
    """

    def test_words_written_are_stored_and_shown(self, ui, winter, services):
        open_arrange(ui, winter.id)

        write(ui, words="Snow and ice")
        done(ui)

        expect(ui.page.locator("#view .theme-description")).to_have_text("Snow and ice", use_inner_text=True)
        assert services.display.get_theme(winter.id).description == "Snow and ice"

    def test_renaming_keeps_the_description_the_theme_has(self, ui, winter, services):
        services.display.update_theme(winter.id, description="After hours")
        open_arrange(ui, winter.id)
        expect(ui.page.get_by_label("Words on the wall", exact=True)).to_have_value("After hours")

        write(ui, title="Late night")

        stored = services.display.get_theme(winter.id)
        assert (stored.name, stored.description) == ("Late night", "After hours")

    def test_a_description_cleared_to_spaces_is_no_description(self, ui, winter, services):
        services.display.update_theme(winter.id, description="After hours")
        open_arrange(ui, winter.id)

        write(ui, words="   ")
        done(ui)

        expect(ui.page.get_by_role("link", name="Write a few words for the wall")).to_be_visible()
        expect(ui.page.locator("#view .theme-description")).to_have_count(0)
        assert services.display.get_theme(winter.id).description is None

    def test_escape_puts_back_what_was_there(self, ui, winter, services):
        services.display.update_theme(winter.id, description="After hours")
        open_arrange(ui, winter.id)
        for label, typed, kept in (("Title", "Late night", "Winter"), ("Words on the wall", "Something else", "After hours")):
            field = ui.page.get_by_label(label, exact=True)
            field.fill(typed)
            field.press("Escape")
            expect(field).to_have_value(kept)
        done(ui)

        stored = services.display.get_theme(winter.id)
        assert (stored.name, stored.description) == ("Winter", "After hours")
        expect(ui.page.locator("#view h1")).to_have_text("Winter", use_inner_text=True)

    @pytest.mark.parametrize("leave", ["Done", "Back"])
    def test_leaving_from_inside_a_field_keeps_what_is_in_it(self, ui, winter, services, leave):
        """There is no *Save*, so no way out of the page may be one that loses the words."""
        open_show(ui, winter.id)
        ui.page.get_by_role("link", name="Write a few words for the wall").click()
        words = ui.page.get_by_label("Words on the wall", exact=True)
        expect(words).to_be_focused()
        ui.page.keyboard.type("Snow")
        ui.page.keyboard.press("Enter")
        ui.page.keyboard.type("and ice")

        if leave == "Done":
            done(ui)
        else:
            ui.page.go_back()

        expect(ui.page.locator("#view .theme-description")).to_have_js_property("innerText", "Snow\nand ice")
        assert services.display.get_theme(winter.id).description == "Snow\nand ice"

    @pytest.mark.parametrize("change", ["words", "order"])
    def test_the_show_is_drawn_from_after_what_was_changed(self, ui, winter, change):
        """Left while the change is still on its way: the show waits for it, and is never the one from before."""
        held = []

        def hold(route):
            if route.request.method == "POST":
                held.append(route)
            else:
                route.continue_()

        open_show(ui, winter.id)
        ui.page.locator("#view .show-acts").get_by_role("link", name="Arrange").click()
        expect_table(ui, POLLOCKS)
        ui.page.route(re.compile(rf"/api/themes/{winter.id}"), hold)
        with ui.page.expect_request(lambda request: request.method == "POST"):
            if change == "words":
                ui.page.get_by_label("Words on the wall", exact=True).fill("Snow and ice")
            else:
                box(ui, "Autumn Rhythm").press("Shift+End")
            ui.page.go_back()
        ui.page.wait_for_timeout(300)  # sleep: the show is not drawn while the change is out, which only waiting shows
        expect(ui.page.locator("#view h1.show-title")).to_have_count(0)

        held[0].continue_()

        expect(ui.page.locator("#view h1.show-title")).to_have_count(1)
        if change == "words":
            expect(ui.page.locator("#view .theme-description")).to_have_text("Snow and ice", use_inner_text=True)
        else:
            expect_shown(ui, ["Blue Poles", "Convergence", "Autumn Rhythm"])

"""What a listing says of every work on a page, and the orders it can come back in.

A page of works is drawn from this alone: a card asks the server nothing more,
so the year, the size, the colours, the mat and the picture's shape have to be
there, and have to be the work's own. They cost the same whether the page holds
three works or thirty.
"""

from datetime import timedelta

import pytest
from galleries import a_picture, read_as, statements

from arrt.http.routes.shapes import work_out
from arrt.persistence.records import Showing
from arrt.services.errors import NotFound, ServiceError
from arrt.services.works_filter import ChosenFilter, filtered_ids


def cards(services, **asked):
    return {card.title: card for card in map(work_out, services.survey.list_works(**asked).entries)}


def test_a_card_carries_the_works_year_size_colours_mat_and_shape(services):
    a_picture(
        services,
        "Seascape",
        date="1921/33",
        dimensions="72.6 × 91.6 cm (28 1/2 × 36 in.); Framed: 90 × 110 cm",
        palette=["Yellow", "Blue", "Black", "Vivid"],
        mat="#27285b",
        pixels=(916, 726),
    )

    card = cards(services)["Seascape"]

    assert (card.year, card.height_cm, card.width_cm) == (1921, 72.6, 91.6)
    assert card.palette == ["Yellow", "Blue", "Black", "Vivid"]
    assert card.mat == "#27285b"
    assert card.picture is not None
    assert (card.picture.width, card.picture.height) == (916, 726)


def test_a_card_says_nothing_it_does_not_know(services):
    a_picture(services, "Jar", date="19th century", dimensions="H.: 22.1 cm (8 11/16 in.)", picture=False)

    card = cards(services)["Jar"]

    assert (card.year, card.height_cm, card.width_cm) == (None, 22.1, None)
    assert (card.palette, card.mat, card.picture) == ([], None, None)


def test_a_palette_read_again_is_in_the_new_order(services):
    work = a_picture(services, "Seascape", palette=["Yellow", "Blue"])
    read_as(services, work.id, ["Blue", "Green", "Yellow"])

    assert cards(services)["Seascape"].palette == ["Blue", "Green", "Yellow"]


def test_a_width_first_size_is_turned_by_the_picture_held(services):
    a_picture(services, "Upright", dimensions="73 x 92 cm", pixels=(730, 920))

    card = cards(services)["Upright"]

    assert (card.height_cm, card.width_cm) == (92.0, 73.0)


def test_a_page_costs_the_same_however_many_works_are_on_it(services, catalogue_file, monkeypatch):
    for number in range(30):
        a_picture(services, f"Work {number:02}", artist=f"Artist {number}", palette=["Blue"], mat="#27285b")

    with statements(catalogue_file, monkeypatch) as three:
        assert len(services.survey.list_works(limit=3).entries) == 3
    with statements(catalogue_file, monkeypatch) as thirty:
        assert len(services.survey.list_works(limit=30).entries) == 30

    assert len(thirty) == len(three)


def test_works_named_by_id_come_in_that_order_at_the_same_cost(services, catalogue_file, monkeypatch):
    ids = [a_picture(services, f"Work {number}", artist=f"Artist {number}").id for number in range(12)]
    wanted = ids[::-1]

    with statements(catalogue_file, monkeypatch) as two:
        services.survey.survey_works(wanted[:2])
    with statements(catalogue_file, monkeypatch) as twelve:
        surveyed = services.survey.survey_works(wanted)

    assert [survey.detail.artwork.id for survey in surveyed] == wanted
    assert len(twelve) == len(two)


def test_an_id_the_library_does_not_hold_still_refuses_the_list_by_name(services):
    held = a_picture(services, "Held")

    with pytest.raises(NotFound, match="nowhere"):
        services.survey.survey_works([held.id, "nowhere"])


# -- the orders ------------------------------------------------------------------


def titles(services, sort, **asked):
    return [entry.detail.artwork.title for entry in services.survey.list_works(sort=sort, **asked).entries]


def test_by_year_the_oldest_is_first_and_the_undated_last(services):
    a_picture(services, "A, undated")
    a_picture(services, "B, a century", date="19th century")
    a_picture(services, "C, 1912", date="1912 (removed 1967)")
    a_picture(services, "D, before the era", date="100 BCE–500 CE")
    a_picture(services, "E, 1834", date="c. 1834")

    assert titles(services, "year") == ["D, before the era", "E, 1834", "C, 1912", "A, undated", "B, a century"]


def test_by_size_the_largest_picture_is_first_and_the_unmeasured_last(services):
    a_picture(services, "A, unmeasured")
    a_picture(services, "B, its frame alone", dimensions="Framed: 900 × 900 cm")
    a_picture(services, "C, in inches", dimensions="96 × 288 in.")
    a_picture(services, "D, tall and thin", dimensions="217.8 × 29.9 × 29.9 cm")
    a_picture(services, "E, in centimetres", dimensions="100 × 100 cm")

    assert titles(services, "size") == [
        "C, in inches",
        "E, in centimetres",
        "D, tall and thin",
        "A, unmeasured",
        "B, its frame alone",
    ]


@pytest.fixture
def shown(services, store, shared_clock):
    """Four works: one never on a wall, and three seen last a day, a year and a month ago."""
    now = shared_clock()
    for title, days in (("A, yesterday", 1), ("B, a year ago", 365), ("C, never", None), ("D, a month ago", 30)):
        work = a_picture(services, title)
        if days is not None:
            seen = now - timedelta(days=days)
            store.save_showing(Showing(wall_id="hall", work_id=work.id, started_at=seen - timedelta(hours=1), last_seen_at=seen))
    return services


def test_unseen_puts_the_never_shown_first_then_the_longest_unseen(shown):
    last_shown = shown.display.last_shown_by_work()

    assert titles(shown, "unseen", last_shown=last_shown) == ["C, never", "B, a year ago", "D, a month ago", "A, yesterday"]


def test_a_later_page_goes_on_where_the_first_stopped_and_the_total_is_all_of_it(shown):
    last_shown = shown.display.last_shown_by_work()

    page = shown.survey.list_works(sort="unseen", limit=2, offset=2, last_shown=last_shown)

    assert [entry.detail.artwork.title for entry in page.entries] == ["D, a month ago", "A, yesterday"]
    assert (page.total, page.truncated) == (4, False)


def test_unseen_is_refused_when_nobody_says_what_was_shown(shown):
    """An order by nothing would read as an order: every work never shown."""
    with pytest.raises(ServiceError, match="unseen"):
        shown.survey.list_works(sort="unseen")


@pytest.mark.parametrize("sort", ["year", "size", "unseen"])
def test_a_whole_filter_is_acted_on_in_the_order_its_listing_shows(shown, sort):
    """*Select all*, then add to a theme: the theme keeps the order the curator was looking at."""
    a_picture(shown, "E, dated and measured", date="1888", dimensions="40 × 50 cm")
    chosen = ChosenFilter(
        status=None, q=None, facets={}, artist_id=None, theme=None, fit=[], not_on_wall=False, shown=None, sort=sort
    )

    listed = shown.survey.list_works(sort=sort, last_shown=shown.display.last_shown_by_work())

    assert list(filtered_ids(shown, chosen)) == [entry.detail.artwork.id for entry in listed.entries]
    assert titles(shown, "title") != [entry.detail.artwork.title for entry in listed.entries]

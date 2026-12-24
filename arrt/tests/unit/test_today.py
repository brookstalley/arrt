"""What a day shows, and why (`services/today.py`): chosen by the household's date, and true of each work.

The clock is the shared one, moved a day at a time, so a page is asked for as a
person opens it and never handed a date.
"""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest
from fakes import FakeRegistry
from galleries import a_picture, picture_every, seconds_here, statements
from PIL import Image, ImageDraw

from arrt.library.reasons import Reason, ReasonKind
from arrt.persistence.discovery_records import InitiatedBy
from arrt.persistence.records import Showing, VocabularyKind

A_DAY = timedelta(days=1)

#: Enough works that "the oldest" and "the only one" mean something.
ENOUGH = 10


def a_figure() -> Image.Image:
    """A picture with one place in it worth recognising."""
    picture = Image.new("RGB", (600, 400), "#8a8f98")
    draw = ImageDraw.Draw(picture)
    for ring in range(6, 0, -1):
        across = 8 * ring
        draw.ellipse((200 - across, 200 - across, 200 + across, 200 + across), fill="#101010" if ring % 2 else "#f4efe2")
    return picture


def a_gallery(services, count: int, **every) -> list[str]:
    """`count` works by different artists, twenty years apart, each a size of its own; their ids."""
    return [
        a_picture(
            services,
            f"Work {number}",
            artist=f"Painter {number}",
            date=str(1201 + 20 * number),
            dimensions=f"{50 + number} x {60 + number} cm",
            draw=a_figure,
            **every,
        ).id
        for number in range(count)
    ]


def named(today) -> list[str]:
    """Every work on the page, once for each place it is in."""
    return [
        *([] if today.lead is None else [today.lead.work_id]),
        *([] if today.detail is None else [today.detail.work_id]),
        *([] if today.thread is None else today.thread.work_ids),
        *(each.work_id for each in today.unseen),
        *([] if today.anniversary is None else today.anniversary.work_ids),
    ]


def days(services, clock, count: int) -> Iterator:
    """The page on each of `count` days running, from the clock's own."""
    for _ in range(count):
        yield services.today.today()
        clock.advance(A_DAY)


def why_it_leads(services, clock, work_id: str) -> Reason:
    """What is said of a work on the first day it leads: in a library this small they take turns."""
    return next(today.lead.why for today in days(services, clock, 16) if today.lead.work_id == work_id)


def hung(store, work_id: str, at: datetime, *, wall_id: str = "hall") -> None:
    store.save_showing(Showing(wall_id=wall_id, work_id=work_id, started_at=at - timedelta(hours=1), last_seen_at=at))


# -- the day -------------------------------------------------------------------


def test_the_page_is_the_same_all_day_and_another_tomorrow(services, shared_clock):
    a_gallery(services, 24)

    at_noon = services.today.today()
    shared_clock.advance(timedelta(hours=11))
    assert services.today.today() == at_noon

    shared_clock.advance(timedelta(hours=1))
    tomorrow = services.today.today()
    assert tomorrow.date == at_noon.date + A_DAY
    assert tomorrow.lead != at_noon.lead
    assert named(tomorrow) != named(at_noon)


def test_the_day_turns_over_at_the_households_midnight_and_not_at_utcs(services, shared_clock):
    """Noon in Greenwich on the first is one in the morning of the second in Auckland."""
    a_gallery(services, 24)
    assert services.today.today().date == date(2026, 1, 1)

    services.settings.set("time_zone", "Pacific/Auckland", surface=InitiatedBy.WEB_UI)

    there = services.today.today()
    assert there.date == date(2026, 1, 2)
    services.settings.set("time_zone", "UTC", surface=InitiatedBy.WEB_UI)
    shared_clock.advance(A_DAY)
    # The same date brings the same picture, wherever the clock stands.
    assert services.today.today().lead.work_id == there.lead.work_id


def test_every_work_has_its_day(services, shared_clock):
    """Two dozen works and four rounds of sixteen days: one order for every round would keep a third of them back for good."""
    held = a_gallery(services, 24)

    pages = list(days(services, shared_clock, 64))

    assert len({today.lead.work_id for today in pages}) >= len(held) - 2
    assert len({today.detail.work_id for today in pages if today.detail is not None}) >= len(held) - 2


def test_a_work_accepted_at_noon_does_not_deal_the_day_again(services):
    """Of thirty works one more may take the lead one day in thirty; on the day this one is, it does not."""
    a_gallery(services, 30)
    before = services.today.today()

    a_picture(services, "Arrived at noon", artist="New", date="2001", draw=a_figure)

    assert services.today.today().lead == before.lead


# -- small libraries -----------------------------------------------------------


def test_a_library_of_none_has_a_date_and_nothing_else(services):
    today = services.today.today()

    assert today.date == date(2026, 1, 1)
    assert (today.lead, today.detail, today.thread, today.anniversary) == (None, None, None, None)
    assert (list(today.unseen), today.waiting, dict(today.cards)) == ([], 0, {})


def test_a_library_of_one_shows_it_once_and_claims_nothing_grand_of_it(services, store, shared_clock):
    """It is the oldest, the largest and the only one held, and saying so of a library of one is no distinction."""
    shared_clock.advance(30 * A_DAY)
    alone = a_picture(services, "Alone", artist="Monet", date="1872", dimensions="48 x 63 cm", draw=a_figure)
    shared_clock.advance(30 * A_DAY)

    today = services.today.today()

    assert (today.lead.work_id, today.lead.why) == (alone.id, Reason(ReasonKind.CHOSEN))
    assert named(today) == [alone.id]
    assert list(today.cards) == [alone.id]


def test_a_few_works_take_turns(services, shared_clock):
    held = set(a_gallery(services, 3))

    leads = [today.lead.work_id for today in days(services, shared_clock, 6)]

    assert set(leads[:3]) == held
    assert leads[:3] == leads[3:]


def test_a_work_with_no_picture_yet_is_never_on_the_page(services, shared_clock):
    waiting = a_picture(services, "Not fetched", artist="Monet", picture=False)
    a_gallery(services, 3)

    assert all(waiting.id not in named(today) for today in days(services, shared_clock, 5))


# -- a month of days -----------------------------------------------------------


@pytest.fixture
def forty(services, store, shared_clock):
    """Forty works in a few movements and colours, most of which have hung."""
    now = shared_clock()
    movements = ("Baroque", "Cubism", "Ukiyo-e", "Surrealism", "Realism")
    subjects = ("Sea", "Portrait", "Pear", "Horse", "Interior", "Winter")
    colours = ("Blue", "Red", "Green", "Grey", "Yellow", "Brown", "White")
    for number in range(40):
        work = a_picture(
            services,
            f"Work {number}",
            artist=f"Painter {number % 17}",
            date=str(1500 + 13 * number),
            medium=("Oil on canvas", "Etching", "Watercolor")[number % 3],
            dimensions=f"{40 + number} x {50 + number} cm",
            palette=(colours[number % 7], colours[(number * 3 + 1) % 7]),
            facets={
                VocabularyKind.MOVEMENT: [movements[number % 5]],
                VocabularyKind.SUBJECT: [subjects[number % 6]],
            },
            draw=a_figure,
        )
        if number % 4:
            hung(store, work.id, now - timedelta(days=5 * number))
    return services


def test_no_work_is_in_two_places_and_every_work_named_has_its_card(forty, shared_clock):
    for today in days(forty, shared_clock, 30):
        works = named(today)
        assert len(works) == len(set(works)), today.date
        assert set(today.cards) == set(works)
        assert None not in (today.lead, today.detail, today.thread)
        assert len(today.unseen) == 6


def test_no_lead_comes_back_for_a_fortnight_and_most_works_have_their_day(forty, shared_clock):
    leads = [today.lead.work_id for today in days(forty, shared_clock, 60)]

    apart = [leads.index(work, place + 1) - place for place, work in enumerate(leads) if work in leads[place + 1 :]]
    assert min(apart) >= 14
    assert len(set(leads)) >= 34


def test_a_thread_is_three_to_six_works_that_share_what_it_says(forty, shared_clock):
    held = forty.today._collection.read()
    threads = [today.thread for today in days(forty, shared_clock, 30)]

    for thread in threads:
        assert 3 <= len(thread.work_ids) <= 6
        assert set(thread.work_ids) <= set(held.carriers(thread.shared.kind, thread.shared.value))
        made = [held.works[work_id].date.first for work_id in thread.work_ids]
        assert made == sorted(made)
    assert len({thread.shared.kind for thread in threads}) >= 3


def test_a_thread_is_not_followed_again_within_the_week(forty, shared_clock):
    told = [today.thread.shared for today in days(forty, shared_clock, 40)]

    for place, shared in enumerate(told):
        assert shared not in told[place + 1 : place + 7]
    # Nor two of one kind on neighbouring days: blue pictures and then red ones is one idea twice.
    assert all(one.kind is not next_.kind for one, next_ in pairwise(told))


def test_works_by_one_artist_are_not_a_thread_whatever_else_they_share(services):
    for number in range(6):
        a_picture(services, f"Pear {number}", artist="Cézanne", facets={VocabularyKind.SUBJECT: ["Pear"]})
    a_picture(services, "Another", artist="Someone")

    assert services.today.today().thread is None


def test_what_most_of_the_library_is_is_not_a_thread(services):
    for number in range(12):
        a_picture(services, f"Work {number}", artist=f"Painter {number}", palette=("Grey",) if number < 8 else ())

    assert services.today.today().thread is None


def test_no_artist_is_more_than_two_of_a_thread_others_can_fill(services, shared_clock):
    sea = {VocabularyKind.SUBJECT: ["Sea"]}
    turners = {a_picture(services, f"Turner {number}", artist="Turner", facets=sea).id for number in range(6)}
    for number in range(5):
        a_picture(services, f"Sea {number}", artist=f"Painter {number}", facets=sea)
    for number in range(20):
        a_picture(services, f"Other {number}", artist=f"Other {number}")

    for today in days(services, shared_clock, 10):
        assert today.thread.shared == Reason(ReasonKind.SUBJECT, "Sea")
        assert len(turners & set(today.thread.work_ids)) == 2


def test_a_thread_is_named_as_most_of_its_works_name_it(services):
    # The one that writes it another way stands first, by title and by when it came.
    for title, subject in (("A", "Still Life"), *((title, "still life") for title in "BCDE")):
        a_picture(services, title, artist=title, facets={VocabularyKind.SUBJECT: [subject]})

    named = {services.today.today().thread.shared}

    assert named == {Reason(ReasonKind.SUBJECT, "still life")}


def test_a_detail_is_a_part_of_its_own_work_with_something_in_it(forty):
    today = forty.today.today()

    region = today.detail.region
    # Every picture here has its one figure a third of the way across.
    assert region.x < 1 / 3 < region.x + region.width
    assert region.y < 1 / 2 < region.y + region.height


def test_a_picture_with_nothing_to_recognise_is_passed_over_for_a_detail(services, shared_clock):
    for number in range(4):
        a_picture(services, f"Colour field {number}", artist=f"Painter {number}")
    figure = a_picture(services, "A figure", artist="Someone", draw=a_figure)

    for today in days(services, shared_clock, 5):
        # The day the one with a figure leads, there is no detail rather than a square of even colour.
        assert (today.detail is None) is (today.lead.work_id == figure.id)


# -- why a work leads ----------------------------------------------------------


def test_the_oldest_the_largest_and_the_smallest_are_said_of_the_works_that_are(services, shared_clock):
    held = a_gallery(services, ENOUGH)
    oldest = a_picture(services, "Fresco", artist="Unknown", date="c. 1050", dimensions="54.5 x 64.5 cm").id
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, oldest) == Reason(ReasonKind.OLDEST, "c. 1050")
    assert why_it_leads(services, shared_clock, held[-1]) == Reason(ReasonKind.LARGEST, "59 × 69 cm")
    assert why_it_leads(services, shared_clock, held[0]) == Reason(ReasonKind.SMALLEST, "50 × 60 cm")


@pytest.mark.parametrize(("earliest", "next_"), [("c. 1190", "1200"), ("1190", "c. 1200")])
def test_the_oldest_is_not_said_where_an_unsure_date_leaves_it_open(services, shared_clock, earliest, next_):
    """ "c. 1190" may be 1210, and "c. 1200" may be 1180."""
    a_gallery(services, ENOUGH)
    first = a_picture(services, "Panel", artist="Unknown", date=earliest).id
    a_picture(services, "Altarpiece", artist="Unknown", date=next_)
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, first).kind is not ReasonKind.OLDEST


def test_the_oldest_is_not_said_where_a_work_is_dated_in_other_words(services, shared_clock):
    """No year is read from "3rd century BCE", and it is older than all of them."""
    held = a_gallery(services, 19)
    a_picture(services, "Vessel", artist="Unknown", date="3rd century BCE", dimensions="55 x 65 cm")
    shared_clock.advance(30 * A_DAY)

    said = {today.lead.work_id: today.lead.why.kind for today in days(services, shared_clock, 60)}

    assert said[held[0]] is ReasonKind.SMALLEST
    assert said[held[-1]] is ReasonKind.LARGEST
    assert ReasonKind.OLDEST not in said.values()


def test_no_superlative_is_said_where_many_works_have_no_size_or_date(services, shared_clock):
    """Two of twelve say neither, and either may be the largest thing here, or the oldest."""
    held = a_gallery(services, ENOUGH)
    for number in range(2):
        a_picture(services, f"Unrecorded {number}", artist=f"Unknown {number}")
    shared_clock.advance(30 * A_DAY)

    said = {today.lead.work_id: today.lead.why.kind for today in days(services, shared_clock, 16)}

    assert set(held) <= set(said)
    assert not {ReasonKind.OLDEST, ReasonKind.LARGEST, ReasonKind.SMALLEST} & set(said.values())


def test_two_works_of_one_size_are_neither_of_them_the_largest(services, shared_clock):
    held = a_gallery(services, ENOUGH)
    twins = [a_picture(services, f"Twin {number}", artist="Unknown", dimensions="90 x 90 cm").id for number in range(2)]
    shared_clock.advance(30 * A_DAY)

    said = {today.lead.work_id: today.lead.why.kind for today in days(services, shared_clock, ENOUGH + 2)}

    assert set(said) == {*held, *twins}
    assert ReasonKind.LARGEST not in said.values()


def test_a_round_number_of_years_is_said_only_of_a_certain_year(services, shared_clock):
    surely = a_picture(services, "Dated", artist="A", date="1826").id
    about = a_picture(services, "About", artist="B", date="c. 1826").id
    near = a_picture(services, "Near", artist="C", date="1825").id
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, surely) == Reason(ReasonKind.ANNIVERSARY, "200")
    assert why_it_leads(services, shared_clock, about) == Reason(ReasonKind.CHOSEN)
    assert why_it_leads(services, shared_clock, near) == Reason(ReasonKind.CHOSEN)


def test_what_arrived_within_the_fortnight_is_new_and_then_is_not(services, shared_clock):
    work = a_picture(services, "Arrived", artist="A").id

    said = [today.lead.why for today in days(services, shared_clock, 16)]

    assert said[:15] == [Reason(ReasonKind.NEW, "2026-01-01")] * 15
    assert said[15] == Reason(ReasonKind.CHOSEN)
    assert services.today.today().lead.work_id == work


def test_what_the_household_loves_is_said_in_its_own_word(services, shared_clock):
    a_picture(services, "Boats", artist="Vuillard", facets={VocabularyKind.MOVEMENT: ["Les Nabis"]})
    services.taste.set_affinity(kind="movement", value="les nabis", sentiment="likes", open_to_more=True)
    shared_clock.advance(30 * A_DAY)

    assert services.today.today().lead.why == Reason(ReasonKind.TASTE, "les nabis")


def test_what_the_household_is_cool_on_is_not_said_to_be_loved(services, shared_clock):
    a_picture(services, "Boats", artist="Vuillard")
    services.taste.set_affinity(kind="artist", value="Vuillard", sentiment="cool", open_to_more=True)
    shared_clock.advance(30 * A_DAY)

    assert services.today.today().lead.why == Reason(ReasonKind.CHOSEN)


def test_the_only_one_of_its_making_its_decade_and_its_maker(services, shared_clock):
    for number in range(ENOUGH):
        a_picture(services, f"Canvas {number}", artist=f"Pair {number // 2}", date="1901", medium="Oil on canvas")
    pastel = a_picture(services, "Pastel", artist="Pair 0", date="1902", medium="Pastel").id
    later = a_picture(services, "Later", artist="Pair 1", date="1913", medium="Oil on canvas").id
    alone = a_picture(services, "By one", artist="Lone", date="1903", medium="Oil on canvas").id
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, pastel) == Reason(ReasonKind.ONLY_MEDIUM, "Pastel")
    assert why_it_leads(services, shared_clock, later) == Reason(ReasonKind.ONLY_DECADE, "1910s")
    assert why_it_leads(services, shared_clock, alone) == Reason(ReasonKind.ONLY_BY, "Lone")


def test_one_of_several_is_said_with_how_many(services, shared_clock):
    held = [a_picture(services, f"Canvas {number}", artist=f"Trio {number // 3}").id for number in range(12)]
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, held[0]) == Reason(ReasonKind.ONE_OF, "3")


def test_the_only_one_is_not_said_where_half_the_library_says_nothing(services, shared_clock):
    """Six works have no medium recorded, and one of them may be the second pastel."""
    for number in range(6):
        a_picture(services, f"Unrecorded {number}", artist="A")
    for number in range(5):
        a_picture(services, f"Canvas {number}", artist="A", medium="Oil on canvas")
    pastel = a_picture(services, "Pastel", artist="A", medium="Pastel").id
    shared_clock.advance(30 * A_DAY)

    assert why_it_leads(services, shared_clock, pastel).kind is ReasonKind.ONE_OF


def test_how_long_off_the_walls_and_never_on_one(services, store, shared_clock):
    before = a_picture(services, "Held before any wall reported", artist="A").id
    shared_clock.advance(A_DAY)
    gone = a_picture(services, "Long gone", artist="B").id
    recent = a_picture(services, "Lately on", artist="C").id
    hung(store, gone, shared_clock())
    shared_clock.advance(A_DAY)
    never = a_picture(services, "Never on", artist="D").id
    shared_clock.advance(200 * A_DAY)
    hung(store, recent, shared_clock())
    shared_clock.advance(A_DAY)

    assert why_it_leads(services, shared_clock, gone) == Reason(ReasonKind.UNSEEN, "2026-01-02")
    assert why_it_leads(services, shared_clock, never) == Reason(ReasonKind.NEVER_HUNG)
    assert why_it_leads(services, shared_clock, recent) == Reason(ReasonKind.CHOSEN)
    # It may have hung before anyone kept a record, so nothing is said of it.
    assert why_it_leads(services, shared_clock, before) == Reason(ReasonKind.CHOSEN)


# -- the walls -----------------------------------------------------------------


def shows(services, clock, wall_id: str, work_id: str) -> None:
    now = clock().isoformat()
    services.display.record_heartbeat(
        wall_id,
        {
            "schema": {"major": 1, "minor": 3},
            "display_state": {"state": "showing_art", "work_id": work_id, "since": now},
            "reported_at": now,
        },
    )


def test_what_is_on_a_wall_now_leads_with_the_wall_and_the_rest_of_the_page_stays(
    services, wall_id, shared_clock, a_player_shows_the_wall
):
    held = a_gallery(services, 24)
    before = services.today.today()
    on_it = next(work_id for work_id in held if work_id not in named(before))

    shows(services, shared_clock, wall_id, on_it)
    today = services.today.today()

    name = services.display.survey_walls()[0].wall.name
    assert (today.lead.work_id, today.lead.why) == (on_it, Reason(ReasonKind.ON_WALL, name))
    assert (today.lead.wall.wall_id, today.lead.wall.name) == (wall_id, name)
    assert today.detail == before.detail
    # The day's own lead is set aside, not moved down the page.
    assert before.lead.work_id not in named(today)


def test_a_wall_that_stopped_reporting_no_longer_leads(services, wall_id, shared_clock, a_player_shows_the_wall):
    held = a_gallery(services, 24)
    shows(services, shared_clock, wall_id, held[0])
    assert services.today.today().lead.wall is not None

    shared_clock.advance(timedelta(hours=6))

    assert services.today.today().lead.wall is None


def test_where_two_walls_are_lit_the_day_chooses_which_leads(services, wall_id, shared_clock):
    held = a_gallery(services, 24)
    study = services.display.add_wall(name="Study")
    client = services.clients.add_client(name="Pi")
    services.access.issue(client.id)
    outputs = ("hdmi-a-1", "hdmi-a-2")
    services.clients.record_heartbeat(
        client.id,
        {
            "reported_at": shared_clock().isoformat(),
            "outputs": [{"name": name, "kind": "framebuffer", "connected": True, "screen": [1920, 1080]} for name in outputs],
        },
    )
    for wall, output in zip((wall_id, study.id), outputs, strict=True):
        services.clients.assign_wall(wall, client_id=client.id, output=output)

    led = []
    for _ in range(10):
        shows(services, shared_clock, wall_id, held[0])
        shows(services, shared_clock, study.id, held[1])
        led.append(services.today.today().lead.wall.wall_id)
        assert services.today.today().lead.wall.wall_id == led[-1]
        shared_clock.advance(A_DAY)

    assert set(led) == {wall_id, study.id}


def test_a_wall_showing_a_work_no_longer_held_does_not_lead(services, wall_id, shared_clock, a_player_shows_the_wall):
    held = a_gallery(services, 4)
    shows(services, shared_clock, wall_id, held[0])
    services.catalogue.archive_artwork(held[0])

    today = services.today.today()

    assert today.lead.wall is None
    assert held[0] not in named(today)


# -- the rest of the page ------------------------------------------------------


def test_unseen_is_silent_until_a_wall_has_ever_shown_anything(services, store, shared_clock):
    held = a_gallery(services, 8)
    assert list(services.today.today().unseen) == []

    hung(store, held[0], shared_clock() - timedelta(days=1))

    assert services.today.today().unseen


def test_unseen_is_the_never_hung_and_then_the_longest_gone(services, store, shared_clock):
    now = shared_clock()
    held = a_gallery(services, 30)
    for place, work_id in enumerate(held[:26]):
        hung(store, work_id, now - timedelta(days=10 * (place + 1)))

    unseen = services.today.today().unseen

    assert len(unseen) == 6
    never = [each.work_id for each in unseen if each.last_hung_at is None]
    gone = [each for each in unseen if each.last_hung_at is not None]
    assert set(never) <= set(held[26:])
    assert len(never) == 3
    assert [each.last_hung_at for each in gone] == sorted(each.last_hung_at for each in gone)
    # Of the quarter longest gone, and none that hung last month.
    assert {each.work_id for each in gone} <= set(held[18:26])
    assert [each.work_id for each in unseen][:3] == never


def test_unseen_shows_others_on_other_days(services, store, shared_clock):
    """Of sixteen never hung and sixteen long gone, six a day: the same six daily would leave the rest unseen for good."""
    held = a_gallery(services, 80)
    for place, work_id in enumerate(held[:64]):
        hung(store, work_id, shared_clock() - timedelta(days=100 + place))

    week = [today.unseen for today in days(services, shared_clock, 7)]

    for since in (True, False):
        shown = {each.work_id for unseen in week for each in unseen if (each.last_hung_at is None) is since}
        assert len(shown) >= 9


def test_a_work_hanging_now_is_not_among_the_unseen(services, store, wall_id, shared_clock):
    held = a_gallery(services, 7)
    for work_id in held:
        hung(store, work_id, shared_clock() - timedelta(days=100))
    theme = services.display.add_theme(name="Now")
    for work_id in held[:5]:
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work_id)
    services.display.activate_theme(theme.id, wall_id=wall_id)

    for today in days(services, shared_clock, 7):
        assert not {each.work_id for each in today.unseen} & set(services.display.work_ids_on_walls())


def test_a_wall_taking_a_work_up_at_noon_does_not_deal_the_unseen_again(services, store, shared_clock):
    held = a_gallery(services, 30)
    for place, work_id in enumerate(held[:26]):
        hung(store, work_id, shared_clock() - timedelta(days=10 * (place + 1)))
    before = services.today.today().unseen

    hung(store, held[27], shared_clock())

    assert services.today.today().unseen == before


def test_an_anniversary_is_every_work_of_that_age_about_once_a_week(services, shared_clock):
    fifty = {a_picture(services, f"1976 {number}", artist=f"A{number}", date="1976").id for number in range(2)}
    a_picture(services, "About 1976", artist="B", date="c. 1976")
    a_picture(services, "1966", artist="C", date="1966")
    for number in range(20):
        a_picture(services, f"Undated {number}", artist=f"D{number}")

    pages = list(days(services, shared_clock, 14))
    told = [today.anniversary for today in pages if today.anniversary is not None]

    # Twice in a fortnight; a work of that age that leads the day is in one place and not two.
    assert len(told) == 2
    for today in pages:
        if today.anniversary is not None:
            assert today.anniversary.years == 50
            assert set(today.anniversary.work_ids) == fifty - {today.lead.work_id}


def test_more_works_of_one_age_or_on_one_thread_than_fit_take_turns(services, shared_clock):
    sea = {VocabularyKind.SUBJECT: ["Sea"]}
    for number in range(18):
        a_picture(services, f"1976 {number}", artist=f"A{number}", date="1976", facets=sea)
    for number in range(30):
        a_picture(services, f"Undated {number}", artist=f"D{number}")

    pages = list(days(services, shared_clock, 35))

    marked = {work_id for today in pages if today.anniversary is not None for work_id in today.anniversary.work_ids}
    by_the_sea = {
        work_id
        for today in pages
        if today.thread is not None and today.thread.shared.kind is ReasonKind.SUBJECT
        for work_id in today.thread.work_ids
    }
    # Four and six at a time, about once a week each: one order for every day would show little more than the first four and six.
    assert len(marked) >= 9
    assert len(by_the_sea) >= 12


def test_a_work_with_an_anniversary_is_not_also_among_the_unseen(services, store, shared_clock):
    """Eight works and seven places below the lead: without care, the two of 1976 would be in both."""
    for number in range(2):
        a_picture(services, f"1976 {number}", artist=f"A{number}", date="1976")
    for number in range(6):
        a_picture(services, f"Undated {number}", artist=f"D{number}")
    hung(store, "a work since archived", shared_clock())

    told = [today for today in days(services, shared_clock, 14) if today.anniversary is not None]

    assert told
    for today in told:
        assert today.unseen
        assert not {each.work_id for each in today.unseen} & set(today.anniversary.work_ids)


@pytest.mark.parametrize(
    ("made", "years"), [("1951", 75), ("1926", 100), ("1526", 500), ("1901", None), ("2001", None), ("2026", None)]
)
def test_the_ages_people_mark(services, shared_clock, made, years):
    a_picture(services, "Marked", artist="A", date=made)
    a_gallery(services, 2)

    told = {today.anniversary.years for today in days(services, shared_clock, 14) if today.anniversary is not None}

    assert told == (set() if years is None else {years})


def test_waiting_is_the_number_in_to_review(services, propose, monkeypatch):
    assert services.today.today().waiting == 0

    monkeypatch.setattr(services.discovery, "works_awaiting_review", lambda: [propose("One"), propose("Two")])

    assert services.today.today().waiting == 2


# -- what it costs -------------------------------------------------------------


class TestWithARegistry:
    @pytest.fixture
    def registry(self):
        return FakeRegistry(failing=True)

    def test_nothing_on_the_page_asks_the_registry(self, services, registry, monkeypatch):
        """Every question to this one raises, and none is asked; the fake's own table is what says so."""
        asked: list[str] = []
        monkeypatch.setattr(registry, "_check", lambda: asked.append("asked"))
        work = a_picture(services, "Held", artist="Monet", qid="Q1", draw=a_figure)
        a_gallery(services, 12)

        services.today.today()
        services.related.related(work.id)
        services.life.life_of(work.id)
        services.finds.today()

        assert asked == []


def test_two_thousand_works_are_read_in_as_many_statements_as_two_hundred_and_quickly(
    services, seed_the_served_catalogue, catalogue_file, store, settings, shared_clock, monkeypatch
):
    works = seed_the_served_catalogue(size=2000)
    (settings.art_root / "raw").mkdir(exist_ok=True)
    a_figure().save(settings.art_root / "raw" / "shared.jpg")
    picture_every(store, works, "raw/shared.jpg")
    now = shared_clock()
    with store.transaction():
        for place, work in enumerate(works[:1500]):
            hung(store, work.id, now - timedelta(hours=7 * place + 1))

    services.today.today()
    shared_clock.advance(A_DAY)
    with statements(catalogue_file, monkeypatch) as read:
        today = services.today.today()
    assert None not in (today.lead, today.detail, today.thread)
    assert len(today.unseen) == 6
    assert len(read) <= 40, read

    taken, leads = [], []
    for _ in range(20):
        shared_clock.advance(A_DAY)
        # A write, so the collection is read again: the dearest page there is.
        services.taste.set_affinity(kind="artist", value="Someone", sentiment="likes", open_to_more=True)
        taken.append(seconds_here(lambda: leads.append(services.today.today().lead.work_id)))
    assert sorted(taken)[len(taken) // 2] < 0.2, [f"{each * 1000:.0f} ms" for each in taken]
    # Rounds are short in a library this large, and one order for them all would lead with the same few.
    assert len(set(leads)) >= 18

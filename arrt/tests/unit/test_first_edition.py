"""The works the server carries for an empty library (`library/services/first_edition.py`), as a list and as three days."""

from dataclasses import replace
from datetime import date, timedelta

from arrt.library.forms import WorkForm
from arrt.library.reasons import Reason, ReasonKind
from arrt.library.registry import QID, CommonsFile
from arrt.library.registry.wikidata import _commons_file
from arrt.library.services.finds import SHOWN
from arrt.library.services.first_edition import FIRST_EDITION, dealt_on, pixels_of


def test_every_entry_is_whole_and_no_work_or_maker_is_there_twice():
    assert len({work.qid for work in FIRST_EDITION}) == len({work.artist_qid for work in FIRST_EDITION}) == len(FIRST_EDITION)
    for work in FIRST_EDITION:
        assert QID.match(work.qid), work
        assert QID.match(work.artist_qid), work
        assert work.title
        assert work.artist
        assert work.form is WorkForm.PICTURE
        assert work.reasons == (Reason(ReasonKind.CHOSEN),)
        # The address is one the registry's own reader would have handed over as a picture.
        assert _commons_file(work.image) == work.image


def test_each_picture_s_size_is_known_and_another_file_of_the_same_work_has_none():
    for work in FIRST_EDITION:
        width, height = pixels_of(work)
        assert max(width, height) >= 2000, work.title
    assert pixels_of(replace(FIRST_EDITION[0], image=FIRST_EDITION[1].image)) == pixels_of(FIRST_EDITION[1])
    assert (
        pixels_of(replace(FIRST_EDITION[0], image=CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/X.jpg")))
        is None
    )


def test_they_are_not_all_from_one_time():
    centuries = {work.year // 100 for work in FIRST_EDITION}
    assert len(centuries) == 7
    for days in range(3):
        day = dealt_on(date(2026, 1, 1) + timedelta(days=days), SHOWN)[:SHOWN]
        assert len({work.year // 100 for work in day}) >= 4


def test_three_days_deal_them_all_and_the_same_day_always_deals_the_same():
    start = date(2026, 12, 24)
    days = [dealt_on(start + timedelta(days=days), SHOWN) for days in range(3)]

    assert {work.qid for day in days for work in day[:SHOWN]} == {work.qid for work in FIRST_EDITION}
    assert all(len({work.qid for work in day}) == len(FIRST_EDITION) for day in days)
    assert dealt_on(start, SHOWN) == days[0]

"""When a work came and where it has hung (`services/life.py`), from the record of what the walls showed."""

from datetime import timedelta

import pytest
from galleries import a_picture

from arrt.persistence.records import Showing
from arrt.services.errors import NotFound
from arrt.services.life import WallTimes

A_DAY = timedelta(days=1)


def hung(store, work_id, wall_id, began, ended):
    store.save_showing(Showing(wall_id=wall_id, work_id=work_id, started_at=began, last_seen_at=ended))


def test_a_life_is_its_first_and_last_hanging_on_any_wall_and_the_times_on_each(services, store, wall_id, shared_clock):
    began = shared_clock()
    other = a_picture(services, "Hung before it came")
    hung(store, other.id, wall_id, began, began)
    shared_clock.advance(A_DAY)
    work = a_picture(services, "The Night Café")
    study = services.display.add_wall(name="Study")
    came = services.catalogue.get_artwork(work.id).artwork.created_at
    for day in (3, 9, 5):
        hung(store, work.id, study.id, came + day * A_DAY, came + day * A_DAY + timedelta(hours=2))
    hung(store, work.id, wall_id, came + 7 * A_DAY, came + 12 * A_DAY)

    life = services.life.life_of(work.id)

    hall = next(view.wall for view in services.display.survey_walls() if view.wall.id == wall_id)
    assert life.added_at == came
    assert life.first_hung_at == came + 3 * A_DAY
    # The last it was seen on a wall, not the last time one took it up.
    assert life.last_hung_at == came + 12 * A_DAY
    assert life.times_hung == 4
    assert list(life.walls) == [
        WallTimes(wall_id=study.id, name="Study", times=3),
        WallTimes(wall_id=wall_id, name=hall.name, times=1),
    ]
    assert life.counted_since is None


def test_a_work_older_than_the_record_says_when_the_record_begins(services, store, wall_id, shared_clock):
    """It may have hung every day before anyone wrote it down: "never" would be a guess."""
    work = a_picture(services, "Held for years")
    shared_clock.advance(100 * A_DAY)
    since = shared_clock()
    other = a_picture(services, "Another")
    hung(store, other.id, wall_id, since, since + A_DAY)

    life = services.life.life_of(work.id)

    assert (life.first_hung_at, life.last_hung_at, life.times_hung, list(life.walls)) == (None, None, 0, [])
    assert life.counted_since == since


def test_before_any_wall_has_reported_there_is_no_record_to_date(services):
    life = services.life.life_of(a_picture(services, "New").id)

    assert (life.times_hung, life.counted_since) == (0, None)


def test_a_wall_removed_since_is_counted_and_has_no_name(services, store, shared_clock):
    work = a_picture(services, "Work")
    gone = services.display.add_wall(name="Gone")
    now = shared_clock()
    hung(store, work.id, gone.id, now, now)
    services.display.delete_wall(gone.id)

    assert list(services.life.life_of(work.id).walls) == [WallTimes(wall_id=gone.id, name=None, times=1)]


def test_a_work_nobody_holds_is_refused_by_name(services):
    with pytest.raises(NotFound, match="no-such-work"):
        services.life.life_of("no-such-work")

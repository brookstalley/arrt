"""A work's commentary: the curator's own line on its label, written, revised and cleared.

The service's half (`CatalogueService.set_commentary`): what it keeps, what it
refuses, and what it announces. That the words reach a wall's manifest is
`tests/integration/test_commentary_reaches_the_wall.py`.
"""

import logging

import pytest

from arrt.library.dimensions import Units
from arrt.library.events import WorkChange, WorkChanged
from arrt.library.readiness import label_of
from arrt.library.services.catalogue import MAX_COMMENTARY_CHARS
from arrt.services.errors import NotFound, ServiceError

LINE = "Painted the winter he moved to the coast."


@pytest.fixture
def heard(library) -> list[WorkChanged]:
    received: list[WorkChanged] = []
    library.subscribe(received.append)
    return received


def test_a_commentary_is_written_and_read_back(service, ready_work, heard):
    work = ready_work()

    written = service.set_commentary(work.id, LINE)

    assert written.commentary == LINE
    assert service.get_artwork(work.id).artwork.commentary == LINE
    assert heard[-1] == WorkChanged(change=WorkChange.LABEL_CHANGED, work_ids=(work.id,))


def test_a_commentary_is_revised_in_place(service, ready_work):
    work = ready_work()
    service.set_commentary(work.id, LINE)

    service.set_commentary(work.id, "Bought by the painter's sister in 1931.")

    assert service.get_artwork(work.id).artwork.commentary == "Bought by the painter's sister in 1931."


def test_the_text_is_trimmed(service, ready_work):
    work = ready_work()

    service.set_commentary(work.id, f"  \n{LINE}\t ")

    assert service.get_artwork(work.id).artwork.commentary == LINE


@pytest.mark.parametrize("cleared_with", [None, "", "   \n\t"], ids=["none", "empty", "whitespace"])
def test_nothing_left_after_trimming_clears_it(service, ready_work, heard, cleared_with):
    work = ready_work()
    service.set_commentary(work.id, LINE)

    service.set_commentary(work.id, cleared_with)

    assert service.get_artwork(work.id).artwork.commentary is None
    assert heard[-1] == WorkChanged(change=WorkChange.LABEL_CHANGED, work_ids=(work.id,))


def test_the_cap_itself_is_allowed(service, ready_work):
    work = ready_work()
    at_the_cap = "a" * MAX_COMMENTARY_CHARS

    service.set_commentary(work.id, at_the_cap)

    assert service.get_artwork(work.id).artwork.commentary == at_the_cap


def test_one_character_over_the_cap_is_refused_by_name_and_nothing_is_kept(service, ready_work, heard):
    work = ready_work()
    service.set_commentary(work.id, LINE)
    before = len(heard)

    with pytest.raises(ServiceError, match=rf"281 characters, longer than the {MAX_COMMENTARY_CHARS}"):
        service.set_commentary(work.id, "a" * (MAX_COMMENTARY_CHARS + 1))

    assert service.get_artwork(work.id).artwork.commentary == LINE
    assert len(heard) == before


def test_the_cap_is_counted_after_trimming(service, ready_work):
    """Spaces a paste carried at either end are not the curator's words, and do not count against them."""
    work = ready_work()

    service.set_commentary(work.id, "  " + "a" * MAX_COMMENTARY_CHARS + "  ")

    assert len(service.get_artwork(work.id).artwork.commentary) == MAX_COMMENTARY_CHARS


def test_a_work_the_library_does_not_hold_is_refused_as_not_found(service):
    with pytest.raises(NotFound, match="no-such-work"):
        service.set_commentary("no-such-work", LINE)


def test_writing_what_the_work_already_carries_announces_nothing(service, ready_work, heard):
    work = ready_work()
    service.set_commentary(work.id, LINE)
    before = len(heard)

    service.set_commentary(work.id, f" {LINE} ")

    assert len(heard) == before


def test_the_act_is_journalled_by_its_event_without_the_words(service, ready_work, caplog):
    work = ready_work()

    with caplog.at_level(logging.INFO, logger="arrt.library.services.catalogue"):
        service.set_commentary(work.id, LINE)

    events = [record for record in caplog.records if getattr(record, "event", None) == "catalogue.commentary_set"]
    assert len(events) == 1
    assert (events[0].artwork_id, events[0].characters) == (work.id, len(LINE))
    assert LINE not in events[0].getMessage()


#: Two lines, as the contract's label corpus holds a commentary a Player's label must measure.
TWO_LINES = "Painted the winter he moved to the coast.\nBought by his sister in 1931."


def test_a_line_break_inside_the_commentary_is_kept_and_reaches_the_label(service, ready_work):
    work = ready_work()

    service.set_commentary(work.id, f"  {TWO_LINES}\n")

    detail = service.get_artwork(work.id)
    assert detail.artwork.commentary == TWO_LINES
    assert label_of(detail.artwork, detail.artist, units=Units.METRIC)["commentary"] == TWO_LINES


@pytest.mark.parametrize("spelled", ["\r\n", "\r"], ids=["crlf", "cr"])
def test_a_break_has_one_spelling_on_the_wire(service, ready_work, spelled):
    work = ready_work()

    service.set_commentary(work.id, TWO_LINES.replace("\n", spelled))

    assert service.get_artwork(work.id).artwork.commentary == TWO_LINES


def test_a_break_counts_as_one_character_after_its_spelling_is_made_one(service, ready_work):
    """At the cap with `\\r\\n` breaks, which would be over it counted as two each."""
    work = ready_work()
    line = "a" * ((MAX_COMMENTARY_CHARS - 1) // 2)
    at_the_cap = f"{line}\r\n{line}" + "a" * (MAX_COMMENTARY_CHARS - 1 - 2 * len(line))

    service.set_commentary(work.id, at_the_cap)

    assert len(service.get_artwork(work.id).artwork.commentary) == MAX_COMMENTARY_CHARS

"""The short names a model copies when it places works, and what each stands for."""

from types import SimpleNamespace

import pytest

from arrt.mcp.bindings import _placings, _refs
from arrt.services.errors import ServiceError

NIGHT = "aaaaaaaa-1111-4000-8000-000000000001"
DUSK = "aaaaaaaa-1122-4000-8000-000000000002"
SEA = "bbbbbbbb-1111-4000-8000-000000000003"


def placed(*lines: str) -> list[str]:
    services = SimpleNamespace(catalogue=SimpleNamespace(matching_ids=lambda: frozenset({NIGHT, DUSK, SEA})))
    return _placings(services, {"placings": list(lines)})


def test_a_ref_is_eight_characters_and_longer_for_every_work_where_two_would_share_one():
    assert _refs([NIGHT, SEA]) == {NIGHT: "aaaaaaaa", SEA: "bbbbbbbb"}
    assert _refs([NIGHT, DUSK, SEA]) == {NIGHT: "aaaaaaaa-111", DUSK: "aaaaaaaa-112", SEA: "bbbbbbbb-111"}
    assert _refs([]) == {}


def test_a_work_is_placed_by_its_ref_or_its_whole_id_and_read_back_whole():
    assert placed(f"Sea: at night: aaaaaaaa-111,{DUSK} , bbbbbbbb") == [f"Sea: at night: {NIGHT}, {DUSK}, {SEA}"]


def test_the_start_of_two_works_ids_is_refused_rather_than_guessed():
    with pytest.raises(ServiceError, match="aaaaaaaa is the start of 2 works' ids"):
        placed("Night: aaaaaaaa")


def test_what_names_no_work_is_left_as_it_was_for_the_reader_of_placings_to_judge():
    assert placed("Night: cccccccc", "Sea: bbbb", "no colon") == ["Night: cccccccc", "Sea: bbbb", "no colon"]

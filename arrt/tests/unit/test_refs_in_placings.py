"""The short names a model copies when it places works, and what each stands for."""

import pytest

from arrt.library.facade import OrderingFacts
from arrt.persistence.records import ArrangedBy
from arrt.programming.arranging import arranged, parse_placings, proposal, refs
from arrt.services.errors import ServiceError

NIGHT = "aaaaaaaa-1111-4000-8000-000000000001"
DUSK = "aaaaaaaa-1122-4000-8000-000000000002"
SEA = "bbbbbbbb-1111-4000-8000-000000000003"


def placed(*lines: str) -> dict[str, str]:
    return parse_placings(lines, {NIGHT, DUSK, SEA})


def test_a_ref_is_eight_characters_and_longer_for_every_work_where_two_would_share_one():
    assert refs([NIGHT, SEA], [NIGHT, SEA]) == {NIGHT: "aaaaaaaa", SEA: "bbbbbbbb"}
    # DUSK is not one of those asked about, and a ref that began both would be refused.
    assert refs([NIGHT, SEA], [NIGHT, DUSK, SEA]) == {NIGHT: "aaaaaaaa-111", SEA: "bbbbbbbb-111"}
    assert refs([], []) == {}


def test_a_proposal_s_refs_are_told_from_works_it_does_not_hold():
    """An archived one is held by the Library still, and the ref is read against it when it comes back."""
    facts = {NIGHT: OrderingFacts(title="Night", year=1900, schools=(), subjects=())}

    proposed = proposal(arranged(facts, ArrangedBy.SCHOOL, {}), {}, {NIGHT, DUSK})

    assert proposed.refs == {NIGHT: "aaaaaaaa-111"}


def test_a_work_is_placed_by_its_ref_or_its_whole_id_and_read_back_whole():
    assert placed(f"Sea: at night: aaaaaaaa-111,{DUSK} , bbbbbbbb") == dict.fromkeys((NIGHT, DUSK, SEA), "Sea: at night")


def test_a_work_named_by_its_ref_in_one_group_and_its_id_in_another_is_one_work_in_two():
    with pytest.raises(ServiceError, match=f"Work {SEA} is placed in both 'Sea' and 'Night'"):
        placed("Sea: bbbbbbbb", f"Night: {SEA}")


def test_the_start_of_two_works_ids_is_refused_rather_than_guessed():
    with pytest.raises(ServiceError, match="aaaaaaaa is the start of 2 works' ids"):
        placed("Night: aaaaaaaa")


def test_what_names_no_work_is_kept_as_it_was_for_the_caller_to_say_what_it_is():
    assert placed("Night: cccccccc", "Sea: bbbb") == {"cccccccc": "Night", "bbbb": "Sea"}

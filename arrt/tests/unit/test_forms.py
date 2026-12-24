"""What a work is, as the wall sees it (`library/forms.py`): a picture made to hang, an object that stands, or unsaid."""

import pytest
from registry_scenes import an_entry

from arrt.library.forms import WorkForm, form_held, form_of, made_to_hang_first

PAINTING, SCULPTURE, BUILT, STAINED_GLASS_WINDOW = "Q3305213", "Q860861", "Q811979", "Q21061279"
OIL, CANVAS, BRONZE, STEEL, WOOD = "Q296955", "Q12321255", "Q34095", "Q11427", "Q287"
VISUAL_ARTWORK = "Q4502142"


@pytest.mark.parametrize(
    ("said", "form"),
    [
        pytest.param({PAINTING, VISUAL_ARTWORK, OIL, CANVAS}, WorkForm.PICTURE, id="a painting"),
        pytest.param({SCULPTURE, VISUAL_ARTWORK, BRONZE}, WorkForm.OBJECT, id="a bronze"),
        pytest.param({BUILT}, WorkForm.OBJECT, id="a chapel"),
        # A sculpture somebody painted in oils is still a sculpture.
        pytest.param({SCULPTURE, OIL}, WorkForm.OBJECT, id="a painted sculpture"),
        pytest.param({STAINED_GLASS_WINDOW, BUILT}, WorkForm.PICTURE, id="a window is built and is a picture"),
        pytest.param({OIL, CANVAS}, WorkForm.PICTURE, id="only a work of art, in oil on canvas"),
        pytest.param({STEEL}, WorkForm.OBJECT, id="only a work of art, in steel"),
        pytest.param({STEEL, "Q207849"}, WorkForm.OBJECT, id="only a work of art, in painted steel"),
        # A panel is wood, and so is a carving.
        pytest.param({WOOD}, WorkForm.UNSAID, id="only a work of art, in wood"),
        pytest.param({VISUAL_ARTWORK}, WorkForm.UNSAID, id="only a work of art"),
        pytest.param(set(), WorkForm.UNSAID, id="nothing said"),
    ],
)
def test_a_works_form_is_read_from_what_it_is_and_then_from_what_it_is_made_of(said, form):
    assert form_of(said) is form


@pytest.mark.parametrize(
    ("medium", "kinds", "form"),
    [
        ("Oil on canvas", [], WorkForm.PICTURE),
        ("Bronze, cast 1961", [], WorkForm.OBJECT),
        # The household's own label is read before what the registry recorded.
        ("Oil on canvas", [SCULPTURE], WorkForm.PICTURE),
        (None, [SCULPTURE], WorkForm.OBJECT),
        ("mixed media", [PAINTING], WorkForm.PICTURE),
        (None, [], WorkForm.UNSAID),
    ],
)
def test_a_held_works_form_is_read_from_its_label_and_then_from_its_topics(medium, kinds, form):
    assert form_held(medium, kinds) is form


def test_the_wanted_form_comes_first_the_unsaid_next_and_each_keeps_its_order():
    works = [
        an_entry(qid, qid, form=form)
        for qid, form in (
            ("Q1", WorkForm.OBJECT),
            ("Q2", WorkForm.UNSAID),
            ("Q3", WorkForm.PICTURE),
            ("Q4", WorkForm.OBJECT),
            ("Q5", WorkForm.PICTURE),
        )
    ]

    assert [work.qid for work in made_to_hang_first(works)] == ["Q3", "Q5", "Q2", "Q1", "Q4"]
    assert [work.qid for work in made_to_hang_first(works, wanted=WorkForm.OBJECT)] == ["Q1", "Q4", "Q2", "Q3", "Q5"]

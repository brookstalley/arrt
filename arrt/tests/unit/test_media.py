"""What a museum's sentence about a medium says the work was made with (`library/media.py`)."""

import pytest

from arrt.library.media import called, makings


@pytest.mark.parametrize(
    ("medium", "made_with"),
    [
        ("Oil on canvas", ("Oil on canvas",)),
        ("oil and encaustic on canvas", ("Oil on canvas", "Encaustic")),
        ("Oil on canvas, seven joined panels", ("Oil on canvas",)),
        ("Oil on linen canvas", ("Oil on canvas",)),
        ("Oil on oak panel", ("Oil on panel",)),
        ("Tempera on panel", ("Tempera",)),
        ("Watercolor with graphite on ivory wove paper", ("Watercolor", "Graphite")),
        ("Watercolour", ("Watercolor",)),
        ("Color screenprint on aluminum panel", ("Screenprint",)),
        # Every print is ink on paper, so of a print it is not said.
        ("Woodblock print; ink and color on paper", ("Woodcut",)),
        ("Gelatin silver print", ("Photograph",)),
        ("Pen and brown ink on laid paper", ("Ink",)),
        ("Glazed earthenware", ("Ceramic",)),
        # What stands over it or around it is not what it is made with.
        ("Oil on canvas (framed under glass)", ("Oil on canvas",)),
        ("Lithograph under glass", ("Lithograph",)),
        # A word inside another, and words that say nothing known.
        ("Pigment on inkjet paper", ()),
        ("Mixed media", ()),
        ("Oil paint", ()),
        ("", ()),
        (None, ()),
    ],
)
def test_a_medium_is_read_for_what_it_says_and_no_more(medium, made_with):
    assert makings(medium) == made_with


@pytest.mark.parametrize(
    ("medium", "names"),
    [
        ("Oil on canvas", ("Painting",)),
        ("Oil on hardboard", ("Painting",)),
        ("Watercolor with graphite on ivory wove paper", ("Painting", "Drawing")),
        ("Etching and aquatint", ("Print",)),
        ("serigraphy", ("Print",)),
        ("Gelatin silver print", ("Photograph",)),
        ("Bronze, stone, and wood", ("Sculpture",)),
        # Painted plaster is no painting, and neither is a foil.
        ("Plaster, ink, and latex paint", ()),
        ("Gold foil", ()),
        (None, ()),
    ],
)
def test_a_work_is_called_what_a_person_calls_it(medium, names):
    assert called(medium) == names

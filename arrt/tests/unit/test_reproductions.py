"""Whether a file shows the work, by its type and its name (`library/reproductions.py`)."""

import pytest

from arrt.library.reproductions import shows_the_work


@pytest.mark.parametrize(
    ("file", "title"),
    [
        ("Three Flags.svg", "Three Flags"),
        ("Black-fire-i-mock-up.png", "Black Fire I"),
        ("Black_Fire_I_(mockup).jpg", "Black Fire I"),
        ("Guernica diagram.png", "Guernica"),
        ("Schematic of The Large Glass.PNG", "The Large Glass"),
        ("Catalogue raisonné.pdf", "The Magpie"),
        ("Installation.webm", "Video Flag"),
    ],
)
def test_a_drawing_a_plan_or_a_model_of_a_work_is_not_the_work(file, title):
    assert not shows_the_work(file, title)


@pytest.mark.parametrize(
    ("file", "title"),
    [
        ("Claude Monet - The Magpie - Google Art Project.jpg", "The Magpie"),
        ("Scan of the plate.TIF", "The Great Wave"),
        ("Claude Joseph Vernet, A Storm in the Sea.gif", "A Storm at Sea"),
        ("Map - Jasper Johns.jpg", "Map"),
        ("France, 18th century - Diagram for Horse's Bit - 1927.294 - Cleveland Museum of Art.jpg", "Diagram for Horse's Bit"),
        ("Klee, Diagram of a Garden.jpg", "Diagram of a garden"),
        # A work's own title in another language says nothing of its file's words, and these words are works.
        ("Sketch for Composition VII.jpg", "Composition VII"),
        ("Study after Velázquez.jpg", "Innocent X"),
        # In the middle of its name the word describes the sheet, which is the work.
        ("Leonardo da Vinci - RCIN 919114, Recto Diagram of the spine, nerves, vessels, etc..jpg", "Anatomical Study"),
        # The word is only part of another.
        ("Diagrammatica.jpg", "Something else"),
        ("The Magpie.jpg", None),
    ],
)
def test_a_photograph_or_a_scan_of_it_is(file, title):
    assert shows_the_work(file, title)

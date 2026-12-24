"""Whether a file shows the work, by its type and its name (`library/reproductions.py`)."""

import pytest

from arrt.library.reproductions import MURAL, PHOTOGRAPH, POSTAGE_STAMP, may_be_something_else, shows_the_work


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


#: The categories Commons had each of these files in on 2026-12-24, as Wikidata named the file for the work.
@pytest.mark.parametrize(
    ("title", "categories"),
    [
        ("Guernica", ["Mural Guernica, Gernika"]),
        ("Women of Algiers, O version", ["2023 in Málaga", "Murals in Málaga", "Works by Pablo Picasso"]),
        ("Marilyn Diptyque", ["1953 black and white portrait photographs of women", "20th Century Fox publicity photos"]),
        ("Whaam!", ["1967 black and white portrait photographs of men", "Whaam!"]),
        ("The Frieze of Life", ["1900s self-portrait photographs", "Self-portraits by Edvard Munch"]),
        ("Drowning Girl", ["Details of paintings", "Roy Lichtenstein"]),
        ("Over Vitebsk", ["1993 stamps of Belarus", "Marc Chagall on stamps"]),
        ("Portrait of Vincent Nubiola", ["QRpedia codes at Fundació Joan Miró"]),
        ("Personnage cueillant des fleurs", ["Museum visitors in France", "Works by Pablo Picasso"]),
        ("The Problem We All Live With", ["Barack Obama at the White House in 2011", "The Problem We All Live With"]),
    ],
)
def test_a_photograph_filed_under_something_else_may_not_be_the_work(title, categories):
    assert may_be_something_else(categories, title=title, kinds={"Q3305213"})


@pytest.mark.parametrize(
    ("title", "categories", "kinds"),
    [
        ("Nighthawks", ["1942 paintings", "Nighthawks (Hopper)", "Night in art"], {"Q3305213"}),
        ("The History of Mexico", ["Murals in the Palacio Nacional (Mexico)"], {"Q3305213", MURAL}),
        ("Freeing of the Slaves", ["Murals by John Steuart Curry", "Murals in Madison, Wisconsin"], {"Q3305213"}),
        ("The Riveter (mural study, Bronx)", ["United States Post Office (Bronx Central Annex) murals"], {"Q3305213"}),
        ("Migrant Mother", ["1936 portrait photographs", "Photographs of women"], {PHOTOGRAPH}),
        ("Penny Black", ["1840 stamps of the United Kingdom"], {POSTAGE_STAMP}),
        # The painting's own subject, and where it was shown.
        ("Inger on the Beach", ["People at the beach in 1889"], {"Q3305213"}),
        ("Red Square", ["Works shown at the Last Futurist Exhibition of Paintings 0,10"], {"Q3305213"}),
        ("Untitled", [], {"Q3305213"}),
    ],
)
def test_a_work_filed_under_what_it_is_is_not_doubted(title, categories, kinds):
    assert not may_be_something_else(categories, title=title, kinds=kinds)

"""What Wikidata is sure of about a work and a person: the facts a label may print, and the ones left empty.

Each row here has the shape the service answered on 2026-12-23 (the Mona Lisa,
*Girl with a Pearl Earring*, *The Starry Night*, Vermeer, Picasso), changed by
hand to the case under test. A fact is written into the library and stays, so
what matters most is each answer that must come to nothing.
"""

import httpx
import pytest

from arrt.library.forms import WorkForm
from arrt.library.registry import RegistryPersonFacts, RegistryUnavailable, RegistryWorkFacts
from arrt.library.registry.wikidata import WikidataRegistry

OIL, CANVAS, TEMPERA, GOLD = "Q296955", "Q12321255", "Q175166", "Q929186"
CIRCA, PRESUMABLY = "Q5727902", "Q18122778"

#: Wikidata's precisions: a day, a year, a decade and a century.
DAY, YEAR, DECADE, CENTURY = "11", "9", "8", "7"


def _uri(qid: str) -> dict:
    return {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}


def _known(**also) -> dict:
    """The one row of what the work has one of."""
    return {"links": {"value": "40"}, **{name: {"value": value} for name, value in also.items()}}


def _dated(year: int, precision: str = YEAR, *, statement: str = "s1", certainty=None, start=None, end=None) -> dict:
    row = {"dated": _uri(statement), "time": {"value": f"{year}-01-01T00:00:00Z"}, "precision": {"value": precision}}
    if certainty is not None:
        row["certainty"] = _uri(certainty)
    for name, bound in (("from", start), ("to", end)):
        if bound is not None:
            row[name] = {"value": f"{bound[0]}-01-01T00:00:00Z"}
            row[f"{name}Precision"] = {"value": bound[1]}
    return row


def _material(qid: str, name: str, *, support: bool = False) -> dict:
    return {"material": _uri(qid), "materialLabel": {"value": name}, "support": {"value": "true" if support else "false"}}


def _asking(*rows: dict) -> WikidataRegistry:
    def handler(_request):
        return httpx.Response(200, json={"results": {"bindings": list(rows)}})

    return WikidataRegistry(user_agent="arrt test", client=httpx.Client(transport=httpx.MockTransport(handler)))


def _work(*rows: dict) -> RegistryWorkFacts:
    facts = _asking(_known(), *rows).work_facts("Q1")
    assert facts is not None
    return facts


def test_a_work_the_registry_knows_well_is_dated_made_and_measured():
    rows = (
        _known(article="The Starry Night", height="0.737", width="0.921", bornYear="1853", diedYear="1890"),
        _dated(1889),
        _material(OIL, "oil paint"),
        _material(CANVAS, "canvas", support=True),
    )

    assert _asking(*rows).work_facts("Q45585") == RegistryWorkFacts(
        year=1889, materials=("oil paint",), supports=("canvas",), height_cm=73.7, width_cm=92.1, article="The Starry Night"
    )


@pytest.mark.parametrize(
    ("said", "form"), [("Q860861", WorkForm.OBJECT), ("Q3305213", WorkForm.PICTURE), (None, WorkForm.UNSAID)]
)
def test_whether_it_is_a_picture_or_stands_in_a_room_is_read_with_its_size(said, form):
    also = {} if said is None else {"said": f"http://www.wikidata.org/entity/{said}"}

    assert _asking(_known(height="1.8", width="0.98", **also)).work_facts("Q1").form is form


def test_an_item_the_registry_does_not_have_has_no_facts():
    assert _asking().work_facts("Q1") is None
    assert _asking().person_facts("Q1") is None


@pytest.mark.parametrize(
    ("rows", "made"),
    [
        ([_dated(1889, DAY)], (1889, None, False)),
        ([_dated(1665, certainty=CIRCA)], (1665, None, True)),
        ([_dated(1500, DECADE, start=(1503, YEAR), end=(1506, YEAR))], (1503, 1506, False)),
        ([_dated(1500, DECADE, start=(1503, YEAR), end=(1503, YEAR))], (1503, None, False)),
        ([_dated(1889, statement="s1"), _dated(1889, DAY, statement="s2")], (1889, None, False)),
        ([_dated(1880, DECADE, statement="s1"), _dated(1889, statement="s2")], (1889, None, False)),
        # Magritte's *The Lovers*: two sources, two years, and every page of the app already says the earlier.
        ([_dated(1930, statement="s1"), _dated(1928, statement="s2")], (1928, None, False)),
        # *Broadway Boogie Woogie*: one says when it was begun, the other when it was begun and finished.
        (
            [_dated(1942, statement="s1"), _dated(1942, statement="s2", start=(1942, YEAR), end=(1943, YEAR))],
            (1942, 1943, False),
        ),
        (
            [_dated(1888, statement="s1"), _dated(1885, statement="s2", start=(1885, YEAR), end=(1890, YEAR))],
            (1885, 1890, False),
        ),
        ([_dated(1889, statement="s1"), _dated(1889, statement="s2", certainty=CIRCA)], (1889, None, True)),
    ],
    ids=[
        "a-day",
        "circa",
        "bounded",
        "bounds-meeting",
        "two-that-agree",
        "a-decade-beside-a-year",
        "two-that-differ",
        "a-year-and-the-span-it-begins",
        "a-year-inside-a-span",
        "sure-and-not-sure",
    ],
)
def test_a_year_the_registry_is_sure_of_is_given(rows, made):
    facts = _work(*rows)

    assert (facts.year, facts.year_to, facts.circa) == made


@pytest.mark.parametrize(
    "rows",
    [
        [_dated(1880, DECADE)],
        [_dated(1801, CENTURY)],
        [_dated(1889, certainty=PRESUMABLY)],
        [_dated(1889, start=(1885, YEAR))],
        [_dated(1889, start=(1885, YEAR), end=(1890, DECADE))],
        [_dated(1889, start=(1890, YEAR), end=(1885, YEAR))],
        [_dated(1889, start=(1885, YEAR), end=(1890, YEAR)), _dated(1889, start=(1886, YEAR), end=(1890, YEAR))],
        [{**_dated(1889), "time": {"value": "-0050-01-01T00:00:00Z"}}],
        [{**_dated(1889), "time": {"type": "bnode", "value": "t12345"}}],
    ],
    ids=[
        "a-decade",
        "a-century",
        "presumably",
        "one-bound",
        "a-bound-to-the-decade",
        "bounds-reversed",
        "two-starts",
        "before-the-common-era",
        "unknown",
    ],
)
def test_a_year_the_registry_is_not_sure_of_is_no_year(rows):
    facts = _work(*rows)

    assert (facts.year, facts.year_to, facts.circa) == (None, None, False)


def test_the_year_kept_is_the_year_every_list_shows():
    """A work lost its year on the way into a collection: its page said 1928, and once kept it said nothing."""
    rows = [
        {"work": _uri("Q3230453"), "workLabel": {"value": "The Lovers"}, "links": {"value": "9"}, "year": {"value": "1930"}},
        {"work": _uri("Q3230453"), "workLabel": {"value": "The Lovers"}, "links": {"value": "9"}, "year": {"value": "1928"}},
    ]
    shown = _asking(*rows).work("Q3230453")

    kept = _asking(_known(), _dated(1930, statement="s1"), _dated(1928, statement="s2")).work_facts("Q3230453")

    assert (shown.year, kept.year) == (1928, 1928)


def test_of_two_years_the_one_its_maker_could_have_made_it_in_is_the_year():
    rows = (
        _known(bornYear="1480", diedYear="1541"),
        _dated(1305, statement="s1"),
        _dated(1505, statement="s2"),
    )

    assert _asking(*rows).work_facts("Q1").year == 1505


def test_a_year_outside_its_makers_life_is_no_year():
    """An acquisition date typed as the inception, which is what a wrong one usually is."""
    rows = _known(bornYear="1632", diedYear="1675"), _dated(1881)

    assert _asking(*rows).work_facts("Q1").year is None


@pytest.mark.parametrize(
    ("rows", "materials", "supports"),
    [
        ([_material(OIL, "oil paint"), _material(CANVAS, "canvas")], ("oil paint",), ("canvas",)),
        ([_material(GOLD, "gold"), _material(TEMPERA, "tempera")], ("gold", "tempera"), ()),
        ([_material(CANVAS, "canvas", support=True)], (), ()),
        ([_material(OIL, "oil paint"), _material("Q77", "Q77")], (), ()),
    ],
    ids=["a-support-nobody-marked", "two-and-no-support", "a-support-alone", "one-with-no-name"],
)
def test_materials_are_told_from_what_they_are_on(rows, materials, supports):
    facts = _work(*rows)

    assert (facts.materials, facts.supports) == (materials, supports)


def test_its_picture_is_named_so_that_its_size_can_be_checked_against_it():
    """The first by name of those that show it, as the work's page has it: a drawing of the hang is not one."""
    files = "http://commons.wikimedia.org/wiki/Special:FilePath/"
    rows = (_known(image=f"{files}{name}") for name in ("Swans.jpg", "Elephants.jpg", "Diagram.svg"))

    assert _asking(*rows).work_facts("Q1").image == "https://commons.wikimedia.org/wiki/Special:FilePath/Elephants.jpg"


def test_an_article_with_two_titles_is_not_one_article():
    assert _asking(_known(article="One"), _known(article="Another")).work_facts("Q1").article is None


# -- a person ----------------------------------------------------------------------------


def _person(*rows: dict) -> RegistryPersonFacts:
    facts = _asking(_known(), *rows).person_facts("Q1")
    assert facts is not None
    return facts


def _citizen(country: str, *words: str) -> list[dict]:
    return [{"country": _uri(country), "demonym": {"value": word}} for word in words] or [{"country": _uri(country)}]


def test_a_person_the_registry_knows_well_has_a_life_and_a_nationality():
    rows = [{"born": {"value": "1632"}}, {"died": {"value": "1675"}}, *_citizen("Q170072", "Dutch")]

    assert _person(*rows) == RegistryPersonFacts(born=1632, died=1675, nationality="Dutch")


@pytest.mark.parametrize(
    ("words", "nationality"),
    [
        (("Dane", "Danish"), "Danish"),
        (("Briton", "British"), "British"),
        (("Frenchman", "French", "Frenchwoman"), "French"),
        (("German",), "German"),
        (("Swiss",), "Swiss"),
        (("Argentine", "Argentinian", "Argentinean"), None),
        ((), None),
    ],
)
def test_a_nationality_is_the_word_that_describes_and_not_the_one_that_names_a_person(words, nationality):
    assert _person(*_citizen("Q35", *words)).nationality == nationality


def test_a_citizen_of_two_countries_has_no_one_nationality_unless_both_say_the_same():
    assert _person(*_citizen("Q30", "American"), *_citizen("Q34266", "Russian")).nationality is None
    assert _person(*_citizen("Q30", "American"), *_citizen("Q34266")).nationality is None
    assert _person(*_citizen("Q55", "Dutch"), *_citizen("Q170072", "Dutch")).nationality == "Dutch"


def test_two_years_of_birth_are_none_and_a_life_that_ends_before_it_began_is_no_life():
    assert _person({"born": {"value": "1525"}}, {"born": {"value": "1530"}}, {"died": {"value": "1569"}}) == RegistryPersonFacts(
        died=1569
    )
    assert _person({"born": {"value": "1890"}}, {"died": {"value": "1853"}}) == RegistryPersonFacts()


def test_an_outage_is_never_an_answer():
    def handler(_request):
        return httpx.Response(503)

    down = WikidataRegistry(user_agent="arrt test", client=httpx.Client(transport=httpx.MockTransport(handler)))

    with pytest.raises(RegistryUnavailable):
        down.work_facts("Q1")
    with pytest.raises(RegistryUnavailable):
        down.person_facts("Q1")


def test_nothing_but_an_item_is_put_in_a_query():
    with pytest.raises(ValueError, match="not a Wikidata item id"):
        _asking().work_facts("Q1 } UNION { ?x ?y ?z")
    with pytest.raises(ValueError, match="not a Wikidata item id"):
        _asking().person_facts("Q1 } UNION { ?x ?y ?z")

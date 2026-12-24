"""The years a work's free-text date states, and what may be said of a work from them.

The strings are the ones museums really send: the sample library's and those in
this suite's museum fixtures, each read by hand. The property tests build dates
from years, so what the reader should answer is known before it is asked.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from arrt.library.dates import StatedDate, stated_date

property_test = pytest.mark.uncacheable(
    "hypothesis reads the clock and random numbers itself, and its search is what the test is for"
)

#: (the source's words, first year, last year, whether it is exact)
STATED = [
    ("1931", 1931, 1931, True),
    ("c. 1834", 1834, 1834, False),
    ("c.1834", 1834, 1834, False),
    ("ca. 1480", 1480, 1480, False),
    ("vers 1892", 1892, 1892, False),
    ("1921/33", 1921, 1933, True),
    ("1974/75", 1974, 1975, True),
    ("1967/1969", 1967, 1969, True),
    ("c. 1665", 1665, 1665, False),
    ("1503–1506", 1503, 1506, True),
    ("1884–86", 1884, 1886, True),
    ("1913–14", 1913, 1914, True),
    ("1888-89", 1888, 1889, True),
    ("1650-5", 1650, 1655, True),
    ("1867 - 1872", 1867, 1872, True),
    ("1884–86, border added 1888–89", 1884, 1886, True),
    ("1919/20 (base c. 1922)", 1919, 1920, True),
    ("1912 (removed 1967)", 1912, 1912, True),
    ("1969, printed 1985", 1969, 1969, True),
    ("1898, 1900", 1898, 1900, True),
    ("100 BCE–500 CE", -100, 500, True),
    ("300–100 BCE", -300, -100, True),
    ("27–14 BCE", -27, -14, True),
    ("27 BCE–14 CE", -27, 14, True),
    ("ca. 2500 B.C.E.", -2500, -2500, False),
    ("1500 B.C.", -1500, -1500, True),
    ("A.D. 79", 79, 79, True),
    ("Dynasty 18, ca. 1550–1295 BCE", -1550, -1295, False),
    ("January-February 1912", 1912, 1912, True),
    ("28 November 1823", 1823, 1823, True),
    ("January 5, 1912", 1912, 1912, True),
    ("1820 August", 1820, 1820, True),
    ("04/10/1823", 1823, 1823, True),
    ("1889-12-03", 1889, 1889, True),
    ("18 décembre 1935 - 15 mars 1936", 1935, 1936, True),
    ("1880s", 1880, 1889, True),
    ("early 1880s", 1880, 1889, False),
    # The century as likely as the decade, so it is said to be neither.
    ("1800s", 1800, 1899, True),
    ("between 1870 and 1880", 1870, 1880, False),
    ("1650 (?)", 1650, 1650, False),
    # A cataloguer's own date, which the work does not bear.
    ("[1890]", 1890, 1890, False),
    ("(1890)", 1890, 1890, True),
    # A word nobody taught the reader never makes a date certain.
    ("begun 1503", 1503, 1503, False),
    # An end that runs backwards is not one.
    ("1889-12", 1889, 1889, False),
]


@pytest.mark.parametrize(("text", "first", "last", "exact"), STATED, ids=[row[0] for row in STATED])
def test_a_date_is_read_as_its_source_wrote_it(text, first, last, exact):
    assert stated_date(text) == StatedDate(first=first, last=last, exact=exact)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "n.d.",
        "undated",
        # A century is not a year, and choosing one for it would be a guess.
        "19th century",
        "mid-19th century",
        "3rd century BCE",
        "late 5th c. BC",
        "17e siècle",
        # The years are the period's, not the work's.
        "Edo period (1615–1868)",
        # Neither an inventory number nor a picture's size is a date.
        "12345",
        "2517x4000",
        "0",
    ],
)
def test_a_text_that_states_no_year_has_none(text):
    assert stated_date(text) is None


@pytest.mark.parametrize(
    ("text", "year"),
    [("1931", 1931), ("c. 1931", None), ("1921/33", None), ("1880s", None), ("1912 (removed 1967)", 1912), ("1500 BCE", -1500)],
)
def test_one_certain_year_is_said_only_of_a_date_that_states_one(text, year):
    stated = stated_date(text)
    assert stated is not None
    assert stated.single_year == year


@pytest.mark.parametrize(
    ("text", "decade"),
    [
        ("1931", 1930),
        ("1880s", 1880),
        ("1913–14", 1910),
        ("1888–91", None),
        ("1800s", None),
        ("c. 1931", None),
        ("100 BCE", None),
        ("850", None),
    ],
)
def test_a_decade_is_said_only_of_a_date_wholly_inside_it(text, decade):
    stated = stated_date(text)
    assert stated is not None
    assert stated.decade == decade


years = st.integers(min_value=1000, max_value=2099)
HEDGES = ("c. ", "ca. ", "circa ", "about ", "before ", "after ", "vers ", "possibly ")
DASHES = ("-", "–", "/", " - ", " – ", " to ")


@property_test
@given(year=years, hedge=st.sampled_from(["", *HEDGES]))
def test_any_year_is_read_and_a_hedge_never_reads_as_certain(year, hedge):
    assert stated_date(f"{hedge}{year}") == StatedDate(first=year, last=year, exact=not hedge)


@property_test
@given(first=years, length=st.integers(min_value=1, max_value=99), dash=st.sampled_from(DASHES), short=st.booleans())
def test_any_span_is_read_whole_however_its_end_is_written(first, length, dash, short):
    last = first + length
    if last > 2099 or (short and (first // 100 != last // 100 or dash == " to ")):
        return
    end = f"{last % 100:02}" if short else str(last)
    assert stated_date(f"{first}{dash}{end}") == StatedDate(first=first, last=last, exact=True)


@property_test
@given(year=st.integers(min_value=1, max_value=4000), era=st.sampled_from(["BCE", "BC", "B.C.", "B.C.E.", " b.c."]))
def test_any_year_before_the_era_is_negative(year, era):
    assert stated_date(f"{year} {era}") == StatedDate(first=-year, last=-year, exact=True)


@property_test
@given(st.text(max_size=80))
def test_no_text_is_refused_and_no_answer_runs_backwards(text):
    stated = stated_date(text)
    assert stated is None or (stated.first <= stated.last and stated.first != 0)


@property_test
@given(st.text(alphabet="0123456789 cC.aABCEDs-–/()[],;?'", max_size=40))
def test_every_year_answered_was_written(text):
    """The first year is one the text's own figures spell, never one worked out."""
    stated = stated_date(text)
    assert stated is None or str(abs(stated.first)) in "".join(text.split()) or f"0{abs(stated.first)}" in text

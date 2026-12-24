"""When works were made, in the words By year puts over them (`core/years.js`).

Pure functions over plain works, so they run under node (`client_modules.py`), over every
year there is: a stretch named wrong at one end of a century is seen by nobody until the
work that falls there.
"""

import pytest
from client_modules import NEEDS_NODE, answer

from arrt.library.dates import stated_date

pytestmark = NEEDS_NODE

MODULE = "core/years.js"


def works(*dates):
    """Works as the server answers them, with the year it reads from each date (`library/dates.py`)."""
    read = [(written, stated_date(written)) for written in (None if date is None else str(date) for date in dates)]
    return [{"year": None if stated is None else stated.first, "date_created": written} for written, stated in read]


def headings(*dates) -> list[str]:
    return answer(MODULE, "given.map((work) => m.stretchOf(work).words)", works(*dates))


def missing(*pairs) -> list[str | None]:
    return answer(
        MODULE,
        "given.map(([a, b]) => m.nothingBetween(m.stretchOf(a).until, m.stretchOf(b)))",
        [works(*pair) for pair in pairs],
    )


@pytest.mark.parametrize(
    ("years", "said"),
    [
        ((1810, 1819, 1935, 1999, 2021), ["1810s", "1810s", "1930s", "1990s", "2020s"]),
        # "The 1900s" is all hundred years to most people, so the first ten are said in full.
        ((1800, 1809, 1900, 2003), ["1800 to 1809", "1800 to 1809", "1900 to 1909", "2000 to 2009"]),
        # A century ends on its hundredth year, and before 1800 centuries are what there is.
        ((1799, 1701, 1700, 1501, 1500), ["18th century", "18th century", "17th century", "16th century", "15th century"]),
        (("1 CE", 100, 101, 1120, 1100), ["1st century", "1st century", "2nd century", "12th century", "11th century"]),
        (
            ("1 BCE", "100 BCE", "101 BC", "2500 B.C."),
            ["1st century BCE", "1st century BCE", "2nd century BCE", "25th century BCE"],
        ),
    ],
    ids=["decades", "a century's first ten years", "centuries", "early centuries", "before the common era"],
)
def test_a_year_stands_under_its_decade_or_its_century(years, said):
    assert headings(*years) == said


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("17th century", "17th century"),
        ("late 17th–early 18th century", "17th century"),
        ("second half of the 16th century", "16th century"),
        ("17e siècle", "17th century"),
        ("late 5th c. BC", "5th century BCE"),
        ("3rd-4th century B.C.E.", "3rd century BCE"),
        # One that could be any of ten decades is said to be no more than it is.
        ("mid-19th century", "19th century"),
        # "The 1700s" is all hundred years as likely as the first ten, so it is no decade's.
        ("1700s", "18th century"),
        ("early 1800s", "19th century"),
        # The years are a period's and not the work's, a number is no century, and one to come is a slip.
        ("Edo period (1615–1868)", "Without a year"),
        ("45th century", "Without a year"),
        ("n.d.", "Without a year"),
        (None, "Without a year"),
    ],
)
def test_a_date_that_gives_only_a_century_stands_under_it(written, said):
    assert headings(written) == [said]


@pytest.mark.parametrize(
    ("before", "after", "said"),
    [
        (1935, 1951, "Nothing from the 1940s"),
        (1935, 1960, "Nothing from the 1940s or 1950s"),
        (1935, 1975, "Nothing from 1940 to 1969"),
        (1895, 1912, "Nothing from 1900 to 1909"),
        (1450, 1650, "Nothing from the 16th century"),
        (1450, 1750, "Nothing from the 16th or 17th century"),
        (1350, 1750, "Nothing from the 15th century to the 17th century"),
        (1650, 1834, "Nothing from the 18th century to 1829"),
        ("250 BCE", "50 CE", "Nothing from the 2nd or 1st century BCE"),
        ("17th century", 1934, "Nothing from the 18th century to 1929"),
        # Any of the 19th century's decades may be where it is from, so none of them is missing.
        ("19th century", 1934, "Nothing from 1900 to 1929"),
        ("19th century", 1885, None),
        (1885, "20th century", "Nothing from the 1890s"),
        # A work begun before the years between and finished in them, or that may be from any of them.
        ("1928–35", 1948, None),
        ("1928/45", 1961, "Nothing from the 1950s"),
        ("1884–86", 1905, "Nothing from the 1890s"),
        ("between 1870 and 1890", 1905, None),
        ("late 17th–early 18th century", 1834, "Nothing from 1800 to 1829"),
        ("100 BCE–500 CE", 1834, "Nothing from the 6th century to 1829"),
        ("300–200 BCE", "AD 50", "Nothing from the 1st century BCE"),
        # A day and a month are not a year it runs to, nor is a number that runs backwards.
        ("1889-12-03", 1905, "Nothing from the 1890s"),
        # One stretch after another, and the same one, miss nothing.
        (1889, 1890, None),
        (1789, 1801, None),
        (1935, 1936, None),
        (1935, None, None),
    ],
)
def test_what_is_missing_between_two_is_told_in_a_few_words(before, after, said):
    assert missing((before, after)) == [said]


def test_every_year_is_in_one_stretch_and_no_two_neighbours_miss_anything():
    """Over every year from 3000 BCE: consecutive years are in one stretch or in two that touch,
    the stretches only ever go forward, and each is one unbroken run with a name of its own."""
    seen = answer(
        MODULE,
        """(() => {
          const faults = [], names = [];
          let last = null;
          for (let year = -3000; year <= 2100; year += 1) {
            if (year === 0) continue;
            const here = m.stretchOf({ year });
            if (last && (here.at < last.at || m.nothingBetween(last.until, here))) faults.push(year);
            if (!last || last.words !== here.words) names.push(here.words);
            last = here;
          }
          return { faults, names };
        })()""",
    )
    assert seen["faults"] == []
    assert len(seen["names"]) == 30 + 18 + 31, "a stretch is missing"
    assert len(set(seen["names"])) == len(seen["names"]), "two stretches share a name"


def test_works_are_told_in_order_with_the_century_before_its_years():
    given = works(1934, None, 1601, "19th century", 1885, "17th century", 1650, "Edo period", 1802)
    told = answer(MODULE, "m.chronological(given).map((work) => work.date_created)", given)

    assert told == ["17th century", "1601", "1650", "19th century", "1802", "1885", "1934", None, "Edo period"]


def test_a_century_s_own_heading_is_not_broken_by_the_years_it_begins_with():
    """1800 is a year of the 1800s; the works of either are together, the century's first."""
    given = works(1800, "1800s", 1801, "19th century", "early 1800s", 1800)
    told = answer(MODULE, "m.chronological(given).map((work) => m.stretchOf(work).words)", given)

    assert told == ["19th century"] * 3 + ["1800 to 1809"] * 3

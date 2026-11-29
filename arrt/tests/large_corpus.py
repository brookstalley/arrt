"""The thousands-scale corpus the search and facet tests run against, frozen as data.

**The corpus is a set of files, not a random stream.** It was generated once by the code in
this module, from a seeded `random.Random`, and committed under
`fixtures/large_corpus/`, so a test reads it and draws nothing at test time: its result
depends on the files alone, which is what lets testament reuse it. The bytes are the corpus
the earlier latency measurements were taken on (`tools/search_latency.py`): the draws are
unchanged and in the same order, and `tests/integration/test_large_corpus.py` regenerates each
file from its seed and compares.

**To rebuild it deliberately** (a table below changed, or a size is wanted that has no file):

    cd arrt
    uv run python tests/large_corpus.py            # every size the suite uses
    uv run python tests/large_corpus.py 8000       # one more size, at the default seed
    uv run python tests/large_corpus.py 8000 --seed 7

Rebuilding changes the corpus every test that reads it sees, so the corpus's own tests
(`test_large_corpus.py`) and the figures a comment quotes (artist counts, distinct titles) are
re-read afterwards.

**What a file holds.** The first line names the corpus and its seed and size. The second is the
tables its draws index into, copied from this module, so a file says what its numbers mean and
a later edit to a table here shows as a file that no longer matches its seed rather than as a
silently different corpus. Then one line per artist, `[name, nationality, born, died]`, and one
line per work, thirteen integers: opener, closer, how the title is told apart (0 plain, 1 placed,
2 numbered), the place or numeral that does it, the artist (-1 for none), the movement, the
year, the medium, the two dimensions, the subject (within the movement's), the place the
description names, and the clause.
"""

import argparse
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

#: The command a file names as the one that rebuilds it, so a file says how to regenerate itself.
REBUILD: Final = "cd arrt && uv run python tests/large_corpus.py"

FROZEN: Final = Path(__file__).resolve().parent / "fixtures" / "large_corpus"

# -- a thousands-scale corpus, for measuring text search -------------------
#
# Whether text search needs SQLite FTS5 or whether a `LIKE` scan suffices is an
# empirical question, and the real collection cannot answer it: it holds tens of
# works, where the two strategies are indistinguishable, and thousands is where
# they diverge. This is a corpus at that scale, so the measurement has something
# to run against.

#: Fixed so a latency number measured today is comparable to one measured
#: later against the same fixture. Arbitrary otherwise — the date it was written.
_LARGE_CORPUS_SEED: Final = 20260812

#: Thousands rather than hundreds, for the reason in the section comment above:
#: this is the scale at which a full scan and an index stop looking alike.
_LARGE_CORPUS_SIZE: Final = 4000

# Given names and surnames drawn independently and recombined, the way the
# interface prototype's own mock corpus builds its cast — broad enough that a
# name never reads as a placeholder, narrow enough that the same surname
# recurs, which is what makes an artist facet worth testing.
_GIVEN_NAMES: Final = (
    "Ada", "Bruno", "Celeste", "Dmitri", "Elin", "Fabien", "Greta", "Hugo",
    "Ines", "Jasper", "Karin", "Lucien", "Mira", "Nils", "Odile", "Piet",
    "Quilla", "Rune", "Sanne", "Tobias", "Ulla", "Viggo", "Wren", "Yusuf",
    "Zofia", "Amara", "Emil", "Noor",
)  # fmt: skip
_SURNAMES: Final = (
    "Aldery", "Bhatt", "Corvino", "Dessane", "Elmqvist", "Faron", "Grieve",
    "Halloran", "Iversen", "Jannot", "Kestrel", "Lindqvist", "Marchetti",
    "Novak", "Oyelaran", "Pemberton", "Quintana", "Rasmussen", "Sablon",
    "Thorne", "Ueda", "Vasquez", "Whitlock", "Ximenes", "Yarrow", "Zeller",
    "Ferreira", "Okonkwo", "Delacroix-Mbeki", "Sandoval", "Ravensworth",
    "Ito", "Lindgren", "Achebe", "Bergstrom", "Cortez", "Dumitrescu", "Eriksen",
)  # fmt: skip
_NATIONALITIES: Final = (
    "American", "French", "Dutch", "Italian", "Spanish", "German",
    "Japanese", "British", "Mexican", "Brazilian", "Nigerian", "Danish",
    "Polish", "Russian", "Indian", "Korean",
)  # fmt: skip

# Title fragments, recombined the same way — an opener drawn from `_OPENERS`
# and a closer from `_CLOSERS`, with the closer parenthesised when the opener
# ends in an open paren. Deliberately uneven lengths, so a corpus of these
# is not a corpus of "Work 0001": some titles are one word, some run a clause.
_OPENERS: Final = (
    "Study for", "Interior with", "Nocturne in", "Approach to", "Field of",
    "Notes on", "The Weight of", "Passage,", "Untitled (", "Variations on",
    "Evening at", "Composition with", "Ground and", "After the", "Small",
    "Late", "The Second", "Toward",
)  # fmt: skip
_CLOSERS: Final = (
    "Red Ground", "Still Water", "Four Windows", "the Quarry", "Cold Light",
    "a Folded Map", "Salt", "Blue Hour", "Two Figures", "the Harbour",
    "Green Shade", "Dry Grass", "the Long Room", "Snow", "Iron", "Paper",
    "the North Wall", "Amber",
)  # fmt: skip

# Movement -> (year range it was painted in, subjects it covers). A movement
# implies an era and a set of plausible subjects, so generating them together
# is what keeps a synthetic description from reading as "Colour Field, 1700s"
# — a combination the real world does not offer either.
_MOVEMENTS: Final = (
    ("Baroque", (1600, 1750), ("Portrait", "Interior", "Figure", "Architecture", "Still life")),
    ("Rococo", (1700, 1780), ("Portrait", "Interior", "Figure")),
    ("Romanticism", (1800, 1850), ("Landscape", "Seascape", "Figure")),
    ("Realism", (1840, 1880), ("Figure", "Interior", "Landscape")),
    ("Impressionism", (1870, 1900), ("Landscape", "Seascape", "Interior", "Figure")),
    ("Post-Impressionism", (1885, 1910), ("Landscape", "Still life", "Portrait")),
    ("Art Nouveau", (1890, 1910), ("Portrait", "Architecture", "Figure")),
    ("Expressionism", (1905, 1935), ("Figure", "Portrait", "Urban")),
    ("Cubism", (1907, 1930), ("Still life", "Figure", "Portrait")),
    ("Constructivism", (1913, 1935), ("Non-objective", "Architecture")),
    ("Surrealism", (1924, 1965), ("Figure", "Landscape", "Interior")),
    ("Abstract Expressionism", (1943, 1965), ("Non-objective",)),
    ("Colour Field", (1950, 1970), ("Non-objective",)),
    ("Pop Art", (1955, 1975), ("Urban", "Still life", "Portrait")),
    ("Minimalism", (1960, 1975), ("Non-objective", "Architecture")),
    ("Photorealism", (1968, 1985), ("Urban", "Portrait", "Interior")),
    ("Street Art", (1980, 2010), ("Urban", "Figure")),
)  # fmt: skip

_MEDIA: Final = (
    "Oil on canvas", "Oil on panel", "Gouache on paper", "Watercolor on paper",
    "Tempera on panel", "Etching on paper", "Lithograph", "Acrylic on canvas",
    "Ink and wash on paper", "Woodblock print", "Charcoal on paper",
    "Mixed media on canvas",
)  # fmt: skip

# Places and clauses exist to make titles and descriptions DISTINCT, which is
# the property the measurement this corpus serves actually turns on. An opener
# crossed with a closer alone gives 324 combinations, so 4,000 works carried
# 324 titles and every one of them was shared with about a dozen others. A full
# scan pays for every row whatever it is asked and an index pays in proportion
# to what matches, so the two only diverge where something selective can be
# asked for — and that corpus offered nothing selective at all. It would have
# looked like evidence and been none.
#
# Crossing in a place or a variant number takes distinct titles from 8.1% of
# the corpus to 63.6%, and distinct descriptions to 90.5% (measured at the
# defaults, 2026-08-12; the test module pins the property so this comment
# cannot quietly stop being true). That is also the shape of a real catalogue:
# mostly distinct titles, with families of variants sharing one.
#
# Individual words stay common on purpose — "Ground" is in a tenth of these
# titles, and "Untitled" is in a comparable share of any real collection.
_PLACES: Final = (
    "Ostend", "Vallauris", "Skagen", "Arles", "Deia", "Hakone", "Cadaques",
    "Anghiari", "Sintra", "Dungeness", "Marfa", "Roussillon", "Giverny",
    "Zaanse", "Cassis", "Orta", "Kinsale", "Trieste", "Bruges", "Aalborg",
    "Uzes", "Hydra", "Pienza", "Rye", "Whitby", "Nida", "Setubal", "Kotor",
)  # fmt: skip

_DESCRIPTION_CLAUSES: Final = (
    "Acquired from the artist's estate.", "One of a set of four.",
    "Exhibited once, then privately held.", "Painted from a preparatory drawing.",
    "The artist's own frame survives.", "Signed on the reverse.",
    "A second version hangs elsewhere.", "Left unvarnished.",
    "Reworked some years after the first sitting.", "Never publicly shown.",
    "Held in the same family since acquisition.", "Restored twice.",
    "The only work of its size in the group.", "Titled by a later hand.",
    "Companion to a lost pendant.", "Bears an unread collector's mark.",
)  # fmt: skip

#: Roman numerals for the variant-numbered titles, the way a real catalogue
#: distinguishes works an artist gave the same name to.
_NUMERALS: Final = ("II", "III", "IV", "V", "VI", "VII", "VIII", "IX")


# -- the generator ---------------------------------------------------------------------
#
# Every draw below is the one `build_large_catalogue` made before the corpus was frozen, in
# the order it made it. Moving one, or adding one before the artist draw, moves every work
# after it and the figures the tests quote.


def generate(size: int, seed: int) -> dict[str, list[list[object]]]:
    """The corpus for `size` and `seed`, as the draws and artists the file holds. Draws from `random`."""
    rng = random.Random(seed)
    artists: list[list[object]] = []
    for _ in range(max(1, size // 8)):
        born = rng.randint(1780, 1975)
        died = None if rng.random() < 0.3 else born + rng.randint(40, 90)
        name = f"{rng.choice(_GIVEN_NAMES)} {rng.choice(_SURNAMES)}"
        artists.append([name, rng.choice(_NATIONALITIES), born, died])

    works: list[list[object]] = []
    for _ in range(size):
        opener = _OPENERS.index(rng.choice(_OPENERS))
        closer = _CLOSERS.index(rng.choice(_CLOSERS))
        distinguisher = rng.random()
        if distinguisher < 0.34:
            kind, variant = 0, -1
        elif distinguisher < 0.67:
            kind, variant = 1, _PLACES.index(rng.choice(_PLACES))
        else:
            kind, variant = 2, _NUMERALS.index(rng.choice(_NUMERALS))
        artist = -1 if rng.random() < 0.02 else int(len(artists) * (rng.random() ** 2))
        movement_name, era, subjects = rng.choice(_MOVEMENTS)
        movement = [name for name, _era, _subjects in _MOVEMENTS].index(movement_name)
        year = rng.randint(*era)
        medium = _MEDIA.index(rng.choice(_MEDIA))
        width, height = rng.randint(30, 200), rng.randint(30, 200)
        subject = subjects.index(rng.choice(subjects))
        place = _PLACES.index(rng.choice(_PLACES))
        clause = _DESCRIPTION_CLAUSES.index(rng.choice(_DESCRIPTION_CLAUSES))
        works.append([opener, closer, kind, variant, artist, movement, year, medium, width, height, subject, place, clause])
    return {"artists": artists, "works": works}


def _tables() -> dict[str, object]:
    return {
        "openers": list(_OPENERS),
        "closers": list(_CLOSERS),
        "places": list(_PLACES),
        "numerals": list(_NUMERALS),
        "movements": [[name, list(subjects)] for name, _era, subjects in _MOVEMENTS],
        "media": list(_MEDIA),
        "clauses": list(_DESCRIPTION_CLAUSES),
    }


def path_for(size: int, seed: int) -> Path:
    return FROZEN / f"{seed}-{size}.jsonl"


def write(size: int, seed: int) -> Path:
    """Generate the corpus and write its file, one artist or work to a line so a change reads as a diff."""
    corpus = generate(size, seed)
    lines = [
        {"corpus": "large", "seed": seed, "size": size, "rebuild": REBUILD},
        _tables(),
        *corpus["artists"],
        *corpus["works"],
    ]
    path = path_for(size, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n" for line in lines), encoding="utf-8"
    )
    return path


# -- the frozen corpus -----------------------------------------------------------------


@dataclass(frozen=True)
class CorpusArtist:
    name: str
    nationality: str
    born: int
    died: int | None


@dataclass(frozen=True)
class CorpusWork:
    title: str
    #: Index into the corpus's artists, or None for a work no artist is attributed.
    artist: int | None
    year: int
    medium: str
    dimensions: str
    movement: str
    subject: str
    description: str


@dataclass(frozen=True)
class Corpus:
    artists: tuple[CorpusArtist, ...]
    works: tuple[CorpusWork, ...]


def read(size: int, seed: int) -> Corpus:
    """The frozen corpus for `size` and `seed`: strings made from the file's own tables and numbers, no `random`."""
    path = path_for(size, seed)
    if not path.is_file():
        raise FileNotFoundError(
            f"no frozen corpus of {size} works at seed {seed}: write it with "
            f"`cd arrt && uv run python tests/large_corpus.py {size}` and commit {path.name}"
        )
    lines: list[Any] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    header, tables, rows = lines[0], lines[1], lines[2:]
    assert (header["seed"], header["size"]) == (seed, size), f"{path.name} holds another corpus than its name says"
    artist_count = max(1, size // 8)
    artists = tuple(CorpusArtist(name, nationality, born, died) for name, nationality, born, died in rows[:artist_count])
    works = []
    for opener, closer, kind, variant, artist, movement, year, medium, width, height, subject, place, clause in rows[
        artist_count:
    ]:
        first, second = tables["openers"][opener], tables["closers"][closer]
        stem = f"{first}{second})" if first.endswith("(") else f"{first} {second}"
        if kind == 0:
            title = stem
        elif kind == 1:
            title = f"{stem}, {tables['places'][variant]}"
        else:
            title = f"{stem}, No. {tables['numerals'][variant]}"
        movement_name, movement_subjects = tables["movements"][movement]
        chosen = movement_subjects[subject]
        works.append(
            CorpusWork(
                title=title,
                artist=None if artist < 0 else artist,
                year=year,
                medium=tables["media"][medium],
                dimensions=f"{width} x {height} cm",
                movement=movement_name,
                subject=chosen,
                description=f"{chosen} in the {movement_name} tradition, {tables['places'][place]}. {tables['clauses'][clause]}",
            )
        )
    return Corpus(artists, tuple(works))


#: The sizes the suite reads, at the default seed: the session corpus, the contact sheet and the
#: navigation tests' (2,000), the facet walk's (300), the small ones (200), and the synthetic
#: UX walk's own test (24, `tools/ux_walk.py`).
USED_SIZES: Final = (4000, 2000, 300, 200, 24)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Write the frozen large corpus (`fixtures/large_corpus/`) from its generator.")
    parser.add_argument("sizes", nargs="*", type=int, help="works per corpus; none means every size the suite uses")
    parser.add_argument("--seed", type=int, default=_LARGE_CORPUS_SEED, help="the generator's seed (default: the suite's)")
    arguments = parser.parse_args(argv)
    for size in arguments.sizes or USED_SIZES:
        print(f"wrote {write(size, arguments.seed)}")  # noqa: T201 -- a command line tool's result
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

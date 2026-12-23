"""The contract's label corpus quotes what Arrt seeds and sends.

`contract/vectors/label-corpus.json` is the real records every renderer is
measured against, and its promise is that the artist, the name split and the
nationality are what the wall carries for them. Arrt is where that is decided:
the seed tables (`arrt/src/arrt/seed/names.py`) store each split, and the
manifest carries the short nationality where one is authored. So this suite
holds the corpus to those tables, and each renderer's suite holds its own copy
to the corpus. The records the corpus's `_verbatim` names are held further, field
by field, to the label this server sends for the work it seeds from one row of
the 2024 index, and every record's title to what the catalogue will hold.

**Written because the promise has broken before.** A preview tool's copy of the
reference record drifted from the suite's for as long as somebody kept the two
in step by hand, and a corpus quoting a split the table no longer holds is an
instrument showing records that are not on the wall, while every test over it
stays green because they all read the same stale copy.
"""

import json
from pathlib import Path

import pytest
from arrt_contract import root

from arrt.library.facade import LibraryFacade
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.discovery import DiscoveryService
from arrt.library.setting_declarations import LABEL_UNITS
from arrt.persistence.sqlite_discovery import SqliteDiscovery
from arrt.seed.ingest import seed_catalogue
from arrt.seed.legacy import read_index
from arrt.seed.names import SEEDED_DISPLAY_NATIONALITIES, SEEDED_NAME_PARTS
from arrt.services.errors import ServiceError

VECTOR = json.loads((root() / "vectors" / "label-corpus.json").read_text(encoding="utf-8"))
CORPUS = VECTOR["records"]
#: Each record whose fields, but the ones it excepts, are the label the server sends for one row of the index.
VERBATIM = VECTOR["_verbatim"]

#: The 2024 index the verbatim records are taken from, four levels up from here.
INDEX = Path(__file__).parents[3] / "all.json"


def _labelled(store):
    """The catalogue, and the facade a manifest reads each work's label through, at the deployment's default units."""
    catalogue = CatalogueService(store)
    facade = LibraryFacade(
        catalogue, DiscoveryService(SqliteDiscovery(store._store), catalogue), label_units=lambda: LABEL_UNITS.default
    )
    return catalogue, facade


@pytest.fixture
def seeded_labels(store, tmp_path):
    """Every work the index seeds, by its row's url, as the label the server sends for it.

    Seeded with no image tree: what seeding does with a missing master is note it, and a
    label is set from the catalogue's text alone.
    """
    catalogue, facade = _labelled(store)
    report = seed_catalogue(read_index(INDEX), catalogue=catalogue, art_root=tmp_path)
    labels = facade.labels([work.work_id for work in report.works])
    return {work.url: labels[work.work_id] for work in report.works}


def test_the_tables_and_the_corpus_were_read():
    """The failure this file is most likely to have is silence: every comparison below holds over nothing."""
    assert len(SEEDED_NAME_PARTS) >= 20
    assert SEEDED_DISPLAY_NATIONALITIES
    assert len(CORPUS) >= 8


def test_every_record_naming_a_seeded_artist_quotes_the_seeded_split():
    """**`moche` is compared like any other record.** The table carries it as `(None, None)`,
    an authored answer that a culture has no family name, so stating no parts is the agreement."""
    compared = 0
    for key, record in CORPUS.items():
        artist = record.get("artist")
        if artist is None or artist not in SEEDED_NAME_PARTS:
            continue
        family, given = SEEDED_NAME_PARTS[artist]
        compared += 1
        assert record.get("artist_family_name") == family, f"{key}: {artist}'s family name"
        assert record.get("artist_given_name") == given, f"{key}: {artist}'s given name"
    assert compared >= 4, f"only {compared} record(s) were checked against the table"


def test_a_record_the_table_says_nothing_about_carries_no_split():
    """A forward guard: an artist absent from the table gets no parts, so a record that invented
    them would exercise a renderer against a manifest Arrt cannot produce. Today every artist the
    corpus names is in the table, so the loop body not running is the expected state."""
    for key, record in CORPUS.items():
        artist = record.get("artist")
        if artist is None or artist in SEEDED_NAME_PARTS:
            continue
        assert "artist_family_name" not in record, key
        assert "artist_given_name" not in record, key


def test_every_record_quotes_the_nationality_the_manifest_would_carry():
    """The manifest carries the authored short form where there is one, never the recorded prose."""
    compared = 0
    for key, record in CORPUS.items():
        artist = record.get("artist")
        if artist is None or artist not in SEEDED_DISPLAY_NATIONALITIES:
            continue
        compared += 1
        assert record.get("artist_nationality") == SEEDED_DISPLAY_NATIONALITIES[artist], key
    assert compared, "no corpus record covers an artist the short-nationality table carries"


@pytest.mark.parametrize("artist", ["Katsushika Hokusai", "Frank Lloyd Wright", "Moche"])
def test_the_records_that_defeat_each_heuristic_are_seeded(artist):
    """The records the corpus exists for, so dropping one from the table is noticed here."""
    assert artist in SEEDED_NAME_PARTS


@pytest.mark.parametrize("title", ["", "   "])
def test_the_catalogue_holds_no_work_without_a_title(store, title):
    """So a label's title is never empty from this server, and the corpus's untitled record is not one."""
    catalogue, _ = _labelled(store)

    with pytest.raises(ServiceError, match="title cannot be empty"):
        catalogue.add_artwork(title=title)


@pytest.mark.parametrize("key", sorted(CORPUS))
def test_every_records_title_is_one_the_catalogue_holds_and_its_label_sends(store, key):
    """**`anonymous` is the case this is for**: an untitled work carries the title its source gave it,
    "Untitled", and the label sends that, never an empty string and never a title the server made up."""
    catalogue, facade = _labelled(store)
    assert "title" in CORPUS[key], f"{key} has no title, which no label from this server lacks"
    work = catalogue.add_artwork(title=CORPUS[key]["title"])

    assert facade.labels([work.id])[work.id]["title"] == CORPUS[key]["title"]


def test_the_verbatim_records_were_read():
    """The real worst cases this check exists for, so dropping one from the map is noticed here."""
    assert {"wright-panels", "multi-line"} <= set(VERBATIM), sorted(VERBATIM)


@pytest.mark.parametrize("key", sorted(VERBATIM))
def test_a_verbatim_record_is_the_label_the_server_sends_for_its_row(seeded_labels, key):
    """Through seeding and `label_of`, at the deployment's default units, so a record quoting the row as
    the catalogue stores it (two lines of dimensions, say) rather than as the server sends it is caught."""
    row, excepted = VERBATIM[key]["row"], set(VERBATIM[key]["except"])
    assert row in seeded_labels, f"{key}: the index seeds no work from {row}"
    sent = {name: value for name, value in seeded_labels[row].items() if value is not None and name not in excepted}
    quoted = {name: value for name, value in CORPUS[key].items() if name not in excepted}

    assert quoted == sent, key


def test_no_label_the_index_seeds_carries_a_line_break(seeded_labels):
    """Why `multi-line` carries its break in commentary, a field the curator writes: no catalogue row's
    label field has one once its dimensions are set. A row that came to carry one is where the break goes."""
    assert len(seeded_labels) >= 40
    broken = {row: name for row, label in seeded_labels.items() for name, value in label.items() if value and "\n" in value}
    assert broken == {}

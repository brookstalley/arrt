"""The label corpus is label text a server may send.

`vectors/label-corpus.json` is what every renderer measures itself against, and
what the server's suite holds to the tables it seeds names and nationalities
from. A record that no server could send would measure a renderer against a
wall that cannot exist, so each one, with its absent keys as null, is a label
block the manifest's schema accepts.

`_verbatim` names the records Arrt's suite holds, field by field, to the label it
sends for one row of its 2024 index; this file holds only that the map names
records and label keys, since the row is Arrt's to read.
"""

import json

import pytest
from jsonschema import Draft202012Validator

from arrt_contract import registry, root, schema

VECTOR = json.loads((root() / "vectors" / "label-corpus.json").read_text(encoding="utf-8"))
CORPUS = VECTOR["records"]
VERBATIM = VECTOR["_verbatim"]
LABEL = {"$ref": "https://github.com/brookstalley/arrt/contract/schemas/manifest.v2.schema.json#/$defs/label"}
KEYS = schema("schemas/manifest.v2.schema.json")["$defs"]["label"]["properties"]


@pytest.mark.parametrize("key", sorted(CORPUS))
def test_each_record_is_a_label_block_with_its_nulls_left_out(key):
    record = CORPUS[key]

    assert set(record) <= set(KEYS), sorted(set(record) - set(KEYS))
    whole = {name: record.get(name) for name in KEYS}
    errors = [list(error.absolute_path) for error in Draft202012Validator(LABEL, registry=registry()).iter_errors(whole)]
    assert errors == []


def test_the_corpus_was_read():
    assert len(CORPUS) >= 10
    assert VERBATIM


@pytest.mark.parametrize("key", sorted(VERBATIM))
def test_each_verbatim_entry_names_a_record_a_row_and_label_keys(key):
    """Arrt's suite holds each named record to the label it sends for the row; an entry naming no
    record, or excepting a key no label has, would hold nothing and read as held."""
    entry = VERBATIM[key]

    assert key in CORPUS, key
    assert set(entry) == {"row", "except"}, sorted(entry)
    assert isinstance(entry["row"], str), entry["row"]
    assert entry["row"].startswith("https://"), entry["row"]
    assert set(entry["except"]) <= set(KEYS), sorted(set(entry["except"]) - set(KEYS))
    assert set(CORPUS[key]) - set(entry["except"]), "an entry excepting every field holds nothing"


def test_a_line_break_inside_a_field_is_in_the_corpus():
    """A renderer that counts characters, not rows, measures such a field a row short; one record carries it."""
    assert [key for key, record in CORPUS.items() if any("\n" in value for value in record.values())]


def test_no_records_dimensions_carry_a_line_break():
    """The server sends only a dimensions string's first part (§ The manifest's label)."""
    assert [key for key, record in CORPUS.items() if "\n" in record.get("dimensions", "")] == []

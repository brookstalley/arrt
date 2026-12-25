"""The Wikidata client against stated answers: what it sends, and what it refuses to believe.

The live suite holds the service to its recorded shapes; this holds the client to
its own promises without a network: an outage and a redirect are reported as an
outage rather than as "no match", an unknown creator is skipped rather than
misread, and a name with a quote in it cannot end the string it is placed in.
"""

import json
import logging
import re
from urllib.parse import parse_qs

import httpx
import pytest
from fakes import commons_files

from arrt.library.registry import ItemId, RegistryText, RegistryTopic, RegistryUnavailable, TopicKind
from arrt.library.registry.identifiers import IdentifierScheme
from arrt.library.registry.wikidata import (
    AFTER_DEATH_YEARS,
    BEFORE_BIRTH_YEARS,
    COMMONS_API,
    COMMONS_TIMEOUT_SECONDS,
    SPARQL_ENDPOINT,
    WikidataRegistry,
    plausible_year,
)

UA = "arrt test (+https://example.org)"


def _registry(handler, filed=None, asked=None):
    answering = commons_files(handler, filed, asked=asked)
    return WikidataRegistry(user_agent=UA, client=httpx.Client(transport=httpx.MockTransport(answering), follow_redirects=False))


def _results(*rows):
    return httpx.Response(200, json={"results": {"bindings": list(rows)}})


def _uri(qid):
    return {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}


def _sent_query(request: httpx.Request) -> str:
    return parse_qs(request.content.decode())["query"][0]


def test_it_names_itself_and_asks_the_one_endpoint():
    seen = []

    def handler(request):
        seen.append(request)
        return _results()

    _registry(handler).works_by_identifier(IdentifierScheme.ARTIC, ["1"])

    assert str(seen[0].url) == SPARQL_ENDPOINT
    assert seen[0].headers["user-agent"] == UA
    assert "wdt:P4610" in _sent_query(seen[0])


def test_identifiers_come_back_keyed_by_what_was_asked():
    def handler(request):
        return _results({"id": {"value": "1"}, "item": _uri("Q1")}, {"id": {"value": "1"}, "item": _uri("Q2")})

    assert _registry(handler).works_by_identifier(IdentifierScheme.ARTIC, ["1", "2"]) == {"1": frozenset({"Q1", "Q2"})}


def test_an_unknown_creator_is_skipped_rather_than_misread():
    """Wikidata records "somebody, unknown" as a blank node, which is not an item."""

    def handler(request):
        return _results(
            {"item": _uri("Q1"), "creator": _uri("Q7")},
            {"item": _uri("Q2"), "creator": {"type": "uri", "value": "http://www.wikidata.org/.well-known/genid/abc"}},
        )

    assert _registry(handler).creators_of(["Q1", "Q2"]) == {"Q1": frozenset({"Q7"})}


def test_a_name_with_a_quote_stays_inside_its_string():
    seen = []

    def handler(request):
        seen.append(_sent_query(request))
        return _results()

    _registry(handler).people_named("Georgia O'Keeffe\" } ; DROP")

    assert 'mwapi:search "Georgia O\'Keeffe\\" } ; DROP"' in seen[0]


def test_people_come_back_with_their_years():
    def handler(request):
        return _results(
            {
                "item": _uri("Q152384"),
                "itemLabel": {"value": "Joan Miró"},
                "bornYear": {"value": "1893"},
                "diedYear": {"value": "1983"},
            },
            {"item": _uri("Q5"), "itemLabel": {"value": "Somebody"}},
        )

    people = _registry(handler).people_named("Joan Miró")

    assert [(p.qid, p.born, p.died) for p in people] == [("Q152384", 1893, 1983), ("Q5", None, None)]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        # A body that would parse, so only the refusal to follow can stop it.
        httpx.Response(302, headers={"location": "http://127.0.0.1/sparql"}, json={"results": {"bindings": []}}),
        httpx.Response(200, content=b"<html>not json</html>"),
        httpx.Response(200, json={"head": {}}),
    ],
    ids=["unavailable", "a redirect", "not json", "no results"],
)
def test_anything_but_an_answer_is_an_outage_not_an_empty_result(response):
    with pytest.raises(RegistryUnavailable):
        _registry(lambda request: response).works_by_identifier(IdentifierScheme.ARTIC, ["1"])


def test_a_transport_failure_is_an_outage():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(RegistryUnavailable, match="could not be reached"):
        _registry(handler).creators_of(["Q1"])


def test_a_creator_query_refuses_anything_that_is_not_an_item_id():
    with pytest.raises(ValueError, match="not a Wikidata item id"):
        _registry(lambda request: _results()).creators_of(["Q1 } UNION { ?x ?y ?z"])


def test_a_works_creators_names_come_back_by_creator_labels_and_aliases_alike():
    """Lowry's item labels him "L. S. Lowry"; Art UK writes his alias "Laurence Stephen Lowry"."""
    seen = []

    def handler(request):
        seen.append(_sent_query(request))
        return _results(
            {"creator": _uri("Q1354277"), "name": {"value": "L. S. Lowry", "xml:lang": "en"}},
            {"creator": _uri("Q1354277"), "name": {"value": "Laurence Stephen Lowry", "xml:lang": "en"}},
            {"creator": _uri("Q1354277"), "name": {"value": "L. S. Lowry", "xml:lang": "fr"}},
            {"creator": _uri("Q9"), "name": {"value": "Somebody Else"}},
        )

    names = _registry(handler).creator_names("Q119294634")

    assert names == {
        "Q1354277": frozenset({"L. S. Lowry", "Laurence Stephen Lowry"}),
        "Q9": frozenset({"Somebody Else"}),
    }
    assert "wd:Q119294634 wdt:P170 ?creator" in seen[0]
    assert "rdfs:label" in seen[0]
    assert "skos:altLabel" in seen[0]
    # Every language: the Pompidou writes "Vassily Kandinsky", a French form.
    assert "LANG(" not in seen[0]


def test_an_unknown_creator_and_an_empty_name_carry_no_names():
    """An unknown creator is a blank node with no name to compare; a blank name compares with nothing."""

    def handler(request):
        return _results(
            {
                "creator": {"type": "uri", "value": "http://www.wikidata.org/.well-known/genid/abc"},
                "name": {"value": "Anonymous"},
            },
            {"creator": _uri("Q7"), "name": {"value": "  "}},
            {"creator": _uri("Q7")},
        )

    assert _registry(handler).creator_names("Q1") == {}


def test_a_creator_names_query_refuses_anything_that_is_not_an_item_id():
    with pytest.raises(ValueError, match="not a Wikidata item id"):
        _registry(lambda request: _results()).creator_names("Q1 } UNION { ?x ?y ?z")


def test_a_creator_names_outage_is_an_outage():
    with pytest.raises(RegistryUnavailable):
        _registry(lambda request: httpx.Response(503)).creator_names("Q1")


def test_large_lists_are_asked_in_batches():
    asked = []

    def handler(request):
        asked.append(_sent_query(request).count('"'))
        return httpx.Response(200, content=json.dumps({"results": {"bindings": []}}).encode())

    _registry(handler).works_by_identifier(IdentifierScheme.ARTIC, [str(n) for n in range(450)])

    assert len(asked) == 3


def test_only_a_commons_file_survives_as_an_image():
    """An image URL becomes an `img` source in the curator's browser, so nothing else gets through."""

    def handler(request):
        query = _sent_query(request)
        if "wikibase:sitelinks" in query:
            return _results(
                {
                    "work": _uri("Q1"),
                    "workLabel": {"value": "Kept"},
                    "links": {"value": "9"},
                    "img": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/A%20b.jpg"},
                },
                {
                    "work": _uri("Q2"),
                    "workLabel": {"value": "Dropped"},
                    "links": {"value": "3"},
                    "img": {"value": "javascript:alert(1)"},
                },
                {
                    "work": _uri("Q3"),
                    "workLabel": {"value": "Elsewhere"},
                    "links": {"value": "1"},
                    "img": {"value": "https://evil.example/wiki/Special:FilePath/x.jpg"},
                },
            )
        return _results()

    known = _registry(handler).artist("Q160149", works=3, holdings=1)

    assert [(work.title, work.image) for work in known.works] == [
        ("Kept", "https://commons.wikimedia.org/wiki/Special:FilePath/A%20b.jpg"),
        ("Dropped", None),
        ("Elsewhere", None),
    ]


def test_an_artist_qid_is_checked_before_it_reaches_a_query():
    with pytest.raises(ValueError, match="not a Wikidata item id"):
        _registry(lambda request: _results()).artist("Q1 } UNION {", works=1, holdings=1)


def test_held_works_beyond_the_most_renowned_are_asked_for_by_id():
    """Only the ones the first list missed: a held work already among the most renowned is not fetched twice."""
    asked = []

    def handler(request):
        query = _sent_query(request)
        asked.append(query)
        if "VALUES ?work" in query:
            return _results({"work": _uri("Q2"), "workLabel": {"value": "Held, obscure"}, "links": {"value": "1"}})
        if "wikibase:sitelinks" in query:
            return _results({"work": _uri("Q1"), "workLabel": {"value": "Famous"}, "links": {"value": "40"}})
        return _results()

    known = _registry(handler).artist("Q160149", works=1, holdings=1, include=["Q1", "Q2"])

    assert [work.title for work in known.works] == ["Famous", "Held, obscure"]
    by_id = next(query for query in asked if "VALUES ?work" in query)
    assert "wd:Q2" in by_id
    assert "wd:Q1 " not in by_id


def test_no_held_works_means_no_extra_question():
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    _registry(handler).artist("Q160149", works=1, holdings=1)

    assert not any("VALUES ?work" in query for query in asked)


def test_names_are_asked_for_in_the_language_neutral_label_too():
    """Mark Rothko has a `mul` label and no `en` one: asked for English alone, the registry named him Q160149."""
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    registry = _registry(handler)
    registry.people_named("Mark Rothko")
    registry.artist("Q160149", works=1, holdings=1)
    registry.work("Q20270685")
    registry.works_matching(["hunters"], prefix=False, limit=5)

    # Every query that reads a name, which is every one but the artist's count.
    named = [query for query in asked if "Label" in query]
    assert len(named) == len(asked) - 1
    # First in every question, whatever other languages a person's name goes on to.
    assert all(asked_in.startswith("en,mul") for query in named for asked_in in re.findall(r'wikibase:language "([^"]+)"', query))
    assert all("wikibase:language" in query for query in named)
    # No name is taken from a label filtered by language: that is what kept
    # `mul` names out (a description has no `mul` form, so its filter stays).
    assert not [query for query in named if re.search(r"LANG\(\?\w*Label\)", query)]
    # A maker's name from the label service, not from a filter accepting `en` or
    # `mul`, which let SAMPLE pick either: "Pieter Bruegel" one run, "Pieter
    # Brueghel the Elder" the next (measured live, 2026-10-01).
    assert "?maker rdfs:label ?makerLabel" in asked[-1]
    assert "LANG(?makerLabel)" not in asked[-1]


def test_an_artist_comes_back_named_and_dated():
    def handler(request):
        if "?itemLabel" in _sent_query(request):
            return _results({"itemLabel": {"value": "Mark Rothko"}, "bornYear": {"value": "1903"}, "diedYear": {"value": "1970"}})
        return _results()

    known = _registry(handler).artist("Q160149", works=1, holdings=1)

    assert (known.name, known.born, known.died) == ("Mark Rothko", 1903, 1970)


def _row(**values):
    return {
        name: (_uri(value) if name in {"creator", "collection", "inventoryAt"} else {"value": value})
        for name, value in values.items()
    }


def test_one_work_is_read_back_from_its_combinations():
    """Two collections each with its own number, two media and one creator arrive as eight rows; they are one work."""
    rows = [
        _row(
            workLabel="Held twice",
            links="12",
            year="1890",
            creator="Q7",
            creatorLabel="A Painter",
            mediumLabel=medium,
            collection=collection,
            collectionLabel=name,
            inventory=number,
            inventoryAt=at,
        )
        for medium in ("oil paint", "canvas")
        for collection, name in (("Q100", "Zeta Museum"), ("Q200", "Alpha Gallery"))
        for number, at in (("Z-1", "Q100"), ("A-9", "Q200"))
    ]

    work = _registry(lambda request: _results(*rows)).work("Q42")

    assert (work.qid, work.title, work.sitelinks, work.year) == ("Q42", "Held twice", 12, 1890)
    assert [(c.qid, c.name) for c in work.creators] == [("Q7", "A Painter")]
    assert work.media == ("canvas", "oil paint")
    assert [(h.name, h.inventory) for h in work.holders] == [("Alpha Gallery", "A-9"), ("Zeta Museum", "Z-1")]


def test_an_unqualified_number_belongs_only_to_a_sole_collection():
    """Which of two collections an unqualified number belongs to is unknowable, so neither gets it."""
    sole = _registry(
        lambda r: _results(_row(workLabel="W", links="0", collection="Q100", collectionLabel="Only", inventory="N-1"))
    ).work("Q1")
    shared = _registry(
        lambda r: _results(
            _row(workLabel="W", links="0", collection="Q100", collectionLabel="One", inventory="N-1"),
            _row(workLabel="W", links="0", collection="Q200", collectionLabel="Two", inventory="N-1"),
        )
    ).work("Q1")

    assert [h.inventory for h in sole.holders] == ["N-1"]
    assert [h.inventory for h in shared.holders] == [None, None]


def test_a_works_size_comes_back_in_centimetres():
    """Wikidata normalises each measurement to metres, whatever unit it was entered in."""
    work = _registry(lambda request: _results(_row(workLabel="W", links="0", height="0.794", width="0.54"))).work("Q1")

    assert (work.height_cm, work.width_cm) == (79.4, 54.0)


def test_two_heights_that_disagree_give_no_height_and_leave_the_width():
    """Two sources measuring 80 and 81.5 cm have no answer to pick; the agreed width still stands."""
    rows = [_row(workLabel="W", links="0", height=height, width="0.6") for height in ("0.8", "0.815")]

    work = _registry(lambda request: _results(*rows)).work("Q1")

    assert (work.height_cm, work.width_cm) == (None, 60.0)


def test_one_height_repeated_across_rows_is_still_one_height():
    """Two media make two rows carrying the same height: that is one measurement, not a disagreement."""
    rows = [_row(workLabel="W", links="0", mediumLabel=medium, height="1.45", width="1.13") for medium in ("oil", "canvas")]

    work = _registry(lambda request: _results(*rows)).work("Q1")

    assert (work.height_cm, work.width_cm) == (145.0, 113.0)


def test_a_work_with_no_size_has_none():
    work = _registry(lambda request: _results(_row(workLabel="W", links="0"))).work("Q1")

    assert (work.height_cm, work.width_cm) == (None, None)


def test_the_size_asked_for_is_the_works_own_best_measurement_and_not_a_parts():
    """A frame's height is recorded with *applies to part* = frame, and a deprecated one is not the best rank.

    The canvas is a part too, and the commonest one a painting's own height is
    recorded with, so only what surrounds the work is left out."""
    seen = []

    def handler(request):
        seen.append(_sent_query(request))
        return _results()

    _registry(handler).work("Q1")

    for prop in ("P2048", "P2049"):
        clause = re.search(rf"OPTIONAL \{{[^{{}}]*p:{prop}[^{{}}]*\{{[^{{}}]*\}}[^{{}}]*\}}", seen[0])
        assert clause is not None, f"no measurement clause for {prop}"
        assert f"psn:{prop}" in clause.group(0)
        assert "wikibase:BestRank" in clause.group(0)
        assert "pq:P518" in clause.group(0)
        for around in ("wd:Q860792", "wd:Q101698846", "wd:Q107105674"):
            assert around in clause.group(0)
        assert "wd:Q4259259" not in clause.group(0), "the canvas is the work's own size"


def test_an_item_the_registry_does_not_have_is_none():
    assert _registry(lambda request: _results()).work("Q999999999999") is None


def test_a_work_qid_is_checked_before_it_reaches_a_query():
    with pytest.raises(ValueError, match="is not a Wikidata item id"):
        _registry(lambda request: _results()).work("Q1 } UNION {")


def test_a_work_search_asks_the_index_for_artworks_and_caps_its_paging():
    """Without the cap the query service read every page of hits: 44 s for `david` (`wikidata-findings.md`)."""
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    _registry(handler).works_matching(["hunters", "snow"], prefix=False, limit=5)

    assert 'mwapi:srsearch "hunters snow haswbstatement:P31=Q3305213|' in asked[0]
    assert "wikibase:limit 50" in asked[0]


@pytest.mark.parametrize(
    "kind",
    [
        *("Q22669139", "Q134194", "Q99516640", "Q15711026", "Q179700", "Q18219090"),
        *("Q28913685", "Q18573970", "Q28890616", "Q18887969", "Q18396864", "Q16905550"),
    ],
)
def test_a_work_search_finds_each_kind_a_famous_work_is_only_ever_called(kind):
    """*The Creation of Adam* is a fresco to Wikidata and nothing else, *The Great Wave* a woodblock
    print, *The Scream* a group of paintings, *The Thinker* a group of casts."""
    asked = []

    _registry(lambda request: asked.append(_sent_query(request)) or _results()).works_matching(["adam"], prefix=False, limit=5)

    assert f"|P31={kind}" in asked[0]


def test_a_work_search_leaves_out_the_lists_wikimedia_keeps():
    """*list of works by Michelangelo* is a group of paintings too, and better known than most paintings."""
    asked = []

    _registry(lambda request: asked.append(_sent_query(request)) or _results()).works_matching(["adam"], prefix=False, limit=5)

    assert " -haswbstatement:P31=Q13406463" in asked[0]


def _found(qid, title, links, *, maker=None, year=None):
    row = {"item": _uri(qid), "itemLabel": {"value": title}, "links": {"value": str(links)}}
    if maker is not None:
        row |= {"creator": _uri("Q5"), "creatorLabel": {"value": maker}}
    if year is not None:
        row["year"] = {"value": str(year)}
    return row


def test_a_work_search_puts_the_work_the_words_name_first_and_then_the_best_known():
    """Ranked over every hit read, and cut after: the one meant may be the twentieth the service gives."""
    rows = [
        _found("Q1", "Sistine Chapel of Football", 9, maker="Santiago Barbeito"),
        _found("Q2", "The Creation of Adam (from the Sistine Chapel Ceiling)", 5),
        _found("Q3", "Creation of Adam", 2, maker="Carlo Cornara"),
        _found("Q500242", "The Creation of Adam", 3, maker="Michelangelo"),
    ]

    found = _registry(lambda request: _results(*rows)).works_matching(["creation", "of", "adam"], prefix=False, limit=3)

    assert [work.qid for work in found] == ["Q500242", "Q3", "Q1"]
    assert [work.named for work in found] == [True, True, False]


def test_a_word_half_typed_names_nothing_yet():
    """`dav` is not *Dav*: the typeahead is asked at every letter, and goes by renown until a title is whole."""
    rows = [_found("Q1", "David", 90), _found("Q2", "Dav", 0)]

    found = _registry(lambda request: _results(*rows)).works_matching(["dav"], prefix=True, limit=5)

    assert [work.qid for work in found] == ["Q1", "Q2"]


def test_a_work_found_says_when_it_was_made():
    found = _registry(lambda request: _results(_found("Q1", "The Kiss", 60, year=1908))).works_matching(
        ["kiss"], prefix=False, limit=5
    )

    assert found[0].year == 1908


def test_only_the_last_word_is_a_prefix_and_only_when_asked():
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    registry = _registry(handler)
    registry.works_matching(["the", "persist"], prefix=True, limit=5)
    registry.works_matching(["the", "persist"], prefix=False, limit=5)

    assert '"the persist* haswbstatement:' in asked[0]
    assert '"the persist haswbstatement:' in asked[1]


@pytest.mark.parametrize("word", ["haswbstatement:P31=Q5", 'a"b', "x*", "(y)", "intitle:z", ""])
def test_search_syntax_typed_by_a_curator_never_reaches_the_index(word):
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    found = _registry(handler).works_matching([word], prefix=False, limit=5)

    assert (found, asked) == ([], [])


def test_a_work_match_comes_back_with_its_creator_and_only_a_commons_image():
    def handler(request):
        return _results(
            {
                "item": _uri("Q500985"),
                "itemLabel": {"value": "The Hunters in the Snow"},
                "links": {"value": "39"},
                "img": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/H.jpg"},
                "creator": _uri("Q43270"),
                "creatorLabel": {"value": "Pieter Brueghel the Elder"},
            },
            {
                "item": _uri("Q2"),
                "itemLabel": {"value": "Unattributed"},
                "links": {"value": "1"},
                "img": {"value": "https://evil.example/x.jpg"},
            },
        )

    found = _registry(handler).works_matching(["hunters"], prefix=False, limit=5)

    assert [(m.qid, m.sitelinks, m.creator and m.creator.name, m.image) for m in found] == [
        ("Q500985", 39, "Pieter Brueghel the Elder", "https://commons.wikimedia.org/wiki/Special:FilePath/H.jpg"),
        ("Q2", 1, None, None),
    ]


@pytest.mark.parametrize(
    ("typed", "sent"),
    [(["-snow"], None), (["NOT", "snow"], '"not snow haswbstatement:'), (["Hunters"], '"hunters haswbstatement:')],
)
def test_words_the_index_would_read_as_operators_are_not_sent_as_them(typed, sent):
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    _registry(handler).works_matching(typed, prefix=False, limit=5)

    assert (asked == []) if sent is None else (sent in asked[0])


def test_a_movement_with_no_readable_name_is_left_out():
    """The label service names it by its QID, which would read as a movement called `Q123`."""

    def handler(request):
        if "?movementLabel" in _sent_query(request):
            return _results({"movements": {"value": "surrealism␞Q123"}})
        return _results()

    assert _registry(handler).artist("Q5577", works=1, holdings=1).movements == ("surrealism",)


def test_similar_artists_come_back_ranked_with_their_image_counts():
    asked = []

    def handler(request):
        query = _sent_query(request)
        asked.append(query)
        if "VALUES ?person" in query:
            return _results({"person": _uri("Q37571"), "n": {"value": "0"}}, {"person": _uri("Q153739"), "n": {"value": "35"}})
        return _results(
            {
                "other": _uri("Q37571"),
                "otherLabel": {"value": "Jackson Pollock"},
                "links": {"value": "118"},
                "born": {"value": "1912"},
            },
            {"other": _uri("Q153739"), "otherLabel": {"value": "Arshile Gorky"}, "links": {"value": "44"}},
        )

    found = _registry(handler).similar_to("Q160149", limit=12)

    assert [(p.name, p.born, p.images) for p in found] == [("Jackson Pollock", 1912, 0), ("Arshile Gorky", None, 35)]
    assert "ORDER BY DESC(?links)" in asked[0]
    assert "SELECT ?other ?otherLabel ?links " in asked[0]
    assert "wdt:P106/wdt:P279* wd:Q3391743" in asked[0]
    assert "LIMIT 12" in asked[0]
    assert "wd:Q37571 wd:Q153739" in asked[1]


def test_no_similar_artists_asks_no_second_question():
    asked = []

    def handler(request):
        asked.append(request)
        return _results()

    assert _registry(handler).similar_to("Q160149", limit=12) == []
    assert len(asked) == 1


def test_a_similar_artists_qid_is_checked_before_it_reaches_a_query():
    with pytest.raises(ValueError, match="is not a Wikidata item id"):
        _registry(lambda request: _results()).similar_to("Q1 } UNION {", limit=1)


def test_people_are_asked_for_most_renowned_first():
    """The typeahead keeps the first three, so an unranked list could keep namesakes and drop the painter."""
    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    _registry(handler).people_named("dali")

    assert "ORDER BY DESC(?links)" in asked[0]
    # Selected, not only grouped by, or the service ignores the order.
    assert "SELECT ?item ?itemLabel ?links " in asked[0]


def test_the_servers_registry_gives_up_sooner_than_the_matchers(tmp_path):
    """A curator waits on the pages; the hand-run matcher has nobody waiting."""
    from types import SimpleNamespace

    from arrt.__main__ import _registry
    from arrt.library.registry.remembering import RememberingRegistry
    from arrt.library.registry.wikidata import INTERACTIVE_TIMEOUT_SECONDS, TIMEOUT_SECONDS

    # `_registry` reads one setting; the rest of `Settings` is the server's.
    # It wraps Wikidata in `RememberingRegistry`; the timeout is the wrapped
    # client's.
    from arrt.persistence.heresay_outbox import Outbox

    outbox = Outbox(tmp_path / "outbox.sqlite")
    server = _registry(SimpleNamespace(wikidata_user_agent=UA), outbox)
    matcher = WikidataRegistry(user_agent=UA)

    assert isinstance(server, RememberingRegistry)
    wikidata = server._inner
    assert isinstance(wikidata, WikidataRegistry)
    assert wikidata._http.timeout.read == INTERACTIVE_TIMEOUT_SECONDS < TIMEOUT_SECONDS == matcher._http.timeout.read
    outbox.close()


COMMONS_FILE = "https://commons.wikimedia.org/wiki/Special:FilePath/Robert%20Delaunay%2C%20Rythmes%2C%201934.jpg"


def _commons(info=None, *, missing=False):
    page = {"title": "File:X.jpg", "missing": True} if missing else {"title": "File:X.jpg", "imageinfo": [info]}
    return httpx.Response(200, json={"query": {"pages": [page]}})


def test_a_files_size_is_asked_of_commons_by_its_name():
    seen = []

    def handler(request):
        seen.append(request)
        return _commons({"width": 2081, "height": 2668, "mime": "image/jpeg"})

    size = _registry(handler).image_size(COMMONS_FILE)

    assert (size.width, size.height) == (2081, 2668)
    assert str(seen[0].url).startswith(COMMONS_API + "?")
    assert seen[0].url.params["titles"] == "File:Robert Delaunay, Rythmes, 1934.jpg"
    assert seen[0].headers["user-agent"] == UA


def test_a_file_commons_does_not_have_has_no_size():
    assert _registry(lambda request: _commons(missing=True)).image_size(COMMONS_FILE) is None


@pytest.mark.parametrize("mime", ["image/svg+xml", "application/pdf", None])
def test_a_file_that_is_not_a_raster_picture_has_no_size(mime):
    """An SVG has a nominal size that says nothing about how sharp it hangs."""
    info = {"width": 512, "height": 512, "mime": mime}

    assert _registry(lambda request: _commons(info)).image_size(COMMONS_FILE) is None


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(302, headers={"location": "https://elsewhere.example/"}),
        httpx.Response(503),
        httpx.Response(200, json={"error": "nope"}),
        httpx.Response(200, json={"query": {"pages": [{"title": "File:X.jpg", "imageinfo": [{"mime": "image/jpeg"}]}]}}),
    ],
    ids=["redirect", "outage", "unrecognised", "no-size"],
)
def test_commons_not_answering_the_size_is_an_outage_not_no_file(answer):
    with pytest.raises(RegistryUnavailable):
        _registry(lambda request: answer).image_size(COMMONS_FILE)


def test_a_file_that_is_not_a_commons_path_is_refused_before_anything_is_sent():
    seen = []

    with pytest.raises(ValueError, match="not a Commons file"):
        _registry(lambda request: seen.append(request) or _commons()).image_size("https://elsewhere.example/x.jpg")
    assert seen == []


def test_the_registry_sizes_exactly_the_files_a_get_can_take():
    """The page judges a picture only if the Commons source would fetch it; the two sets are copies."""
    from arrt.library.registry import RASTER_TYPES
    from arrt.library.sources import commons

    assert commons._RASTER == RASTER_TYPES


def test_commons_is_given_a_short_wait_because_a_page_waits_on_it():
    seen = []

    def handler(request):
        seen.append(request)
        return _commons({"width": 1, "height": 1, "mime": "image/png"})

    _registry(handler).image_size(COMMONS_FILE)

    assert seen[0].extensions["timeout"]["read"] == COMMONS_TIMEOUT_SECONDS <= 5


# -- a work's year, checked against its makers' lives --------------------------------

#: The suite's pinned moment is in 2026 (`fakes.PINNED_AT`).
THIS_YEAR = 2026


@pytest.mark.parametrize(
    ("year", "born", "died", "believed"),
    [
        (1650, 1600, 1660, True),
        # A year off either side of a birth is a year recorded a year off.
        (1600 - BEFORE_BIRTH_YEARS, 1600, 1660, True),
        (1600 - BEFORE_BIRTH_YEARS - 1, 1600, 1660, False),
        # A posthumous cast decades on still stands; a photograph's date does not.
        (1660 + AFTER_DEATH_YEARS, 1600, 1660, True),
        (1660 + AFTER_DEATH_YEARS + 1, 1600, 1660, False),
        (THIS_YEAR, 1990, None, True),
        (THIS_YEAR + 1, 1990, None, False),
        # With no lives known, only the calendar can doubt it.
        (900, None, None, True),
        (THIS_YEAR + 1, None, None, False),
    ],
)
def test_a_year_is_believed_only_inside_its_makers_lives_and_the_calendar(year, born, died, believed):
    assert plausible_year(year, born=born, died=died, this_year=THIS_YEAR) == (year if believed else None)


def test_an_unknown_year_stays_unknown():
    assert plausible_year(None, born=1600, died=1660, this_year=THIS_YEAR) is None


def _year_events(caplog):
    return [record for record in caplog.records if getattr(record, "event", None) == "registry.year_implausible"]


@pytest.mark.parametrize(
    ("year", "born", "died"),
    [
        pytest.param("2031", None, None, id="after-today"),
        pytest.param("1850", "1900", None, id="before-birth"),
        pytest.param("1960", "1840", "1900", id="sixty-years-after-death"),
    ],
)
def test_a_works_implausible_year_is_shown_as_no_year_and_logged_with_its_qid(caplog, year, born, died):
    lives = {name: value for name, value in (("bornYear", born), ("diedYear", died)) if value is not None}
    row = _row(workLabel="W", links="0", year=year, creator="Q7", creatorLabel="A Painter", **lives)

    with caplog.at_level(logging.INFO, logger="arrt.library.registry.wikidata"):
        work = _registry(lambda request: _results(row)).work("Q42")

    assert work.year is None
    [event] = _year_events(caplog)
    assert (event.qid, event.year) == ("Q42", int(year))


def test_corpus_row_46s_wrong_date_is_inside_richters_life_so_the_check_lets_it_through():
    """*256 Farben*: Wikidata says 1979, SFMOMA 1974/1984 (`procurement-corpus.md`, row 46).

    Gerhard Richter was born in 1932 and is living, so 1979 is a year he could
    have made it in. The check catches a gross error, never a wrong year inside
    a maker's life: that is its limit, and this row is it.
    """
    row = _row(workLabel="256 Farben", links="3", year="1979", creator="Q75612", creatorLabel="Gerhard Richter", bornYear="1932")

    work = _registry(lambda request: _results(row)).work("Q50323239")

    assert work.year == 1979


def test_an_artists_works_with_implausible_years_are_listed_with_no_year():
    """The most renowned and the held ones beyond them alike."""

    def handler(request):
        query = _sent_query(request)
        if "VALUES ?work" in query:
            return _results(
                {"work": _uri("Q2"), "workLabel": {"value": "Held"}, "links": {"value": "1"}, "year": {"value": "2031"}}
            )
        if "wikibase:sitelinks" in query:
            return _results(
                {
                    "work": _uri("Q1"),
                    "workLabel": {"value": "Photographed"},
                    "links": {"value": "40"},
                    "year": {"value": "1999"},
                    "bornYear": {"value": "1880"},
                    "diedYear": {"value": "1940"},
                },
                {
                    "work": _uri("Q3"),
                    "workLabel": {"value": "Believed"},
                    "links": {"value": "30"},
                    "year": {"value": "1925"},
                    "bornYear": {"value": "1880"},
                    "diedYear": {"value": "1940"},
                },
            )
        return _results()

    known = _registry(handler).artist("Q160149", works=2, holdings=1, include=["Q2"])

    assert [(work.title, work.year) for work in known.works] == [("Photographed", None), ("Believed", 1925), ("Held", None)]


def _passed_over_events(caplog):
    return [record for record in caplog.records if getattr(record, "event", None) == "registry.inception_passed_over"]


def test_a_work_with_a_wrong_inception_beside_a_believed_one_keeps_the_believed_year(caplog):
    """A painter born 1480; the work's inceptions are 1305, a data error, and 1505.

    Each inception is checked, and the year is the earliest one believed. The
    rejected one is logged as passed over, not as the work's year read unknown.
    """
    rows = [
        _row(workLabel="W", links="0", year=year, creator="Q7", creatorLabel="A Painter", bornYear="1480", diedYear="1540")
        for year in ("1305", "1505")
    ]

    with caplog.at_level(logging.INFO, logger="arrt.library.registry.wikidata"):
        work = _registry(lambda request: _results(*rows)).work("Q42")

    assert work.year == 1505
    assert _year_events(caplog) == []
    [event] = _passed_over_events(caplog)
    assert (event.qid, event.kept, event.rejected) == ("Q42", 1505, [1305])


def test_the_earliest_of_several_believed_inceptions_is_the_works_year():
    rows = [_row(workLabel="W", links="0", year=year, bornYear="1480", diedYear="1540") for year in ("1530", "1305", "1505")]

    assert _registry(lambda request: _results(*rows)).work("Q42").year == 1505


def test_a_work_none_of_whose_inceptions_is_believed_is_logged_once_naming_each(caplog):
    rows = [_row(workLabel="W", links="0", year=year, bornYear="1480", diedYear="1540") for year in ("1400", "1305")]

    with caplog.at_level(logging.INFO, logger="arrt.library.registry.wikidata"):
        work = _registry(lambda request: _results(*rows)).work("Q42")

    assert work.year is None
    [event] = _year_events(caplog)
    assert (event.qid, event.year, event.rejected) == ("Q42", 1305, [1305, 1400])
    assert _passed_over_events(caplog) == []


@pytest.mark.parametrize("listed", ["renowned", "held"])
def test_an_artists_work_with_a_wrong_inception_beside_a_believed_one_is_listed_with_the_believed_year(listed):
    """Each list asks for every inception of a work in its one row, and the earliest believed is its year."""
    row = {
        "work": _uri("Q1"),
        "workLabel": {"value": "Two inceptions"},
        "links": {"value": "40"},
        "year": {"value": "1305␞1505"},
        "bornYear": {"value": "1480"},
        "diedYear": {"value": "1540"},
    }

    def handler(request):
        query = _sent_query(request)
        if "VALUES ?work" in query:
            return _results(row) if listed == "held" else _results()
        if "wikibase:sitelinks" in query:
            return _results(row) if listed == "renowned" else _results()
        return _results()

    known = _registry(handler).artist("Q160149", works=1, holdings=1, include=["Q1"] if listed == "held" else [])

    assert [(work.title, work.year) for work in known.works] == [("Two inceptions", 1505)]


def test_no_question_that_reads_a_works_year_reduces_its_inceptions_to_the_earliest():
    """The earliest inception may be the wrong one, so every one is sent back to be checked."""
    from arrt.library.registry import ItemId, RegistryText, RegistryTopic, TopicKind

    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    registry = _registry(handler)
    registry.artist("Q160149", works=1, holdings=1, include=["Q2"])
    period = RegistryTopic(
        qid=ItemId("Q7017"), label=RegistryText("16th century"), kinds=(TopicKind.PERIOD,), start=1501, end=1600
    )
    registry.topic_works(period, limit=5)
    registry.works_matching(["adam"], prefix=False, limit=5)

    listing = [query for query in asked if "P571" in query]
    assert len(listing) == 4, "the artist's two lists, a topic's works and a search"
    for query in listing:
        assert not re.search(r"MIN\(\s*YEAR\(\s*\?inception", query)
        assert re.search(r"GROUP_CONCAT\(\s*DISTINCT\s+STR\(\s*YEAR\(\s*\?inception\s*\)\s*\)", query)


def test_every_question_that_reads_a_works_year_asks_for_its_makers_lives_known_to_the_year():
    """A birth known only to its century is stored as one year of it, decades from the real one."""
    from arrt.library.registry import ItemId, RegistryText, RegistryTopic, TopicKind

    asked = []

    def handler(request):
        asked.append(_sent_query(request))
        return _results()

    registry = _registry(handler)
    registry.artist("Q160149", works=1, holdings=1, include=["Q2"])
    registry.work("Q42")
    period = RegistryTopic(
        qid=ItemId("Q7017"), label=RegistryText("16th century"), kinds=(TopicKind.PERIOD,), start=1501, end=1600
    )
    registry.topic_works(period, limit=5)
    registry.topics_of(["Q42"], [])
    registry.works_matching(["adam"], prefix=False, limit=5)

    reading = [query for query in asked if "P571" in query]
    assert len(reading) == 6, "the artist's two lists, the work, a topic's works, a work's century and a search"
    for query in reading:
        for prop in ("P569", "P570"):
            assert f"wdt:P170/p:{prop}/psv:{prop}" in query
        assert query.count("Precision >= 9") == 2


# -- pictures made to hang -----------------------------------------------------------

PAINTING, SCULPTURE = "Q3305213", "Q860861"


def _a_work(qid, *, is_a=None, pictured=True, maker=None, links="1"):
    row = {"work": _uri(qid), "workLabel": {"value": f"Work {qid}"}, "links": {"value": links}}
    if is_a is not None:
        # The instance of, and what stands above it that tells: joined into one value.
        row["said"] = {"value": f"http://www.wikidata.org/entity/{is_a} http://www.wikidata.org/entity/Q296955"}
    if pictured:
        row["img"] = {"value": f"http://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg"}
    if maker is not None:
        row["maker"] = _uri(maker)
    return row


def _listing(renowned, pictures, *, asked=None):
    """A service whose best known works are `renowned`, and whose best known pictures that can be seen are `pictures`."""

    def handler(request):
        query = _sent_query(request)
        if asked is not None:
            asked.append(query)
        if "?own" in query:
            # Each work of the list is itself said to be in the movement asked for.
            return _results(*({"work": _uri(qid), "own": _uri("Q177725")} for qid in re.findall(r"wd:(Q\d+)", query)))
        if "?workLabel" not in query:
            return _results()
        return _results(*(pictures if "wdt:P18 ?pictured" in query else renowned))

    return _registry(handler)


def test_each_listed_work_says_whether_it_was_made_to_hang():
    from arrt.library.forms import WorkForm

    renowned = [_a_work("Q1", is_a=PAINTING), _a_work("Q2", is_a=SCULPTURE), _a_work("Q3")]

    known = _listing(renowned, []).artist("Q160149", works=50, holdings=1)

    assert [work.form for work in known.works] == [WorkForm.PICTURE, WorkForm.OBJECT, WorkForm.UNSAID]


def test_one_work_says_whether_it_was_made_to_hang():
    from arrt.library.forms import WorkForm

    row = {**_row(workLabel="W", links="0"), "said": {"value": f"http://www.wikidata.org/entity/{SCULPTURE}"}}
    asked = []

    work = _registry(lambda request: asked.append(_sent_query(request)) or _results(row)).work("Q42")

    assert work.form is WorkForm.OBJECT
    assert "wd:Q42 wdt:P31/wdt:P279* ?told" in asked[0]
    assert "wd:Q42 wdt:P186 ?told" in asked[0]


def test_an_artist_whose_best_known_works_cannot_be_seen_has_their_best_known_pictures_that_can():
    """Rothko's fifty best known works have one image between them, and it is of a chapel."""
    renowned = [_a_work("Q1", is_a=PAINTING, pictured=False, links="9"), _a_work("Q2", is_a=SCULPTURE, links="8")]
    asked = []

    known = _listing(renowned, [_a_work("Q2", is_a=PAINTING), _a_work("Q3", is_a=PAINTING)], asked=asked).artist(
        "Q160149", works=2, holdings=1
    )

    # After the best known, and nothing listed twice.
    assert [work.qid for work in known.works] == ["Q1", "Q2", "Q3"]
    question = next(query for query in asked if "wdt:P18 ?pictured" in query)
    assert "?work wdt:P170 wd:Q160149 ." in question
    assert f"wd:{PAINTING}" in question
    assert f"wd:{SCULPTURE} " not in question.split("OPTIONAL")[0]


@pytest.mark.parametrize(
    ("renowned", "works"),
    [
        pytest.param([_a_work(f"Q{number}", is_a=PAINTING) for number in range(1, 25)], 24, id="enough pictures"),
        pytest.param([_a_work("Q1", is_a=SCULPTURE)], 50, id="everything they made is listed"),
    ],
)
def test_no_more_pictures_are_asked_for_where_there_are_enough_or_no_others(renowned, works):
    asked = []

    known = _listing(renowned, [_a_work("Q99", is_a=PAINTING)], asked=asked).artist("Q160149", works=works, holdings=1)

    assert len(known.works) == len(renowned)
    assert not any("wdt:P18 ?pictured" in query for query in asked)


def test_a_list_is_brought_up_to_twenty_four_pictures_and_no_maker_has_more_than_four_while_others_have_any():
    from collections import Counter

    from arrt.library.registry import PICTURES_WANTED, ItemId, RegistryText, RegistryTopic, TopicKind

    movement = RegistryTopic(qid=ItemId("Q177725"), label=RegistryText("abstract expressionism"), kinds=(TopicKind.MOVEMENT,))
    gorky = [_a_work(f"Q1{number:02}", is_a=PAINTING, maker="Q7") for number in range(40)]
    others = [_a_work(f"Q2{number:02}", is_a=PAINTING, maker=f"Q8{number % 6}") for number in range(30)]

    # Two, because a movement's works are read twice over (`_READ_FOR_A_MOVEMENT`): one would be all there are.
    renowned = [_a_work("Q1", is_a=SCULPTURE), _a_work("Q3", is_a=SCULPTURE)]
    works = _listing(renowned, [*gorky, *others]).topic_works(movement, limit=1)

    chosen = [work.qid for work in works[1:]]
    assert len(chosen) == PICTURES_WANTED
    assert sum(qid.startswith("Q1") for qid in chosen) == 4
    assert max(Counter(number % 6 for number in range(30) if f"Q2{number:02}" in chosen).values()) <= 4
    # And by renown among themselves, as they came.
    assert chosen == sorted(chosen)


def test_one_makers_pictures_fill_the_list_where_there_is_no_other():
    renowned = [_a_work("Q1", is_a=SCULPTURE)]
    pictures = [_a_work(f"Q1{number:02}", is_a=PAINTING, maker="Q160149") for number in range(40)]

    known = _listing(renowned, pictures).artist("Q160149", works=1, holdings=1)

    assert len(known.works) == 25


@pytest.mark.parametrize(("kind", "brought_up"), [("MOVEMENT", True), ("SUBJECT", True), ("MEDIUM", False), ("PERIOD", False)])
def test_a_movements_and_a_subjects_lists_are_brought_up_and_no_others(kind, brought_up):
    """A medium's works are all of its kind, and a period's scan is too slow to make twice."""
    from arrt.library.registry import ItemId, RegistryText, RegistryTopic, TopicKind

    topic = RegistryTopic(qid=ItemId("Q1"), label=RegistryText("One"), kinds=(TopicKind[kind],), start=1900, end=1999)
    # Two, because a movement's works are read twice over: one would be all there are.
    renowned = [{**_a_work(qid, is_a=SCULPTURE), "year": {"value": "1950"}} for qid in ("Q5", "Q6")]
    asked = []

    _listing(renowned, [], asked=asked).topic_works(topic, limit=1)

    assert any("wdt:P18 ?pictured" in query for query in asked) is brought_up


def test_a_work_with_no_english_title_is_named_wherever_it_is_listed():
    """On its own page, in its artist's works and in a search: an item number is an address and no title."""
    nameless = {**_a_work("Q15973382"), "workLabel": {"value": "Q15973382"}}
    found = {"item": _uri("Q15973382"), "itemLabel": {"value": "Q15973382"}, "links": {"value": "1"}}

    def handler(request):
        query = _sent_query(request)
        if "wdt:P1476" in query:
            return _results({"work": _uri("Q15973382"), "label": {"value": "Baigneurs", "xml:lang": "fr"}})
        if "?itemLabel ?links" in query:
            return _results(found)
        return _results(nameless) if "?workLabel" in query else _results()

    registry = _registry(handler)

    assert registry.work("Q15973382").title == "Baigneurs"
    assert [work.title for work in registry.artist("Q296", works=5, holdings=1).works] == ["Baigneurs"]
    assert [work.title for work in registry.works_matching(["baigneurs"], prefix=False, limit=5)] == ["Baigneurs"]


def test_a_works_own_page_has_no_diagram_for_its_picture():
    row = {
        **_row(workLabel="Three Flags", links="0"),
        "img": {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/Three%20Flags.svg"},
    }

    assert _registry(lambda request: _results(row)).work("Q42").image is None


STREET_COPY = "Mural_del_%22Guernica%22_de_Picasso.jpg"
FILED = {'Mural del "Guernica" de Picasso.jpg': ["Mural Guernica, Gernika"]}
MURAL = "http://www.wikidata.org/entity/Q219423"


def _guernica(name, *, file=STREET_COPY, year="1937", **said):
    return {
        name: _uri("Q175036"),
        "links": {"value": "79"},
        "img": {"value": f"http://commons.wikimedia.org/wiki/Special:FilePath/{file}"},
        "year": {"value": year},
        "years": {"value": year},
        f"{name}Label": {"value": "Guernica"},
        **{key: {"value": value} for key, value in said.items()},
    }


def _work_row(**given):
    """A service that knows one work, and answers nothing else it is asked."""
    return lambda request: _results(_guernica("work", **given)) if "?workLabel ?links" in _sent_query(request) else _results()


def _doubts(handler, **given):
    """What each way of listing a work says of its picture."""
    registry = _registry(handler, **given)
    topic = RegistryTopic(qid=ItemId("Q34636"), label=RegistryText("art of Picasso"), kinds=(TopicKind.SUBJECT,))
    return {
        "its page": registry.work("Q175036").image_doubted,
        "its artist's": registry.artist("Q5593", works=5, holdings=1).works[0].image_doubted,
        "a topic's": registry.topic_works(topic, limit=5)[0].image_doubted,
    }


def test_a_photograph_of_a_street_copy_is_doubted_wherever_the_work_is_listed():
    asked = []

    assert _doubts(_work_row(), filed=FILED, asked=asked) == {"its page": True, "its artist's": True, "a topic's": True}
    # The picture is still there to be looked at: a doubt is not a verdict.
    assert _registry(_work_row(), filed=FILED).work("Q175036").image is not None
    # Asked for as Commons titles it, once for each answer.
    assert asked == ['File:Mural del "Guernica" de Picasso.jpg'] * 3


def test_a_search_says_so_of_what_it_finds_and_asks_nothing_while_somebody_is_typing():
    asked = []
    registry = _registry(lambda request: _results(_guernica("item")), filed=FILED, asked=asked)

    assert [found.image_doubted for found in registry.works_matching(["guernica"], prefix=True, limit=5)] == [False]
    assert asked == []
    assert [found.image_doubted for found in registry.works_matching(["guernica"], prefix=False, limit=5)] == [True]
    assert len(asked) == 1


def test_a_work_that_is_a_mural_is_not_doubted_for_being_photographed_on_its_wall():
    assert set(_doubts(_work_row(said=MURAL), filed=FILED).values()) == {False}


def test_an_older_works_picture_is_not_asked_about():
    asked = []

    assert set(_doubts(_work_row(year="1899"), filed=FILED, asked=asked).values()) == {False}
    assert asked == []


@pytest.mark.parametrize(
    ("given", "said"),
    [
        pytest.param({}, [None, True], id="one to look into"),
        pytest.param({"year": "1899"}, [False, False], id="one too old to need it"),
        pytest.param({"file": "Guernica.svg"}, [False, False], id="one with no picture of it"),
    ],
)
def test_a_topics_works_come_first_with_what_is_not_known_yet_of_their_pictures(given, said):
    """They are sent before Commons is asked, and a page that opened on one would be left standing on it."""
    topic = RegistryTopic(qid=ItemId("Q34636"), label=RegistryText("art of Picasso"), kinds=(TopicKind.SUBJECT,))

    stages = list(_registry(_work_row(**given), filed=FILED).topic_works_in_stages(topic, limit=5))

    assert [stage.complete for stage in stages] == [False, True]
    assert [work.image_doubted for stage in stages for work in stage.works] == said


def test_commons_not_answering_is_neither_a_doubt_nor_an_all_clear_and_loses_nothing():
    """Said as neither, so that whoever keeps the answer knows to ask again (`services/remembered.py`)."""

    def handler(request):
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(429)
        return _results(_guernica("work"))

    registry = WikidataRegistry(user_agent=UA, client=httpx.Client(transport=httpx.MockTransport(handler)))

    work = registry.work("Q175036")
    assert (work.title, work.image_doubted) == ("Guernica", None)
    assert work.image is not None


def test_a_file_commons_says_nothing_of_was_looked_into():
    """Asked again, it would be left out again, and the work never offered."""
    assert set(_doubts(_work_row(), filed={}).values()) == {False}


def test_a_long_answer_from_commons_is_read_to_its_end():
    """Commons gives five hundred categories at a time, and says where it left off."""
    sent = []

    def handler(request):
        if request.url.host != "commons.wikimedia.org":
            return _results(_guernica("work"))
        sent.append(parse_qs(request.content.decode() or request.url.query.decode()))
        title = 'File:Mural del "Guernica" de Picasso.jpg'
        if "clcontinue" not in sent[-1]:
            return httpx.Response(
                200, json={"continue": {"clcontinue": "1|M", "continue": "||"}, "query": {"pages": [{"title": title}]}}
            )
        filed = {"title": title, "categories": [{"title": "Category:Mural Guernica, Gernika"}]}
        return httpx.Response(200, json={"query": {"pages": [filed]}})

    registry = WikidataRegistry(user_agent=UA, client=httpx.Client(transport=httpx.MockTransport(handler)))

    assert registry.work("Q175036").image_doubted
    assert [question.get("clcontinue") for question in sent] == [None, ["1|M"]]

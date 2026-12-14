"""What a work is, and the retrieval that stands on it.

The rules under test are `information-architecture.md` § Retrieval's three, and
they are rules about a *control* rather than about a query: each facet's counts
are computed over the results filtered by every other facet and never its own, a
zero option is disabled rather than hidden, and the counts are shown. The last is
a rendering concern; the first two are decided here and are what make the
acceptance criterion — no filter combination the control offers can return an
unexplained empty grid — a property rather than a hope.

**All of them are invisible at 41 works and ruinous at 4,000.** At the size the
catalogue is today every option has a count either way and every intersection is
non-empty, so a suite that only ever saw the real corpus would pass against a
control that had none of this. The catalogues built here are small and
*deliberately sparse*: each has combinations that do not exist.
"""

import re
from contextlib import contextmanager
from dataclasses import replace

import pytest

from arrt.library.services.catalogue import (
    ARTIST_FACET_REFUSAL,
    MAX_FACET_VALUES,
    MAX_SEARCH_TERMS,
    CatalogueService,
    FacetClaim,
)
from arrt.library.services.topic_sweep import SOURCE_NOTE
from arrt.persistence.catalogue import StorageError, WorkQuery
from arrt.persistence.durable import SqliteDurableStore
from arrt.persistence.file import open_catalogue_file
from arrt.persistence.records import FacetDerivation, VocabularyKind, WorkFacet
from arrt.persistence.sqlite import ARTIST_FACET_SOURCE_NOTE, CATALOGUE_SCHEMA, SqliteCatalogue
from arrt.persistence.sqlite_discovery import DISCOVERY_SCHEMA
from arrt.services.errors import NotFound, ServiceError

#: A tiny corpus with a hole in it: no Baroque work is from the 20th century and
#: no Colour Field work is from the 17th, so "movement=Colour Field, era=17th c."
#: is exactly the dead end the first prototype offered and got an empty grid for.
_CORPUS = (
    ("Interior with Four Windows", "Baroque", "17th c.", "Interior"),
    ("The Weight of Salt", "Baroque", "17th c.", "Still life"),
    ("Nocturne in Blue Hour", "Impressionism", "19th c.", "Seascape"),
    ("Approach to the Quarry", "Impressionism", "19th c.", "Landscape"),
    ("Ground and Iron", "Colour Field", "20th c.", "Non-objective"),
)


@pytest.fixture
def faceted(service: CatalogueService) -> CatalogueService:
    """`_CORPUS`, written as works with movement, era and subject facets."""
    for title, movement, era, subject in _CORPUS:
        work = service.add_artwork(title=title)
        for kind, value in (
            (VocabularyKind.MOVEMENT, movement),
            (VocabularyKind.ERA, era),
            (VocabularyKind.SUBJECT, subject),
        ):
            service.record_facet(artwork_id=work.id, kind=kind, value=value, derivation=FacetDerivation.INFERRED)
    return service


def options(listing, kind: VocabularyKind) -> dict[str, int]:
    """One group's values and counts, by value."""
    group = next(group for group in listing.facets if group.kind is kind)
    return {option.value: option.count for option in group.options}


def group(listing, kind: VocabularyKind):
    return next(entry for entry in listing.facets if entry.kind is kind)


# -- the counting rule ---------------------------------------------------------


class TestAFacetIsNotCountedByItsOwnSelection:
    """The rule the collection stands on, and the one nothing else can substitute for."""

    def test_choosing_one_movement_leaves_the_others_countable(self, faceted):
        """A curator can change their mind about Baroque without first clearing Baroque.

        Counting movement by its own selection would leave exactly one non-zero
        option in the movement control — the value already chosen — so every other
        movement would be disabled and the only way out of the filter would be to
        clear it. That is a control you escape rather than adjust.
        """
        listing = faceted.list_artworks(facets={"movement": ["Baroque"]})

        assert listing.total == 2
        assert options(listing, VocabularyKind.MOVEMENT) == {"Baroque": 2, "Colour Field": 1, "Impressionism": 2}

    def test_another_facet_still_narrows_the_counts(self, faceted):
        """Excluded from its own selection only — everything else still applies.

        The failure this pins is the over-correction: dropping *all* the filters
        when counting a facet would make every option's count the whole
        catalogue's, and an option showing a count would then be able to select
        nothing.
        """
        listing = faceted.list_artworks(facets={"era": ["17th c."]})

        # Movement is counted over the 17th-century works, which are both Baroque.
        assert options(listing, VocabularyKind.MOVEMENT) == {"Baroque": 2, "Colour Field": 0, "Impressionism": 0}
        # Era is counted over everything, because era is the facet doing the filtering.
        assert options(listing, VocabularyKind.ERA) == {"17th c.": 2, "19th c.": 2, "20th c.": 1}

    def test_two_facets_each_ignore_only_themselves(self, faceted):
        listing = faceted.list_artworks(facets={"movement": ["Impressionism"], "subject": ["Seascape"]})

        assert listing.total == 1
        # Movement counted over the Seascapes: one, and it is Impressionist.
        assert options(listing, VocabularyKind.MOVEMENT) == {"Baroque": 0, "Colour Field": 0, "Impressionism": 1}
        # Subject counted over the Impressionist works: a seascape and a landscape.
        assert options(listing, VocabularyKind.SUBJECT) == {
            "Interior": 0,
            "Landscape": 1,
            "Non-objective": 0,
            "Seascape": 1,
            "Still life": 0,
        }

    def test_free_text_narrows_every_facet_including_a_chosen_one(self, faceted):
        """`q` is not a facet, so no facet is exempt from it.

        The exclusion rule is about a control ignoring *itself*. A search term
        belongs to none of the six controls, so dropping it while counting one of
        them would offer an option whose count no filter could reproduce.
        """
        listing = faceted.list_artworks(q="Nocturne", facets={"movement": ["Impressionism"]})

        assert listing.total == 1
        assert options(listing, VocabularyKind.MOVEMENT) == {"Baroque": 0, "Colour Field": 0, "Impressionism": 1}

    def test_without_drops_one_kind_and_keeps_the_rest(self):
        query = WorkQuery(facets={VocabularyKind.MOVEMENT: ("Baroque",), VocabularyKind.ERA: ("17th c.",)})

        narrowed = query.without(VocabularyKind.MOVEMENT)

        assert VocabularyKind.MOVEMENT not in narrowed.facets
        assert narrowed.facets[VocabularyKind.ERA] == ("17th c.",)
        # The original is untouched, which is what lets one query be counted six
        # different ways in one request.
        assert query.facets[VocabularyKind.MOVEMENT] == ("Baroque",)


# -- what the control is offered ----------------------------------------------


class TestAZeroOptionIsDisabledAndNotHidden:
    def test_an_impossible_combination_is_offered_greyed_out(self, faceted):
        """Colour Field is 20th century, so it has no 17th-century work at all.

        Hiding it would make the movement vocabulary shrink from three entries to
        one as the era was chosen, which reads as the catalogue having lost works
        rather than as an empty intersection.
        """
        listing = faceted.list_artworks(facets={"era": ["17th c."]})
        movement = group(listing, VocabularyKind.MOVEMENT)

        assert [option.value for option in movement.options] == ["Baroque", "Colour Field", "Impressionism"]
        assert {option.value: option.disabled for option in movement.options} == {
            "Baroque": False,
            "Colour Field": True,
            "Impressionism": True,
        }

    def test_a_chosen_value_stays_enabled_even_at_zero(self, faceted):
        """The one state an empty grid has to be escapable from.

        `movement=Colour Field` with `era=17th c.` selects nothing, and a shared
        link can arrive in exactly that state. If the chosen option were disabled
        along with every other zero, the control that turns the filter off would
        be the greyed-out one.
        """
        listing = faceted.list_artworks(facets={"movement": ["Colour Field"], "era": ["17th c."]})
        chosen = next(option for option in group(listing, VocabularyKind.MOVEMENT).options if option.value == "Colour Field")

        assert listing.total == 0
        assert (chosen.selected, chosen.count, chosen.disabled) == (True, 0, False)

    def test_a_value_the_catalogue_no_longer_holds_is_still_offered(self, faceted):
        """A filter naming nothing must still have a control that removes it."""
        listing = faceted.list_artworks(facets={"movement": ["Vorticism"]})
        offered = next(option for option in group(listing, VocabularyKind.MOVEMENT).options if option.value == "Vorticism")

        assert (offered.selected, offered.count, offered.disabled) == (True, 0, False)

    def test_a_kind_the_catalogue_holds_nothing_of_is_still_a_group(self, faceted):
        """Every kind comes back, so a rail does not appear and disappear."""
        assert [entry.kind for entry in faceted.list_artworks().facets] == list(VocabularyKind)
        assert group(faceted.list_artworks(), VocabularyKind.PALETTE).options == []


class TestSelectingAMovementNarrowsEraWithNoRuleSayingSo:
    """A movement implies its period, and that is a fact about the world.

    `information-architecture.md` records it as something that should fall out of
    derived facets rather than needing its own rule — but only if the underlying
    data carries both. This is what proves it falls out: nothing in the query
    layer knows that Baroque is 17th century.
    """

    def test_baroque_leaves_only_its_own_centuries_countable(self, faceted):
        listing = faceted.list_artworks(facets={"movement": ["Baroque"]})

        assert options(listing, VocabularyKind.ERA) == {"17th c.": 2, "19th c.": 0, "20th c.": 0}

    def test_the_same_holds_the_other_way_round(self, faceted):
        listing = faceted.list_artworks(facets={"era": ["20th c."]})

        assert options(listing, VocabularyKind.MOVEMENT) == {"Baroque": 0, "Colour Field": 1, "Impressionism": 0}


class TestTheOptionsAreOrderedAndBounded:
    def test_commonest_first_then_alphabetically(self, faceted):
        subjects = [option.value for option in group(faceted.list_artworks(), VocabularyKind.SUBJECT).options]

        # All five subjects hold one work each, so the tie-break is what shows.
        assert subjects == ["Interior", "Landscape", "Non-objective", "Seascape", "Still life"]

    def test_a_long_vocabulary_is_cut_and_says_it_was(self, service):
        for index in range(MAX_FACET_VALUES + 5):
            work = service.add_artwork(title=f"Work {index}")
            service.record_facet(
                artwork_id=work.id,
                kind=VocabularyKind.PALETTE,
                value=f"palette-{index:03d}",
                derivation=FacetDerivation.INFERRED,
            )

        palette = group(service.list_artworks(), VocabularyKind.PALETTE)

        assert len(palette.options) == MAX_FACET_VALUES
        assert palette.total_values == MAX_FACET_VALUES + 5
        assert palette.truncated is True

    def test_a_chosen_value_survives_the_cut(self, service):
        """Ordered by count, so a rare chosen value falls off the end — and must not.

        Every value here holds one work except the chosen one, which holds none:
        it sorts last by count and then by value, so nothing but the rule keeps it
        in the list. Without it the filter in force would have no control to
        remove it.
        """
        for index in range(MAX_FACET_VALUES + 5):
            work = service.add_artwork(title=f"Work {index}")
            service.record_facet(
                artwork_id=work.id,
                kind=VocabularyKind.PALETTE,
                value=f"palette-{index:03d}",
                derivation=FacetDerivation.INFERRED,
            )
        rare = service.add_artwork(title="The odd one")
        service.record_facet(
            artwork_id=rare.id, kind=VocabularyKind.PALETTE, value="zzz-rare", derivation=FacetDerivation.INFERRED
        )
        service.archive_artwork(rare.id)

        palette = group(service.list_artworks(status="accepted", facets={"palette": ["zzz-rare"]}), VocabularyKind.PALETTE)

        assert palette.options[-1].value == "zzz-rare"
        assert (palette.options[-1].selected, palette.options[-1].count) == (True, 0)
        assert len(palette.options) == MAX_FACET_VALUES + 1


# -- text search ---------------------------------------------------------------


class TestSearch:
    def test_a_term_matches_a_title_case_insensitively(self, faceted):
        assert [entry.artwork.title for entry in faceted.list_artworks(q="NOCTURNE").entries] == ["Nocturne in Blue Hour"]

    def test_a_term_matches_part_of_a_word(self, faceted):
        """A contains-match, not a whole-token one — which is why this is `LIKE`.

        FTS5 measured two orders of magnitude faster on the 4,000-work corpus and
        cannot answer this at all without the curator knowing to type a prefix
        operator. `tools/search_latency.py` carries the numbers.
        """
        assert [entry.artwork.title for entry in faceted.list_artworks(q="uarr").entries] == ["Approach to the Quarry"]

    def test_a_second_word_narrows_rather_than_widens(self, faceted):
        assert faceted.list_artworks(q="the").total == 2
        assert faceted.list_artworks(q="the Quarry").total == 1
        assert faceted.list_artworks(q="Quarry Windows").total == 0

    def test_a_facet_value_is_not_searched_as_text(self, faceted):
        """Chosen from a control that counts it, never typed at.

        Every work here carries a subject facet, and one of them is "Interior" —
        which is also a word in another work's title. A search finds the title and
        not the facet, so the two ways of narrowing stay distinguishable: one is
        exact and carries a count, the other is fuzzy and does not, and a result
        that mixed them could not say which had been used.
        """
        assert [entry.artwork.title for entry in faceted.list_artworks(q="Interior").entries] == ["Interior with Four Windows"]
        assert faceted.list_artworks(facets={"subject": ["Interior"]}).total == 1

    def test_a_term_reaches_the_artist_name(self, seeded_service):
        assert [entry.artwork.title for entry in seeded_service.list_artworks(q="Dalí").entries] == ["The Persistence of Memory"]

    def test_a_term_reaches_the_description_and_the_medium(self, service):
        work = service.add_artwork(title="Untitled", medium="Gouache on paper", description="A folded map, from the estate.")

        assert [entry.artwork.id for entry in service.list_artworks(q="gouache").entries] == [work.id]
        assert [entry.artwork.id for entry in service.list_artworks(q="folded").entries] == [work.id]

    def test_a_wildcard_a_curator_typed_is_a_wildcard_no_longer(self, service):
        """`%` and `_` are `LIKE`'s, not the curator's.

        Unescaped, a search for `%` matches every work in the catalogue and `_`
        matches every work with a character in the searched column — which reads
        as the filter having done nothing rather than as having matched
        everything, and is the shape that turns a search box into a way to lose
        your place. Escaped, each matches only a work whose text really holds that
        character, which is the second and rarer half: a curator searching for a
        work called "50% study" has to be able to find it.
        """
        literal = service.add_artwork(title="Discount 50% study")
        service.add_artwork(title="Nothing of the sort")

        assert [entry.artwork.id for entry in service.list_artworks(q="50%").entries] == [literal.id]
        assert [entry.artwork.id for entry in service.list_artworks(q="%").entries] == [literal.id]
        assert service.list_artworks(q="_").total == 0

    def test_a_blank_search_narrows_nothing(self, faceted):
        assert faceted.list_artworks(q="   ").total == len(_CORPUS)

    def test_a_pasted_paragraph_is_refused_rather_than_trimmed(self, faceted):
        """Terms narrow, so dropping the surplus would silently *broaden* the answer."""
        with pytest.raises(ServiceError, match=f"at most {MAX_SEARCH_TERMS} words"):
            faceted.list_artworks(q=" ".join(str(index) for index in range(MAX_SEARCH_TERMS + 1)))

    def test_status_and_search_apply_together(self, faceted):
        archived = next(entry for entry in faceted.list_artworks(q="Nocturne").entries)
        faceted.archive_artwork(archived.artwork.id)

        assert faceted.list_artworks(q="Nocturne", status="accepted").total == 0
        assert faceted.list_artworks(q="Nocturne", status="archived").total == 1

    def test_the_facet_vocabulary_follows_the_status_filter(self, faceted):
        """Status is the one axis applied to the vocabulary itself, not only the counts.

        An archived-only view offering the whole catalogue's movements would list
        options that cannot be reached from where the curator is standing.
        """
        colour_field = next(entry for entry in faceted.list_artworks(facets={"movement": ["Colour Field"]}).entries)
        faceted.archive_artwork(colour_field.artwork.id)

        archived = group(faceted.list_artworks(status="archived"), VocabularyKind.MOVEMENT)

        assert [option.value for option in archived.options] == ["Colour Field"]


class TestARefusalNamesWhatWouldHaveWorked:
    def test_an_unknown_facet_kind_is_refused_rather_than_ignored(self, faceted):
        """Ignoring it returns a *wider* answer than was asked for, which reads as applied."""
        with pytest.raises(ServiceError, match="Unknown facet 'genre'"):
            faceted.list_artworks(facets={"genre": ["Landscape"]})

    def test_an_empty_selection_narrows_nothing(self, faceted):
        """What a control sends when the curator has cleared it."""
        assert faceted.list_artworks(facets={"movement": []}).total == len(_CORPUS)
        assert faceted.list_artworks(facets={"movement": ["  "]}).total == len(_CORPUS)


# -- writing what a work is ----------------------------------------------------


class TestRecordingAFacet:
    def test_a_facet_comes_back_on_the_work(self, service):
        work = service.add_artwork(title="Ground and Iron")

        service.record_facet(
            artwork_id=work.id,
            kind=VocabularyKind.MOVEMENT,
            value="Colour Field",
            derivation=FacetDerivation.INFERRED,
            source_note="anthropic/claude-opus-4",
        )
        (facet,) = service.facets_for(work.id)

        assert (facet.kind, facet.value, facet.derivation) == (
            VocabularyKind.MOVEMENT,
            "Colour Field",
            FacetDerivation.INFERRED,
        )
        assert facet.source_note == "anthropic/claude-opus-4"

    def test_recording_the_same_claim_twice_is_one_row(self, service):
        """A work is Baroque once, and asserting it again is the same statement.

        It also has to stay one row for the counts to mean anything: they are a
        plain `COUNT(*)`, so a second row would inflate the number beside a value
        while the grid it labels still showed the work once.
        """
        work = service.add_artwork(title="Interior with Four Windows")

        first = service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Baroque", derivation=FacetDerivation.INFERRED
        )
        again = service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Baroque", derivation=FacetDerivation.INFERRED
        )

        assert again.id == first.id
        assert len(service.facets_for(work.id)) == 1

    def test_re_recording_does_not_relabel_where_the_claim_came_from(self, service):
        """The first recording's provenance survives, and that is the point of the column.

        A later inference pass sweeping the catalogue must not be able to quietly
        restate a museum's own value as something a model guessed — which is the
        one failure `derivation` exists to prevent.
        """
        work = service.add_artwork(title="Nighthawks")
        service.record_facet(
            artwork_id=work.id,
            kind=VocabularyKind.MEDIUM,
            value="Oil on canvas",
            derivation=FacetDerivation.SOURCED,
            source_note="artic:medium_display",
        )

        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MEDIUM, value="Oil on canvas", derivation=FacetDerivation.INFERRED
        )
        (facet,) = service.facets_for(work.id)

        assert facet.derivation is FacetDerivation.SOURCED
        assert facet.source_note == "artic:medium_display"

    def test_the_same_value_under_a_different_kind_is_a_different_claim(self, service):
        work = service.add_artwork(title="Untitled")

        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.SUBJECT, value="Architecture", derivation=FacetDerivation.INFERRED
        )
        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Architecture", derivation=FacetDerivation.INFERRED
        )

        assert len(service.facets_for(work.id)) == 2

    @pytest.mark.parametrize(
        ("field", "arguments"),
        [
            ("kind", {"kind": "genre", "derivation": "inferred"}),
            ("derivation", {"kind": "movement", "derivation": "guessed"}),
        ],
    )
    def test_a_value_outside_the_vocabulary_is_refused(self, service, field, arguments):
        work = service.add_artwork(title="Untitled")

        with pytest.raises(ServiceError, match=f"Unknown {field}"):
            service.record_facet(artwork_id=work.id, value="Baroque", **arguments)

    def test_a_facet_on_a_work_that_is_not_there_is_refused(self, service):
        with pytest.raises(ServiceError, match="No artwork with id"):
            service.record_facet(artwork_id="nope", kind=VocabularyKind.ERA, value="17th c.", derivation=FacetDerivation.INFERRED)

    def test_removing_a_facet_takes_it_off_the_work_and_out_of_the_counts(self, faceted):
        work = next(entry for entry in faceted.list_artworks(facets={"movement": ["Colour Field"]}).entries).artwork
        (movement,) = [facet for facet in faceted.facets_for(work.id) if facet.kind is VocabularyKind.MOVEMENT]

        faceted.remove_facet(work.id, facet_id=movement.id)

        assert "Colour Field" not in options(faceted.list_artworks(), VocabularyKind.MOVEMENT)
        assert faceted.list_artworks(facets={"movement": ["Colour Field"]}).total == 0

    def test_a_facet_belonging_to_another_work_cannot_be_removed_through_this_one(self, faceted):
        """The id alone is not authority over a row, the same rule an original is recorded under."""
        works = [entry.artwork for entry in faceted.list_artworks().entries]
        (borrowed,) = [facet for facet in faceted.facets_for(works[0].id) if facet.kind is VocabularyKind.MOVEMENT]

        with pytest.raises(ServiceError, match="has no facet with id"):
            faceted.remove_facet(works[1].id, facet_id=borrowed.id)

        assert len(faceted.facets_for(works[0].id)) == 3


#: The tail `_Restriction.over_works` adds to a facet read when a query narrows.
_RESTRICTED = "f.artwork_id IN (SELECT a.id FROM artworks a"


class TestTheCollectionIsNotAskedTheSameQuestionSixTimes:
    """Two branches whose whole job is the measured latency, pinned structurally.

    Neither changes an answer — a mutation sweep proved that by breaking both and
    watching every other test here stay green. They exist because recomputing the
    facet counts naively cost **57 ms unfiltered and 101 ms with a search term** on
    the 4,000-work corpus, against 6 ms and 31 ms after
    (`tools/search_latency.py`, 2026-08-12, medians of 50). On the Pi this is
    deployed to that is the difference between a screen that opens and one that
    hesitates, and nothing else in this suite would notice it coming back.

    **Asserted as statements issued rather than as elapsed time, deliberately.**
    A latency bar in the default suite is a flake the moment the workers contend
    for cores — which they do, `-n auto` being in the server's `addopts` — and one
    loose enough not to flake would not catch a fivefold regression. The count of
    statements is exact, deterministic, and is the thing that actually changed.
    """

    @pytest.fixture
    def statements(self, catalogue_file, monkeypatch) -> list[str]:
        """Every SQL statement the listing sends, in order."""
        seen: list[str] = []
        issued = catalogue_file.select_rows

        def recording(statement: str, values=()):
            seen.append(" ".join(statement.split()))
            return issued(statement, values)

        monkeypatch.setattr(catalogue_file, "select_rows", recording)
        return seen

    def test_the_kinds_nobody_filtered_on_are_counted_together(self, faceted, statements):
        """One count statement for all six, because `without` leaves them all the same query.

        Not an exception to the exclusion rule — a consequence of it. A kind with
        nothing chosen has nothing to drop, so its count is the same count as every
        other such kind's, and asking six times asks one question six times.
        """
        faceted.list_artworks(limit=5)

        assert len([statement for statement in statements if "COUNT(*) AS tally" in statement]) == 1

    def test_a_filtered_kind_gets_a_query_of_its_own_and_the_rest_still_share_one(self, faceted, statements):
        faceted.list_artworks(facets={"movement": ["Baroque"]}, limit=5)
        counting = [statement for statement in statements if "COUNT(*) AS tally" in statement]

        assert len(counting) == 2

    def test_an_unnarrowed_query_does_not_restrict_the_facet_tables_to_every_work(self, faceted, statements):
        """ "Which works? All of them" is not a subquery worth writing.

        Left in, SQLite builds an ephemeral index of every work and probes it once
        per facet row to arrive at the set it started with — measured at 7.0 ms
        against 0.5 ms for one kind on the 4,000-work corpus. The collection's
        first screen is exactly this case.
        """
        faceted.list_artworks(limit=5)
        over_facets = [statement for statement in statements if "FROM work_facets" in statement]

        assert over_facets, "no facet statement was issued at all, so this proves nothing"
        # Keyed on the restriction's own text: the facet reads go through the
        # works table anyway, to derive each work's artist facet, so "names
        # `artworks`" no longer tells the restriction apart.
        for statement in over_facets:
            assert _RESTRICTED not in statement, f"an unnarrowed read still restricted to every work: {statement}"

    def test_a_narrowed_query_does_restrict_them(self, faceted, statements):
        """The other side of the branch: when something narrows, the restriction is there."""
        faceted.list_artworks(facets={"era": ["17th c."]}, limit=5)
        over_facets = [statement for statement in statements if "FROM work_facets" in statement]

        assert any(_RESTRICTED in statement for statement in over_facets)


class TestTheFileCarriesFacetsWithoutAWrittenMigration:
    """A catalogue that predates the table gains it on the next open, and nothing else does.

    `durable.py` widens a file by adding *columns* the schema has and the file
    does not, and `migrations.py` exists for everything that cannot be inferred
    from comparing two schemas. A new table is neither: `CREATE TABLE IF NOT
    EXISTS` and `CREATE UNIQUE INDEX IF NOT EXISTS` both reach an existing file
    unchanged. That is the claim under which the facets' tables need no migration, so it
    is checked rather than assumed.
    """

    @staticmethod
    def _without_facets() -> str:
        """The catalogue schema as a file written before `work_facets` existed holds it."""
        kept = [statement for statement in CATALOGUE_SCHEMA.split(";") if "work_facets" not in statement and statement.strip()]
        return ";".join(kept) + ";"

    def test_an_older_file_gains_the_table_and_its_uniqueness(self, tmp_path):
        path = tmp_path / "catalogue.sqlite"
        older = SqliteDurableStore(path, self._without_facets() + DISCOVERY_SCHEMA)
        older_catalogue = SqliteCatalogue(older)
        work = CatalogueService(older_catalogue).add_artwork(title="Written before facets existed")
        assert older.select_rows("SELECT name FROM sqlite_master WHERE name = 'work_facets'") == []
        older.close()

        reopened = open_catalogue_file(path)
        try:
            service = CatalogueService(SqliteCatalogue(reopened))
            service.record_facet(
                artwork_id=work.id, kind=VocabularyKind.ERA, value="20th c.", derivation=FacetDerivation.INFERRED
            )

            assert [facet.value for facet in service.facets_for(work.id)] == ["20th c."]
            assert service.list_artworks(facets={"era": ["20th c."]}).total == 1
            # The index came with the table, so the uniqueness the counts rest on
            # holds on a migrated file too rather than only on a fresh one.
            assert (
                reopened.select_rows("SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'work_facets_once_per_work'")
                != []
            )
        finally:
            reopened.close()

    def test_the_store_refuses_a_second_row_for_the_same_claim(self, store, service):
        """Below the service's no-op, the file will not hold two.

        The service returns the row it already has rather than writing a second,
        so nothing reaching it can produce a duplicate — this is the index behind
        that, which is what protects a catalogue written by anything else.
        """
        work = service.add_artwork(title="Untitled")
        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Baroque", derivation=FacetDerivation.INFERRED
        )
        (held,) = store.list_facets(work.id)

        with pytest.raises(StorageError, match="already stored"):
            store.add_facet(replace(held, id="a-different-id", derivation=FacetDerivation.SOURCED))


class TestTheFacetValueIsCaseInsensitiveInEveryReadThatTouchesIt:
    """ "Baroque" and "baroque" are one value, decided by the column.

    Every read of a facet value has to agree about this — the uniqueness that
    the counts rest on, the filter's match, the `GROUP BY` the counts are taken
    over, and the vocabulary's ordering. Declared on the column they cannot
    disagree; declared per statement, the first read written without it splits a
    rail in two and halves both counts, silently and only on real data.

    It was settled before the first row existed, because after it this is a
    migration and a de-duplication rather than one word of DDL. The topic sweep
    writes Wikidata's labels as they come ("painting" beside "Impressionism"),
    and inference from museum text and a model's answer, still to come, is the
    documented source of inconsistent casing.
    """

    def test_the_same_value_in_another_case_is_the_same_facet(self, service: CatalogueService):
        work = service.add_artwork(title="Interior with Four Windows")
        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Baroque", derivation=FacetDerivation.INFERRED
        )

        # A no-op returning the row already held, not a refusal — the same answer
        # the matching-case call gets. The service's own check had to be taught
        # the column's collation for that to be true: an exact comparison sent
        # the write down to an index that refused it, so the documented no-op
        # became an error for the same claim in different capitals.
        again = service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="baroque", derivation=FacetDerivation.INFERRED
        )

        assert again.value == "Baroque", "the first recording of a claim is the spelling that survives"
        assert [facet.value for facet in service.facets_for(work.id)] == ["Baroque"]

    def test_a_filter_typed_in_another_case_still_finds_the_work(self, faceted: CatalogueService):
        listing = faceted.list_artworks(facets={VocabularyKind.MOVEMENT: ["BAROQUE"]})

        assert sorted(entry.artwork.title for entry in listing.entries) == [
            "Interior with Four Windows",
            "The Weight of Salt",
        ]

    def test_one_rail_rather_than_two_when_the_catalogue_holds_both_spellings(self, faceted: CatalogueService):
        # Written through the store so the service's own guards cannot be what
        # makes this pass: the claim is about the file's collation.
        work = faceted.add_artwork(title="A Room Facing North")
        faceted.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="baroque", derivation=FacetDerivation.INFERRED
        )

        movements = next(group for group in faceted.list_artworks().facets if group.kind is VocabularyKind.MOVEMENT)
        baroque = [option for option in movements.options if option.value.lower() == "baroque"]

        assert len(baroque) == 1, "one value in two cases must offer one control, not two half-counted ones"
        assert baroque[0].count == 3


class TestAFileFromALaterBuildDoesNotBreakTheOneReadingIt:
    """A facet kind this build does not know is skipped, in every read alike.

    The downgrade case: a later version records `palette=warm`, the operator
    rolls back, and the older build meets a row whose `kind` its enum has no
    member for. The collection listing was already careful about this; the two
    single-work reads were not, and they raised `ValueError` — which is not a
    `StorageError`, so it passed the service's translation untouched and reached
    the caller as a 500 rather than as a sentence. One unrecognised row must not
    make a work unreadable when it already cannot make the collection unreadable.
    """

    @staticmethod
    def _write_unknown_kind(store: SqliteDurableStore, artwork_id: str) -> None:
        """A row no enum member matches, written under the store's own guards."""
        store.upsert(
            "work_facets",
            pk=("id",),
            row={
                "id": "facet-from-the-future",
                "artwork_id": artwork_id,
                "kind": "chromaticity",
                "value": "warm",
                "derivation": "inferred",
                "source_note": None,
                "created_at": "2026-08-12T09:00:00+00:00",
            },
        )

    def test_the_work_still_reads_and_keeps_the_facets_this_build_knows(self, store, service, catalogue_file):
        work = service.add_artwork(title="Interior with Four Windows")
        service.record_facet(
            artwork_id=work.id, kind=VocabularyKind.MOVEMENT, value="Baroque", derivation=FacetDerivation.INFERRED
        )
        self._write_unknown_kind(catalogue_file, work.id)

        assert [facet.value for facet in service.facets_for(work.id)] == ["Baroque"]

    def test_the_collection_listing_agrees_with_it(self, store, service, catalogue_file):
        """The two reads must not disagree about the same row — that was the defect."""
        work = service.add_artwork(title="Interior with Four Windows")
        self._write_unknown_kind(catalogue_file, work.id)

        listing = service.list_artworks()

        assert listing.total == 1
        assert all(group.kind is not None for group in listing.facets)


class TestThePageAndItsCountsAreReadAtOneInstant:
    """The listing's parts are read under one scope, so they cannot disagree.

    **This is why the counts are allowed to be in this response at all.** The
    contract rejects a second route on the grounds that a count fetched
    separately could describe a catalogue the page never saw; that reasoning is
    only worth anything if the parts here are actually read together. The page,
    its total, the vocabulary, every kind's counts and the artist resolution are
    four statements or more, and handlers are synchronous `def` — Starlette runs
    them in a worker thread, so a write landing between any two is a real window.

    **Asserted structurally, and deliberately so.** The alternative is to race a
    writer against a reader and assert on the outcome, which is a flake at best
    and passes vacuously when the timing happens not to interleave. What is
    actually being claimed is "these reads happen inside one scope", and that is
    a thing the call order states exactly. The same reasoning `test_plane_
    isolation.py` uses when it parses imports rather than trying to observe a
    forbidden call at runtime.
    """

    class _Recording:
        """A store that remembers the order it was called in."""

        def __init__(self, inner):
            self._inner = inner
            self.events: list[str] = []

        def __getattr__(self, name):
            attribute = getattr(self._inner, name)
            if not callable(attribute):
                return attribute

            def recorded(*args, **kwargs):
                self.events.append(name)
                return attribute(*args, **kwargs)

            return recorded

        @contextmanager
        def reading(self):
            self.events.append("<reading")
            with self._inner.reading():
                yield
            self.events.append("reading>")

    def test_every_read_the_listing_composes_falls_inside_one_scope(self, store, service):
        for title, movement, era, subject in _CORPUS:
            work = service.add_artwork(title=title)
            for kind, value in (
                (VocabularyKind.MOVEMENT, movement),
                (VocabularyKind.ERA, era),
                (VocabularyKind.SUBJECT, subject),
            ):
                service.record_facet(artwork_id=work.id, kind=kind, value=value, derivation=FacetDerivation.INFERRED)

        recording = self._Recording(store)
        listing = CatalogueService(recording).list_artworks(facets={"movement": ["Baroque"]})
        assert listing.total == 2, "the recording wrapper must not change the answer"

        events = recording.events
        assert "<reading" in events, "the listing opened no read scope at all"
        assert "reading>" in events, "the listing opened no read scope at all"
        opened, closed = events.index("<reading"), events.index("reading>")
        inside = set(events[opened:closed])
        # The reads whose mutual agreement the response asserts.
        assert {"list_artworks", "facet_vocabulary", "count_facet_values"} <= inside
        # And nothing the listing composes is read after the file is released
        # again — a read outside is a part of the answer from a different instant.
        assert not [
            event for event in events[closed + 1 :] if not event.startswith("reading")
        ], f"read outside the scope: {events[closed + 1 :]}"


# -- the artist facet, derived from who made the work --------------------------


class TestTheArtistFacetIsDerivedFromTheWorksArtist:
    """Every read sees one `artist` facet per attributed work; no write ever does.

    Derived from `artworks.artist_id` at read time rather than stored, so a
    rename, a merge or a reassignment moves it with nothing to keep current
    (`data-model.md` § WorkFacet). Two artists here, one with a QID, so a test
    passing on the first artist alone, or on a null QID, cannot pass by luck.
    """

    @pytest.fixture
    def attributed(self, service: CatalogueService, store: SqliteCatalogue):
        hopper = service.add_artist(name="Edward Hopper")
        store.update_artist(replace(hopper, wikidata_qid="Q203401"))
        okeeffe = service.add_artist(name="Georgia O'Keeffe")
        nighthawks = service.add_artwork(title="Nighthawks", artist_id=hopper.id)
        automat = service.add_artwork(title="Automat", artist_id=hopper.id)
        poppy = service.add_artwork(title="Red Poppy", artist_id=okeeffe.id)
        unattributed = service.add_artwork(title="Untitled")
        return hopper, okeeffe, nighthawks, automat, poppy, unattributed

    def test_the_rail_offers_each_artist_with_how_many_works_they_made(self, service, attributed):
        listing = service.list_artworks()

        assert options(listing, VocabularyKind.ARTIST) == {"Edward Hopper": 2, "Georgia O'Keeffe": 1}

    def test_choosing_an_artist_narrows_the_grid_to_their_works(self, service, attributed):
        _hopper, _okeeffe, _nighthawks, _automat, poppy, _unattributed = attributed

        listing = service.list_artworks(facets={"artist": ["Georgia O'Keeffe"]})

        assert [entry.artwork.id for entry in listing.entries] == [poppy.id]
        # Its own kind is counted without its own selection, as every facet is.
        assert options(listing, VocabularyKind.ARTIST) == {"Edward Hopper": 2, "Georgia O'Keeffe": 1}

    def test_a_filter_typed_in_another_case_still_finds_the_artist(self, service, attributed):
        """The derived half compares names as `work_facets.value` does, ignoring case."""
        listing = service.list_artworks(facets={"artist": ["georgia o'keeffe"]})

        assert [entry.artwork.title for entry in listing.entries] == ["Red Poppy"]

    def test_the_work_states_its_artist_as_a_sourced_facet_with_the_artists_qid(self, service, attributed):
        _hopper, okeeffe, nighthawks, _automat, poppy, unattributed = attributed

        (hopper_facet,) = [facet for facet in service.facets_for(nighthawks.id) if facet.kind is VocabularyKind.ARTIST]
        (okeeffe_facet,) = [facet for facet in service.facets_for(poppy.id) if facet.kind is VocabularyKind.ARTIST]

        assert (hopper_facet.value, hopper_facet.value_qid) == ("Edward Hopper", "Q203401")
        assert (okeeffe_facet.value, okeeffe_facet.value_qid) == (okeeffe.name, None)
        assert {(facet.derivation, facet.source_note) for facet in (hopper_facet, okeeffe_facet)} == {
            (FacetDerivation.SOURCED, ARTIST_FACET_SOURCE_NOTE)
        }
        assert service.facets_for(unattributed.id) == []

    def test_a_reassigned_work_moves_in_the_counts_with_no_facet_written(self, service, store, catalogue_file, attributed):
        _hopper, okeeffe, nighthawks, _automat, _poppy, _unattributed = attributed
        rows_before = catalogue_file.select_rows("SELECT * FROM work_facets", ())

        store.update_artwork(replace(store.get_artwork(nighthawks.id), artist_id=okeeffe.id))

        assert options(service.list_artworks(), VocabularyKind.ARTIST) == {"Edward Hopper": 1, "Georgia O'Keeffe": 2}
        assert catalogue_file.select_rows("SELECT * FROM work_facets", ()) == rows_before == []

    def test_a_renamed_artist_is_renamed_on_the_rail(self, service, store, attributed):
        _hopper, okeeffe, *_ = attributed

        store.update_artist(replace(store.get_artist(okeeffe.id), name="Georgia O’Keeffe"))

        assert options(service.list_artworks(), VocabularyKind.ARTIST) == {"Edward Hopper": 2, "Georgia O’Keeffe": 1}

    def test_an_archived_work_counts_only_where_the_status_filter_lets_it(self, service, attributed):
        _hopper, _okeeffe, nighthawks, *_ = attributed
        service.archive_artwork(nighthawks.id)

        accepted = service.list_artworks(status="accepted")
        archived = service.list_artworks(status="archived")

        assert options(accepted, VocabularyKind.ARTIST) == {"Edward Hopper": 1, "Georgia O'Keeffe": 1}
        assert options(archived, VocabularyKind.ARTIST) == {"Edward Hopper": 1}

    def test_a_stored_artist_row_does_not_count_the_work_twice(self, service, store, attributed):
        """The counts are `COUNT(*)`, so the derived row must be the only artist row a read sees.

        Nothing writes one now, and the service refuses to; this is a file
        written by anything else, which the read must still count once.
        """
        _hopper, _okeeffe, _nighthawks, _automat, poppy, _unattributed = attributed
        store.add_facet(
            WorkFacet(
                id="a-stored-artist-row",
                artwork_id=poppy.id,
                kind=VocabularyKind.ARTIST,
                value="Georgia O'Keeffe",
                derivation=FacetDerivation.SOURCED,
                created_at=service.get_artwork(poppy.id).artwork.created_at,
            )
        )

        assert options(service.list_artworks(), VocabularyKind.ARTIST) == {"Edward Hopper": 2, "Georgia O'Keeffe": 1}
        assert [facet.kind for facet in service.facets_for(poppy.id)] == [VocabularyKind.ARTIST]

    def test_recording_an_artist_facet_is_refused(self, service, attributed):
        _hopper, _okeeffe, nighthawks, *_ = attributed

        with pytest.raises(ServiceError, match=re.escape(ARTIST_FACET_REFUSAL)):
            service.record_facet(
                artwork_id=nighthawks.id, kind=VocabularyKind.ARTIST, value="Jo Hopper", derivation=FacetDerivation.INFERRED
            )

    def test_removing_the_artist_facet_is_refused_by_name(self, service, attributed):
        _hopper, _okeeffe, nighthawks, *_ = attributed
        (derived,) = [facet for facet in service.facets_for(nighthawks.id) if facet.kind is VocabularyKind.ARTIST]

        with pytest.raises(ServiceError, match=re.escape(ARTIST_FACET_REFUSAL)) as refused:
            service.remove_facet(nighthawks.id, facet_id=derived.id)

        assert not isinstance(refused.value, NotFound)
        assert derived in service.facets_for(nighthawks.id)

    def test_removing_another_facet_leaves_the_artist_facet(self, service, attributed):
        _hopper, _okeeffe, nighthawks, *_ = attributed
        era = service.record_facet(
            artwork_id=nighthawks.id, kind=VocabularyKind.ERA, value="20th c.", derivation=FacetDerivation.INFERRED
        )

        service.remove_facet(nighthawks.id, facet_id=era.id)

        assert [(facet.kind, facet.value) for facet in service.facets_for(nighthawks.id)] == [
            (VocabularyKind.ARTIST, "Edward Hopper")
        ]

    def test_a_replacement_under_the_catalogues_own_note_withdraws_nothing_derived(self, service, attributed):
        """The sharpest case for `replace_sourced_facets`: the derived row is `sourced`
        under exactly this note, so only reading the stored rows keeps it out of the withdrawal."""
        _hopper, _okeeffe, nighthawks, *_ = attributed

        replaced = service.replace_sourced_facets(nighthawks.id, source_note=ARTIST_FACET_SOURCE_NOTE, claims=[])

        assert (replaced.withdrawn, replaced.written) == (0, 0)
        assert [facet.kind for facet in service.facets_for(nighthawks.id)] == [VocabularyKind.ARTIST]

    def test_a_topic_pass_replaces_its_rows_and_leaves_the_artist_facet(self, service, attributed):
        _hopper, _okeeffe, nighthawks, *_ = attributed
        movement = FacetClaim(kind=VocabularyKind.MOVEMENT, value="American realism", value_qid="Q2738185")
        service.replace_sourced_facets(nighthawks.id, source_note=SOURCE_NOTE, claims=[movement])

        replaced = service.replace_sourced_facets(nighthawks.id, source_note=SOURCE_NOTE, claims=[])

        assert (replaced.withdrawn, replaced.written) == (1, 0)
        assert [facet.kind for facet in service.facets_for(nighthawks.id)] == [VocabularyKind.ARTIST]


class TestTopicsListNoArtist:
    """An artist with a QID is a facet naming an item, and still not a topic."""

    def test_the_index_and_the_artists_page_hold_no_artist(self, services, service, store):
        hopper = service.add_artist(name="Edward Hopper")
        store.update_artist(replace(hopper, wikidata_qid="Q203401"))
        nighthawks = service.add_artwork(title="Nighthawks", artist_id=hopper.id)
        service.replace_sourced_facets(
            nighthawks.id,
            source_note=SOURCE_NOTE,
            claims=[FacetClaim(kind=VocabularyKind.MOVEMENT, value="American realism", value_qid="Q2738185")],
        )
        # The precondition: the store's topic read does carry the artist's item.
        assert "Q203401" in {tally.qid for tally in store.topic_tallies(status=None)}

        index = services.topics.index()
        page = services.topics.page("Q203401")

        listed = {topic.qid for group in index.groups for topic in group.topics}
        assert listed == {"Q2738185"}
        assert (page.label, page.kinds, tuple(page.work_ids)) == (None, (), ())

"""The held works to go to from one, and why (`library/services/related.py`, over `library/services/collection.py`)."""

import sqlite3

import pytest
from galleries import a_picture, picture_every, read_as, seconds_here, statements

from arrt.library.reasons import Reason, ReasonKind
from arrt.library.services.collection import CollectionService
from arrt.library.services.related import OFFERED, RelatedService, related_to
from arrt.persistence.records import VocabularyKind
from arrt.services.errors import NotFound

#: The seed the suite's frozen corpora are written at (`tests/fixtures/large_corpus`).
CORPUS = 20260812


def reasons_by_title(services, work_id: str) -> dict[str, list[Reason]]:
    titles = {work.id: work.title for work in (each.artwork for each in services.catalogue.list_artworks(limit=100).entries)}
    return {titles[found.work_id]: list(found.reasons) for found in services.related.related(work_id)}


def strangers(services, count: int) -> None:
    """Works that share nothing with each other or with anything a test names: enough that a share of them means something."""
    for number in range(count):
        a_picture(services, f"Stranger {number}", artist=f"Painter {number}", date=str(1000 + 12 * number))


def test_each_reason_is_a_thing_both_works_have(services):
    pear = {VocabularyKind.SUBJECT: ["Pear"], VocabularyKind.MOVEMENT: ["Post-Impressionism"]}
    start = a_picture(
        services,
        "Still Life",
        artist="Paul Cézanne",
        date="1890",
        medium="Pastel",
        palette=("Green", "Yellow"),
        facets=pear,
    )
    a_picture(services, "The Card Players", artist="Paul Cézanne", date="1700")
    a_picture(services, "Three Pears", artist="Someone", facets={VocabularyKind.SUBJECT: ["Pear"]})
    a_picture(services, "Arles", artist="Van Gogh", facets={VocabularyKind.MOVEMENT: ["Post-Impressionism"]})
    a_picture(services, "Meadow", palette=("Green", "Blue"))
    a_picture(services, "Three Years On", date="1893")
    a_picture(services, "Dancers", medium="Pastel on paper")
    strangers(services, 8)

    said = reasons_by_title(services, start.id)

    assert said["The Card Players"] == [Reason(ReasonKind.ARTIST, "Paul Cézanne")]
    assert said["Three Pears"] == [Reason(ReasonKind.SUBJECT, "Pear")]
    assert said["Arles"] == [Reason(ReasonKind.MOVEMENT, "Post-Impressionism")]
    assert said["Meadow"] == [Reason(ReasonKind.PALETTE, "Green")]
    # The year is the offered work's own: "made three years later" is what a page says with it.
    assert said["Three Years On"] == [Reason(ReasonKind.YEAR, "1893")]
    assert said["Dancers"] == [Reason(ReasonKind.MEDIUM, "Pastel")]
    assert "Still Life" not in said


def test_the_strongest_reason_stands_first_and_no_kind_is_said_twice(services):
    facets = {VocabularyKind.SUBJECT: ["Pear", "Haystack"], VocabularyKind.MOVEMENT: ["Cubism"]}
    start = a_picture(services, "One", artist="A", date="1910", palette=("Grey",), medium="Etching", facets=facets)
    a_picture(services, "Two", artist="B", date="1911", palette=("Grey",), medium="Etching", facets=facets)
    a_picture(services, "Three", artist="C", palette=("Grey",))
    strangers(services, 10)

    [first, *_] = services.related.related(start.id)

    kinds = [reason.kind for reason in first.reasons]
    assert kinds[0] is ReasonKind.SUBJECT
    assert len(kinds) == len(set(kinds)) == 3


def test_a_subject_few_share_leads_to_a_work_before_one_many_do(services):
    # The pear is added first, so that nothing but its rarity can put it before the winters.
    pear = a_picture(services, "Pear", facets={VocabularyKind.SUBJECT: ["Pear"]})
    start = a_picture(services, "Start", facets={VocabularyKind.SUBJECT: ["Winter", "Pear"]})
    for number in range(5):
        a_picture(services, f"Winter {number}", facets={VocabularyKind.SUBJECT: ["Winter"]})
    strangers(services, 12)

    assert services.related.related(start.id)[0].work_id == pear.id


@pytest.mark.parametrize(
    ("kind", "shared"),
    [
        (VocabularyKind.SUBJECT, "Landscape"),
        (VocabularyKind.SUBJECT, "portrait"),
        (VocabularyKind.SUBJECT, "earring"),
        (VocabularyKind.MOVEMENT, "modern art"),
    ],
)
def test_a_genre_a_thing_in_the_picture_and_modern_art_are_no_reason_however_few_have_them(services, kind, shared):
    start = a_picture(services, "Start", facets={kind: [shared]})
    a_picture(services, "Other", facets={kind: [shared]})
    strangers(services, 12)

    kinds = {reason.kind for found in services.related.related(start.id) for reason in found.reasons}
    assert kinds == {ReasonKind.SURPRISE}


def test_what_much_of_the_library_shares_is_no_reason(services):
    """Seven of fifteen pictures are blue here: blue leads nowhere in particular."""
    start = a_picture(services, "Start", palette=("Blue",))
    for number in range(6):
        a_picture(services, f"Blue {number}", palette=("Blue",))
    strangers(services, 8)

    kinds = {reason.kind for found in services.related.related(start.id) for reason in found.reasons}
    assert kinds == {ReasonKind.SURPRISE}


def test_a_prolific_artist_does_not_fill_the_answer(services):
    start = a_picture(services, "Start", artist="Monet", date="1890", facets={VocabularyKind.SUBJECT: ["Haystack"]})
    for number in range(12):
        a_picture(services, f"Monet {number}", artist="Monet", date="1890", facets={VocabularyKind.SUBJECT: ["Haystack"]})
    for number in range(7):
        a_picture(services, f"About then, {number}", artist=f"Other {number}", date=str(1887 + number))
    strangers(services, 25)

    related = services.related.related(start.id)

    by_monet = [title for title in reasons_by_title(services, start.id) if title.startswith("Monet")]
    assert len(by_monet) == 3
    # Seven years are seven values and one reason.
    assert sum(title.startswith("About then") for title in reasons_by_title(services, start.id)) == 4
    assert len(related) <= OFFERED


def test_one_or_two_share_nothing_and_are_the_same_two_every_time(services):
    start = a_picture(services, "Start", artist="Monet")
    a_picture(services, "Another", artist="Monet")
    strangers(services, 12)

    related = services.related.related(start.id)
    surprises = [found for found in related if found.reasons == (Reason(ReasonKind.SURPRISE),)]

    assert len(surprises) == 2
    assert related[-2:] == surprises
    assert services.related.related(start.id) == related


def test_another_picture_leads_to_other_strangers(services):
    strangers(services, 30)
    works = [entry.artwork.id for entry in services.catalogue.list_artworks(limit=100).entries]

    led_to = {tuple(found.work_id for found in services.related.related(work)) for work in works}

    assert len(led_to) > len(works) / 2


def test_two_strangers_are_not_by_one_artist_nor_by_one_already_met(services):
    start = a_picture(services, "Start", artist="Monet", date="1890")
    a_picture(services, "Same year", artist="Degas", date="1890")
    for number in range(6):
        a_picture(services, f"Degas {number}", artist="Degas", date=str(1100 + 20 * number))
    lone = {a_picture(services, name, artist=name).id for name in ("Goya", "Dürer")}

    surprises = [found.work_id for found in services.related.related(start.id) if found.reasons[0].kind is ReasonKind.SURPRISE]

    assert set(surprises) == lone


def test_two_strangers_are_by_two_artists_where_there_are_two(services):
    starts = [a_picture(services, f"Start {number}", artist="Monet").id for number in range(4)]
    for number in range(9):
        a_picture(services, f"Goya {number}", artist="Goya")
    a_picture(services, "The Hare", artist="Dürer")

    for start in starts:
        surprises = [found for found in services.related.related(start) if found.reasons[0].kind is ReasonKind.SURPRISE]
        artists = [services.catalogue.get_artwork(found.work_id).artist.name for found in surprises]
        assert sorted(artists) == ["Dürer", "Goya"]


def test_the_reason_that_says_most_stands_first_whatever_its_kind(services):
    """A third of the library is of winter and two works are by this painter: the painter is the reason."""
    winter = {VocabularyKind.SUBJECT: ["Winter"]}
    start = a_picture(services, "Start", artist="Hals", facets=winter)
    a_picture(services, "The Other", artist="Hals", facets=winter)
    for number in range(3):
        a_picture(services, f"Winter {number}", artist=f"Someone {number}", facets=winter)
    strangers(services, 10)

    said = reasons_by_title(services, start.id)

    assert said["The Other"] == [Reason(ReasonKind.ARTIST, "Hals"), Reason(ReasonKind.SUBJECT, "Winter")]


def test_a_second_work_for_one_reason_waits_for_a_first_of_another(services):
    start = a_picture(services, "Start", medium="Etching", facets={VocabularyKind.SUBJECT: ["Pear"]})
    a_picture(services, "An etching", medium="Etching")
    for number in range(3):
        a_picture(services, f"Pear {number}", facets={VocabularyKind.SUBJECT: ["Pear"]})
    strangers(services, 15)

    kinds = [found.reasons[0].kind for found in services.related.related(start.id)][:4]

    assert kinds == [ReasonKind.SUBJECT, ReasonKind.MEDIUM, ReasonKind.SUBJECT, ReasonKind.SUBJECT]


def test_a_second_work_by_one_artist_waits_for_a_first_by_another(services):
    facets = {VocabularyKind.SUBJECT: ["Pear", "Haystack"], VocabularyKind.MOVEMENT: ["Cubism"]}
    start = a_picture(services, "Start", facets=facets)
    a_picture(services, "Cubist", artist="Gris", facets={VocabularyKind.MOVEMENT: ["Cubism"]})
    for subject in ("Pear", "Haystack"):
        a_picture(services, subject, artist="Braque", facets={VocabularyKind.SUBJECT: [subject]})
    strangers(services, 16)

    artists = [services.catalogue.get_artwork(found.work_id).artist.name for found in services.related.related(start.id)][:3]

    assert artists == ["Braque", "Gris", "Braque"]


def test_a_colour_a_picture_is_mostly_made_of_says_more_than_one_it_has_some_of(services):
    start = a_picture(services, "Start", palette=("Blue", "White"))
    mostly = a_picture(services, "Mostly blue", palette=("Blue", "Red"))
    a_picture(services, "Some blue", palette=("Green", "Red", "Blue"))
    strangers(services, 12)

    assert services.related.related(start.id)[0].work_id == mostly.id


def test_a_colour_there_is_little_of_is_not_shared_at_all(services):
    start = a_picture(services, "Start", palette=("Blue", "Green", "Red", "Dark"))
    a_picture(services, "Other", palette=("Yellow", "White", "Brown", "Dark"))

    assert [found.reasons for found in services.related.related(start.id)] == [(Reason(ReasonKind.SURPRISE),)]


def test_the_nearer_in_time_comes_first(services):
    same = a_picture(services, "The same year", date="1890")
    start = a_picture(services, "Start", date="1890")
    a_picture(services, "Four years on", date="1894")
    strangers(services, 12)

    assert services.related.related(start.id)[0].work_id == same.id


def test_a_making_the_museum_and_the_registry_both_name_is_one_thing(services):
    work = a_picture(services, "Named twice", medium="Oil on canvas", facets={VocabularyKind.MEDIUM: ["oil on canvas"]})

    says = CollectionService(services.catalogue._store).read().works[work.id].says

    assert says[ReasonKind.MEDIUM] == ("oil on canvas",)


def test_an_unsure_date_gives_no_reason_of_time(services):
    start = a_picture(services, "Start", date="1890")
    a_picture(services, "About then", date="c. 1890")
    a_picture(services, "Some time then", date="19th century")

    kinds = {reason.kind for found in services.related.related(start.id) for reason in found.reasons}
    assert kinds == {ReasonKind.SURPRISE}


def test_a_library_of_one_leads_nowhere(services):
    alone = a_picture(services, "Alone", artist="Monet", palette=("Blue",))

    assert services.related.related(alone.id) == []


def test_a_work_nobody_holds_is_refused_by_name(services):
    with pytest.raises(NotFound, match="no-such-work"):
        services.related.related("no-such-work")


def test_a_work_with_no_picture_yet_leads_on_and_is_never_led_to(services):
    waiting = a_picture(services, "Waiting", artist="Monet", picture=False)
    held = a_picture(services, "Held", artist="Monet")

    assert [found.work_id for found in services.related.related(waiting.id)] == [held.id]
    assert services.related.related(held.id) == []


def test_an_archived_work_is_led_to_no_more(services):
    """The collection is kept between readings: what is written since must be in the next one."""
    start = a_picture(services, "Start", artist="Monet")
    other = a_picture(services, "Other", artist="Monet")
    assert [found.work_id for found in services.related.related(start.id)] == [other.id]

    services.catalogue.archive_artwork(other.id)

    assert services.related.related(start.id) == []


def test_colours_read_again_change_what_is_shared(services):
    start = a_picture(services, "Start", palette=("Blue",))
    other = a_picture(services, "Other", palette=("Blue",))
    assert services.related.related(start.id)[0].reasons == (Reason(ReasonKind.PALETTE, "Blue"),)

    read_as(services, other.id, ("Red",))

    assert services.related.related(start.id)[0].reasons == (Reason(ReasonKind.SURPRISE),)


def test_nothing_read_inside_a_transaction_is_kept(services, store):
    """A transaction may be rolled back, and a collection kept from inside one would hold a work that never was."""
    start = a_picture(services, "Start", artist="Monet")
    other = a_picture(services, "Other", artist="Monet")
    collection = CollectionService(store)

    class _Undone(Exception):
        pass

    def read_and_undone():
        with store.transaction():
            services.catalogue.archive_artwork(start.id)
            assert set(collection.read().works) == {other.id}
            services.catalogue.archive_artwork(other.id)
            assert set(collection.read().works) == set()
            raise _Undone

    with pytest.raises(_Undone):
        read_and_undone()

    assert set(collection.read().works) == {start.id, other.id}


def test_a_write_from_another_connection_is_seen(services, store, tmp_path):
    """The matching command and a restore write the file from a process of their own."""
    start = a_picture(services, "Start", artist="Monet")
    other = a_picture(services, "Other", artist="Monet")
    collection = CollectionService(store)
    assert set(collection.read().works) == {start.id, other.id}

    with sqlite3.connect(tmp_path / "catalogue.sqlite") as elsewhere:
        changed = elsewhere.execute("UPDATE artworks SET status = 'archived' WHERE id = ?", (other.id,)).rowcount
    elsewhere.close()

    assert changed == 1
    assert set(collection.read().works) == {start.id}


def _ids(related) -> list[str]:
    return [found.work_id for found in related]


def test_a_large_library_is_read_in_a_fixed_number_of_statements_and_then_none(build_catalogue, monkeypatch):
    counts = []
    for size in (24, 300):
        service, works = build_catalogue(size=size, seed=CORPUS)
        store = service._store
        picture_every(store, works, "raw/shared.jpg")
        related = RelatedService(CollectionService(store))
        with statements(store._store, monkeypatch) as first:
            assert related.related(works[0].id)
        with statements(store._store, monkeypatch) as again:
            assert related.related(works[1].id)
        counts.append((len(first), len(again)))

    assert counts[0] == counts[1]
    assert counts[0][0] <= 5
    assert counts[0][1] == 0


def test_two_thousand_works_are_answered_quickly_each_with_true_reasons(build_catalogue):
    service, works = build_catalogue(size=2000, seed=CORPUS)
    picture_every(service._store, works, "raw/shared.jpg")
    collections = CollectionService(service._store)
    related = RelatedService(collections)
    related.related(works[0].id)

    answers = {}
    taken = [seconds_here(lambda work=work: answers.update({work.id: related.related(work.id)})) for work in works[::100]]

    assert sorted(taken)[len(taken) // 2] < 0.1, [f"{each * 1000:.0f} ms" for each in taken]
    held = collections.read()
    for work_id, answer in answers.items():
        assert 1 <= len(answer) <= OFFERED
        assert len(set(_ids(answer))) == len(answer)
        assert work_id not in _ids(answer)
        for found in answer:
            for reason in found.reasons:
                if reason.kind is ReasonKind.YEAR:
                    theirs = held.works[found.work_id].date
                    assert theirs is not None
                    assert reason.value == str(theirs.single_year)
                elif reason.kind is not ReasonKind.SURPRISE:
                    assert found.work_id in held.carriers(reason.kind, reason.value)
                    assert work_id in held.carriers(reason.kind, reason.value)
        assert related_to(held.works[work_id], held) == answer
